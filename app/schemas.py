from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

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


def known_city(city: str) -> str:
    for known in CITIES:
        if known.lower() == city.strip().lower():
            return known
    raise ValueError(f"Twiggy only delivers in: {CITIES}")


City = Annotated[str, AfterValidator(known_city)]


class Profile(BaseModel):
    diet: Diet
    allergens: list[str] = []
    city: City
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


class ProfileUpdate(Profile):
    # Left out: keep the old address
    address: str | None = Field(None, min_length=5, max_length=300)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    username: str | None
    email: str
    address: str
    city: str
    diet: Diet
    allergens: list[str]
    budget: int
    choices_made: bool


Text = StringConstraints(strip_whitespace=True, max_length=80)


class Address(BaseModel):
    home: Annotated[str, Text, Field(min_length=1)]
    block: Annotated[str, Text] = ""
    street: Annotated[str, Text, Field(min_length=3)]
    area: Annotated[str, Text] = ""
    pin: str = Field(pattern=r"^[1-9][0-9]{5}$")

    def in_one_line(self, city: str) -> str:
        parts = [self.home, self.block, self.street, self.area, f"{city} {self.pin}"]
        return ", ".join(part for part in parts if part)


class SignUp(BaseModel):
    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=2, max_length=60),
        Field(pattern=r"^[^\d<>@]+$"),
    ]
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z][A-Za-z0-9_.]{2,19}$"
        ),
    ]
    email: Email
    password: str = Field(min_length=8, max_length=128)
    city: City


class Login(BaseModel):
    login: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True)]
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    token: str
