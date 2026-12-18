# Ovaj fajl sadrži sva podešavanja aplikacije.
# Vrednosti se čitaju iz promenljivih okruženja, a ako ih nema, uzimaju se podrazumevane.

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Settings:
    APP_NAME: str = "Morphobench API"
    VERSION: str = "1.0.0"

    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'morphobench.db').as_posix()}")
    DATA_DIR: Path = Path(os.getenv("MORPHOBENCH_DATA_DIR", BASE_DIR / "data"))

    WORKERS: int = int(os.getenv("MORPHOBENCH_WORKERS", "1"))

    CHUNK_CHARS: int = int(os.getenv("MORPHOBENCH_CHUNK_CHARS", "20000"))

    MAX_STORED_RESULTS: int = int(os.getenv("MORPHOBENCH_MAX_STORED_RESULTS", "100000"))

    PRELOAD_MODELS: bool = os.getenv("MORPHOBENCH_PRELOAD", "1") != "0"

    MODELS: str = os.getenv("MORPHOBENCH_MODELS", "")

    PLUGIN_DIR: str = os.getenv("MORPHOBENCH_PLUGIN_DIR", "")

    # dodavanje modela kroz dashboard je uključeno; za isključivanje postavi MORPHOBENCH_ALLOW_UPLOAD=0
    ALLOW_UPLOAD: bool = os.getenv("MORPHOBENCH_ALLOW_UPLOAD", "1") != "0"
    UPLOAD_DIR: Path = Path(os.getenv("MORPHOBENCH_UPLOAD_DIR", BASE_DIR / "services" / "plugins" / "uploaded"))
    MAX_UPLOAD_CHARS: int = 100_000


settings = Settings()
