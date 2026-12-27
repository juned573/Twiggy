"""Genie, Twiggy's chat assistant. Gemini suggests tool calls, this code runs them.

Gemini can't place orders. This code does that when the user says yes to a preview.
"""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

import anyio.to_thread
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from app import cart, genie_tools
from app.db import SessionLocal
from app.gemini import GeminiError, stream_answer
from app.mcp_server import INSTRUCTIONS, NOT_FOR_GENIE, mcp
from app.models import Chat, User
from app.rules import TwiggyError

logger = logging.getLogger(__name__)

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
- If they ask what suits the weather or the time, or say you choose, use food_for_now.
- Suggest only dishes that a tool returned.
- If they ask you to order or get food, or say how many people it is for, pick the one
  best rated match. Add only that dish, with the full quantity, like 2 for two people.
  Set then_preview, so the app shows the preview at once. If they limit the total or
  the time, stay inside that limit.
- If they only ask to see or suggest food, or name just a taste, don't add anything.
- If they say "add", add one dish and don't call preview_order. Ask what else they
  would like from that restaurant, or if you should order.

Changing the cart:
- One order comes from one restaurant. Follow the message in a search result about this.
- "Add", "also" or "something else" means one more dish. Everything in the cart stays.
- Remove or swap a dish only if the user asks for it. To swap, search first, then set the
  old one to 0 and add the new one. For "something less spicy", search with only max_spice
  below the old dish's spice.
- If they want two different things, like sweet and spicy, use find_both. Name a dish
  and its restaurant for each of the two.

Budget:
- The budget is for the whole order, not for each dish. By default, suggest only what fits.
- If nothing fits, say so and ask if they want to see something above their budget.
- If they name a dish and it takes the cart over budget, still add it. Then say by how much
  it is over, and ask if you should remove a dish or keep everything. Don't preview yet.
- A new budget ("my budget is 300") counts from now on, so save it with change_budget. A
  limit for one dish ("something under 150") is only a search.
- After change_budget, say the new budget and that the cart is unchanged. Don't preview.

Ordering:
- Call preview_order when they want to order. The app then shows the total, address and
  delivery time, and asks for a yes. Don't repeat that.
- If they want to stay in their budget, offer a smaller quantity or a cheaper dish.
- You don't have place_order. The app places the order when the user types yes.
- Say an order is placed only if the [App note] in the latest message lists it.

Being honest:
- If a named dish or restaurant isn't found, first say "Sorry, biryani isn't available right
  now", with its name. Then say "We could try something else" with a dish that was found.
- If dishes were left out for an allergy or diet, always give that as the reason, like "I
  can't offer you Chinese food, because it lists soy and you're allergic to soy". Never say
  that such a dish "isn't available".
- If the user says they are allergic to something, call add_allergies first, then answer.
  Twiggy can only check gluten, dairy, egg, peanut, tree nut, soy and shellfish. For any other
  allergy, like kiwi, say that Twiggy can't check it and that nothing was saved. Never say
  you noted it, and tell them to ask the restaurant.
