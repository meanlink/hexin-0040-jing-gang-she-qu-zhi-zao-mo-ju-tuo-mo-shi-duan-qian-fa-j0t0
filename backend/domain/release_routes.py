from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.observations import CheckForm, history, observe
from domain.signs import ReleaseForm, release, slip
from domain.windows import WindowForm, schedule

router = APIRouter(prefix="/loads", tags=["Mock clearance and rack release"])


@router.post("/{ref}/book-window", status_code=201)
def reserve_check(ref: str, form: WindowForm, user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return schedule(conn, ref, form, user["username"])


@router.get("/{ref}/observations")
def check_history(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return history(conn, ref)


@router.post("/{ref}/observations", status_code=201)
def record_check(ref: str, form: CheckForm, user=Depends(allow("operator"))):
    with transaction() as conn:
        return observe(conn, ref, form, user["username"])


@router.get("/{ref}/release")
def published_release(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return slip(conn, ref)


@router.post("/{ref}/release")
def sign_release(ref: str, form: ReleaseForm, user=Depends(allow("admin"))):
    with transaction() as conn:
        return release(conn, ref, form.check_ref, user["username"])
