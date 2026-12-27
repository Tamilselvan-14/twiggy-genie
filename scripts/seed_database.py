import json
import sys
from pathlib import Path

# Ensure project root is on sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.database.session import Base, SessionLocal, engine
from backend.app.models.models import Dish, Restaurant

DATA_DIR = ROOT_DIR / "data" / "twiggy_genie_v1"


def seed_database(create_tables: bool = True) -> dict:
    if create_tables:
        from backend.app.database.session import initialize_schema
        initialize_schema()

    restaurants_path = DATA_DIR / "restaurants.json"
    dishes_path = DATA_DIR / "dishes.json"

    with open(restaurants_path, encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with open(dishes_path, encoding="utf-8") as f:
        dishes_data = json.load(f)

    db = SessionLocal()
    try:
        existing_r_ids = {r[0] for r in db.query(Restaurant.id).all()}
        inserted_r = 0
        for item in restaurants_data:
            if item["id"] not in existing_r_ids:
                db.add(
                    Restaurant(
                        id=item["id"],
                        name=item["name"],
                        city=item["city"],
                        cuisine=item["cuisine"],
                        description=item.get("description", ""),
                        lat=float(item["lat"]),
                        lng=float(item["lng"]),
                        rating=float(item["rating"]),
                        open_hours=item["open_hours"],
                        is_open=bool(item["is_open"]),
                        price_band=int(item["price_band"]),
                    )
                )
                inserted_r += 1
        db.flush()

        existing_d_ids = {d[0] for d in db.query(Dish.id).all()}
        inserted_d = 0
        for item in dishes_data:
            if item["id"] not in existing_d_ids:
                db.add(
                    Dish(
                        id=item["id"],
                        restaurant_id=item["restaurant_id"],
                        name=item["name"],
                        veg_type=item["veg_type"],
                        jain_friendly=bool(item["jain_friendly"]),
                        spice_level=int(item["spice_level"]),
                        allergens=list(item.get("allergens") or []),
                        price=int(item["price"]),
                        prep_minutes=int(item["prep_minutes"]),
                        rating=float(item["rating"]),
                    )
                )
                inserted_d += 1

        db.commit()
        total_r = db.query(Restaurant).count()
        total_d = db.query(Dish).count()
        return {
            "inserted_restaurants": inserted_r,
            "inserted_dishes": inserted_d,
            "total_restaurants": total_r,
            "total_dishes": total_d,
        }
    finally:
        db.close()


if __name__ == "__main__":
    summary = seed_database()
    print(f"Database seeded: {summary}")
