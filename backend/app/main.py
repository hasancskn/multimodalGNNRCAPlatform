import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import auth, connectors, events, explorer, incidents, ingest, models, notifications, workbench
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.seed import seed_initial_data
from app.workers.scanner import connector_polling_loop

settings = get_settings()
media_path = Path(settings.media_dir)
media_path.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with AsyncSessionLocal() as db:
        await seed_initial_data(db)

    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(connector_polling_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Nexus RCA Platform API",
    version=settings.app_version,
    description="Kurumsal Çok Modlu Otomatik Kök Neden Analizi (GNN + VLM RCA) API",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/media", StaticFiles(directory=str(media_path)), name="media")

app.include_router(auth.router)
app.include_router(events.router)
app.include_router(ingest.router)
app.include_router(incidents.router)
app.include_router(workbench.router)
app.include_router(explorer.router)
app.include_router(connectors.router)
app.include_router(notifications.router)
app.include_router(models.router)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
    }
