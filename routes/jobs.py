# Ove rute pokreću obradu dataseta u pozadini.
# Posao je zapravo eksperiment koji čeka u redu.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from models.database import Experiment, get_db, utcnow
from models.schemas import AsyncProcessRequest, AsyncProcessResponse, JobStatus
from services.registry import get_service
from tracking import executor
from tracking.datasets import dataset_path
from tracking.experiments import create_experiment

router = APIRouter(prefix="/api", tags=["jobs"])


# pravi eksperiment i stavlja ga u red za obradu
@router.post("/process/async", response_model=AsyncProcessResponse, status_code=202)
def process_async(request: AsyncProcessRequest, db: Session = Depends(get_db)) -> AsyncProcessResponse:
    try:
        service = get_service(request.model)
        path = dataset_path(request.dataset)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Nepoznat model: '{request.model}'")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    if request.task not in service.supported_tasks:
        raise HTTPException(
            status_code=400,
            detail=f"Model '{request.model}' ne podržava zadatak '{request.task}' (podržava: {sorted(service.supported_tasks)}).",
        )
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Dataset '{request.dataset}' nije pronađen")

    experiment = create_experiment(
        db,
        name=request.name or f"{request.model} / {request.dataset} ({request.task})",
        model_name=request.model,
        dataset_name=request.dataset,
        notes="Pokrenuto preko /api/process/async",
    )
    executor.submit(experiment.id)
    return AsyncProcessResponse(
        job_id=experiment.id,
        status="pending",
        message=f"Obrada je u redu. Status: /api/jobs/{experiment.id}",
    )


# vraća stanje posla
@router.get("/jobs/{job_id}", response_model=JobStatus)
def get_job(job_id: str, db: Session = Depends(get_db)) -> JobStatus:
    experiment = db.get(Experiment, job_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail=f"Posao '{job_id}' nije pronađen")

    progress = experiment.progress or 0.0
    processed = experiment.tokens_processed or 0
    if experiment.status == "completed":
        tokens_total = experiment.dataset_size
    elif progress > 0:
        tokens_total = round(processed * 100.0 / progress)
    else:
        tokens_total = None

    elapsed = None
    if experiment.started_at is not None:
        end = experiment.completed_at or utcnow().replace(tzinfo=None)
        elapsed = (end - experiment.started_at.replace(tzinfo=None)).total_seconds()

    return JobStatus(
        job_id=experiment.id,
        status=experiment.status,
        progress=progress,
        tokens_processed=processed,
        tokens_total=tokens_total,
        elapsed_seconds=elapsed,
        error=experiment.notes if experiment.status == "failed" else None,
    )
