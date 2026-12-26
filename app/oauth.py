"""Sign-in for AI apps that can't take a pasted token, like ChatGPT (OAuth 2.1).

The MCP library checks the requests: client, return address, PKCE. This file stores the
data, and the user says yes or no on the website (see connect.py).
"""

import os
import secrets
from datetime import datetime, timedelta, timezone

from anyio.to_thread import run_sync
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import AiApp, AppRequest, User
from app.rules import TwiggyError
from app.security import TOKEN_LIFETIME, create_token, get_user_by_token, hash_token

SITE = os.environ.get("SITE_URL", "https://twiggy-psi-three.vercel.app").rstrip("/")
TIME_TO_DECIDE = timedelta(minutes=15)  # enough to sign up first
CODE_LIFETIME = timedelta(minutes=2)
THIS_COMPUTER = ("localhost", "127.0.0.1", "[::1]")
NEVER = ("javascript", "data", "vbscript", "file", "blob", "about")


def now() -> datetime:
    return datetime.now(timezone.utc)


def is_safe_address(url: AnyUrl) -> bool:
    """The browser goes here with the secret code, so plain http is only for this computer."""
    if url.scheme == "http":
        return url.host in THIS_COMPUTER
    return url.scheme not in NEVER  # https, or an installed app like cursor://


# ---- what the user sees and decides


def find_request(session: Session, request_id: str) -> tuple[AppRequest, AiApp]:
    row = session.execute(
        select(AppRequest, AiApp)
        .join(AiApp, AiApp.id == AppRequest.app_id)
        .where(
            AppRequest.id_hash == hash_token(request_id),
            AppRequest.code_hash.is_(None),
            AppRequest.expires_at > now(),
        )
        .with_for_update(of=AppRequest)
    ).first()
    if row is None:
        raise TwiggyError("This request has expired. Please connect again from the AI app", 404)
    return row.AppRequest, row.AiApp


def decide(session: Session, user: User, request_id: str, allow: bool) -> str:
    """Saves the answer. Returns the address that takes the user back to the AI app."""
    request, _ = find_request(session, request_id)
    back, state = request.details["redirect_uri"], request.details["state"]
    if not allow:
        session.delete(request)
        session.commit()
        return construct_redirect_uri(back, error="access_denied", state=state)
    code = secrets.token_urlsafe(32)
    request.user_id = user.id
    request.code_hash = hash_token(code)
    request.expires_at = now() + CODE_LIFETIME
    session.commit()
    return construct_redirect_uri(back, code=code, state=state)


# ---- what the AI app asks for


def load_app(app_id: str) -> OAuthClientInformationFull | None:
    with SessionLocal() as session:
        app = session.get(AiApp, app_id)
        return OAuthClientInformationFull.model_validate(app.details) if app else None


def save_app(info: OAuthClientInformationFull) -> None:
    if not all(is_safe_address(url) for url in info.redirect_uris):
        raise RegistrationError("invalid_redirect_uri", "Use https, or http on localhost")
    details = info.model_dump(mode="json", exclude_none=True)
    if len(str(details)) > 10_000:  # anyone can register, so keep it small
        raise RegistrationError("invalid_client_metadata", "Too much data")
    with SessionLocal() as session:
        session.add(AiApp(id=info.client_id, details=details))
        session.commit()


def save_request(app_id: str, params: AuthorizationParams) -> str:
    if params.resource and params.resource.rstrip("/") not in (SITE, f"{SITE}/mcp"):
        raise AuthorizeError("invalid_target", "These tokens are only for Twiggy")
    request_id = secrets.token_urlsafe(32)
    with SessionLocal() as session:
        session.execute(delete(AppRequest).where(AppRequest.expires_at < now()))
        session.add(
            AppRequest(
                id_hash=hash_token(request_id),
                app_id=app_id,
                details=params.model_dump(mode="json"),
                expires_at=now() + TIME_TO_DECIDE,
            )
        )
        session.commit()
    return f"{SITE}/?allow={request_id}"


def load_code(app_id: str, code: str) -> AuthorizationCode | None:
    with SessionLocal() as session:
        request = session.scalar(
            select(AppRequest).where(
                AppRequest.code_hash == hash_token(code), AppRequest.app_id == app_id
            )
        )
        if request is None:
            return None
        details = request.details
        return AuthorizationCode(
            code=code,
            client_id=app_id,
            expires_at=request.expires_at.timestamp(),
            scopes=details["scopes"] or [],
            code_challenge=details["code_challenge"],
            redirect_uri=details["redirect_uri"],
            redirect_uri_provided_explicitly=details["redirect_uri_provided_explicitly"],
            resource=details["resource"],
        )


def swap_code_for_token(code: str) -> OAuthToken:
    with SessionLocal() as session:
        # Deleting and reading in one step, so a code can't be used twice
        user_id = session.scalar(
            delete(AppRequest)
            .where(AppRequest.code_hash == hash_token(code))
            .returning(AppRequest.user_id)
        )
        if user_id is None:
            raise TokenError("invalid_grant", "This code was already used")
        token = create_token(session, user_id, mcp_only=True)
        session.commit()
    return OAuthToken(access_token=token, expires_in=int(TOKEN_LIFETIME.total_seconds()))


def check_token(token: str) -> AccessToken | None:
    with SessionLocal() as session:
        user = get_user_by_token(session, token, for_mcp=True)
        if user is None:
            return None
        return AccessToken(token=token, client_id=str(user.id), scopes=[])


class TwiggySignIn(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """What the MCP library calls. The database work runs in threads, so nobody waits."""

    async def get_client(self, client_id):
        return await run_sync(load_app, client_id)

    async def register_client(self, client_info):
        await run_sync(save_app, client_info)

    async def authorize(self, client, params):
        return await run_sync(save_request, client.client_id, params)

    async def load_authorization_code(self, client, authorization_code):
        return await run_sync(load_code, client.client_id, authorization_code)

    async def exchange_authorization_code(self, client, authorization_code):
        return await run_sync(swap_code_for_token, authorization_code.code)

    async def load_access_token(self, token):
        return await run_sync(check_token, token)

    # Tokens last 30 days and then the user signs in again, so there are no refresh tokens
    async def load_refresh_token(self, client, refresh_token):
        return None
