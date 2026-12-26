"""How an app like ChatGPT gets its token: register, ask the user, swap a code."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import AiApp, AppRequest
from app.oauth import SITE
from conftest import RICE

BACK = "https://chat.example/callback"
SECRET = "a-secret-that-only-the-app-knows-" * 2
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(SECRET.encode()).digest()).decode().rstrip("=")


class App:
    def __init__(self, client):
        self.client = client
        self.id = self.register(BACK).json()["client_id"]

    def register(self, back: str):
        details = {
            "client_name": "Test chat",
            "redirect_uris": [back],
            "token_endpoint_auth_method": "none",
        }
        return self.client.post("/register", json=details)

    def ask(self, **changes) -> str:
        """Sends the user to Twiggy. Returns the address they land on."""
        question = {
            "client_id": self.id,
            "redirect_uri": BACK,
            "response_type": "code",
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
            "state": "abc",
            "resource": f"{SITE}/mcp",
        } | changes
        reply = self.client.get("/authorize", params=question, follow_redirects=False)
        return reply.headers.get("location", "")

    def swap(self, code: str, secret: str = SECRET):
        form = {
            "grant_type": "authorization_code",
            "client_id": self.id,
            "code": code,
            "redirect_uri": BACK,
            "code_verifier": secret,
        }
        return self.client.post("/token", data=form)


@pytest.fixture
def app(client):
    made = App(client)
    yield made
    with SessionLocal() as session:
        session.execute(delete(AppRequest).where(AppRequest.app_id == made.id))
        session.execute(delete(AiApp).where(AiApp.id == made.id))
        session.commit()


def in_address(url: str) -> dict:
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def answer(client, person, landed_on: str, allow: bool) -> dict:
    request_id = in_address(landed_on)["allow"]
    reply = client.post(
        f"/api/connect/requests/{request_id}", json={"allow": allow}, headers=person.headers
    )
    assert reply.json()["url"].startswith(BACK)
    return in_address(reply.json()["url"])


def test_an_app_gets_a_token_after_the_user_allows_it(client, customer, app):
    person = customer()
    landed_on = app.ask()
    request = f"/api/connect/requests/{in_address(landed_on)['allow']}"
    assert client.get(request, headers=person.headers).json() == {
        "app": "Test chat", "goes_to": "chat.example",
    }
    result = answer(client, person, landed_on, allow=True)
    assert result["state"] == "abc"
    assert client.get(request, headers=person.headers).status_code == 404  # answered

    assert app.swap(result["code"], secret="wrong" * 10).status_code == 400
    token = app.swap(result["code"]).json()["access_token"]
    assert app.swap(result["code"]).status_code == 400  # a code works once

    login, person.headers = person.headers, {
        **person.headers, "Authorization": f"Bearer {token}"
    }
    assert person.use("add_to_cart", dish_id=RICE)["total"] == 228
    assert client.get("/api/profile", headers=person.headers).status_code == 401
    client.delete("/api/connect", headers=login)
    assert client.post("/mcp", json={}, headers=person.headers).status_code == 401


def test_no_token_without_a_yes(client, customer, app):
    landed_on = app.ask()
    request_id = in_address(landed_on)["allow"]
    assert app.swap(request_id).status_code == 400
    assert client.post(f"/api/connect/requests/{request_id}", json={"allow": True}).status_code == 401
    result = answer(client, customer(), landed_on, allow=False)
    assert result == {"error": "access_denied", "state": "abc"}


def test_the_code_goes_only_to_the_registered_address(app):
    assert app.ask(redirect_uri="https://evil.example/") == ""
    assert "invalid_target" in app.ask(resource="https://other.example/mcp")
    for back in ("javascript:alert(1)", "http://evil.example/callback"):
        assert app.register(back).status_code == 400


def test_an_app_can_find_the_sign_in(client):
    refused = client.post("/mcp", json={})
    assert refused.status_code == 401
    place = "/.well-known/oauth-protected-resource/mcp"
    assert place in refused.headers["www-authenticate"]
    assert client.get(place).json()["authorization_servers"] == [SITE]
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["code_challenge_methods_supported"] == ["S256"]
