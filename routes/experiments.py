# Ove rute rade sa eksperimentima.
# Pravljenje, pokretanje, brisanje, rezultati, greške i metrike.

import json
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import asc, desc, func
from sqlalchemy.orm import Session

from evaluation.error_analysis import analyze_errors, classify_error
from models.database import ErrorLog, Experiment, Result, SystemMetric, get_db
from models.schemas import (
    ErrorOut,
    ExperimentCreate,
    ExperimentMetrics,
    ExperimentOut,
    ResultOut,
    SystemMetricOut,
)
from tracking import executor
from tracking.experiments import build_metrics, create_experiment as create_experiment_record

router = APIRouter(prefix="/api/experiments", tags=["experiments"])

_SORTABLE = {
    "created_at": Experiment.created_at,
    "name": Experiment.name,
    "model_name": Experiment.model_name,
    "duration_seconds": Experiment.duration_seconds,
    "dataset_size": Experiment.dataset_size,
}


# traži eksperiment u bazi, a ako ga nema vraća grešku 404
def _get_or_404(db: Session, experiment_id: str) -> Experiment:
    experiment = db.get(Experiment, experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail=f"Eksperiment '{experiment_id}' nije pronađen")
    return experiment


# pravi novi eksperiment
@router.post("", response_model=ExperimentOut, status_code=201)
def create_experiment(payload: ExperimentCreate, db: Session = Depends(get_db)) -> Experiment:
    try:
        return create_experiment_record(
            db,
            name=payload.name,
            model_name=payload.model_name,
            dataset_name=payload.dataset_name,
            notes=payload.notes,
            parameters=payload.parameters,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Nepoznat model: '{payload.model_name}'")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# vraća listu eksperimenata sa filterima i sortiranjem
@router.get("", response_model=List[ExperimentOut])
def list_experiments(
    model: Optional[str] = Query(None, description="Filter po nazivu modela"),
    status: Optional[str] = Query(None, description="Filter po statusu"),
    sort: Literal["created_at", "name", "model_name", "duration_seconds", "dataset_size"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
) -> List[Experiment]:
    query = db.query(Experiment)
    if model:
        query = query.filter(Experiment.model_name == model)
    if status:
        query = query.filter(Experiment.status == status)
    direction = asc if order == "asc" else desc
    return query.order_by(direction(_SORTABLE[sort])).all()


# vraća jedan eksperiment
@router.get("/{experiment_id}", response_model=ExperimentOut)
def get_experiment(experiment_id: str, db: Session = Depends(get_db)) -> Experiment:
    return _get_or_404(db, experiment_id)


# pokreće eksperiment u pozadini
@router.post("/{experiment_id}/run", response_model=ExperimentOut)
def run(experiment_id: str, db: Session = Depends(get_db)) -> Experiment:
    experiment = _get_or_404(db, experiment_id)
    if not executor.submit(experiment_id):
        raise HTTPException(status_code=409, detail="Eksperiment je već u toku ili čeka u redu")
    return experiment


# briše eksperiment sa svim rezultatima
@router.delete("/{experiment_id}", status_code=204)
def delete_experiment(experiment_id: str, db: Session = Depends(get_db)) -> None:
    experiment = _get_or_404(db, experiment_id)
    if executor.is_active(experiment_id):
        raise HTTPException(status_code=409, detail="Eksperiment je u toku; sačekajte da se završi")
    db.delete(experiment)
    db.commit()


# vraća rezultate po rečima, po stranicama
@router.get("/{experiment_id}/results", response_model=List[ResultOut])
def get_results(
    experiment_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=1000),
    correct: Optional[bool] = Query(None, description="false = samo pogrešno obrađene reči iz gold standarda"),
    db: Session = Depends(get_db),
) -> List[Result]:
    _get_or_404(db, experiment_id)
    query = db.query(Result).filter(Result.experiment_id == experiment_id)
    if correct is not None:
        stem_ok = func.coalesce(Result.is_correct_stem, 1)
        lemma_ok = func.coalesce(Result.is_correct_lemma, 1)
        scored = Result.is_correct_stem.isnot(None) | Result.is_correct_lemma.isnot(None)
        query = query.filter(scored & (stem_ok == 1) & (lemma_ok == 1)) if correct else query.filter((stem_ok == 0) | (lemma_ok == 0))
    return query.order_by(Result.id).offset((page - 1) * limit).limit(limit).all()


# vraća listu grešaka eksperimenta
@router.get("/{experiment_id}/errors", response_model=List[ErrorOut])
def get_errors(experiment_id: str, db: Session = Depends(get_db)) -> List[ErrorOut]:
    _get_or_404(db, experiment_id)
    rows = db.query(ErrorLog).filter(ErrorLog.experiment_id == experiment_id).order_by(ErrorLog.id).all()
    return [
        ErrorOut(
            word=e.word,
            pos=e.pos,
            predicted=e.predicted,
            expected=e.expected,
            error_type=e.error_type,
            category=classify_error(e.error_type, e.word, e.predicted, e.expected),
        )
        for e in rows
    ]


# vraća analizu grešaka po kategorijama
@router.get("/{experiment_id}/errors/analysis")
def get_error_analysis(experiment_id: str, db: Session = Depends(get_db)) -> dict:
    return analyze_errors(db, _get_or_404(db, experiment_id))


# vraća parametre i otisak okruženja eksperimenta
@router.get("/{experiment_id}/parameters")
def get_parameters(experiment_id: str, db: Session = Depends(get_db)) -> dict:
    return json.loads(_get_or_404(db, experiment_id).parameters or "{}")


# vraća metrike eksperimenta
@router.get("/{experiment_id}/metrics", response_model=ExperimentMetrics)
def get_metrics(experiment_id: str, db: Session = Depends(get_db)) -> ExperimentMetrics:
    return build_metrics(db, _get_or_404(db, experiment_id))


# vraća CPU i RAM uzorke iz vremena izvršavanja
@router.get("/{experiment_id}/system-metrics", response_model=List[SystemMetricOut])
def get_system_metrics(experiment_id: str, db: Session = Depends(get_db)) -> List[SystemMetric]:
    _get_or_404(db, experiment_id)
    return db.query(SystemMetric).filter(SystemMetric.experiment_id == experiment_id).order_by(SystemMetric.id).all()
