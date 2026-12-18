# Testovi za Paice indekse i interval poverenja za tačnost.

import pytest
from fastapi.testclient import TestClient

from evaluation.accuracy import GoldAligner, GoldEntry
from evaluation.conflation import conflation_indices
from main import app
from services.base import ProcessedToken
from tests.helpers import wait_until_finished

client = TestClient(app)


# proverava indekse na primeru izračunatom ručno
def test_indices_on_a_hand_worked_example():
    result = conflation_indices([("w1", "g1", "a"), ("w2", "g1", "a"), ("w3", "g1", "b"), ("w4", "g2", "a")])
    assert result["under_stemming_index"] == pytest.approx(2 / 3)
    assert result["over_stemming_index"] == pytest.approx(2 / 3)
    assert result["stemming_weight"] == pytest.approx(1.0)
    assert result["types"] == 4


# proverava da savršen stemer ima nule na oba indeksa
def test_a_perfect_stemmer_scores_zero_on_both_indices():
    items = [("kuća", "kuća", "kuć"), ("kuće", "kuća", "kuć"), ("kući", "kuća", "kuć"), ("grad", "grad", "grad"), ("grada", "grad", "grad")]
    result = conflation_indices(items)
    assert result["under_stemming_index"] == 0 and result["over_stemming_index"] == 0


# proverava krajnje slučajeve, stemer koji ne menja ništa i stemer koji seče sve
def test_a_stemmer_that_changes_nothing_never_over_stems_and_a_stemmer_that_cuts_everything_never_under_stems():
    items = [("kuća", "kuća"), ("kuće", "kuća"), ("grad", "grad"), ("grada", "grad")]
    unchanged = conflation_indices([(w, g, w) for w, g in items])
    assert unchanged["over_stemming_index"] == 0 and unchanged["under_stemming_index"] == 1
    everything = conflation_indices([(w, g, "x") for w, g in items])
    assert everything["under_stemming_index"] == 0 and everything["over_stemming_index"] == 1


# proverava da se homografi izostavljaju, a ponovljeni oblici broje jednom
def test_homographs_are_left_out_and_repeated_forms_count_once():
    items = [("bila", "biti", "bi"), ("bila", "bilo", "bi"), ("kuće", "kuća", "kuć"), ("kuće", "kuća", "kuć"), ("kuća", "kuća", "kuć")]
    result = conflation_indices(items)
    assert result["ambiguous_dropped"] == 1
    assert result["types"] == 2


# proverava da prazan ulaz daje None
def test_nothing_to_compare_gives_none():
    assert conflation_indices([]) is None


# pravi poravnate reči za test
def _aligned(stems):
    gold = [GoldEntry("igrala", "V", "igra", "igrati", 1), GoldEntry("igraju", "V", "igra", "igrati", 1), GoldEntry("kuće", "N", "kuć", "kuća", 2)]
    aligner = GoldAligner(gold)
    aligner.feed([ProcessedToken(g.word, stem=s) for g, s in zip(gold, stems)])
    return aligner


# proverava da se gold lema koristi kao grupa reči
def test_aligner_conflation_uses_the_gold_lemma_as_group():
    perfect = _aligned(["igra", "igra", "kuć"]).conflation()
    assert perfect["under_stemming_index"] == 0 and perfect["over_stemming_index"] == 0
    split = _aligned(["igral", "igra", "kuć"]).conflation()
    assert split["under_stemming_index"] == 1


# proverava da je interval ponovljiv, uređen i da sadrži tačnost
def test_accuracy_interval_is_reproducible_ordered_and_contains_the_accuracy():
    gold = [GoldEntry(f"w{i}", "N" if i % 2 else "V", f"s{i}", f"l{i}", i // 3) for i in range(60)]
    aligner = GoldAligner(gold)
    aligner.feed([ProcessedToken(g.word, stem=g.gold_stem if i % 4 else "wrong") for i, g in enumerate(gold)])

    first, second = aligner.accuracy_intervals(), aligner.accuracy_intervals()
    assert first == second
    low, high = first["overall"]
    assert low <= aligner.accuracy()["overall"] <= high
    assert 0 <= low < high <= 100
    assert set(first) == {"overall", "N", "V"}


# proverava da savršen rezultat ima interval od jedne tačke
def test_interval_of_a_perfect_run_is_a_point():
    gold = [GoldEntry(f"w{i}", "N", f"s{i}", None, i // 2) for i in range(20)]
    aligner = GoldAligner(gold)
    aligner.feed([ProcessedToken(g.word, stem=g.gold_stem) for g in gold])
    assert aligner.accuracy_intervals()["overall"] == (100.0, 100.0)


# proverava da se interval i indeksi čuvaju i vraćaju kroz API
def test_run_stores_and_serves_interval_and_conflation_metrics():
    created = client.post("/api/experiments", json={"name": "extra metrics", "model_name": "pystemmer", "dataset_name": "sample_sr"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)
        metrics = client.get(f"/api/experiments/{experiment_id}/metrics").json()

        low, high = metrics["accuracy"]["overall_ci"]
        assert low <= metrics["accuracy"]["overall"] <= high
        assert set(metrics["accuracy"]["by_pos_ci"]) == {"N", "V", "A", "P"}
        assert metrics["conflation"]["types"] > 0
        assert 0 <= metrics["conflation"]["under_stemming_index"] <= 1
        assert 0 <= metrics["conflation"]["over_stemming_index"] <= 1

        row = client.post("/api/compare", json={"experiment_ids": [experiment_id, experiment_id]}).json()["comparison"][0]
        assert row["accuracy_ci"] == [low, high]
        assert row["under_stemming_index"] == metrics["conflation"]["under_stemming_index"]
    finally:
        client.delete(f"/api/experiments/{experiment_id}")


# proverava da bez gold standarda nema intervala ni indeksa
def test_a_run_without_gold_standard_has_no_interval_and_no_conflation():
    created = client.post("/api/experiments", json={"name": "no gold", "model_name": "pystemmer", "dataset_name": "no_gold_sample"})
    experiment_id = created.json()["id"]
    try:
        client.post(f"/api/experiments/{experiment_id}/run")
        wait_until_finished(client, experiment_id)
        metrics = client.get(f"/api/experiments/{experiment_id}/metrics").json()
        assert metrics["accuracy"]["overall_ci"] is None
        assert metrics["conflation"]["under_stemming_index"] is None
    finally:
        client.delete(f"/api/experiments/{experiment_id}")
