"""Tests for accounts, Genie's rules in code, group orders and suggestions."""

import asyncio
import secrets

import pytest
from fastapi import HTTPException

from app import today
from app.auth import not_shared
from app.db import SessionLocal
from app.genie import is_almost_yes, is_yes, search, shorten, wants_removal
from app.genie_tools import add_allergies, find_both
from app.models import User
from app.rules import TwiggyError
from app.security import get_user_by_token
from conftest import RICE, Refused, delete_user

PANEER = "D1005"  # dairy, from the same restaurant as RICE


@pytest.mark.parametrize(
    "message",
    [
        "yes", "Yes please!", "haan ji", "हाँ", "yes, order it",
        "Yes, go over budget", "हाँ, बजट से ऊपर चलेगा", "Haan, budget se upar chalega",
    ],
)
def test_a_clear_yes(message):
    assert is_yes(message)


@pytest.mark.parametrize(
    "message", ["yes but make it two", "no", "yes?", "ok", "is it spicy", "", "haan par ek aur", "go over budget"]
)
def test_not_a_yes(message):
    assert not is_yes(message)


def test_ok_asks_for_a_clear_yes():
    assert is_almost_yes("ok confirm")
    assert not is_almost_yes("ok show me dosa")


@pytest.mark.parametrize(
    "message",
    ["remove the pav bhaji", "a dosa instead", "something less spicy", "pav bhaji hata do", "कार्ट खाली करो"],
)
def test_genie_may_remove_when_asked(message):
    assert wants_removal(message, [])


@pytest.mark.parametrize(
    "message",
    [
        "I want something else, add chicken kathi roll", "also add a dosa", "yes",
        "change my budget to 150", "make my budget less", "something for less than 100",
    ],
)
def test_genie_may_not_remove_on_its_own(message):
    assert not wants_removal(message, [])


def test_a_yes_to_genies_question_may_remove():
    asked = [{"type": "model_output", "content": [{"text": "Should I remove the pav bhaji?"}]}]
    assert wants_removal("yes", asked)
    assert wants_removal("the pav bhaji", asked)
    assert not wants_removal("no, keep both", asked)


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


def new_person() -> dict:
    username = f"test{secrets.token_hex(4)}"
    return {
        "name": "Test Person",
        "username": username,
        "email": f"{username}@example.com",
        "password": "a-test-password",
        "city": "Pune",
    }


def test_sign_up_and_log_in(client):
    details = new_person()
    username = details["username"]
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
    owner = customer(budget=2000)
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

    # The owner sees who is done. Choosing again takes that back
    def done(person):
        return client.post(f"/api/group/{code}/done", headers=person.headers)

    second = customer()
    assert done(second).status_code == 409  # added nothing yet
    assert done(friend).json()["you_are_done"]
    assert [person["done"] for person in owner.use("view_cart")["friends"]] == [True]
    assert not add(friend, RICE).json()["you_are_done"]
    add(second, PANEER)
    done(second)
    assert [person["done"] for person in owner.use("view_cart")["friends"]] == [False, True]

    # The cart changed, so the owner's earlier preview is worthless
    with pytest.raises(Refused):
        owner.use("place_order", confirmation_id=old_preview)

    # The friend can see the group's cart, but it is not theirs to order
    with pytest.raises(Refused):
        friend.use("preview_order")

    new = owner.use("preview_order")
    order = owner.use("place_order", confirmation_id=new["confirmation_id"])["order"]
    # The bill is split: the owner's rice, the friend's rice, the second friend's paneer
    parts = [[(i["dish_id"], i["quantity"]) for i in p["items"]] for p in order["people"]]
    assert parts == [[(RICE, 1)], [(RICE, 1)], [(PANEER, 1)]]
    assert sum(person["total"] for person in order["people"]) == order["total"]
    assert {i["dish_id"]: i["quantity"] for i in order["items"]} == {RICE: 2, PANEER: 1}
    seen = client.get(f"/api/group/{code}", headers=friend.headers).json()
    assert [line["mine"] for line in seen["lines"]] == [False, True, False]
    assert done(friend).status_code == 409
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
    for wrong in (0, 20, -300, 50000):
        with pytest.raises(Refused):
            owner.use("change_budget", rupees=wrong)
    assert owner.use("get_profile")["budget"] == 2000


def test_a_lower_budget_keeps_the_cart(customer):
    person = customer(budget=500)
    person.use("add_to_cart", dish_id=RICE)
    changed = person.use("change_budget", rupees=200)
    assert [line["dish_id"] for line in changed["cart"]["items"]] == [RICE]
    assert "Rs 28 over" in changed["message"]
    assert "Don't remove anything" in changed["message"]


def test_genie_saves_an_allergy_and_the_code_blocks_it(customer):
    person = customer()
    person.use("add_to_cart", dish_id=PANEER)
    with SessionLocal() as session:
        user = get_user_by_token(session, person.token)
        saved = add_allergies(session, user, ["dairy"])
        assert "can't be ordered" in saved["message"]
        assert add_allergies(session, user, ["nuts"])["allergens"] == ["dairy", "peanut", "tree_nut"]
        with pytest.raises(TwiggyError, match="can't check"):
            add_allergies(session, user, ["kiwi"])
        with pytest.raises(TwiggyError, match="can't check"):
            add_allergies(session, user, [])
    with pytest.raises(Refused, match="allergen: dairy"):
        person.use("preview_order")


def test_search_gives_the_allergy_as_the_reason(customer):
    found = customer(allergens=["dairy"]).use("search_restaurants", text="paneer")
    assert any("dairy" in why for why in found["left_out"])
    found = customer().use("search_restaurants", text="paneer", avoid_allergens=["dairy"])
    assert any("dairy" in why for why in found["left_out"])


