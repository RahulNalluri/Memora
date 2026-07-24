from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.exception_handlers import (
    llm_provider_exception_handler,
    llm_structured_output_exception_handler,
)
from backend.app.api.routes.admin import router as admin_router
from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.chat import router as chat_router
from backend.app.api.routes.habits import router as habits_router
from backend.app.api.routes.memories import router as memories_router
from backend.app.api.routes.notifications import router as notifications_router
from backend.app.api.routes.reminders import router as reminders_router
from backend.app.api.routes.tasks import router as tasks_router
from backend.app.api.routes.watchlist import router as watchlist_router
from backend.app.core.config import get_settings
from backend.app.services.discovery import DiscoveryServiceError
from backend.app.services.llm.provider import LLMProviderError
from backend.app.services.memory_extraction import (
    MemoryExtractionServiceError,
)
from backend.app.scheduler.scheduler import (
    create_scheduler,
    shutdown_scheduler,
    start_scheduler,
)

from backend.app.api.routes.birthdays import (
    router as birthdays_router,
)

from backend.app.api.routes.daily_briefings import (
    router as daily_briefings_router,
)
from backend.app.api.routes.documents import router as documents_router
from backend.app.api.routes.emails import router as emails_router
from backend.app.api.routes.opportunity_preferences import (
    router as opportunity_preferences_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    scheduler = None

    if settings.scheduler_enabled:
        scheduler = create_scheduler(
            notification_delivery_interval_seconds=(
                settings.notification_delivery_interval_seconds
            ),
            habit_maintenance_interval_minutes=(
                settings.habit_maintenance_interval_minutes
            ),
            habit_maintenance_batch_size=(
                settings.habit_maintenance_batch_size
            ),
            habit_maintenance_max_batches=(
                settings.habit_maintenance_max_batches
            ),
            task_notification_interval_minutes=(
                settings.task_notification_interval_minutes
            ),
            task_notification_batch_size=(
                settings.task_notification_batch_size
            ),
            task_notification_max_batches=(
                settings.task_notification_max_batches
            ),
        )
        start_scheduler(scheduler)
        app.state.scheduler = scheduler

    try:
        yield
    finally:
        if scheduler is not None:
            shutdown_scheduler(scheduler)


app = FastAPI(
    title="Memora API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_exception_handler(
    LLMProviderError,
    llm_provider_exception_handler,
)
app.add_exception_handler(
    DiscoveryServiceError,
    llm_structured_output_exception_handler,
)
app.add_exception_handler(
    MemoryExtractionServiceError,
    llm_structured_output_exception_handler,
)

settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.backend_cors_origins,
    allow_origin_regex=(
        r"^https?://(?:localhost|127\.0\.0\.1|10(?:\.\d{1,3}){3}|"
        r"192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])"
        r"(?:\.\d{1,3}){2}):3000$"
        if settings.environment == "development"
        else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(tasks_router)
app.include_router(watchlist_router)
app.include_router(memories_router)
app.include_router(reminders_router)
app.include_router(notifications_router)
app.include_router(habits_router)
app.include_router(birthdays_router)
app.include_router(daily_briefings_router)
app.include_router(documents_router)
app.include_router(emails_router)
app.include_router(opportunity_preferences_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
