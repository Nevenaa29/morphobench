# Testovi za skriptu za ručnu proveru.
# Proveravaju pravljenje uzorka i računanje rezultata.

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# učitava skriptu manual_audit kao modul
def _module():
    spec = importlib.util.spec_from_file_location("manual_audit", ROOT / "scripts" / "manual_audit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ENTRIES = [
    {"word": f"{pos.lower()}{i}", "pos": pos, "gold_stem": f"s{i}", "gold_lemma": f"l{i}", "sentence_id": 1 + i % 2}
    for pos in "NVAP" for i in range(30)
]
SENTENCES = ["prva rečenica", "druga rečenica"]


# proverava da je uzorak stemova ravnomeran, ponovljiv i ima rečenicu
def test_stem_sample_is_stratified_reproducible_and_carries_the_sentence():
    module = _module()
    quota = {"N": 10, "V": 8, "A": 5, "P": 3}
    rows = module.sample_stems(ENTRIES, SENTENCES, quota, seed=3)
    assert [sum(1 for r in rows if r["pos"] == p) for p in "NVAP"] == [10, 8, 5, 3]
    assert rows == module.sample_stems(ENTRIES, SENTENCES, quota, seed=3)
    assert [r["id"] for r in rows] == list(range(1, 27))
    assert all(r["manual_stem"] == "" for r in rows)
    assert all(r["sentence"] in SENTENCES for r in rows)
    assert len({r["pos"] for r in rows[:6]}) > 1


# proverava upisivanje i čitanje tabele (i Excel BOM)
def test_sheet_round_trip_and_excel_bom(tmp_path):
    module = _module()
    path = tmp_path / "sheet.tsv"
    rows = module.sample_stems(ENTRIES, SENTENCES, {"N": 2}, seed=1)
    module.write_sheet(path, module.STEM_COLUMNS, rows)
    assert [r["word"] for r in module.read_sheet(path)] == [r["word"] for r in rows]
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert module.read_sheet(path)[0]["id"] == "1"


# proverava računanje slaganja stemova i tačnosti stemera
def test_stem_scoring_reports_agreement_and_recomputes_stemmer_accuracy():
    module = _module()
    rows = [
        {"word": "matičnim", "pos": "A", "lemma": "matičan", "derived_stem": "matič", "manual_stem": "matičn"},
        {"word": "igrala", "pos": "V", "lemma": "igrati", "derived_stem": "igra", "manual_stem": "igra"},
        {"word": "kuće", "pos": "N", "lemma": "kuća", "derived_stem": "kuć", "manual_stem": "kuć"},
        {"word": "skipped", "pos": "N", "lemma": "x", "derived_stem": "x", "manual_stem": ""},
    ]
    stems = {"maticni": lambda w: {"matičnim": "matičn", "igrala": "igra", "kuće": "kuće"}[w]}
    report = module.score_stems(rows, stems)
    assert report["annotated"] == 3
    assert report["agreement"] == 200 / 3
    assert report["agreement_by_pos"]["A"] == (0.0, 1)
    assert report["disagreements"] == [("matičnim", "matičan", "matič", "matičn")]
    assert report["stemmers"]["maticni"] == {"derived": 100 / 3, "manual": 200 / 3}


# proverava da se razumeju skraćenice i ručno upisane leme
def test_lemma_scoring_understands_the_shorthand_and_typed_lemmas():
    module = _module()
    rows = [
        {"word": "a", "classla_lemma": "kuća", "stanza_lemma": "kuća", "manual_lemma": "12"},
        {"word": "b", "classla_lemma": "raditi", "stanza_lemma": "radi", "manual_lemma": "1"},
        {"word": "c", "classla_lemma": "sto", "stanza_lemma": "stol", "manual_lemma": "2"},
        {"word": "d", "classla_lemma": "x", "stanza_lemma": "y", "manual_lemma": "z"},
        {"word": "e", "classla_lemma": "Grad", "stanza_lemma": "grad", "manual_lemma": "grad"},
        {"word": "f", "classla_lemma": "p", "stanza_lemma": "q", "manual_lemma": ""},
    ]
    report = module.score_lemmas(rows)
    assert report["annotated"] == 5
    assert report["classla"]["accuracy"] == 60.0
    assert report["stanza"]["accuracy"] == 60.0
    assert report["models_agree"] == 40.0
    low, high = report["classla"]["interval"]
    assert 0 <= low <= 60 <= high <= 100


# proverava da se leme dva modela spajaju reč po reč
def test_lemma_rows_pair_the_two_models_word_by_word():
    module = _module()
    from services.base import ProcessedToken

    class Fake:
        # pamti lemu koju lažni model vraća
        def __init__(self, lemma):
            self.lemma = lemma

        # vraća istu lemu za svaku reč
        def process_text(self, text):
            return [ProcessedToken(w, lemma=self.lemma(w)) for w in text.replace(".", "").split()]

    models = {"classla": Fake(lambda w: w.lower() + "_c"), "stanza": Fake(lambda w: w.lower() + "_s")}
    rows = module.lemma_rows(["Kuća je velika."], models, max_rows=10)
    assert [(r["word"], r["classla_lemma"], r["stanza_lemma"]) for r in rows] == [("Kuća", "kuća_c", "kuća_s"), ("velika", "velika_c", "velika_s")]
