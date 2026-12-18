# Ovaj fajl opisuje korisnika za test opterećenja (Locust).
# Korisnik šalje srpski tekst na /api/process.

import os
import random
import re
from pathlib import Path

from locust import HttpUser, between, task

MODEL = os.getenv("LT_MODEL", "pystemmer")
TASK = os.getenv("LT_TASK", "stem")
TOKENS = int(os.getenv("LT_TOKENS", "64"))
DATASET = os.getenv("LT_DATASET")

_DATA_DIR = Path(os.getenv("MORPHOBENCH_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
_SAMPLE = _DATA_DIR / "sample_sr.txt"
_WORD = re.compile(r"\w+", re.UNICODE)
MAX_PASSAGES = 2000


# pravi tekst od prvih n reči za zahtev
def build_payload(tokens: int) -> str:
    words = _SAMPLE.read_text(encoding="utf-8").split()
    repeated = (words * (tokens // len(words) + 1))[:tokens]
    return " ".join(repeated)


# seče dataset na delove od tačno n reči
def build_passages(dataset: str, tokens: int, limit: int = MAX_PASSAGES) -> list:
    passages, buffer = [], ""
    with open(_DATA_DIR / f"{dataset}.txt", encoding="utf-8") as f:
        for line in f:
            buffer = f"{buffer} {line.strip()}".strip()
            matches = list(_WORD.finditer(buffer))
            while len(matches) >= tokens:
                passages.append(buffer[: matches[tokens - 1].end()])
                buffer = buffer[matches[tokens - 1].end():].strip()
                matches = list(_WORD.finditer(buffer))
            if len(passages) >= limit:
                return passages
    if not passages:
        raise SystemExit(f"dataset {dataset!r} has fewer than {tokens} word tokens")
    return passages


PASSAGES = build_passages(DATASET, TOKENS) if DATASET else [build_payload(TOKENS)]
PAYLOAD = PASSAGES[0]
PAYLOAD_TOKENS = len(_WORD.findall(PAYLOAD))


class NLPUser(HttpUser):
    wait_time = between(0.1, 0.5)

    # šalje jedan zahtev sa tekstom na /api/process
    @task
    def process_text(self):
        self.client.post(
            "/api/process",
            json={"text": random.choice(PASSAGES), "model": MODEL, "task": TASK},
            name=f"POST /api/process [{MODEL}]",
        )
