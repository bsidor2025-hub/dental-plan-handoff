"""Shared fixtures: a fresh database per test, a fixed 'today', and the demo users."""
from datetime import date
from pathlib import Path

import pytest

from app.adapter import MockPracticeAdapter
from app.db import connect, seed
from app.extraction import OfflineExtractor
from app.models import DEMO_USERS
from app.plans import PlanService

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 6)


@pytest.fixture
def svc(tmp_path):
    conn = connect(tmp_path / "test.db")
    seed(conn, ROOT / "data" / "synthetic" / "seed.json")
    return PlanService(conn, MockPracticeAdapter(conn), ROOT / "config" / "xray_rules.json", today=lambda: TODAY)


@pytest.fixture
def ex():
    return OfflineExtractor()


@pytest.fixture
def dentist():
    return DEMO_USERS["dr.patel"]


@pytest.fixture
def hygienist():
    return DEMO_USERS["hyg.ana"]


@pytest.fixture
def coordinator():
    return DEMO_USERS["coord.sam"]


@pytest.fixture
def insurance():
    return DEMO_USERS["ins.kim"]


import os  # noqa: E402

os.environ.setdefault("DPH_NO_AUTOAPP", "1")  # tests build their own app with a temp database
