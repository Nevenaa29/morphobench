# Ovo je glavni fajl servera.
# Ovde se pravi FastAPI aplikacija, povezuju se rute i služi se dashboard.

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import settings
from models.database import SessionLocal, init_db
from routes.compare import router as compare_router
from routes.datasets import router as datasets_router
from routes.experiments import router as experiments_router
from routes.jobs import router as jobs_router
from routes.loadtests import router as loadtests_router
from routes.models import router as models_router
from routes.process import router as process_router
from services.registry import available_models
from tracking.experiments import recover_interrupted_experiments

STATIC_DIR = Path(__file__).resolve().parent / "static"

init_db()


# označava eksperimente prekinute gašenjem servera kao neuspele
def _recover_interrupted() -> None:
    db = SessionLocal()
    try:
        recover_interrupted_experiments(db)
    finally:
        db.close()


# radi pri paljenju i gašenju servera
@asynccontextmanager
async def lifespan(_app: FastAPI):
    await run_in_threadpool(_recover_interrupted)
    if settings.PRELOAD_MODELS:
        await run_in_threadpool(available_models)
    yield


app = FastAPI(title=settings.APP_NAME, version=settings.VERSION, lifespan=lifespan)

app.include_router(process_router)
app.include_router(jobs_router)
app.include_router(experiments_router)
app.include_router(compare_router)
app.include_router(datasets_router)
app.include_router(loadtests_router)
app.include_router(models_router)


# proverava da li server radi
@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.VERSION}


app.mount("/static", StaticFiles(directory=STATIC_DIR, check_dir=False), name="static")


# vraća početnu stranu dashboarda
@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
