# Šablon za novi lematizator.
# Kopiraj fajl pod novim imenom (bez _ na početku), izmeni klasu i ponovo pokreni server.

import re
from typing import List

from services.base import Analysis, LemmatizerPlugin

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


class TemplateLemmatizer(LemmatizerPlugin):
    name = "template_lemmatizer"
    label = "Template lemmatizer"
    version = "0.1"

    # ovde se učitava model
    def load(self) -> None:
        self._lemmas = {"kuće": "kuća", "kući": "kuća", "kuću": "kuća", "bila": "biti", "su": "biti", "je": "biti"}

    # ovde se piše analiza teksta i vraćaju leme
    def analyze(self, text: str) -> List[List[Analysis]]:
        sentences = []
        for sentence in _SENTENCE_END.split(text.strip()):
            tokens = [
                Analysis(word=w, lemma=self._lemmas.get(w.lower(), w.lower()))
                for w in _TOKEN.findall(sentence)
            ]
            if tokens:
                sentences.append(tokens)
        return sentences
