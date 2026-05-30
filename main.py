from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from core.config import Settings
from core.database import init_db
from core.scheduler import start_scheduler
from modules.identity.router import router as identity_router
from modules.billing.router import router as billing_router
from modules.contribution.router import router as contribution_router
from modules.communication.router import router as communication_router
from modules.finance.router import router as finance_router
from modules.core.router import router as core_router

settings = Settings()

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
    except Exception as e:
        print(f"DB init skipped: {e}")
    try:
        start_scheduler()
    except Exception as e:
        print(f"Scheduler start skipped: {e}")
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS.split(","),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

app.include_router(identity_router, prefix="/api")
app.include_router(billing_router, prefix="/api")
app.include_router(contribution_router, prefix="/api")
app.include_router(communication_router, prefix="/api")
app.include_router(finance_router, prefix="/api")
app.include_router(core_router, prefix="/api")
