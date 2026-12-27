"""These go through /mcp, like a real AI app does."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from app.db import SessionLocal
from app.models import Confirmation, Order
from conftest import RICE, Refused

# All from R041, an open restaurant in Pune
PANEER = "D1005"  # Rs 228, Jain, dairy
CHOLE = "D1007"  # vegetarian but not Jain
ROGAN_JOSH = "D1002"  # nonveg
CLOSED = "D1601"  # its restaurant in Pune is closed
OTHER_CITY = "D0001"  # its restaurant is in Bengaluru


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


def test_going_over_budget_needs_its_own_yes(customer):
    person = customer(budget=300)
    first = person.use("place_order", confirmation_id=person.preview(quantity=2))
    assert not first["placed"]
    assert first["over_budget_by"] == 156
    assert "go over budget" in first["message"]
    with pytest.raises(Refused, match="no orders"):
        person.use("track_order")

    # Making the cart smaller cancels the question
    person.use("add_to_cart", dish_id=RICE, quantity=1)
    with pytest.raises(Refused, match="cart changed"):
        person.use("place_order", confirmation_id=first["confirmation_id"])
    again = person.use("place_order", confirmation_id=person.preview(quantity=2))
    yes = person.use("place_order", confirmation_id=again["confirmation_id"])
    assert yes["placed"]


def test_yes_to_one_budget_is_not_a_yes_to_a_lower_one(customer):
    person = customer(budget=400)
    first = person.use("place_order", confirmation_id=person.preview(quantity=2))
    assert first["over_budget_by"] == 56
    person.use("change_budget", rupees=100)
    with pytest.raises(Refused, match="Preview again"):
        person.use("place_order", confirmation_id=first["confirmation_id"])


def test_dishes_added_at_the_same_moment(customer):
    person = customer()

    def add(dish: str) -> bool:
        try:
            return bool(person.use("add_to_cart", dish_id=dish))
        except Refused as error:
            assert "one restaurant" in str(error)
            return False

    with ThreadPoolExecutor(6) as together:
        same_place = list(together.map(add, [RICE, PANEER, CHOLE, RICE, PANEER, CHOLE]))
    assert all(same_place)
    assert len(person.use("view_cart")["items"]) == 3

    other = customer()
    found = other.use("search_restaurants", text="paneer", limit=2)["restaurants"]
    person = other
    with ThreadPoolExecutor(6) as together:
        added = list(together.map(add, [r["dishes"][0]["id"] for r in found] * 3))
    assert added.count(True) == 3
    assert len(person.use("view_cart")["items"]) == 1


def test_order_above_2000_needs_a_second_yes(customer):
    person = customer(budget=5000)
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