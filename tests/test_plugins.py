# Testovi za dodatne modele.
# Nalaženje fajlova, provera ugovora i ispravnost šablona.

import importlib.util
from pathlib import Path

import pytest

from services import registry
from services.base import Analysis, BaseNLPService, LemmatizerPlugin, ProcessedToken, StemmerPlugin
from services.contract import SAMPLE_TEXT, check_service

PLUGINS = Path(__file__).resolve().parent.parent / "services" / "plugins"

GOOD_STEMMER = '''
from services.base import StemmerPlugin

class Cut2(StemmerPlugin):
    name = "cut2"
    version = "1.0"
    label = "Cut two"
    def stem_word(self, word):
        return word.lower()[:-2] or word.lower()
'''

GOOD_LEMMATIZER = '''
from services.base import Analysis, LemmatizerPlugin

class Lower(LemmatizerPlugin):
    name = "lower_lemma"
    version = "1.0"
    def analyze(self, text):
        return [[Analysis(word=w, lemma=w.lower()) for w in text.replace(".", " . ").replace(",", " , ").split()]]
'''

CHANGES_WORD = '''
from services.base import StemmerPlugin, ProcessedToken

class Shouty(StemmerPlugin):
    name = "shouty"
    version = "1.0"
    def stem_word(self, word):
        return word.lower()
    def process_batch(self, words):
        return [ProcessedToken(word=w.upper(), stem=w.lower()) for w in words]
    def process_text(self, text):
        return self.process_batch(text.split())
'''

BROKEN_LOAD = '''
from services.base import StemmerPlugin

class Broken(StemmerPlugin):
    name = "broken_load"
    version = "1.0"
    def load(self):
        raise RuntimeError("model file missing")
    def stem_word(self, word):
        return word
'''

NOT_A_MODEL = "VALUE = 1\n"


# čuva spisak grešaka registra između testova
@pytest.fixture(autouse=True)
def _keep_registry_failures():
    saved = dict(registry._failures)
    yield
    registry._failures.clear()
    registry._failures.update(saved)


# pravi spisak modela iz zadatog foldera
def build(tmp_path, **files):
    for filename, source in files.items():
        (tmp_path / f"{filename}.py").write_text(source, encoding="utf-8")
    return registry._build_registry(builtin={}, plugin_dirs=[tmp_path], only=[])


# proverava da se dodatni model nađe, učita i koristi
def test_a_plugin_file_is_found_loaded_and_usable(tmp_path):
    services = build(tmp_path, cut2=GOOD_STEMMER, lower_lemma=GOOD_LEMMATIZER)

    assert set(services) == {"cut2", "lower_lemma"}
    tokens = services["cut2"].process_text("Kuća je bila velika")
    assert [t.word for t in tokens] == ["Kuća", "je", "bila", "velika"]
    assert all(t.stem for t in tokens)
    lem = services["lower_lemma"].process_text("Kuća je bila.")
    assert [(t.word, t.lemma, t.sentence_id) for t in lem][:2] == [("Kuća", "kuća", 0), ("je", "je", 0)]
    assert services["cut2"].supported_tasks == {"stem"} and services["lower_lemma"].supported_tasks == {"lemma"}
    assert services["cut2"].load_seconds is not None and services["cut2"].load_memory_mb is not None


# proverava da se fajlovi koji počinju sa _ ignorišu
def test_files_starting_with_underscore_are_ignored(tmp_path):
    services = build(tmp_path, _draft=GOOD_STEMMER)
    assert services == {}


# proverava da pokvaren model ne zaustavlja ostale
def test_a_broken_plugin_is_left_out_with_a_reason_and_does_not_stop_the_others(tmp_path):
    services = build(tmp_path, cut2=GOOD_STEMMER, broken=BROKEN_LOAD, notmodel=NOT_A_MODEL, shouty=CHANGES_WORD)

    assert set(services) == {"cut2"}
    reasons = registry._failures
    assert "model file missing" in reasons["broken_load"]
    assert "no BaseNLPService subclass" in reasons["plugin:notmodel.py"]
    assert reasons["shouty"].startswith("contract:")


# proverava da dodatni model ne može da uzme ime ugrađenog
def test_a_plugin_cannot_take_a_built_in_name(tmp_path):
    (tmp_path / "evil.py").write_text(GOOD_STEMMER.replace('"cut2"', '"pystemmer"'), encoding="utf-8")
    services = registry._build_registry(builtin={"pystemmer": ("services.stemmer_pystemmer", "PyStemmerService")}, plugin_dirs=[tmp_path], only=[])

    assert set(services) == {"pystemmer"}
    assert "already taken" in registry._failures["plugin:evil.py"]


# proverava da biblioteka koja fali ruši samo jedan model
def test_a_missing_library_drops_one_built_in_model_not_the_whole_registry(tmp_path):
    services = registry._build_registry(
        builtin={"ghost": ("no_such_module_anywhere", "Ghost"), "pystemmer": ("services.stemmer_pystemmer", "PyStemmerService")},
        plugin_dirs=[tmp_path],
        only=[],
    )
    assert set(services) == {"pystemmer"}
    assert "ghost" in registry._failures


# proverava da se učitavaju samo traženi modeli
def test_only_the_named_models_are_loaded(tmp_path):
    services = registry._build_registry(
        builtin={"pystemmer": ("services.stemmer_pystemmer", "PyStemmerService"), "milosevic": ("services.stemmer_milosevic", "MiloševićStemmerService")},
        plugin_dirs=[tmp_path],
        only=["milosevic"],
    )
    assert set(services) == {"milosevic"}


