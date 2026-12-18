# Testovi za skripte koje pripremaju podatke.
# SrWaC podskupovi, veštački korpus i uvoz gold standarda.

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

VERTICAL = """<doc id="1">
<p lang="sr">
<s>
Kuća\tkuća\tkuća\tNcfsn
je\tje\tbiti\tVar3s
velika\tvelika\tvelik\tAgpfsny
.\t.\t.\tZ
</s>
<s>
Deca\tdeca\tdete\tNcnpn
se\tse\tsebe\tPx--sa
igraju\tigraju\tigrati\tVmr3p
</s>
</p>
<p lang="hr">
<s>
Ovo\tovo\tovo\tPd
je\tje\tbiti\tVar3s
hrvatski\thrvatski\thrvatski\tAgpmsny
</s>
</p>
<p>
<s>
Reč\treč\treč\tNcfsn
bez\tbez\tbez\tSg
jezika\tjezika\tjezik\tNcmsg
</s>
</p>
</doc>
"""


# učitava skriptu kao modul
def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# proverava da se zadržavaju samo srpski i neoznačeni pasusi
def test_srwac_reader_keeps_serbian_and_unmarked_paragraphs_only():
    module = _load("prepare_datasets")
    sentences = list(module.iter_sentences(VERTICAL.splitlines(keepends=True), "sr"))
    assert sentences == [
        ["Kuća", "je", "velika", "."],
        ["Deca", "se", "igraju"],
        ["Reč", "bez", "jezika"],
    ]


# proverava da su oznake veličina različite i čitljive
def test_tier_labels_are_distinct_and_readable():
    module = _load("prepare_datasets")
    assert [module.tier_label(n) for n in (100_000, 1_000_000, 10_000_000)] == ["100k", "1m", "10m"]
    assert module.tier_label(3) == "3" and module.tier_label(6) == "6"
    assert module.tier_label(250_000) == "250k"


# proverava da su podskupovi početni delovi jedan drugog
def test_srwac_subsets_are_nested_first_n_token_prefixes(tmp_path):
    corpus = tmp_path / "srwac.xml"
    corpus.write_text(VERTICAL, encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "prepare_datasets.py"), str(corpus), "--out-dir", str(tmp_path), "--prefix", "mini", "--tiers", "3", "6"],
        capture_output=True, text=True, check=True,
    )
    three = (tmp_path / "mini_3.txt").read_text(encoding="utf-8").splitlines()
    six = (tmp_path / "mini_6.txt").read_text(encoding="utf-8").splitlines()

    assert three == ["Kuća je velika ."]
    assert six == ["Kuća je velika .", "Deca se igraju"]
    assert "mini_3.txt: 3 tokens" in result.stdout and "mini_6.txt: 6 tokens" in result.stdout


# proverava čitanje gzip fajlova
def test_srwac_reader_streams_gzip_files(tmp_path):
    import gzip

    module = _load("prepare_datasets")
    path = tmp_path / "corpus.xml.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(VERTICAL)
    with module.open_text(path) as handle:
        assert len(list(module.iter_sentences(handle))) == 3


# proverava da veštački korpus stiže do cilja i da je uvek isti
def test_synthetic_corpus_reaches_the_target_and_is_deterministic(tmp_path):
    module = _load("make_synthetic_corpus")
    sentences = module.load_sentences(ROOT / "data" / "sample_sr.txt")

    first = tmp_path / "a.txt"
    second = tmp_path / "b.txt"
    written = module.write_corpus(sentences, 5000, first, seed=7)
    module.write_corpus(sentences, 5000, second, seed=7)

    assert written >= 5000
    assert first.read_text(encoding="utf-8") == second.read_text(encoding="utf-8")
    assert all(line.strip() for line in first.read_text(encoding="utf-8").splitlines())


# proverava pretvaranje tsv tabele u json gold standard
def test_import_gold_converts_a_tsv_into_the_json_the_evaluator_reads(tmp_path):
    table = tmp_path / "gold.tsv"
    table.write_text(
        "word\tpos\tgold_stem\tgold_lemma\tsentence_id\n"
        "kuća\tN\tkuć\tkuća\t1\n"
        "\n"
        "je\tV\tje\tbiti\t1\n",
        encoding="utf-8",
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    env = dict(os.environ, MORPHOBENCH_DATA_DIR=str(data_dir))

    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "import_gold.py"), str(table), "--dataset", "mini"],
        env=env, capture_output=True, text=True, check=True,
    )
    payload = json.loads((data_dir / "mini.gold.json").read_text(encoding="utf-8"))
    assert payload["entries"] == [
        {"word": "kuća", "pos": "N", "gold_stem": "kuć", "gold_lemma": "kuća", "sentence_id": 1},
        {"word": "je", "pos": "V", "gold_stem": "je", "gold_lemma": "biti", "sentence_id": 1},
    ]


