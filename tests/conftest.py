"""Helpers that every test file can use.

The tests run on the real database, and each one deletes the users it created.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.main import app
from app.models import (
    ApiToken, AppRequest, CartItem, Chat, Confirmation, Group, GroupItem, Order, OrderItem, User,
)
from app.security import get_user_by_token

RICE = "D1001"  # Rs 228, Jain, no allergens listed, from R041 in Pune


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
        groups = select(Group.code).where(Group.owner_id == user_id)
        session.execute(
            delete(GroupItem).where(
                GroupItem.code.in_(groups) | (GroupItem.user_id == user_id)
            )
        )
        session.execute(delete(Group).where(Group.owner_id == user_id))
        for table in (Order, Confirmation, CartItem, ApiToken, AppRequest, Chat):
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
