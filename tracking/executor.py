# Ovaj fajl sadrži red poslova i radnika.
# Eksperiment se stavi u red, a radnik ga izvršava u pozadini.

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Set

from config import settings
from tracking.runner import run_experiment

_executor = ThreadPoolExecutor(max_workers=max(1, settings.WORKERS), thread_name_prefix="experiment")
_lock = threading.Lock()
_active: Set[str] = set()


# stavlja eksperiment u red za obradu
def submit(experiment_id: str) -> bool:
    with _lock:
        if experiment_id in _active:
            return False
        _active.add(experiment_id)

    # izvršava eksperiment i na kraju oslobađa mesto u redu
    def _job() -> None:
        try:
            run_experiment(experiment_id)
        finally:
            with _lock:
                _active.discard(experiment_id)

    _executor.submit(_job)
    return True


# proverava da li eksperiment čeka ili se izvršava
def is_active(experiment_id: str) -> bool:
    with _lock:
        return experiment_id in _active
