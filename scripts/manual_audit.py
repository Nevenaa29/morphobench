# Skripta pravi tabele za ručnu proveru i računa rezultate.
# Jedna tabela je za izvedene stemove, a druga za leme.

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORD = re.compile(r"\w+", re.UNICODE)
STEM_COLUMNS = ["id", "word", "pos", "lemma", "derived_stem", "sentence", "manual_stem"]
LEMMA_COLUMNS = ["id", "word", "classla_lemma", "stanza_lemma", "sentence", "manual_lemma"]
STEM_QUOTA = {"N": 100, "V": 100, "A": 50, "P": 50}
SHORTHAND = {"1": "classla", "2": "stanza", "12": "both", "21": "both"}


# upisuje tabelu za ručnu proveru u fajl
def write_sheet(path: Path, columns: List[str], rows: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


# čita popunjenu tabelu iz fajla
def read_sheet(path: Path) -> List[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


# računa 95% interval za procenat tačnih
def bootstrap_interval(verdicts: List[int], resamples: int = 2000, seed: int = 1) -> Tuple[float, float]:
    rng = random.Random(seed)
    n = len(verdicts)
    means = sorted(100.0 * sum(verdicts[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples))
    return means[int(0.025 * resamples)], means[int(0.975 * resamples) - 1]


# bira slučajan uzorak stemova po vrsti reči
def sample_stems(entries: List[dict], sentences: List[str], quota: Dict[str, int], seed: int) -> List[dict]:
    rng = random.Random(seed)
    rows = []
    for pos, count in quota.items():
        pool = [e for e in entries if e["pos"] == pos]
        for entry in rng.sample(pool, min(count, len(pool))):
            sentence = sentences[entry["sentence_id"] - 1] if entry.get("sentence_id") else ""
            rows.append({"word": entry["word"], "pos": pos, "lemma": entry["gold_lemma"] or "", "derived_stem": entry["gold_stem"] or "", "sentence": sentence})
    rng.shuffle(rows)
    for i, row in enumerate(rows, start=1):
        row["id"] = i
        row["manual_stem"] = ""
    return rows


# poredi izvedene stemove sa ručnim i računa tačnost stemera
def score_stems(rows: List[dict], stemmers: Optional[Dict[str, callable]] = None) -> dict:
    done = [r for r in rows if (r.get("manual_stem") or "").strip()]
    by_pos: Dict[str, List[int]] = defaultdict(list)
    disagreements = []
    for row in done:
        manual, derived = row["manual_stem"].strip().lower(), (row["derived_stem"] or "").strip().lower()
        agree = int(manual == derived)
        by_pos[row["pos"]].append(agree)
        if not agree:
            disagreements.append((row["word"], row["lemma"], derived or "(none)", manual))
    every = [v for verdicts in by_pos.values() for v in verdicts]
    report = {
        "annotated": len(done),
        "agreement": 100.0 * sum(every) / len(every) if every else None,
        "agreement_by_pos": {pos: (100.0 * sum(v) / len(v), len(v)) for pos, v in sorted(by_pos.items())},
        "disagreements": disagreements,
        "stemmers": {},
    }
    for name, stem in (stemmers or {}).items():
        with_derived = [(stem(r["word"]) == (r["derived_stem"] or "").strip().lower()) for r in done if (r["derived_stem"] or "").strip()]
        with_manual = [(stem(r["word"]) == r["manual_stem"].strip().lower()) for r in done]
        report["stemmers"][name] = {
            "derived": 100.0 * sum(with_derived) / len(with_derived) if with_derived else None,
            "manual": 100.0 * sum(with_manual) / len(with_manual) if with_manual else None,
        }
    return report


# bira slučajne rečenice za proveru lema
def sample_sentences(path: Path, count: int, seed: int, min_words: int = 6, max_words: int = 30) -> List[str]:
    rng = random.Random(seed)
    with open(path, encoding="utf-8") as f:
        lines = [line.strip() for line in f]
    usable = [l for l in lines if min_words <= len(WORD.findall(l)) <= max_words]
    return rng.sample(usable, min(count, len(usable)))


# pravi redove sa lemama oba modela za svaku reč
def lemma_rows(sentences: List[str], models: Dict[str, object], max_rows: int) -> List[dict]:
    per_model = {name: [t for t in (model.process_text(s) for s in sentences)] for name, model in models.items()}
    rows = []
    for i, sentence in enumerate(sentences):
        classla, stanza = per_model["classla"][i], per_model["stanza"][i]
        stanza_by_text = defaultdict(list)
        for token in stanza:
            stanza_by_text[token.word.lower()].append(token)
        seen = Counter()
        for token in classla:
            word = token.word
            if len(word) < 3 or not word.isalpha():
                continue
            candidates = stanza_by_text.get(word.lower(), [])
            index = seen[word.lower()]
            seen[word.lower()] += 1
            if index >= len(candidates):
                continue
            rows.append({"word": word, "classla_lemma": token.lemma, "stanza_lemma": candidates[index].lemma, "sentence": sentence, "manual_lemma": ""})
    rows = rows[:max_rows]
    for i, row in enumerate(rows, start=1):
        row["id"] = i
    return rows


# računa slaganje lema sa ručnom ocenom
def score_lemmas(rows: List[dict]) -> dict:
    verdicts = {"classla": [], "stanza": []}
    agree = []
    for row in rows:
        answer = (row.get("manual_lemma") or "").strip()
        if not answer:
            continue
        classla, stanza = row["classla_lemma"].strip().lower(), row["stanza_lemma"].strip().lower()
        if answer in SHORTHAND:
            who = SHORTHAND[answer]
            classla_ok, stanza_ok = who in ("classla", "both"), who in ("stanza", "both")
        else:
            classla_ok, stanza_ok = classla == answer.lower(), stanza == answer.lower()
        verdicts["classla"].append(int(classla_ok))
        verdicts["stanza"].append(int(stanza_ok))
        agree.append(int(classla == stanza))
    report = {"annotated": len(agree), "models_agree": 100.0 * sum(agree) / len(agree) if agree else None}
    for name, values in verdicts.items():
        if values:
            report[name] = {"accuracy": 100.0 * sum(values) / len(values), "interval": bootstrap_interval(values)}
    return report


# pravi tabelu sa uzorkom stemova
def cmd_stems(args) -> None:
    from config import settings

    gold = json.loads((settings.DATA_DIR / f"{args.dataset}.gold.json").read_text(encoding="utf-8"))["entries"]
    sentences = (settings.DATA_DIR / f"{args.dataset}.txt").read_text(encoding="utf-8").splitlines()
    rows = sample_stems(gold, sentences, STEM_QUOTA, args.seed)
    write_sheet(args.out, STEM_COLUMNS, rows)
    print(f"{args.out}: {len(rows)} rows ({dict(Counter(r['pos'] for r in rows))}). Fill in manual_stem, then run stems-score.")


# računa rezultat ručne provere stemova
def cmd_stems_score(args) -> None:
    from services.stemmer_ljubesic import LjubešićPandžićStemmerService
    from services.stemmer_milosevic import MiloševićStemmerService
    from services.stemmer_pystemmer import PyStemmerService

    stemmers = {}
    for service in (PyStemmerService(), MiloševićStemmerService(), LjubešićPandžićStemmerService()):
        service.load_model()
        stemmers[service.name] = (lambda s: (lambda w: s.process_token(w).stem))(service)
    report = score_stems(read_sheet(args.sheet), stemmers)
    if not report["annotated"]:
        raise SystemExit("no row has a manual_stem yet")
    print(f"{report['annotated']} words annotated; the derived gold stem agrees with yours for {report['agreement']:.1f}%")
    for pos, (value, n) in report["agreement_by_pos"].items():
        print(f"    {pos}: {value:5.1f}%  ({n} words)")
    print("stemmer accuracy on these words, derived stems vs your stems:")
    for name, value in report["stemmers"].items():
        print(f"    {name:17s} {value['derived']:5.1f}%  ->  {value['manual']:5.1f}%")
    print(f"disagreements (word, lemma, derived, yours), first {min(30, len(report['disagreements']))}:")
    for item in report["disagreements"][:30]:
        print("   ", item)


# pravi tabelu sa lemama za proveru
def cmd_lemmas(args) -> None:
    from config import settings
    from services.lemmatizer_classla import ClasslaService
    from services.lemmatizer_stanza import StanzaService

    sentences = sample_sentences(settings.DATA_DIR / f"{args.dataset}.txt", args.sentences, args.seed)
    models = {"classla": ClasslaService(), "stanza": StanzaService()}
    for model in models.values():
        model.load_model()
    rows = lemma_rows(sentences, models, args.max_rows)
    write_sheet(args.out, LEMMA_COLUMNS, rows)
    differ = sum(1 for r in rows if r["classla_lemma"].lower() != r["stanza_lemma"].lower())
    print(f"{args.out}: {len(rows)} words from {len(sentences)} sentences of {args.dataset}; the two models differ on {differ}. Fill in manual_lemma (1 / 2 / 12 / the lemma), then run lemmas-score.")


# računa rezultat ručne provere lema
def cmd_lemmas_score(args) -> None:
    report = score_lemmas(read_sheet(args.sheet))
    if not report["annotated"]:
        raise SystemExit("no row has a manual_lemma yet")
    print(f"{report['annotated']} words annotated; CLASSLA and Stanza give the same lemma for {report['models_agree']:.1f}%")
    for name in ("classla", "stanza"):
        r = report[name]
        print(f"    {name:8s} {r['accuracy']:5.1f}%   95% interval {r['interval'][0]:.1f}-{r['interval'][1]:.1f}")


# čita komandu iz komandne linije i izvršava je
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta pravi tabele za ručnu proveru i računa rezultate. Jedna tabela je za izvedene stemove, a druga za leme.", formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("stems", help="write the stem sheet")
    p.add_argument("--dataset", default="ud_sr_set_test")
    p.add_argument("--out", type=Path, default=ROOT / "data" / "audit" / "stem_sample.tsv")
    p.add_argument("--seed", type=int, default=7)
    p.set_defaults(run=cmd_stems)

    p = sub.add_parser("stems-score", help="score a filled stem sheet")
    p.add_argument("sheet", type=Path)
    p.set_defaults(run=cmd_stems_score)

    p = sub.add_parser("lemmas", help="write the out-of-domain lemma sheet")
    p.add_argument("--dataset", default="srwac_100k")
    p.add_argument("--sentences", type=int, default=40)
    p.add_argument("--max-rows", type=int, default=300)
    p.add_argument("--out", type=Path, default=ROOT / "data" / "audit" / "lemma_sample.tsv")
    p.add_argument("--seed", type=int, default=7)
    p.set_defaults(run=cmd_lemmas)

    p = sub.add_parser("lemmas-score", help="score a filled lemma sheet")
    p.add_argument("sheet", type=Path)
    p.set_defaults(run=cmd_lemmas_score)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
