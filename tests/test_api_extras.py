# Testovi za manje funkcije API-ja.
# Datasetovi, detalji modela, sortiranje, rezultati testova opterećenja i provera ulaza.

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from main import app
from models.database import LoadTestRun, SessionLocal, init_db
from tests.helpers import wait_until_finished

client = TestClient(app)


# proverava da spisak dataseta kaže koji imaju gold standard
def test_datasets_endpoint_lists_files_and_whether_they_have_a_gold_standard():
    datasets = {d["name"]: d for d in client.get("/api/datasets").json()}
    assert datasets["sample_sr"]["has_gold_standard"] is True
    assert datasets["no_gold_sample"]["has_gold_standard"] is False
    assert datasets["sample_sr"]["bytes"] > 0


# proverava da detalji modela imaju zadatke i cenu učitavanja
def test_model_details_report_tasks_and_load_cost():
    details = {m["name"]: m for m in client.get("/api/models/details").json()}
    assert {"pystemmer", "milosevic", "ljubesic_pandzic"} <= set(details)
    assert details["pystemmer"]["tasks"] == ["stem"]
    assert all(m["load_seconds"] is not None and m["load_memory_mb"] is not None for m in details.values())
    if "classla" in details:
        assert details["classla"]["tasks"] == ["lemma"]
        assert details["classla"]["load_memory_mb"] > 100


