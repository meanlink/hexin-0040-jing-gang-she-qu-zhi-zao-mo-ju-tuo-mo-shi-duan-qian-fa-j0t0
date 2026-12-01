import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql://hexin@127.0.0.1:15432/hexin_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "recheck-test")
os.environ.setdefault("JWT_SECRET", "recheck-test-secret-key-0123456789abcdef")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg
import pytest

from core.bootstrap import migrate
from core.config import DATABASE_URL
from core.db import transaction
from core.passwords import encode_password
from domain import recheck


def database_reachable():
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


@pytest.fixture(scope="session", autouse=True)
def schema():
    if not database_reachable():
        pytest.skip("PostgreSQL test database is unreachable")
    migrate()
    with transaction() as conn:
        for role in ("admin", "operator", "viewer"):
            conn.execute(
                "INSERT INTO users (username,password,role) VALUES (%s,%s,%s)"
                " ON CONFLICT (username) DO NOTHING",
                (role, encode_password(f"{role}-pass"), role),
            )
        conn.execute(
            """INSERT INTO cooling_racks (code,room,unit_capacity) VALUES
               ('RACK-T01','Room One',8),('RACK-T02','Room One',8),
               ('RACK-T03','Room One',8),('RACK-T09','Room Two',8)
               ON CONFLICT (code) DO NOTHING"""
        )


@pytest.fixture(autouse=True)
def clean_tables():
    with transaction() as conn:
        for table in ("recheck_reservations", "rack_release_signs", "mock_observations",
                      "mock_check_windows", "release_projections", "rack_loads",
                      "simulated_timelines"):
            conn.execute(f"DELETE FROM {table}")
    yield


@pytest.fixture(autouse=True)
def all_day_shift(monkeypatch):
    monkeypatch.setattr(recheck, "SHIFT_START_HOUR", 0)
    monkeypatch.setattr(recheck, "SHIFT_END_HOUR", 24)
