import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

import anyio.to_thread
from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app import cart, catalogue, orders
from app.auth import CurrentUser, SessionDep
from app.db import SessionLocal
from app.models import User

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


@router.get("/catalogue")
def whole_city(user: CurrentUser, session: SessionDep) -> list[catalogue.RestaurantOut]:
    """Everything in the user's city at once, so the website can filter instantly."""
    return catalogue.whole_city(session, user)


@router.get("/cart")
def view_cart(user: CurrentUser, session: SessionDep) -> cart.CartOut:
    return cart.view(session, user)


@router.put("/cart/items")
def change_cart(
    change: cart.CartChange, user: CurrentUser, session: SessionDep
) -> cart.CartOut:
    return cart.set_quantity(session, user, change)


@router.delete("/cart")
def empty_cart(user: CurrentUser, session: SessionDep) -> cart.CartOut:
    return cart.empty(session, user)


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


@router.get("/orders/usual")
def usual_order(user: CurrentUser, session: SessionDep) -> orders.UsualOut | None:
    """So Genie can offer "your usual from ..." by name, before the user asks."""
    return orders.usual(session, user)


def latest_orders(user_id: int) -> list[orders.OrderOut]:
    with SessionLocal() as session:
        return orders.recent(session, session.get(User, user_id), limit=5)


@router.get("/orders/live")
async def live_orders(user: CurrentUser, session: SessionDep) -> StreamingResponse:
    """Pushes an order to the page each time it reaches a new stage."""
    user_id = user.id
    session.close()  # this connection can stay open for minutes, so free the database

    async def changes() -> AsyncIterator[str]:
        sent = {}
        while True:
            found = await anyio.to_thread.run_sync(latest_orders, user_id)
            for order in found:
                if sent.get(order.id) != order.status:
                    sent[order.id] = order.status
                    yield f"data: {order.model_dump_json()}\n\n"
            waits = [wait for order in found if (wait := orders.next_change(order))]
            if not waits:
                return  # nothing left on the way
            await asyncio.sleep(min(waits) + 0.5)

    return StreamingResponse(changes(), media_type="text/event-stream")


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
