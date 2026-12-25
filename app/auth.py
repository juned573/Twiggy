import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import cart
from app.catalogue import city_rows
from app.db import SessionLocal
from app.models import User
from app.schemas import (
    Address,
    Login,
    Profile,
    ProfileOut,
    ProfileUpdate,
    SignUp,
    TokenOut,
)
from app.security import (
    create_token,
    delete_token,
    get_user_by_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)

# Checked when an email is unknown, so both kinds of failure take equally long
DUMMY_HASH = hash_password("not-a-real-password")


def get_session():
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    user = get_user_by_token(session, credentials.credentials) if credentials else None
    if user is None:
        raise HTTPException(401, "Missing, wrong or expired token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def city_centre(session: Session, city: str) -> tuple[float, float]:
    # We don't look up exact addresses, so we use the middle of the city
    places = {place.id: place for _, place in city_rows(session, city).values()}.values()
    lat = sum(place.lat for place in places) / len(places)
    lng = sum(place.lng for place in places) / len(places)
    return lat, lng


def add_user(session: Session, user: User) -> User:
    user.lat, user.lng = city_centre(session, user.city)
    session.add(user)
    session.flush()  # gives the user an id
    return user


@router.post("/auth/signup", status_code=201)
def sign_up(data: SignUp, session: SessionDep) -> TokenOut:
    taken = session.scalars(
        select(User).where(
            or_(User.email == data.email, User.username == data.username)
        )
    ).all()
    if any(user.email == data.email for user in taken):
        raise HTTPException(409, "This email already has an account. Please log in")
    if taken:
        raise HTTPException(409, "This username is taken. Please choose another")
    try:
        user = add_user(
            session,
            User(
                name=data.name,
                username=data.username,
                email=data.email,
                password_hash=hash_password(data.password),
                city=data.city,
                address="",
                # The strictest common diet, until the user chooses
                diet="veg",
                allergens=[],
                budget=500,
                choices_made=False,
            ),
        )
    except IntegrityError:  # two people signed up at the same moment
        raise HTTPException(409, "This username or email is taken") from None
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)


@router.post("/auth/login")
def log_in(data: Login, session: SessionDep) -> TokenOut:
    user = session.scalar(
        select(User).where(or_(User.email == data.login, User.username == data.login))
    )
    stored = user.password_hash if user and user.password_hash else DUMMY_HASH
    if not verify_password(data.password, stored) or stored == DUMMY_HASH:
        raise HTTPException(401, "Wrong username, email or password")
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)


@router.post("/auth/logout", status_code=204)
def log_out(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    if credentials:
        delete_token(session, credentials.credentials)
        session.commit()


@router.get("/profile")
def read_profile(user: CurrentUser) -> ProfileOut:
    return ProfileOut.model_validate(user)


@router.put("/profile")
def update_profile(
    data: ProfileUpdate, user: CurrentUser, session: SessionDep
) -> ProfileOut:
    if data.city != user.city:
        # The old address and cart belong to the old city
        cart.clear(session, user)
        user.lat, user.lng = city_centre(session, data.city)
        user.address = ""
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    user.choices_made = True
    session.commit()
    return ProfileOut.model_validate(user)


@router.put("/profile/address")
def update_address(
    data: Address, user: CurrentUser, session: SessionDep
) -> ProfileOut:
    user.address = data.in_one_line(user.city)
    session.commit()
    return ProfileOut.model_validate(user)


@router.post("/eval/token")
def eval_token(profile: Profile, session: SessionDep) -> TokenOut:
    """Create a fresh test user, as the project brief requires."""
    name = f"eval-{secrets.token_hex(8)}"
    user = add_user(
        session,
        User(
            name="Test user",
            username=name,
            email=f"{name}@example.invalid",
            address=f"City centre, {profile.city}",
            **profile.model_dump(),
        ),
    )
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)
