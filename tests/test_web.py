"""The screens end to end through HTTP: sign-in, screen lock, the three scenarios, refusals shown to the user."""
import time

import pytest
from fastapi.testclient import TestClient

from app.extraction import OfflineExtractor
from app.main import create_app


@pytest.fixture
def make_client(tmp_path):
    def _make(idle=120):
        app = create_app(tmp_path / "web.db", idle_seconds=idle, extractor=OfflineExtractor())
        return app, TestClient(app)
    return _make


def login(client, user):
    client.cookies.clear()
    client.post("/login", data={"username": user})


def test_pages_require_sign_in(make_client):
    _, c = make_client()
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_screen_locks_after_idle(make_client):
    _, c = make_client(idle=1)
    login(c, "dr.patel")
    assert c.get("/").status_code == 200
    time.sleep(1.2)
    r = c.get("/", follow_redirects=False)
    assert r.headers["location"] == "/login?locked=1"


def test_s3_end_to_end_through_screens(make_client):
    app, c = make_client()
    login(c, "hyg.ana")
    r = c.post("/dictation", data={"patient_id": "P001", "visit_id": "V9", "text": "Tooth 2, no, 3 needs a filling."})
    assert r.status_code == 200 and "Unclear tooth number" in r.text and "Needs review" in r.text
    pid = int(str(r.url).split("/plans/")[1].split("?")[0])
    item = app.state.svc.items(pid)[0]["id"]
    c.post(f"/items/{item}/edit", data={"tooth": "3", "procedure": "filling"})   # hygienist fixes it with the dentist
    r = c.post(f"/plans/{pid}/review", data={"authorized_by": ""})      # no dentist named
    assert "Choose the dentist who authorized this plan" in r.text
    r = c.post(f"/plans/{pid}/review", data={"authorized_by": "dr.patel"})
    assert "marked reviewed, locked and sent to the front desk" in r.text and "Delivered" in r.text
    assert "on Dr. Patel&#39;s verbal authorization" in r.text or "on Dr. Patel's verbal authorization" in r.text
    assert "Change history" in r.text and "filling, tooth ?" in r.text and "filling, tooth 3" in r.text
    login(c, "coord.sam")
    r = c.get("/queue")
    assert f"Plan #{pid}" in r.text
    r = c.post(f"/items/{item}/edit", data={"tooth": "5", "procedure": "crown"})
    assert "cannot edit item" in r.text


def test_s2_missing_xray_shown_and_blocks_review(make_client):
    app, c = make_client()
    login(c, "dr.patel")
    r = c.post("/dictation", data={"patient_id": "P001", "visit_id": "V1", "text": "Crown on tooth 14."})
    assert "missing" in r.text and "needs periapical" in r.text
    pid = int(str(r.url).split("/plans/")[1].split("?")[0])
    r = c.post(f"/plans/{pid}/review")
    assert "Cannot mark reviewed yet" in r.text


def test_demo_switch_queue_down_shows_delivery_failed(make_client):
    app, c = make_client()
    login(c, "dr.patel")
    c.post("/demo", data={"queue_down": "1"})
    r = c.post("/dictation", data={"patient_id": "P001", "visit_id": "V1", "text": "Filling on tooth 3."})
    pid = int(str(r.url).split("/plans/")[1].split("?")[0])
    r = c.post(f"/plans/{pid}/review")
    assert "Delivery failed" in r.text
    login(c, "coord.sam")
    assert "Retry delivery" in c.get("/queue").text


def test_audit_and_insurance_pages_render(make_client):
    _, c = make_client()
    login(c, "ins.kim")
    assert "X-ray rules" in c.get("/insurance").text
    assert "Audit log" in c.get("/audit").text


def test_keepalive_while_dictating_prevents_lock(make_client):
    """The dictation page pings every 30 s while listening, so a long dictation doesn't lock the screen."""
    _, c = make_client(idle=1)
    login(c, "hyg.ana")
    for _ in range(3):
        time.sleep(0.6)
        assert c.post("/keepalive").json() == {"ok": True}
    assert c.get("/dictation/new", follow_redirects=False).status_code == 200


def test_keepalive_does_not_revive_a_locked_session(make_client):
    _, c = make_client(idle=1)
    login(c, "hyg.ana")
    time.sleep(1.2)
    r = c.post("/keepalive", follow_redirects=False)
    assert r.headers["location"] == "/login?locked=1"
