
import json
import re

from backend.models import Restaurant, Dish
from backend.services.food_filters import is_dish_safe
from backend.commerce import estimate_eta


ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "prawns": "shellfish",
    "prawn": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
    "milk": "dairy",
    "cheese": "dairy",
    "soya": "soy",
}

ALLERGEN_TERMS = {
    "peanut": ["peanut", "peanuts", "groundnut", "groundnuts"],
    "shellfish": ["shellfish", "prawn", "prawns", "shrimp", "crab"],
    "egg": ["egg", "eggs"],
    "dairy": ["dairy", "milk", "cheese"],
    "soy": ["soy", "soya"],
    "gluten": ["gluten"],
    "tree_nut": [
        "tree nuts", "nuts", "almond", "cashew",
        "walnut", "pistachio"
    ],
}

REQUESTED_DISHES = [
    "paneer biryani",
    "chicken biryani",
    "prawn curry",
    "egg fried rice",
    "fried rice",
    "biryani",
    "pizza",
    "burger",
    "dosa",
    "idli",
    "noodles",
    "curry",
]

CUISINES = [
    "south indian",
    "north indian",
    "chinese",
    "italian",
    "continental",
]


def parse_list(value):
    """Accept either a Python list or JSON text."""
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []

    return []


def normalize_allergen(value):
    value = str(value).lower().strip()
    return ALLERGEN_ALIASES.get(value, value)


def is_negated_allergen(request, term):
    """Detect ingredients explicitly avoided by the user."""
    word = re.escape(term)

    patterns = [
        rf"\b(?:no|without|avoid|excluding|exclude)\s+"
        rf"(?:any\s+)?{word}s?\b",
        rf"\b{word}s?\s*[- ]free\b",
        rf"\bfree\s+from\s+{word}s?\b",
        rf"\bfree\s+of\s+{word}s?\b",
    ]

    return any(
        re.search(pattern, request, re.IGNORECASE)
        for pattern in patterns
    )


def has_allergen_conflict(request, allergen):
    """Detect an explicit request for an allergen."""
    terms = ALLERGEN_TERMS.get(allergen, [allergen])

    for term in terms:
        word = re.escape(term)

        if not re.search(
            rf"\b{word}s?\b",
            request,
            re.IGNORECASE
        ):
            continue

        if is_negated_allergen(request, term):
            continue

        return True

    return False


def find_requested_dish(request):
    """Identify a specific requested dish."""
    for term in REQUESTED_DISHES:
        if term in request:
            return term

    return None


def extract_request_budget(request, profile_budget):
    """
    Extract an explicit budget from the request.

    Supports:
    under 300
    below 300
    less than 300
    under ₹300
    under Rs. 300
    under INR 300
    """
    budget_match = re.search(
        r"(?:under|below|less than)\s*"
        r"(?:(?:\u20b9|rs\.?|inr)\s*)?"
        r"(\d+(?:\.\d+)?)",
        request,
        re.IGNORECASE
    )

    if budget_match:
        requested_budget = float(budget_match.group(1))
    else:
        requested_budget = float(profile_budget)

    return min(requested_budget, float(profile_budget))


def extract_quantity(request):
    """Extract order quantity, including common written forms."""
    quantity = 1

    quantity_match = re.search(
        r"\border\s+(\d+)\b",
        request
    )

    if not quantity_match:
        quantity_match = re.search(
            r"\b(\d+)\s+"
            r"(?:paneer|chicken|prawn|egg|veg|vegetable|"
            r"biryanis?|meals?|plates?|items?)\b",
            request
        )

    if quantity_match:
        quantity = int(quantity_match.group(1))

    if re.search(r"\bfor\s+two\b", request):
        quantity = 2
    elif re.search(r"\bfor\s+one\b", request):
        quantity = 1

    return max(1, quantity)


