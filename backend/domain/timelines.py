from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.loads import MoldForm

MAXIMUM_TIMELINES = 1000


class HistoryForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    trace_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    mold_form: MoldForm
    units: int = Field(ge=1, le=12)
    elapsed_minutes: int = Field(ge=5, le=3000)
    release_seen: bool


def append(conn, form):
    conn.execute("SELECT pg_advisory_xact_lock(824403)")
    count = conn.execute("SELECT count(*) AS n FROM simulated_timelines").fetchone()["n"]
    if count >= MAXIMUM_TIMELINES:
        raise DomainError(409, "The synthetic timeline ledger already has 1,000 entries")
    return conn.execute(
        """INSERT INTO simulated_timelines (trace_ref,mold_form,units,elapsed_minutes,release_seen)
           VALUES (%(trace_ref)s,%(mold_form)s,%(units)s,%(elapsed_minutes)s,%(release_seen)s)
           RETURNING *""", form.model_dump(),
    ).fetchone()


def snapshot(conn, limit=MAXIMUM_TIMELINES):
    return conn.execute(
        "SELECT * FROM simulated_timelines ORDER BY trace_ref LIMIT %s", (limit,),
    ).fetchall()
