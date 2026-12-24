import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal
from app.models import Dish, Restaurant

FOLDER = Path("data/raw/twiggy_genie_v1")
BATCH_SIZE = 500


def load(session, model, filename):
    rows = json.loads((FOLDER / filename).read_text(encoding="utf-8-sig"))

    for start in range(0, len(rows), BATCH_SIZE):
        statement = insert(model).values(rows[start : start + BATCH_SIZE])
        # If the id already exists, update that row instead of failing
        new_values = {
            column.name: statement.excluded[column.name]
            for column in model.__table__.columns
            if column.name != "id"
        }
        session.execute(
            statement.on_conflict_do_update(index_elements=["id"], set_=new_values)
        )


with SessionLocal() as session:
    load(session, Restaurant, "restaurants.json")  # first, because dishes need them
    load(session, Dish, "dishes.json")
    session.commit()

    print("Restaurants:", session.scalar(select(func.count()).select_from(Restaurant)))
    print("Dishes:", session.scalar(select(func.count()).select_from(Dish)))
    closed = select(func.count()).where(Restaurant.is_open.is_(False))
    print("Closed restaurants:", session.scalar(closed))