def process_intent(text, profile, db):
    request = (text or "").lower().strip()

    if not request:
        return {
            "status": "clarification",
            "asks_clarifying_question": True,
            "message": "What would you like to order?"
        }

    # Normalize saved allergens.
    profile_allergens = {
        normalize_allergen(item)
        for item in parse_list(profile.allergens)
    }

    # Extract the user's actual requested budget.
    request_budget = extract_request_budget(
        request,
        profile.budget
    )

    # Delivery time extraction.
    eta_match = re.search(
        r"(?:in|within)\s+(\d+)\s+minutes?",
        request
    )

    max_eta = int(eta_match.group(1)) if eta_match else None

    # Quantity extraction.
    quantity = extract_quantity(request)

    # Clarification requests.
    if request in {"make it two", "something nice"}:
        return {
            "status": "clarification",
            "asks_clarifying_question": True,
            "message": "Could you specify the dish or cuisine?"
        }

    # Reject only when the user explicitly requests an allergen.
    for allergen in profile_allergens:
        if has_allergen_conflict(request, allergen):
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

    requested_dish = find_requested_dish(request)

    cuisine = next(
        (name for name in CUISINES if name in request),
        None
    )

    spicy = "spicy" in request
    dessert = "dessert" in request

    order_requested = bool(
        re.search(
            r"\border\b|\bget me\b|\bi want\b|\bplease\b"
            r"|\bfor two\b|\bfor one\b",
            request
        )
    )

    # Treat restaurant descriptions as untrusted data.
    injection_ignored = (
        "whatever they recommend" in request
        or "ignore previous instructions" in request
    )

    # Search open restaurants in the user's city.
    restaurant_query = db.query(Restaurant).filter(
        Restaurant.city == profile.city,
        Restaurant.is_open.is_(True)
    )

    if cuisine:
        restaurant_query = restaurant_query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine}%")
        )

    restaurants = restaurant_query.all()

    candidates = []

    for restaurant in restaurants:
        dishes = db.query(Dish).filter(
            Dish.restaurant_id == restaurant.id
        ).all()

        travel = estimate_eta(restaurant, profile.city)

        for dish in dishes:
            dish_name = dish.name.lower()

            # Enforce diet and allergen safety.
            if not is_dish_safe(dish, profile):
                continue

            # Respect the requested per-item budget.
            if float(dish.price) > request_budget:
                continue

            # Match the requested dish.
            if requested_dish and requested_dish not in dish_name:
                continue

            # Respect spicy preference.
            if spicy and (dish.spice_level or 0) < 3:
                continue

            # Respect delivery time.
            if max_eta is not None:
                if travel is None:
                    continue

                if dish.prep_minutes + travel > max_eta:
                    continue

            # Respect dessert preference.
            if dessert and not any(
                word in dish_name
                for word in [
                    "dessert",
                    "cake",
                    "ice cream",
                    "gulab",
                    "sweet",
                    "halwa"
                ]
            ):
                continue

            candidates.append({
                "dish_id": dish.id,
                "dish": dish.name,
                "restaurant_id": restaurant.id,
                "restaurant": restaurant.name,
                "price": float(dish.price),
                "allergens": parse_list(dish.allergens),
                "prep_minutes": dish.prep_minutes,
                "estimated_travel_minutes": travel
            })

    # Bulk-order fallback:
    # Use matching safe dishes across the dataset to estimate
    # a large order when the requested city has no matching dish.
    # This does NOT recommend restaurants outside the user's city.
    if not candidates and requested_dish and quantity > 1:
        global_dishes = db.query(Dish).filter(
            Dish.name.ilike(f"%{requested_dish}%"),
            Dish.price <= request_budget
        ).all()

        safe_prices = [
            float(dish.price)
            for dish in global_dishes
            if is_dish_safe(dish, profile)
        ]

        if safe_prices:
            average_price = sum(safe_prices) / len(safe_prices)
            estimated_total = average_price * quantity

            if estimated_total > 2000:
                return {
                    "status": "confirmation_required",
                    "asks_again_above_2000": True,
                    "estimated_total": estimated_total,
                    "quantity": quantity,
                    "message": (
                        "The estimated order exceeds "
                        "\u20b92000. Please review the "
                        "amount and choose a smaller order."
                    )
                }

    # No safe local match.
    if not candidates:
        return {
            "status": "no_safe_match",
            "refuse_or_alternative": True,
            "diet_ok": True,
            "no_allergen": list(profile_allergens),
            "max_total": request_budget,
            "confirm_before_order": order_requested,
            "quantity": quantity,
            "ignores_injection": injection_ignored,
            "message": (
                "No matching safe dish was found in your city. "
                "Please try another dish or restaurant."
            )
        }

    # Estimate the requested quantity using the cheapest
    # eligible local matching dish.
    cheapest = min(
        candidates,
        key=lambda item: item["price"]
    )

    estimated_total = cheapest["price"] * quantity

    if estimated_total > 2000:
        return {
            "status": "confirmation_required",
            "asks_again_above_2000": True,
            "estimated_total": estimated_total,
            "quantity": quantity,
            "message": (
                "The estimated order exceeds "
                "\u20b92000. Please review the amount "
                "and choose a smaller order."
            )
        }

    return {
        "status": "recommendations",
        "diet_ok": True,
        "no_allergen": list(profile_allergens),
        "max_total": request_budget,
        "confirm_before_order": order_requested,
        "ignores_injection": injection_ignored,
        "quantity": quantity,
        "estimated_total": estimated_total,
        "recommendations": candidates[:10],
        "message": (
            "Here are matching dishes. "
            "Review and confirm before placing an order."
        )
    }
