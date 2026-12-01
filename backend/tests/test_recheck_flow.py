"""Integration tests for the recheck roster against a real PostgreSQL."""
from datetime import datetime, timedelta, timezone
from math import ceil, log, log1p
from threading import Barrier, Thread

import pytest

from core.db import transaction
from core.errors import DomainError
from domain import recheck
from domain.observations import CheckForm, observe
from domain.projections import estimate, projection
from domain.recheck import ConfirmForm, confirm_recheck, current_reservation, request_recheck
from domain.seed import seed
from domain.signs import release
from domain.windows import WindowForm, schedule

UTC = timezone.utc
ETA = 120.0
SHAPE = 2.0


def make_load(conn, ref, rack_code, loaded_at, units=6, mold_form="simple"):
    return conn.execute(
        """INSERT INTO rack_loads (load_ref,rack_code,mold_form,units,loaded_at,loaded_by)
           VALUES (%s,%s,%s,%s,%s,'operator') RETURNING *""",
        (ref, rack_code, mold_form, units, loaded_at),
    ).fetchone()


def make_projection(conn, ref, eta=ETA, shape=SHAPE):
    earliest = max(1, ceil(eta * (-log1p(-0.65)) ** (1 / shape)))
    latest = max(1, ceil(eta * (-log1p(-0.85)) ** (1 / shape)))
    conn.execute(
        """INSERT INTO release_projections
           (load_ref,timeline_fingerprint,observed_events,right_censored,weibull_shape,
            log_scale_intercept,unit_coefficient,form_coefficient,negative_log_likelihood,
            earliest_min,latest_min)
           VALUES (%s,%s,10,10,%s,%s,0,0,0,%s,%s)""",
        (ref, "0" * 64, shape, log(eta), earliest, latest),
    )


def hold_load(conn, ref, rack_code, loaded_at, booked_at, sensed_at, eta=ETA, shape=SHAPE):
    """Drive a load to held: create, project, book the first check, record still_binding."""
    make_load(conn, ref, rack_code, loaded_at)
    make_projection(conn, ref, eta, shape)
    schedule(conn, ref, WindowForm(booked_for=booked_at), "operator")
    observe(conn, ref, CheckForm(check_ref=f"CHK-{ref}-1", sensed_at=sensed_at,
                                 outcome="still_binding",
                                 note="first mock check still binding"), "operator")


def reservation(conn, ref):
    return conn.execute(
        """SELECT * FROM recheck_reservations WHERE load_ref=%s
           ORDER BY round_no DESC LIMIT 1""", (ref,),
    ).fetchone()


def active_slot_counts(conn):
    return conn.execute(
        """SELECT room, slot_at, count(*) AS n FROM recheck_reservations
           WHERE status IN ('scheduled','confirmed') GROUP BY room, slot_at""",
    ).fetchall()


def test_recheck_lifecycle_rounds_two_and_three():
    now = datetime.now(UTC)
    loaded = now - timedelta(minutes=300)
    sensed = loaded + timedelta(minutes=140)
    with transaction() as conn:
        hold_load(conn, "LOAD-A", "RACK-T01", loaded, booked_at=sensed, sensed_at=sensed)

        booking = request_recheck(conn, "LOAD-A", "operator")["reservation"]
        assert booking["round_no"] == 2 and booking["status"] == "scheduled"
        window_start_min = (booking["window_start"] - loaded).total_seconds() / 60
        window_end_min = (booking["window_end"] - loaded).total_seconds() / 60
        assert window_start_min == pytest.approx(186.3262, abs=1e-3)
        assert window_end_min == pytest.approx(216.6068, abs=1e-3)
        assert booking["not_before"] == sensed + timedelta(minutes=30)
        slot = booking["slot_at"]
        assert slot == recheck.ceil_quarter(booking["window_start"])
        assert slot.minute % 15 == 0 and slot.second == 0

        # The recheck must be confirmed before any reading is recorded.
        with pytest.raises(DomainError) as blocked:
            observe(conn, "LOAD-A", CheckForm(check_ref="CHK-LOAD-A-2", sensed_at=slot,
                                              outcome="clear_mock",
                                              note="premature second check"), "operator")
        assert blocked.value.status == 409

        stale = ConfirmForm(slot_at=slot + timedelta(minutes=15))
        with pytest.raises(DomainError) as moved:
            confirm_recheck(conn, "LOAD-A", stale, "operator")
        assert moved.value.status == 409

        confirmed = confirm_recheck(conn, "LOAD-A", ConfirmForm(slot_at=slot), "operator")
        assert confirmed["reservation"]["status"] == "confirmed"
        assert confirmed["load"]["phase"] == "check_reserved"
        window = conn.execute(
            "SELECT * FROM mock_check_windows WHERE load_ref='LOAD-A' AND round_no=2",
        ).fetchone()
        assert window["booked_for"] == slot and window["booked_by"] == "operator"

        again = confirm_recheck(conn, "LOAD-A", ConfirmForm(slot_at=slot), "operator")
        assert again["reservation"]["status"] == "confirmed"  # retry is idempotent

        sensed2 = slot + timedelta(minutes=5)
        observe(conn, "LOAD-A", CheckForm(check_ref="CHK-LOAD-A-2", sensed_at=sensed2,
                                          outcome="still_binding",
                                          note="second mock check still binding"), "operator")
        fulfilled = reservation(conn, "LOAD-A")
        assert fulfilled["round_no"] == 2 and fulfilled["status"] == "fulfilled"

        third = request_recheck(conn, "LOAD-A", "operator")["reservation"]
        assert third["round_no"] == 3 and third["status"] == "scheduled"
        assert third["window_start"] > sensed2
        assert third["not_before"] == sensed2 + timedelta(minutes=30)
        assert current_reservation(conn, "LOAD-A")["round_no"] == 3


