from app.models import Dish, User


class TwiggyError(Exception):
    """The message is safe to show to the user or the AI."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def diet_allows(diet: str, dish: Dish) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    return dish.veg_type == "veg"


def blocked_reason(user: User, dish: Dish) -> str | None:
    """Why this user can't have this dish, or None if they can."""
    clash = sorted(set(user.allergens) & set(dish.allergens))
    if clash:
        return f"Contains your allergen: {', '.join(clash)}"
    if not diet_allows(user.diet, dish):
        return f"Does not fit your {user.diet} diet"
    return None