- Twiggy has no halal information. If asked, say you can't confirm it.
- An [App note] comes from the app, not from the user. Never mention it.
"""

# Only these words can order, so "yes but make it two" is not a yes
YES = set("yes yeah yep yup haan han haa ha ji हाँ हां हा जी यस".split())
# Sounds like a yes, but not clear enough to spend money on
ALMOST_YES = set("ok okay sure confirm confirmed proceed place order done final".split())
POLITE = set("please pls go ahead do it the this my now thanks".split())
POLITE |= set("karo kar do hai theek bhai कर दो करो".split())
# The button "Yes, go over budget"
POLITE |= set("over budget se upar chalega बजट से ऊपर चलेगा".split())


# Gemini may take dishes out of the cart only after one of these words
REMOVE = set("remove delete drop instead replace swap switch exchange empty clear".split())
REMOVE |= set("less fewer reduce cheaper milder without cancel change not don't dont".split())
REMOVE |= set("hata hatao hatado hataye nikal nikalo badal badlo khali bina kam jagah".split())
REMOVE |= set("हटा हटाओ हटाएँ हटाइए हटाएं निकाल निकालो निकालिए बदल बदलो बदलिए खाली कम बिना जगह".split())
# Genie's own question, like "Should I remove the pav bhaji?"
ASKED = set("remove replace swap empty hata hataun hatau nikal badal".split())
ASKED |= set("हटा हटाऊँ हटाऊं हटाना निकाल बदल खाली".split())
KEEP = set("no nahi nahin keep add नहीं रखो रखिए जोड़ो".split())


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


def last_words(history: list) -> str:
    """What Genie said last."""
    said = [step for step in history if step["type"] == "model_output"]
    return said[-1]["content"][0]["text"] if said else ""


def wants_removal(message: str, history: list) -> bool:
    """Did the user ask to take something out, or say yes when Genie asked that?"""
    words = words_of(message.lower().replace("less than", "").replace("?", " "))
    if "budget" in words or "बजट" in words:
        words -= {"change", "badal", "badlo", "बदल", "बदलो", "बदलिए", "kam", "कम", "less"}
    if words & REMOVE:
        return True
    return bool(words_of(last_words(history).replace("?", " ")) & ASKED) and not words & KEEP


@dataclass
class Turn:
    user_id: int
    prompt: str
    waiting: str | None  # the preview that a yes would approve
    situation: str  # the cart and the latest order
    history: list = field(default_factory=list)  # the chat so far, for Gemini
    to_confirm: str | None = None  # the preview the next message can approve


def start_turn(user_id: int, message: str, is_button: bool) -> Turn:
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
        # Gemini isn't asked for a button or a yes, so skip collecting the facts
        answers_preview = is_yes(message) or is_almost_yes(message)
        no_ai = is_button or (chat.confirmation_id and answers_preview)
        turn = Turn(
            user_id=user_id,
            prompt=prompt,
            waiting=chat.confirmation_id,
            history=(chat.history or []) if recent else [],
            situation="" if no_ai else genie_tools.situation(session, user),
        )
        chat.confirmation_id = None  # only the very next message can be the yes
        session.commit()
        return turn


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
    """Same call as an outside client makes, minus the HTTP."""
    access = AccessToken(token="genie", client_id=str(user_id), scopes=[])
    signed_in = auth_context_var.set(AuthenticatedUser(access))
    try:
        return (await mcp.call_tool(name, arguments)).structured_content
    finally:
        auth_context_var.reset(signed_in)


def run_own_tool(user_id: int, name: str, arguments: dict) -> dict:
    with SessionLocal() as session:
        user = session.get(User, user_id)
        result = genie_tools.TOOLS[name](session, user, **arguments)
        return result if isinstance(result, dict) else result.model_dump(mode="json")


# These aren't dish names. The profile already takes care of the diet.
NOT_A_DISH = set("jain veg vegetarian food lunch dinner meal".split())


def basket_of(user_id: int) -> cart.CartOut:
    with SessionLocal() as session:
        return cart.view(session, session.get(User, user_id))


def explain_missing(user_id: int, basket: cart.CartOut, arguments: dict) -> dict:
    with SessionLocal() as session:
        user = session.get(User, user_id)
        return genie_tools.not_in_this_restaurant(
            session, user, basket, arguments
        ).model_dump(mode="json")


async def above_the_limit(user_id: int, arguments: dict) -> dict:
    """The same search without a price limit, to say what exists above it."""
    no_limit = {"max_price": cart.HIGHEST_BUDGET}
    found = await run_mcp_tool(user_id, "search_restaurants", arguments | no_limit)
    if found["restaurants"]:
        dish = found["restaurants"][0]["dishes"][0]
        found["message"] = (
            f"Nothing fits the price limit, but there is food above it, like {dish['name']} "
            f"for Rs {dish['price']}. If the user asked to add this very dish, add it. "
            "Otherwise add nothing. Say that nothing fits, and ask if they want to see "
            "something above their budget."
        )
    return found


async def search(user_id: int, arguments: dict, swapping: bool = False) -> dict:
    """Searches the cart's restaurant if there is one, else the whole city."""
    if words_of(arguments.get("text") or "") <= NOT_A_DISH:
        arguments = {k: v for k, v in arguments.items() if k != "text"}
    basket = await anyio.to_thread.run_sync(basket_of, user_id)
    left = basket.budget - basket.total
    if basket.items:
        arguments = arguments | {"restaurant_id": basket.restaurant_id}
        # First only what still fits the budget, together with the cart
        above_what_is_left = left < (arguments.get("max_price") or basket.budget)
        if not swapping and above_what_is_left and left > 0:
            found = await run_mcp_tool(
                user_id, "search_restaurants", arguments | {"max_price": left}
            )
            if found["restaurants"]:
                return found
    found = await run_mcp_tool(user_id, "search_restaurants", arguments)
    if found["restaurants"]:
        if basket.items and not swapping and above_what_is_left:
            found["message"] += (
                f" Each of these takes the cart over the budget of Rs {basket.budget}. "
                "If the user asked to add this dish, add it and say by how much it is over. "
                "Otherwise ask first if they want something above their budget."
            )
        return found
    above = await above_the_limit(user_id, arguments)
    # Dishes above the limit can be left out for an allergy too
    why = "; ".join(found["left_out"] or (not above["restaurants"] and above["left_out"]) or [])
    if basket.items and above["restaurants"]:
        return above
    if basket.items and not why:
        whole_city = {k: v for k, v in arguments.items() if k != "restaurant_id"}
        elsewhere = await run_mcp_tool(user_id, "search_restaurants", whole_city)
        if elsewhere["restaurants"]:
            return await anyio.to_thread.run_sync(explain_missing, user_id, basket, arguments)
        dearer = await above_the_limit(user_id, whole_city)
        why = "; ".join(
            elsewhere["left_out"] or (not dearer["restaurants"] and dearer["left_out"]) or []
        )

    # Nothing matches. Give Gemini real dishes to suggest, so it doesn't invent one.
    wanted = arguments.get("text") or arguments.get("cuisine")
    if wanted:
        others = {k: v for k, v in arguments.items() if k not in ("text", "cuisine")}
        others["limit"] = 3
        if basket.items and left > 0:
            others["max_price"] = left
        # The closest first: no "paneer biryani" -> "paneer" -> "biryani" -> anything
        words = [word for word in wanted.split() if len(word) > 2]
        for closer in [{"text": word} for word in words] + [{}]:
            other = await run_mcp_tool(user_id, "search_restaurants", others | closer)
            if other["restaurants"]:
                break
        found["restaurants"] = other["restaurants"]
        found["message"] = (
            f"No restaurant has '{wanted}'. {found['message']} First say: \"Sorry, {wanted} "
            "isn't available right now.\" Then say that you could try something else, and suggest one of the "
            "dishes below."
        )
        if why:
            found["message"] = (
                f"'{wanted}' exists, but every match was left out. Reason: {why}. Tell the user "
                f"first: \"I can't offer you {wanted}, because\" and this reason, with the name of "
                "the allergen or diet. Don't say it isn't available. Then suggest one of the dishes below, which they can have."
            )
        elif above["restaurants"]:
            dish = above["restaurants"][0]["dishes"][0]
            found["message"] = (
                f"'{wanted}' exists only above the price limit, like {dish['name']} for Rs "
                f"{dish['price']}. Tell the user that. Suggest one of the dishes below, which "
                "fit, and ask if they would rather go above their budget."
            )
    return found


