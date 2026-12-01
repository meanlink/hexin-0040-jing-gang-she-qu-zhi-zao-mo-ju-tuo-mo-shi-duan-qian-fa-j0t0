"""Recheck roster for loads still binding after a simulated check.

A held load keeps its stored forecast curve and derives a conditional
quantile window (clearance exceeds the last reading). The room roster seats
on-shift quarter-hour slots inside that window, at least thirty minutes
after the last reading. One attendant per room means one active recheck per
room and quarter-hour. Unconfirmed reservations may move when the roster
reruns; confirmed ones keep their slot, and a moved slot no longer accepts
confirmation. Loads that do not fit waitlist with a reason. The roster is
deterministic and runs inside the request transaction, so a retry after an
interruption never double-books a slot.
"""
from datetime import timedelta, timezone

from pydantic import AwareDatetime, BaseModel

from core.config import RECHECK_SHIFT_END_HOUR, RECHECK_SHIFT_START_HOUR
from core.errors import DomainError
from domain.loads import load, phase
from domain.projections import projection
from domain.racks import rack
from domain.weibull import conditional_window_minutes
from domain.windows import latest_window

RETRY_SPACING = timedelta(minutes=30)
QUARTER = timedelta(minutes=15)
SHIFT_START_HOUR = RECHECK_SHIFT_START_HOUR
SHIFT_END_HOUR = RECHECK_SHIFT_END_HOUR
ROOM_LOCK_KEY = 884302
PARKED_REASON = "awaiting_roster_rerun"


class ConfirmForm(BaseModel):
    slot_at: AwareDatetime


def ceil_quarter(moment):
    moment = moment.astimezone(timezone.utc)
    truncated = moment.replace(second=0, microsecond=0)
    if truncated < moment:
        truncated += timedelta(minutes=1)
    return truncated + timedelta(minutes=(-truncated.minute) % 15)


def on_shift(moment):
    return SHIFT_START_HOUR <= moment.hour < SHIFT_END_HOUR


def slot_candidates(start, end):
    """On-shift quarter-hour marks between start and end, inclusive."""
    slot = ceil_quarter(start)
    while slot <= end:
        if on_shift(slot):
            yield slot
        slot += QUARTER


def lock_room(conn, room):
    conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (ROOM_LOCK_KEY, room))


def current_reservation(conn, ref):
    load(conn, ref)
    booking = conn.execute(
        """SELECT * FROM recheck_reservations WHERE load_ref=%s
           ORDER BY round_no DESC LIMIT 1""", (ref,),
    ).fetchone()
    if booking is None:
        raise DomainError(404, "No recheck reservation for this load")
    return booking


def conditional_window(conn, ref, placement, sensed_at):
    current = projection(conn, ref)
    elapsed = (sensed_at - placement["loaded_at"]).total_seconds() / 60
    low, high = conditional_window_minutes(
        (current["log_scale_intercept"], current["unit_coefficient"], current["form_coefficient"]),
        current["weibull_shape"], placement, elapsed,
    )
    return (placement["loaded_at"] + timedelta(minutes=low),
            placement["loaded_at"] + timedelta(minutes=high))


def waitlist_reason(booking, effective_start):
    if effective_start > booking["window_end"]:
        return "gap_extends_beyond_window"
    if next(slot_candidates(effective_start, booking["window_end"]), None) is None:
        return "no_shift_quarter_in_window"
    return "room_slots_taken"


