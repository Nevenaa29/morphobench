# Skripta seče podskupove od 100K, 1M i 10M tokena iz korpusa SrWaC.
# Čita fajl ili internet adresu i čisti rečenice.

import argparse
import gzip
import hashlib
import http.client
import io
import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Dict, Iterator, List, Tuple, Union

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORD = re.compile(r"\w+", re.UNICODE)
LANG_ATTR = re.compile(r'\blang="([^"]*)"')
CYRILLIC = re.compile(r"[\u0400-\u04FF]")
UNWANTED = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ufffd\\]|https?:|www\.|@", re.IGNORECASE)
DEFAULT_TIERS = {"100k": 100_000, "1m": 1_000_000, "10m": 10_000_000}
USER_AGENT = "morphobench/1.0 (corpus subset preparation)"


# pretvara broj tokena u oznaku, na primer 100k ili 10m
def tier_label(tokens: int) -> str:
    if tokens % 1_000_000 == 0:
        return f"{tokens // 1_000_000}m"
    if tokens % 1_000 == 0:
        return f"{tokens // 1_000}k"
    return str(tokens)


class ResumableHTTP(io.RawIOBase):
    # pamti adresu i podešavanja veze
    def __init__(self, url: str, retries: int = 10, timeout: float = 60.0):
        super().__init__()
        self.url, self.retries, self.timeout = url, retries, timeout
        self.offset = 0
        self.response = None
        self.remaining = None

    # kaže da se iz ovog toka može čitati
    def readable(self) -> bool:
        return True

    # otvara vezu od mesta gde je čitanje stalo
    def _connect(self) -> None:
        headers = {"User-Agent": USER_AGENT}
        if self.offset:
            headers["Range"] = f"bytes={self.offset}-"
        self.response = urllib.request.urlopen(urllib.request.Request(self.url, headers=headers), timeout=self.timeout)
        if self.offset and self.response.status != 206:
            raise OSError(f"server ignored the Range request (status {self.response.status}); cannot resume at byte {self.offset}")
        length = self.response.headers.get("Content-Length")
        self.remaining = int(length) if length is not None else None

    # čita bajtove i ponovo se povezuje ako veza padne
    def readinto(self, buffer) -> int:
        failures = 0
        while True:
            try:
                if self.response is None:
                    self._connect()
                data = self.response.read(len(buffer))
                if self.remaining is not None:
                    self.remaining -= len(data)
                    if not data and self.remaining > 0:
                        raise http.client.IncompleteRead(b"", self.remaining)
            except (OSError, http.client.HTTPException) as error:
                failures += 1
                if failures > self.retries or "cannot resume" in str(error):
                    raise
                print(f"  connection problem at byte {self.offset:,} ({type(error).__name__}), reconnecting ({failures}/{self.retries})", file=sys.stderr, flush=True)
                self.close_response()
                time.sleep(min(2 ** failures, 30))
                continue
            buffer[: len(data)] = data
            self.offset += len(data)
            return len(data)

    # zatvara trenutni odgovor servera
    def close_response(self) -> None:
        if self.response is not None:
            try:
                self.response.close()
            except OSError:
                pass
            self.response = None

    # zatvara ceo tok
    def close(self) -> None:
        self.close_response()
        super().close()


# otvara tekst iz fajla ili sa interneta i raspakuje gzip
def open_text(source: Union[Path, str]):
    name = str(source)
    if name.startswith(("http://", "https://")):
        response = ResumableHTTP(name)
        raw = gzip.GzipFile(fileobj=response) if name.split("?", 1)[0].endswith(".gz") else io.BufferedReader(response)
        return io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
    path = Path(source)
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


# daje rečenice kao reči, sa oznakom da li su zalepljene za prethodnu
def iter_glued_sentences(lines, language: str = "sr") -> Iterator[List[Tuple[str, bool]]]:
    in_paragraph_of_wanted_language = True
    sentence: List[Tuple[str, bool]] = []
    in_sentence = False
    glue = False
    for raw in lines:
        line = raw.rstrip("\n")
        if line.startswith("<"):
            if line.startswith("<p"):
                match = LANG_ATTR.search(line)
                in_paragraph_of_wanted_language = match is None or match.group(1) == language
            elif line.startswith("<s"):
                in_sentence, sentence, glue = True, [], False
            elif line.startswith("</s>"):
                if in_sentence and sentence and in_paragraph_of_wanted_language:
                    yield sentence
                in_sentence, sentence = False, []
            elif line.startswith("<g/>"):
                glue = True
            continue
        if in_sentence and line:
            sentence.append((line.split("\t", 1)[0], glue))
            glue = False


# daje rečenice kao liste reči
def iter_sentences(lines, language: str = "sr") -> Iterator[List[str]]:
    for sentence in iter_glued_sentences(lines, language):
        yield [token for token, _ in sentence]


