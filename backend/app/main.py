from fastapi import FastAPI

from backend.app.api.routes.chat import router as chat_router
from backend.app.api.routes.memories import router as memories_router
from backend.app.api.routes.notifications import router as notifications_router
from backend.app.api.routes.reminders import router as reminders_router
from backend.app.api.routes.tasks import router as tasks_router
from backend.app.api.routes.watchlist import router as watchlist_router


app = FastAPI(title="Memora API", version="0.1.0")

app.include_router(chat_router)
app.include_router(tasks_router)
app.include_router(watchlist_router)
app.include_router(memories_router)
app.include_router(reminders_router)
app.include_router(notifications_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}