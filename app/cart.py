from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.catalogue import find_dish, travel_minutes
from app.models import CartItem, Dish, Group, GroupItem, Restaurant, User
from app.rules import TwiggyError, blocked_reason

LOWEST_BUDGET, HIGHEST_BUDGET = 50, 20000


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


class FriendOut(BaseModel):
    name: str
    done: bool  # pressed "I'm done"


class CartOut(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None
    budget: int
    over_budget: bool = False
    message: str | None = None  # what the AI should tell the user
    shared_code: str | None = None  # set while friends can add dishes
    friends: list[FriendOut] = []  # everyone who added something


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


def first_name(user: User) -> str:
    return user.name.split(" ")[0] or "Friend"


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


def own_items(session: Session, user: User) -> list[CartItem]:
    return list(session.scalars(select(CartItem).where(CartItem.user_id == user.id)))


def view(session: Session, user: User) -> CartOut:
    return describe(session, user, own_items(session, user), open_group(session, user))


def describe(
    session: Session, user: User, items: list[CartItem], group: Group | None
) -> CartOut:
    from_friends = friend_rows(session, user) if group else []
    if not items and not from_friends:
        return CartOut(budget=user.budget)

    lines, dishes = [], []
    for item in sorted(items, key=lambda item: item.dish_id):
        dish, restaurant = find_dish(session, user, item.dish_id)
        dishes.append(dish)
        lines.append(
            CartLine(
                dish_id=dish.id,
                name=dish.name,
                price=dish.price,
                quantity=item.quantity,
                line_total=dish.price * item.quantity,
                # Checked again here, because the profile may have changed
                problem=why_not(user, dish, restaurant),
            )
        )
    for item, dish, restaurant, friend in from_friends:
        dishes.append(dish)
        lines.append(
            CartLine(
                dish_id=dish.id,
                name=dish.name,
                price=dish.price,
                quantity=item.quantity,
                line_total=dish.price * item.quantity,
                problem=why_not(friend, dish, restaurant, deliver_to=user),
                added_by=first_name(friend),
                added_by_id=friend.id,
            )
        )
    # A cart only ever has one restaurant, so the last one is the right one
    total = sum(line.line_total for line in lines)
    slowest = max(dish.prep_minutes for dish in dishes)
    done = (group.done or []) if group else []
    friends = {friend.id: friend for *_, friend in from_friends}
    message = None
    if total > user.budget:
        message = (
            f"The cart is Rs {total - user.budget} over the budget of Rs {user.budget}. "
            "Tell the user, and ask if they want to remove a dish or go over budget. "
            "Don't remove anything before they choose."
        )
    return CartOut(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=lines,
        total=total,
        eta_minutes=slowest + travel_minutes(user, restaurant),
        budget=user.budget,
        over_budget=total > user.budget,
        message=message,
        shared_code=group.code if group else None,
        friends=[
            FriendOut(name=first_name(friend), done=friend.id in done)
            for friend in friends.values()
        ],
    )


def lock(session: Session, user: User) -> None:
    """Makes changes to one cart take turns, until the next commit.

    AI apps often add two dishes at the same moment. Without this, both see an empty
    cart, and it could end up with dishes from two restaurants.
    """
    session.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))


def set_quantity(session: Session, user: User, change: CartChange) -> CartOut:
    found = find_dish(session, user, change.dish_id)
    if found is None:
        raise TwiggyError(f"There is no dish {change.dish_id}", 404)
    dish, restaurant = found
    lock(session, user)
    items = own_items(session, user)
    existing = next((item for item in items if item.dish_id == dish.id), None)
    group = open_group(session, user)

    if change.quantity == 0:
        if existing:
            session.delete(existing)
            items.remove(existing)
    else:
        if problem := why_not(user, dish, restaurant):
            raise TwiggyError(f"Can't add {dish.name}: {problem}", 409)

        for item in items:
            _, other = find_dish(session, user, item.dish_id)
            if other.id != restaurant.id:
                raise TwiggyError(
                    f"Your cart has items from {other.name}, and an order can only come "
                    "from one restaurant. Nothing was changed. Order those first, or "
                    "remove them if you want to start a new cart",
                    409,
                )
        if group and group.restaurant_id != restaurant.id:
            if friend_rows(session, user):
                raise TwiggyError(
                    "You are sharing this cart with friends, so it stays with one "
                    "restaurant. Stop sharing or order first",
                    409,
                )
            close_group(session, user)  # nobody has added anything yet
            group = None
        if existing:
            existing.quantity = change.quantity
        else:
            new = CartItem(user_id=user.id, dish_id=dish.id, quantity=change.quantity)
            session.add(new)
            items.append(new)

    session.commit()
    return describe(session, user, items, group)


def change_budget(session: Session, user: User, rupees: int) -> CartOut:
    """Saves the new budget. The dishes stay in the cart, even if it is now too expensive."""
    if not LOWEST_BUDGET <= rupees <= HIGHEST_BUDGET:
        raise TwiggyError(
            f"The budget must be from Rs {LOWEST_BUDGET} to Rs {HIGHEST_BUDGET}. "
            f"It is still Rs {user.budget}"
        )
    user.budget = rupees
    session.commit()
    return view(session, user)


def clear(session: Session, user: User) -> None:
    session.execute(delete(CartItem).where(CartItem.user_id == user.id))
    close_group(session, user)


def empty(session: Session, user: User) -> CartOut:
    clear(session, user)
    session.commit()
    return CartOut(budget=user.budget)
