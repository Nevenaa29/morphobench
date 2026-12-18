# Ovaj fajl čuva spisak učitanih modela.
# Po imenu modela vraća objekat koji ga obrađuje.

import importlib
import importlib.util
import inspect
import logging
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import psutil

from config import settings
from services.base import BaseNLPService
from services.contract import check_service

logger = logging.getLogger(__name__)

_BUILTIN: Dict[str, Tuple[str, str]] = {
    "pystemmer": ("services.stemmer_pystemmer", "PyStemmerService"),
    "milosevic": ("services.stemmer_milosevic", "MiloševićStemmerService"),
    "ljubesic_pandzic": ("services.stemmer_ljubesic", "LjubešićPandžićStemmerService"),
    "classla": ("services.lemmatizer_classla", "ClasslaService"),
    "stanza": ("services.lemmatizer_stanza", "StanzaService"),
}
_PLUGIN_DIR = Path(__file__).parent / "plugins"

_registry: Dict[str, BaseNLPService] = {}
_failures: Dict[str, str] = {}
_sources: Dict[str, Path] = {}
_mutate = threading.Lock()

# pravi ugrađene modele i beleži one koji ne mogu da se naprave
def _builtin_candidates(builtin: Dict[str, Tuple[str, str]], failures: Dict[str, str]) -> Dict[str, BaseNLPService]:
    candidates: Dict[str, BaseNLPService] = {}
    for name, (module_name, class_name) in builtin.items():
        try:
            candidates[name] = getattr(importlib.import_module(module_name), class_name)()
        except Exception as exc:
            logger.warning("Model '%s' could not be created; excluded from the registry.", name, exc_info=True)
            failures[name] = f"{type(exc).__name__}: {exc}"
    return candidates


# nalazi fajlove sa dodatnim modelima
def _plugin_files(plugin_dirs: Iterable[Path]) -> List[Path]:
    files: List[Path] = []
    for directory in plugin_dirs:
        if directory.is_dir():
            files.extend(p for p in sorted(directory.glob("*.py")) if not p.name.startswith("_"))
    return files

# učitava fajl i pravi sve modele iz njega
def _services_in_file(path: Path) -> List[BaseNLPService]:
    spec = importlib.util.spec_from_file_location(f"morphobench_plugin_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    classes = [
        obj for obj in vars(module).values()
        if inspect.isclass(obj) and issubclass(obj, BaseNLPService) and obj.__module__ == module.__name__ and not inspect.isabstract(obj)
    ]
    if not classes:
        raise ValueError("no BaseNLPService subclass (use StemmerPlugin or LemmatizerPlugin) found in the file")
    return [cls() for cls in classes]


# pravi dodatne modele i beleži one koji ne rade
def _plugin_candidates(plugin_dirs: Iterable[Path], taken: Iterable[str], failures: Dict[str, str]) -> Dict[str, BaseNLPService]:
    candidates: Dict[str, BaseNLPService] = {}
    taken = set(taken)
    for path in _plugin_files(plugin_dirs):
        try:
            for service in _services_in_file(path):
                if service.name in taken or service.name in candidates:
                    raise ValueError(f"model name '{service.name}' is already taken")
                candidates[service.name] = service
                _sources[service.name] = path
        except Exception as exc:
            logger.warning("Plugin file %s rejected.", path.name, exc_info=True)
            failures[f"plugin:{path.name}"] = f"{type(exc).__name__}: {exc}"
    return candidates


# učitava jedan model, meri šta košta i proverava ugovor
def _load(name: str, service: BaseNLPService, is_plugin: bool) -> Optional[str]:
    process = psutil.Process()
    rss_before = process.memory_info().rss
    started = time.perf_counter()
    try:
        service.load_model()
    except Exception as exc:
        logger.warning("Model '%s' failed to load; excluded from the registry.", name, exc_info=True)
        return f"load failed -- {type(exc).__name__}: {exc}"
    service.load_seconds = time.perf_counter() - started
    service.load_memory_mb = max(0.0, (process.memory_info().rss - rss_before) / (1024 * 1024))
    if is_plugin:
        problems = check_service(service)
        if problems:
            logger.warning("Plugin model '%s' breaks the contract; excluded: %s", name, "; ".join(problems))
            return "contract: " + "; ".join(problems)
    return None


