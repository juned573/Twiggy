"""Extra tools that only Genie has. The shared ones are in mcp_server.py."""

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import cart, catalogue, orders, today
from app.models import Chat, User
from app.rules import TwiggyError
from app.schemas import ALLERGENS, known_allergens


def text(description: str) -> dict:
    return {"type": "string", "description": description}


def declare(name: str, description: str, required: bool = True, **properties) -> dict:
    parameters = {"type": "object", "properties": properties}
    if required and properties:
        parameters["required"] = list(properties)
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": parameters,
    }


CRAVING = (
    "A word from a dish name, a cuisine, or one of: sweet, spicy, mild, non-veg. "
    "'Masala' food means spicy"
)
DECLARATIONS = [
    declare(
        "find_both",
        "Find restaurants that have two different things, like sweet and spicy.",
        first=text(CRAVING),
        second=text(CRAVING),
    ),
    declare(
        "food_for_now",
        "Dishes that suit the weather and the time of day. Only if the user asks for "
        "that, or tells you to choose. Not for a vague wish like 'something nice'.",
    ),
    declare("empty_cart", "Remove everything from the cart, when the user asks for it."),
    declare(
        "my_usual",
        "The meal this user orders most often, with its restaurant and dish ids. Use it for "
        "'my usual', also if they name the restaurant. Then add the dishes straight away, "
        "without a search or menu.",
    ),
    declare(
        "change_budget",
        "Change the user's budget, when they ask for it. If they give no amount, ask for it "
        "first. The cart stays as it is.",
        rupees={"type": "integer", "minimum": cart.LOWEST_BUDGET, "maximum": cart.HIGHEST_BUDGET},
    ),
    declare(
        "add_allergies",
        "Save the user's own allergies in their profile, so the app blocks those dishes from "
        "now on. Use it before searching, when they say they are allergic to something. Not "
        "for a friend's allergy, a question, or a dislike like 'no peanuts today'.",
        allergens={
            "type": "array",
            "items": {"type": "string", "enum": sorted(ALLERGENS)},
            "description": "'Nuts' means both peanut and tree_nut",
        },
    ),
    declare(
        "open_form",
        "Open a form in the app. The user fills it in there. Use it when they want to "
        "change their address, city or diet, or remove an allergy.",
        form={"type": "string", "enum": ["address", "food_choices"]},
    ),
]


def with_preview(parameters: dict) -> dict:
    """Lets Genie add a dish and show the preview in one step, which saves an AI call."""
    then_preview = {
        "type": "boolean",
        "description": "True if the user asked to order this. Then the app also shows "
        "the preview and asks for a yes. False if they only said add",
    }
    properties = parameters["properties"] | {"then_preview": then_preview}
    return parameters | {"properties": properties}


class Craving(BaseModel):
    """The dishes Genie found, and what to tell the user about them."""

    message: str
    restaurants: list[catalogue.RestaurantOut] = []


def find_both(session: Session, user: User, first: str, second: str) -> Craving:
    found, restaurants = catalogue.with_both(session, user, first, second)
    if found:
        message = f"These open restaurants have both {first} and {second}."
    elif missing := [
        craving
        for craving in (first, second)
        if not any(catalogue.is_like(dish, r, craving) for r in restaurants for dish in r.dishes)
    ]:
        remember(session, user, [])
        message = (
            f"First say: \"Sorry, {' and '.join(missing)} isn't available right now.\" Then "
            "suggest something else: a dish below, or ask what they would like."
        )
    else:
        remember(session, user, [first, second])
        message = (
            f"No open restaurant in {user.city} has both {first} and {second} for this "
            "user. Say so, then suggest two orders: one dish from each restaurant below. "
            "The app reminds the user about the second one after the first order."
        )
    return Craving(message=message, restaurants=restaurants)


def food_for_now(session: Session, user: User) -> Craving:
    now = today.for_user(session, user)
    best = []
    for food in now.foods[:3]:
        filters = catalogue.SearchFilters(text=food, limit=1)
        for restaurant in catalogue.search(session, user, filters):
            restaurant.dishes = restaurant.dishes[:1]
            best.append(restaurant)
    message = f"{today.in_words(user.city, now)}. Suggest one or two of these."
    return Craving(message=message, restaurants=best)


