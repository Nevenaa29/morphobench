# Ova ruta vraća rezultate testova opterećenja.

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from models.database import LoadTestRun, get_db
from models.schemas import LoadTestOut

router = APIRouter(prefix="/api", tags=["loadtests"])


# vraća rezultate testova opterećenja
@router.get("/loadtests", response_model=List[LoadTestOut])
def list_load_tests(
    model: Optional[str] = Query(None, description="Filter po nazivu modela"),
    db: Session = Depends(get_db),
) -> List[LoadTestRun]:
    query = db.query(LoadTestRun)
    if model:
        query = query.filter(LoadTestRun.model_name == model)
    return query.order_by(LoadTestRun.model_name, LoadTestRun.users, LoadTestRun.id).all()
