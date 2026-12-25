import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import ApiToken, User

TOKEN_LIFETIME = timedelta(days=30)


def _scramble(password: str, salt: bytes) -> bytes:
    # scrypt is slow on purpose, which makes guessing passwords expensive
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scramble(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, expected = stored.split(":")
    actual = _scramble(password, bytes.fromhex(salt))
    return hmac.compare_digest(actual, bytes.fromhex(expected))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(session: Session, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    session.add(
        ApiToken(
            token_hash=_hash_token(token),
            user_id=user_id,
            expires_at=datetime.now(timezone.utc) + TOKEN_LIFETIME,
        )
    )
    return token  # shown once; the database keeps only the hash


def delete_token(session: Session, token: str) -> None:
    session.execute(delete(ApiToken).where(ApiToken.token_hash == _hash_token(token)))


def get_user_by_token(session: Session, token: str) -> User | None:
    return session.scalar(
        select(User)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(
            ApiToken.token_hash == _hash_token(token),
            ApiToken.expires_at > datetime.now(timezone.utc),
        )
    )
