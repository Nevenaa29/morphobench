# Ovaj fajl radi sa datasetovima.
# Nalazi ih u folderu data, računa otisak i čita ih po delovima.

import hashlib
import re
from pathlib import Path
from typing import Iterator, List, Tuple

from config import settings

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


# vraća putanju do fajla sa datasetom
def dataset_path(name: str) -> Path:
    if not _NAME_PATTERN.match(name):
        raise ValueError(f"Neispravan naziv dataseta: '{name}' (dozvoljeni su slova, cifre, _ i -)")
    return settings.DATA_DIR / f"{name}.txt"


# vraća putanju do gold standarda za dataset
def gold_path(name: str) -> Path:
    return settings.DATA_DIR / f"{dataset_path(name).stem}.gold.json"


# računa sha256 otisak fajla
def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# vraća spisak dataseta iz foldera data
def list_datasets() -> List[dict]:
    datasets = []
    for path in sorted(settings.DATA_DIR.glob("*.txt")):
        if not _NAME_PATTERN.match(path.stem):
            continue
        datasets.append(
            {
                "name": path.stem,
                "bytes": path.stat().st_size,
                "has_gold_standard": gold_path(path.stem).exists(),
            }
        )
    return datasets


# čita dataset po delovima i seče samo na kraju reda
def iter_chunks(path: Path, chunk_chars: int) -> Iterator[Tuple[str, int]]:
    lines: List[str] = []
    size = 0
    bytes_read = 0
    with open(path, "rb") as f:
        for raw in f:
            bytes_read += len(raw)
            line = raw.decode("utf-8", errors="replace")
            lines.append(line)
            size += len(line)
            if size >= chunk_chars:
                yield "".join(lines), bytes_read
                lines, size = [], 0
    if lines:
        yield "".join(lines), bytes_read
