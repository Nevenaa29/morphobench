# Testovi za eksperimente.
# Pravljenje, pokretanje, tačnost i poređenje.

from fastapi.testclient import TestClient

from main import app
from tests.helpers import wait_until_finished as _wait_until_finished

client = TestClient(app)


# proverava pravljenje, pokretanje i čitanje eksperimenta
def test_create_run_and_read_back_experiment():
    created = client.post(
        "/api/experiments",
        json={"name": "test pystemmer run", "model_name": "pystemmer", "dataset_name": "sample_sr"},
    )
    assert created.status_code == 201
    experiment = created.json()
    assert experiment["status"] == "pending"
    experiment_id = experiment["id"]

    try:
        run_response = client.post(f"/api/experiments/{experiment_id}/run")
        assert run_response.status_code == 200

        finished = _wait_until_finished(client, experiment_id)
        assert finished["status"] == "completed"
        assert finished["dataset_size"] > 0
        assert finished["duration_seconds"] >= 0

        results = client.get(f"/api/experiments/{experiment_id}/results").json()
        assert len(results) == finished["dataset_size"]
        assert all(r["predicted_stem"] for r in results)
        assert all(r["predicted_lemma"] is None for r in results)

        metrics = client.get(f"/api/experiments/{experiment_id}/metrics").json()
        assert metrics["status"] == "completed"
        assert metrics["latency"]["avg_ms"] is not None
        assert metrics["throughput"]["tokens_per_second"] > 0
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da eksperiment bez dataseta bude neuspeo
def test_run_marks_experiment_failed_for_missing_dataset():
    created = client.post(
        "/api/experiments",
        json={"name": "test missing dataset", "model_name": "pystemmer", "dataset_name": "no_such_dataset"},
    )
    experiment_id = created.json()["id"]

    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        finished = _wait_until_finished(client, experiment_id)
        assert finished["status"] == "failed"
        assert "no_such_dataset" in finished["notes"]
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da se nepoznat model odbija
def test_create_experiment_rejects_unknown_model():
    response = client.post(
        "/api/experiments",
        json={"name": "bad model", "model_name": "no-such-model", "dataset_name": "sample_sr"},
    )
    assert response.status_code == 404


# proverava filtere po statusu i modelu
def test_list_experiments_filters_by_status_and_model():
    created = client.post(
        "/api/experiments",
        json={"name": "test filter", "model_name": "ljubesic_pandzic", "dataset_name": "sample_sr"},
    )
    experiment_id = created.json()["id"]

    try:
        pending = client.get("/api/experiments", params={"status": "pending", "model": "ljubesic_pandzic"})
        assert pending.status_code == 200
        assert any(e["id"] == experiment_id for e in pending.json())
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da brisanje briše i povezane podatke
def test_delete_experiment_cascades_and_returns_404_after():
    created = client.post(
        "/api/experiments",
        json={"name": "test delete", "model_name": "pystemmer", "dataset_name": "sample_sr"},
    )
    experiment_id = created.json()["id"]

    delete_response = client.delete(f"/api/experiments/{experiment_id}")
    assert delete_response.status_code == 204

    follow_up = client.get(f"/api/experiments/{experiment_id}")
    assert follow_up.status_code == 404


# proverava poređenje dva završena eksperimenta
def test_compare_two_completed_experiments():
    ids = []
    try:
        for model_name in ("pystemmer", "milosevic"):
            created = client.post(
                "/api/experiments",
                json={"name": f"compare {model_name}", "model_name": model_name, "dataset_name": "sample_sr"},
            )
            experiment_id = created.json()["id"]
            ids.append(experiment_id)
            client.post(f"/api/experiments/{experiment_id}/run")
            _wait_until_finished(client, experiment_id)

        response = client.post("/api/compare", json={"experiment_ids": ids})
        assert response.status_code == 200
        body = response.json()
        assert len(body["comparison"]) == 2
        assert body["winner_speed"] in ids
        assert body["winner_accuracy"] in ids
        assert all(row["accuracy_overall"] is not None for row in body["comparison"])
    finally:
        for experiment_id in ids:
            client.delete(f"/api/experiments/{experiment_id}")


# proverava da se tačnost računa prema gold standardu
def test_run_scores_accuracy_against_gold_standard():
    created = client.post(
        "/api/experiments",
        json={"name": "test accuracy scoring", "model_name": "pystemmer", "dataset_name": "sample_sr"},
    )
    experiment_id = created.json()["id"]

    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        _wait_until_finished(client, experiment_id)

        metrics = client.get(f"/api/experiments/{experiment_id}/metrics").json()
        assert metrics["accuracy"]["overall"] is not None
        assert 0 <= metrics["accuracy"]["overall"] <= 100
        assert set(metrics["accuracy"]["by_pos"]) == {"N", "V", "A", "P"}

        results = client.get(f"/api/experiments/{experiment_id}/results", params={"limit": 200}).json()
        gold_scored = [r for r in results if r["is_correct_stem"] is not None]
        assert len(gold_scored) == 41

        errors = client.get(f"/api/experiments/{experiment_id}/errors").json()
        assert len(errors) > 0
        assert all(e["error_type"] == "stem_error" for e in errors)
        assert all(e["pos"] in {"N", "V", "A", "P"} for e in errors)
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da bez gold standarda nema tačnosti
def test_run_on_dataset_without_gold_standard_reports_no_accuracy():
    created = client.post(
        "/api/experiments",
        json={"name": "test no gold", "model_name": "pystemmer", "dataset_name": "no_gold_sample"},
    )
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        finished = _wait_until_finished(client, experiment_id)
        assert finished["status"] == "completed"

        metrics = client.get(f"/api/experiments/{experiment_id}/metrics").json()
        assert metrics["accuracy"]["overall"] is None
        assert metrics["accuracy"]["by_pos"] == {}
        assert metrics["throughput"]["tokens_per_second"] > 0

        errors = client.get(f"/api/experiments/{experiment_id}/errors").json()
        assert errors == []
    finally:
        client.delete(f"/api/experiments/{experiment_id}")