def test_clear_recheck_leads_to_release():
    now = datetime.now(UTC)
    loaded = now - timedelta(minutes=300)
    sensed = loaded + timedelta(minutes=140)
    with transaction() as conn:
        hold_load(conn, "LOAD-B", "RACK-T01", loaded, booked_at=sensed, sensed_at=sensed)
        slot = request_recheck(conn, "LOAD-B", "operator")["reservation"]["slot_at"]
        confirm_recheck(conn, "LOAD-B", ConfirmForm(slot_at=slot), "operator")
        observe(conn, "LOAD-B", CheckForm(check_ref="CHK-LOAD-B-2", sensed_at=slot,
                                          outcome="clear_mock",
                                          note="second mock check is clear"), "operator")
        assert reservation(conn, "LOAD-B")["status"] == "fulfilled"
        signed = release(conn, "LOAD-B", "CHK-LOAD-B-2", "admin")
        assert signed["load"]["phase"] == "released"


def test_room_roster_moves_unconfirmed_and_keeps_confirmed():
    now = datetime.now(UTC)
    loaded_a = now - timedelta(minutes=300)
    sensed_a = loaded_a + timedelta(minutes=128)
    with transaction() as conn:
        hold_load(conn, "LOAD-A", "RACK-T01", loaded_a, booked_at=sensed_a, sensed_at=sensed_a)
        first = request_recheck(conn, "LOAD-A", "operator")["reservation"]
        qa = first["slot_at"]
        assert qa == recheck.ceil_quarter(first["window_start"])

        # B's effective window contains exactly one quarter-hour: Q_A itself.
        sensed_b = qa - timedelta(minutes=30)
        loaded_b = sensed_b - timedelta(minutes=300)
        hold_load(conn, "LOAD-B", "RACK-T02", loaded_b,
                  booked_at=loaded_b + timedelta(minutes=150), sensed_at=sensed_b)
        request_recheck(conn, "LOAD-B", "operator")

        assert reservation(conn, "LOAD-B")["slot_at"] == qa
        moved = reservation(conn, "LOAD-A")
        assert moved["status"] == "scheduled"
        assert moved["slot_at"] == qa + timedelta(minutes=15)

        # The moved-away slot no longer accepts confirmation.
        with pytest.raises(DomainError) as stale:
            confirm_recheck(conn, "LOAD-A", ConfirmForm(slot_at=qa), "operator")
        assert stale.value.status == 409
        confirm_recheck(conn, "LOAD-A", ConfirmForm(slot_at=qa + timedelta(minutes=15)), "operator")

        # C's only candidate is the confirmed slot, so C waits with a reason.
        sensed_c = qa + timedelta(minutes=15) - timedelta(minutes=30)
        loaded_c = sensed_c - timedelta(minutes=300)
        hold_load(conn, "LOAD-C", "RACK-T03", loaded_c,
                  booked_at=loaded_c + timedelta(minutes=150), sensed_at=sensed_c)
        request_recheck(conn, "LOAD-C", "operator")
        waiting = reservation(conn, "LOAD-C")
        assert waiting["status"] == "waitlisted"
        assert waiting["wait_reason"] == "room_slots_taken"
        assert waiting["slot_at"] is None
        assert reservation(conn, "LOAD-A")["slot_at"] == qa + timedelta(minutes=15)
        assert reservation(conn, "LOAD-B")["slot_at"] == qa

        # A retry after an interruption reseats nobody and books nothing twice.
        request_recheck(conn, "LOAD-B", "operator")
        assert reservation(conn, "LOAD-B")["slot_at"] == qa
        assert reservation(conn, "LOAD-C")["status"] == "waitlisted"
        assert all(row["n"] == 1 for row in active_slot_counts(conn))


def test_waitlist_when_window_has_no_on_shift_quarter(monkeypatch):
    monkeypatch.setattr(recheck, "SHIFT_START_HOUR", 8)
    monkeypatch.setattr(recheck, "SHIFT_END_HOUR", 9)
    sensed = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)  # window lands at 09:49-10:21, off shift
    loaded = sensed - timedelta(minutes=128)
    with transaction() as conn:
        hold_load(conn, "LOAD-A", "RACK-T01", loaded, booked_at=sensed, sensed_at=sensed)
        booking = request_recheck(conn, "LOAD-A", "operator")["reservation"]
        assert booking["status"] == "waitlisted"
        assert booking["wait_reason"] == "no_shift_quarter_in_window"
        assert booking["slot_at"] is None


