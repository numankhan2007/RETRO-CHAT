import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://test:test@127.0.0.1:5432/retrochat_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-that-is-not-used-in-production")

import pytest

from app.core.security import (
    create_access_token,
    create_password_reset_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.schemas.user import UserRegister, ResetPasswordRequest


def test_password_hash_round_trip():
    password = "RetroChat!2026"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("wrong-password", hashed)


def test_access_token_has_access_purpose():
    claims = decode_access_token(create_access_token({"sub": "42"}))
    assert claims["sub"] == "42"
    assert claims["token_type"] == "access"


def test_password_reset_token_is_separate_purpose():
    token, jti = create_password_reset_token(42)
    claims = decode_access_token(token)
    assert claims["sub"] == "42"
    assert claims["token_type"] == "password_reset"
    assert claims["jti"] == jti


def test_registration_normalizes_email_and_username():
    payload = UserRegister(
        email="USER@example.com",
        name="  Retro User ",
        username=" Retro.User ",
        password="RetroChat!2026",
        confirm_password="RetroChat!2026",
    )
    assert payload.email == "user@example.com"
    assert payload.name == "Retro User"
    assert payload.username == "retro.user"


def test_reset_payload_requires_ticket():
    with pytest.raises(Exception):
        ResetPasswordRequest(
            reset_token="",
            new_password="RetroChat!2026",
            confirm_password="RetroChat!2026",
        )
