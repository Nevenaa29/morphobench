# Morphobench

Skalabilan klijent-server sistem za evaluaciju NLP modela u produkcionim uslovima: poredi
pravilima zasnovane stemere sa neuronskim lematizatorima za srpski jezik po tačnosti, brzini,
potrošnji resursa i ponašanju pod opterećenjem.

| Model (`model_name`) | Vrsta | Zadatak | Poreklo |
|---|---|---|---|
| `pystemmer` | pravila | stem | Snowball „serbian“ stemer (2009; izveden iz Ljubešić–Pandžić stemera) preko PyStemmer-a. Nije Keselj–Šipka. |
| `milosevic` | pravila | stem | Milošević (2012), tabela sufiksa iz autorovog koda (GPL-3.0) |
| `ljubesic_pandzic` | pravila | stem | Ljubešić–Pandžić, autorova pravila (LGPL-3.0) |
| `classla` | neuronski (BiLSTM) | lemma + POS + MSD | CLASSLA, prilagođen južnoslovenskim jezicima |
| `stanza` | neuronski (BiLSTM) | lemma + POS + MSD | Stanza 1.14, model `sr/set` (UD Serbian-SET), Apache-2.0 |

Poreklo i licence preuzetog koda: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Sadržaj

1. [Brzi početak](#1-brzi-početak)
2. [Kako sistem radi](#2-kako-sistem-radi)
3. [API](#3-api)
4. [Metrike tačnosti](#4-metrike-tačnosti)
5. [Skripte](#5-skripte)
6. [Dodavanje novog modela](#6-dodavanje-novog-modela)
7. [Podešavanja](#7-podešavanja)
8. [Odluke i ograničenja](#8-odluke-i-ograničenja)
9. [Struktura projekta](#9-struktura-projekta)
10. [Licenca](#10-licenca)

---

## 1. Brzi početak

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -c "import classla; classla.download('sr')"                                  # jednom, ~840 MB
python -c "import stanza; stanza.download('sr', processors='tokenize,pos,lemma')"   # jednom, ~330 MB
python scripts/init_db.py
uvicorn main:app
```

| Adresa | Šta je |
|---|---|
| <http://127.0.0.1:8000/> | dashboard (tabovi: Eksperimenti, Detalji, Poređenje, Load testovi, Modeli) |
| <http://127.0.0.1:8000/docs> | Swagger UI |

Baza sa merenjima iz rada (`morphobench.db`, 454 MB) nije u repozitorijumu. Preuzmi `morphobench.db.zip` sa stranice **Releases**, raspakuj je u koren projekta (umesto pokretanja `scripts/init_db.py`) i dashboard prikazuje sve eksperimente iz rada.

Testovi: `pytest` (koriste privremenu bazu i kopiju `data/`, ne diraju pravu).

Pri startu se svi modeli učitavaju odmah (CLASSLA ~10 s); to se isključuje sa
`MORPHOBENCH_PRELOAD=0`.

## 2. Kako sistem radi

**Sinhrona obrada.** `POST /api/process` obrađuje kratak tekst jednim modelom.

**Eksperiment** = model + dataset → rezultati + metrike.
* Dataset je fajl `data/<naziv>.txt` (jedna rečenica po redu). Ako pored njega postoji
  `data/<naziv>.gold.json`, računa se i tačnost (ukupno i po N/V/A/P) i beleže se greške.
* Životni ciklus: `pending → running → completed / failed`.
* Dataset se čita i obrađuje u fragmentima (~20.000 karaktera, samo cele linije), pa i korpus od
  10M tokena staje u memoriju, a napredak se javlja posle svakog fragmenta.

**Asinhrona obrada.** `POST /api/process/async` stavlja ceo dataset u red i odmah vraća `job_id`;
`GET /api/jobs/{job_id}` vraća status, napredak i procenu ukupnog broja tokena. Posao *jeste*
eksperiment, pa su mu dostupne sve metrike i greške.

**Reprodukcija.** Uz svaki eksperiment se čuva otisak: SHA-256 dataseta i gold standarda, verzija
modela, veličina fragmenta, Python/OS/CPU/RAM i pun spisak paketa.
`python scripts/run_experiment.py --reproduce <id>` ponovo pokreće eksperiment i proverava da su
predikcije, tačnost i greške **identične** (vreme se samo prijavljuje).

## 3. API

| Metod i putanja | Namena |
|---|---|
| `GET /api/health` | provera da server radi |
| `GET /api/models`, `/api/models/details` | modeli; verzija, zadaci, vreme i memorija učitavanja |
| `GET /api/datasets` | dostupni datasetovi i da li imaju gold standard |
| `POST /api/process` | sinhrona obrada teksta |
| `POST /api/process/async`, `GET /api/jobs/{id}` | asinhrona obrada dataseta |
| `POST/GET /api/experiments`, `GET/DELETE /api/experiments/{id}` | eksperimenti (`sort`, `order`, `model`, `status`) |
| `POST /api/experiments/{id}/run` | (ponovo) pokreni |
| `GET …/{id}/results` | rezultati po tokenu (`page`, `limit`, `correct`) |
| `GET …/{id}/metrics` | tačnost, latencija, propusnost, CPU/RAM |
| `GET …/{id}/errors`, `…/errors/analysis` | greške i njihova analiza po kategorijama i sufiksima |
| `GET …/{id}/system-metrics`, `…/{id}/parameters` | CPU/RAM po sekundi; otisak za reprodukciju |
| `POST /api/compare` | poređenje 2+ eksperimenata (`winner_speed`, `winner_accuracy`) |
| `GET /api/loadtests` | rezultati Locust merenja |
| `GET /api/models/admin`, `GET /api/models/templates/{kind}`, `POST /api/models/upload`, `DELETE /api/models/{name}` | dodavanje i uklanjanje modela (vidi [6.2](#62-dodavanje-kroz-dashboard-tab-modeli)) |

## 4. Metrike tačnosti

* **Tačnost** (ukupno i po N/V/A/P) uz **95% interval poverenja** (bootstrap po rečenicama, fiksno
  seme, pa ponovljen eksperiment daje isti interval). Stemer se meri prema izvedenom gold stemu,
  CLASSLA i Stanza prema ručnim lemama.
* **Paice indeksi** (`evaluation/conflation.py`):
  * **UI** (razdvojeni oblici iste reči) i **OI** (spojene različite reči); 0 = savršeno.
  * Trebaju samo leme, ne stemovi, pa ne zavise od izvođenja stema i uporedivi su za stemere i
    lematizatore.
  * OI je po prirodi mali (u imeniocu su svi parovi reči), pa ga dashboard prikazuje u ·10⁻⁵.
  * Oba indeksa zavise od veličine rečnika (isti stemer ima manji OI na celom UD-u nego na test
    podeli), pa se porede samo modeli na istom skupu.
  * Formule su pisane po sećanju na Paice (1994) i još nisu proverene prema originalu.
* **Provera portova.** Milošević i Ljubešić–Pandžić su provereni prema autorskom kodu
  (`scripts/verify_stemmer_ports.py`): isti stem za svih 30.582 različite reči iz `ud_sr_set_test`
  i `srwac_100k`.

## 5. Skripte

### Eksperimenti

```bash
# svaki model × svaki dataset
python scripts/run_experiment.py --model pystemmer classla --dataset sample_sr synthetic_100k
python scripts/run_experiment.py --reproduce exp_20260919_a1b2c3
python scripts/run_experiment.py --model classla --dataset srwac_10m        # ~80 min
```

### Podaci (detalji u [`data/README.md`](data/README.md))

```bash
python scripts/fetch_corpora.py                         # UD Serbian-SET (CoNLL-U) u data/raw/
python scripts/import_gold.py data/raw/sr_set-ud-test.conllu --dataset ud_sr_set_test
python scripts/prepare_datasets.py "<URL ili putanja do srWaC1.1.01.xml.gz>"   # srwac_100k / 1m / 10m
python scripts/import_gold.py gold.tsv --dataset ime    # gold standard iz TSV tabele (mentorov)
python scripts/make_synthetic_corpus.py                 # samo za testove i stariji rad: synthetic_*
```

### Provera rezultata

```bash
python scripts/check_model.py                           # ugovor za svaki plugin u services/plugins/ (--all: i ugrađeni modeli)
python scripts/verify_stemmer_ports.py                  # Milošević i Ljubešić–Pandžić naspram autorskog koda, reč po reč
python scripts/manual_audit.py stems                    # list za ručnu proveru izvedenih stemova (pa: stems-score)
python scripts/manual_audit.py lemmas                   # list za ručnu proveru lema CLASSLA/Stanza na srWaC-u (pa: lemmas-score)
```

### Load testovi

Jedan uvicorn proces, model × broj istovremenih korisnika:

```bash
python scripts/run_load_tests.py --dataset srwac_1m     # 5 modela × 1/50/100 korisnika × 30 s
python scripts/run_load_tests.py --models classla --users 1 10 50 --duration 20 --replace
```

## 6. Dodavanje novog modela

Novi model je **jedan fajl** u `services/plugins/`. Nema registracije, nema izmena u ruti, bazi,
dashboardu ni skriptama: sistem ga sam nađe, učita, proveri i prikaže (naziv, boja, grafikoni,
eksperimenti, load testovi, ponovljena merenja). Gold standard i metrike se ne diraju: tačnost,
interval poverenja, Paice indeksi i analiza grešaka dobijaju se automatski.

### 6.1. Korak po korak

1. Kopiraj šablon: `services/plugins/_template_stemmer.py` (pravila, reč → stem) ili
   `_template_lemmatizer.py` (neuronski/kontekstualni, tekst → leme) u `moj_model.py`
   (bez `_` na početku).
2. Promeni `name`, `label`, `version` i napiši `stem_word(word)` odnosno `analyze(text)`.
3. Proveri: `python scripts/check_model.py moj_model`, pa pokreni server.

**Isti ulaz i izlaz za svaki model** (to je ono što modele čini uporedivim):

| | Stemer (`StemmerPlugin`) | Lematizator (`LemmatizerPlugin`) |
|---|---|---|
| Ti pišeš | `stem_word(word: str) -> str` | `analyze(text: str) -> [[Analysis(word, lemma, pos?, msd?)]]` |
| Ulaz | jedna reč, onako kako piše u tekstu | ceo sirov tekst (kontekst je cilj) |
| Izlaz sistema | `ProcessedToken(word, stem)` po reči | `ProcessedToken(word, lemma, pos, msd, sentence_id)` po tokenu |
| Tokenizacija | uvek `\w+` (interpunkcija se odbacuje), radi je okvir | sopstvena, ali `word` mora biti izvorni oblik, istim redosledom |

**Šta okvir radi umesto tebe:** tokenizaciju, merenje vremena po tokenu, bravu oko modela koji nije
thread-safe (`thread_safe = True` je isključuje), izgradnju rezultata i `sentence_id`. Registar meri
vreme i memoriju učitavanja.

**Ugovor** (`services/contract.py`) odbija plugin koji:
* menja oblik reči (poravnanje sa gold standardom bi tiho stalo),
* vraća prazan stem ili lemu,
* nije determinističan (reprodukcija bi pala),
* puca na praznom ili ćiriličnom tekstu,
* nema `version`.

Pokvaren plugin se izostavi sa razlogom (`GET /api/models` → `failed`), ostali modeli rade.

### 6.2. Dodavanje kroz dashboard (tab „Modeli“)

Isti plugin fajl može da se doda i bez pristupa disku i bez restarta. Opcija je **uključena po
difoltu**, a isključuje se postavljanjem promenljive na 0 pri pokretanju:

```bash
set MORPHOBENCH_ALLOW_UPLOAD=0        # PowerShell: $env:MORPHOBENCH_ALLOW_UPLOAD="0"
uvicorn main:app
```

U tabu „Modeli“ se preuzme šablon i otpremi popunjen fajl. Server ga uveze i proveri ugovorom, pa
je model, ako prođe, odmah dostupan za eksperimente. Otpremljeni fajlovi čuvaju se u
`services/plugins/uploaded/` i mogu se ukloniti iz istog taba (završeni eksperimenti ostaju u bazi).

**Bezbednost.** Otpremljeni fajl je Python kod koji se izvršava u serveru, bez izolacije. Provera
ugovora kaže da li se model ponaša ispravno, a ne da li je kod bezopasan. Zato se zahtev prihvata
samo sa istog računara (adresa klijenta i `Host` moraju biti lokalni) i uz zaglavlje
`X-Morphobench-Upload`, koje stranica sa drugog sajta ne može da pošalje. Dodavanje je namenjeno
pouzdanom kodu na lokalnoj mašini.

## 7. Podešavanja

Sva podešavanja se čitaju iz promenljivih okruženja (`config.py`).

| Promenljiva | Podrazumevano | Šta radi |
|---|---|---|
| `DATABASE_URL` | SQLite `morphobench.db` | baza podataka |
| `MORPHOBENCH_DATA_DIR` | `data/` | folder sa datasetovima |
| `MORPHOBENCH_WORKERS` | `1` | broj radnika u redu poslova |
| `MORPHOBENCH_CHUNK_CHARS` | `20000` | veličina fragmenta pri obradi dataseta |
| `MORPHOBENCH_MAX_STORED_RESULTS` | `100000` | najviše redova rezultata u bazi po eksperimentu |
| `MORPHOBENCH_PRELOAD` | `1` | `0` = modeli se ne učitavaju pri startu |
| `MORPHOBENCH_MODELS` | svi | npr. `pystemmer,moj_model`: učitava samo navedene (štedi vreme i RAM; svi modeli žive u istom procesu) |
| `MORPHOBENCH_PLUGIN_DIR` | – | dodatni folder za plugine |
| `MORPHOBENCH_ALLOW_UPLOAD` | `1` | `0` = isključuje dodavanje modela kroz dashboard |
| `MORPHOBENCH_UPLOAD_DIR` | `services/plugins/uploaded/` | gde se čuvaju otpremljeni modeli |

Model može da ima `speed_class = "slow"`, što određuje da se u `repeat_measurements.py` ponavlja ređe.

## 8. Odluke i ograničenja

### Arhitektura

* **Red poslova bez Celery/Redis.** `tracking/executor.py` je pool niti sa podrazumevano jednim
  radnikom: posao čeka kao `pending`, izvršava ga radnik, klijent prati napredak. Uputstvo
  eksplicitno dozvoljava niti umesto Celery-ja, a Redis na Windows-u traži WSL/Docker.
  `run_experiment(id)` ne zavisi od pool-a, pa se može umotati u Celery task. Jedan radnik znači
  da se eksperimenti ne izvršavaju istovremeno, pa ne kvare jedan drugom merenje CPU-a.
* **Nit-bezbednost.** PyStemmer, CLASSLA i Stanza su iza brave (nisu garantovano reentrantni); zato
  CLASSLA i Stanza pod opterećenjem obrađuje zahteve jedan po jedan, a skaliranje znači više procesa.
* **Prekinuti eksperimenti.** Ako se server zaustavi usred rada, eksperiment bi ostao „u toku“ ili
  „na čekanju“ zauvek; pri sledećem startu se takvi eksperimenti označavaju kao neuspeli (sa
  objašnjenjem) i mogu se pokrenuti ponovo.
* **Ograničenje redova u bazi.** Iznad `MORPHOBENCH_MAX_STORED_RESULTS` (100.000) čuvaju se samo
  prvi tokeni i reči iz gold standarda; metrike uvek pokrivaju *sve* tokene.

### Šta se tačno meri

* **Latencija.** U eksperimentu je to *latencija paketa* (vreme modela za jedan fragment) i prosek
  po tokenu; nijedna se ne meri po zahtevu. Latencija zahteva pod opterećenjem (medijana, p95, p99)
  dolazi iz Locust merenja (`/api/loadtests`).
* **Memorija.** `memory_avg_mb` je RSS celog procesa, koji hosti *sve* modele. Memorija samog modela
  (`model_memory_mb`) meri se kao porast RSS-a pri učitavanju; ne uključuje biblioteke učitane
  ranije (npr. torch).
* **Tokenizacija se razlikuje po porodici modela.** Stemeri: samo reči (`\w+`), interpunkcija se
  odbacuje. CLASSLA: sopstvena tokenizacija, interpunkcija ostaje kao tokeni (75 nasuprot 64 tokena
  na uzorku). Zato „tokena/s“ nije potpuno isto brojanje kod svih modela.
* **GPU** kolone postoje, ali se pune samo ako `torch` prijavi CUDA uređaj (nije slučaj na ovoj
  mašini).

### Podaci

* **Gold standard** je UD Serbian-SET (test podela, `ud_sr_set_test`): reči, POS i leme su ručna UD
  anotacija, ali **UD nema stemove**, pa se `gold_stem` *izvodi iz leme*:
  * najduži zajednički prefiks oblika i leme;
  * glagoli zadržavaju tematski samoglasnik (`igrala` → `igra`);
  * nestalo *a* se uklanja iz leme kad ga sam oblik dokazuje (`matičnim` → `matičn`);
  * glagoli na `-ći` (`reći`, `moći`) nemaju gold stem i ne boduju se za stem (stemeri: 7.192 reči,
    CLASSLA: 7.315; za 4 takva glagola postoji ručni stem);
  * ostale alternacije (`ulazak`/`ulaska`) nisu modelovane, pa je tačnost stemera orijentaciona,
    ista za sve modele; tačnost lema (CLASSLA) nije zahvaćena.

  Pun opis izvođenja: [`data/README.md`](data/README.md).
* **Korpusi `srwac_*`** su prvih N tokena očišćenog srWaC 1.1 i **nemaju gold standard**: služe za
  brzinu, memoriju i skaliranje, ne za tačnost.
* **`sample_sr` i `synthetic_*`** ostaju samo kao testni fixture i stariji rad.

## 9. Struktura projekta

```
main.py                     FastAPI aplikacija, dashboard na /
config.py                   podešavanja (env promenljive MORPHOBENCH_*)
models/                     SQLAlchemy šema (6 tabela), Pydantic šeme
routes/                     process, jobs, experiments, compare, datasets, loadtests, models
services/                   BaseNLPService, StemmerPlugin/LemmatizerPlugin, ugovor (contract.py), registry,
                            5 modela; plugins/ = novi modeli (šabloni _template_*.py)
tracking/                   runner, executor, experiments, reproduce, datasets,
                            resource_monitor, environment
evaluation/                 accuracy (gold aligner, intervali poverenja), conflation (Paice UI/OI),
                            error_analysis, load_test (Locust)
scripts/                    run_experiment, run_load_tests, make_synthetic_corpus,
                            prepare_datasets, import_gold, fetch_corpora, verify_stemmer_ports,
                            manual_audit, check_model, init_db, repeat_measurements
static/                     dashboard (HTML/CSS/JS + Chart.js)
data/                       datasetovi i gold standard
tests/                      pytest
```

## 10. Licenca

Autor: Nevena Pešić. Projekat je objavljen pod licencom GNU General Public License v3.0 (fajl `LICENSE`),
jer sadrži preuzeta pravila Miloševićevog stemera (GPL-3.0). Poreklo i licence preuzetog koda i podataka
(Milošević GPL-3.0, Ljubešić–Pandžić LGPL-3.0, Chart.js MIT, UD Serbian-SET i srWaC CC BY-SA 4.0):
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
