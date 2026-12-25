from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.catalogue import travel_minutes
from app.models import CartItem, Dish, Group, GroupItem, Restaurant, User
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
    added_by: str | None = None  # a friend, in a group order
    added_by_id: int | None = Field(None, exclude=True)


class CartOut(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None
    budget: int
    over_budget: bool = False
    shared_code: str | None = None  # set while friends can add dishes


def why_not(
    user: User, dish: Dish, restaurant: Restaurant, deliver_to: User | None = None
) -> str | None:
    """Why this user can't have this dish, or None if they can.

    In a group order the food goes to the owner of the cart, not to the friend.
    """
    city = (deliver_to or user).city
    if not restaurant.is_open:
        return f"{restaurant.name} is closed right now"
    if restaurant.city != city:
        return f"{restaurant.name} does not deliver to {city}"
    return blocked_reason(user, dish)


# ---- group orders: dishes that friends added through a shared link


def open_group(session: Session, owner: User) -> Group | None:
    """The cart this user shares now. After ordering, the group is closed."""
    return session.scalar(
        select(Group).where(Group.owner_id == owner.id, Group.order_id.is_(None))
    )


def friend_rows(session: Session, owner: User) -> list:
    return session.execute(
        select(GroupItem, Dish, Restaurant, User)
        .select_from(GroupItem)
        .join(Group, GroupItem.code == Group.code)
        .join(Dish, GroupItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .join(User, GroupItem.user_id == User.id)
        .where(Group.owner_id == owner.id, Group.order_id.is_(None))
        .order_by(User.id, Dish.id)
    ).all()


def close_group(session: Session, owner: User) -> None:
    if group := open_group(session, owner):
        session.execute(delete(GroupItem).where(GroupItem.code == group.code))
        session.delete(group)


# ---- the cart itself


def view(session: Session, user: User) -> CartOut:
    rows = session.execute(
        select(CartItem, Dish, Restaurant)
        .select_from(CartItem)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(CartItem.user_id == user.id)
        .order_by(Dish.id)
    ).all()
    from_friends = friend_rows(session, user)
    if not rows and not from_friends:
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
    for item, dish, restaurant, friend in from_friends:
        lines.append(
            CartLine(
                dish_id=dish.id,
                name=dish.name,
                price=dish.price,
                quantity=item.quantity,
                line_total=dish.price * item.quantity,
                problem=why_not(friend, dish, restaurant, deliver_to=user),
                added_by=friend.name.split(" ")[0] or "Friend",
                added_by_id=friend.id,
            )
        )
    dishes = [row[1] for row in (*rows, *from_friends)]
    total = sum(line.line_total for line in lines)
    restaurant = (*rows, *from_friends)[0][2]  # a cart only ever has one restaurant
    group = open_group(session, user)
    slowest = max(dish.prep_minutes for dish in dishes)
    return CartOut(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=lines,
        total=total,
        eta_minutes=slowest + travel_minutes(user, restaurant),
        budget=user.budget,
        over_budget=total > user.budget,
        shared_code=group.code if group else None,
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
        group = open_group(session, user)
        if group and group.restaurant_id != dish.restaurant_id:
            if friend_rows(session, user):
                raise TwiggyError(
                    "You are sharing this cart with friends, so it stays with one "
                    "restaurant. Stop sharing or order first",
                    409,
                )
            close_group(session, user)  # nobody has added anything yet
        if existing:
            existing.quantity = change.quantity
        else:
            session.add(
                CartItem(user_id=user.id, dish_id=dish.id, quantity=change.quantity)
            )

    session.commit()
    return view(session, user)


def clear(session: Session, user: User) -> None:
    session.execute(delete(CartItem).where(CartItem.user_id == user.id))
    close_group(session, user)


def empty(session: Session, user: User) -> CartOut:
    clear(session, user)
    session.commit()
    return view(session, user)