def schedule_room(conn, room):
    """Reseat every unconfirmed reservation of the room, maximizing bookings."""
    rows = conn.execute(
        """SELECT * FROM recheck_reservations
           WHERE (load_ref, round_no) IN (
               SELECT load_ref, max(round_no) FROM recheck_reservations
               WHERE room=%s GROUP BY load_ref)
             AND status IN ('scheduled','waitlisted','confirmed')
           ORDER BY load_ref, round_no
           FOR UPDATE""", (room,),
    ).fetchall()
    movable = [row for row in rows if row["status"] != "confirmed"]
    taken = {row["slot_at"] for row in rows if row["status"] == "confirmed"}
    for row in movable:  # park before reseating so the room-slot index never trips
        if row["status"] == "scheduled":
            conn.execute(
                """UPDATE recheck_reservations
                   SET slot_at=NULL, status='waitlisted', wait_reason=%s
                   WHERE load_ref=%s AND round_no=%s""",
                (PARKED_REASON, row["load_ref"], row["round_no"]),
            )
    movable.sort(key=lambda row: (row["window_end"], row["not_before"], row["load_ref"]))
    for row in movable:
        start = max(row["window_start"], row["not_before"])
        slot = next((s for s in slot_candidates(start, row["window_end"]) if s not in taken), None)
        if slot is None:
            conn.execute(
                """UPDATE recheck_reservations
                   SET slot_at=NULL, status='waitlisted', wait_reason=%s
                   WHERE load_ref=%s AND round_no=%s""",
                (waitlist_reason(row, start), row["load_ref"], row["round_no"]),
            )
        else:
            taken.add(slot)
            conn.execute(
                """UPDATE recheck_reservations
                   SET slot_at=%s, status='scheduled', wait_reason=NULL
                   WHERE load_ref=%s AND round_no=%s""",
                (slot, row["load_ref"], row["round_no"]),
            )


def request_recheck(conn, ref, actor):
    placement = load(conn, ref, lock=True)
    if placement["phase"] != "held":
        raise DomainError(409, "Only a held load with a still-binding reading joins the recheck roster")
    last = latest_window(conn, ref)
    start, end = conditional_window(conn, ref, placement, last["sensed_at"])
    not_before = last["sensed_at"] + RETRY_SPACING
    unit = rack(conn, placement["rack_code"])
    lock_room(conn, unit["room"])
    conn.execute(
        """INSERT INTO recheck_reservations
               (load_ref, round_no, room, window_start, window_end, not_before,
                requested_by, status, wait_reason)
           VALUES (%s,%s,%s,%s,%s,%s,%s,'waitlisted',%s)
           ON CONFLICT (load_ref, round_no) DO UPDATE SET
               room=EXCLUDED.room, window_start=EXCLUDED.window_start,
               window_end=EXCLUDED.window_end, not_before=EXCLUDED.not_before,
               requested_by=EXCLUDED.requested_by, requested_at=now()""",
        (ref, last["round_no"] + 1, unit["room"], start, end, not_before, actor, PARKED_REASON),
    )
    schedule_room(conn, unit["room"])
    return {"reservation": current_reservation(conn, ref), "load": placement}


def confirm_recheck(conn, ref, form, actor):
    placement = load(conn, ref, lock=True)
    unit = rack(conn, placement["rack_code"])
    lock_room(conn, unit["room"])
    booking = conn.execute(
        """SELECT * FROM recheck_reservations WHERE load_ref=%s
           ORDER BY round_no DESC LIMIT 1 FOR UPDATE""", (ref,),
    ).fetchone()
    if booking is None:
        raise DomainError(404, "No recheck reservation for this load")
    if booking["status"] == "confirmed":
        if booking["slot_at"] == form.slot_at:
            return {"reservation": booking, "load": placement}
        raise DomainError(409, "The recheck is already confirmed for a different slot")
    if booking["status"] == "waitlisted":
        raise DomainError(409, "The recheck is waitlisted and has no slot to confirm")
    if booking["status"] != "scheduled":
        raise DomainError(409, "The recheck round is already observed")
    if booking["slot_at"] != form.slot_at:
        raise DomainError(409, "The reserved slot moved; confirm the current slot")
    if placement["phase"] != "held":
        raise DomainError(409, "The load is not waiting for a recheck")
    booking = conn.execute(
        """UPDATE recheck_reservations
           SET status='confirmed', confirmed_by=%s, confirmed_at=now()
           WHERE load_ref=%s AND round_no=%s RETURNING *""",
        (actor, ref, booking["round_no"]),
    ).fetchone()
    conn.execute(
        """INSERT INTO mock_check_windows (load_ref, round_no, booked_for, booked_by)
           VALUES (%s,%s,%s,%s)""",
        (ref, booking["round_no"], booking["slot_at"], actor),
    )
    return {"reservation": booking, "load": phase(conn, ref, "check_reserved")}