async def would_remove(user_id: int, name: str, arguments: dict) -> str | None:
    """What this call would take out of the cart, or None."""
    if name != "empty_cart" and (name != "add_to_cart" or arguments.get("quantity", 1) != 0):
        return None
    basket = await anyio.to_thread.run_sync(basket_of, user_id)
    names = [
        line.name
        for line in basket.items
        if name == "empty_cart" or line.dish_id == arguments.get("dish_id")
    ]
    return ", ".join(names) or None


async def run_tool(
    user_id: int, name: str, arguments: dict, swapping: bool = False
) -> tuple[bool, dict | str]:
    """Returns (worked, result)."""
    try:
        if name == "search_restaurants":
            return True, await search(user_id, arguments, swapping)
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
    if name in ("search_restaurants", "find_both", "food_for_now") and result["restaurants"]:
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
    if name == "add_allergies":
        return {"type": "allergens", "allergens": result["allergens"]}
    if name == "open_form":
        return {"type": "form", "form": result["opened"]}
    return None


async def show_preview(turn: Turn) -> AsyncIterator[dict]:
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
    else:  # over budget or above Rs 2,000: a second yes, with a new id
        turn.to_confirm = data["confirmation_id"]
        yield {"type": "confirm_again", "over_budget_by": data["over_budget_by"]}


