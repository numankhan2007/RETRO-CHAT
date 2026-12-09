import logging

import redis
from app.core.config import settings

logger = logging.getLogger(__name__)

# OTP and reset tickets must be shared by every Gunicorn worker.
redis_client = (
    redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
        health_check_interval=30,
    )
    if settings.redis_url
    else None
)

_STORE_SCRIPT = """
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
redis.call('SET', KEYS[2], '0', 'EX', ARGV[2])
return 1
"""

_VERIFY_SCRIPT = """
local otp = redis.call('GET', KEYS[1])
if not otp then return 0 end
local attempts = tonumber(redis.call('GET', KEYS[2]) or '0')
local max_attempts = tonumber(ARGV[2])
if attempts >= max_attempts then return 0 end
if otp ~= ARGV[1] then
  local count = redis.call('INCR', KEYS[2])
  if count == 1 then
    local ttl = redis.call('TTL', KEYS[1])
    if ttl > 0 then redis.call('EXPIRE', KEYS[2], ttl) end
  end
  return 0
end
if ARGV[3] == '1' then redis.call('DEL', KEYS[1], KEYS[2]) end
return 1
"""

_CONSUME_RESET_SCRIPT = """
local stored_user_id = redis.call('GET', KEYS[1])
if not stored_user_id then return 0 end
if stored_user_id ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1])
return 1
"""


def _client():
    if redis_client is None:
        raise RuntimeError("REDIS_URL is required for OTP and reset-ticket storage.")
    return redis_client


def _otp_keys(email: str, purpose: str) -> tuple[str, str]:
    normalized_email = email.lower().strip()
    if purpose not in {"verification", "password_reset"}:
        raise ValueError("Unsupported OTP purpose")
    return (
        f"retrochat:otp:{purpose}:{normalized_email}",
        f"retrochat:otp_attempts:{purpose}:{normalized_email}",
    )


def store_otp(email: str, otp: str, expires_in_minutes: int = 10, purpose: str = "verification"):
    otp_key, attempts_key = _otp_keys(email, purpose)
    try:
        _client().eval(
            _STORE_SCRIPT,
            2,
            otp_key,
            attempts_key,
            otp,
            max(60, int(expires_in_minutes * 60)),
        )
    except redis.exceptions.RedisError as exc:
        logger.exception("Unable to store OTP")
        raise RuntimeError("OTP storage is temporarily unavailable") from exc


def verify_and_consume_otp(
    email: str,
    submitted_otp: str,
    max_attempts: int = 5,
    consume: bool = True,
    purpose: str = "verification",
) -> bool:
    otp_key, attempts_key = _otp_keys(email, purpose)
    try:
        result = _client().eval(
            _VERIFY_SCRIPT,
            2,
            otp_key,
            attempts_key,
            submitted_otp,
            max_attempts,
            "1" if consume else "0",
        )
        return bool(result)
    except redis.exceptions.RedisError as exc:
        logger.exception("Unable to verify OTP")
        raise RuntimeError("OTP verification is temporarily unavailable") from exc


def clear_otp(email: str, purpose: str = "verification"):
    otp_key, attempts_key = _otp_keys(email, purpose)
    try:
        _client().delete(otp_key, attempts_key)
    except redis.exceptions.RedisError as exc:
        logger.exception("Unable to clear OTP")
        raise RuntimeError("OTP cleanup is temporarily unavailable") from exc


def store_reset_ticket(jti: str, user_id: int, expires_in_seconds: int = 600) -> None:
    try:
        stored = _client().set(
            f"retrochat:password_reset:{jti}",
            str(user_id),
            ex=max(60, int(expires_in_seconds)),
            nx=True,
        )
        if not stored:
            raise RuntimeError("Unable to create a unique password reset ticket")
    except redis.exceptions.RedisError as exc:
        logger.exception("Unable to store password reset ticket")
        raise RuntimeError("Password reset is temporarily unavailable") from exc


def consume_reset_ticket(jti: str, user_id: int) -> bool:
    try:
        return bool(
            _client().eval(
                _CONSUME_RESET_SCRIPT,
                1,
                f"retrochat:password_reset:{jti}",
                str(user_id),
            )
        )
    except redis.exceptions.RedisError as exc:
        logger.exception("Unable to consume password reset ticket")
        raise RuntimeError("Password reset is temporarily unavailable") from exc
