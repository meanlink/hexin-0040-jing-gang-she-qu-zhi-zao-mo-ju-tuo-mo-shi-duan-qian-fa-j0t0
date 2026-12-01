from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.loads import load
from domain.projections import projection
from domain.timelines import HistoryForm, append, snapshot

router = APIRouter(tags=["Simulated timelines and projections"])


@router.get("/history")
def list_history(limit: int = Query(40, ge=1, le=200), _user=Depends(allow())):
    with transaction() as conn:
        return snapshot(conn, limit)


@router.post("/history", status_code=201)
def add_history(form: HistoryForm, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return append(conn, form)


@router.get("/loads/{ref}/forecast")
def forecast_detail(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return projection(conn, ref)


@router.post("/loads/{ref}/forecast", status_code=202)
def start_forecast(ref: str, _user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        load(conn, ref)
        return enqueue(conn, "fit_virtual_waiting_time", {"load_ref": ref})
