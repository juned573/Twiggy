import json
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete

from app import genie
from app.auth import CurrentUser, SessionDep
from app.models import Chat

router = APIRouter(prefix="/api")


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    language: genie.Language = "English"
    action: Literal["preview"] | None = None  # buttons that don't need the AI


@router.post("/chat")
async def chat(
    data: ChatMessage, user: CurrentUser, session: SessionDep
) -> StreamingResponse:
    """Sends Genie's events one by one, so the page can show each step live."""
    user_id = user.id
    session.close()  # an answer takes seconds, so free the database connection

    async def events() -> AsyncIterator[str]:
        async for event in genie.reply(
            user_id, data.message, data.language, data.action
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.delete("/chat", status_code=204)
def new_chat(user: CurrentUser, session: SessionDep) -> None:
    """Forgets the conversation. The cart and orders stay."""
    session.execute(delete(Chat).where(Chat.user_id == user.id))
    session.commit()
