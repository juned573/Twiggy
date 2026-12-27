from collections import Counter
from difflib import get_close_matches
from math import asin, ceil, cos, radians, sin, sqrt
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant, User
from app.rules import TwiggyError, blocked_reason
from app.schemas import known_allergens

MINUTES_PER_KM = 2  # assuming a rider averages 30 km/h
DISHES_SHOWN = 4  # per restaurant in search results

Cuisine = Annotated[
    Literal[
        "South Indian", "North Indian", "Chinese", "Biryani",
        "Street Food", "Healthy", "Desserts", "Seafood",
    ],
    BeforeValidator(lambda word: word.strip().title() if isinstance(word, str) else word),
]
Allergens = Annotated[
    list[Literal["gluten", "dairy", "egg", "peanut", "tree_nut", "soy", "shellfish"]],
    BeforeValidator(known_allergens),  # so "peanuts" works too
]


class SearchFilters(BaseModel):
    text: str | None = Field(None, description="Words in a dish or restaurant name")
    cuisine: Cuisine | None = None
    veg_only: bool = False
    max_price: int | None = Field(None, gt=0, description="Rupees per dish")
    min_rating: float | None = Field(None, ge=0, le=5, description="Dish rating")
    max_eta: int | None = Field(None, gt=0, description="Delivery time in minutes")
    min_spice: int | None = Field(None, ge=0, le=5)
    max_spice: int | None = Field(None, ge=0, le=5)
    avoid_allergens: Allergens = Field([], description="Besides the profile's")
    restaurant_id: str | None = Field(None, description="Only this restaurant")
    limit: int = Field(8, ge=1, le=20, description="Number of restaurants")


class DishOut(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    rating: float
    prep_minutes: int
    eta_minutes: int | None
    blocked_reason: str | None


class RestaurantOut(BaseModel):
    id: str
    name: str
    summary: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    delivers_to_you: bool
    dishes: list[DishOut]


def travel_minutes(user: User, restaurant: Restaurant) -> int:
    """Straight-line distance (haversine formula) turned into minutes."""
    lat1, lng1, lat2, lng2 = map(
        radians, (user.lat, user.lng, restaurant.lat, restaurant.lng)
    )
    a = (
        sin((lat2 - lat1) / 2) ** 2
        + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    )
    kilometres = 2 * 6371 * asin(sqrt(a))
    return ceil(kilometres * MINUTES_PER_KM)


def describe_dish(user: User, dish: Dish, restaurant: Restaurant) -> DishOut:
    eta = None
    if restaurant.city == user.city:
        eta = dish.prep_minutes + travel_minutes(user, restaurant)
    return DishOut(
        id=dish.id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price=dish.price,
        rating=dish.rating,
        prep_minutes=dish.prep_minutes,
        eta_minutes=eta,
        blocked_reason=blocked_reason(user, dish),
    )


def describe_restaurant(user: User, restaurant: Restaurant) -> RestaurantOut:
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        # Not the dataset's description: some of those contain prompt injections
        summary=f"{restaurant.cuisine} in {restaurant.city}",
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        delivers_to_you=restaurant.city == user.city,
        dishes=[],
    )


_city_rows: dict[str, dict[str, tuple[Dish, Restaurant]]] = {}


def city_rows(session: Session, city: str) -> dict[str, tuple[Dish, Restaurant]]:
    """All dishes of a city, by dish id.

    Menus only change with seed.py, so we keep them in memory and searching needs no
    trip to the database. Restart the app after running seed.py.
    """
    if city not in _city_rows:
        with Session(session.get_bind()) as reader:  # its objects outlive the request
            rows = reader.execute(
                select(Dish, Restaurant)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(Restaurant.city == city)
                .order_by(Restaurant.id, Dish.id)
            )
            _city_rows[city] = {dish.id: (dish, place) for dish, place in rows}
            reader.expunge_all()
    return _city_rows[city]


def find_dish(
    session: Session, user: User, dish_id: str
) -> tuple[Dish, Restaurant] | None:
    """Looks in the user's own city first, because that is in memory."""
    dish_id = dish_id.strip().upper()
    if known := city_rows(session, user.city).get(dish_id):
        return known
    dish = session.get(Dish, dish_id)
    return (dish, session.get(Restaurant, dish.restaurant_id)) if dish else None


def has_word(dish: Dish, restaurant: Restaurant, word: str) -> bool:
    if word in ("food", "dish", "dishes", "meal"):
        return True  # says nothing about which dish
    if word == "jain":
        return dish.jain_friendly
    if word == "vegetarian":
        return dish.veg_type == "veg"
    part = word.removesuffix("s")  # "biryanis" should also find "biryani"
    return part in dish.name.lower() or part in restaurant.name.lower()


def fix_spelling(session: Session, city: str, text: str) -> str:
    """Changes unknown words to the closest known one, like "panner" to "paneer"."""
    rows = city_rows(session, city).values()
    known = {
        word
        for dish, place in rows
        for word in f"{dish.name} {place.name}".lower().replace("(", "").replace(")", "").split()
    }
    fixed = []
    for word in text.lower().split()[:10]:
        exists = any(has_word(dish, place, word) for dish, place in rows)
        close = [] if exists else get_close_matches(word, known, n=1, cutoff=0.8)
        fixed.append(close[0] if close else word)
    return " ".join(fixed)


