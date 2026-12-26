"""Tests for accounts, Genie's rules in code, group orders and suggestions."""

import secrets

import pytest

from app import today
from app.genie import is_almost_yes, is_yes, shorten
from conftest import RICE, Refused, delete_user

PANEER = "D1005"  # dairy, from the same restaurant as RICE


@pytest.mark.parametrize(
    "message", ["yes", "Yes please!", "haan ji", "हाँ", "yes, order it"]
)
def test_a_clear_yes(message):
    assert is_yes(message)


@pytest.mark.parametrize(
    "message", ["yes but make it two", "no", "yes?", "ok", "is it spicy", "", "haan par ek aur"]
)
def test_not_a_yes(message):
    assert not is_yes(message)


def test_ok_asks_for_a_clear_yes():
    assert is_almost_yes("ok confirm")
    assert not is_almost_yes("ok show me dosa")


def test_genie_forgets_old_tool_results_but_not_old_messages():
    turn = [{"type": "user_input"}, {"type": "function_call"}, {"type": "model_output"}]
    kinds = [step["type"] for step in shorten(turn * 3)]
    assert kinds.count("user_input") == 3
    assert kinds.count("function_call") == 2


def test_rain_comes_before_the_time_of_day():
    weather = {"temperature_2m": 24.6, "weather_code": 61}
    idea = today.ideas(8, weather)
    assert (idea.part_of_day, idea.weather, idea.temperature) == ("morning", "rainy", 25)
    assert idea.foods[0] == "Pav Bhaji"
    assert "Idli Sambar" in idea.foods


def test_suggestions_work_without_weather():
    assert today.ideas(23, None).foods


def test_weather_words_name_no_food():
    # With food names in it, Genie suggested dishes when it should have asked a question
    idea = today.ideas(8, {"temperature_2m": 24.6, "weather_code": 61})
    assert today.in_words("Pune", idea) == "It is a rainy morning in Pune, 25°C"


def test_sign_up_and_log_in(client):
    username = f"test{secrets.token_hex(4)}"
    details = {
        "name": "Test Person",
        "username": username,
        "email": f"{username}@example.com",
        "password": "a-test-password",
        "city": "Pune",
    }
    token = client.post("/api/auth/signup", json=details).json()["token"]
    try:
        assert client.post("/api/auth/signup", json=details).status_code == 409
        for login in (username, details["email"]):
            right = {"login": login, "password": details["password"]}
            wrong = {"login": login, "password": "something else"}
            reply = client.post("/api/auth/login", json=right)
            assert reply.status_code == 200
            assert client.post("/api/auth/login", json=wrong).status_code == 401
        headers = {"Authorization": f"Bearer {token}"}
        profile = client.get("/api/profile", headers=headers).json()
        assert profile["username"] == username
        assert "password" not in str(profile)
    finally:
        delete_user(token)


def test_a_restaurant_can_be_found_by_name(customer):
    name = customer().use("get_menu", restaurant_id="R041")["name"]
    found = customer().use("search_restaurants", text=name)["restaurants"]
    assert [place["id"] for place in found] == ["R041"]


def test_jain_food_is_a_diet_and_not_a_dish_name(customer):
    found = customer().use("search_restaurants", text="jain food")["restaurants"]
    dishes = [dish for place in found for dish in place["dishes"]]
    assert dishes and all(dish["jain_friendly"] for dish in dishes)


def test_search_says_why_dishes_are_hidden(customer):
    result = customer(allergens=["dairy"]).use("search_restaurants", text="paneer")
    assert "allergen: dairy" in result["message"]


def test_group_order(client, customer):
    owner = customer()
    friend = customer(allergens=["dairy"], city="Mumbai")
    old_preview = owner.preview(RICE)
    code = client.post("/api/group", headers=owner.headers).json()["code"]

    def add(person, dish):
        return client.put(
            f"/api/group/{code}/items",
            json={"dish_id": dish, "quantity": 1},
            headers=person.headers,
        )

    # Each friend's own allergies count, even though the owner may eat dairy
    assert "dairy" in add(friend, PANEER).json()["detail"]
    assert add(friend, RICE).json()["total"] == 456

    # The cart changed, so the owner's earlier preview is worthless
    with pytest.raises(Refused):
        owner.use("place_order", confirmation_id=old_preview)

    # The friend can see the group's cart, but it is not theirs to order
    with pytest.raises(Refused):
        friend.use("preview_order")

    new = owner.use("preview_order")
    order = owner.use("place_order", confirmation_id=new["confirmation_id"])["order"]
    assert order["total"] == 456
    assert [item["quantity"] for item in order["items"]] == [2]
    assert add(friend, RICE).status_code == 409  # closed after ordering


def test_a_token_for_claude_opens_only_mcp(client, customer):
    owner = customer(allergens=["dairy"])
    made = client.post("/api/connect", headers=owner.headers)
    login, owner.headers = owner.headers, {
        **owner.headers, "Authorization": f"Bearer {made.json()['token']}"
    }
    with pytest.raises(Refused):  # the owner's allergies count here too
        owner.use("add_to_cart", dish_id=PANEER)
    assert owner.use("add_to_cart", dish_id=RICE)["total"] == 228
    assert client.get("/api/profile", headers=owner.headers).status_code == 401
    assert client.post("/api/connect", headers=owner.headers).status_code == 401

    assert client.get("/api/connect", headers=login).json() == {"active": 1}
    client.delete("/api/connect", headers=login)
    assert client.post("/mcp", json={}, headers=owner.headers).status_code == 401
    assert client.get("/api/profile", headers=login).status_code == 200


def test_claude_can_see_the_account_and_change_the_budget(customer):
    owner = customer(allergens=["dairy"], budget=200)
    assert owner.use("get_profile")["allergens"] == ["dairy"]
    assert owner.use("add_to_cart", dish_id=RICE)["over_budget"]
    assert owner.use("change_budget", rupees=2000)["budget"] == 2000
    assert not owner.use("view_cart")["over_budget"]
    with pytest.raises(Refused):
        owner.use("change_budget", rupees=0)
