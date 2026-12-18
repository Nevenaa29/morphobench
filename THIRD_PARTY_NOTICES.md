# Third-party notices

This project vendors data/logic from two published Serbian/Croatian stemmers,
per the thesis's baseline model selection (poglavlje 4.3). Both are used with
attribution as required by their licenses. Because the Milošević port contains
GPL-3.0 code, the project as a whole is distributed under the GNU General Public
License v3.0 (see `LICENSE`); the LGPL-3.0 Ljubešić–Pandžić port is compatible
with it. Both licenses require keeping the notices below.

## Milošević stemmer (`services/stemmer_milosevic.py`)

- **Source**: https://github.com/nikolamilosevic86/SerbianStemmer
  (`StemmerByNikola.py`)
- **Author**: Nikola Milošević, University of Manchester
- **License**: GNU General Public License v3.0
- **Citation**: Milošević, N. (2012). *Stemmer for Serbian language.*
  arXiv:1209.4471.
- **What was copied**: the suffix-rule table and irregular-verb lexicon
  (`_RULES`, `_IRREGULAR`), extracted programmatically (via `ast.literal_eval`
  on the original source) to guarantee an exact, typo-free copy, preserving
  the original entries and their order.
- **What was changed**: tokenization (delegated to this project's
  `BaseNLPService`) and reversal of the original's diacritic-to-digraph
  transliteration on the output stem, for comparability with the other
  services. The rule-matching logic itself is unmodified.

## Ljubešić–Pandžić stemmer (`services/stemmer_ljubesic.py`)

- **Source**: "Simple stemmer for Croatian v0.1" (`Croatian_stemmer.py` +
  `rules.txt` + `transformations.txt`). The original page
  (http://nlp.ffzg.hr/resources/tools/stemmer-for-croatian/) is no longer
  online; the code is available in the SCStemmers project,
  https://github.com/vukbatanovic/SCStemmers
- **Authors**: Nikola Ljubešić and Ivan Pandžić
- **License**: GNU Lesser General Public License v3.0
- **Citation**: Ljubešić, N., Boras, D. & Kubelka, O. (2007). *Retrieving
  Information in Croatian: Building a Simple and Efficient Rule-Based
  Stemmer.* Digital Information and Heritage, pp. 313–320.
- **What was copied**: `rules.txt` and `transformations.txt`
  (`services/lexicons/ljubesic_pandzic/`) verbatim; the stemming algorithm
  (`istakniSlogotvornoR` / `imaSamoglasnik` / `transformiraj` / `korjenuj`)
  ported line-for-line to Python 3 (the original targets Python 2).
- **What was changed**: file I/O and the CLI entry point were removed in
  favor of `BaseNLPService`; the regex/vowel-check logic is unmodified.

Full license texts are available at the source URLs above
(GPL-3.0: https://www.gnu.org/licenses/gpl-3.0.html,
LGPL-3.0: https://www.gnu.org/licenses/lgpl-3.0.html).

## Chart.js (`static/js/vendor/chart.umd.js`)

- **Source**: https://www.chartjs.org (v4.4.4, downloaded from cdn.jsdelivr.net)
- **License**: MIT (`static/js/vendor/chart.LICENSE.md`)
- **Use**: charts in the dashboard. The file is vendored unmodified so the
  dashboard works without internet access.

## Python dependencies

FastAPI, SQLAlchemy, Uvicorn, psutil, Locust, PyStemmer and CLASSLA are
installed from PyPI (see `requirements.txt` / `requirements.lock.txt`) and
keep their own licences; none of their code is copied into this repository.
CLASSLA additionally downloads its pretrained Serbian models
(`classla.download('sr')`) under the licence published with those models.

Stanza (Apache-2.0, https://stanfordnlp.github.io/stanza/) is installed the same
way. Its Serbian models (UD Serbian-SET: tokenizer, POS tagger, lemmatizer and the
fastText embeddings the tagger uses, about 330 MB) come from
https://huggingface.co/stanfordnlp/stanza-sr (Apache-2.0) via
`stanza.download('sr', processors='tokenize,pos,lemma')`; they are not stored in
this repository.

`scripts/verify_stemmer_ports.py` downloads the two reference stemmers (Milosevic's
`StemmerByNikola.py`, GPL 3.0, and Ljubesic and Pandzic's `Croatian_stemmer.py`,
LGPL 3.0) into `data/raw/` only to compare their output with this project's ports;
they are not vendored and not part of the repository.

## Data

- **UD Serbian-SET** (`data/raw/*.conllu`, `data/ud_sr_set_test.*`) -- Universal
  Dependencies treebank of Serbian (SETimes.SR, Batanovic, Ljubesic, Samardzic,
  Erjavec), https://github.com/UniversalDependencies/UD_Serbian-SET, licence
  CC BY-SA 4.0. `data/ud_sr_set_test.txt` is the plain text of its test split and
  `.gold.json` its words, parts of speech and lemmas; the stems in that file are
  derived by `scripts/import_gold.py`, not part of the treebank.
- **srWaC 1.1** (`data/srwac_*.txt`) -- Serbian web corpus (Ljubesic, Klubicka),
  CLARIN.SI, http://hdl.handle.net/11356/1063, licence CC BY-SA 4.0. The
  `srwac_*` files are filtered subsets of its first part (surface forms only);
  they are not committed, `scripts/prepare_datasets.py` recreates them.
