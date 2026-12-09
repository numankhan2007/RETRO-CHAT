from datetime import datetime, timedelta, timezone
import secrets

import bcrypt
from jose import jwt

from app.core.config import settings


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError, UnicodeError):
        return False


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    to_encode.setdefault("token_type", "access")
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    to_encode.update({"iat": datetime.now(timezone.utc), "exp": expire})
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_password_reset_token(user_id: int, expires_in_minutes: int = 10) -> tuple[str, str]:
    jti = secrets.token_urlsafe(24)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "token_type": "password_reset",
        "jti": jti,
        "iat": now,
        "exp": now + timedelta(minutes=expires_in_minutes),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, jti


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
