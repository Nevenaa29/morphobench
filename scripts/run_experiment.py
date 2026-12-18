# Skripta pokreće eksperimente iz komandne linije.
# Može i da ponovi eksperiment koji je već završen.

import argparse
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.database import Experiment, SessionLocal, init_db  # noqa: E402
from services.registry import available_models  # noqa: E402
from tracking.experiments import build_metrics, create_experiment  # noqa: E402
from tracking.reproduce import reproduce_experiment  # noqa: E402
from tracking.runner import run_experiment  # noqa: E402


# ispisuje napredak eksperimenta dok traje
def _report_progress(experiment_id: str, stop: threading.Event) -> None:
    while not stop.wait(5.0):
        db = SessionLocal()
        try:
            experiment = db.get(Experiment, experiment_id)
            if experiment is not None and experiment.status == "running":
                print(f"    ... {experiment.progress:5.1f}%  {experiment.tokens_processed:,} tokens", flush=True)
        finally:
            db.close()


# pravi i pokreće jedan eksperiment
def run_one(model: str, dataset: str, name: str = None, chunk_chars: int = None) -> str:
    db = SessionLocal()
    try:
        parameters = {"chunk_chars": chunk_chars} if chunk_chars else None
        experiment = create_experiment(
            db,
            name=name or f"{model} / {dataset}",
            model_name=model,
            dataset_name=dataset,
            notes="Pokrenuto iz scripts/run_experiment.py",
            parameters=parameters,
        )
        experiment_id = experiment.id
    finally:
        db.close()

    print(f"{experiment_id}  {model} on {dataset}", flush=True)
    stop = threading.Event()
    reporter = threading.Thread(target=_report_progress, args=(experiment_id, stop), daemon=True)
    reporter.start()
    try:
        run_experiment(experiment_id)
    finally:
        stop.set()

    db = SessionLocal()
    try:
        experiment = db.get(Experiment, experiment_id)
        if experiment.status != "completed":
            print(f"    FAILED: {experiment.notes}")
            return experiment_id
        metrics = build_metrics(db, experiment)
        accuracy = f"{metrics.accuracy.overall:.1f}%" if metrics.accuracy.overall is not None else "n/a (no gold standard)"
        print(
            f"    {experiment.dataset_size:,} tokens in {experiment.duration_seconds:.2f}s"
            f"  ->  {metrics.throughput.tokens_per_second:,.0f} tokens/s"
            f"  | accuracy {accuracy}"
            f"  | cpu {metrics.resources.cpu_avg_percent or 0:.0f}%  ram {metrics.resources.memory_avg_mb or 0:,.0f} MB"
        )
    finally:
        db.close()
    return experiment_id


# ispisuje izveštaj o ponavljanju eksperimenta
def print_reproduction(report: dict) -> None:
    print(f"Original:     {report['original_id']}")
    print(f"Reproduction: {report['reproduction_id']}")
    for c in report["checks"]:
        print(f"  [{'ok' if c['ok'] else 'FAIL'}] {c['check']}" + (f"  ({c['detail']})" if not c["ok"] and c["detail"] else ""))
    timing = report["timing"]
    if timing["ratio"] is not None:
        print(f"  timing: {timing['original_tokens_per_second']:,.0f} -> {timing['reproduction_tokens_per_second']:,.0f} tokens/s (x{timing['ratio']:.2f}; expected to vary)")
    for w in report["warnings"]:
        print(f"  warning: {w}")
    print("REPRODUCED" if report["reproduced"] else "NOT REPRODUCED")


# pokreće eksperimente prema argumentima iz komandne linije
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta pokreće eksperimente iz komandne linije. Može i da ponovi eksperiment koji je već završen.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reproduce", metavar="EXPERIMENT_ID")
    parser.add_argument("--model", nargs="+", help="one or more model names (see GET /api/models; plugins from services/plugins/ are included)")
    parser.add_argument("--dataset", nargs="+", help="dataset name(s), i.e. data/<name>.txt without the extension")
    parser.add_argument("--name", help="experiment name (default: '<model> / <dataset>')")
    parser.add_argument("--chunk-chars", type=int, help="override the chunk size (default from config.py)")
    args = parser.parse_args()

    init_db()
    if args.reproduce:
        report = reproduce_experiment(args.reproduce)
        print_reproduction(report)
        sys.exit(0 if report["reproduced"] else 1)

    if not (args.model and args.dataset):
        parser.error("give --model and --dataset, or --reproduce")
    known = available_models()
    for model in args.model:
        if model not in known:
            parser.error(f"unknown or unavailable model '{model}' (available: {known})")
    for dataset in args.dataset:
        for model in args.model:
            run_one(model, dataset, args.name, args.chunk_chars)


if __name__ == "__main__":
    main()
