import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import ApiToken, User

TOKEN_LIFETIME = timedelta(days=30)
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0, O, 1 or I, they look alike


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


def new_recovery_code(user: User) -> str:
    """Replaces the user's old code. Shown once; the database keeps only the hash."""
    code = "-".join(
        "".join(secrets.choice(CODE_LETTERS) for _ in range(4)) for _ in range(4)
    )
    user.recovery_hash = hash_code(code)
    return code


def hash_code(code: str) -> str:
    return hash_token("".join(letter for letter in code.upper() if letter.isalnum()))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(session: Session, user_id: int, mcp_only: bool = False) -> str:
    token = secrets.token_urlsafe(32)
    session.add(
        ApiToken(
            token_hash=hash_token(token),
            user_id=user_id,
            expires_at=datetime.now(timezone.utc) + TOKEN_LIFETIME,
            mcp_only=mcp_only,
        )
    )
    return token  # shown once; the database keeps only the hash


def delete_token(session: Session, token: str) -> None:
    session.execute(delete(ApiToken).where(ApiToken.token_hash == hash_token(token)))


def get_user_by_token(session: Session, token: str, for_mcp: bool = False) -> User | None:
    query = (
        select(User)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(
            ApiToken.token_hash == hash_token(token),
            ApiToken.expires_at > datetime.now(timezone.utc),
        )
    )
    if not for_mcp:
        query = query.where(ApiToken.mcp_only.is_(False))
    return session.scalar(query)
