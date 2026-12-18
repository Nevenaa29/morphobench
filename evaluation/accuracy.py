# Ovaj fajl računa tačnost modela.
# Poredi izlaz modela sa gold standardom, ukupno i po vrsti reči.

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from config import settings
from evaluation.conflation import conflation_indices
from services.base import ProcessedToken


@dataclass
class GoldEntry:
    word: str
    pos: str
    gold_stem: Optional[str] = None
    gold_lemma: Optional[str] = None
    sentence_id: Optional[int] = None


@dataclass
class ScoredToken:
    index: int
    gold: GoldEntry
    is_correct_stem: Optional[int]
    is_correct_lemma: Optional[int]


# učitava gold standard za dataset iz json fajla
def load_gold_standard(dataset_name: str) -> Optional[List[GoldEntry]]:
    path = settings.DATA_DIR / f"{dataset_name}.gold.json"
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    return [GoldEntry(**entry) for entry in payload["entries"]]


@dataclass
class _Record:
    pos: str
    word: str
    gold_lemma: Optional[str]
    sentence_id: Optional[int]
    stem_verdict: Optional[int]
    lemma_verdict: Optional[int]
    predicted_stem: Optional[str]
    predicted_lemma: Optional[str]


@dataclass
class GoldAligner:
    gold_entries: List[GoldEntry]
    _index: int = 0
    _records: List[_Record] = field(default_factory=list)

    # prima tokene koje je model obradio i poravnava ih sa gold standardom
    def feed(self, tokens: Sequence[ProcessedToken]) -> List[ScoredToken]:
        scored = []
        for i, token in enumerate(tokens):
            if self._index >= len(self.gold_entries):
                break
            gold = self.gold_entries[self._index]
            if token.word.lower() != gold.word.lower():
                continue

            stem_verdict = int(token.stem == gold.gold_stem) if token.stem is not None and gold.gold_stem is not None else None
            lemma_verdict = int(token.lemma == gold.gold_lemma) if token.lemma is not None and gold.gold_lemma is not None else None
            scored.append(ScoredToken(i, gold, stem_verdict, lemma_verdict))
            self._records.append(
                _Record(gold.pos, gold.word, gold.gold_lemma, gold.sentence_id, stem_verdict, lemma_verdict, token.stem, token.lemma)
            )
            self._index += 1
        return scored

    # proverava da li model radi lemu, a ne stem
    def _is_lemma_task(self) -> bool:
        has_stem = any(r.stem_verdict is not None for r in self._records)
        return not has_stem and any(r.lemma_verdict is not None for r in self._records)

    # vraća poravnate reči koje imaju ocenu tačno ili netačno
    def _scored(self) -> List[tuple]:
        lemma_task = self._is_lemma_task()
        pairs = [(r, r.lemma_verdict if lemma_task else r.stem_verdict) for r in self._records]
        return [(r, verdict) for r, verdict in pairs if verdict is not None]

    # broji reči koje su nađene u gold standardu i mogu da se ocene
    @property
    def matched_count(self) -> int:
        return len(self._scored())

    # broji ocenjene reči po vrsti reči
    def totals_by_pos(self) -> Dict[str, int]:
        totals: Dict[str, int] = {}
        for record, _ in self._scored():
            totals[record.pos] = totals.get(record.pos, 0) + 1
        return totals

    # računa tačnost ukupno i po vrsti reči
    def accuracy(self) -> dict:
        # pretvara listu tačno i netačno u procenat
        def _percent(verdicts: List[int]) -> Optional[float]:
            return 100.0 * sum(verdicts) / len(verdicts) if verdicts else None

        scored = self._scored()
        by_pos: Dict[str, List[int]] = {}
        for record, verdict in scored:
            by_pos.setdefault(record.pos, []).append(verdict)

        return {
            "overall": _percent([verdict for _, verdict in scored]),
            "by_pos": {pos: _percent(verdicts) for pos, verdicts in by_pos.items()},
        }

    # računa 95% interval poverenja za tačnost
    def accuracy_intervals(self, resamples: int = 1000, seed: int = 20260921) -> Dict[str, Tuple[float, float]]:
        import numpy as np

        scored = self._scored()
        if not scored:
            return {}
        categories = ["overall"] + sorted({record.pos for record, _ in scored})
        clusters: Dict[object, int] = {}
        for i, (record, _) in enumerate(scored):
            clusters.setdefault(record.sentence_id if record.sentence_id is not None else ("word", i), len(clusters))

        correct = np.zeros((len(clusters), len(categories)))
        total = np.zeros_like(correct)
        for i, (record, verdict) in enumerate(scored):
            cluster = clusters[record.sentence_id if record.sentence_id is not None else ("word", i)]
            for column in (0, categories.index(record.pos)):
                correct[cluster, column] += verdict
                total[cluster, column] += 1

        drawn = np.random.default_rng(seed).integers(0, len(clusters), size=(resamples, len(clusters)))
        hits, seen = correct[drawn].sum(axis=1), total[drawn].sum(axis=1)
        intervals = {}
        for column, category in enumerate(categories):
            valid = seen[:, column] > 0
            if valid.any():
                rates = 100.0 * hits[valid, column] / seen[valid, column]
                intervals[category] = (float(np.percentile(rates, 2.5)), float(np.percentile(rates, 97.5)))
        return intervals

    # računa Paice indekse za poravnate reči
    def conflation(self) -> Optional[Dict[str, float]]:
        lemma_task = self._is_lemma_task()
        items = []
        for record in self._records:
            output = record.predicted_lemma if lemma_task else record.predicted_stem
            if output is not None and record.gold_lemma:
                items.append((record.word, record.gold_lemma, output))
        return conflation_indices(items)
