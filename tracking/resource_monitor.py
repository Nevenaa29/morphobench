# Ovaj fajl meri CPU i RAM jednom u sekundi dok traje eksperiment.
# Radi u posebnoj niti.

import sys
import threading
import time
from typing import Optional

import psutil

from models.database import SessionLocal, SystemMetric


# vraća memoriju grafičke kartice ako postoji
def _gpu_memory_mb() -> Optional[float]:
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        return torch.cuda.memory_allocated() / (1024 * 1024)
    return None


class ResourceMonitor:
    # pamti eksperiment i razmak između uzoraka
    def __init__(self, experiment_id: str, interval_seconds: float = 1.0):
        self.experiment_id = experiment_id
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._process = psutil.Process()

    # pokreće nit koja meri
    def start(self) -> None:
        psutil.cpu_percent(interval=None)

        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # zaustavlja merenje
    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self._interval * 2)

    # ponavlja merenje dok se ne zaustavi
    def _run(self) -> None:
        while True:
            self._sample()
            if self._stop.wait(self._interval):
                break

    # uzima jedan uzorak CPU i RAM i upisuje ga u bazu
    def _sample(self) -> None:
        cpu = psutil.cpu_percent(interval=None)
        memory_mb = self._process.memory_info().rss / (1024 * 1024)
        db = SessionLocal()
        try:
            db.add(
                SystemMetric(
                    experiment_id=self.experiment_id,
                    cpu_percent=cpu,
                    memory_mb=memory_mb,
                    gpu_memory_mb=_gpu_memory_mb(),
                )
            )
            db.commit()
        finally:
            db.close()
