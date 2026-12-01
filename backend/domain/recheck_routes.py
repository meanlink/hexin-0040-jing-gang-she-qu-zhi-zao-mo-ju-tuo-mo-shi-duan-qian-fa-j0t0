from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.recheck import ConfirmForm, confirm_recheck, current_reservation, request_recheck

router = APIRouter(prefix="/loads", tags=["Recheck roster"])


@router.post("/{ref}/recheck")
def book_recheck(ref: str, user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return request_recheck(conn, ref, user["username"])


@router.post("/{ref}/recheck/confirm")
def confirm_slot(ref: str, form: ConfirmForm, user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return confirm_recheck(conn, ref, form, user["username"])


@router.get("/{ref}/recheck")
def recheck_detail(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return current_reservation(conn, ref)
