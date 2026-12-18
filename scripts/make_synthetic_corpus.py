# Skripta pravi veštački korpus tražene veličine.
# Koristi se za probu skaliranja kada nema pravog korpusa.

import argparse
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORD = re.compile(r"\w+", re.UNICODE)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
TIERS = {"synthetic_100k": 100_000, "synthetic_1m": 1_000_000, "synthetic_10m": 10_000_000}


# učitava rečenice iz izvora
def load_sentences(source: Path) -> list:
    text = source.read_text(encoding="utf-8")
    sentences = [" ".join(s.split()) for s in SENTENCE_END.split(text) if s.strip()]
    if not sentences:
        raise SystemExit(f"No sentences found in {source}")
    return sentences


# piše veštački korpus do tražene veličine
def write_corpus(sentences: list, target_tokens: int, out: Path, seed: int) -> int:
    rng = random.Random(seed)
    written = 0
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        while written < target_tokens:
            order = sentences[:]
            rng.shuffle(order)
            for sentence in order:
                f.write(sentence + "\n")
                written += len(WORD.findall(sentence))
                if written >= target_tokens:
                    break
    return written


# pokreće pravljenje veštačkog korpusa
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta pravi veštački korpus tražene veličine. Koristi se za probu skaliranja kada nema pravog korpusa.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tokens", type=int, help="number of word tokens (default: all three tiers)")
    parser.add_argument("--out", type=Path, help="output file (required with --tokens)")
    parser.add_argument("--source", type=Path, default=ROOT / "data" / "sample_sr.txt")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    sentences = load_sentences(args.source)
    if args.tokens:
        if not args.out:
            parser.error("--out is required with --tokens")
        jobs = {args.out: args.tokens}
    else:
        jobs = {ROOT / "data" / f"{name}.txt": tokens for name, tokens in TIERS.items()}

    for out, tokens in jobs.items():
        written = write_corpus(sentences, tokens, out, args.seed)
        print(f"{out}: {written:,} tokens, {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
