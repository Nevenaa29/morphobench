# Ovaj fajl sadrži pomoćne funkcije za testove.

import time

from tracking import executor


# čeka da se eksperiment završi
def wait_until_finished(client, experiment_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        body = client.get(f"/api/experiments/{experiment_id}").json()
        if body["status"] in ("completed", "failed") and not executor.is_active(experiment_id):
            return body
        time.sleep(0.05)
    raise TimeoutError(f"Experiment {experiment_id} did not finish within {timeout_s}s")
