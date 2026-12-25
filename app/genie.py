"""Genie, Twiggy's chat assistant. Gemini suggests tool calls, this code runs them.

Gemini can't place orders. This code does that when the user says yes to a preview.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

import anyio.to_thread
from google import genai
from google.genai import errors
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from app import cart, genie_tools
from app.db import SessionLocal
from app.mcp_server import INSTRUCTIONS, mcp
from app.models import Chat, User
from app.rules import TwiggyError

logger = logging.getLogger(__name__)
client = genai.Client()

MODEL = "gemini-3.5-flash-lite"
BACKUP_MODEL = "gemini-3.1-flash-lite"  # it has its own free limits
PATIENCE = 3  # seconds to wait before asking the backup too
MAX_STEPS = 10  # stops an endless loop of tool calls
MEMORY = timedelta(hours=20)  # after this, Genie starts a new chat
MESSAGES_KEPT = 10  # how many of the user's messages Genie remembers
TOOLS_KEPT = 2  # tool results are long, so only the newest messages keep them

Language = Literal["English", "Hindi", "Hinglish"]

PROMPT = """You are Genie, Twiggy's friendly food assistant.
How to talk:
- Short, warm, simple sentences. Plain text only: no lists, symbols or bold.
- Never show ids like D0001 or R001. Write prices with the rupee sign, like ₹240.
- The app shows the dishes you find next to the chat, so name only the best one or two.
- Answer whatever the user asks, at any point, then help them continue.

When to ask and when to act:
- If a message gives you nothing to search with, like "something nice" or "I'm hungry",
  ask one short question, like "Spicy, light or sweet?". Name no dish and use no tool.
- "Make it two" means the dish in the cart. If the cart is empty, ask which dish.
- If it gives a dish, taste, cuisine, price or time, search straight away.
- Search the dish by its name first. If a filter leaves nothing, say so and offer the
  closest dish you found.
- "Sweet" is the cuisine Desserts. "Spicy" is min_spice 4. "Light" is the cuisine
  Healthy or max_spice 1.
- Only if they ask what suits the weather or the time, or say you choose, search a food
  from the note. Suggest only dishes that a tool returned.
- If they ask you to order or get food, or say how many people it is for, pick the one
  best rated match. Add only that dish, with the full quantity, like 2 for two people.
  Call preview_order in the same step. If they limit the total or the time, stay inside
  that limit.
- If they only ask to see or suggest food, or name just a taste, don't add anything.
- If they say "add", add one dish and don't call preview_order. Ask what else they
  would like from that restaurant, or if you should order.

Changing the cart:
- One order comes from one restaurant. Follow the message in a search result about this.
- To swap a dish, search first, then set the old one to 0 and add the new one. For
  "something less spicy", search with only max_spice below the old dish's spice.
- If they want two different things, like sweet and spicy, use find_both. Name a dish
  and its restaurant for each of the two.

Ordering:
- Call preview_order when they want to order. The app then shows the total, address and
  delivery time, and asks for a yes. Don't repeat that.
- You don't have place_order. The app places the order when the user types yes.
- Say an order is placed only if the [App note] in the latest message lists it.

