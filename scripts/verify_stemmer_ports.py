# Skripta proverava da li naši stemeri daju iste stemove kao originalni kod autora.
# Proverava Miloševića i Ljubešić–Pandžić.

import argparse
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

RAW = ROOT / "data" / "raw"
MILOSEVIC_URL = "https://raw.githubusercontent.com/nikolamilosevic86/SerbianStemmer/master/StemmerByNikola.py"
LJUBESIC_URL = "http://nlp.ffzg.hr/data/tools/Croatian_stemmer.tar.gz"
WORD = re.compile(r"\w+", re.UNICODE)


# preuzima fajl sa adrese
def download(url: str, target: Path) -> Path:
    if not target.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, headers={"User-Agent": "morphobench/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            target.write_bytes(response.read())
    return target


# učitava originalni kod Miloševića
def load_milosevic_reference():
    source = download(MILOSEVIC_URL, RAW / "StemmerByNikola.py").read_text(encoding="utf-8")
    source = source.replace("from nltk.tokenize import word_tokenize", "word_tokenize = lambda text: text.split()")
    source = source[: source.index("out = stem_arr(")]
    namespace: dict = {}
    exec(compile(source, "StemmerByNikola.py", "exec"), namespace)
    return namespace["stem_str"]


# učitava originalni kod Ljubešić–Pandžić stemera
def load_ljubesic_reference():
    archive = download(LJUBESIC_URL, RAW / "Croatian_stemmer.tar.gz")
    folder = RAW / "croatian_stemmer"
    if not (folder / "Croatian_stemmer.py").exists():
        with tarfile.open(archive) as tar:
            tar.extractall(folder, filter=lambda member, path: None if Path(member.name).name.startswith("._") else member)
    source = (folder / "Croatian_stemmer.py").read_text(encoding="utf-8")
    source = source[: source.index("if __name__=='__main__':")].expandtabs(8)
    namespace: dict = {}
    exec(compile(source, "Croatian_stemmer.py", "exec"), namespace)
    namespace["pravila"] = [
        re.compile(r"^(" + osnova + ")(" + nastavak + r")$")
        for osnova, nastavak in (line.strip().split(" ") for line in open(folder / "rules.txt", encoding="utf-8"))
    ]
    namespace["transformacije"] = [line.strip().split("\t") for line in open(folder / "transformations.txt", encoding="utf-8")]

    # stemuje jednu reč originalnim kodom
    def stem(token: str) -> str:
        if token.lower() in namespace["stop"]:
            return token.lower()
        return namespace["korjenuj"](namespace["transformiraj"](token.lower()))

    return stem


# skuplja sve različite reči iz dataseta
def vocabulary(datasets):
    from config import settings

    words = set()
    for name in datasets:
        with open(settings.DATA_DIR / f"{name}.txt", encoding="utf-8") as f:
            for line in f:
                words.update(WORD.findall(line))
    return sorted(words)


# poredi izlaz našeg stemera i originala
def compare(label, words, ours, reference, show):
    different = [(w, ours(w), reference(w)) for w in words]
    different = [(w, a, b) for w, a, b in different if a != b]
    print(f"{label}: {len(words) - len(different):,} of {len(words):,} words identical" + ("" if different else "  -> port agrees with the reference"))
    for word, mine, theirs in different[:show]:
        print(f"    {word!r}: service {mine!r}, reference {theirs!r}")
    if len(different) > show:
        print(f"    ... and {len(different) - show:,} more")
    return not different


# proverava oba stemera i ispisuje rezultat
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta proverava da li naši stemeri daju iste stemove kao originalni kod autora. Proverava Miloševića i Ljubešić–Pandžić.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="+", default=["ud_sr_set_test", "srwac_100k"], help="datasets whose distinct words are compared")
    parser.add_argument("--show", type=int, default=15, help="how many differing words to list per stemmer")
    args = parser.parse_args()

    from services.stemmer_ljubesic import LjubešićPandžićStemmerService
    from services.stemmer_milosevic import MiloševićStemmerService, _from_digraph

    words = vocabulary(args.datasets)
    print(f"{len(words):,} distinct words from {', '.join(args.datasets)}")

    milosevic = MiloševićStemmerService()
    milosevic.load_model()
    reference = load_milosevic_reference()
    ok_m = compare("Milosevic", words, lambda w: milosevic.process_token(w).stem, lambda w: _from_digraph(reference(w).strip()), args.show)

    ljubesic = LjubešićPandžićStemmerService()
    ljubesic.load_model()
    ok_l = compare("Ljubesic-Pandzic", words, lambda w: ljubesic.process_token(w).stem, load_ljubesic_reference(), args.show)
    sys.exit(0 if ok_m and ok_l else 1)


if __name__ == "__main__":
    main()
