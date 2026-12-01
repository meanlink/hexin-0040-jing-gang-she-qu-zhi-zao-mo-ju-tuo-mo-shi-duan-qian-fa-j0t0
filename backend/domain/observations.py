from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.loads import load, phase
from domain.windows import latest_window


class CheckForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    check_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    sensed_at: AwareDatetime
    outcome: Literal["still_binding", "clear_mock"]
    note: str = Field(min_length=8, max_length=240)


def observe(conn, ref, form, actor):
    placement = load(conn, ref, lock=True)
    if placement["phase"] != "check_reserved":
        raise DomainError(409, "A current check reservation is required to record a simulated reading")
    window = latest_window(conn, ref)
    if form.sensed_at < window["booked_for"]:
        raise DomainError(409, "The check predates its reserved simulation time")
    if form.sensed_at > datetime.now(timezone.utc):
        raise DomainError(409, "A simulated check cannot be logged in the future")
    record = conn.execute(
        """INSERT INTO mock_observations (check_ref,load_ref,window_id,sensed_at,outcome,note,operator)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.check_ref, ref, window["id"], form.sensed_at, form.outcome, form.note, actor),
    ).fetchone()
    conn.execute(
        """UPDATE recheck_reservations SET status='fulfilled'
           WHERE load_ref=%s AND round_no=%s AND status='confirmed'""",
        (ref, window["round_no"]),
    )
    state = "awaiting_release" if form.outcome == "clear_mock" else "held"
    return {"observation": record, "load": phase(conn, ref, state)}


def history(conn, ref):
    load(conn, ref)
    return conn.execute(
        """SELECT w.id AS window_id,w.round_no,w.booked_for,w.booked_by,
                  o.check_ref,o.sensed_at,o.outcome,o.note,o.operator
           FROM mock_check_windows w LEFT JOIN mock_observations o ON o.window_id=w.id
           WHERE w.load_ref=%s ORDER BY w.round_no""", (ref,),
    ).fetchall()