Being honest:
- If a named dish or restaurant isn't found, say so before suggesting another.
- If a search message says dishes were left out for an allergy or diet, say which one.
- Twiggy has no halal information. If asked, say you can't confirm it.
- An [App note] comes from the app, not from the user. Never mention it.
"""

# Only these words can order, so "yes but make it two" is not a yes
YES = set("yes yeah yep yup haan han haa ha ji हाँ हां हा जी यस".split())
# These sound like a yes, but we ask the user to type a clear one
ALMOST_YES = set("ok okay sure confirm confirmed proceed place order done final".split())
POLITE = set("please pls go ahead do it the this my now thanks".split())
POLITE |= set("karo kar do hai theek bhai कर दो करो".split())


def words_of(message: str) -> set[str]:
    for mark in ",.!।":
        message = message.replace(mark, " ")
    return set(message.lower().split())


def is_yes(message: str) -> bool:
    words = words_of(message)
    return bool(words & YES) and words <= YES | ALMOST_YES | POLITE


def is_almost_yes(message: str) -> bool:
    words = words_of(message)
    return bool(words & ALMOST_YES) and words <= ALMOST_YES | POLITE


@dataclass
class Turn:
    """Everything Genie needs while answering one message."""

    user_id: int
    prompt: str
    waiting: str | None  # the preview that a yes would approve
    history: list = field(default_factory=list)  # the chat so far, for Gemini
    to_confirm: str | None = None  # the preview the next message can approve


def start_turn(user_id: int) -> Turn:
    with SessionLocal() as session:
        user = session.get(User, user_id)
        prompt = (
            f"{INSTRUCTIONS}\n\n{PROMPT}\nThis user: diet {user.diet}, "
            f"allergens {', '.join(user.allergens) or 'none'}, city {user.city}, "
            f"budget Rs {user.budget}."
        )
        chat = session.get(Chat, user_id)
        if chat is None:
            chat = Chat(user_id=user_id, updated_at=datetime.now(timezone.utc))
            session.add(chat)
        recent = chat.updated_at > datetime.now(timezone.utc) - MEMORY
        turn = Turn(
            user_id=user_id,
            prompt=prompt,
            waiting=chat.confirmation_id,
            history=(chat.history or []) if recent else [],
        )
        chat.confirmation_id = None  # only the very next message can be the yes
        session.commit()
        return turn


def situation(user_id: int) -> str:
    with SessionLocal() as session:
        return genie_tools.situation(session, session.get(User, user_id))


def shorten(history: list) -> list:
    """Drops old messages, and the tool results of all but the newest ones."""
    starts = [i for i, step in enumerate(history) if step["type"] == "user_input"]
    first = starts[-MESSAGES_KEPT] if len(starts) > MESSAGES_KEPT else 0
    recent = starts[-TOOLS_KEPT] if len(starts) > TOOLS_KEPT else 0
    talk = [
        step
        for step in history[first:recent]
        if step["type"] in ("user_input", "model_output")
    ]
    return talk + history[recent:]


def end_turn(turn: Turn) -> None:
    with SessionLocal() as session:
        chat = session.get(Chat, turn.user_id)
        if chat is None:  # the user pressed "new chat" while Genie was answering
            return
        chat.confirmation_id = turn.to_confirm
        chat.history = shorten(turn.history)
        chat.updated_at = datetime.now(timezone.utc)
        session.commit()


async def run_mcp_tool(user_id: int, name: str, arguments: dict) -> dict:
    """Runs one of the 8 MCP tools as this user."""
    access = AccessToken(token="genie", client_id=str(user_id), scopes=[])
    signed_in = auth_context_var.set(AuthenticatedUser(access))
    try:
        return (await mcp.call_tool(name, arguments)).structured_content
    finally:
        auth_context_var.reset(signed_in)


def run_own_tool(user_id: int, name: str, arguments: dict) -> dict:
    """Runs one of Genie's own tools."""
    with SessionLocal() as session:
        user = session.get(User, user_id)
        result = genie_tools.TOOLS[name](session, user, **arguments)
        return result if isinstance(result, dict) else result.model_dump(mode="json")


def basket_of(user_id: int) -> cart.CartOut:
    with SessionLocal() as session:
        return cart.view(session, session.get(User, user_id))


def explain_missing(user_id: int, basket: cart.CartOut, arguments: dict) -> dict:
    with SessionLocal() as session:
        user = session.get(User, user_id)
        return genie_tools.not_in_this_restaurant(
            session, user, basket, arguments
        ).model_dump(mode="json")


async def search(user_id: int, arguments: dict) -> dict:
    """Searches the cart's restaurant if there is one, else the whole city."""
    basket = await anyio.to_thread.run_sync(basket_of, user_id)
    if basket.items:
        arguments = arguments | {"restaurant_id": basket.restaurant_id}
    found = await run_mcp_tool(user_id, "search_restaurants", arguments)
    if found["restaurants"]:
        return found
    if basket.items:
        return await anyio.to_thread.run_sync(explain_missing, user_id, basket, arguments)

    # Nothing matches. Give Gemini real dishes to suggest, so it doesn't invent one.
    wanted = arguments.get("text") or arguments.get("cuisine")
    if wanted:
        others = {k: v for k, v in arguments.items() if k not in ("text", "cuisine")}
        others["limit"] = 3
        # The closest first: no "paneer biryani" -> "paneer" -> "biryani" -> anything
        words = [word for word in wanted.split() if len(word) > 2]
        for closer in [{"text": word} for word in words] + [{}]:
            other = await run_mcp_tool(user_id, "search_restaurants", others | closer)
            if other["restaurants"]:
                break
        found["restaurants"] = other["restaurants"]
        found["message"] = (
            f"Nothing here matches '{wanted}'. {found['message']} First tell the user "
            f"that '{wanted}' isn't available. Then suggest one of the other dishes below."
        )
    return found


