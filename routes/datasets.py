# Ova ruta vraća spisak dataseta iz foldera data.

from typing import List

from fastapi import APIRouter

from models.schemas import DatasetOut
from tracking.datasets import list_datasets

router = APIRouter(prefix="/api", tags=["datasets"])


# vraća spisak dataseta i da li imaju gold standard
@router.get("/datasets", response_model=List[DatasetOut])
def get_datasets() -> List[dict]:
    return list_datasets()
