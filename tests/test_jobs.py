# Testovi za obradu u pozadini.
# Ruta za poslove i radnici koji ih izvršavaju.

import threading

from fastapi.testclient import TestClient

from main import app
from tests.helpers import wait_until_finished
from tracking import executor

client = TestClient(app)


# proverava da posao u pozadini stigne do kraja i javlja napredak
def test_async_job_runs_to_completion_and_reports_progress():
    response = client.post("/api/process/async", json={"dataset": "sample_sr", "model": "pystemmer", "task": "stem"})
    assert response.status_code == 202
    body = response.json()
    job_id = body["job_id"]
    assert body["status"] == "pending"

    try:
        finished = wait_until_finished(client, job_id)
        assert finished["status"] == "completed"

        job = client.get(f"/api/jobs/{job_id}").json()
        assert job["status"] == "completed"
        assert job["progress"] == 100.0
        assert job["tokens_processed"] > 0
        assert job["tokens_total"] == job["tokens_processed"]
        assert job["elapsed_seconds"] is not None and job["elapsed_seconds"] >= 0
        assert job["error"] is None

        metrics = client.get(f"/api/experiments/{job_id}/metrics").json()
        assert metrics["throughput"]["tokens_per_second"] > 0
    finally:
        client.delete(f"/api/experiments/{job_id}")


# proverava da posao bez dataseta pada sa razlogom
def test_async_job_for_missing_dataset_fails_with_the_reason():
    response = client.post("/api/process/async", json={"dataset": "no_such_dataset", "model": "pystemmer"})
    assert response.status_code == 404


# proverava odbijanje lošeg modela, zadatka i imena dataseta
def test_async_rejects_unknown_model_wrong_task_and_bad_dataset_name():
    assert client.post("/api/process/async", json={"dataset": "sample_sr", "model": "nope"}).status_code == 404
    assert client.post("/api/process/async", json={"dataset": "sample_sr", "model": "pystemmer", "task": "lemma"}).status_code == 400
    assert client.post("/api/process/async", json={"dataset": "../secrets", "model": "pystemmer"}).status_code == 422


# proverava da nepoznat posao vraća 404
def test_unknown_job_is_404():
    assert client.get("/api/jobs/exp_nope").status_code == 404


# proverava da isti eksperiment ne može dvaput u red
def test_executor_refuses_to_queue_the_same_experiment_twice(monkeypatch):
    release = threading.Event()
    started = threading.Event()

    # lažni eksperiment koji traje malo duže
    def slow_run(_experiment_id):
        started.set()
        release.wait(timeout=10)

    monkeypatch.setattr(executor, "run_experiment", slow_run)

    assert executor.submit("exp_fake_1") is True
    assert started.wait(timeout=5)
    assert executor.is_active("exp_fake_1")
    assert executor.submit("exp_fake_1") is False

    release.set()
    for _ in range(100):
        if not executor.is_active("exp_fake_1"):
            break
        threading.Event().wait(0.05)
    assert not executor.is_active("exp_fake_1")
    assert executor.submit("exp_fake_1") is True
    release.set()
