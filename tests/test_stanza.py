# Testovi za Stanza lematizator.
# Preskaču se ako model nije preuzet.

import pytest

from services.lemmatizer_stanza import StanzaService


# učitava Stanza ili preskače testove ako je nema
@pytest.fixture(scope="module")
def stanza_service():
    service = StanzaService()
    try:
        service.load_model()
    except Exception as exc:
        pytest.skip(f"Stanza model not available: {exc}")
    return service


# proverava da Stanza vraća leme i oznake
def test_process_text_lemmatizes_and_tags(stanza_service):
    results = stanza_service.process_text("Kuća je bila velika. Deca su igrala u dvorištu.")
    lemmas = {r.word: r.lemma for r in results}

    assert lemmas["Kuća"] == "kuća"
    assert lemmas["igrala"] == "igrati"
    assert all(r.lemma for r in results)
    assert all(r.pos for r in results)
    assert {r.sentence_id for r in results} == {0, 1}


# proverava da Stanza podržava samo lemu
def test_supported_tasks_is_lemma_only(stanza_service):
    assert stanza_service.supported_tasks == frozenset({"lemma"})
