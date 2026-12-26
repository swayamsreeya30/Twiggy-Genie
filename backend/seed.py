
import json
from pathlib import Path

from backend.database import Base, engine, SessionLocal
from backend.models import Restaurant, Dish

DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "dataset"
    / "twiggy_genie_v1"
)


def seed_database():
    restaurants_file = DATA_DIR / "restaurants.json"
    dishes_file = DATA_DIR / "dishes.json"

    with open(restaurants_file, encoding="utf-8") as f:
        restaurants = json.load(f)

    with open(dishes_file, encoding="utf-8") as f:
        dishes = json.load(f)

    Base.metadata.create_all(bind=engine)

    db = SessionLocal()

    try:
        db.query(Dish).delete()
        db.query(Restaurant).delete()

        for item in restaurants:
            db.add(Restaurant(**item))

        for item in dishes:
            dish = item.copy()
            dish["allergens"] = json.dumps(
                dish.get("allergens", [])
            )
            db.add(Dish(**dish))

        db.commit()

        print("Dataset imported successfully!")
        print("Restaurants:", db.query(Restaurant).count())
        print("Dishes:", db.query(Dish).count())

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
