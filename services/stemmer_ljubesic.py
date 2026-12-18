# Ovaj fajl sadrži Ljubešić–Pandžić stemer.
# Implementiran je prema algoritmu iz rada Ljubešića i saradnika.

import re
from pathlib import Path
from typing import List, Pattern, Tuple

from services.base import BaseNLPService, ProcessedToken

_LEXICON_DIR = Path(__file__).parent / "lexicons" / "ljubesic_pandzic"

_STOP = {
    "biti", "jesam", "budem", "sam", "jesi", "budeš", "si", "jesmo", "budemo",
    "smo", "jeste", "budete", "ste", "jesu", "budu", "su", "bih", "bijah",
    "bjeh", "bijaše", "bi", "bje", "bješe", "bijasmo", "bismo", "bjesmo",
    "bijaste", "biste", "bjeste", "bijahu", "biše", "bjehu", "bio", "bili",
    "budimo", "budite", "bila", "bilo", "bile", "ću", "ćeš", "će", "ćemo",
    "ćete", "želim", "želiš", "želi", "želimo", "želite", "žele", "moram",
    "moraš", "mora", "moramo", "morate", "moraju", "trebam", "trebaš",
    "treba", "trebamo", "trebate", "trebaju", "mogu", "možeš", "može",
    "možemo", "možete",
}


# označava slogotvorno r velikim slovom R
def _mark_syllabic_r(text: str) -> str:
    return re.sub(r"(^|[^aeiou])r($|[^aeiou])", r"\1R\2", text)


# proverava da li tekst ima samoglasnik
def _has_vowel(text: str) -> bool:
    return re.search(r"[aeiouR]", _mark_syllabic_r(text)) is not None


# učitava pravila za odsecanje nastavaka
def _load_rules() -> List[Pattern]:
    patterns = []
    with open(_LEXICON_DIR / "rules.txt", encoding="utf-8") as f:
        for line in f:
            osnova, nastavak = line.strip().split(" ", 1)
            patterns.append(re.compile(r"^(" + osnova + r")(" + nastavak + r")$"))
    return patterns


# učitava pravila za glasovne promene
def _load_transformations() -> List[Tuple[str, str]]:
    transformations = []
    with open(_LEXICON_DIR / "transformations.txt", encoding="utf-8") as f:
        for line in f:
            trazi, zamijeni = line.rstrip("\n").split("\t")
            transformations.append((trazi, zamijeni))
    return transformations


class LjubešićPandžićStemmerService(BaseNLPService):
    label = "Ljubešić–Pandžić"
    color = "#c1ff72"

    # postavlja ime, verziju i zadatak stemera
    def __init__(self):
        super().__init__()
        self.name = "ljubesic_pandzic"
        self.version = "0.1"
        self._rules: List[Pattern] = []
        self._transformations: List[Tuple[str, str]] = []

    # učitava pravila stemera
    def load_model(self) -> None:
        self._rules = _load_rules()
        self._transformations = _load_transformations()
        self.is_loaded = True

    # primenjuje glasovne promene na reč
    def _transform(self, word: str) -> str:
        for trazi, zamijeni in self._transformations:
            if word.endswith(trazi):
                return word[: -len(trazi)] + zamijeni
        return word

    # odseca nastavak i vraća koren reči
    def _root(self, word: str) -> str:
        for pattern in self._rules:
            match = pattern.match(word)
            if match is not None:
                candidate = match.group(1)
                if _has_vowel(candidate) and len(candidate) > 1:
                    return candidate
        return word

    # vraća stem jedne reči
    def process_token(self, word: str) -> ProcessedToken:
        lowered = word.lower()
        if lowered in _STOP:
            return ProcessedToken(word=word, stem=lowered)
        stem = self._root(self._transform(lowered))
        return ProcessedToken(word=word, stem=stem)
