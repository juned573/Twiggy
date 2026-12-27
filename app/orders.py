import hashlib
import json
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import cart
from app.catalogue import find_dish
from app.models import (
    CartItem,
    Confirmation,
    Group,
    GroupItem,
    Order,
    OrderItem,
    Restaurant,
    User,
)
from app.rules import TwiggyError

CONFIRMATION_LIFETIME = timedelta(minutes=10)
HIGH_VALUE = 2000  # above this, or above the budget, the user must say yes twice
SECOND = "second-"  # marks the ID given out for that second yes

# The simulator: seconds after ordering when each stage starts, latest first
STAGES = [
    ("DELIVERED", 240),
    ("OUT_FOR_DELIVERY", 150),
    ("PREPARING", 90),
    ("ACCEPTED", 20),
    ("PLACED", 0),
]
CAN_CANCEL = {"PLACED", "ACCEPTED"}  # before cooking starts
CANCEL_SECONDS = dict(STAGES)["PREPARING"]
FINISHED = {"DELIVERED", "CANCELLED"}


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    cart: cart.CartOut
    address: str
    message: str


class PlaceOrder(BaseModel):
    confirmation_id: str


class OrderLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int


class PersonOut(BaseModel):
    """One person's part of a group order."""

    name: str
    items: list[OrderLine]
    total: int
    user_id: int = Field(exclude=True)


class OrderOut(BaseModel):
    id: str
    status: str
    restaurant_name: str
    items: list[OrderLine]
    total: int
    address: str
    eta_minutes: int
    placed_at: datetime
    can_cancel: bool
    seconds_to_cancel: int
    age_seconds: int
    people: list[PersonOut] = []  # who ordered what, only in a group order


class PlaceResult(BaseModel):
    placed: bool
    message: str
    confirmation_id: str | None = None  # only when a second yes is needed
    over_budget_by: int = 0  # rupees, when that is why we ask again
    order: OrderOut | None = None


def now() -> datetime:
    return datetime.now(timezone.utc)


def checked_cart(session: Session, user: User) -> cart.CartOut:
    if not user.choices_made:
        raise TwiggyError("Choose your diet and allergies in your profile first", 409)
    if not user.address:
        raise TwiggyError("Add a delivery address in your profile first", 409)
    basket = cart.view(session, user)
    if not basket.items:
        raise TwiggyError("The cart is empty", 409)
    problems = [f"{line.name}: {line.problem}" for line in basket.items if line.problem]
    if problems:
        raise TwiggyError("Remove these first. " + "; ".join(problems), 409)
    return basket


def fingerprint(user: User, basket: cart.CartOut, prefix: str = "") -> str:
    """Changes if any dish, price, quantity or the address changes.

    A second yes was for "Rs 50 over budget", so there the budget counts too.
    """
    lines = [[line.dish_id, line.price, line.quantity] for line in basket.items]
    facts = [user.address, lines]
    if prefix == SECOND:
        facts.append(user.budget)
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def new_confirmation(
    session: Session, user: User, basket: cart.CartOut, prefix: str = ""
) -> Confirmation:
    confirmation = Confirmation(
        id=prefix + secrets.token_urlsafe(16),
        user_id=user.id,
        cart_hash=fingerprint(user, basket, prefix),
        total=basket.total,
        expires_at=now() + CONFIRMATION_LIFETIME,
    )
    session.add(confirmation)
    return confirmation


def why_ask_again(basket: cart.CartOut) -> str:
    """Why one yes is not enough for this cart. Empty if it is enough."""
    reasons = []
    if basket.over_budget:
        over = basket.total - basket.budget
        reasons.append(f"Rs {over} over their budget of Rs {basket.budget}")
    if basket.total > HIGH_VALUE:
        reasons.append(f"above Rs {HIGH_VALUE}")
    return " and ".join(reasons)


