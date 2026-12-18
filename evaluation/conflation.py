# Ovaj fajl računa Paice indekse (UI i OI).
# Oni pokazuju da li se oblici iste reči spajaju, bez gold stema.

from collections import Counter, defaultdict
from typing import Dict, Iterable, Optional, Tuple


# računa Paice indekse UI i OI za listu reči
def conflation_indices(items: Iterable[Tuple[str, str, str]]) -> Optional[Dict[str, float]]:
    groups_of: Dict[str, set] = defaultdict(set)
    outputs_of: Dict[str, Counter] = defaultdict(Counter)
    for word, group, output in items:
        word = word.lower()
        groups_of[word].add(group.lower())
        outputs_of[word][output.lower()] += 1

    types = []
    ambiguous = 0
    for word, groups in groups_of.items():
        if len(groups) != 1:
            ambiguous += 1
            continue
        counts = outputs_of[word]
        best = max(counts.values())
        types.append((next(iter(groups)), min(o for o, c in counts.items() if c == best)))
    if not types:
        return None

    total = len(types)
    group_size = Counter(g for g, _ in types)
    output_size = Counter(o for _, o in types)
    cell = Counter(types)

    gdmt = sum(n * (n - 1) / 2 for n in group_size.values())
    gdnt = sum(n * (total - n) / 2 for n in group_size.values())
    achieved = sum(s * (s - 1) / 2 for s in cell.values())
    gumt = gdmt - achieved
    gwmt = sum(s * (output_size[o] - s) / 2 for (_, o), s in cell.items())

    ui = gumt / gdmt if gdmt else None
    oi = gwmt / gdnt if gdnt else None
    return {
        "under_stemming_index": ui,
        "over_stemming_index": oi,
        "stemming_weight": oi / ui if ui and oi is not None else None,
        "types": float(total),
        "ambiguous_dropped": float(ambiguous),
    }
