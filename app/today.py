"""Food ideas that fit the time of day and the weather in the user's city."""

import logging
import time
from datetime import datetime, timedelta, timezone

import httpx2 as httpx
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import CurrentUser, SessionDep
from app.catalogue import city_rows
from app.models import User
from app.rules import blocked_reason

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

INDIA = timezone(timedelta(hours=5, minutes=30))
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"  # free, needs no key
KEEP_FOR = 30 * 60  # seconds before we ask for the weather again
HOT, COLD = 32, 18  # degrees Celsius
RAINY = {*range(51, 68), *range(80, 83), *range(95, 100)}  # WMO weather codes

FOODS = {
    "rainy": ["Pav Bhaji", "Vada Pav", "Veg Manchurian", "Masala Dosa"],
    "hot": ["Fruit Custard", "Bhel Puri", "Lemon Rice", "Sprouts Chaat"],
    "cold": ["Dal Makhani", "Rogan Josh", "Gulab Jamun", "Aloo Paratha"],
    "morning": ["Idli Sambar", "Masala Dosa", "Rava Upma", "Aloo Paratha"],
    "afternoon": ["Veg Thali", "Veg Dum Biryani", "Chole Bhature", "Butter Chicken"],
    "evening": ["Pani Puri", "Bhel Puri", "Dabeli", "Chicken Kathi Roll"],
    "night": [
        "Hyderabadi Chicken Biryani",
        "Paneer Butter Masala",
        "Butter Chicken",
        "Veg Hakka Noodles",
    ],
}


class Today(BaseModel):
    part_of_day: str  # morning, afternoon, evening or night
    weather: str | None  # rainy, hot, cold, or None if nothing special
    temperature: int | None
    foods: list[str]


_saved: dict[str, tuple[float, dict | None]] = {}  # city -> (when, weather)


def current_weather(city: str, lat: float, lng: float) -> dict | None:
    """Sends only the middle of the city, never anything about the user."""
    when, weather = _saved.get(city, (float("-inf"), None))
    if time.monotonic() - when < KEEP_FOR:
        return weather
    try:
        reply = httpx.get(
            WEATHER_URL,
            params={
                "latitude": round(lat, 2),
                "longitude": round(lng, 2),
                "current": "temperature_2m,weather_code",
            },
            timeout=3,
        )
        weather = reply.raise_for_status().json()["current"]
    except (httpx.HTTPError, KeyError, ValueError):
        logger.warning("No weather for %s", city)
        weather = None  # the time of day still works
    _saved[city] = (time.monotonic(), weather)
    return weather


def part_of_day(hour: int) -> str:
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 16:
        return "afternoon"
    if 16 <= hour < 19:
        return "evening"
    return "night"


def ideas(hour: int, weather: dict | None) -> Today:
    now, kind, temperature = part_of_day(hour), None, None
    if weather:
        temperature = round(weather["temperature_2m"])
        if weather["weather_code"] in RAINY:
            kind = "rainy"
        elif temperature >= HOT:
            kind = "hot"
        elif temperature <= COLD:
            kind = "cold"
    foods = FOODS.get(kind, []) + FOODS[now]
    return Today(
        part_of_day=now,
        weather=kind,
        temperature=temperature,
        foods=list(dict.fromkeys(foods)),  # each food once, in this order
    )


def for_user(session: Session, user: User) -> Today:
    """Ideas for this moment, without food that this user can't have."""
    today = ideas(
        datetime.now(INDIA).hour, current_weather(user.city, user.lat, user.lng)
    )
    allowed = [
        dish.name
        for dish, restaurant in city_rows(session, user.city).values()
        if restaurant.is_open
        and dish.price <= user.budget
        and not blocked_reason(user, dish)
    ]
    today.foods = [
        food for food in today.foods if any(name.startswith(food) for name in allowed)
    ]
    return today


def in_words(city: str, today: Today) -> str:
    parts = [f"It is a {today.weather or ''} {today.part_of_day} in {city}".replace("  ", " ")]
    if today.temperature is not None:
        parts.append(f"{today.temperature}°C")
    if today.foods:
        foods = ", ".join(today.foods[:5])
        parts.append(f"only if they ask what suits the weather or time: {foods}")
    return ", ".join(parts)


@router.get("/today")
def suggestions_for_now(user: CurrentUser, session: SessionDep) -> Today:
    return for_user(session, user)
