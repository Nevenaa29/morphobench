# Ove rute dodaju i uklanjaju modele kroz dashboard.
# Upload je dozvoljen samo kada je uključen i samo sa ovog računara.

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from config import settings
from models.database import Experiment, SessionLocal
from models.schemas import ModelAdminOut, ModelUpload, ModelUploadResult
from services import registry
from tracking import executor

router = APIRouter(prefix="/api/models", tags=["models"])

UPLOAD_HEADER = "x-morphobench-upload"
_FILE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,40}\.py$")
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_TEMPLATES = {"stemmer": "_template_stemmer.py", "lemmatizer": "_template_lemmatizer.py"}
_TEMPLATE_DIR = Path(registry.__file__).parent / "plugins"


# proverava da li zahtev dolazi sa ovog računara
def _is_local(request: Request) -> bool:
    client = request.client.host if request.client else ""
    return client in _LOCAL_HOSTS and (request.url.hostname or "") in _LOCAL_HOSTS


# odbija zahtev ako upload nije dozvoljen
def _require_upload(request: Request) -> None:
    if not settings.ALLOW_UPLOAD:
        raise HTTPException(status_code=403, detail="Dodavanje modela kroz interfejs je isključeno (MORPHOBENCH_ALLOW_UPLOAD=0).")
    if not _is_local(request) or request.headers.get(UPLOAD_HEADER) != "1":
        raise HTTPException(status_code=403, detail="Modeli se mogu dodavati i uklanjati samo sa računara na kome server radi.")


# vraća spisak modela sa poreklom
@router.get("/admin", response_model=ModelAdminOut)
def overview(request: Request) -> dict:
    rows = []
    for name in registry.available_models():
        service = registry.get_service(name)
        origin = "builtin" if registry.is_builtin(name) else "uploaded" if registry.is_uploaded(name) else "plugin"
        rows.append({"name": name, "label": service.display_label(), "version": service.version, "tasks": sorted(service.supported_tasks), "origin": origin})
    return {"upload_enabled": settings.ALLOW_UPLOAD, "allowed_here": _is_local(request), "models": rows, "failed": registry.failures()}


# vraća šablon fajla za novi model
@router.get("/templates/{kind}")
def template(kind: str) -> FileResponse:
    if kind not in _TEMPLATES:
        raise HTTPException(status_code=404, detail="Nepoznat šablon (stemmer ili lemmatizer)")
    return FileResponse(_TEMPLATE_DIR / _TEMPLATES[kind], media_type="text/x-python", filename=f"moj_{'stemer' if kind == 'stemmer' else 'lematizator'}.py")


# prima fajl sa modelom, proverava ga i dodaje
@router.post("/upload", response_model=ModelUploadResult, status_code=201)
def upload(payload: ModelUpload, request: Request) -> dict:
    _require_upload(request)
    if not _FILE_PATTERN.match(payload.filename):
        raise HTTPException(status_code=422, detail="Naziv fajla: mala slova, cifre i donja crta, počinje slovom, nastavak .py (na primer moj_stemer.py).")
    if len(payload.source) > settings.MAX_UPLOAD_CHARS:
        raise HTTPException(status_code=413, detail=f"Fajl je prevelik (najviše {settings.MAX_UPLOAD_CHARS} znakova).")
    directory = Path(settings.UPLOAD_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / payload.filename
    try:
        with open(path, "x", encoding="utf-8", newline="") as f:
            f.write(payload.source)
    except FileExistsError:
        raise HTTPException(status_code=409, detail=f"Fajl '{payload.filename}' već postoji. Uklonite model ili promenite naziv fajla.")
    try:
        names = registry.add_uploaded(path)
    except ValueError as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Model nije prihvaćen. {exc}")
    return {"models": names}


# uklanja model koji je dodat kroz dashboard
@router.delete("/{name}", status_code=204)
def remove(name: str, request: Request) -> None:
    _require_upload(request)
    if not registry.is_uploaded(name):
        raise HTTPException(status_code=404, detail=f"'{name}' nije model dodat kroz interfejs.")
    db = SessionLocal()
    try:
        ids = [row.id for row in db.query(Experiment.id).filter(Experiment.model_name.in_(registry.models_in_same_file(name)))]
    finally:
        db.close()
    if any(executor.is_active(i) for i in ids):
        raise HTTPException(status_code=409, detail="Model se trenutno koristi u eksperimentu; sačekajte da se završi.")
    registry.remove_uploaded(name)