def preview(session: Session, user: User) -> PreviewOut:
    basket = checked_cart(session, user)
    confirmation = new_confirmation(session, user, basket)
    message = "Show this to the user and order only after they say yes."
    if reasons := why_ask_again(basket):
        message += f" Tell them it is {reasons}, so they must confirm twice."
    result = PreviewOut(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        cart=basket,
        address=user.address,
        message=message,
    )
    session.commit()
    return result


def place(session: Session, user: User, confirmation_id: str) -> PlaceResult:
    # Locking the row makes two requests with the same ID take turns
    confirmation = session.get(Confirmation, confirmation_id, with_for_update=True)
    if confirmation is None or confirmation.user_id != user.id:
        raise TwiggyError("Unknown confirmation ID. Preview the order first", 409)
    if confirmation.used_at:
        raise TwiggyError("This confirmation ID was already used", 409)
    if confirmation.expires_at < now():
        raise TwiggyError("This confirmation ID expired. Preview again", 409)
    cart.lock(session, user)
    group = cart.open_group(session, user)
    if group:
        session.refresh(group, with_for_update=True)  # no friend can add from here on
    basket = checked_cart(session, user)
    prefix = SECOND if confirmation.id.startswith(SECOND) else ""
    if fingerprint(user, basket, prefix) != confirmation.cart_hash:
        raise TwiggyError("The cart changed after the preview. Preview again", 409)

    confirmation.used_at = now()
    reasons = why_ask_again(basket)
    if reasons and prefix != SECOND:
        second = new_confirmation(session, user, basket, SECOND)
        question = "if they want to go over budget" if basket.over_budget else "to confirm again"
        result = PlaceResult(
            placed=False,
            message=f"NOT ordered yet. The total is Rs {basket.total}, {reasons}. Ask the "
            f"user {question}. Use the new ID only after they say yes to that. If they say "
            "no, offer a cheaper dish or a smaller quantity.",
            confirmation_id=second.id,
            over_budget_by=max(0, basket.total - basket.budget),
        )
        session.commit()
        return result

    order = Order(
        id="ORD-" + secrets.token_hex(5).upper(),
        user_id=user.id,
        restaurant_id=basket.restaurant_id,
        confirmation_id=confirmation.id,
        status="PLACED",
        total=basket.total,
        address=user.address,
        eta_minutes=basket.eta_minutes,
        placed_at=now(),
    )
    session.add(order)
    session.flush()  # the order must exist before its items
    ordered = {}
    for line in basket.items:  # two friends can pick the same dish, so add them up
        item = ordered.setdefault(
            line.dish_id,
            OrderItem(
                order_id=order.id,
                dish_id=line.dish_id,
                name=line.name,
                price=line.price,
                quantity=0,
            ),
        )
        item.quantity += line.quantity
    session.add_all(ordered.values())
    session.execute(delete(CartItem).where(CartItem.user_id == user.id))
    if group:
        group.order_id = order.id  # friends can now follow the order
    session.flush()
    result = PlaceResult(
        placed=True, message="Order placed", order=describe(session, order)
    )
    session.commit()
    return result


def update_status(order: Order) -> None:
    """The simulator: works out the stage from the time since ordering."""
    if order.status != "CANCELLED":
        age = (now() - order.placed_at).total_seconds()
        order.status = next((name for name, start in STAGES if age >= start), "PLACED")


def split(session: Session, order: Order, items: list[OrderLine]) -> list[PersonOut]:
    """The bill for each person. What no friend added belongs to the owner."""
    from_friends = session.execute(
        select(GroupItem, User)
        .join(Group, GroupItem.code == Group.code)
        .join(User, GroupItem.user_id == User.id)
        .where(Group.order_id == order.id)
        .order_by(User.id, GroupItem.dish_id)
    ).all()
    if not from_friends:
        return []
    dishes = {item.dish_id: item for item in items}
    rest = {item.dish_id: item.quantity for item in items}
    parts = {}
    for added, friend in from_friends:
        rest[added.dish_id] -= added.quantity
        line = dishes[added.dish_id].model_copy(update={"quantity": added.quantity})
        parts.setdefault(friend.id, (friend, []))[1].append(line)
    own = [dishes[i].model_copy(update={"quantity": n}) for i, n in rest.items() if n > 0]
    people = [(session.get(User, order.user_id), own)] if own else []
    return [
        PersonOut(
            name=cart.first_name(person),
            items=lines,
            total=sum(line.price * line.quantity for line in lines),
            user_id=person.id,
        )
        for person, lines in [*people, *parts.values()]
    ]


