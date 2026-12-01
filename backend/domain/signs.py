from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.loads import load, phase
from domain.windows import latest_window


class ReleaseForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    check_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")


def slip(conn, ref):
    load(conn, ref)
    record = conn.execute("SELECT * FROM rack_release_signs WHERE load_ref=%s", (ref,)).fetchone()
    if record is None:
        raise DomainError(404, "Rack has no release signature")
    return record


def release(conn, ref, check_ref, actor):
    placement = load(conn, ref, lock=True)
    if placement["phase"] == "released":
        recent = slip(conn, ref)
        if recent["check_ref"] == check_ref:
            return {"signature": recent, "load": placement}
    if placement["phase"] != "awaiting_release":
        raise DomainError(409, "An unsigned passing check must precede rack release")
    current = latest_window(conn, ref)
    if current["outcome"] != "clear_mock" or current["check_ref"] != check_ref:
        raise DomainError(409, "Sign the latest passing observation for this load")
    recorded = conn.execute(
        """INSERT INTO rack_release_signs (load_ref,check_ref,signed_by)
           VALUES (%s,%s,%s) RETURNING *""", (ref, check_ref, actor),
    ).fetchone()
    return {"signature": recorded, "load": phase(conn, ref, "released")}