# proverava da se loša tabela odbija
def test_import_gold_rejects_a_malformed_table(tmp_path):
    table = tmp_path / "bad.tsv"
    table.write_text("kuća\tN\n", encoding="utf-8")
    env = dict(os.environ, MORPHOBENCH_DATA_DIR=str(tmp_path))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "import_gold.py"), str(table), "--dataset", "bad"],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode != 0


CONLLU = """# newdoc id = t
# sent_id = t-1
# text = Deca su igrala auto-put kod Beograda.
1\tDeca\tdete\tNOUN\tNcnpn\t_\t3\tnsubj\t_\t_
2\tsu\tbiti\tAUX\tVar3p\t_\t3\taux\t_\t_
3\tigrala\tigrati\tVERB\tVmp-pf\t_\t0\troot\t_\t_
4\tauto-put\tauto-put\tNOUN\tNcmsan\t_\t3\tobj\t_\t_
5\tkod\tkod\tADP\tSg\t_\t6\tcase\t_\t_
6\tBeograda\tBeograd\tPROPN\tNpmsg\t_\t3\tobl\t_\tSpaceAfter=No
7\t.\t.\tPUNCT\tZ\t_\t3\tpunct\t_\t_

# sent_id = t-2
# text = Velika kuća.
1\tVelika\tvelik\tADJ\tAgpfsny\t_\t2\tamod\t_\t_
2\tkuća\tkuća\tNOUN\tNcfsn\t_\t0\troot\t_\tSpaceAfter=No
3\t.\t.\tPUNCT\tZ\t_\t2\tpunct\t_\t_

"""


# proverava da stem glagola zadržava tematski samoglasnik
def test_derived_stems_keep_the_thematic_vowel_of_verbs():
    module = _load("import_gold")
    assert module.derive_stem("igrala", "igrati", "V") == ("igra", False)
    assert module.derive_stem("igraju", "igrati", "V") == ("igra", False)
    assert module.derive_stem("igrati", "igrati", "V") == ("igra", False)
    assert module.derive_stem("nalazila", "nalaziti", "V") == ("nalazi", False)
    assert module.derive_stem("predstave", "predstaviti", "V") == ("predstav", False)


# proverava da stem imenica i prideva gubi završni samoglasnik
def test_derived_stems_of_nouns_and_adjectives_drop_the_final_vowel_of_the_lemma():
    module = _load("import_gold")
    assert module.derive_stem("kućama", "kuća", "N") == ("kuć", False)
    assert module.derive_stem("kuća", "kuća", "N") == ("kuć", False)
    assert module.derive_stem("Beograda", "Beograd", "N") == ("beograd", False)
    assert module.derive_stem("velikog", "velik", "A") == ("velik", False)


# proverava da se uzima cela reč kada oblik i lema nemaju zajednički deo
def test_derived_stem_falls_back_to_the_whole_word_when_form_and_lemma_share_nothing():
    module = _load("import_gold")
    assert module.derive_stem("je", "biti", "V") == ("je", True)
    assert module.derive_stem("Će", "hteti", "V") == ("će", True)


# proverava da uvoz iz CoNLL-U pravi tekst i gold koji se poravnavaju
def test_import_gold_reads_conllu_and_writes_text_and_gold_that_align(tmp_path):
    source = tmp_path / "mini.conllu"
    source.write_text(CONLLU, encoding="utf-8")
    data_dir = tmp_path / "data"
    env = dict(os.environ, MORPHOBENCH_DATA_DIR=str(data_dir))

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "import_gold.py"), str(source), "--dataset", "mini_ud"],
        env=env, capture_output=True, text=True, check=True,
    )
    assert (data_dir / "mini_ud.txt").read_text(encoding="utf-8") == "Deca su igrala auto-put kod Beograda.\nVelika kuća.\n"
    entries = json.loads((data_dir / "mini_ud.gold.json").read_text(encoding="utf-8"))["entries"]
    assert [(e["word"], e["pos"], e["gold_stem"], e["gold_lemma"], e["sentence_id"]) for e in entries] == [
        ("Deca", "N", "de", "dete", 1),
        ("su", "V", "su", "biti", 1),
        ("igrala", "V", "igra", "igrati", 1),
        ("Beograda", "N", "beograd", "Beograd", 1),
        ("Velika", "A", "velik", "velik", 2),
        ("kuća", "N", "kuć", "kuća", 2),
    ]
    assert "not a single word: 1" in result.stdout


