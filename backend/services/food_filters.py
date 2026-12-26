
import json


def is_dish_safe(dish, user):
    diet = user.diet.lower()

    allergens = json.loads(user.allergens or "[]")
    allergens = {a.strip().lower() for a in allergens}

    dish_allergens = json.loads(dish.allergens or "[]")
    dish_allergens = {
        a.strip().lower() for a in dish_allergens
    }

    # Allergen protection
    if allergens.intersection(dish_allergens):
        return False

    # Diet protection
    if diet == "veg":
        if dish.veg_type != "veg":
            return False

    elif diet == "jain":
        if not dish.jain_friendly:
            return False

    elif diet == "eggetarian":
        if dish.veg_type not in ("veg", "egg"):
            return False

    elif diet == "nonveg":
        pass

    else:
        return False

    return True
