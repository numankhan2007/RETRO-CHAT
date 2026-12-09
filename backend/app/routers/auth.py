import logging

from fastapi import APIRouter, Depends, HTTPException
from jose import JWTError
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.token import Token
from app.schemas.user import (
    ForgotPasswordRequest,
    OTPVerify,
    ResendOTPRequest,
    ResetPasswordRequest,
    UserLogin,
    UserOut,
    UserRegister,
    VerifyResetOtpRequest,
)
from app.services.email_service import generate_otp, send_otp_email
from app.services.redis_service import (
    clear_otp,
    consume_reset_ticket,
    store_otp,
    store_reset_ticket,
    verify_and_consume_otp,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])
MAX_OTP_ATTEMPTS = 5
OTP_TTL_MINUTES = 10
RESET_TICKET_TTL_SECONDS = 600


def _find_user(db: Session, identifier: str) -> User | None:
    normalized = identifier.strip().lower()
    if not normalized:
        return None
    return (
        db.query(User)
        .filter(
            or_(
                func.lower(User.email) == normalized,
                func.lower(User.username) == normalized,
            )
        )
        .first()
    )


def _otp_unavailable() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="Verification service is temporarily unavailable. Please try again shortly.",
    )


def _clear_after_delivery_failure(email: str, purpose: str = "verification") -> None:
    try:
        clear_otp(email, purpose=purpose)
    except RuntimeError:
        logger.exception("Failed to clean up an undelivered OTP")


@router.post("/register", response_model=UserOut, status_code=201)
async def register(payload: UserRegister, db: Session = Depends(get_db)):
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")

    email = str(payload.email).strip().lower()
    username = payload.username.strip().lower()

    existing_user = (
        db.query(User)
        .filter(func.lower(User.email) == email)
        .first()
    )
    if existing_user and existing_user.is_verified:
        raise HTTPException(status_code=409, detail="Email already registered")

    username_owner = (
        db.query(User)
        .filter(
            func.lower(User.username) == username,
            User.id != (existing_user.id if existing_user else -1),
        )
        .first()
    )
    if username_owner:
        raise HTTPException(status_code=409, detail="Username already taken")

    if existing_user:
        user = existing_user
        user.name = payload.name.strip()
        user.username = username
        user.password_hash = hash_password(payload.password)
    else:
        user = User(
            email=email,
            name=payload.name.strip(),
            username=username,
            password_hash=hash_password(payload.password),
            is_verified=False,
        )
        db.add(user)

    # Persist the pending account first. If Redis or email is unavailable, the
    # user can retry using /resend-otp without creating a duplicate record.
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        logger.info("Registration rejected by a database uniqueness constraint")
        raise HTTPException(
            status_code=409,
            detail="An account with that email or username already exists",
        ) from exc
    except Exception as exc:
        db.rollback()
        logger.exception("Registration database commit failed")
        raise HTTPException(
            status_code=503,
            detail="Registration is temporarily unavailable",
        ) from exc

    otp = generate_otp()
    try:
        store_otp(user.email, otp, OTP_TTL_MINUTES, purpose="verification")
    except RuntimeError:
        raise _otp_unavailable()

    try:
        await send_otp_email(user.email, otp)
    except Exception as exc:
        _clear_after_delivery_failure(user.email, "verification")
        logger.warning("Registration OTP delivery failed")
        raise HTTPException(
            status_code=503,
            detail="Your account is saved but the verification email could not be sent. Use Resend code to try again.",
        ) from exc

    return user


@router.post("/verify-otp")
def verify_otp(payload: OTPVerify, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .filter(func.lower(User.email) == str(payload.email).lower())
        .first()
    )
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")

    if user.is_verified:
        return {"message": "Email is already verified"}

    try:
        valid = verify_and_consume_otp(
            user.email,
            payload.otp.strip(),
            max_attempts=MAX_OTP_ATTEMPTS,
            consume=True,
            purpose="verification",
        )
    except RuntimeError:
        raise _otp_unavailable()

    if not valid:
        raise HTTPException(
            status_code=400,
            detail="Invalid, expired, or too many incorrect verification attempts",
        )

    user.is_verified = True
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.exception("Could not persist email verification")
        raise HTTPException(
            status_code=503,
            detail="Verification could not be completed. Request a new code and try again.",
        ) from exc

    return {"message": "Email verified successfully"}


