from collections import Counter
from math import asin, ceil, cos, radians, sin, sqrt
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Dish, Restaurant, User
from app.rules import TwiggyError, blocked_reason

MINUTES_PER_KM = 2  # our assumption: a rider averages 30 km/h
DISHES_SHOWN = 4  # per restaurant in search results

Cuisine = Literal[
    "South Indian", "North Indian", "Chinese", "Biryani",
    "Street Food", "Healthy", "Desserts", "Seafood",
]
Allergen = Literal["gluten", "dairy", "egg", "peanut", "tree_nut", "soy", "shellfish"]


class SearchFilters(BaseModel):
    text: str | None = Field(None, description="Words in a dish or restaurant name")
    cuisine: Cuisine | None = None
    veg_only: bool = False
    max_price: int | None = Field(None, gt=0, description="Rupees per dish")
    min_rating: float | None = Field(None, ge=0, le=5, description="Dish rating")
    max_eta: int | None = Field(None, gt=0, description="Delivery time in minutes")
    min_spice: int | None = Field(None, ge=0, le=5)
    max_spice: int | None = Field(None, ge=0, le=5)
    avoid_allergens: list[Allergen] = Field([], description="Besides the profile's")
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
        # Our own text. The original description may contain hidden instructions.
        summary=f"{restaurant.cuisine} in {restaurant.city}",
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        delivers_to_you=restaurant.city == user.city,
        dishes=[],
    )


def search(
    session: Session, user: User, filters: SearchFilters, hidden: Counter | None = None
) -> list[RestaurantOut]:
    """Matching dishes this user can have. Counts why others are left out in hidden."""
    query = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(
            Restaurant.city == user.city,
            Restaurant.is_open.is_(True),
            Dish.price <= (filters.max_price or user.budget),
        )
        .order_by(Dish.rating.desc(), Dish.price, Dish.id)
    )
    for word in (filters.text or "").lower().split():
        if word in ("food", "dish", "dishes", "meal"):
            continue  # says nothing about which dish
        if word == "jain":
            query = query.where(Dish.jain_friendly.is_(True))
            continue
        if word == "vegetarian":
            query = query.where(Dish.veg_type == "veg")
            continue
        # "biryanis" should also find "biryani"
        part = word.removesuffix("s")
        query = query.where(
            or_(
                Dish.name.icontains(part, autoescape=True),
                Restaurant.name.icontains(part, autoescape=True),
            )
        )
    if filters.restaurant_id:
        query = query.where(Restaurant.id == filters.restaurant_id.strip().upper())
    if filters.cuisine:
        query = query.where(Restaurant.cuisine == filters.cuisine)
    if filters.veg_only:
        query = query.where(Dish.veg_type == "veg")
    if filters.min_rating is not None:
        query = query.where(Dish.rating >= filters.min_rating)
    if filters.min_spice is not None:
        query = query.where(Dish.spice_level >= filters.min_spice)
    if filters.max_spice is not None:
        query = query.where(Dish.spice_level <= filters.max_spice)

    found: dict[str, RestaurantOut] = {}
    for dish, restaurant in session.execute(query):
        item = describe_dish(user, dish, restaurant)
        if item.blocked_reason:
            if hidden is not None:
                hidden[item.blocked_reason] += 1
            continue
        if set(dish.allergens) & set(filters.avoid_allergens):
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
    restaurant = session.get(Restaurant, restaurant_id.strip().upper())
    if restaurant is None:
        raise TwiggyError(f"There is no restaurant {restaurant_id}", 404)
    result = describe_restaurant(user, restaurant)
    dishes = session.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id)
    )
    result.dishes = [describe_dish(user, dish, restaurant) for dish in dishes]
    return result


_city_rows: dict[str, list[tuple[Dish, Restaurant]]] = {}


def city_rows(session: Session, city: str) -> list[tuple[Dish, Restaurant]]:
    """All dishes of a city. Menus only change with seed.py, so we keep them in memory.

    Restart the app after running seed.py.
    """
    if city not in _city_rows:
        with Session(session.get_bind()) as reader:  # its objects outlive the request
            _city_rows[city] = [
                (dish, restaurant)
                for dish, restaurant in reader.execute(
                    select(Dish, Restaurant)
                    .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                    .where(Restaurant.city == city)
                    .order_by(Restaurant.id, Dish.id)
                )
            ]
            reader.expunge_all()
    return _city_rows[city]


def whole_city(session: Session, user: User) -> list[RestaurantOut]:
    """Every restaurant and dish in the user's city, for the website."""
    found: dict[str, RestaurantOut] = {}
    for dish, restaurant in city_rows(session, user.city):
        if restaurant.id not in found:
            found[restaurant.id] = describe_restaurant(user, restaurant)
        found[restaurant.id].dishes.append(describe_dish(user, dish, restaurant))
    return list(found.values())


def is_like(dish: DishOut, restaurant: RestaurantOut, craving: str) -> bool:
    """Does this dish match a taste, a cuisine or words from a dish name?"""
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
        matches = [
            [dish for dish in allowed if is_like(dish, restaurant, craving)][:2]
            for craving in (first, second)
        ]
        restaurant.dishes = matches[0] + [d for d in matches[1] if d not in matches[0]]
        if all(matches):
            both.append(restaurant)
        for craving, dishes in zip((first, second), matches):
            old = best.get(craving)
            if dishes and (old is None or dishes[0].rating > old.dishes[0].rating):
                best[craving] = restaurant
    if both:
        return True, sorted(both, key=lambda r: -r.rating)[:5]
    return False, list(best.values())