# proverava da se odbija CoNLL-U koji ne može da se oceni
def test_import_gold_refuses_conllu_it_could_not_score(tmp_path, monkeypatch):
    module = _load("import_gold")
    sentences = ["kuća je velika"]
    assert module.check_alignment(sentences, [{"word": "kuća"}, {"word": "velika"}]) == 0
    assert module.check_alignment(sentences, [{"word": "kuća"}, {"word": "nema"}, {"word": "velika"}]) == 2


NOISY_VERTICAL = """<corpus id="t" lang="sr">
<p url="http://a" lang="sr" langdistr="sr:-0.4|hr:-0.6">
<s>
Kuća\tkuća\tkuća\tNcfsn
je\tje\tbiti\tVar3s
velika\tvelika\tvelik\tAgpfsny
<g/>
,\t,\t,\tZ
ali\tali\tali\tCc
stara\tstara\tstar\tAgpfsny
<g/>
.\t.\t.\tZ
</s>
<s>
anonymous\tanonymous\tanonymous\tXf
</s>
<s>
Kuća\tkuća\tkuća\tNcfsn
je\tje\tbiti\tVar3s
velika\tvelika\tvelik\tAgpfsny
<g/>
,\t,\t,\tZ
ali\tali\tali\tCc
stara\tstara\tstar\tAgpfsny
<g/>
.\t.\t.\tZ
</s>
<s>
Ово\tово\tово\tPd
је\tје\tбити\tVar3s
кућа\tкућа\tкућа\tNcfsn
</s>
<s>
Pogledaj\tpogledaj\tpogledati\tVmm2s
http://primer.rs\thttp://primer.rs\thttp://primer.rs\tXw
sada\tsada\tsada\tRgp
</s>
<s>
Deca\tdeca\tdete\tNcnpn
se\tse\tsebe\tPx--sa
igraju\tigraju\tigrati\tVmr3p
</s>
</p>
</corpus>
"""


# proverava da se zalepljeni tokeni vezuju za prethodni
def test_render_attaches_glued_tokens_to_the_previous_one():
    module = _load("prepare_datasets")
    sentences = list(module.iter_glued_sentences(NOISY_VERTICAL.splitlines(keepends=True), "sr"))
    assert module.render(sentences[0]) == "Kuća je velika, ali stara."
    assert module.count_words(module.render(sentences[0])) == 5


# proverava da čišćenje izbacuje fragmente, duplikate, ćirilicu i adrese
def test_srwac_cleaning_drops_fragments_duplicates_cyrillic_and_urls(tmp_path):
    corpus = tmp_path / "noisy.xml"
    corpus.write_text(NOISY_VERTICAL, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "prepare_datasets.py"), str(corpus), "--out-dir", str(tmp_path), "--prefix", "clean", "--tiers", "1000"],
        capture_output=True, text=True, check=True,
    )
    assert (tmp_path / "clean_1k.txt").read_text(encoding="utf-8").splitlines() == ["Kuća je velika, ali stara.", "Deca se igraju"]
    manifest = json.loads((tmp_path / "clean_manifest.json").read_text(encoding="utf-8"))
    assert manifest["sentences_dropped"] == {"too_short": 1, "too_long": 0, "noise": 2, "duplicate": 1}
    assert manifest["files"]["clean_1k.txt"]["tokens"] == 8
    assert len(manifest["files"]["clean_1k.txt"]["sha256"]) == 64
    assert "corpus ended before reaching 1,000" in result.stdout


# proverava da se čišćenje može isključiti
def test_srwac_cleaning_can_be_switched_off(tmp_path):
    corpus = tmp_path / "noisy.xml"
    corpus.write_text(NOISY_VERTICAL, encoding="utf-8")
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "prepare_datasets.py"), str(corpus), "--out-dir", str(tmp_path), "--prefix", "raw", "--tiers", "1000",
         "--min-tokens", "1", "--keep-duplicates", "--keep-noise"],
        capture_output=True, text=True, check=True,
    )
    assert len((tmp_path / "raw_1k.txt").read_text(encoding="utf-8").splitlines()) == 6