@router.post("/resend-otp")
async def resend_otp(payload: ResendOTPRequest, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .filter(func.lower(User.email) == str(payload.email).lower())
        .first()
    )
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if user.is_verified:
        raise HTTPException(status_code=409, detail="Email is already verified")

    otp = generate_otp()
    try:
        store_otp(user.email, otp, OTP_TTL_MINUTES, purpose="verification")
    except RuntimeError:
        raise _otp_unavailable()

    try:
        await send_otp_email(user.email, otp)
    except Exception as exc:
        _clear_after_delivery_failure(user.email, "verification")
        logger.warning("Resent verification OTP delivery failed")
        raise HTTPException(
            status_code=503,
            detail="The verification email could not be sent. Please try again shortly.",
        ) from exc

    return {"message": "A new verification code has been sent"}


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    # Keep one response for unknown/unverified accounts to avoid user enumeration.
    user = _find_user(db, payload.identifier)
    if user is not None and user.is_verified:
        otp = generate_otp()
        try:
            store_otp(user.email, otp, OTP_TTL_MINUTES, purpose="password_reset")
            await send_otp_email(user.email, otp)
        except Exception:
            _clear_after_delivery_failure(user.email, "password_reset")
            logger.warning("Password-reset email delivery failed")

    return {
        "message": "If a verified account exists, a password-reset code has been sent."
    }


@router.post("/verify-reset-otp")
def verify_reset_otp(payload: VerifyResetOtpRequest, db: Session = Depends(get_db)):
    user = _find_user(db, payload.identifier)
    if user is None or not user.is_verified:
        raise HTTPException(status_code=400, detail="Invalid or expired reset code")

    try:
        valid = verify_and_consume_otp(
            user.email,
            payload.otp.strip(),
            max_attempts=MAX_OTP_ATTEMPTS,
            consume=True,
            purpose="password_reset",
        )
        if not valid:
            raise HTTPException(
                status_code=400,
                detail="Invalid, expired, or too many incorrect reset attempts",
            )

        reset_token, jti = create_password_reset_token(
            user.id,
            RESET_TICKET_TTL_SECONDS // 60,
        )
        store_reset_ticket(jti, user.id, RESET_TICKET_TTL_SECONDS)
    except RuntimeError:
        raise _otp_unavailable()

    return {
        "message": "Reset code verified",
        "reset_token": reset_token,
        "expires_in": RESET_TICKET_TTL_SECONDS,
    }


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    if payload.new_password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="Passwords do not match")

    try:
        claims = decode_access_token(payload.reset_token)
        if claims.get("token_type") != "password_reset":
            raise ValueError("Wrong token purpose")
        user_id = int(claims.get("sub"))
        jti = claims.get("jti")
        if not isinstance(jti, str) or not jti:
            raise ValueError("Missing reset ticket identifier")
    except (JWTError, KeyError, TypeError, ValueError, OverflowError):
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired password-reset session",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_verified:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired password-reset session",
        )

    try:
        ticket_consumed = consume_reset_ticket(jti, user.id)
    except RuntimeError:
        raise _otp_unavailable()

    if not ticket_consumed:
        raise HTTPException(
            status_code=400,
            detail="This password-reset session has expired or has already been used",
        )

    user.password_hash = hash_password(payload.new_password)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.exception("Password reset database commit failed")
        raise HTTPException(
            status_code=503,
            detail="Password could not be updated. Request a new reset code and try again.",
        ) from exc

    return {"message": "Password has been reset successfully"}


@router.post("/login", response_model=Token)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    user = _find_user(db, payload.identifier)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect username/email or password")
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email before logging in")

    token = create_access_token({"sub": str(user.id), "token_type": "access"})
    return Token(access_token=token)


@router.get("/me", response_model=UserOut)
def read_current_user(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("/me/stats")
def get_user_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.models.friendship import Friendship
    from app.models.post import Post

    posts_count = (
        db.query(func.count(Post.id))
        .filter(Post.author_id == current_user.id)
        .scalar()
        or 0
    )
    friends_count = (
        db.query(func.count(Friendship.id))
        .filter(
            or_(
                Friendship.user_a_id == current_user.id,
                Friendship.user_b_id == current_user.id,
            )
        )
        .scalar()
        or 0
    )
    return {"posts_count": posts_count, "friends_count": friends_count}
