# data/

A dataset is a plain-text file `data/<name>.txt`, one sentence per line. Any
such file can be used as `dataset_name` in an experiment (see `GET /api/datasets`).
If `data/<name>.gold.json` exists next to it, experiments on it are also scored
for accuracy and their errors are analysed.

| File | What it is |
|---|---|
| `ud_sr_set_test.txt`, `ud_sr_set_test.gold.json` | **The gold standard.** Test split of UD Serbian-SET: 520 sentences, 7,315 annotated nouns / verbs / adjectives / pronouns (details below). Use it for accuracy and per-POS error analysis. |
| `ud_sr_set_full.txt`, `ud_sr_set_full.gold.json` | The whole UD Serbian-SET (train + dev + test: 4,384 sentences, 62,530 annotated words) as a gold dataset, for the three **rule-based stemmers only** (they are not trained, so there is no leakage). CLASSLA and Stanza must not be scored on it: their training data include, or may include, the train portion (Stanza's models are built on this very treebank). Its results match the test split closely (PyStemmer 79.4% / 80.3%, Ljubešić-Pandžić 83.4% / 84.5%, Milošević 49.4% / 49.8%). |
| `srwac_100k.txt`, `srwac_1m.txt`, `srwac_10m.txt`, `srwac_manifest.json` | **Scale corpora.** The first 100K / 1M / 10M word tokens of the cleaned srWaC 1.1 (nested: the 1M file starts with the 100K file). No gold standard: for speed, throughput, memory and scaling only. The `.txt` files are not committed; the manifest (source, filters, counts, SHA-256) is. |
| `raw/` | Downloaded UD Serbian-SET CoNLL-U files and the reference stemmers used by `scripts/verify_stemmer_ports.py` (not committed). |
| `audit/stem_sample.tsv` | 298 gold entries (a 300-entry sample of 100 N, 100 V, 50 A, 50 P, two entries dropped) with the hand-annotated correct stem in `manual_stem`; see `scripts/manual_audit.py` (`stems-score`). Its stems were copied into both `ud_sr_set_*.gold.json` files, except one row with an obvious typo (id 151). |
| `sample_sr.txt`, `sample_sr.gold.json`, `no_gold_sample.txt` | Small hand-written fixtures the **tests** use. `sample_sr.gold.json` is a 41-word placeholder (its verb stems are cut at the root, `igrala` -> `igr`), not a gold standard -- do not quote accuracy from it. |
| `synthetic_100k.txt`, `synthetic_1m.txt`, `synthetic_10m.txt` | Shuffled, repeated sentences of `sample_sr.txt` (`scripts/make_synthetic_corpus.py`, not committed). Superseded by the srWaC corpora; only valid for speed and memory. |

## How the files are made

```bash
python scripts/fetch_corpora.py
python scripts/import_gold.py data/raw/sr_set-ud-test.conllu --dataset ud_sr_set_test
python scripts/import_gold.py data/raw/sr_set-ud-train.conllu data/raw/sr_set-ud-dev.conllu data/raw/sr_set-ud-test.conllu --dataset ud_sr_set_full
python scripts/prepare_datasets.py "https://www.clarin.si/repository/xmlui/bitstream/handle/11356/1063/srWaC1.1.01.xml.gz?sequence=3&isAllowed=y"
```

The last command streams the first part of srWaC (683 MB) and stops once 10M
tokens are collected, so only about a tenth of it is transferred.

## The gold standard: what is manual and what is derived

Words, parts of speech and lemmas are the manual UD annotation. UPOS is mapped
to the four categories the thesis evaluates: NOUN and PROPN -> N, VERB and AUX
-> V, ADJ -> A, PRON and DET -> P. Everything else (prepositions, conjunctions,
adverbs, numerals, punctuation) is not scored.

**UD has no stems**, so `gold_stem` is derived from the lemma by
`derive_stem` in `scripts/import_gold.py`:

* the stem is the longest common prefix of the word form and its lemma;
* verbs keep their thematic vowel: `igrala`, `igraju`, `igrati` -> `igra`
  (rule-based Serbian stemmers stop there, so `igr` is not the expected answer);
* a noun, adjective or pronoun form that reaches its whole lemma loses the lemma's final
  vowel: `kuća`, `kućama` -> `kuć`;
* a fleeting vowel is removed from the lemma when the form itself shows it: `matičnim`
  (lemma `matičan`) -> `matičn`, `dobra` (lemma `dobar`) -> `dobr`. Without this, 341
  entries (253 of them adjectives) got a stem that is wrong in every inflected form;
* verbs whose lemma ends in `-ći` (`reći`, `moći`, `postići`) have **no gold stem**
  (`null`): `rekao`, `mogu`, `postigli` do not share the infinitive's stem and the lemma
  does not reveal it. These 127 entries are left out of stem scoring (they still count
  for lemma scoring), except 4 of them that got a hand-annotated stem, so stemmers are scored on
  7,192 words and CLASSLA on all 7,315;
* if form and lemma share fewer than two letters (`je` / `biti`, `će` / `hteti`, `se` /
  `sebe`) the whole word is the stem. This affects 791 entries, mostly auxiliaries and
  clitics (`je` alone is 364);
* 140 tokens containing a non-word character (`auto-put`) are left out, because the
  stemmers split them into two words and they could not be matched back to their entry.

The two corrections were added after the first import, when the error table of a stemmer
run showed that many "errors" were errors of the derivation: with the first version,
adjectives scored 60% (PyStemmer) and 63% (Ljubešić-Pandžić); with the fleeting-vowel
correction 80% and 83%. The criterion is linguistic (the form proves the vowel is
absent), not fitted to any stemmer: it helped Snowball and Ljubešić-Pandžić and lowered
Milošević's adjective score (47.8% -> 38.5%), which cuts more than the gold assumes.

On top of the derivation, the stems of the hand-checked sample in `audit/stem_sample.tsv` replace the derived ones
(36 entries of the test split changed). Of 297 usable rows the derived stem agreed with the hand-annotated one
in 87.9% (nouns 96.9%, verbs 79.0%, adjectives 87.8%, pronouns 88.0%).

This is still an approximation. It does not model other alternations (`ulazak` / `ulaska`,
`građanin` / `građani`), plural infixes (`tim` / `timovi`) or irregular verbs outside `-ći`.
Stem accuracy against it is a rough guide, the same for every model, not an exact
measurement. Lemma accuracy (CLASSLA) is scored against the manual lemmas and is not
affected.

Stanza's Serbian models are built on the UD Serbian-SET treebank; Stanza's usual practice is to train
on the train split, which would make the test split held-out data for it and 94.7% a fair figure. That
was not checked against the model's documentation.

CLASSLA's lemmatiser uses inflectional lexicons and more training data than UD alone (its
README says so). Whether any of that overlaps with this test split has not been checked, so
treat its high lemma accuracy as possibly optimistic.