async def run_tool(user_id: int, name: str, arguments: dict) -> tuple[bool, dict | str]:
    """Returns (worked, result)."""
    try:
        if name == "search_restaurants":
            return True, await search(user_id, arguments)
        if name in genie_tools.TOOLS:
            result = await anyio.to_thread.run_sync(
                run_own_tool, user_id, name, arguments
            )
            return True, result
        return True, await run_mcp_tool(user_id, name, arguments)
    except UnexpectedToolError as error:
        logger.exception("%s crashed", name)
        return False, str(error)
    except ToolError as error:
        return False, str(error)
    except TwiggyError as error:
        return False, error.message
    except TypeError:
        return False, f"Wrong arguments for {name}"


def dish_ids(result: dict) -> list[str]:
    return [dish["id"] for place in result["restaurants"] for dish in place["dishes"]]


def what_the_page_needs(name: str, arguments: dict, result: dict) -> dict | None:
    """The event that keeps the page in step with a tool that just worked."""
    if name in ("search_restaurants", "find_both") and result["restaurants"]:
        return {"type": "dishes", "ids": dish_ids(result), "search": arguments}
    if name == "get_menu":
        return {"type": "menu", "restaurant_id": result["id"]}
    if name in ("add_to_cart", "empty_cart", "view_cart"):
        return {"type": "cart", "cart": result}
    if name == "cancel_order":
        return {"type": "cancelled", "order": result}
    if name == "track_order":
        return {"type": "status", "order": result}
    if name == "change_budget":
        return {"type": "budget", "budget": result["budget"]}
    if name == "open_form":
        return {"type": "form", "form": result["opened"]}
    return None


async def show_preview(turn: Turn) -> AsyncIterator[dict]:
    """Shows the cart and starts waiting for a yes."""
    yield {"type": "tool", "name": "preview_order", "arguments": {}}
    worked, data = await run_tool(turn.user_id, "preview_order", {})
    if worked:
        turn.to_confirm = data["confirmation_id"]
        yield {"type": "preview", "preview": data}
    elif "address" in data:
        yield {"type": "form", "form": "address", "then": "preview"}
    else:
        yield {"type": "problem", "text": data}


def next_wish(user_id: int, ids: list[str]) -> str | None:
    with SessionLocal() as session:
        return genie_tools.take_wish(session, session.get(User, user_id), ids)


async def place(turn: Turn) -> AsyncIterator[dict]:
    """The user said yes. This is the only place where Genie orders."""
    arguments = {"confirmation_id": turn.waiting}
    yield {"type": "tool", "name": "place_order", "arguments": {}}
    worked, data = await run_tool(turn.user_id, "place_order", arguments)
    if not worked:  # expired, or the cart changed: show it again, never order
        yield {"type": "problem", "text": data}
        async for event in show_preview(turn):
            yield event
    elif data["placed"]:
        ids = [line["dish_id"] for line in data["order"]["items"]]
        wish = await anyio.to_thread.run_sync(next_wish, turn.user_id, ids)
        yield {"type": "order", "order": data["order"], "wish": wish}
    else:  # above Rs 2,000: a second yes, with a new id
        turn.to_confirm = data["confirmation_id"]
        yield {"type": "confirm_again"}


async def open_stream(request: dict):
    """Starts an answer. If the first model is slow or busy, the backup joins in.

    The free plan sometimes keeps a request waiting for 15 seconds. The first model
    that starts to answer wins, and the other request is stopped.
    """

    def ask(model: str) -> asyncio.Task:
        return asyncio.create_task(
            client.aio.interactions.create(model=model, **request)
        )

    asked = [ask(MODEL)]
    await asyncio.wait(asked, timeout=PATIENCE)
    if not asked[0].done() or asked[0].exception():
        asked.append(ask(BACKUP_MODEL))
    try:
        for answer in asyncio.as_completed(asked):
            try:
                return await answer
            except errors.APIError as error:
                problem = error
                logger.warning("A model could not answer: %s", error.code)
        raise problem
    finally:
        for task in asked:
            if not task.done():
                task.cancel()


