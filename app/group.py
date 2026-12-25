"""Group orders: friends add dishes to one cart through a shared link.

Each person's dishes are checked against that person's own diet and allergies.
Only the owner can order. A change by a friend makes the owner's preview invalid,
because the confirmation id belongs to the exact cart.
"""

import secrets

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cart, catalogue, orders
from app.auth import CurrentUser, SessionDep
from app.models import Dish, Group, GroupItem, Order, Restaurant, User
from app.rules import TwiggyError

router = APIRouter(prefix="/api/group")

MOST_FRIENDS = 15


class SharedLink(BaseModel):
    code: str


class FriendChange(BaseModel):
    dish_id: str
    quantity: int = Field(ge=0, le=10)


class GroupLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    added_by: str
    mine: bool


class GroupOut(BaseModel):
    owner: str
    you_are_owner: bool
    open: bool
    order_status: str | None
    lines: list[GroupLine]
    total: int
    restaurant: catalogue.RestaurantOut  # the menu, checked for the person who asks


@router.post("")
def share_cart(user: CurrentUser, session: SessionDep) -> SharedLink:
    """Gives the owner a link for the cart they have now."""
    group = cart.open_group(session, user)
    if group is None:
        basket = cart.view(session, user)
        if not basket.items:
            raise TwiggyError("Add a dish first, then share the cart", 409)
        group = Group(
            code=secrets.token_urlsafe(9),  # can't be guessed
            owner_id=user.id,
            restaurant_id=basket.restaurant_id,
        )
        session.add(group)
        session.commit()
    return SharedLink(code=group.code)


@router.delete("")
def stop_sharing(user: CurrentUser, session: SessionDep) -> cart.CartOut:
    """Closes the link and removes what friends added."""
    cart.close_group(session, user)
    session.commit()
    return cart.view(session, user)


def find(session: Session, code: str, lock: bool = False) -> Group:
    group = session.get(Group, code, with_for_update=lock)
    if group is None:
        raise TwiggyError("This group order has ended. Ask your friend for a new link", 404)
    return group


@router.get("/{code}")
def view(code: str, user: CurrentUser, session: SessionDep) -> GroupOut:
    group = find(session, code)
    owner = session.get(User, group.owner_id)
    lines, status = [], None
    if group.order_id is None:
        for item in cart.view(session, owner).items:
            lines.append(
                GroupLine(
                    **item.model_dump(include={"dish_id", "name", "price", "quantity"}),
                    added_by=item.added_by or first_name(owner),
                    mine=(item.added_by_id or owner.id) == user.id,
                )
            )
    else:
        order = session.get(Order, group.order_id)
        orders.update_status(order)
        status = order.status
    result = GroupOut(
        owner=first_name(owner),
        you_are_owner=owner.id == user.id,
        open=group.order_id is None,
        order_status=status,
        lines=lines,
        total=sum(line.price * line.quantity for line in lines),
        restaurant=catalogue.menu(session, user, group.restaurant_id),
    )
    session.commit()
    return result


def first_name(user: User) -> str:
    return user.name.split(" ")[0] or "Friend"


@router.put("/{code}/items")
def add_as_friend(
    code: str, change: FriendChange, user: CurrentUser, session: SessionDep
) -> GroupOut:
    # The lock keeps a friend from adding while the owner is ordering
    group = find(session, code, lock=True)
    if group.order_id is not None:
        raise TwiggyError("This group order was already placed", 409)
    if group.owner_id == user.id:
        raise TwiggyError("This is your own cart. Add dishes there", 409)
    if not user.choices_made:
        raise TwiggyError("Choose your diet and allergies in your profile first", 409)

    dish = session.get(Dish, change.dish_id.strip().upper())
    if dish is None or dish.restaurant_id != group.restaurant_id:
        raise TwiggyError("This dish is not from the group's restaurant", 409)
    key = (code, user.id, dish.id)
    item = session.get(GroupItem, key)
    if change.quantity == 0:
        if item:
            session.delete(item)
    else:
        restaurant = session.get(Restaurant, group.restaurant_id)
        owner = session.get(User, group.owner_id)
        if problem := cart.why_not(user, dish, restaurant, deliver_to=owner):
            raise TwiggyError(f"Can't add {dish.name}: {problem}", 409)
        friends = set(
            session.scalars(select(GroupItem.user_id).where(GroupItem.code == code))
        )
        if len(friends | {user.id}) > MOST_FRIENDS:
            raise TwiggyError(f"A group can have {MOST_FRIENDS} friends", 409)
        session.merge(
            GroupItem(
                code=code, user_id=user.id, dish_id=dish.id, quantity=change.quantity
            )
        )
    session.commit()
    return view(code, user, session)