# proverava da se beleži memorija samog modela
def test_run_records_the_models_own_memory_not_just_the_process():
    created = client.post("/api/experiments", json={"name": "mem", "model_name": "pystemmer", "dataset_name": "sample_sr"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)
        resources = client.get(f"/api/experiments/{experiment_id}/metrics").json()["resources"]
        assert resources["model_memory_mb"] is not None
        assert resources["model_memory_mb"] < resources["memory_avg_mb"]
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava sortiranje eksperimenata
def test_experiments_can_be_sorted():
    ids = []
    try:
        for name in ("b sort", "a sort", "c sort"):
            ids.append(client.post("/api/experiments", json={"name": name, "model_name": "pystemmer", "dataset_name": "sample_sr"}).json()["id"])
        ascending = [e["name"] for e in client.get("/api/experiments", params={"sort": "name", "order": "asc"}).json() if e["name"].endswith(" sort")]
        descending = [e["name"] for e in client.get("/api/experiments", params={"sort": "name", "order": "desc"}).json() if e["name"].endswith(" sort")]
        assert ascending == ["a sort", "b sort", "c sort"]
        assert descending == list(reversed(ascending))
        assert client.get("/api/experiments", params={"sort": "nonsense"}).status_code == 422
    finally:
        for experiment_id in ids:
            client.delete(f"/api/experiments/{experiment_id}")


# proverava da ime dataseta ne može da izađe iz foldera data
def test_dataset_names_cannot_escape_the_data_directory():
    for bad in ("../secrets", "..\\secrets", "a/b", "name.txt", ""):
        response = client.post("/api/experiments", json={"name": "x", "model_name": "pystemmer", "dataset_name": bad})
        assert response.status_code == 422, bad


# proverava da se nepoznati parametri odbijaju
def test_unknown_experiment_parameters_are_rejected():
    response = client.post(
        "/api/experiments",
        json={"name": "x", "model_name": "pystemmer", "dataset_name": "sample_sr", "parameters": {"nonsense": 1}},
    )
    assert response.status_code == 422


# proverava filter rezultata na tačne i netačne reči
def test_results_can_be_filtered_to_wrong_and_right_gold_words():
    created = client.post("/api/experiments", json={"name": "filter", "model_name": "pystemmer", "dataset_name": "sample_sr"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)
        wrong = client.get(f"/api/experiments/{experiment_id}/results", params={"correct": "false", "limit": 200}).json()
        right = client.get(f"/api/experiments/{experiment_id}/results", params={"correct": "true", "limit": 200}).json()
        assert len(wrong) == 14 and len(right) == 27
        assert all(r["is_correct_stem"] == 0 for r in wrong)
        assert all(r["is_correct_stem"] == 1 for r in right)
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da ruta vraća CPU i RAM uzorke
def test_system_metrics_endpoint_returns_the_samples_taken_during_a_run():
    created = client.post("/api/experiments", json={"name": "sys", "model_name": "pystemmer", "dataset_name": "sample_sr"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)
        samples = client.get(f"/api/experiments/{experiment_id}/system-metrics").json()
        assert len(samples) >= 1
        assert samples[0]["memory_mb"] > 0
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava redosled i filter rezultata testova opterećenja
def test_load_test_results_are_served_ordered_and_filterable():
    db = SessionLocal()
    try:
        for users, median in ((50, 40.0), (1, 5.0)):
            db.add(LoadTestRun(model_name="zz_test_model", task="stem", users=users, requests=100, failures=0, failure_rate=0.0, rps=10.0, median_ms=median, p95_ms=median * 2, p99_ms=median * 3))
        db.commit()
        rows = client.get("/api/loadtests", params={"model": "zz_test_model"}).json()
        assert [r["users"] for r in rows] == [1, 50]
        assert rows[0]["median_ms"] == 5.0
        assert client.get("/api/loadtests", params={"model": "no_such_model"}).json() == []
    finally:
        db.query(LoadTestRun).filter(LoadTestRun.model_name == "zz_test_model").delete()
        db.commit()
        db.close()


# proverava da se dashboard i njegovi fajlovi isporučuju
def test_dashboard_and_static_assets_are_served():
    page = client.get("/")
    assert page.status_code == 200 and "Morphobench" in page.text
    assert client.get("/static/js/dashboard.js").status_code == 200
    assert client.get("/static/css/style.css").status_code == 200
    assert client.get("/static/js/vendor/chart.umd.js").status_code == 200


# proverava da init_db dopuni staru bazu kolonama koje fale
def test_init_db_upgrades_a_database_created_before_the_progress_columns(tmp_path):
    legacy = create_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with legacy.begin() as connection:
        connection.execute(text("CREATE TABLE experiments (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, model_name VARCHAR NOT NULL, dataset_name VARCHAR NOT NULL, status VARCHAR NOT NULL)"))
        connection.execute(text("INSERT INTO experiments VALUES ('old', 'old run', 'pystemmer', 'sample_sr', 'completed')"))

    init_db(bind=legacy)

    columns = {c["name"] for c in inspect(legacy).get_columns("experiments")}
    assert {"progress", "tokens_processed"} <= columns
    assert "load_test_runs" in inspect(legacy).get_table_names()
    with legacy.connect() as connection:
        assert connection.execute(text("SELECT name FROM experiments WHERE id='old'")).scalar() == "old run"
    init_db(bind=legacy)


# proverava da se prekinuti eksperimenti i oni na čekanju označe kao neuspeli pri paljenju
def test_experiments_left_unfinished_by_a_stopped_server_are_marked_failed_on_startup():
    from models.database import Experiment
    from tracking.experiments import create_experiment, recover_interrupted_experiments

    db = SessionLocal()
    try:
        stuck = create_experiment(db, name="stuck", model_name="pystemmer", dataset_name="sample_sr")
        waiting = create_experiment(db, name="waiting", model_name="pystemmer", dataset_name="sample_sr")
        stuck.status = "running"
        db.commit()

        assert recover_interrupted_experiments(db) >= 2

        db.refresh(stuck)
        db.refresh(waiting)
        for experiment in (stuck, waiting):
            assert experiment.status == "failed" and "Prekinut" in experiment.notes and experiment.completed_at is not None
    finally:
        for experiment in db.query(Experiment).filter(Experiment.name.in_(["stuck", "waiting"])):
            db.delete(experiment)
        db.commit()
        db.close()
