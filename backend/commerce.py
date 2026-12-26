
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

# Approximate city reference coordinates.
# Replace with the user's saved delivery coordinates
# when address/location support is implemented.
CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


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

    if not center or restaurant.lat is None or restaurant.lng is None:
        return None

    distance = calculate_distance_km(
        restaurant.lat,
        restaurant.lng,
        center[0],
        center[1]
    )

    # Approximate average travel speed: 20 km/hour.
    travel_minutes = math.ceil(distance / 20 * 60)

    return travel_minutes


@router.get("/restaurants")
def search_restaurants(
    cuisine: str | None = None,
    veg: bool | None = None,
    max_price: float | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(Restaurant).filter(
        Restaurant.city == user.city,
        Restaurant.is_open == True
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

        safe_dishes = [
            dish for dish in dishes
            if is_dish_safe(dish, user)
            and dish.price <= user.budget
            and (
                max_price is None
                or dish.price <= max_price
            )
            and (
                veg is None
                or (dish.veg_type == "veg") == veg
            )
        ]

        if not safe_dishes:
            continue

        travel_minutes = estimate_eta(
            restaurant, user.city
        )

        if max_eta is not None and travel_minutes is not None:
            if not any(
                dish.prep_minutes + travel_minutes <= max_eta
                for dish in safe_dishes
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
            "eligible_dishes_count": len(safe_dishes)
        })

    return {
        "count": len(results),
        "restaurants": results
    }


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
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

    dishes = db.query(Dish).filter(
        Dish.restaurant_id == restaurant_id
    ).all()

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
                and dish.price <= user.budget
            }
            for dish in dishes
        ]
    }
