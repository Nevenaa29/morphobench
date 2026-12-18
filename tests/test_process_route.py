# Testovi za rutu koja obrađuje kratak tekst.

import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)

_STEMMERS = {"pystemmer", "milosevic", "ljubesic_pandzic"}


# proverava da spisak modela ima sva tri stemera
def test_list_models_includes_all_three_stemmers():
    response = client.get("/api/models")
    assert response.status_code == 200
    assert _STEMMERS.issubset(set(response.json()["models"]))


# proverava stemovanje kratke rečenice
def test_process_stems_a_short_sentence():
    response = client.post(
        "/api/process",
        json={"text": "Kuća je bila velika", "model": "pystemmer", "task": "stem"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "pystemmer"
    assert body["token_count"] == 4
    assert len(body["tokens"]) == 4
    assert body["tokens"][0]["word"] == "Kuća"
    assert body["tokens"][0]["stem"] == "kuć"
    assert body["total_time_ms"] >= 0


# proverava da se nepoznat model odbija
def test_process_rejects_unknown_model():
    response = client.post(
        "/api/process",
        json={"text": "Kuća", "model": "no-such-model", "task": "stem"},
    )
    assert response.status_code == 404


# proverava da stemer ne prima zadatak lema
def test_process_rejects_lemma_task_on_stemmer():
    response = client.post(
        "/api/process",
        json={"text": "Kuća", "model": "pystemmer", "task": "lemma"},
    )
    assert response.status_code == 400


# proverava da se prazan tekst odbija
def test_process_rejects_empty_text():
    response = client.post(
        "/api/process",
        json={"text": "", "model": "pystemmer", "task": "stem"},
    )
    assert response.status_code == 422


# proverava lematizaciju preko CLASSLA ako je dostupna
def test_process_lemmatizes_via_classla_if_available():
    models = client.get("/api/models").json()["models"]
    if "classla" not in models:
        pytest.skip("CLASSLA model not downloaded on this machine")

    response = client.post(
        "/api/process",
        json={"text": "Kuća je bila velika.", "model": "classla", "task": "lemma"},
    )
    assert response.status_code == 200
    body = response.json()
    lemmas = {t["word"]: t["lemma"] for t in body["tokens"]}
    assert lemmas["Kuća"] == "kuća"


# proverava da CLASSLA ne prima zadatak stem
def test_process_rejects_stem_task_on_classla_if_available():
    models = client.get("/api/models").json()["models"]
    if "classla" not in models:
        pytest.skip("CLASSLA model not downloaded on this machine")

    response = client.post(
        "/api/process",
        json={"text": "Kuća", "model": "classla", "task": "stem"},
    )
    assert response.status_code == 400
