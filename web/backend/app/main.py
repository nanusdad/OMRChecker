from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import init_db
from .routers import auth, batches

app = FastAPI(title=settings.app_name)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(batches.router, prefix=settings.api_prefix)


@app.on_event("startup")
async def _startup() -> None:
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    await init_db()


@app.get(f"{settings.api_prefix}/health")
async def health() -> dict:
    return {"status": "ok"}