async def ask_gemini(turn: Turn, message: str) -> AsyncIterator[dict]:
    shared = [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.input_schema,
        }
        for tool in await mcp.list_tools()
        if tool.name not in NOT_FOR_GENIE
    ]
    for tool in shared:
        if tool["name"] == "add_to_cart":
            tool["parameters"] = genie_tools.with_preview(tool["parameters"])
    request = {
        "system_instruction": turn.prompt,
        "tools": shared + genie_tools.DECLARATIONS,
    }
    may_remove = wants_removal(message.split("\n[App note:")[0], turn.history)
    said = {"type": "user_input", "content": [{"type": "text", "text": message}]}
    turn.history.append(said)
    price_limit = None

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
            elif not may_remove and (
                names := await would_remove(turn.user_id, name, arguments)
            ):
                worked, data = False, (
                    f"{names} stays in the cart, because the user didn't ask to remove it. "
                    "Add the new dish next to it. If that isn't possible, ask the user."
                )
            else:
                then_preview = arguments.pop("then_preview", False)
                if name == "search_restaurants":
                    # "Under 150" also counts for the next search, if Gemini forgets it
                    price_limit = arguments.get("max_price") or price_limit
                    if price_limit:
                        arguments["max_price"] = price_limit
                yield {"type": "tool", "name": name, "arguments": arguments}
                worked, data = await run_tool(turn.user_id, name, arguments, may_remove)
                if worked and (event := what_the_page_needs(name, arguments, data)):
                    yield event
                if worked and then_preview:
                    async for event in show_preview(turn):
                        yield event
                        if event["type"] == "problem":
                            data = {"cart": data, "preview_failed": event["text"]}
                    finished = turn.to_confirm is not None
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
    message = "That took too many steps. Please ask for less at once."
    yield {"type": "problem", "text": message}


async def reply(
    user_id: int,
    message: str,
    language: Language = "English",
    action: Literal["preview"] | None = None,
    page_said: str | None = None,
) -> AsyncIterator[dict]:
    """Answers one message, as a stream of events for the page."""
    try:
        turn = await anyio.to_thread.run_sync(
            start_turn, user_id, message, action is not None
        )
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
            note = f"{turn.situation}. Reply in {language}."
            if language == "Hindi":  # the page puts in the right Hindi names
                note += " Use Hindi letters (हिंदी). Only keep dish names as they are."
            if page_said:  # the page writes some messages itself, like "Kulfi goes well with it"
                note += (
                    f' The app\'s last message was: "{" ".join(page_said.split())}" If the user '
                    'says "add it" or "that one", they mean the dish it suggests, which is not in '
                    "the cart yet: search for it and add it, without a preview."
                )
            if is_yes(message):
                note += " No preview was waiting, so nothing was ordered."
            events = ask_gemini(turn, f"{message}\n[App note: {note}]")
        if events:
            async for event in events:
                yield event
        await anyio.to_thread.run_sync(end_turn, turn)
    except GeminiError as error:
        logger.exception("Gemini did not answer")
        yield {"type": "error", "busy": error.busy}
    except Exception:
        logger.exception("Genie could not answer")
        yield {"type": "error", "busy": False}
