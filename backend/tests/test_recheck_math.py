"""Unit tests for the conditional window math and the quarter-hour grid."""
from datetime import datetime, timezone
from math import exp, log, log1p

import pytest

from domain import recheck
from domain.weibull import conditional_window_minutes

UTC = timezone.utc
LOG_SURVIVAL_65 = -log1p(-0.65)  # -ln(0.35)
LOG_SURVIVAL_85 = -log1p(-0.85)  # -ln(0.15)


def test_conditional_window_extends_unconditional_quantiles():
    row = {"units": 6, "mold_form": "simple"}
    low, high = conditional_window_minutes((log(120.0), 0.0, 0.0), 2.0, row, 128.0)
    # (q/120)^2 = (128/120)^2 - ln(1-p) for p in (0.65, 0.85)
    assert low == pytest.approx(120 * ((128 / 120) ** 2 + LOG_SURVIVAL_65) ** 0.5, abs=1e-9)
    assert high == pytest.approx(120 * ((128 / 120) ** 2 + LOG_SURVIVAL_85) ** 0.5, abs=1e-9)
    assert low == pytest.approx(177.4864, abs=1e-3)
    assert high == pytest.approx(209.0515, abs=1e-3)
    assert low > 128.0  # conditional window always starts after the reading


def test_conditional_window_uses_covariates_from_the_stored_curve():
    row = {"units": 9, "mold_form": "detailed"}
    eta = exp(log(100.0) + 0.3 * (9 - 6) / 3 + 0.2)
    low, high = conditional_window_minutes((log(100.0), 0.3, 0.2), 1.5, row, 50.0)
    z = (50.0 / eta) ** 1.5
    assert low == pytest.approx(eta * (z + LOG_SURVIVAL_65) ** (1 / 1.5), abs=1e-9)
    assert high == pytest.approx(eta * (z + LOG_SURVIVAL_85) ** (1 / 1.5), abs=1e-9)


def test_conditional_window_accepts_decimal_curve_parameters():
    from decimal import Decimal

    row = {"units": 6, "mold_form": "simple"}
    low, high = conditional_window_minutes(
        (Decimal("4.787492"), Decimal("0"), Decimal("0")), Decimal("2.0"), row, 128.0,
    )
    assert low == pytest.approx(177.4864, abs=1e-3)
    assert high == pytest.approx(209.0515, abs=1e-3)


def test_ceil_quarter_rounds_up_to_the_next_mark():
    assert recheck.ceil_quarter(datetime(2026, 1, 5, 10, 7, 30, tzinfo=UTC)) == \
        datetime(2026, 1, 5, 10, 15, tzinfo=UTC)
    assert recheck.ceil_quarter(datetime(2026, 1, 5, 10, 15, tzinfo=UTC)) == \
        datetime(2026, 1, 5, 10, 15, tzinfo=UTC)
    assert recheck.ceil_quarter(datetime(2026, 1, 5, 10, 0, 0, 1, tzinfo=UTC)) == \
        datetime(2026, 1, 5, 10, 15, tzinfo=UTC)
    assert recheck.ceil_quarter(datetime(2026, 1, 5, 10, 59, 45, tzinfo=UTC)) == \
        datetime(2026, 1, 5, 11, 0, tzinfo=UTC)


def test_slot_candidates_stay_on_shift(monkeypatch):
    monkeypatch.setattr(recheck, "SHIFT_START_HOUR", 8)
    monkeypatch.setattr(recheck, "SHIFT_END_HOUR", 20)
    start = datetime(2026, 1, 5, 19, 30, tzinfo=UTC)
    end = datetime(2026, 1, 6, 8, 30, tzinfo=UTC)
    assert list(recheck.slot_candidates(start, end)) == [
        datetime(2026, 1, 5, 19, 30, tzinfo=UTC),
        datetime(2026, 1, 5, 19, 45, tzinfo=UTC),
        datetime(2026, 1, 6, 8, 0, tzinfo=UTC),
        datetime(2026, 1, 6, 8, 15, tzinfo=UTC),
        datetime(2026, 1, 6, 8, 30, tzinfo=UTC),
    ]


def test_slot_candidates_cover_whole_days_when_always_on_shift():
    start = datetime(2026, 1, 5, 23, 50, tzinfo=UTC)
    end = datetime(2026, 1, 6, 0, 20, tzinfo=UTC)
    assert list(recheck.slot_candidates(start, end)) == [
        datetime(2026, 1, 6, 0, 0, tzinfo=UTC),
        datetime(2026, 1, 6, 0, 15, tzinfo=UTC),
    ]
