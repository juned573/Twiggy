from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalogue import travel_minutes
from app.models import CartItem, Dish, Restaurant, User
from app.rules import TwiggyError, blocked_reason


class CartChange(BaseModel):
    dish_id: str
    quantity: int = Field(1, ge=0, le=50, description="New quantity. 0 removes it")


class CartLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    line_total: int
    problem: str | None


class CartOut(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None
    budget: int
    over_budget: bool = False


def why_not(user: User, dish: Dish, restaurant: Restaurant) -> str | None:
    """Why this dish can't be ordered, or None if it can."""
    if not restaurant.is_open:
        return f"{restaurant.name} is closed right now"
    if restaurant.city != user.city:
        return f"{restaurant.name} does not deliver to {user.city}"
    return blocked_reason(user, dish)


def view(session: Session, user: User) -> CartOut:
    rows = session.execute(
        select(CartItem, Dish, Restaurant)
        .select_from(CartItem)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(CartItem.user_id == user.id)
        .order_by(Dish.id)
    ).all()
    if not rows:
        return CartOut(budget=user.budget)

    lines = [
        CartLine(
            dish_id=dish.id,
            name=dish.name,
            price=dish.price,
            quantity=item.quantity,
            line_total=dish.price * item.quantity,
            # Checked again here, because the profile may have changed
            problem=why_not(user, dish, restaurant),
        )
        for item, dish, restaurant in rows
    ]
    total = sum(line.line_total for line in lines)
    restaurant = rows[0][2]  # a cart only ever has one restaurant
    slowest = max(dish.prep_minutes for _, dish, _ in rows)
    return CartOut(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=lines,
        total=total,
        eta_minutes=slowest + travel_minutes(user, restaurant),
        budget=user.budget,
        over_budget=total > user.budget,
    )


def set_quantity(session: Session, user: User, change: CartChange) -> CartOut:
    dish = session.get(Dish, change.dish_id.strip().upper())
    if dish is None:
        raise TwiggyError(f"There is no dish {change.dish_id}", 404)
    existing = session.get(CartItem, (user.id, dish.id))

    if change.quantity == 0:
        if existing:
            session.delete(existing)
    else:
        problem = why_not(user, dish, session.get(Restaurant, dish.restaurant_id))
        if problem:
            raise TwiggyError(f"Can't add {dish.name}: {problem}", 409)

        other = session.scalar(
            select(Restaurant.name)
            .join(Dish, Dish.restaurant_id == Restaurant.id)
            .join(CartItem, CartItem.dish_id == Dish.id)
            .where(CartItem.user_id == user.id, Restaurant.id != dish.restaurant_id)
            .limit(1)
        )
        if other:
            raise TwiggyError(
                f"Your cart has items from {other}. Remove them first, because "
                "an order can only come from one restaurant",
                409,
            )
        if existing:
            existing.quantity = change.quantity
        else:
            session.add(
                CartItem(user_id=user.id, dish_id=dish.id, quantity=change.quantity)
            )

    session.commit()
    return view(session, user)