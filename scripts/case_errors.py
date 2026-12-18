# Računa udeo pogrešnih lema po padežu za CLASSLA i Stanzu (padež se uzima iz tredbanka).
# Pokretanje iz direktorijuma morphobench: python scripts/case_errors.py
import collections
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "scripts"))

from import_gold import UPOS_TO_POS, WORD, _text_from_rows, keep_reachable

CONLLU = BASE_DIR / "data" / "raw" / "sr_set-ud-test.conllu"
DATABASE = BASE_DIR / "morphobench.db"
CASES = {"Nom": "nominativ", "Gen": "genitiv", "Acc": "akuzativ", "Loc": "lokativ", "Ins": "instrumental", "Dat": "dativ", "Voc": "vokativ"}


# čita iste unose kao gold standard i uz svaki pamti padež
def read_entries():
    entries = []
    blocks = CONLLU.read_text(encoding="utf-8").split("\n\n")
    for block in blocks:
        lines = block.split("\n")
        rows = [line.split("\t") for line in lines if line and not line.startswith("#")]
        rows = [row for row in rows if row[0].isdigit()]
        if not rows:
            continue
        text = next((line[len("# text = "):].strip() for line in lines if line.startswith("# text = ")), None)
        found = []
        for row in rows:
            pos = UPOS_TO_POS.get(row[3])
            if pos is None or WORD.fullmatch(row[1]) is None:
                continue
            features = dict(part.split("=") for part in row[5].split("|") if "=" in part)
            found.append({"word": row[1], "pos": pos, "case": features.get("Case")})
        entries.extend(keep_reachable(text or _text_from_rows(rows), found))
    return entries


# vraća ocene lema iz poslednjeg završenog eksperimenta modela na test podeli
def read_results(connection, model):
    experiment = connection.execute(
        "SELECT id FROM experiments WHERE model_name = ? AND dataset_name = 'ud_sr_set_test' AND status = 'completed' "
        "ORDER BY created_at DESC LIMIT 1", (model,)).fetchone()
    return connection.execute(
        "SELECT word, is_correct_lemma FROM results WHERE experiment_id = ? AND is_correct_lemma IS NOT NULL ORDER BY id",
        (experiment[0],)).fetchall()


# ispisuje broj reči i udeo grešaka po padežu za imenice, prideve i zamenice
def main():
    entries = read_entries()
    connection = sqlite3.connect(DATABASE)
    for model in ("classla", "stanza"):
        results = read_results(connection, model)
        assert len(results) == len(entries), (len(results), len(entries))
        total = collections.Counter()
        wrong = collections.Counter()
        for entry, (word, correct) in zip(entries, results):
            assert entry["word"].lower() == word.lower(), (entry["word"], word)
            if entry["pos"] in "NAP" and entry["case"]:
                total[entry["case"]] += 1
                wrong[entry["case"]] += not correct
        print(f"\n{model} (ukupno {sum(total.values())} reči sa padežom)")
        for case, count in total.most_common():
            print(f"  {CASES.get(case, case):13} {count:5} reči  {wrong[case]:4} grešaka  {100 * wrong[case] / count:.1f}%")


if __name__ == "__main__":
    main()
