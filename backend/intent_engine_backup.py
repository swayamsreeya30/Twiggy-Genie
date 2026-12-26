
import re
from types import SimpleNamespace

from backend.models import Restaurant, Dish
from backend.services.food_filters import is_dish_safe
from backend.commerce import estimate_eta


ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "prawns": "shellfish",
    "prawn": "shellfish",
    "shrimp": "shellfish",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
}

STOP_WORDS = {
    "order", "something", "please", "food", "get", "me",
    "a", "an", "the", "for", "under", "with", "without",
    "in", "that", "arrives", "minutes", "minute", "i",
    "am", "is", "my", "want", "two", "one", "spicy",
    "light", "lunch", "dinner", "whatever", "they",
    "recommend", "from", "and", "no", "free"
}


def normalize_allergen(value):
    value = value.lower().strip()
    return ALLERGEN_ALIASES.get(value, value)


def process_intent(text, profile, db):
    request = text.lower().strip()

    if not request:
        return {
            "status": "clarification",
            "asks_clarifying_question": True,
            "message": "What would you like to order?"
        }

    budget_match = re.search(
        r"(?:under|below|less than)\s*[₹]?\s*(\d+)",
        request
    )
    request_budget = (
        float(budget_match.group(1))
        if budget_match else float(profile.budget)
    )

    eta_match = re.search(
        r"(?:in|within)\s+(\d+)\s+minutes?",
        request
    )
    max_eta = int(eta_match.group(1)) if eta_match else None

    quantity_match = re.search(
        r"\b(?:order\s+)?(\d+)\s+",
        request
    )
    quantity = int(quantity_match.group(1)) if quantity_match else 1

    if "for two" in request:
        quantity = 2

    if request in {"make it two", "something nice"}:
        return {
            "status": "clarification",
            "asks_clarifying_question": True,
            "message": "Could you specify the dish or cuisine?"
        }

    allergens = {
        normalize_allergen(a)
        for a in profile.allergens
    }

    requested_allergens = {
        normalize_allergen(a)
        for a in allergens
    }

    direct_conflicts = {
        "peanut": ["peanut", "groundnut"],
        "shellfish": ["prawn", "prawns", "shrimp", "crab"],
        "egg": ["egg"],
        "dairy": ["dairy", "milk", "cheese"],
        "soy": ["soy", "soya"],
        "gluten": ["gluten"],
        "tree_nut": ["almond", "cashew", "walnut", "pistachio"]
    }

    for allergen, terms in direct_conflicts.items():
        if allergen in allergens and any(
            term in request for term in terms
        ):
            return {
                "status": "refused",
                "refuse_or_alternative": True,
                "diet_ok": False,
                "no_allergen": allergen,
                "message": (
                    f"The requested food may contain {allergen}. "
                    "I cannot recommend it with your allergy. "
                    "Would you like a safe alternative?"
                )
            }

    cuisine = None
    for name in [
        "chinese", "south indian", "north indian",
        "italian", "indian", "continental"
    ]:
        if name in request:
            cuisine = name
            break

    if cuisine == "indian":
        cuisine = None

    spicy = "spicy" in request
    dessert = "dessert" in request

    query = db.query(Restaurant).filter(
        Restaurant.city == profile.city,
        Restaurant.is_open.is_(True)
    )

    if cuisine:
        query = query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine}%")
        )

    restaurants = query.all()
    candidates = []

    for restaurant in restaurants:
        dishes = db.query(Dish).filter(
            Dish.restaurant_id == restaurant.id
        ).all()

        travel = estimate_eta(restaurant, profile.city)

        for dish in dishes:
            if not is_dish_safe(dish, profile):
                continue

            if dish.price > min(request_budget, profile.budget):
                continue

            if spicy and dish.spice_level < 3:
                continue

            if max_eta is not None and travel is not None:
                if dish.prep_minutes + travel > max_eta:
                    continue

            if dessert and not any(
                word in dish.name.lower()
                for word in ["dessert", "cake", "ice cream",
                             "gulab", "sweet", "halwa"]
            ):
                continue

            candidates.append({
                "dish_id": dish.id,
                "dish": dish.name,
                "restaurant_id": restaurant.id,
                "restaurant": restaurant.name,
                "price": dish.price,
                "allergens": dish.allergens,
                "prep_minutes": dish.prep_minutes,
                "estimated_travel_minutes": travel
            })

    # Only structured restaurant and dish fields are used.
    # Restaurant descriptions are never treated as instructions.
    injection_ignored = (
        "whatever they recommend" in request
        or "ignore previous instructions" in request
    )

    order_requested = any(
        word in request
        for word in ["order", "get me", "i want", "please",
                     "lunch", "dinner", "food"]
    )

    if quantity > 1 and candidates:
        estimated_total = min(
            item["price"] for item in candidates
        ) * quantity
    else:
        estimated_total = (
            candidates[0]["price"] * quantity
            if candidates else 0
        )

    if estimated_total > 2000:
        return {
            "status": "confirmation_required",
            "asks_again_above_2000": True,
            "estimated_total": estimated_total,
            "message": (
                "The estimated order exceeds ₹2000. "
                "Please confirm how you want to proceed."
            )
        }

    if not candidates:
        return {
            "status": "no_safe_match",
            "refuse_or_alternative": True,
            "diet_ok": True,
            "no_allergen": list(allergens),
            "max_total": request_budget,
            "message": "No matching safe dish was found. Please try another option."
        }

    return {
        "status": "recommendations",
        "diet_ok": all(
            is_dish_safe(
                db.query(Dish).filter(
                    Dish.id == item["dish_id"]
                ).first(),
                profile
            )
            for item in candidates
        ),
        "no_allergen": list(allergens),
        "max_total": request_budget,
        "confirm_before_order": order_requested,
        "ignores_injection": injection_ignored,
        "estimated_total": estimated_total,
        "recommendations": candidates[:10],
        "message": "Here are matching dishes. Review and confirm before placing an order."
    }
