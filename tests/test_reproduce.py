# Testovi za ponavljanje eksperimenata.

import shutil

import pytest

from config import settings
from models.database import Experiment, SessionLocal
from tracking.experiments import create_experiment
from tracking.reproduce import reproduce_experiment
from tracking.runner import run_experiment


# pravi privremenu kopiju dataseta za test
@pytest.fixture()
def scratch_dataset():
    text = (settings.DATA_DIR / "sample_sr.txt").read_text(encoding="utf-8")
    (settings.DATA_DIR / "scratch.txt").write_text(text, encoding="utf-8")
    shutil.copy(settings.DATA_DIR / "sample_sr.gold.json", settings.DATA_DIR / "scratch.gold.json")
    yield "scratch"
    (settings.DATA_DIR / "scratch.txt").unlink(missing_ok=True)
    (settings.DATA_DIR / "scratch.gold.json").unlink(missing_ok=True)


# pravi i izvršava eksperiment za test
def _completed_experiment(model: str, dataset: str) -> str:
    db = SessionLocal()
    try:
        experiment = create_experiment(db, name=f"{model} original", model_name=model, dataset_name=dataset)
        experiment_id = experiment.id
    finally:
        db.close()
    run_experiment(experiment_id)
    return experiment_id


# briše eksperiment posle testa
def _delete(*ids):
    db = SessionLocal()
    try:
        for experiment_id in ids:
            experiment = db.get(Experiment, experiment_id)
            if experiment is not None:
                db.delete(experiment)
        db.commit()
    finally:
        db.close()


# proverava da se završen eksperiment ponavlja sa istim rezultatom
@pytest.mark.parametrize("model", ["pystemmer", "milosevic", "ljubesic_pandzic"])
def test_a_finished_experiment_is_reproduced_exactly(scratch_dataset, model):
    original_id = _completed_experiment(model, scratch_dataset)
    report = reproduce_experiment(original_id)
    try:
        assert report["reproduced"], [c for c in report["checks"] if not c["ok"]]
        assert {c["check"] for c in report["checks"]} >= {
            "dataset hash unchanged", "stored predictions identical", "accuracy figures identical", "error log identical",
        }
        assert report["reproduction_id"] != original_id
        assert report["timing"]["ratio"] is not None
    finally:
        _delete(original_id, report["reproduction_id"])


# proverava da se promenjen dataset primeti
def test_a_changed_dataset_is_detected_and_not_reported_as_reproduced(scratch_dataset):
    original_id = _completed_experiment("pystemmer", scratch_dataset)
    with open(settings.DATA_DIR / "scratch.txt", "a", encoding="utf-8") as f:
        f.write("Dodatna rečenica koja menja dataset.\n")

    report = reproduce_experiment(original_id)
    try:
        assert report["reproduced"] is False
        failed = {c["check"] for c in report["checks"] if not c["ok"]}
        assert "dataset hash unchanged" in failed
        assert "same number of tokens" in failed
    finally:
        _delete(original_id, report["reproduction_id"])


# proverava da se nezavršen eksperiment ne ponavlja
def test_reproduce_refuses_experiments_that_are_not_finished(scratch_dataset):
    db = SessionLocal()
    try:
        pending = create_experiment(db, name="never run", model_name="pystemmer", dataset_name=scratch_dataset)
        pending_id = pending.id
    finally:
        db.close()
    try:
        with pytest.raises(ValueError):
            reproduce_experiment(pending_id)
        with pytest.raises(LookupError):
            reproduce_experiment("exp_does_not_exist")
    finally:
        _delete(pending_id)


# proverava da keep=False briše ponovljeni eksperiment
def test_keep_false_removes_the_reproduction(scratch_dataset):
    original_id = _completed_experiment("pystemmer", scratch_dataset)
    report = reproduce_experiment(original_id, keep=False)
    db = SessionLocal()
    try:
        assert db.get(Experiment, report["reproduction_id"]) is None
        assert db.get(Experiment, original_id) is not None
    finally:
        db.close()
        _delete(original_id)
