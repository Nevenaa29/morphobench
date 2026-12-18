# Ovaj fajl hvata otisak okruženja (sistem i verzije paketa).
# Čuva se uz svaki eksperiment radi ponovljivosti.

import platform
import sys
from importlib.metadata import distributions

import psutil


# vraća spisak instaliranih paketa i verzija
def _pip_freeze() -> list:
    packages = {}
    for dist in distributions():
        name = dist.metadata["Name"]
        if name:
            packages[name.lower()] = f"{name}=={dist.version}"
    return [packages[key] for key in sorted(packages)]


# pravi otisak okruženja (sistem, python i paketi)
def capture_environment_fingerprint() -> dict:
    return {
        "python_version": sys.version.split()[0],
        "os": f"{platform.system()} {platform.release()}",
        "cpu_model": platform.processor(),
        "cpu_count": psutil.cpu_count(logical=True),
        "ram_total_gb": round(psutil.virtual_memory().total / (1024**3), 2),
        "packages": _pip_freeze(),
    }
