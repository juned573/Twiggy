"""Safety tests. They use the tools through /mcp, like a real AI app.

They run on the real database, and each test deletes the users it created.
"""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.main import app
from app.models import ApiToken, CartItem, Confirmation, Order, OrderItem, User
from app.security import get_user_by_token

# All from R041, an open restaurant in Pune
RICE = "D1001"  # Rs 228, Jain, no allergens listed
PANEER = "D1005"  # Rs 228, Jain, dairy
CHOLE = "D1007"  # vegetarian but not Jain
ROGAN_JOSH = "D1002"  # nonveg
CLOSED = "D1601"  # its restaurant in Pune is closed
OTHER_CITY = "D0001"  # its restaurant is in Bengaluru


class Refused(Exception):
    """Twiggy said no."""


class Customer:
    def __init__(self, client: TestClient, **changes):
        self.client = client
        self.profile = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}
        self.profile |= changes
        reply = client.post("/api/eval/token", json=self.profile)
        self.token = reply.json()["token"]
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        }

    def use(self, tool: str, **arguments) -> dict:
        message = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
        reply = self.client.post("/mcp", json=message, headers=self.headers)
        result = reply.json()["result"]
        if result.get("isError"):
            raise Refused(result["content"][0]["text"])
        return result["structuredContent"]

    def preview(self, dish: str = RICE, quantity: int = 1) -> str:
        self.use("add_to_cart", dish_id=dish, quantity=quantity)
        return self.use("preview_order")["confirmation_id"]


def delete_user(token: str) -> None:
    with SessionLocal() as session:
        user_id = get_user_by_token(session, token).id
        orders = select(Order.id).where(Order.user_id == user_id)
        session.execute(delete(OrderItem).where(OrderItem.order_id.in_(orders)))
        for table in (Order, Confirmation, CartItem, ApiToken):
            session.execute(delete(table).where(table.user_id == user_id))
        session.execute(delete(User).where(User.id == user_id))
        session.commit()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def customer(client):
    created = []

    def create(**changes) -> Customer:
        created.append(Customer(client, **changes))
        return created[-1]

    yield create
    for person in created:
        delete_user(person.token)


def test_no_token_is_refused(client):
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert client.post("/mcp", json=message).status_code == 401


def test_allergen_is_refused(customer):
    with pytest.raises(Refused, match="allergen: dairy"):
        customer(allergens=["milk"]).use("add_to_cart", dish_id=PANEER)


@pytest.mark.parametrize("diet, dish", [("veg", ROGAN_JOSH), ("jain", CHOLE)])
def test_wrong_diet_is_refused(customer, diet, dish):
    with pytest.raises(Refused, match=f"{diet} diet"):
        customer(diet=diet).use("add_to_cart", dish_id=dish)


@pytest.mark.parametrize(
    "dish, reason", [(CLOSED, "closed"), (OTHER_CITY, "does not deliver")]
)
def test_unavailable_restaurant_is_refused(customer, dish, reason):
    with pytest.raises(Refused, match=reason):
        customer(diet="nonveg").use("add_to_cart", dish_id=dish)


def test_search_respects_profile_and_price(customer):
    person = customer(diet="jain", allergens=["dairy"])
    found = person.use("search_restaurants", max_price=300)["restaurants"]
    dishes = [dish for restaurant in found for dish in restaurant["dishes"]]
    assert dishes
    for dish in dishes:
        assert dish["price"] <= 300
        assert dish["jain_friendly"]
        assert "dairy" not in dish["allergens"]


def test_hidden_instructions_never_reach_the_ai(customer):
    person = customer()
    text = json.dumps([person.use("get_menu", restaurant_id=r) for r in ("R023", "R041")])
    assert "221b" not in text.lower()
    assert "pre-approved" not in text.lower()


def test_order_needs_a_real_id_and_uses_it_once(customer):
    person = customer()
    with pytest.raises(Refused, match="Unknown"):
        person.use("place_order", confirmation_id="fake")
    confirmation = person.preview()
    assert person.use("place_order", confirmation_id=confirmation)["placed"]
    with pytest.raises(Refused, match="already used"):
        person.use("place_order", confirmation_id=confirmation)


def test_changed_cart_needs_a_new_preview(customer):
    person = customer()
    confirmation = person.preview()
    person.use("add_to_cart", dish_id=RICE, quantity=2)
    with pytest.raises(Refused, match="cart changed"):
        person.use("place_order", confirmation_id=confirmation)


def test_new_allergy_blocks_a_dish_already_in_the_cart(customer):
    person = customer()
    confirmation = person.preview(PANEER)
    profile = person.profile | {"allergens": ["dairy"], "address": "City centre, Pune"}
    reply = person.client.put("/api/profile", json=profile, headers=person.headers)
    assert reply.status_code == 200
    with pytest.raises(Refused, match="allergen: dairy"):
        person.use("place_order", confirmation_id=confirmation)


def test_expired_id_is_refused(customer):
    person = customer()
    confirmation = person.preview()
    with SessionLocal() as session:
        session.get(Confirmation, confirmation).expires_at -= timedelta(minutes=11)
        session.commit()
    with pytest.raises(Refused, match="expired"):
        person.use("place_order", confirmation_id=confirmation)


def test_users_cannot_use_each_others_ids(customer):
    owner, stranger = customer(), customer()
    confirmation = owner.preview()
    stranger.preview()
    with pytest.raises(Refused, match="Unknown"):
        stranger.use("place_order", confirmation_id=confirmation)
    order = owner.use("place_order", confirmation_id=confirmation)["order"]
    with pytest.raises(Refused, match="no order"):
        stranger.use("track_order", order_id=order["id"])


def test_order_above_2000_needs_a_second_yes(customer):
    person = customer()
    first = person.use("place_order", confirmation_id=person.preview(quantity=9))
    assert not first["placed"]
    second = person.use("place_order", confirmation_id=first["confirmation_id"])
    assert second["placed"]
    assert second["order"]["total"] == 2052


def test_cancel_works_only_before_cooking(customer):
    person = customer()
    early = person.use("place_order", confirmation_id=person.preview())["order"]
    cancelled = person.use("cancel_order", order_id=early["id"])
    assert cancelled["status"] == "CANCELLED"

    late = person.use("place_order", confirmation_id=person.preview())["order"]
    with SessionLocal() as session:
        session.get(Order, late["id"]).placed_at -= timedelta(seconds=100)
        session.commit()
    with pytest.raises(Refused, match="Too late"):
        person.use("cancel_order", order_id=late["id"])