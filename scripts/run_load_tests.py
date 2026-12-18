# Skripta pokreće testove opterećenja za sve modele i broj korisnika.
# Rezultate upisuje u tabelu load_test_runs.

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from models.database import LoadTestRun, SessionLocal, init_db  # noqa: E402


# vraća modele koje server nudi i zadatak za svaki
def server_models(base_url: str) -> dict:
    with urllib.request.urlopen(f"{base_url}/api/models/details", timeout=30) as response:
        details = json.load(response)
    return {m["name"]: ("stem" if "stem" in m["tasks"] else "lemma") for m in details}


# čeka da server počne da odgovara
def wait_for_server(base_url: str, timeout: float = 120.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/models", timeout=5) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(1.0)
    raise SystemExit("server did not become ready in time")


# pokreće novi server
def start_server(port: int) -> subprocess.Popen:
    env = dict(os.environ, MORPHOBENCH_PRELOAD="1")
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT,
        env=env,
    )


class Sampler(threading.Thread):
    # pamti proces koji se meri
    def __init__(self, pid: int):
        super().__init__(daemon=True)
        self.root = psutil.Process(pid)
        self.cpu, self.memory = [], []
        self._known = {}
        self._halt = threading.Event()

    # vraća proces servera i njegove podprocese
    def _tree(self):
        try:
            processes = [self.root] + self.root.children(recursive=True)
        except psutil.NoSuchProcess:
            return []
        for process in processes:
            self._known.setdefault(process.pid, process)
        return [self._known[p.pid] for p in processes]

    # meri CPU i RAM servera u petlji
    def run(self) -> None:
        for process in self._tree():
            process.cpu_percent(interval=None)
        while not self._halt.wait(1.0):
            cpu = memory = 0.0
            for process in self._tree():
                try:
                    cpu += process.cpu_percent(interval=None)
                    memory += process.memory_info().rss / (1024 * 1024)
                except psutil.NoSuchProcess:
                    pass
            self.cpu.append(cpu)
            self.memory.append(memory)

    # zaustavlja merenje
    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=3)


# gasi server
def stop_server(server: subprocess.Popen) -> None:
    try:
        tree = [psutil.Process(server.pid)] + psutil.Process(server.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for process in tree:
        try:
            process.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(tree, timeout=15)
    for process in alive:
        process.kill()


# pokreće jedan test opterećenja i vraća rezultat
def run_locust(model: str, task: str, users: int, spawn_rate: float, duration: int, tokens: int, base_url: str, csv_prefix: Path, dataset: str = None) -> dict:
    env = dict(os.environ, LT_MODEL=model, LT_TASK=task, LT_TOKENS=str(tokens))
    if dataset:
        env["LT_DATASET"] = dataset
    command = [
        sys.executable, "-m", "locust", "-f", str(ROOT / "evaluation" / "load_test.py"),
        "--headless", "-u", str(users), "-r", str(spawn_rate), "-t", f"{duration}s",
        "--host", base_url, "--csv", str(csv_prefix), "--only-summary", "--loglevel", "WARNING",
    ]
    subprocess.run(command, env=env, cwd=ROOT, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(f"{csv_prefix}_stats.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["Name"] == "Aggregated":
                return row
    raise RuntimeError("Locust produced no aggregated row")


# pretvara vrednost u broj
def to_float(value: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


# prolazi kroz sve modele i brojeve korisnika i upisuje rezultate
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta pokreće testove opterećenja za sve modele i broj korisnika. Rezultate upisuje u tabelu load_test_runs.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="+", help="default: every model the server offers")
    parser.add_argument("--users", type=int, nargs="+", default=[1, 50, 100])
    parser.add_argument("--duration", type=int, default=30, help="seconds per run")
    parser.add_argument("--spawn-rate", type=float, default=10.0, help="users started per second")
    parser.add_argument("--tokens", type=int, default=64, help="word tokens per request")
    parser.add_argument("--dataset", help="draw each request's text from data/<dataset>.txt (e.g. srwac_1m) instead of repeating one sample text")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--replace", action="store_true", help="delete earlier rows for these models first")
    args = parser.parse_args()

    init_db()
    base_url = f"http://127.0.0.1:{args.port}"

    server = start_server(args.port)
    try:
        print("starting server and loading models ...", flush=True)
        wait_for_server(base_url)
        tasks = server_models(base_url)
        models = args.models or list(tasks)
        unknown = [m for m in models if m not in tasks]
        if unknown:
            raise SystemExit(f"models not available on the server: {unknown} (available: {list(tasks)})")
        if args.replace:
            db = SessionLocal()
            db.query(LoadTestRun).filter(LoadTestRun.model_name.in_(models)).delete(synchronize_session=False)
            db.commit()
            db.close()
        output_dir = Path(tempfile.mkdtemp(prefix="morphobench_locust_"))

        for model in models:
            task = tasks[model]
            for users in args.users:
                time.sleep(5)
                sampler = Sampler(server.pid)
                sampler.start()
                row = run_locust(model, task, users, args.spawn_rate, args.duration, args.tokens, base_url, output_dir / f"{model}_{users}", args.dataset)
                sampler.stop()

                requests_, failures = int(to_float(row["Request Count"])), int(to_float(row["Failure Count"]))
                rps = to_float(row["Requests/s"])
                record = LoadTestRun(
                    model_name=model,
                    task=task,
                    users=users,
                    spawn_rate=args.spawn_rate,
                    duration_seconds=float(args.duration),
                    payload_tokens=args.tokens,
                    requests=requests_,
                    failures=failures,
                    failure_rate=100.0 * failures / requests_ if requests_ else 0.0,
                    rps=rps,
                    avg_ms=to_float(row["Average Response Time"]),
                    median_ms=to_float(row["50%"]),
                    p95_ms=to_float(row["95%"]),
                    p99_ms=to_float(row["99%"]),
                    tokens_per_second=rps * args.tokens,
                    cpu_avg_percent=sum(sampler.cpu) / len(sampler.cpu) if sampler.cpu else None,
                    memory_avg_mb=sum(sampler.memory) / len(sampler.memory) if sampler.memory else None,
                    notes=f"single uvicorn process; {args.tokens} tokens/request from {args.dataset or 'sample_sr (one fixed text)'}; spawn rate {args.spawn_rate}/s",
                )
                summary = (
                    f"{model:17s} users={users:3d}  rps={rps:8.1f}  median={record.median_ms:8.0f}ms  "
                    f"p95={record.p95_ms:8.0f}ms  p99={record.p99_ms:8.0f}ms  fail={record.failure_rate:5.1f}%  "
                    f"cpu={record.cpu_avg_percent or 0:5.0f}%"
                )
                db = SessionLocal()
                db.add(record)
                db.commit()
                db.close()
                print(summary, flush=True)
    finally:
        stop_server(server)


if __name__ == "__main__":
    main()
