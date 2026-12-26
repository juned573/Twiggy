import hmac
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import cart
from app.catalogue import city_rows
from app.db import SessionLocal
from app.models import ApiToken, AppRequest, User
from app.schemas import (
    Address,
    ChangePassword,
    Login,
    PasswordCheck,
    Profile,
    ProfileOut,
    ProfileUpdate,
    ResetPassword,
    SignUp,
    TokenAndCode,
    TokenOut,
)
from app.security import (
    create_token,
    delete_token,
    get_user_by_token,
    hash_code,
    hash_password,
    new_recovery_code,
    verify_password,
)

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)

# Checked when an email is unknown, so both kinds of failure take equally long
DUMMY_HASH = hash_password("not-a-real-password")

# Their passwords are in the README. If one person changed them, nobody else could log in
SHARED_ACCOUNTS = {"demo_veg", "demo_nonveg"}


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
    # No geocoding, so everyone is in the middle of the city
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
def sign_up(data: SignUp, session: SessionDep) -> TokenAndCode:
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
    code = new_recovery_code(user)
    token = create_token(session, user.id)
    session.commit()
    return TokenAndCode(token=token, recovery_code=code)


def find_by_login(session: Session, login: str) -> User | None:
    return session.scalar(
        select(User).where(or_(User.email == login, User.username == login))
    )


@router.post("/auth/login")
def log_in(data: Login, session: SessionDep) -> TokenOut:
    user = find_by_login(session, data.login)
    stored = user.password_hash if user and user.password_hash else DUMMY_HASH
    if not verify_password(data.password, stored) or stored == DUMMY_HASH:
        raise HTTPException(401, "Wrong username, email or password")
    token = create_token(session, user.id)
    session.commit()
    return TokenOut(token=token)


def not_shared(user: User) -> None:
    if user.username in SHARED_ACCOUNTS:
        raise HTTPException(403, "Everyone shares this demo account, so its password stays")


def set_password(session: Session, user: User, password: str) -> str:
    """Also logs out every browser and AI app, in case someone else was using them."""
    user.password_hash = hash_password(password)
    for table in (ApiToken, AppRequest):
        session.execute(delete(table).where(table.user_id == user.id))
    return create_token(session, user.id)


@router.post("/auth/reset")
def reset_password(data: ResetPassword, session: SessionDep) -> TokenAndCode:
    """For a forgotten password. The recovery code works once and is then replaced."""
    user = find_by_login(session, data.login)
    stored = user.recovery_hash if user and user.recovery_hash else ""
    if not hmac.compare_digest(hash_code(data.code), stored):
        raise HTTPException(401, "The username or the recovery code is not right")
    not_shared(user)
    token = set_password(session, user, data.password)
    code = new_recovery_code(user)
    session.commit()
    return TokenAndCode(token=token, recovery_code=code)


def check_password(user: User, password: str) -> None:
    not_shared(user)
    if not user.password_hash or not verify_password(password, user.password_hash):
        # Not 401, because the website logs out on that
        raise HTTPException(403, "Your current password is not right")


@router.put("/auth/password")
def change_password(
    data: ChangePassword, user: CurrentUser, session: SessionDep
) -> TokenOut:
    check_password(user, data.current)
    token = set_password(session, user, data.password)
    session.commit()
    return TokenOut(token=token)


@router.post("/auth/recovery-code")
def recovery_code(data: PasswordCheck, user: CurrentUser, session: SessionDep) -> dict:
    """A new code, for older accounts or if the first one is lost."""
    check_password(user, data.password)
    code = new_recovery_code(user)
    session.commit()
    return {"recovery_code": code}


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
    """For the organisers' tests: a fresh user with this profile."""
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