A treebank's `# text` line can disagree with its own tokens: in the train split one sentence reads
`rođen1968` for the tokens `rođen` and `1968`, so `rođen` never appears as a word of its own and
would stall the in-order matching of everything after it. `import_gold.py` therefore drops such
entries one by one (one word in the whole treebank; none in the test split) and reports the count.

The scorer matches gold entries to the model's word stream in order
(`evaluation/accuracy.py`). `import_gold.py` checks that every entry can be reached that
way for a stemmer-style tokenisation, and the runs on `ud_sr_set_test` scored every
entry that has a gold value for the task (7,192 for stems, 7,315 for lemmas).

## How the srWaC corpora are cleaned

`scripts/prepare_datasets.py` reads the vertical format (surface form, lower-case form,
lemma, MSD per line; `<g/>` marks "no space") and keeps only the surface forms. Before a
sentence counts towards a tier it must pass: paragraph language marked Serbian; 3 to 80
word tokens; no Cyrillic letters, control characters, backslashes, URLs or e-mail
addresses; not a repeat of an earlier sentence. Counts of dropped sentences are printed
and stored in `srwac_manifest.json`. A "token" is a run of word characters (`\w+`), the
same unit the API counts, so `auto-put` is two tokens and punctuation is not counted;
CLASSLA additionally counts punctuation, so its tokens-per-second is not the same count.

The run recorded in the manifest read 540,071 sentences of `srWaC1.1.01.xml.gz` and kept 494,222 for the
10M tier; it dropped 37,084 as too short, 3,288 as too long, 2,650 as noise and 2,826 as
repeats. The tiers hold 100,008 / 1,000,007 / 10,000,028 word tokens.

srWaC was crawled from the .rs domain in 2014 and contains ijekavian and ekavian text, web
boilerplate and some sentence-splitting errors that the filters do not remove.
