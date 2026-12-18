# Ovaj fajl povezuje Snowball stemer za srpski preko biblioteke PyStemmer.

import threading
from importlib.metadata import version
from typing import List

import Stemmer

from services.base import BaseNLPService, ProcessedToken


class PyStemmerService(BaseNLPService):
    label = "PyStemmer (Snowball)"
    color = "#c4ffe6"

    # postavlja ime, verziju i zadatak stemera
    def __init__(self):
        super().__init__()
        self.name = "pystemmer"
        self.version = version("PyStemmer")
        self.stemmer = None
        self._lock = threading.Lock()

    # pravi Snowball stemer za srpski
    def load_model(self) -> None:
        self.stemmer = Stemmer.Stemmer("serbian")
        self.is_loaded = True

    # vraća stem jedne reči
    def process_token(self, word: str) -> ProcessedToken:
        with self._lock:
            stem = self.stemmer.stemWord(word.lower())
        return ProcessedToken(word=word, stem=stem)

    # stemuje listu reči odjednom i meri vreme
    def process_batch(self, words: List[str]) -> List[ProcessedToken]:
        with self._lock:
            stems = self.stemmer.stemWords([w.lower() for w in words])
        return [ProcessedToken(word=w, stem=s) for w, s in zip(words, stems)]