class _Bad(BaseNLPService):
    name = "bad_one"
    version = "1.0"

    # pamti kako se pravi pokvaren model
    def __init__(self, make):
        super().__init__()
        self._make = make

    # učitavanje lažnog modela
    def load_model(self):
        self.is_loaded = True

    # vraća rezultat pokvarenog modela
    def process_token(self, word):
        return self._make(word)


# učitava model i vraća ga
def _loaded(service):
    service.load_model()
    return service


# proverava da svi ugrađeni stemeri ispunjavaju ugovor
def test_contract_passes_for_every_built_in_stemmer():
    from services.stemmer_ljubesic import LjubešićPandžićStemmerService
    from services.stemmer_milosevic import MiloševićStemmerService
    from services.stemmer_pystemmer import PyStemmerService

    for cls in (PyStemmerService, MiloševićStemmerService, LjubešićPandžićStemmerService):
        assert check_service(_loaded(cls())) == [], cls.__name__


# proverava da ugovor hvata prazan stem
def test_contract_catches_an_empty_stem():
    problems = check_service(_loaded(_Bad(lambda w: ProcessedToken(word=w, stem=""))))
    assert any("stem must be a non-empty str" in p for p in problems)


# proverava da ugovor hvata promenjen oblik reči
def test_contract_catches_a_changed_surface_form():
    problems = check_service(_loaded(_Bad(lambda w: ProcessedToken(word=w.upper(), stem=w))))
    assert any("surface form" in p for p in problems)


# proverava da ugovor hvata loše ime i verziju koja fali
def test_contract_catches_a_wrong_name_and_missing_version():
    class Nameless(_Bad):
        name = "Bad Name!"
        version = "0.0"

    problems = check_service(_loaded(Nameless(lambda w: ProcessedToken(word=w, stem=w))))
    assert any("name" in p for p in problems) and any("version" in p for p in problems)


# proverava da ugovor hvata model koji ne daje uvek isti izlaz
def test_contract_catches_nondeterminism():
    counter = {"n": 0}

    # vraća različit rezultat pri svakom pozivu
    def flaky(word):
        counter["n"] += 1
        return ProcessedToken(word=word, stem=f"{word}{counter['n']}")

    assert any("deterministic" in p for p in check_service(_loaded(_Bad(flaky))))


# proverava da ugovor hvata zadatak bez odgovarajućeg polja
def test_contract_catches_a_task_without_its_field():
    class WantsLemma(_Bad):
        supported_tasks = frozenset({"lemma"})

    problems = check_service(_loaded(WantsLemma(lambda w: ProcessedToken(word=w, stem=w))))
    assert any("lemma must be a non-empty str" in p for p in problems)


# učitava fajl šablona
def _load_template(filename):
    spec = importlib.util.spec_from_file_location(f"template_{filename}", PLUGINS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# proverava da šabloni rade bez izmena
@pytest.mark.parametrize("filename,cls", [("_template_stemmer.py", "TemplateStemmer"), ("_template_lemmatizer.py", "TemplateLemmatizer")])
def test_the_shipped_templates_work_as_they_are(filename, cls):
    service = _loaded(getattr(_load_template(filename), cls)())
    assert check_service(service) == []
    assert service.display_color().startswith("#") and service.display_label()


# proverava da stemer i lematizator imaju isti ulaz i izlaz
def test_standard_input_and_output_are_the_same_for_a_stemmer_and_a_lemmatizer():
    stemmer = _loaded(_load_template("_template_stemmer.py").TemplateStemmer())
    lemmatizer = _loaded(_load_template("_template_lemmatizer.py").TemplateLemmatizer())
    for service in (stemmer, lemmatizer):
        tokens = service.process_text(SAMPLE_TEXT)
        assert tokens and all(isinstance(t, ProcessedToken) for t in tokens)
        assert all(isinstance(t.word, str) for t in tokens)
    assert all(t.stem and t.lemma is None for t in stemmer.process_text(SAMPLE_TEXT))
    assert all(t.lemma and t.stem is None for t in lemmatizer.process_text(SAMPLE_TEXT))


# proverava da stemer meri vreme i čuva dužinu liste
def test_stemmer_plugin_times_a_batch_and_keeps_its_length():
    class Upper(StemmerPlugin):
        name = "upper"
        version = "1"

        # vraća reč velikim slovima
        def stem_word(self, word):
            return word.lower()

    service = _loaded(Upper())
    out = service.process_batch(["Kuća", "KUĆE"])
    assert [t.stem for t in out] == ["kuća", "kuće"] and all(t.processing_time_ms >= 0 for t in out)


# proverava da lematizator prima običnu listu kao jednu rečenicu
def test_lemmatizer_plugin_accepts_a_flat_list_as_one_sentence():
    class Flat(LemmatizerPlugin):
        name = "flat"
        version = "1"

        # vraća običnu listu analiza
        def analyze(self, text):
            return [Analysis(word=w, lemma=w) for w in text.split()]

    tokens = _loaded(Flat()).process_text("a b c")
    assert [(t.word, t.sentence_id) for t in tokens] == [("a", 0), ("b", 0), ("c", 0)]


# proverava da API vraća ime, boju i brzinu svakog modela
def test_api_reports_label_colour_and_speed_class_of_every_model():
    from fastapi.testclient import TestClient

    from main import app

    body = TestClient(app).get("/api/models/details").json()
    by_name = {m["name"]: m for m in body}
    assert by_name["pystemmer"]["label"] == "PyStemmer (Snowball)"
    assert by_name["pystemmer"]["color"] == "#c4ffe6"
    assert by_name["pystemmer"]["speed_class"] == "fast"
    models = TestClient(app).get("/api/models").json()
    assert "failed" in models and "pystemmer" in models["models"]
