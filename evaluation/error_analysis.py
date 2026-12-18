# Ovaj fajl razvrstava greške modela u kategorije.
# Tako se vidi kako model greši, a ne samo koliko puta.

from collections import Counter
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from models.database import ErrorLog, Experiment, Metric


# vraća dužinu zajedničkog početka dve reči
def _common_prefix_length(a: str, b: str) -> int:
    length = 0
    for x, y in zip(a, b):
        if x != y:
            break
        length += 1
    return length


# određuje vrstu greške kod stema
def classify_stem_error(word: str, predicted: str, expected: str) -> str:
    if predicted == word.lower():
        return "unchanged_word"
    if expected.startswith(predicted) and len(predicted) < len(expected):
        return "over_stemming"
    if predicted.startswith(expected) and len(predicted) > len(expected):
        return "under_stemming"
    if _common_prefix_length(predicted, expected) >= 2:
        return "divergent_ending"
    return "unrelated"


# određuje vrstu greške kod leme
def classify_lemma_error(word: str, predicted: str, expected: str) -> str:
    if predicted == word.lower():
        return "unchanged_form"
    if _common_prefix_length(predicted, expected) >= 3:
        return "wrong_paradigm"
    return "unrelated_lemma"


# bira da li se greška gleda kao greška stema ili leme
def classify_error(error_type: str, word: str, predicted: Optional[str], expected: Optional[str]) -> str:
    predicted, expected = predicted or "", expected or ""
    if error_type == "stem_error":
        return classify_stem_error(word, predicted, expected)
    return classify_lemma_error(word, predicted, expected)


# pravi pregled grešaka jednog eksperimenta po kategorijama
def analyze_errors(db: Session, experiment: Experiment, top_n: int = 10) -> dict:
    errors: List[ErrorLog] = db.query(ErrorLog).filter(ErrorLog.experiment_id == experiment.id).all()

    scored_by_pos: Dict[str, int] = {
        m.category: int(m.metric_value)
        for m in db.query(Metric).filter(Metric.experiment_id == experiment.id, Metric.metric_name == "gold_scored")
        if m.category != "overall"
    }

    errors_by_pos = Counter(e.pos for e in errors)
    by_pos = {}
    for pos, total in sorted(scored_by_pos.items()):
        wrong = errors_by_pos.get(pos, 0)
        by_pos[pos] = {
            "scored": total,
            "errors": wrong,
            "accuracy": 100.0 * (total - wrong) / total if total else None,
        }

    categories: Counter = Counter()
    leftover_suffixes: Counter = Counter()
    removed_suffixes: Counter = Counter()
    categories_by_pos: Dict[str, Counter] = {}
    for error in errors:
        category = classify_error(error.error_type, error.word, error.predicted, error.expected)
        categories[category] += 1
        categories_by_pos.setdefault(error.pos, Counter())[category] += 1
        if category == "under_stemming":
            leftover_suffixes[(error.predicted or "")[len(error.expected or "") :]] += 1
        elif category == "over_stemming":
            removed_suffixes[(error.expected or "")[len(error.predicted or "") :]] += 1

    most_common = Counter((e.word.lower(), e.predicted, e.expected) for e in errors).most_common(top_n)

    return {
        "experiment_id": experiment.id,
        "model": experiment.model_name,
        "total_errors": len(errors),
        "scored_words": sum(scored_by_pos.values()),
        "by_pos": by_pos,
        "categories": dict(categories.most_common()),
        "categories_by_pos": {pos: dict(c.most_common()) for pos, c in sorted(categories_by_pos.items())},
        "leftover_suffixes": dict(leftover_suffixes.most_common(top_n)),
        "removed_suffixes": dict(removed_suffixes.most_common(top_n)),
        "top_errors": [
            {"word": word, "predicted": predicted, "expected": expected, "count": count}
            for (word, predicted, expected), count in most_common
        ],
    }
