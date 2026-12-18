# Testovi za obradu dataseta po delovima.
# Deljenje na delove ne sme da promeni rezultat.

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from config import settings
from evaluation.accuracy import GoldAligner, load_gold_standard
from main import app
from services.base import ProcessedToken
from tests.helpers import wait_until_finished
from tracking.datasets import iter_chunks

client = TestClient(app)


# pravi dataset sa jednom rečenicom u redu
@pytest.fixture()
def multiline_dataset():
    text = (settings.DATA_DIR / "sample_sr.txt").read_text(encoding="utf-8")
    sentences = [s.strip() for s in text.replace(". ", ".\n").splitlines() if s.strip()]
    (settings.DATA_DIR / "multiline.txt").write_text("\n".join(sentences) + "\n", encoding="utf-8")
    shutil.copy(settings.DATA_DIR / "sample_sr.gold.json", settings.DATA_DIR / "multiline.gold.json")
    yield "multiline"
    (settings.DATA_DIR / "multiline.txt").unlink(missing_ok=True)
    (settings.DATA_DIR / "multiline.gold.json").unlink(missing_ok=True)


# pokreće eksperiment i vraća njegove podatke
def _run(model, dataset, parameters=None):
    created = client.post(
        "/api/experiments",
        json={"name": "chunk test", "model_name": model, "dataset_name": dataset, "parameters": parameters},
    )
    assert created.status_code == 201, created.text
    experiment_id = created.json()["id"]
    client.post(f"/api/experiments/{experiment_id}/run")
    finished = wait_until_finished(client, experiment_id)
    assert finished["status"] == "completed", finished["notes"]
    return experiment_id, finished


# proverava da se delovi seku samo na kraju reda
def test_iter_chunks_cuts_only_at_line_ends(tmp_path):
    path = tmp_path / "corpus.txt"
    lines = [f"rečenica broj {i} ima nekoliko reči\n" for i in range(50)]
    path.write_bytes("".join(lines).encode("utf-8"))

    chunks = list(iter_chunks(path, chunk_chars=200))

    assert len(chunks) > 3
    assert "".join(text for text, _ in chunks) == "".join(lines)
    assert all(text.endswith("\n") for text, _ in chunks)
    positions = [read for _, read in chunks]
    assert positions == sorted(positions)
    assert positions[-1] == path.stat().st_size


# proverava da je poravnanje isto za ceo tekst i za delove
def test_gold_alignment_is_identical_whether_fed_whole_or_in_chunks():
    gold = load_gold_standard("sample_sr")
    words = [e.word for e in gold]
    tokens = []
    for i, word in enumerate(words):
        tokens.append(ProcessedToken(word="und", stem="und"))
        tokens.append(ProcessedToken(word=word, stem="x" if i % 3 else gold[i].gold_stem))

    whole = GoldAligner(gold)
    whole.feed(tokens)

    chunked = GoldAligner(gold)
    for start in range(0, len(tokens), 7):
        chunked.feed(tokens[start : start + 7])

    assert whole.matched_count == chunked.matched_count == len(gold)
    assert whole.accuracy() == chunked.accuracy()
    assert whole.totals_by_pos() == chunked.totals_by_pos()


# proverava da mali delovi daju istu tačnost i greške
def test_small_chunks_give_the_same_accuracy_and_errors_as_one_big_chunk(multiline_dataset):
    big_id, _ = _run("pystemmer", multiline_dataset, {"chunk_chars": 10_000_000})
    small_id, small = _run("pystemmer", multiline_dataset, {"chunk_chars": 60})
    try:
        big_metrics = client.get(f"/api/experiments/{big_id}/metrics").json()
        small_metrics = client.get(f"/api/experiments/{small_id}/metrics").json()

        assert small_metrics["accuracy"] == big_metrics["accuracy"]
        assert client.get(f"/api/experiments/{small_id}/errors").json() == client.get(f"/api/experiments/{big_id}/errors").json()
        assert small_metrics["latency"]["batch_tokens_avg"] < big_metrics["latency"]["batch_tokens_avg"]
        assert small["progress"] == 100.0
    finally:
        client.delete(f"/api/experiments/{big_id}")
        client.delete(f"/api/experiments/{small_id}")


# proverava da ograničenje čuvanja ne menja ocenjene reči
def test_max_stored_results_caps_rows_but_keeps_every_gold_scored_word(multiline_dataset):
    experiment_id, finished = _run("pystemmer", multiline_dataset, {"max_stored_results": 5})
    try:
        results = client.get(f"/api/experiments/{experiment_id}/results", params={"limit": 1000}).json()
        scored = [r for r in results if r["is_correct_stem"] is not None]

        assert len(scored) == 41
        assert 41 <= len(results) < finished["dataset_size"]
        accuracy = client.get(f"/api/experiments/{experiment_id}/metrics").json()["accuracy"]["overall"]
        assert accuracy == pytest.approx(65.85365853658537)
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da ponovno pokretanje menja stare rezultate
def test_rerunning_an_experiment_replaces_its_results(multiline_dataset):
    experiment_id, first = _run("pystemmer", multiline_dataset)
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        second = wait_until_finished(client, experiment_id)
        assert second["status"] == "completed"
        results = client.get(f"/api/experiments/{experiment_id}/results", params={"limit": 1000}).json()
        assert len(results) == first["dataset_size"]
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da parametri sadrže otisak za ponovljivost
def test_experiment_parameters_endpoint_holds_the_reproducibility_fingerprint(multiline_dataset):
    experiment_id, _ = _run("pystemmer", multiline_dataset, {"chunk_chars": 500})
    try:
        parameters = client.get(f"/api/experiments/{experiment_id}/parameters").json()
        assert parameters["chunk_chars"] == 500
        assert len(parameters["dataset"]["sha256"]) == 64
        assert parameters["dataset"]["run_sha256"] == parameters["dataset"]["sha256"]
        assert len(parameters["gold_standard_sha256"]) == 64
        assert parameters["environment"]["python_version"]
        assert any(p.lower().startswith("fastapi==") for p in parameters["environment"]["packages"])
        json.dumps(parameters)
    finally:
        client.delete(f"/api/experiments/{experiment_id}")
