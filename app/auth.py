import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Restaurant, User
from app.schemas import Login, Profile, ProfileWithAddress, SignUp, TokenOut
from app.security import (
    create_token,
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
    lat, lng = session.execute(
        select(func.avg(Restaurant.lat), func.avg(Restaurant.lng)).where(
            Restaurant.city == city
        )
    ).one()
    return lat, lng


def add_user(
    session: Session, profile: Profile, email: str, address: str, password_hash=None
) -> User:
    lat, lng = city_centre(session, profile.city)
    user = User(
        email=email,
        password_hash=password_hash,
        address=address,
        city=profile.city,
        lat=lat,
        lng=lng,
        diet=profile.diet,
        allergens=profile.allergens,
        budget=profile.budget,
    )
    session.add(user)
    session.flush()  # gives the user an id
    return user


@router.post("/auth/signup", status_code=201)
def sign_up(data: SignUp, session: SessionDep) -> TokenOut:
    try:
        user = add_user(
            session, data, data.email, data.address, hash_password(data.password)
        )
    except IntegrityError:
        raise HTTPException(409, "This email is already registered") from None
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)


@router.post("/auth/login")
def log_in(data: Login, session: SessionDep) -> TokenOut:
    user = session.scalar(select(User).where(User.email == data.email))
    stored = user.password_hash if user and user.password_hash else DUMMY_HASH
    if not verify_password(data.password, stored) or stored == DUMMY_HASH:
        raise HTTPException(401, "Wrong email or password")
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)


@router.get("/profile")
def read_profile(user: CurrentUser) -> ProfileWithAddress:
    return ProfileWithAddress.model_validate(user)


@router.put("/profile")
def update_profile(
    data: ProfileWithAddress, user: CurrentUser, session: SessionDep
) -> ProfileWithAddress:
    if data.city != user.city:
        user.lat, user.lng = city_centre(session, data.city)
    for field, value in data.model_dump().items():
        setattr(user, field, value)
    session.commit()
    return data


@router.post("/eval/token")
def eval_token(profile: Profile, session: SessionDep) -> TokenOut:
    """Create a fresh test user, as the project brief requires."""
    email = f"eval-{secrets.token_hex(8)}@example.invalid"
    user = add_user(session, profile, email, f"City centre, {profile.city}")
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)