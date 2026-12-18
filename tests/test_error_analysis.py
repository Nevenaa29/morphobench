# Testovi za razvrstavanje grešaka u kategorije.

import pytest
from fastapi.testclient import TestClient

from evaluation.error_analysis import classify_error, classify_lemma_error, classify_stem_error
from main import app
from tests.helpers import wait_until_finished

client = TestClient(app)


# proverava kategorije grešaka kod stemova
@pytest.mark.parametrize(
    "word, predicted, expected, category",
    [
        ("kraju", "kra", "kraj", "over_stemming"),
        ("Nalazila", "nalazi", "nalaz", "under_stemming"),
        ("stariji", "starij", "star", "under_stemming"),
        ("bila", "bila", "bi", "unchanged_word"),
        ("Njegova", "neg", "njegov", "unrelated"),
        ("dvorište", "dvoriš", "dvorišt", "over_stemming"),
        ("sedela", "sedel", "sed", "under_stemming"),
        ("kuća", "kuk", "kuč", "divergent_ending"),
    ],
)
def test_stem_error_categories(word, predicted, expected, category):
    assert classify_stem_error(word, predicted, expected) == category


# proverava kategorije grešaka kod lema
@pytest.mark.parametrize(
    "word, predicted, expected, category",
    [
        ("rastao", "rastati", "rasti", "wrong_paradigm"),
        ("Deca", "deca", "dete", "unchanged_form"),
        ("peći", "pek", "peć", "unrelated_lemma"),
    ],
)
def test_lemma_error_categories(word, predicted, expected, category):
    assert classify_lemma_error(word, predicted, expected) == category


# proverava izbor vrste greške i prazne vrednosti
def test_classify_error_dispatches_on_error_type_and_tolerates_missing_values():
    assert classify_error("stem_error", "kraju", "kra", "kraj") == "over_stemming"
    assert classify_error("lemma_error", "rastao", "rastati", "rasti") == "wrong_paradigm"
    assert classify_error("stem_error", "x", None, None) == "unrelated"


# proverava da se analiza slaže sa zapisom grešaka i tačnošću
def test_analysis_endpoint_matches_the_error_log_and_accuracy():
    created = client.post("/api/experiments", json={"name": "analysis", "model_name": "pystemmer", "dataset_name": "sample_sr"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)

        errors = client.get(f"/api/experiments/{experiment_id}/errors").json()
        analysis = client.get(f"/api/experiments/{experiment_id}/errors/analysis").json()
        metrics = client.get(f"/api/experiments/{experiment_id}/metrics").json()

        assert analysis["total_errors"] == len(errors) == 14
        assert analysis["scored_words"] == 41
        assert sum(analysis["categories"].values()) == len(errors)
        assert all(e["category"] for e in errors)

        for pos, row in analysis["by_pos"].items():
            assert row["accuracy"] == pytest.approx(metrics["accuracy"]["by_pos"][pos])
            assert row["scored"] - row["errors"] >= 0

        assert analysis["categories"].get("under_stemming", 0) > analysis["categories"].get("over_stemming", 0)
        assert analysis["leftover_suffixes"]
        assert sum(item["count"] for item in analysis["top_errors"]) <= len(errors)
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da je analiza bez gold standarda prazna ali ispravna
def test_analysis_of_a_dataset_without_gold_standard_is_empty_but_valid():
    created = client.post("/api/experiments", json={"name": "no gold", "model_name": "pystemmer", "dataset_name": "no_gold_sample"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)
        analysis = client.get(f"/api/experiments/{experiment_id}/errors/analysis").json()
        assert analysis["total_errors"] == 0
        assert analysis["scored_words"] == 0
        assert analysis["categories"] == {}
    finally:
        client.delete(f"/api/experiments/{experiment_id}")
