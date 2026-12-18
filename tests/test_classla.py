# Testovi za CLASSLA lematizator.
# Preskaču se ako model nije preuzet.

import pytest

from services.lemmatizer_classla import ClasslaService


# učitava CLASSLA ili preskače testove ako ga nema
@pytest.fixture(scope="module")
def classla_service():
    service = ClasslaService()
    try:
        service.load_model()
    except Exception as exc:
        pytest.skip(f"CLASSLA model not available: {exc}")
    return service


# proverava da CLASSLA vraća leme i oznake
def test_process_text_lemmatizes_and_tags(classla_service):
    results = classla_service.process_text("Kuća je bila velika.")
    words = [r.word for r in results]
    lemmas = {r.word: r.lemma for r in results}

    assert "Kuća" in words
    assert lemmas["Kuća"] == "kuća"
    assert all(r.lemma for r in results)
    assert all(r.pos for r in results)


# proverava da CLASSLA koristi kontekst za oblike istog izgleda
def test_process_text_resolves_case_syncretism_via_context(classla_service):
    results = classla_service.process_text("Oni su radili ceo dan.")
    lemmas = {r.word: r.lemma for r in results}
    assert lemmas.get("radili") == "raditi"


# proverava da CLASSLA podržava samo lemu
def test_supported_tasks_is_lemma_only(classla_service):
    assert classla_service.supported_tasks == frozenset({"lemma"})