def describe(session: Session, order: Order) -> OrderOut:
    update_status(order)
    age = int((now() - order.placed_at).total_seconds())
    can_cancel = order.status in CAN_CANCEL
    items = [
        OrderLine(
            dish_id=item.dish_id, name=item.name, price=item.price, quantity=item.quantity
        )
        for item in session.scalars(select(OrderItem).where(OrderItem.order_id == order.id))
    ]
    return OrderOut(
        id=order.id,
        status=order.status,
        restaurant_name=session.get(Restaurant, order.restaurant_id).name,
        items=items,
        total=order.total,
        address=order.address,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        can_cancel=can_cancel,
        seconds_to_cancel=max(0, CANCEL_SECONDS - age) if can_cancel else 0,
        age_seconds=age,
        people=split(session, order, items),
    )


def find(session: Session, user: User, order_id: str, lock: bool = False) -> Order:
    order = session.get(Order, order_id.strip().upper(), with_for_update=lock)
    # The same answer for "doesn't exist" and "belongs to someone else"
    if order is None or order.user_id != user.id:
        raise TwiggyError(f"You have no order {order_id}", 404)
    return order


def track(session: Session, user: User, order_id: str | None = None) -> OrderOut:
    if not order_id or not order_id.strip():
        latest = recent(session, user, limit=1)
        if not latest:
            raise TwiggyError("You have no orders yet", 404)
        return latest[0]
    result = describe(session, find(session, user, order_id))
    session.commit()
    return result


def recent(session: Session, user: User, limit: int = 10) -> list[OrderOut]:
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(limit)
    ).all()
    result = [describe(session, order) for order in orders]
    session.commit()
    return result


def cancel(session: Session, user: User, order_id: str) -> OrderOut:
    order = find(session, user, order_id, lock=True)
    update_status(order)
    if order.status == "CANCELLED":
        raise TwiggyError("This order is already cancelled", 409)
    if order.status not in CAN_CANCEL:
        raise TwiggyError(f"Too late to cancel. The order is {order.status}", 409)
    order.status = "CANCELLED"
    result = describe(session, order)
    session.commit()
    return result


def next_change(order: OrderOut) -> float | None:
    """Seconds until this order reaches its next stage, or None if it is finished."""
    if order.status in FINISHED:
        return None
    return min(start - order.age_seconds for _, start in STAGES if start > order.age_seconds)


class UsualOut(BaseModel):
    restaurant_name: str
    times_ordered: int
    items: list[OrderLine]
    problems: list[str]


def usual(session: Session, user: User) -> UsualOut | None:
    """The meal this user orders most often. The newest one wins a tie."""
    meals = {}
    counts = Counter()
    for order in recent(session, user, limit=20):
        if order.status != "CANCELLED":
            meal = tuple(sorted((line.dish_id, line.quantity) for line in order.items))
            meals.setdefault(meal, order)
            counts[meal] += 1
    if not counts:
        return None
    meal, times = counts.most_common(1)[0]
    problems = []
    for dish_id, _ in meal:
        dish, restaurant = find_dish(session, user, dish_id)
        # The profile or the restaurant may have changed since then
        if problem := cart.why_not(user, dish, restaurant):
            problems.append(f"{dish.name}: {problem}")
    return UsualOut(
        restaurant_name=meals[meal].restaurant_name,
        times_ordered=times,
        items=meals[meal].items,
        problems=problems,
    )
