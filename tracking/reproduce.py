# Ovaj fajl ponavlja završen eksperiment iz sačuvanog otiska.
# Poredi da li je dobijen isti rezultat.

import json
from typing import Dict, List, Optional

from models.database import ErrorLog, Experiment, Metric, SessionLocal
from tracking.experiments import build_metrics, create_experiment, results_signature
from tracking.runner import run_experiment


# uzima metrike tačnosti eksperimenta
def _accuracy_metrics(db, experiment_id: str) -> Dict[tuple, float]:
    rows = db.query(Metric).filter(Metric.experiment_id == experiment_id, Metric.metric_name.in_(["accuracy", "gold_scored"])).all()
    return {(m.metric_name, m.category): round(m.metric_value, 9) for m in rows}


# pravi spisak grešaka za poređenje
def _error_signature(db, experiment_id: str) -> List[tuple]:
    rows = db.query(ErrorLog).filter(ErrorLog.experiment_id == experiment_id).order_by(ErrorLog.id).all()
    return [(e.word, e.pos, e.predicted, e.expected, e.error_type) for e in rows]


# poredi verzije paketa originala i sadašnjeg okruženja
def _package_differences(original: dict, current: dict) -> List[str]:
    a = {p.split("==")[0].lower(): p for p in original.get("environment", {}).get("packages", [])}
    b = {p.split("==")[0].lower(): p for p in current.get("environment", {}).get("packages", [])}
    return sorted(f"{a.get(k, '-')} -> {b.get(k, '-')}" for k in set(a) | set(b) if a.get(k) != b.get(k))


# ponavlja eksperiment i poredi rezultate sa originalom
def reproduce_experiment(experiment_id: str, keep: bool = True) -> dict:
    db = SessionLocal()
    try:
        original = db.get(Experiment, experiment_id)
        if original is None:
            raise LookupError(f"Eksperiment '{experiment_id}' nije pronađen")
        if original.status != "completed":
            raise ValueError(f"Eksperiment '{experiment_id}' nije završen (status: {original.status})")
        original_params = json.loads(original.parameters or "{}")

        clone = create_experiment(
            db,
            name=f"Reprodukcija: {original.name}",
            model_name=original.model_name,
            dataset_name=original.dataset_name,
            notes=f"Reprodukcija eksperimenta {original.id}",
            parameters={
                "chunk_chars": original_params.get("chunk_chars"),
                "max_stored_results": original_params.get("max_stored_results"),
            },
        )
        run_experiment(clone.id)
        db.expire_all()
        clone = db.get(Experiment, clone.id)
        clone_params = json.loads(clone.parameters or "{}")

        checks = []

        def check(name: str, ok: bool, detail: str = "") -> None:
            checks.append({"check": name, "ok": bool(ok), "detail": detail})

        check("reproduction run completed", clone.status == "completed", clone.notes or "")
        check(
            "dataset hash unchanged",
            original_params.get("dataset", {}).get("sha256") == clone_params.get("dataset", {}).get("run_sha256"),
            f"{original_params.get('dataset', {}).get('sha256')} vs {clone_params.get('dataset', {}).get('run_sha256')}",
        )
        check(
            "gold standard unchanged",
            original_params.get("gold_standard_sha256") == clone_params.get("gold_standard_sha256"),
        )
        check("model version unchanged", original.model_version == clone.model_version, f"{original.model_version} vs {clone.model_version}")
        check("same number of tokens", original.dataset_size == clone.dataset_size, f"{original.dataset_size} vs {clone.dataset_size}")
        check("stored predictions identical", results_signature(db, original.id) == results_signature(db, clone.id))
        check("accuracy figures identical", _accuracy_metrics(db, original.id) == _accuracy_metrics(db, clone.id))
        check("error log identical", _error_signature(db, original.id) == _error_signature(db, clone.id))

        old_metrics, new_metrics = build_metrics(db, original), build_metrics(db, clone)
        ratio: Optional[float] = None
        if old_metrics.throughput.tokens_per_second and new_metrics.throughput.tokens_per_second:
            ratio = new_metrics.throughput.tokens_per_second / old_metrics.throughput.tokens_per_second

        env_a, env_b = original_params.get("environment", {}), clone_params.get("environment", {})
        warnings = []
        if env_a.get("python_version") != env_b.get("python_version"):
            warnings.append(f"Python: {env_a.get('python_version')} -> {env_b.get('python_version')}")
        if env_a.get("cpu_model") != env_b.get("cpu_model") or env_a.get("cpu_count") != env_b.get("cpu_count"):
            warnings.append("machine differs (CPU) -- timing figures are not comparable")
        warnings += [f"package {d}" for d in _package_differences(original_params, clone_params)]

        report = {
            "original_id": original.id,
            "reproduction_id": clone.id,
            "reproduced": all(c["ok"] for c in checks),
            "checks": checks,
            "warnings": warnings,
            "timing": {
                "original_tokens_per_second": old_metrics.throughput.tokens_per_second,
                "reproduction_tokens_per_second": new_metrics.throughput.tokens_per_second,
                "ratio": ratio,
            },
        }

        if not keep:
            db.delete(clone)
            db.commit()
        return report
    finally:
        db.close()
