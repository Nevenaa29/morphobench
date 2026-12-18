# Ovaj fajl povezuje Stanza lematizator sa sistemom.
# Stanza, kao i CLASSLA, sama deli tekst na rečenice.

import threading
from typing import List

import stanza

from services.base import BaseNLPService, ProcessedToken


class StanzaService(BaseNLPService):
    supported_tasks = frozenset({"lemma"})
    label = "Stanza"
    color = "#bea1f7"
    speed_class = "slow"

    # postavlja ime, verziju i zadatak Stanza modela
    def __init__(self, lang: str = "sr"):
        super().__init__()
        self.name = "stanza"
        self.version = stanza.__version__
        self.lang = lang
        self.nlp = None
        self._lock = threading.Lock()

    # učitava Stanza model
    def load_model(self) -> None:
        self.nlp = stanza.Pipeline(
            self.lang,
            processors="tokenize,pos,lemma",
            download_method=None,
            use_gpu=False,
            verbose=False,
        )
        self.is_loaded = True

    # obrađuje jednu reč
    def process_token(self, word: str) -> ProcessedToken:
        with self._lock:
            doc = self.nlp(word)
        token = doc.sentences[0].words[0]
        return ProcessedToken(word=word, lemma=_lemma_of(token), pos=token.upos, msd=token.xpos)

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
                        lemma=_lemma_of(token),
                        pos=token.upos,
                        msd=token.xpos,
                        sentence_id=sentence_id,
                    )
                )
        return results


# vraća lemu reči, a ako je nema, samu reč
def _lemma_of(word) -> str:
    return word.lemma if word.lemma is not None else word.text
