# Ovaj fajl sadrži zajedničke funkcije za eksperimente.
# Koriste ih rute i komandna linija.

import json
import uuid
from typing import Optional

from sqlalchemy.orm import Session

from config import settings
from models.database import Experiment, Metric, Result, SystemMetric, utcnow
from models.schemas import (
    AccuracyMetrics,
    ConflationMetrics,
    ExperimentMetrics,
    LatencyMetrics,
    ResourceMetrics,
    ThroughputMetrics,
)
from services.registry import get_service
from tracking.datasets import dataset_path, gold_path, sha256_of
from tracking.environment import capture_environment_fingerprint

_ALLOWED_PARAMETERS = {"chunk_chars", "max_stored_results"}


# pravi novi jedinstven id eksperimenta
def new_experiment_id() -> str:
    return f"exp_{utcnow():%Y%m%d}_{uuid.uuid4().hex[:6]}"


# pravi eksperiment u bazi i proverava model i dataset
def create_experiment(
    db: Session,
    *,
    name: str,
    model_name: str,
    dataset_name: str,
    notes: Optional[str] = None,
    parameters: Optional[dict] = None,
) -> Experiment:
    service = get_service(model_name)
    path = dataset_path(dataset_name)

    extra = {k: v for k, v in (parameters or {}).items() if v is not None}
    unknown = set(extra) - _ALLOWED_PARAMETERS
    if unknown:
        raise ValueError(f"Nepoznati parametri: {sorted(unknown)} (dozvoljeni: {sorted(_ALLOWED_PARAMETERS)})")

    fingerprint = {
        "model_version": service.version,
        "chunk_chars": int(extra.get("chunk_chars", settings.CHUNK_CHARS)),
        "max_stored_results": int(extra.get("max_stored_results", settings.MAX_STORED_RESULTS)),
        "environment": capture_environment_fingerprint(),
        "dataset": {"name": dataset_name},
    }
    if path.exists():
        fingerprint["dataset"].update({"sha256": sha256_of(path), "bytes": path.stat().st_size})
        gold = gold_path(dataset_name)
        if gold.exists():
            fingerprint["gold_standard_sha256"] = sha256_of(gold)

    experiment = Experiment(
        id=new_experiment_id(),
        name=name,
        model_name=model_name,
        model_version=service.version,
        dataset_name=dataset_name,
        parameters=json.dumps(fingerprint, ensure_ascii=False),
        status="pending",
        notes=notes,
    )
    db.add(experiment)
    db.commit()
    db.refresh(experiment)
    return experiment


# označava prekinute eksperimente (i one koji su čekali u redu) kao neuspele
def recover_interrupted_experiments(db: Session) -> int:
    stale = db.query(Experiment).filter(Experiment.status.in_(["pending", "running"])).all()
    for experiment in stale:
        experiment.status = "failed"
        experiment.completed_at = utcnow()
        experiment.notes = "Prekinut: server je zaustavljen pre nego što je eksperiment završen. Pokreni ga ponovo."
    db.commit()
    return len(stale)


# sastavlja metrike eksperimenta za prikaz
def build_metrics(db: Session, experiment: Experiment) -> ExperimentMetrics:
    rows = db.query(Metric).filter(Metric.experiment_id == experiment.id).all()
    overall = {m.metric_name: m.metric_value for m in rows if m.category == "overall"}
    accuracy_by_pos = {m.category: m.metric_value for m in rows if m.metric_name == "accuracy" and m.category != "overall"}
    ci_low = {m.category: m.metric_value for m in rows if m.metric_name == "accuracy_ci_low"}
    ci_high = {m.category: m.metric_value for m in rows if m.metric_name == "accuracy_ci_high"}
    interval = {c: [ci_low[c], ci_high[c]] for c in ci_low if c in ci_high}

    system_rows = db.query(SystemMetric).filter(SystemMetric.experiment_id == experiment.id).all()
    cpu = [r.cpu_percent for r in system_rows if r.cpu_percent is not None]
    memory = [r.memory_mb for r in system_rows if r.memory_mb is not None]

    return ExperimentMetrics(
        status=experiment.status,
        accuracy=AccuracyMetrics(
            overall=overall.get("accuracy"),
            by_pos=accuracy_by_pos,
            overall_ci=interval.get("overall"),
            by_pos_ci={c: v for c, v in interval.items() if c != "overall"},
        ),
        conflation=ConflationMetrics(
            under_stemming_index=overall.get("conflation_under_stemming_index"),
            over_stemming_index=overall.get("conflation_over_stemming_index"),
            stemming_weight=overall.get("conflation_stemming_weight"),
            types=int(overall["conflation_types"]) if "conflation_types" in overall else None,
        ),
        latency=LatencyMetrics(
            avg_ms=overall.get("latency_avg_ms"),
            p50_ms=overall.get("latency_p50_ms"),
            p95_ms=overall.get("latency_p95_ms"),
            p99_ms=overall.get("latency_p99_ms"),
            per_token_avg_ms=overall.get("latency_per_token_ms"),
            batch_tokens_avg=overall.get("batch_tokens_avg"),
        ),
        throughput=ThroughputMetrics(tokens_per_second=overall.get("throughput_tokens_per_sec")),
        resources=ResourceMetrics(
            cpu_avg_percent=sum(cpu) / len(cpu) if cpu else None,
            memory_avg_mb=sum(memory) / len(memory) if memory else None,
            model_memory_mb=overall.get("model_memory_mb"),
        ),
    )


# vraća sačuvan izlaz modela po redu, za poređenje
def results_signature(db: Session, experiment_id: str) -> list:
    rows = db.query(Result).filter(Result.experiment_id == experiment_id).order_by(Result.id).all()
    return [(r.word, r.predicted_stem, r.predicted_lemma, r.pos, r.msd) for r in rows]
