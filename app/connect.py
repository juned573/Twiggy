"""Connecting AI apps: with a token the user copies, or by clicking "Allow" (oauth.py)."""

from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from app import oauth
from app.auth import CurrentUser, SessionDep
from app.models import ApiToken, User
from app.rules import TwiggyError
from app.schemas import TokenOut
from app.security import create_token

router = APIRouter(prefix="/api/connect")


class Connections(BaseModel):
    active: int


class Asking(BaseModel):
    app: str  # the name the app gave itself, so not proof of who it is
    goes_to: str  # where the browser goes after "Allow"


class Answer(BaseModel):
    allow: bool


class GoTo(BaseModel):
    url: str


def need_choices(user: User) -> None:
    if not user.choices_made:  # or the AI app would order without knowing the allergies
        raise TwiggyError("Choose your diet and allergies first", 409)


@router.get("/requests/{request_id}")
def who_is_asking(request_id: str, user: CurrentUser, session: SessionDep) -> Asking:
    request, app = oauth.find_request(session, request_id)
    address = urlsplit(request.details["redirect_uri"])
    return Asking(
        app=app.details.get("client_name", "An AI app")[:60],
        goes_to=address.netloc if address.scheme.startswith("http") else address.scheme,
    )


@router.post("/requests/{request_id}")
def answer(
    request_id: str, data: Answer, user: CurrentUser, session: SessionDep
) -> GoTo:
    if data.allow:
        need_choices(user)
    return GoTo(url=oauth.decide(session, user, request_id, data.allow))


@router.get("")
def count_tokens(user: CurrentUser, session: SessionDep) -> Connections:
    active = session.scalar(
        select(func.count())
        .select_from(ApiToken)
        .where(
            ApiToken.user_id == user.id,
            ApiToken.mcp_only,
            ApiToken.expires_at > datetime.now(timezone.utc),
        )
    )
    return Connections(active=active)


@router.post("", status_code=201)
def new_token(user: CurrentUser, session: SessionDep) -> TokenOut:
    need_choices(user)
    token = create_token(session, user.id, mcp_only=True)
    session.commit()
    return TokenOut(token=token)


@router.delete("", status_code=204)
def disconnect(user: CurrentUser, session: SessionDep) -> None:
    session.execute(
        delete(ApiToken).where(ApiToken.user_id == user.id, ApiToken.mcp_only)
    )
    session.commit()
