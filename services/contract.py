# Ovaj fajl proverava da li model ispunjava ugovor.
# Puštaju se isti test primeri i vraća se lista problema.

import math
import re
from typing import List

from services.base import _WORD_PATTERN, BaseNLPService, ProcessedToken

SAMPLE_TEXT = "Kuća je bila velika, i stara. Deca su igrala u dvorištu, a stariji čovek je zalivao cveće."
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_TASKS = {"stem", "lemma"}

# proverava model na primeru teksta i vraća listu problema
def check_service(service: BaseNLPService, text: str = SAMPLE_TEXT) -> List[str]:
    problems: List[str] = []

    # dodaje poruku o problemu na listu
    def fail(message: str) -> None:
        if message not in problems:
            problems.append(message)

    if not isinstance(service.name, str) or not _NAME_PATTERN.match(service.name) or service.name == "base":
        fail(f"name {service.name!r} must be lower-case letters, digits and '_' (starting with a letter), e.g. 'my_stemmer'")
    if not isinstance(service.version, str) or not service.version.strip() or service.version == "0.0":
        fail("version must be a non-empty string (it is stored with every experiment for reproduction)")
    tasks = set(service.supported_tasks)
    if not tasks or not tasks <= _TASKS:
        fail(f"supported_tasks must be a non-empty subset of {sorted(_TASKS)}, got {sorted(tasks)}")
    if service.speed_class not in ("fast", "slow"):
        fail("speed_class must be 'fast' or 'slow'")
    if service.color is not None and not re.match(r"^#[0-9a-fA-F]{6}$", service.color):
        fail("color must look like '#2b6cb0'")
    if not service.is_loaded:
        fail("is_loaded is False after load_model()")
        return problems

    try:
        tokens = service.process_text(text)
    except Exception as exc:
        fail(f"process_text raised {type(exc).__name__}: {exc}")
        return problems
    if not isinstance(tokens, list) or not tokens or not all(isinstance(t, ProcessedToken) for t in tokens):
        fail("process_text must return a non-empty list of ProcessedToken")
        return problems

    cursor = 0
    for i, token in enumerate(tokens):
        if not isinstance(token.word, str) or not token.word:
            fail(f"token {i}: word must be a non-empty str")
            continue
        found = text.find(token.word, cursor)
        if found < 0:
            fail(f"token {i}: word {token.word!r} is not in the input at this position -- return the surface form unchanged and in text order "
                 "(the evaluation matches predictions to the gold standard by this word)")
        else:
            cursor = found + len(token.word)
        for task in tasks & _TASKS:
            value = getattr(token, "stem" if task == "stem" else "lemma")
            if not isinstance(value, str) or not value:
                fail(f"token {i} ({token.word!r}): {'stem' if task == 'stem' else 'lemma'} must be a non-empty str for task '{task}'")
        if token.pos is not None and not isinstance(token.pos, str):
            fail("pos must be None or str")
        if token.msd is not None and not isinstance(token.msd, str):
            fail("msd must be None or str")
        if token.sentence_id is not None and (not isinstance(token.sentence_id, int) or token.sentence_id < 0):
            fail("sentence_id must be None or an int >= 0")
        if not isinstance(token.processing_time_ms, (int, float)) or not math.isfinite(token.processing_time_ms) or token.processing_time_ms < 0:
            fail("processing_time_ms must be a finite number >= 0")

    if tasks == {"stem"}:
        expected = _WORD_PATTERN.findall(text)
        if [t.word for t in tokens] != expected:
            fail("a stemmer must tokenize like the others (words only, punctuation dropped: re.findall(r'\\w+', text)); "
                 "StemmerPlugin does this for you")
        else:
            try:
                batch = service.process_batch(expected)
                if [t.word for t in batch] != expected or [t.stem for t in batch] != [t.stem for t in tokens]:
                    fail("process_batch(words) must give the same words and stems as process_text")
                single = [service.process_token(w).stem for w in expected[:5]]
                if single != [t.stem for t in tokens[:5]]:
                    fail("process_token(word) must give the same stem as process_text")
            except Exception as exc:
                fail(f"process_batch/process_token raised {type(exc).__name__}: {exc}")

    try:
        again = service.process_text(text)
        key = lambda ts: [(t.word, t.stem, t.lemma) for t in ts]  # noqa: E731
        if key(again) != key(tokens):
            fail("not deterministic: the same text gave different output on a second call (reproduction would fail)")
        for blank in ("", "   ", "\n"):
            result = service.process_text(blank)
            if not isinstance(result, list) or not all(isinstance(t, ProcessedToken) for t in result):
                fail("blank text must give a list of ProcessedToken (normally an empty one)")
        service.process_text("Ђорђе је дошао кући. 123 !?")
    except Exception as exc:
        fail(f"process_text raised {type(exc).__name__} on blank / Cyrillic / punctuation input: {exc}")

    return problems
