# Testovi za osnovnu klasu modela.
# Proveravaju merenje vremena i deljenje teksta na reči.

from services.base import BaseNLPService, ProcessedToken


class _UppercaseStemmer(BaseNLPService):
    # ništa ne učitava, služi samo za test
    def load_model(self) -> None:
        self.is_loaded = True

    # vraća reč velikim slovima kao stem
    def process_token(self, word: str) -> ProcessedToken:
        return ProcessedToken(word=word, stem=word.upper())


# proverava da se meri vreme svake reči
def test_process_batch_times_each_token():
    service = _UppercaseStemmer()
    service.load_model()

    results = service.process_batch(["kuća", "kućama"])

    assert [r.stem for r in results] == ["KUĆA", "KUĆAMA"]
    assert all(r.processing_time_ms >= 0 for r in results)


# proverava da se tekst deli na reči
def test_process_text_tokenizes_on_word_boundaries():
    service = _UppercaseStemmer()
    service.load_model()

    results = service.process_text("kuća je bila velika")

    assert [r.word for r in results] == ["kuća", "je", "bila", "velika"]


# proverava da se interpunkcija ne lepi za reči
def test_process_text_drops_punctuation_instead_of_gluing_it_to_words():
    service = _UppercaseStemmer()
    service.load_model()

    results = service.process_text("Kuća je bila velika, i stara.")

    assert [r.word for r in results] == ["Kuća", "je", "bila", "velika", "i", "stara"]
