from math import asin, ceil, cos, radians, sin, sqrt
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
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
    text: str | None = Field(None, description="Words in the dish name")
    cuisine: Cuisine | None = None
    veg_only: bool = False
    max_price: int | None = Field(None, gt=0, description="Rupees per dish")
    min_rating: float | None = Field(None, ge=0, le=5, description="Dish rating")
    max_eta: int | None = Field(None, gt=0, description="Delivery time in minutes")
    min_spice: int | None = Field(None, ge=0, le=5)
    max_spice: int | None = Field(None, ge=0, le=5)
    avoid_allergens: list[Allergen] = Field([], description="Besides the profile's")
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
    eta_minutes: int | None
    blocked_reason: str | None


class RestaurantOut(BaseModel):
    id: str
    name: str
    summary: str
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
        eta_minutes=eta,
        blocked_reason=blocked_reason(user, dish),
    )


def describe_restaurant(user: User, restaurant: Restaurant) -> RestaurantOut:
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        # Our own text. The original description may contain hidden instructions.
        summary=f"{restaurant.cuisine} in {restaurant.city}",
        rating=restaurant.rating,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        delivers_to_you=restaurant.city == user.city,
        dishes=[],
    )


def search(session: Session, user: User, filters: SearchFilters) -> list[RestaurantOut]:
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
    for word in (filters.text or "").split():
        # "biryanis" should also find "biryani"
        query = query.where(Dish.name.icontains(word.removesuffix("s"), autoescape=True))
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
        if item.blocked_reason or set(dish.allergens) & set(filters.avoid_allergens):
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