# proverava da se čitanje sa interneta nastavlja posle prekida veze
def test_srwac_url_stream_resumes_after_a_dropped_connection(tmp_path):
    import gzip
    import http.server
    import threading

    payload = gzip.compress((VERTICAL * 40).encode("utf-8"))
    requests = []

    class Handler(http.server.BaseHTTPRequestHandler):
        # šalje deo fajla i prekida vezu, pa nastavlja kad klijent ponovo traži
        def do_GET(self):
            start = int(self.headers["Range"].split("=")[1].rstrip("-")) if self.headers.get("Range") else 0
            requests.append(start)
            body = payload[start:]
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[: len(body) // 2] if len(requests) == 1 else body)
            self.wfile.flush()
            self.close_connection = True

        # isključuje ispis zahteva u testu
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        module = _load("prepare_datasets")
        with module.open_text(f"http://127.0.0.1:{server.server_port}/corpus.xml.gz") as handle:
            text = handle.read()
    finally:
        server.shutdown()

    assert text == VERTICAL * 40
    assert len(requests) == 2 and requests[0] == 0 and requests[1] > 0


# proverava da se nepostojano a izbacuje samo kad ga oblik pokazuje
def test_a_fleeting_vowel_is_removed_from_the_lemma_only_when_the_form_shows_it():
    module = _load("import_gold")
    assert module.derive_stem("matičnim", "matičan", "A") == ("matičn", False)
    assert module.derive_stem("dobra", "dobar", "A") == ("dobr", False)
    assert module.derive_stem("završetka", "završetak", "N") == ("završetk", False)
    assert module.derive_stem("matičan", "matičan", "A") == ("matičan", False)
    assert module.derive_stem("govora", "govor", "N") == ("govor", False)


# proverava da glagoli sa lemom na -ći nemaju gold stem
def test_verbs_with_a_lemma_in_ci_have_no_gold_stem():
    module = _load("import_gold")
    assert module.derive_stem("rekao", "reći", "V") == (None, False)
    assert module.derive_stem("postigli", "postići", "V") == (None, False)


# proverava da unosi bez stema ne ulaze u ocenu stemova
def test_gold_entries_without_a_stem_are_not_scored_for_stems():
    from evaluation.accuracy import GoldAligner, GoldEntry
    from services.base import ProcessedToken

    gold = [GoldEntry("igrala", "V", "igra", "igrati"), GoldEntry("rekao", "V", None, "reći"), GoldEntry("kuća", "N", "kuć", "kuća")]
    aligner = GoldAligner(gold)
    scored = aligner.feed([ProcessedToken("igrala", stem="igra"), ProcessedToken("rekao", stem="reka"), ProcessedToken("kuća", stem="kuć")])

    assert [s.is_correct_stem for s in scored] == [1, None, 1]
    assert aligner.matched_count == 2
    assert aligner.totals_by_pos() == {"V": 1, "N": 1}
    assert aligner.accuracy() == {"overall": 100.0, "by_pos": {"V": 100.0, "N": 100.0}}


# proverava da jedna reč koja fali ne zaustavlja ostale
def test_one_word_missing_from_a_sentence_text_does_not_stall_the_rest():
    module = _load("import_gold")
    entries = [{"word": "rođen"}, {"word": "u"}, {"word": "Nišu"}]
    kept = module.keep_reachable("Kevin je rođen1968 u Nišu.", entries)
    assert [e["word"] for e in kept] == ["u", "Nišu"]
    assert module.keep_reachable("Kevin je rođen u Nišu.", entries) == entries


# proverava da sažetak koristi samo završena merenja bez opterećenja
def test_repeat_measurement_summary_uses_only_clean_completed_runs():
    module = _load("repeat_measurements")

    # pravi zapis jednog merenja
    def run(model, tps, **extra):
        base = {"model": model, "dataset": "srwac_100k", "status": "completed", "tokens_per_second": tps, "duration_seconds": 100_000 / tps, "cpu_avg_percent": 20.0}
        return base | extra

    records = [
        run("pystemmer", 400.0), run("pystemmer", 500.0), run("pystemmer", 600.0),
        run("pystemmer", 50.0, busy=True),
        run("pystemmer", 999.0, status="failed"),
        run("classla", 2000.0),
    ]
    summary = module.summarise(records)

    fast = summary["pystemmer/srwac_100k"]
    assert fast["n"] == 3
    assert (fast["min_tokens_per_second"], fast["median_tokens_per_second"], fast["max_tokens_per_second"]) == (400.0, 500.0, 600.0)
    assert round(fast["cv_percent"], 1) == 16.3
    assert summary["classla/srwac_100k"]["cv_percent"] == 0.0
    assert set(summary) == {"pystemmer/srwac_100k", "classla/srwac_100k"}
