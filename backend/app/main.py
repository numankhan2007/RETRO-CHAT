import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

load_dotenv()

from app.core.ws_manager import manager
from app.services.redis_service import redis_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    await manager.connect_redis()
    yield


app = FastAPI(title="Retro Chat API", lifespan=lifespan)

from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.core.limiter import limiter

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

frontend_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

from app.routers import auth, friends, chat, blog, users, notifications, blocks, group
from app.db.database import get_db


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    health_status = {"status": "ok", "database": "ok", "redis": "ok"}

    try:
        db.execute(text("SELECT 1"))
    except Exception:
        health_status["status"] = "error"
        health_status["database"] = "unreachable"

    if redis_client is None:
        health_status["status"] = "error"
        health_status["redis"] = "not_configured"
    else:
        try:
            redis_client.ping()
        except Exception:
            health_status["status"] = "error"
            health_status["redis"] = "unreachable"

    if health_status["status"] == "error":
        raise HTTPException(status_code=503, detail=health_status)

    return health_status


app.include_router(auth.router)
app.include_router(friends.router)
app.include_router(chat.router)
app.include_router(blog.router)
app.include_router(users.router)
app.include_router(notifications.router)
app.include_router(blocks.router)
app.include_router(group.router)
