# Skripta pravi gold standard iz CoNLL-U ili TSV fajla.
# Rezultat je data/<dataset>.gold.json, a za CoNLL-U i tekst dataseta.

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORD = re.compile(r"\w+", re.UNICODE)
VOWELS = "aeiou"
INFINITIVE_ENDINGS = ("ti", "ći")

UPOS_TO_POS = {"NOUN": "N", "PROPN": "N", "VERB": "V", "AUX": "V", "ADJ": "A", "PRON": "P", "DET": "P"}


# vraća zajednički početak dve reči
def common_prefix(a: str, b: str) -> str:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return a[:n]


# izbacuje nepostojano a iz leme kada ga oblik pokazuje
def without_fleeting_vowel(form: str, lemma: str) -> str:
    if len(lemma) >= 4 and lemma[-2] in VOWELS and lemma[-1] not in VOWELS:
        reduced = lemma[:-2] + lemma[-1]
        if form.startswith(reduced) and not form.startswith(lemma):
            return reduced
    return lemma


# izvodi gold stem iz leme
def derive_stem(form: str, lemma: str, pos: str) -> Tuple[Optional[str], bool]:
    form, lemma = form.lower(), lemma.lower()
    if pos == "V" and lemma.endswith("ći"):
        return None, False
    lemma = without_fleeting_vowel(form, lemma)
    stem = common_prefix(form, lemma)
    if stem == lemma:
        if pos == "V":
            for ending in INFINITIVE_ENDINGS:
                if lemma.endswith(ending) and len(lemma) > len(ending):
                    stem = lemma[: -len(ending)]
                    break
        elif len(lemma) > 1 and lemma[-1] in VOWELS:
            stem = lemma[:-1]
    if len(stem) < 2:
        return form, True
    return stem, False


# čita gold standard iz tsv tabele
def read_tsv(path: Path) -> list:
    entries = []
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            line = line.rstrip("\n")
            if not line.strip() or line.lower().startswith("word\t"):
                continue
            cells = line.split("\t")
            if len(cells) < 4:
                raise SystemExit(f"{path}:{number}: expected at least 4 tab-separated columns, got {len(cells)}")
            entry = {"word": cells[0], "pos": cells[1], "gold_stem": cells[2] or None, "gold_lemma": cells[3] or None}
            if len(cells) > 4 and cells[4].strip().isdigit():
                entry["sentence_id"] = int(cells[4])
            entries.append(entry)
    return entries


# čita rečenice i unose iz conllu fajlova
def read_conllu(paths: List[Path]) -> Tuple[List[str], List[dict], Dict[str, int]]:
    sentences: List[str] = []
    entries: List[dict] = []
    stats = {"tokens": 0, "fallback_stem": 0, "no_stem": 0, "dropped_not_a_word": 0, "dropped_not_in_text": 0}
    for path in paths:
        text: Optional[str] = None
        rows: List[List[str]] = []

        def close_sentence():
            nonlocal text, rows
            if rows:
                sentence = text if text else _text_from_rows(rows)
                sentences.append(sentence)
                sentence_id = len(sentences)
                stats["tokens"] += len(rows)
                sentence_entries: List[dict] = []
                for row in rows:
                    pos = UPOS_TO_POS.get(row[3])
                    if pos is None:
                        continue
                    word, lemma = row[1], row[2]
                    if len(WORD.findall(word)) != 1 or WORD.fullmatch(word) is None:
                        stats["dropped_not_a_word"] += 1
                        continue
                    stem, fallback = derive_stem(word, lemma, pos)
                    stats["fallback_stem"] += fallback
                    stats["no_stem"] += stem is None
                    sentence_entries.append(
                        {"word": word, "pos": pos, "gold_stem": stem, "gold_lemma": lemma, "sentence_id": sentence_id}
                    )
                kept = keep_reachable(sentence, sentence_entries)
                stats["dropped_not_in_text"] += len(sentence_entries) - len(kept)
                entries.extend(kept)
            text, rows = None, []

        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if line.startswith("# text = "):
                    text = line[len("# text = "):].strip()
                elif line.startswith("#"):
                    continue
                elif not line.strip():
                    close_sentence()
                else:
                    cells = line.split("\t")
                    if len(cells) >= 4 and cells[0].isdigit():
                        rows.append(cells)
        close_sentence()
    return sentences, entries, stats


