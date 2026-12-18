# Šablon za novi stemer.
# Kopiraj fajl pod novim imenom (bez _ na početku), izmeni klasu i ponovo pokreni server.

from services.base import StemmerPlugin


class TemplateStemmer(StemmerPlugin):
    name = "template_stemmer"
    label = "Template stemmer"
    version = "0.1"
    color = "#0f766e"

    _SUFFIXES = ("ama", "ima", "om", "em", "u", "a", "e", "i", "o")

    # ovde se učitavaju pravila ili tabele
    def load(self) -> None:
        self._suffixes = sorted(self._SUFFIXES, key=len, reverse=True)

    # ovde se piše stemovanje jedne reči
    def stem_word(self, word: str) -> str:
        w = word.lower()
        for suffix in self._suffixes:
            if w.endswith(suffix) and len(w) - len(suffix) >= 3:
                return w[: -len(suffix)]
        return w
