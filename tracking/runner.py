# Ovaj fajl izvršava jedan eksperiment od početka do kraja.
# Dataset se obrađuje po delovima, pa ne mora ceo da stane u memoriju.

import json
import statistics
import time
from typing import List

from config import settings
from evaluation.accuracy import GoldAligner, load_gold_standard
from models.database import ErrorLog, Experiment, Metric, Result, SessionLocal, SystemMetric, utcnow
from services.registry import get_service
from tracking.datasets import dataset_path, iter_chunks, sha256_of
from tracking.resource_monitor import ResourceMonitor


# vraća percentil iz sortirane liste
def _percentile(sorted_values: List[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    return sorted_values[round(p * (len(sorted_values) - 1))]


# briše rezultate prethodnog izvršavanja
def _reset_previous_run(db, experiment_id: str) -> None:
    for model in (Result, Metric, ErrorLog, SystemMetric):
        db.query(model).filter(model.experiment_id == experiment_id).delete(synchronize_session=False)


# izvršava eksperiment i upisuje rezultate i metrike
def run_experiment(experiment_id: str) -> None:
    db = SessionLocal()
    monitor = None
    try:
        experiment = db.get(Experiment, experiment_id)
        if experiment is None:
            return
        params = json.loads(experiment.parameters or "{}")
        chunk_chars = int(params.get("chunk_chars") or settings.CHUNK_CHARS)
        max_stored = int(params.get("max_stored_results") or settings.MAX_STORED_RESULTS)

        _reset_previous_run(db, experiment_id)
        experiment.status = "running"
        experiment.started_at = utcnow()
        experiment.completed_at = None
        experiment.duration_seconds = None
        experiment.notes = None
        experiment.progress = 0.0
        experiment.tokens_processed = 0
        db.commit()

        monitor = ResourceMonitor(experiment_id)
        monitor.start()

        service = get_service(experiment.model_name)
        path = dataset_path(experiment.dataset_name)
        if not path.exists():
            raise FileNotFoundError(f"Dataset '{experiment.dataset_name}' nije pronađen ({path})")

        dataset_info = params.setdefault("dataset", {})
        run_sha = sha256_of(path)
        dataset_info["run_sha256"] = run_sha
        if dataset_info.get("sha256") and dataset_info["sha256"] != run_sha:
            dataset_info["changed_since_creation"] = True
        experiment.parameters = json.dumps(params, ensure_ascii=False)

        gold_entries = load_gold_standard(experiment.dataset_name)
        aligner = GoldAligner(gold_entries) if gold_entries else None

        total_bytes = max(path.stat().st_size, 1)
        model_seconds = 0.0
        tokens_total = 0
        stored = 0
        sentence_offset = 0
        batch_ms: List[float] = []

        for chunk_text, bytes_read in iter_chunks(path, chunk_chars):
            started = time.perf_counter()
            tokens = service.process_text(chunk_text)
            elapsed = time.perf_counter() - started
            model_seconds += elapsed
            batch_ms.append(elapsed * 1000)
            tokens_total += len(tokens)

            scored = {s.index: s for s in aligner.feed(tokens)} if aligner else {}
            rows = []
            max_sentence = -1
            for i, token in enumerate(tokens):
                match = scored.get(i)
                if match is None and stored >= max_stored:
                    continue
                sentence_id = None
                if token.sentence_id is not None:
                    sentence_id = token.sentence_id + sentence_offset
                    max_sentence = max(max_sentence, token.sentence_id)

                result = Result(
                    experiment_id=experiment_id,
                    word=token.word,
                    pos=token.pos,
                    msd=token.msd,
                    predicted_stem=token.stem,
                    predicted_lemma=token.lemma,
                    processing_time_ms=token.processing_time_ms,
                    sentence_id=sentence_id,
                )
                if match is not None:
                    result.gold_stem = match.gold.gold_stem
                    result.gold_lemma = match.gold.gold_lemma
                    result.is_correct_stem = match.is_correct_stem
                    result.is_correct_lemma = match.is_correct_lemma
                    stem_wrong, lemma_wrong = match.is_correct_stem == 0, match.is_correct_lemma == 0
                    if stem_wrong or lemma_wrong:
                        rows.append(
                            ErrorLog(
                                experiment_id=experiment_id,
                                word=token.word,
                                pos=match.gold.pos,
                                msd=token.msd,
                                predicted=token.stem if stem_wrong else token.lemma,
                                expected=match.gold.gold_stem if stem_wrong else match.gold.gold_lemma,
                                error_type="stem_error" if stem_wrong else "lemma_error",
                            )
                        )
                rows.append(result)
                stored += 1
            db.add_all(rows)
            sentence_offset += max_sentence + 1

            experiment.tokens_processed = tokens_total
            experiment.progress = min(100.0, 100.0 * bytes_read / total_bytes)
            db.commit()

        metrics = [
            ("throughput_tokens_per_sec", tokens_total / model_seconds if model_seconds > 0 else 0.0),
            ("latency_per_token_ms", 1000 * model_seconds / tokens_total if tokens_total else 0.0),
            ("latency_avg_ms", statistics.fmean(batch_ms) if batch_ms else 0.0),
            ("latency_p50_ms", _percentile(sorted(batch_ms), 0.50)),
            ("latency_p95_ms", _percentile(sorted(batch_ms), 0.95)),
            ("latency_p99_ms", _percentile(sorted(batch_ms), 0.99)),
            ("batch_tokens_avg", tokens_total / len(batch_ms) if batch_ms else 0.0),
            ("results_stored", float(stored)),
        ]
        if service.load_memory_mb is not None:
            metrics.append(("model_memory_mb", service.load_memory_mb))
        db.add_all(Metric(experiment_id=experiment_id, metric_name=n, metric_value=v, category="overall") for n, v in metrics)

        if aligner is not None:
            accuracy = aligner.accuracy()
            if accuracy["overall"] is not None:
                db.add(Metric(experiment_id=experiment_id, metric_name="accuracy", metric_value=accuracy["overall"], category="overall"))
            for pos, value in accuracy["by_pos"].items():
                if value is not None:
                    db.add(Metric(experiment_id=experiment_id, metric_name="accuracy", metric_value=value, category=pos))
            for category, (low, high) in aligner.accuracy_intervals().items():
                db.add(Metric(experiment_id=experiment_id, metric_name="accuracy_ci_low", metric_value=low, category=category))
                db.add(Metric(experiment_id=experiment_id, metric_name="accuracy_ci_high", metric_value=high, category=category))
            for name, value in (aligner.conflation() or {}).items():
                if value is not None:
                    db.add(Metric(experiment_id=experiment_id, metric_name=f"conflation_{name}", metric_value=value, category="overall"))
            db.add(Metric(experiment_id=experiment_id, metric_name="gold_scored", metric_value=float(aligner.matched_count), category="overall"))
            for pos, count in aligner.totals_by_pos().items():
                db.add(Metric(experiment_id=experiment_id, metric_name="gold_scored", metric_value=float(count), category=pos))

        experiment.status = "completed"
        experiment.completed_at = utcnow()
        experiment.duration_seconds = model_seconds
        experiment.dataset_size = tokens_total
        experiment.progress = 100.0
        db.commit()

    except Exception as exc:
        db.rollback()
        experiment = db.get(Experiment, experiment_id)
        if experiment is not None:
            experiment.status = "failed"
            experiment.notes = f"{type(exc).__name__}: {exc}"
            experiment.completed_at = utcnow()
            db.commit()
    finally:
        if monitor is not None:
            monitor.stop()
        db.close()
