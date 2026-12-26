"""Tokens for AI apps like Claude, made by the user on the website."""

from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from app.auth import CurrentUser, SessionDep
from app.models import ApiToken
from app.rules import TwiggyError
from app.schemas import TokenOut
from app.security import create_token

router = APIRouter(prefix="/api/connect")


class Connections(BaseModel):
    active: int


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
    if not user.choices_made:  # or the AI app would order without knowing the allergies
        raise TwiggyError("Choose your diet and allergies first", 409)
    token = create_token(session, user.id, mcp_only=True)
    session.commit()
    return TokenOut(token=token)


@router.delete("", status_code=204)
def disconnect(user: CurrentUser, session: SessionDep) -> None:
    session.execute(
        delete(ApiToken).where(ApiToken.user_id == user.id, ApiToken.mcp_only)
    )
    session.commit()
