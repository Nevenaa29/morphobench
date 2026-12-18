# Ovaj fajl priprema okruženje za testove.
# Svaka sesija dobija svoju privremenu bazu i svoju kopiju foldera data.

import os
import shutil
import tempfile
from pathlib import Path

_PROJECT_DATA = Path(__file__).resolve().parent.parent / "data"
_TMP = Path(tempfile.mkdtemp(prefix="morphobench_test_"))
_TMP_DATA = _TMP / "data"
_TMP_DATA.mkdir()

for name in ("sample_sr.txt", "sample_sr.gold.json", "no_gold_sample.txt"):
    shutil.copy(_PROJECT_DATA / name, _TMP_DATA / name)

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["MORPHOBENCH_DATA_DIR"] = str(_TMP_DATA)
os.environ["MORPHOBENCH_PRELOAD"] = "0"
os.environ["MORPHOBENCH_UPLOAD_DIR"] = str(_TMP / "uploaded")


# briše privremene fajlove kada se testovi završe
def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)


import pytest  # noqa: E402


# pravi privremenu bazu za svaki test
@pytest.fixture(scope="session", autouse=True)
def _database():
    from models.database import init_db

    init_db()