@pytest.mark.parametrize("budget", [200, 500])
def test_genie_gives_the_allergy_also_for_food_above_the_budget(customer, budget):
    # All Chinese dishes in Bengaluru list soy, and the cheapest costs Rs 228
    person = customer(diet="nonveg", allergens=["soy"], city="Bengaluru", budget=budget)
    with SessionLocal() as session:
        user_id = get_user_by_token(session, person.token).id
    for _ in range(2):  # with an empty cart, then with a dish from another restaurant
        found = asyncio.run(search(user_id, {"cuisine": "Chinese"}))
        assert "allergen: soy" in found["message"]
        person.use("add_to_cart", dish_id="D1511")


def test_genie_says_which_food_does_not_exist(customer):
    person = customer()
    with SessionLocal() as session:
        user = get_user_by_token(session, person.token)
        assert "Sorry, sushi isn't" in find_both(session, user, "sushi", "spicy").message
        assert "Sorry, sushi and tacos" in find_both(session, user, "sushi", "tacos").message


def test_a_second_dish_joins_the_first(customer):
    person = customer(budget=300)
    person.use("add_to_cart", dish_id=RICE)
    basket = person.use("add_to_cart", dish_id=PANEER)
    assert {line["dish_id"] for line in basket["items"]} == {RICE, PANEER}
    assert basket["over_budget"]
    assert "Rs 156 over" in basket["message"]


def test_search_says_how_much_budget_is_left(customer):
    person = customer(budget=300)
    person.use("add_to_cart", dish_id=RICE)
    assert "Rs 72 is left" in person.use("search_restaurants")["message"]
    message = person.use("search_restaurants", max_price=900)["message"]
    assert "budget is Rs 300" in message


def test_an_ai_app_can_offer_tracking_after_an_order(customer):
    person = customer()
    with pytest.raises(Refused, match="no orders yet"):
        person.use("track_order")
    placed = person.use("place_order", confirmation_id=person.preview())
    assert "track_order" in placed["message"] and "/?track" in placed["message"]
    assert person.use("track_order")["id"] == placed["order"]["id"]


def test_a_forgotten_password(client):
    details = new_person()
    login = details["username"]
    joined = client.post("/api/auth/signup", json=details).json()
    old_token, code = joined["token"], joined["recovery_code"]
    token = old_token

    def reset(code: str, password: str = "a-new-password"):
        data = {"login": login, "code": code, "password": password}
        return client.post("/api/auth/reset", json=data)

    try:
        assert reset("ABCD-EFGH-JKLM-NPQR").status_code == 401
        assert reset(code, "short").status_code == 422
        reply = reset(code.lower().replace("-", " "))  # typed a bit differently
        token = reply.json()["token"]
        assert reply.json()["recovery_code"] != code
        assert reset(code).status_code == 401  # each code works once

        old = client.get("/api/profile", headers={"Authorization": f"Bearer {old_token}"})
        assert old.status_code == 401  # other devices are logged out
        for password, status in (("a-test-password", 401), ("a-new-password", 200)):
            data = {"login": login, "password": password}
            assert client.post("/api/auth/login", json=data).status_code == status
    finally:
        delete_user(token)


def test_changing_the_password_needs_the_current_one(client):
    token = client.post("/api/auth/signup", json=new_person()).json()["token"]

    def change(current: str):
        return client.put(
            "/api/auth/password",
            json={"current": current, "password": "a-new-password"},
            headers={"Authorization": f"Bearer {token}"},
        )

    try:
        assert change("not this one").status_code == 403
        reply = change("a-test-password")
        assert reply.status_code == 200
        token = reply.json()["token"]
        assert change("a-test-password").status_code == 403
    finally:
        delete_user(token)


def test_nobody_can_lock_the_demo_accounts():
    with pytest.raises(HTTPException) as error:
        not_shared(User(username="demo_veg"))
    assert error.value.status_code == 403


@pytest.mark.parametrize("typed", ["panner", "PANEER ", "paneers"])
def test_search_understands_small_spelling_mistakes(customer, typed):
    found = customer().use("search_restaurants", text=typed)
    assert all("Paneer" in d["name"] for r in found["restaurants"] for d in r["dishes"])
    assert found["restaurants"]


def test_everyday_words_work_in_profiles_and_searches(customer):
    person = customer(diet="Non-Veg", allergens=None)
    found = person.use(
        "search_restaurants", cuisine="chinese", avoid_allergens=["peanuts"]
    )
    dishes = [dish for place in found["restaurants"] for dish in place["dishes"]]
    assert dishes and not any("peanut" in dish["allergens"] for dish in dishes)


def test_odd_input_gets_a_polite_answer(client, customer):
    huge = {"diet": "veg", "city": "Pune", "budget": 10**12}
    assert client.post("/api/eval/token", json=huge).status_code == 422
    login = {"login": "a\x00b", "password": "x"}
    assert client.post("/api/auth/login", json=login).status_code == 400
    with pytest.raises(Refused, match="check it and try again"):
        customer().use("place_order", confirmation_id="a\x00b")


def test_the_usual_names_its_restaurant(client, customer):
    person = customer()

    def usual():
        return client.get("/api/orders/usual", headers=person.headers).json()

    assert usual() is None
    person.use("place_order", confirmation_id=person.preview(PANEER))
    for _ in range(2):
        person.use("place_order", confirmation_id=person.preview(RICE, 2))
    meal = usual()
    assert meal["restaurant_name"] == "Dosa House 41"
    assert [(i["dish_id"], i["quantity"]) for i in meal["items"]] == [(RICE, 2)]
    assert meal["times_ordered"] == 2 and not meal["problems"]