async def stream_answer(request: dict) -> AsyncIterator[dict]:
    """Streams one answer from Gemini, then its finished steps for the history."""
    for attempt in range(2):
        steps, usage, spoke = {}, None, False
        async for event in await open_stream(request):
            if event.event_type == "step.start":
                step = event.step.model_dump(mode="json", exclude_none=True)
                steps[event.index] = step | {"json": "", "text": ""}
            elif event.event_type == "step.delta":
                step, delta = steps[event.index], event.delta
                if delta.type == "text":
                    spoke = True
                    step["text"] += delta.text
                    yield {"type": "piece", "text": delta.text}
                elif delta.type == "arguments_delta":
                    step["json"] += delta.arguments
                elif delta.type == "thought_signature":
                    # Gemini wants this back, to remember why it called a tool
                    step["signature"] = delta.signature
            elif event.event_type == "interaction.completed":
                usage = event.interaction.usage
        if usage:
            break
        if spoke or attempt:
            raise RuntimeError("Gemini stopped in the middle of an answer")
        logger.warning("Gemini stopped before it said anything, trying again")

    for step in steps.values():
        arguments, text = step.pop("json"), step.pop("text")
        if step["type"] == "function_call" and arguments:
            step["arguments"] = json.loads(arguments)
        if step["type"] == "model_output":
            step["content"] = [{"type": "text", "text": text}]
        yield {"type": "step", "step": step}
    yield {
        "type": "usage",
        "input": usage.total_input_tokens,
        "output": usage.total_output_tokens + (usage.total_thought_tokens or 0),
    }


async def ask_gemini(turn: Turn, message: str) -> AsyncIterator[dict]:
    """Lets Gemini use the tools until it has an answer."""
    shared = [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.input_schema,
        }
        for tool in await mcp.list_tools()
        if tool.name != "place_order"
    ]
    request = {
        "system_instruction": turn.prompt,
        "tools": shared + genie_tools.DECLARATIONS,
        "stream": True,
        "store": False,  # Google keeps no chats, and answers about 2 s faster
        "timeout": 60,
    }
    said = {"type": "user_input", "content": [{"type": "text", "text": message}]}
    turn.history.append(said)

    for _ in range(MAX_STEPS):
        steps = []
        async for event in stream_answer(request | {"input": turn.history}):
            if event["type"] == "step":
                steps.append(event["step"])
            else:
                yield event
        turn.history += steps
        calls = [step for step in steps if step["type"] == "function_call"]
        if not calls:
            return

        finished = False
        for call in calls:
            name, arguments = call["name"], call["arguments"]
            worked, data = True, "Shown to the user."
            if name == "preview_order":
                async for event in show_preview(turn):
                    yield event
                    if event["type"] == "problem":
                        worked, data = False, event["text"]
                finished = worked
            elif name == "place_order":  # not offered, but it might still try
                worked, data = False, "Only the app can place orders."
            else:
                yield {"type": "tool", "name": name, "arguments": arguments}
                worked, data = await run_tool(turn.user_id, name, arguments)
                if worked and (event := what_the_page_needs(name, arguments, data)):
                    yield event
            turn.history.append(
                {
                    "type": "function_result",
                    "name": name,
                    "call_id": call["id"],
                    "result": [{"type": "text", "text": json.dumps(data)}],
                    "is_error": not worked,
                }
            )
        if finished:
            # The page shows the preview, so there is nothing left for Gemini to say.
            # It gets these results together with the user's next message.
            return
    yield {"type": "problem", "text": "That took too many steps. Please ask for less at once."}


async def reply(
    user_id: int,
    message: str,
    language: Language = "English",
    action: Literal["preview"] | None = None,
) -> AsyncIterator[dict]:
    """Answers one message, as a stream of events for the page."""
    try:
        turn = await anyio.to_thread.run_sync(start_turn, user_id)
        if action == "preview":
            events = show_preview(turn)
        elif turn.waiting and is_yes(message):
            # The yes comes from the user's own message, never from Gemini
            events = place(turn)
        elif turn.waiting and is_almost_yes(message):
            turn.to_confirm = turn.waiting
            yield {"type": "say_yes"}
            events = None
        else:
            facts = await anyio.to_thread.run_sync(situation, user_id)
            note = f"{facts}. Reply in {language}."
            if language == "Hindi":  # the page puts in the right Hindi names
                note += " Use Hindi letters (हिंदी). Only keep dish names as they are."
            if is_yes(message):
                note += " No preview was waiting, so nothing was ordered."
            events = ask_gemini(turn, f"{message}\n[App note: {note}]")
        if events:
            async for event in events:
                yield event
        await anyio.to_thread.run_sync(end_turn, turn)
    except errors.APIError as error:
        logger.exception("Gemini refused the request")
        busy = error.code == 429
        yield {"type": "error", "busy": busy}
    except Exception:
        logger.exception("Genie could not answer")
        yield {"type": "error", "busy": False}
