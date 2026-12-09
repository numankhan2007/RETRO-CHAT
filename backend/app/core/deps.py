from fastapi import Depends, HTTPException, status, WebSocket
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.database import get_db, SessionLocal
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def _token_user_id(payload: dict) -> int:
    if payload.get("token_type", "access") != "access":
        raise ValueError("Unexpected token type")
    return int(payload["sub"])


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = _token_user_id(decode_access_token(token))
    except (JWTError, KeyError, TypeError, ValueError, OverflowError):
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_verified:
        raise credentials_exception
    return user


async def get_current_user_ws(websocket: WebSocket) -> User | None:
    """Authenticate a browser WebSocket using its query-string bearer token."""
    token = websocket.query_params.get("token")
    if not token:
        return None

    db = SessionLocal()
    try:
        payload = decode_access_token(token)
        user_id = _token_user_id(payload)
        user = db.query(User).filter(User.id == user_id).first()
        if user is None or not user.is_verified:
            return None
        return user
    except (JWTError, KeyError, TypeError, ValueError, OverflowError):
        return None
    finally:
        db.close()
