# Ove rute obrađuju kratak tekst izabranim modelom.
# Tu je i spisak modela koji su dostupni.

import time

from fastapi import APIRouter, HTTPException

from models.schemas import ModelInfo, ProcessRequest, ProcessResponse, TokenResult
from services.registry import available_models, failures, get_service

router = APIRouter(prefix="/api", tags=["process"])


# vraća imena modela koji su dostupni
@router.get("/models")
def list_models() -> dict:
    return {"models": available_models(), "failed": failures()}


# vraća verziju, boju, zadatke i cenu učitavanja svakog modela
@router.get("/models/details", response_model=list[ModelInfo])
def model_details() -> list:
    return [
        ModelInfo(
            name=name,
            version=get_service(name).version,
            tasks=sorted(get_service(name).supported_tasks),
            label=get_service(name).display_label(),
            color=get_service(name).display_color(),
            speed_class=get_service(name).speed_class,
            load_seconds=get_service(name).load_seconds,
            load_memory_mb=get_service(name).load_memory_mb,
        )
        for name in available_models()
    ]


# obrađuje kratak tekst izabranim modelom
@router.post("/process", response_model=ProcessResponse)
def process_text(request: ProcessRequest) -> ProcessResponse:
    try:
        service = get_service(request.model)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Nepoznat model: '{request.model}'")

    if request.task not in service.supported_tasks:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Model '{request.model}' ne podržava zadatak '{request.task}' "
                f"(podržava: {sorted(service.supported_tasks)})."
            ),
        )

    start = time.perf_counter()
    results = service.process_text(request.text)
    total_time_ms = (time.perf_counter() - start) * 1000

    tokens = [
        TokenResult(
            word=r.word,
            stem=r.stem,
            lemma=r.lemma,
            pos=r.pos,
            msd=r.msd,
            processing_time_ms=r.processing_time_ms,
        )
        for r in results
    ]

    return ProcessResponse(
        tokens=tokens,
        total_time_ms=total_time_ms,
        model=request.model,
        token_count=len(tokens),
    )