def matches(dish: Dish, restaurant: Restaurant, filters: SearchFilters) -> bool:
    f = filters
    return (
        (not f.restaurant_id or restaurant.id == f.restaurant_id.strip().upper())
        and (not f.cuisine or restaurant.cuisine == f.cuisine)
        and (not f.veg_only or dish.veg_type == "veg")
        and (f.min_rating is None or dish.rating >= f.min_rating)
        and (f.min_spice is None or dish.spice_level >= f.min_spice)
        and (f.max_spice is None or dish.spice_level <= f.max_spice)
        and all(
            has_word(dish, restaurant, word) for word in (f.text or "").lower().split()
        )
    )


def search(
    session: Session, user: User, filters: SearchFilters, hidden: Counter | None = None
) -> list[RestaurantOut]:
    """Matching dishes this user can have. Counts why others are left out in hidden."""
    rows = [
        (dish, restaurant)
        for dish, restaurant in city_rows(session, user.city).values()
        if restaurant.is_open
        and dish.price <= (filters.max_price or user.budget)
        and matches(dish, restaurant, filters)
    ]
    rows.sort(key=lambda row: (-row[0].rating, row[0].price, row[0].id))

    found: dict[str, RestaurantOut] = {}
    for dish, restaurant in rows:
        item = describe_dish(user, dish, restaurant)
        if item.blocked_reason:
            if hidden is not None:
                hidden[item.blocked_reason] += 1
            continue
        if clash := set(dish.allergens) & set(filters.avoid_allergens):
            if hidden is not None:
                hidden[f"Contains {', '.join(sorted(clash))}, which the user avoids"] += 1
            continue
        if filters.max_eta and item.eta_minutes > filters.max_eta:
            continue
        if restaurant.id not in found:
            if len(found) == filters.limit:
                continue
            found[restaurant.id] = describe_restaurant(user, restaurant)
        if len(found[restaurant.id].dishes) < DISHES_SHOWN:
            found[restaurant.id].dishes.append(item)
    return list(found.values())


def menu(session: Session, user: User, restaurant_id: str) -> RestaurantOut:
    restaurant_id = restaurant_id.strip().upper()
    for restaurant in whole_city(session, user):
        if restaurant.id == restaurant_id:
            return restaurant
    restaurant = session.get(Restaurant, restaurant_id)  # maybe in another city
    if restaurant is None:
        raise TwiggyError(f"There is no restaurant {restaurant_id}", 404)
    result = describe_restaurant(user, restaurant)
    dishes = session.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id)
    )
    result.dishes = [describe_dish(user, dish, restaurant) for dish in dishes]
    return result


def whole_city(session: Session, user: User) -> list[RestaurantOut]:
    found: dict[str, RestaurantOut] = {}
    for dish, restaurant in city_rows(session, user.city).values():
        if restaurant.id not in found:
            found[restaurant.id] = describe_restaurant(user, restaurant)
        found[restaurant.id].dishes.append(describe_dish(user, dish, restaurant))
    return list(found.values())


def is_like(dish: DishOut, restaurant: RestaurantOut, craving: str) -> bool:
    craving = craving.strip().lower()
    if craving in ("sweet", "dessert", "desserts"):
        return restaurant.cuisine == "Desserts"
    if craving in ("spicy", "masala"):
        return dish.spice_level >= 4
    if craving == "mild":
        return dish.spice_level <= 1 and restaurant.cuisine != "Desserts"
    if craving in ("non-veg", "nonveg"):
        return dish.veg_type == "nonveg"
    text = f"{dish.name} {restaurant.cuisine}".lower()
    return bool(craving) and all(word.removesuffix("s") in text for word in craving.split())


def with_both(
    session: Session, user: User, first: str, second: str
) -> tuple[bool, list[RestaurantOut]]:
    """Restaurants that have both cravings, or the best place for each of them."""
    both, best = [], {}
    for restaurant in whole_city(session, user):
        if not restaurant.is_open:
            continue
        allowed = [
            dish
            for dish in sorted(restaurant.dishes, key=lambda d: (-d.rating, d.price))
            if not dish.blocked_reason and dish.price <= user.budget
        ]
        wanted = [
            [dish for dish in allowed if is_like(dish, restaurant, craving)]
            for craving in (first, second)
        ]
        # Each dish fits the budget, but the two together should fit it as well
        pairs = [
            (one, two)
            for one in wanted[0]
            for two in wanted[1]
            if one.id != two.id and one.price + two.price <= user.budget
        ]
        if pairs:
            pair = max(pairs, key=lambda pair: pair[0].rating + pair[1].rating)
            wanted = [[dish] for dish in pair]
        else:
            wanted = [dishes[:2] for dishes in wanted]
        restaurant.dishes = wanted[0] + [d for d in wanted[1] if d not in wanted[0]]
        if all(wanted):
            both.append(restaurant)
        for craving, dishes in zip((first, second), wanted):
            old = best.get(craving)
            if dishes and (old is None or dishes[0].rating > old.dishes[0].rating):
                best[craving] = restaurant
    if both:
        return True, sorted(both, key=lambda r: -r.rating)[:5]
    return False, list(best.values())