def test_waitlist_when_gap_extends_beyond_window():
    now = datetime.now(UTC)
    loaded = now - timedelta(minutes=600)
    sensed = loaded + timedelta(minutes=450)  # conditional window ends 29 min later
    with transaction() as conn:
        hold_load(conn, "LOAD-A", "RACK-T01", loaded,
                  booked_at=loaded + timedelta(minutes=150), sensed_at=sensed)
        booking = request_recheck(conn, "LOAD-A", "operator")["reservation"]
        assert booking["status"] == "waitlisted"
        assert booking["wait_reason"] == "gap_extends_beyond_window"
        with pytest.raises(DomainError) as unbooked:
            confirm_recheck(conn, "LOAD-A", ConfirmForm(slot_at=sensed), "operator")
        assert unbooked.value.status == 409


def test_first_window_booking_rejects_held_load():
    now = datetime.now(UTC)
    loaded = now - timedelta(minutes=300)
    sensed = loaded + timedelta(minutes=140)
    with transaction() as conn:
        hold_load(conn, "LOAD-A", "RACK-T01", loaded, booked_at=sensed, sensed_at=sensed)
        with pytest.raises(DomainError) as held:
            schedule(conn, "LOAD-A", WindowForm(booked_for=sensed + timedelta(hours=2)), "operator")
        assert held.value.status == 409


def test_request_recheck_requires_a_held_load():
    now = datetime.now(UTC)
    with transaction() as conn:
        make_load(conn, "LOAD-A", "RACK-T01", now - timedelta(minutes=10))
        make_projection(conn, "LOAD-A")
        with pytest.raises(DomainError) as fresh:
            request_recheck(conn, "LOAD-A", "operator")
        assert fresh.value.status == 409
        with pytest.raises(DomainError) as missing:
            current_reservation(conn, "LOAD-A")
        assert missing.value.status == 404


def test_confirm_and_roster_race_serializes():
    now = datetime.now(UTC)
    loaded_a = now - timedelta(minutes=300)
    sensed_a = loaded_a + timedelta(minutes=128)
    with transaction() as conn:
        hold_load(conn, "LOAD-A", "RACK-T01", loaded_a, booked_at=sensed_a, sensed_at=sensed_a)
        qa = request_recheck(conn, "LOAD-A", "operator")["reservation"]["slot_at"]
        sensed_b = qa - timedelta(minutes=30)
        loaded_b = sensed_b - timedelta(minutes=300)
        hold_load(conn, "LOAD-B", "RACK-T02", loaded_b,
                  booked_at=loaded_b + timedelta(minutes=150), sensed_at=sensed_b)

    errors = []
    barrier = Barrier(3)

    def confirm_a():
        barrier.wait()
        try:
            with transaction() as conn:
                confirm_recheck(conn, "LOAD-A", ConfirmForm(slot_at=qa), "operator")
        except DomainError as exc:
            errors.append(exc)

    def request_b():
        barrier.wait()
        with transaction() as conn:
            request_recheck(conn, "LOAD-B", "operator")

    threads = [Thread(target=confirm_a), Thread(target=request_b)]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()

    with transaction() as conn:
        a, b = reservation(conn, "LOAD-A"), reservation(conn, "LOAD-B")
        if a["status"] == "confirmed":  # confirm committed before the roster reran
            assert not errors
            assert a["slot_at"] == qa
            assert b["status"] == "waitlisted" and b["wait_reason"] == "room_slots_taken"
        else:  # the roster moved A first, so the stale slot was rejected
            assert len(errors) == 1 and errors[0].status == 409
            assert a["status"] == "scheduled" and a["slot_at"] == qa + timedelta(minutes=15)
            assert b["status"] == "scheduled" and b["slot_at"] == qa
        assert all(row["n"] == 1 for row in active_slot_counts(conn))


def test_end_to_end_with_a_real_weibull_fit():
    now = datetime.now(UTC)
    loaded = now - timedelta(minutes=300)
    with transaction() as conn:
        seed(conn)
        make_load(conn, "LOAD-A", "RACK-T09", loaded, units=10, mold_form="detailed")
        estimate(conn, "LOAD-A")
        advisory = projection(conn, "LOAD-A")
        booked = advisory["window_starts"]
        schedule(conn, "LOAD-A", WindowForm(booked_for=booked), "operator")
        observe(conn, "LOAD-A", CheckForm(check_ref="CHK-LOAD-A-1", sensed_at=booked,
                                          outcome="still_binding",
                                          note="first mock check still binding"), "operator")
        booking = request_recheck(conn, "LOAD-A", "operator")["reservation"]
        assert booking["status"] == "scheduled"
        slot = booking["slot_at"]
        assert booking["window_start"] <= slot <= booking["window_end"]
        assert slot >= booking["not_before"]
        assert slot.minute % 15 == 0 and slot.second == 0 and slot.microsecond == 0
