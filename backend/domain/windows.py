from datetime import timedelta

from pydantic import AwareDatetime, BaseModel

from core.errors import DomainError
from domain.loads import load, phase
from domain.projections import projection

RETRY_SPACING = timedelta(minutes=30)


class WindowForm(BaseModel):
    booked_for: AwareDatetime


def latest_window(conn, ref):
    return conn.execute(
        """SELECT w.*,o.check_ref,o.sensed_at,o.outcome FROM mock_check_windows w
           LEFT JOIN mock_observations o ON o.window_id=w.id
           WHERE w.load_ref=%s ORDER BY w.round_no DESC LIMIT 1""", (ref,),
    ).fetchone()


def schedule(conn, ref, form, actor):
    placement = load(conn, ref, lock=True)
    if placement["phase"] not in ("occupied", "held"):
        raise DomainError(409, "An occupied or held rack must have no current check reservation")
    current = projection(conn, ref)
    prior = latest_window(conn, ref)
    if prior is None:
        if not current["window_starts"] <= form.booked_for <= current["window_ends"]:
            raise DomainError(409, "The initial check must be booked inside the model's advisory window")
        round_no = 1
    else:
        next_bound = prior["sensed_at"] + RETRY_SPACING
        if form.booked_for < next_bound:
            raise DomainError(409, "Hold a 30-minute simulated gap after an unsuccessful check")
        round_no = prior["round_no"] + 1
    row = conn.execute(
        """INSERT INTO mock_check_windows (load_ref,round_no,booked_for,booked_by)
           VALUES (%s,%s,%s,%s) RETURNING *""", (ref, round_no, form.booked_for, actor),
    ).fetchone()
    return {"window": row, "load": phase(conn, ref, "check_reserved")}
