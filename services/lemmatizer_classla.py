# Ovaj fajl povezuje CLASSLA lematizator sa sistemom.
# CLASSLA sam deli tekst na rečenice, pa dobija ceo tekst.

import threading
from typing import List

import classla

from services.base import BaseNLPService, ProcessedToken


class ClasslaService(BaseNLPService):
    supported_tasks = frozenset({"lemma"})
    label = "CLASSLA"
    color = "#ff3483"
    speed_class = "slow"

    # postavlja ime, verziju i zadatak CLASSLA modela
    def __init__(self, lang: str = "sr"):
        super().__init__()
        self.name = "classla"
        self.version = classla.__version__
        self.lang = lang
        self.nlp = None
        self._lock = threading.Lock()

    # učitava CLASSLA model
    def load_model(self) -> None:
        self.nlp = classla.Pipeline(self.lang, processors="tokenize,pos,lemma")
        self.is_loaded = True

    # obrađuje jednu reč
    def process_token(self, word: str) -> ProcessedToken:
        with self._lock:
            doc = self.nlp(word)
        token = doc.sentences[0].words[0]
        return ProcessedToken(word=word, lemma=token.lemma, pos=token.upos, msd=token.xpos)

    # obrađuje ceo tekst i vraća leme
    def process_text(self, text: str) -> List[ProcessedToken]:
        with self._lock:
            doc = self.nlp(text)
        results = []
        for sentence_id, sentence in enumerate(doc.sentences):
            for token in sentence.words:
                results.append(
                    ProcessedToken(
                        word=token.text,
                        lemma=token.lemma,
                        pos=token.upos,
                        msd=token.xpos,
                        sentence_id=sentence_id,
                    )
                )
        return results
