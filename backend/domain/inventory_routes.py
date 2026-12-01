from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain.loads import LoadForm, load, put_away
from domain.racks import RackForm, current_load, rack, register, stockroom

router = APIRouter(tags=["Cooling rack occupancy"])


@router.get("/racks")
def list_racks(limit: int = Query(40, ge=1, le=100), _user=Depends(allow())):
    with transaction() as conn:
        return stockroom(conn, limit)


@router.get("/racks/{code}")
def rack_detail(code: str, _user=Depends(allow())):
    with transaction() as conn:
        item = rack(conn, code)
        occupying = current_load(conn, code)
        return {**item, "available": occupying is None, "current_load": occupying}


@router.post("/racks", status_code=201)
def create_rack(form: RackForm, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return register(conn, form)


@router.get("/loads/{ref}")
def load_detail(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return load(conn, ref)


@router.post("/loads", status_code=201)
def load_rack(form: LoadForm, user=Depends(allow("operator"))):
    with transaction() as conn:
        return put_away(conn, form, user["username"])