# pravi spisak modela od ugrađenih i dodatnih
def _build_registry(
    builtin: Optional[Dict[str, Tuple[str, str]]] = None,
    plugin_dirs: Optional[Iterable[Path]] = None,
    only: Optional[Iterable[str]] = None,
) -> Dict[str, BaseNLPService]:
    failures: Dict[str, str] = {}
    builtin = _BUILTIN if builtin is None else builtin
    if plugin_dirs is None:
        plugin_dirs = [_PLUGIN_DIR, settings.UPLOAD_DIR] + ([Path(settings.PLUGIN_DIR)] if settings.PLUGIN_DIR else [])
    if only is None:
        only = [n.strip() for n in settings.MODELS.split(",") if n.strip()]
    only = set(only)

    wanted_builtin = {n: v for n, v in builtin.items() if not only or n in only}
    candidates = _builtin_candidates(wanted_builtin, failures)
    plugins = _plugin_candidates(plugin_dirs, builtin.keys(), failures)
    plugin_names = set(plugins)
    candidates.update({n: s for n, s in plugins.items() if not only or n in only})

    services: Dict[str, BaseNLPService] = {}
    for name, service in candidates.items():
        problem = _load(name, service, name in plugin_names)
        if problem:
            failures[name] = problem
            continue
        services[name] = service
    _failures.clear()
    _failures.update(failures)
    return services


# pravi spisak modela samo prvi put
def _ensure_loaded() -> None:
    if not _registry:
        _registry.update(_build_registry())


# vraća model po imenu
def get_service(model_name: str) -> BaseNLPService:
    _ensure_loaded()
    if model_name not in _registry:
        raise KeyError(model_name)
    return _registry[model_name]


# vraća imena dostupnih modela
def available_models() -> List[str]:
    _ensure_loaded()
    return list(_registry.keys())


# vraća razloge zbog kojih neki model nije učitan
def failures() -> Dict[str, str]:
    _ensure_loaded()
    return dict(_failures)


# proverava da li je model ugrađen
def is_builtin(name: str) -> bool:
    return name in _BUILTIN


# proverava da li je model dodat kroz dashboard
def is_uploaded(name: str) -> bool:
    path = _sources.get(name)
    return path is not None and path.parent.resolve() == Path(settings.UPLOAD_DIR).resolve()


# dodaje modele iz otpremljenog fajla u spisak
def add_uploaded(path: Path) -> List[str]:
    _ensure_loaded()
    with _mutate:
        try:
            services = _services_in_file(path)
        except Exception as exc:
            raise ValueError(f"{type(exc).__name__}: {exc}") from exc
        names = [s.name for s in services]
        for name in names:
            if name in _BUILTIN or name in _registry or names.count(name) > 1:
                raise ValueError(f"model name '{name}' is already taken")
        for service in services:
            problem = _load(service.name, service, True)
            if problem:
                raise ValueError(f"{service.name}: {problem}")
        for service in services:
            _sources[service.name] = path
            _registry[service.name] = service
        _failures.pop(f"plugin:{path.name}", None)
        return names


# uklanja otpremljeni model i briše njegov fajl
def remove_uploaded(name: str) -> None:
    with _mutate:
        if not is_uploaded(name):
            raise KeyError(name)
        path = _sources[name]
        for other in [n for n, p in _sources.items() if p == path]:
            _registry.pop(other, None)
            _sources.pop(other, None)
        path.unlink(missing_ok=True)


# vraća modele koji su u istom fajlu kao dati model
def models_in_same_file(name: str) -> List[str]:
    path = _sources.get(name)
    return [n for n, p in _sources.items() if p == path] if path else [name]
