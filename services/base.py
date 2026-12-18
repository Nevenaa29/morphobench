# Ovaj fajl sadrži osnovne klase za sve modele.
# Svaki model mora da ispuni isti interfejs, a ovde su i klase za dodatne modele.

import re
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import FrozenSet, Iterable, List, Optional, Sequence

_WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


@dataclass
class ProcessedToken:
    word: str
    stem: Optional[str] = None
    lemma: Optional[str] = None
    pos: Optional[str] = None
    msd: Optional[str] = None
    processing_time_ms: float = 0.0
    sentence_id: Optional[int] = None


_PALETTE = ("#0f766e", "#b45309", "#7c3aed", "#be123c", "#0369a1", "#4d7c0f", "#a21caf", "#475569")


class BaseNLPService(ABC):
    supported_tasks: FrozenSet[str] = frozenset({"stem"})

    name: str = "base"
    version: str = "0.0"
    label: Optional[str] = None
    color: Optional[str] = None
    speed_class: str = "fast"

    # postavlja da model još nije učitan
    def __init__(self):
        self.is_loaded = False
        self.load_seconds: Optional[float] = None
        self.load_memory_mb: Optional[float] = None

    # vraća ime modela koje se prikazuje
    def display_label(self) -> str:
        return self.label or self.name

    # vraća boju modela za grafikone
    def display_color(self) -> str:
        if self.color:
            return self.color
        return _PALETTE[sum(ord(c) for c in self.name) % len(_PALETTE)]

    # učitava model u memoriju (svaki model ovo piše posebno)
    @abstractmethod
    def load_model(self) -> None:
        pass

    # obrađuje jednu reč (svaki model ovo piše posebno)
    @abstractmethod
    def process_token(self, word: str) -> ProcessedToken:
        pass

    # obrađuje listu reči, jednu po jednu, i meri vreme
    def process_batch(self, words: List[str]) -> List[ProcessedToken]:
        results = []
        for word in words:
            start = time.perf_counter()
            result = self.process_token(word)
            result.processing_time_ms = (time.perf_counter() - start) * 1000
            results.append(result)
        return results

    # deli tekst na reči i obrađuje ih
    def process_text(self, text: str) -> List[ProcessedToken]:
        words = _WORD_PATTERN.findall(text)
        return self.process_batch(words)


class StemmerPlugin(BaseNLPService):
    supported_tasks = frozenset({"stem"})
    speed_class = "fast"
    thread_safe = False

    # pravi bravu ako model nije bezbedan za više niti
    def __init__(self):
        super().__init__()
        self._lock = threading.Lock() if not self.thread_safe else None

    # učitava pravila ili tabele (po potrebi)
    def load(self) -> None:
        pass

    # vraća stem jedne reči (piše se u novom modelu)
    @abstractmethod
    def stem_word(self, word: str) -> str:
        pass

    # vraća stemove liste reči
    def stem_words(self, words: Sequence[str]) -> List[str]:
        return [self.stem_word(w) for w in words]

    # poziva load da učita model
    def load_model(self) -> None:
        self.load()
        self.is_loaded = True

    # poziva funkciju tako da je istovremeno koristi samo jedna nit
    def _locked(self, fn, *args):
        if self._lock is None:
            return fn(*args)
        with self._lock:
            return fn(*args)

    # vraća obrađenu reč sa stemom
    def process_token(self, word: str) -> ProcessedToken:
        return ProcessedToken(word=word, stem=self._locked(self.stem_word, word))

    # obrađuje listu reči i meri vreme
    def process_batch(self, words: List[str]) -> List[ProcessedToken]:
        words = list(words)
        start = time.perf_counter()
        stems = self._locked(self.stem_words, words)
        per_token_ms = (time.perf_counter() - start) * 1000 / max(len(words), 1)
        if len(stems) != len(words):
            raise ValueError(f"stem_words returned {len(stems)} stems for {len(words)} words")
        return [ProcessedToken(word=w, stem=s, processing_time_ms=per_token_ms) for w, s in zip(words, stems)]


@dataclass
class Analysis:
    word: str
    lemma: str
    pos: Optional[str] = None
    msd: Optional[str] = None


class LemmatizerPlugin(BaseNLPService):
    supported_tasks = frozenset({"lemma"})
    speed_class = "slow"
    thread_safe = False

    # postavlja zadatak lema
    def __init__(self):
        super().__init__()
        self._lock = threading.Lock() if not self.thread_safe else None

    # učitava model (po potrebi)
    def load(self) -> None:
        pass

    # analizira tekst i vraća rečenice sa lemama (piše se u novom modelu)
    @abstractmethod
    def analyze(self, text: str) -> Iterable[Iterable[Analysis]]:
        pass

    # poziva load da učita model
    def load_model(self) -> None:
        self.load()
        self.is_loaded = True

    # analizira ceo tekst i vraća obrađene reči
    def process_text(self, text: str) -> List[ProcessedToken]:
        if self._lock is None:
            sentences = self.analyze(text)
        else:
            with self._lock:
                sentences = self.analyze(text)
        sentences = [s for s in sentences]
        if sentences and isinstance(sentences[0], Analysis):
            sentences = [sentences]
        return [
            ProcessedToken(word=a.word, lemma=a.lemma, pos=a.pos, msd=a.msd, sentence_id=sentence_id)
            for sentence_id, sentence in enumerate(sentences)
            for a in sentence
        ]

    # obrađuje jednu reč kao tekst od jedne reči
    def process_token(self, word: str) -> ProcessedToken:
        tokens = self.process_text(word)
        return tokens[0] if tokens else ProcessedToken(word=word, lemma=word)
