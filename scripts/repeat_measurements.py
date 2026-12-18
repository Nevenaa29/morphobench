# Skripta ponavlja merenje brzine više puta.
# Tako se vidi koliko se rezultat menja od izvršavanja do izvršavanja.

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from models.database import Experiment, SessionLocal, init_db  # noqa: E402
from services.registry import available_models, get_service  # noqa: E402
from tracking.experiments import build_metrics, create_experiment  # noqa: E402
from tracking.runner import run_experiment  # noqa: E402

WARMUP_TEXT = "Kuća je bila velika. Deca su igrala u dvorištu, a stariji čovek je zalivao cveće."


# računa medijanu, najmanju i najveću vrednost i koeficijent varijacije
def summarise(records: list) -> dict:
    groups: dict = {}
    for r in records:
        if r["status"] != "completed" or r.get("busy"):
            continue
        groups.setdefault(f"{r['model']}/{r['dataset']}", []).append(r)
    summary = {}
    for key, runs in groups.items():
        speeds = [r["tokens_per_second"] for r in runs]
        mean = statistics.fmean(speeds)
        summary[key] = {
            "n": len(speeds),
            "median_tokens_per_second": statistics.median(speeds),
            "min_tokens_per_second": min(speeds),
            "max_tokens_per_second": max(speeds),
            "cv_percent": 100.0 * statistics.pstdev(speeds) / mean if mean else None,
            "median_duration_seconds": statistics.median(r["duration_seconds"] for r in runs),
            "median_cpu_percent": statistics.median(r["cpu_avg_percent"] for r in runs if r["cpu_avg_percent"] is not None) if any(r["cpu_avg_percent"] is not None for r in runs) else None,
        }
    return summary


# čeka da procesor bude miran pre merenja
def wait_until_idle(threshold: float, max_wait: float) -> tuple:
    deadline = time.time() + max_wait
    while True:
        load = psutil.cpu_percent(interval=3.0)
        if load < threshold:
            return load, False
        if time.time() >= deadline:
            return load, True
        time.sleep(10.0)


# pravi i izvršava jedan eksperiment za merenje
def run_once(model: str, dataset: str, rep: int, total: int, baseline: float) -> str:
    db = SessionLocal()
    try:
        experiment = create_experiment(
            db,
            name=f"speed repeat {rep}/{total}",
            model_name=model,
            dataset_name=dataset,
            notes=f"Ponovljeno merenje {rep}/{total} (scripts/repeat_measurements.py); CPU sistema pre pokretanja {baseline:.1f}%",
        )
        experiment_id = experiment.id
    finally:
        db.close()
    run_experiment(experiment_id)
    return experiment_id


# uzima rezultat završenog merenja iz baze
def collect(experiment_id: str, model: str, dataset: str, rep: int, baseline: float, busy: bool) -> dict:
    db = SessionLocal()
    try:
        experiment = db.get(Experiment, experiment_id)
        record = {
            "experiment_id": experiment_id,
            "model": model,
            "dataset": dataset,
            "rep": rep,
            "status": experiment.status,
            "system_cpu_before_percent": baseline,
            "busy": busy,
            "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        if experiment.status == "completed":
            metrics = build_metrics(db, experiment)
            record.update(
                tokens=experiment.dataset_size,
                duration_seconds=experiment.duration_seconds,
                tokens_per_second=metrics.throughput.tokens_per_second,
                cpu_avg_percent=metrics.resources.cpu_avg_percent,
                memory_avg_mb=metrics.resources.memory_avg_mb,
            )
        else:
            record["notes"] = experiment.notes
        return record
    finally:
        db.close()


# ispisuje sažetak merenja
def print_summary(summary: dict) -> None:
    print(f"\n{'model / dataset':32s} {'n':>2s} {'median':>10s} {'min':>10s} {'max':>10s} {'CV %':>6s} {'median s':>9s}")
    for key, s in sorted(summary.items(), key=lambda kv: (kv[0].split('/')[1], kv[0].split('/')[0])):
        print(f"{key:32s} {s['n']:>2d} {s['median_tokens_per_second']:>10,.0f} {s['min_tokens_per_second']:>10,.0f} {s['max_tokens_per_second']:>10,.0f} {s['cv_percent']:>6.1f} {s['median_duration_seconds']:>9.2f}")


# ponavlja merenja po krugovima i upisuje rezultate u json
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta ponavlja merenje brzine više puta. Tako se vidi koliko se rezultat menja od izvršavanja do izvršavanja.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="+", default=["srwac_100k", "srwac_1m"])
    parser.add_argument("--fast-models", nargs="*", help="default: every available model whose speed_class is 'fast' (plugins included)")
    parser.add_argument("--slow-models", nargs="*", help="default: every available model whose speed_class is 'slow'")
    parser.add_argument("--reps-fast", type=int, default=5, help="rounds for the rule-based stemmers")
    parser.add_argument("--reps-slow", type=int, default=3, help="rounds for the neural lemmatisers")
    parser.add_argument("--idle-threshold", type=float, default=10.0, help="start a run only when system CPU is below this percent")
    parser.add_argument("--wait-idle", type=float, default=600.0, help="seconds to wait for the CPU to calm down before going ahead flagged as busy")
    parser.add_argument("--cooldown", type=float, default=3.0, help="seconds of rest between runs")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "speed_repeats.json")
    args = parser.parse_args()

    init_db()
    known = available_models()
    fast = args.fast_models if args.fast_models is not None else [m for m in known if get_service(m).speed_class == "fast"]
    slow = args.slow_models if args.slow_models is not None else [m for m in known if get_service(m).speed_class == "slow"]
    plan = {m: args.reps_fast for m in fast} | {m: args.reps_slow for m in slow}
    missing = [m for m in plan if m not in known]
    if missing:
        raise SystemExit(f"models not available: {missing} (available: {known})")

    print("warming up models ...", flush=True)
    for model in plan:
        get_service(model).process_text(WARMUP_TEXT)

    records: list = []
    rounds = max(plan.values())
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for rep in range(1, rounds + 1):
        for dataset in args.datasets:
            for model, reps in plan.items():
                if rep > reps:
                    continue
                baseline, busy = wait_until_idle(args.idle_threshold, args.wait_idle)
                if busy:
                    print(f"  warning: CPU still {baseline:.0f}% after waiting; this run is flagged busy", flush=True)
                experiment_id = run_once(model, dataset, rep, reps, baseline)
                record = collect(experiment_id, model, dataset, rep, baseline, busy)
                records.append(record)
                if record["status"] == "completed":
                    print(f"[round {rep}/{rounds}] {model:17s} {dataset:11s} {record['tokens_per_second']:>10,.0f} tokens/s  ({record['duration_seconds']:.2f}s, cpu {record['cpu_avg_percent'] or 0:.0f}%, idle before {baseline:.1f}%)", flush=True)
                else:
                    print(f"[round {rep}/{rounds}] {model} {dataset} FAILED: {record.get('notes')}", flush=True)
                args.out.write_text(
                    json.dumps({"started_at": started, "idle_threshold_percent": args.idle_threshold, "runs": records, "summary": summarise(records)}, indent=1, ensure_ascii=False),
                    encoding="utf-8",
                )
                time.sleep(args.cooldown)

    summary = summarise(records)
    print_summary(summary)
    print(f"\nwritten to {args.out}")
    if any(r["status"] != "completed" for r in records):
        sys.exit(1)


if __name__ == "__main__":
    main()
