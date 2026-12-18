# Testovi za tri stemera.
# Proveravaju očekivane stemove i ponašanje na posebnim slučajevima.

import pytest

from services.stemmer_ljubesic import LjubešićPandžićStemmerService
from services.stemmer_milosevic import MiloševićStemmerService
from services.stemmer_pystemmer import PyStemmerService


# pravi učitan PyStemmer
@pytest.fixture(scope="module")
def pystemmer():
    service = PyStemmerService()
    service.load_model()
    return service


# pravi učitan Miloševićev stemer
@pytest.fixture(scope="module")
def milosevic():
    service = MiloševićStemmerService()
    service.load_model()
    return service


# pravi učitan Ljubešić–Pandžić stemer
@pytest.fixture(scope="module")
def ljubesic():
    service = LjubešićPandžićStemmerService()
    service.load_model()
    return service


KUĆA_FORMS = ["kućama", "kuća", "kuće", "kući", "kućom"]


# proverava da PyStemmer svodi oblike reči kuća na isti stem
def test_pystemmer_collapses_kuca_paradigm(pystemmer):
    stems = {pystemmer.process_token(w).stem for w in KUĆA_FORMS}
    assert stems == {"kuć"}


# proverava da Milošević svodi oblike reči kuća na isti stem
def test_milosevic_collapses_kuca_paradigm(milosevic):
    stems = {milosevic.process_token(w).stem for w in KUĆA_FORMS}
    assert stems == {"kuć"}


# proverava da Ljubešić–Pandžić svodi oblike reči kuća na isti stem
def test_ljubesic_collapses_kuca_paradigm(ljubesic):
    stems = {ljubesic.process_token(w).stem for w in KUĆA_FORMS}
    assert stems == {"kuć"}


# proverava da obrada liste daje isto kao obrada reč po reč
def test_pystemmer_batch_matches_per_token(pystemmer):
    batch = pystemmer.process_batch(KUĆA_FORMS)
    per_token = [pystemmer.process_token(w) for w in KUĆA_FORMS]
    assert [t.stem for t in batch] == [t.stem for t in per_token]


# proverava da kratak nepravilan glagol ostaje ispravan
def test_milosevic_short_irregular_verb_survives_rule_overwrite(milosevic):
    assert milosevic.process_token("sam").stem == "jesam"
    assert milosevic.process_token("je").stem == "jesam"


# proverava da se stop reči ne stemuju
def test_ljubesic_stop_words_are_left_unstemmed(ljubesic):
    assert ljubesic.process_token("sam").stem == "sam"
    assert ljubesic.process_token("je").stem == "je"


# proverava da veliko i malo slovo ne menjaju stem
def test_all_stemmers_are_case_insensitive(pystemmer, milosevic, ljubesic):
    for service in (pystemmer, milosevic, ljubesic):
        lower = service.process_token("kuća").stem
        upper = service.process_token("KUĆA").stem
        assert lower == upper


# proverava da ćirilica i latinica daju isti stem
def test_pystemmer_accepts_cyrillic_and_latin_input_alike(pystemmer):
    assert pystemmer.process_token("кућама").stem == pystemmer.process_token("kućama").stem == "kuć"


# proverava da se ijekavski oblici svode na ekavske
def test_pystemmer_turns_ijekavian_forms_into_ekavian_ones(pystemmer):
    assert pystemmer.process_token("mlijeko").stem == pystemmer.process_token("mleko").stem == "mlek"
    assert pystemmer.process_token("ljepota").stem == pystemmer.process_token("lepota").stem == "lepot"


# proverava da se glagoli seku na glagolskoj osnovi
def test_pystemmer_stops_verbs_at_the_verbal_stem(pystemmer):
    assert pystemmer.process_token("igrala").stem == pystemmer.process_token("igrati").stem == "igra"


# proverava da se prijavljuje prava verzija biblioteke
def test_pystemmer_reports_a_real_library_version(pystemmer):
    assert pystemmer.version != "unknown"
    assert pystemmer.version[0].isdigit()
