
import math

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Restaurant, Dish, User
from backend.dependencies import get_current_user
from backend.services.food_filters import is_dish_safe

router = APIRouter(
    prefix="/api",
    tags=["Commerce"]
)

CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2706),
    "Pune": (18.5204, 73.8567),
}

SPICY_MIN_LEVEL = 4


def calculate_distance_km(lat1, lon1, lat2, lon2):
    radius = 6371

    lat1 = math.radians(lat1)
    lat2 = math.radians(lat2)

    dlat = lat2 - lat1
    dlon = math.radians(lon2 - lon1)

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return radius * 2 * math.asin(math.sqrt(a))


def estimate_eta(restaurant, city):
    center = CITY_CENTERS.get(city)

    if center is None or restaurant.lat is None or restaurant.lng is None:
        return None

    distance = calculate_distance_km(
        restaurant.lat,
        restaurant.lng,
        center[0],
        center[1]
    )

    return math.ceil(distance / 20 * 60)


def dish_matches_filters(
    dish,
    user,
    veg=None,
    jain=None,
    spicy=None,
    max_price=None
):
    if not is_dish_safe(dish, user):
        return False

    if dish.price is None or dish.price > user.budget:
        return False

    if max_price is not None and dish.price > max_price:
        return False

    if veg is not None and (dish.veg_type == "veg") != veg:
        return False

    if jain is not None and bool(dish.jain_friendly) != jain:
        return False

    spice_level = dish.spice_level or 0

    if spicy is True and spice_level < SPICY_MIN_LEVEL:
        return False

    if spicy is False and spice_level >= SPICY_MIN_LEVEL:
        return False

    return True


@router.get("/restaurants")
def search_restaurants(
    cuisine: str | None = None,
    veg: bool | None = None,
    jain: bool | None = None,
    spicy: bool | None = None,
    max_price: float | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    # Jain food is vegetarian by definition for this dataset.
    if jain is True:
        veg = True

    query = db.query(Restaurant).filter(
        Restaurant.city == user.city,
        Restaurant.is_open.is_(True)
    )

    if cuisine:
        query = query.filter(
            Restaurant.cuisine.ilike(f"%{cuisine}%")
        )

    if min_rating is not None:
        query = query.filter(
            Restaurant.rating >= min_rating
        )

    restaurants = query.all()
    results = []

    for restaurant in restaurants:
        dishes = db.query(Dish).filter(
            Dish.restaurant_id == restaurant.id
        ).all()

        matching_dishes = [
            dish for dish in dishes
            if dish_matches_filters(
                dish=dish,
                user=user,
                veg=veg,
                jain=jain,
                spicy=spicy,
                max_price=max_price
            )
        ]

        if not matching_dishes:
            continue

        travel_minutes = estimate_eta(restaurant, user.city)

        if max_eta is not None and travel_minutes is not None:
            if not any(
                (dish.prep_minutes or 0) + travel_minutes <= max_eta
                for dish in matching_dishes
            ):
                continue

        results.append({
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "is_open": restaurant.is_open,
            "delivery_travel_minutes": travel_minutes,
            "eligible_dishes_count": len(matching_dishes)
        })

    # Stable ordering: better-rated restaurants appear first.
    results.sort(
        key=lambda item: (
            -(item["rating"] or 0),
            item["name"].casefold(),
            item["id"]
        )
    )

    return {
        "count": len(results),
        "restaurants": results
    }


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    veg: bool | None = None,
    jain: bool | None = None,
    spicy: bool | None = None,
    max_price: float | None = Query(default=None, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    restaurant = db.query(Restaurant).filter(
        Restaurant.id == restaurant_id
    ).first()

    if not restaurant:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found"
        )

    if jain is True:
        veg = True

    dishes = db.query(Dish).filter(
        Dish.restaurant_id == restaurant_id
    ).all()

    matching_dishes = [
        dish for dish in dishes
        if dish_matches_filters(
            dish=dish,
            user=user,
            veg=veg,
            jain=jain,
            spicy=spicy,
            max_price=max_price
        )
    ]

    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "is_open": restaurant.is_open
        },
        "dishes": [
            {
                "id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "price": dish.price,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating,
                "eligible": is_dish_safe(dish, user)
                and dish.price is not None
                and dish.price <= user.budget
            }
            for dish in matching_dishes
        ]
    }
