# Ova ruta poredi dva ili više završenih eksperimenata.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from models.database import Experiment, get_db
from models.schemas import CompareRequest, CompareResponse, CompareRow
from tracking.experiments import build_metrics

router = APIRouter(prefix="/api", tags=["compare"])


# poredi izabrane eksperimente
@router.post("/compare", response_model=CompareResponse)
def compare_experiments(payload: CompareRequest, db: Session = Depends(get_db)) -> CompareResponse:
    rows: list[CompareRow] = []
    for experiment_id in payload.experiment_ids:
        experiment = db.get(Experiment, experiment_id)
        if experiment is None:
            raise HTTPException(status_code=404, detail=f"Eksperiment '{experiment_id}' nije pronađen")

        metrics = build_metrics(db, experiment)
        rows.append(
            CompareRow(
                experiment_id=experiment.id,
                name=experiment.name,
                model=experiment.model_name,
                status=experiment.status,
                accuracy_overall=metrics.accuracy.overall,
                accuracy_ci=metrics.accuracy.overall_ci,
                under_stemming_index=metrics.conflation.under_stemming_index,
                over_stemming_index=metrics.conflation.over_stemming_index,
                latency_per_token_ms=metrics.latency.per_token_avg_ms,
                throughput_tokens_per_second=metrics.throughput.tokens_per_second,
                cpu_avg_percent=metrics.resources.cpu_avg_percent,
                memory_avg_mb=metrics.resources.memory_avg_mb,
                model_memory_mb=metrics.resources.model_memory_mb,
            )
        )

    ranked_by_throughput = [r for r in rows if r.throughput_tokens_per_second is not None]
    winner_speed = (
        max(ranked_by_throughput, key=lambda r: r.throughput_tokens_per_second).experiment_id
        if ranked_by_throughput
        else None
    )

    ranked_by_accuracy = [r for r in rows if r.accuracy_overall is not None]
    winner_accuracy = (
        max(ranked_by_accuracy, key=lambda r: r.accuracy_overall).experiment_id if ranked_by_accuracy else None
    )

    return CompareResponse(comparison=rows, winner_speed=winner_speed, winner_accuracy=winner_accuracy)
