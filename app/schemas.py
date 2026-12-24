from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
ALLERGENS = {"gluten", "dairy", "egg", "peanut", "tree_nut", "soy", "shellfish"}

# Everyday words and the dataset names they mean
ALLERGEN_WORDS = {
    "peanuts": ["peanut"],
    "nuts": ["peanut", "tree_nut"],  # unclear, so block both to be safe
    "tree_nuts": ["tree_nut"],
    "eggs": ["egg"],
    "milk": ["dairy"],
    "lactose": ["dairy"],
    "wheat": ["gluten"],
    "soya": ["soy"],
    "prawn": ["shellfish"],
    "prawns": ["shellfish"],
}


class Profile(BaseModel):
    diet: Diet
    allergens: list[str] = []
    city: str
    budget: int = Field(default=500, gt=0)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, words: list[str]) -> list[str]:
        found = set()
        for word in words:
            name = word.strip().lower().replace(" ", "_").replace("-", "_")
            names = ALLERGEN_WORDS.get(name, [name])
            if not ALLERGENS.issuperset(names):
                # Refuse instead of ignoring it, or the user would feel protected
                raise ValueError(f"'{word}' is not tracked. Use: {sorted(ALLERGENS)}")
            found.update(names)
        return sorted(found)

    @field_validator("city")
    @classmethod
    def clean_city(cls, city: str) -> str:
        for known in CITIES:
            if known.lower() == city.strip().lower():
                return known
        raise ValueError(f"Twiggy only delivers in: {CITIES}")


class ProfileWithAddress(Profile):
    model_config = ConfigDict(from_attributes=True)

    address: str = Field(min_length=5, max_length=300)


class SignUp(ProfileWithAddress):
    email: Email
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: Email
    password: str


class TokenOut(BaseModel):
    token: str