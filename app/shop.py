from typing import Annotated

from fastapi import APIRouter, Query

from app import cart, catalogue, orders
from app.auth import CurrentUser, SessionDep

router = APIRouter(prefix="/api")


@router.get("/restaurants")
def search_restaurants(
    filters: Annotated[catalogue.SearchFilters, Query()],
    user: CurrentUser,
    session: SessionDep,
) -> list[catalogue.RestaurantOut]:
    return catalogue.search(session, user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str, user: CurrentUser, session: SessionDep
) -> catalogue.RestaurantOut:
    return catalogue.menu(session, user, restaurant_id)


@router.get("/cart")
def view_cart(user: CurrentUser, session: SessionDep) -> cart.CartOut:
    return cart.view(session, user)


@router.put("/cart/items")
def change_cart(
    change: cart.CartChange, user: CurrentUser, session: SessionDep
) -> cart.CartOut:
    return cart.set_quantity(session, user, change)


@router.post("/orders/preview")
def preview_order(user: CurrentUser, session: SessionDep) -> orders.PreviewOut:
    return orders.preview(session, user)


@router.post("/orders")
def place_order(
    data: orders.PlaceOrder, user: CurrentUser, session: SessionDep
) -> orders.PlaceResult:
    return orders.place(session, user, data.confirmation_id)


@router.get("/orders")
def recent_orders(user: CurrentUser, session: SessionDep) -> list[orders.OrderOut]:
    return orders.recent(session, user)


@router.get("/orders/{order_id}")
def track_order(
    order_id: str, user: CurrentUser, session: SessionDep
) -> orders.OrderOut:
    return orders.track(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: str, user: CurrentUser, session: SessionDep
) -> orders.OrderOut:
    return orders.cancel(session, user, order_id)