# sastavlja tekst rečenice iz redova
def _text_from_rows(rows: List[List[str]]) -> str:
    parts = []
    for row in rows:
        parts.append(row[1])
        if len(row) < 10 or "SpaceAfter=No" not in row[9]:
            parts.append(" ")
    return "".join(parts).strip()


# zadržava samo unose koji se nalaze u tekstu rečenice
def keep_reachable(sentence: str, entries: List[dict]) -> List[dict]:
    words = [w.lower() for w in WORD.findall(sentence)]
    position = 0
    kept = []
    for entry in entries:
        found = position
        while found < len(words) and words[found] != entry["word"].lower():
            found += 1
        if found < len(words):
            kept.append(entry)
            position = found + 1
    return kept


# proverava da li evaluator može da poravna sve unose
def check_alignment(sentences: List[str], entries: List[dict]) -> int:
    stream = [w.lower() for s in sentences for w in WORD.findall(s)]
    position = 0
    matched = 0
    for entry in entries:
        want = entry["word"].lower()
        while position < len(stream) and stream[position] != want:
            position += 1
        if position == len(stream):
            break
        matched += 1
        position += 1
    return len(entries) - matched


# pokreće uvoz gold standarda
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta pravi gold standard iz CoNLL-U ili TSV fajla. Rezultat je data/<dataset>.gold.json, a za CoNLL-U i tekst dataseta.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("table", type=Path, nargs="+", help="CoNLL-U file(s) or one tab-separated table")
    parser.add_argument("--dataset", required=True, help="dataset the gold standard belongs to (data/<dataset>.txt)")
    parser.add_argument("--note", help="text stored in the gold file's _note field")
    args = parser.parse_args()

    from config import settings

    conllu = all(p.suffix == ".conllu" for p in args.table)
    if not conllu and (len(args.table) > 1 or any(p.suffix == ".conllu" for p in args.table)):
        parser.error("give either one tab-separated table or one or more .conllu files")

    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    text_path = settings.DATA_DIR / f"{args.dataset}.txt"
    if conllu:
        sentences, entries, stats = read_conllu(args.table)
        unreachable = check_alignment(sentences, entries)
        if unreachable:
            raise SystemExit(f"{unreachable} gold entries cannot be matched in order against the text; refusing to write a gold file that would stall scoring")
        text_path.write_text("\n".join(sentences) + "\n", encoding="utf-8", newline="\n")
        note = args.note or (
            f"Imported from {', '.join(p.name for p in args.table)} with scripts/import_gold.py. "
            "Words, POS (UPOS mapped to N/V/A/P) and lemmas are the manual UD annotation; gold stems are DERIVED from "
            "the lemma (longest common prefix of form and lemma, verbs keep the thematic vowel: igrala -> igra; "
            "a fleeting vowel is removed from the lemma when the form proves it: maticnim -> matic-n-), "
            f"because UD has no stem layer. {stats['fallback_stem']} entries had no usable common prefix and keep the whole word as stem; "
            f"{stats['no_stem']} verbs whose lemma ends in -ci (reci, moci) have no gold stem (null) and are scored for the lemma only; "
            f"{stats['dropped_not_a_word']} tokens containing non-word characters (e.g. hyphens) and "
            f"{stats['dropped_not_in_text']} words that the sentence text does not contain as separate words were left out."
        )
    else:
        entries = read_tsv(args.table[0])
        stats = None
        note = args.note or "Imported with scripts/import_gold.py"

    out = settings.DATA_DIR / f"{args.dataset}.gold.json"
    out.write_text(json.dumps({"_note": note, "entries": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
    by_pos: Dict[str, int] = {}
    for e in entries:
        by_pos[e["pos"]] = by_pos.get(e["pos"], 0) + 1
    print(f"{out}: {len(entries)} entries {by_pos}")
    if stats:
        print(f"{text_path}: {len(sentences)} sentences, {stats['tokens']} tokens")
        print(
            f"gold stems using the whole-word fallback: {stats['fallback_stem']}; entries without a gold stem (-ci verbs): {stats['no_stem']}; "
            f"tokens dropped as not a single word: {stats['dropped_not_a_word']}; words missing from the sentence text: {stats['dropped_not_in_text']}"
        )
    elif not text_path.exists():
        print(f"warning: {args.dataset}.txt does not exist in {settings.DATA_DIR} yet")


if __name__ == "__main__":
    main()