def empty_cart(session: Session, user: User) -> cart.CartOut:
    return cart.empty(session, user)


def my_usual(session: Session, user: User) -> orders.UsualOut:
    meal = orders.usual(session, user)
    if meal is None:
        raise TwiggyError("This user has no past orders yet")
    return meal


def change_budget(session: Session, user: User, rupees: int) -> dict:
    basket = cart.change_budget(session, user, int(rupees))
    return {
        "budget": basket.budget,
        "cart_total": basket.total,
        "message": "Tell the user the new budget and that their cart is unchanged. "
        + (basket.message or "Don't show a preview unless they asked to order."),
    }


def add_allergies(session: Session, user: User, allergens: list[str]) -> dict:
    """Only adds. To remove an allergy, the user has to open the form."""
    try:
        new = set(known_allergens(allergens))
    except ValueError as error:
        raise TwiggyError(f"{error}. Tell the user that Twiggy can't check for this") from error
    if not new:
        raise TwiggyError("Nothing was saved. Tell the user that Twiggy can't check for this")
    user.allergens = sorted(new | set(user.allergens))
    session.commit()
    message = f"Saved. Tell the user that dishes with {', '.join(sorted(new))} are blocked now."
    basket = cart.view(session, user)
    if blocked := [line.name for line in basket.items if line.problem]:
        message += f" {', '.join(blocked)} in the cart can't be ordered now. Ask to remove it."
    return {"allergens": user.allergens, "message": message}


def open_form(session: Session, user: User, form: str) -> dict:
    return {"opened": form}


TOOLS = {
    tool.__name__: tool
    for tool in (
        find_both, food_for_now, empty_cart, my_usual, change_budget, add_allergies, open_form,
    )
}


# ---- wishes: food the user asked for that needs a second order


def remember(session: Session, user: User, wishes: list[str]) -> None:
    chat = session.get(Chat, user.id)
    if chat:
        chat.wish = "|".join(wish for wish in wishes if wish)
        session.commit()


def take_wish(session: Session, user: User, dish_ids: list[str]) -> str | None:
    """The first wish that the order just placed does not cover."""
    chat = session.get(Chat, user.id)
    if chat is None or not chat.wish:
        return None
    city = catalogue.whole_city(session, user)
    ordered = [(d, r) for r in city for d in r.dishes if d.id in dish_ids]
    left = [
        wish
        for wish in chat.wish.split("|")
        if not any(catalogue.is_like(dish, place, wish) for dish, place in ordered)
    ]
    chat.wish = "|".join(left[1:]) or None
    session.commit()
    return left[0] if left else None


def not_in_this_restaurant(
    session: Session, user: User, basket: cart.CartOut, arguments: dict
) -> Craving:
    """Used when the cart's restaurant doesn't have what the user asked for."""
    wish = arguments.get("text") or arguments.get("cuisine") or ""
    if not wish and arguments.get("min_spice"):
        wish = "spicy"
    remember(session, user, [wish])
    return Craving(
        message=f"The cart is from {basket.restaurant_name}, which has nothing like "
        "this for the user. One order comes from one restaurant. Tell them that "
        f"{basket.restaurant_name} doesn't have it, that after this order they can order "
        "again and you will find it at another restaurant, and that they can refer to "
        f"the menu of {basket.restaurant_name} to add something else."
    )


# ---- what Genie should know before it answers


def situation(session: Session, user: User) -> str:
    basket = cart.view(session, user)
    if basket.items:
        lines = ", ".join(f"{i.quantity} {i.name} ({i.dish_id})" for i in basket.items)
        left = basket.budget - basket.total
        facts = [
            f"Cart: {lines} from {basket.restaurant_name}, Rs {basket.total}, "
            + (f"Rs {left} of the budget left" if left >= 0 else f"Rs {-left} over budget")
        ]
    else:
        facts = ["The cart is empty"]
    latest = orders.recent(session, user, limit=1)
    if latest:
        order = latest[0]
        facts.append(
            f"Latest order: {order.id} from {order.restaurant_name}, {order.status}, "
            + (
                f"can cancel for {order.seconds_to_cancel}s"
                if order.can_cancel
                else "too late to cancel"
            )
        )
    return ". ".join(facts)
