from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.racks import current_load, rack

MoldForm = Literal["simple", "detailed"]


class LoadForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    load_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    rack_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    mold_form: MoldForm
    units: int = Field(ge=1, le=12)
    loaded_at: AwareDatetime


def load(conn, ref, *, lock=False):
    sql = "SELECT * FROM rack_loads WHERE load_ref=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Mock mold load not found")
    return row


def put_away(conn, form, actor):
    unit = rack(conn, form.rack_code, lock=True)
    if current_load(conn, form.rack_code):
        raise DomainError(409, "This rack remains occupied until an independent release is signed")
    if form.units > unit["unit_capacity"]:
        raise DomainError(409, "This mock mold load exceeds the rack's slot capacity")
    if form.loaded_at > datetime.now(timezone.utc):
        raise DomainError(409, "The mock loading timestamp cannot be in the future")
    if conn.execute(
        """SELECT 1 FROM rack_release_signs s JOIN rack_loads l USING (load_ref)
           JOIN mock_observations o ON (s.check_ref,s.load_ref)=(o.check_ref,o.load_ref)
           WHERE l.rack_code=%s AND o.sensed_at>%s LIMIT 1""", (form.rack_code, form.loaded_at),
    ).fetchone():
        raise DomainError(409, "The fixture start predates the previous simulated clearing check")
    return conn.execute(
        """INSERT INTO rack_loads (load_ref,rack_code,mold_form,units,loaded_at,loaded_by)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.load_ref, form.rack_code, form.mold_form, form.units, form.loaded_at, actor),
    ).fetchone()


def phase(conn, ref, updated):
    return conn.execute(
        "UPDATE rack_loads SET phase=%s WHERE load_ref=%s RETURNING *", (updated, ref),
    ).fetchone()