# sastavlja tekst rečenice sa originalnim razmacima
def render(sentence: List[Tuple[str, bool]]) -> str:
    out = []
    for i, (token, glued) in enumerate(sentence):
        if i and not glued:
            out.append(" ")
        out.append(token)
    return "".join(out)


# broji reči u tekstu
def count_words(text: str) -> int:
    return len(WORD.findall(text))


class SentenceFilter:
    # pamti pravila za filtriranje rečenica
    def __init__(self, min_tokens: int, max_tokens: int, drop_duplicates: bool, drop_noise: bool):
        self.min_tokens, self.max_tokens = min_tokens, max_tokens
        self.drop_duplicates, self.drop_noise = drop_duplicates, drop_noise
        self.seen: set = set()
        self.dropped: Dict[str, int] = {"too_short": 0, "too_long": 0, "noise": 0, "duplicate": 0}

    # odlučuje da li se rečenica zadržava
    def accept(self, text: str, words: int) -> bool:
        if words < self.min_tokens:
            self.dropped["too_short"] += 1
        elif words > self.max_tokens:
            self.dropped["too_long"] += 1
        elif self.drop_noise and (CYRILLIC.search(text) or UNWANTED.search(text)):
            self.dropped["noise"] += 1
        elif self.drop_duplicates and hash(text) in self.seen:
            self.dropped["duplicate"] += 1
        else:
            if self.drop_duplicates:
                self.seen.add(hash(text))
            return True
        return False


# računa sha256 otisak fajla
def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# pravi podskupove korpusa
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta seče podskupove od 100K, 1M i 10M tokena iz korpusa SrWaC. Čita fajl ili internet adresu i čisti rečenice.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("corpus", help="SrWaC vertical file (.xml or .xml.gz) or an http(s) URL of one")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--prefix", default="srwac", help="output files are <prefix>_<tier>.txt")
    parser.add_argument("--tiers", type=int, nargs="+", help="token counts (default 100000 1000000 10000000)")
    parser.add_argument("--language", default="sr")
    parser.add_argument("--min-tokens", type=int, default=3, help="drop sentences with fewer words (default 3)")
    parser.add_argument("--max-tokens", type=int, default=80, help="drop sentences with more words (default 80)")
    parser.add_argument("--keep-duplicates", action="store_true", help="do not drop repeated sentences")
    parser.add_argument("--keep-noise", action="store_true", help="keep sentences with Cyrillic, control characters, URLs or e-mail addresses")
    args = parser.parse_args()

    tiers = {tier_label(n): n for n in args.tiers} if args.tiers else DEFAULT_TIERS
    tiers = dict(sorted(tiers.items(), key=lambda kv: kv[1]))
    largest_label = max(tiers, key=tiers.get)
    largest = tiers[largest_label]

    args.out_dir.mkdir(parents=True, exist_ok=True)
    paths = {label: args.out_dir / f"{args.prefix}_{label}.txt" for label in tiers}
    outputs = {label: open(path, "w", encoding="utf-8", newline="\n") for label, path in paths.items()}
    counts = {label: 0 for label in tiers}
    sentence_filter = SentenceFilter(args.min_tokens, args.max_tokens, not args.keep_duplicates, not args.keep_noise)
    read = kept = 0
    next_report = 1_000_000
    try:
        with open_text(args.corpus) as corpus:
            for sentence in iter_glued_sentences(corpus, args.language):
                read += 1
                text = render(sentence)
                words = count_words(text)
                if not sentence_filter.accept(text, words):
                    continue
                open_labels = [label for label, target in tiers.items() if counts[label] < target]
                if not open_labels:
                    break
                kept += 1
                line = text + "\n"
                for label in open_labels:
                    outputs[label].write(line)
                    counts[label] += words
                if counts[largest_label] >= next_report:
                    print(f"  ... {counts[largest_label]:,} / {largest:,} tokens", file=sys.stderr, flush=True)
                    next_report += 1_000_000
    finally:
        for f in outputs.values():
            f.close()

    for label, target in tiers.items():
        note = "" if counts[label] >= target else f"  (corpus ended before reaching {target:,})"
        print(f"{args.prefix}_{label}.txt: {counts[label]:,} tokens{note}")
    dropped = sentence_filter.dropped
    print(f"sentences read {read:,}, kept {kept:,}; dropped: " + ", ".join(f"{k} {v:,}" for k, v in dropped.items()))

    manifest = {
        "source": args.corpus,
        "language": args.language,
        "filters": {
            "min_tokens": args.min_tokens,
            "max_tokens": args.max_tokens,
            "drop_duplicates": not args.keep_duplicates,
            "drop_noise": not args.keep_noise,
        },
        "sentences_read": read,
        "sentences_kept": kept,
        "sentences_dropped": dropped,
        "files": {
            paths[label].name: {"tokens": counts[label], "sha256": sha256_of(paths[label])} for label in tiers
        },
    }
    manifest_path = args.out_dir / f"{args.prefix}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{manifest_path.name} written")


if __name__ == "__main__":
    main()
