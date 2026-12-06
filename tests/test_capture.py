"""C1 speech capture: the server records whether the dictation came from speech, was edited, or was typed (FR-01)."""
import pytest
from fastapi.testclient import TestClient

from app.extraction import OfflineExtractor
from app.main import create_app
from app.plans import CAPTURE_EDITED, CAPTURE_SPEECH, CAPTURE_TYPED, PlanService

HEARD = "Crown on tooth 14. Filling on 3."


@pytest.mark.parametrize("text,raw,method", [
    (HEARD, HEARD, CAPTURE_SPEECH),
    ("crown on tooth 14.  filling on 3.", HEARD, CAPTURE_SPEECH),   # spacing and case don't count as edits
    ("Crown on tooth 15. Filling on 3.", HEARD, CAPTURE_EDITED),    # the hygienist changed a tooth
    (HEARD, "", CAPTURE_TYPED),
    (HEARD, None, CAPTURE_TYPED),
])
def test_capture_method(text, raw, method):
    assert PlanService.capture_method(text, raw) == method


def test_speech_transcript_is_kept_with_the_source(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on tooth 15.", ex, raw_transcript="Crown on tooth 14.")
    src = svc.source(svc.plan(pid)["source_id"])
    assert src["capture_method"] == CAPTURE_EDITED
    assert src["raw_transcript"] == "Crown on tooth 14."   # what was heard is kept even after the edit
    assert "captured: speech, then edited" in svc.audit_for(pid)[0]["detail"]


def test_edited_dictation_blocks_review_until_checked(svc, ex, hygienist):
    import pytest as _pt
    from app.plans import Blocked
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 4.", ex, raw_transcript="Filling on tooth 3.")
    assert svc.plan(pid)["status"] == "Needs review"
    with _pt.raises(Blocked) as err:
        svc.mark_reviewed(hygienist, pid, authorized_by="dr.patel")
    assert any("edited by hyg.ana after speech capture" in r for r in err.value.reasons)
    svc.clear_note(hygienist, pid)          # change checked with the dentist
    svc.mark_reviewed(hygienist, pid, authorized_by="dr.patel")
    assert svc.plan(pid)["status"] == "Delivered"


def test_unedited_speech_goes_straight_to_draft(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 3.", ex, raw_transcript="Filling on tooth 3.")
    assert svc.plan(pid)["status"] == "Draft"


def test_review_screen_shows_capture(tmp_path):
    app = create_app(tmp_path / "c.db", extractor=OfflineExtractor())
    c = TestClient(app)
    c.post("/login", data={"username": "hyg.ana"})
    assert 'id="dictate"' in c.get("/dictation/new").text
    r = c.post("/dictation", data={"patient_id": "P001", "visit_id": "V1", "text": HEARD, "raw_transcript": HEARD})
    assert "Captured by speech recognition, not edited" in r.text
    r = c.post("/dictation", data={"patient_id": "P001", "visit_id": "V2", "text": "Crown on tooth 15.",
                                   "raw_transcript": "Crown on tooth 14."})
    assert "edited by hyg.ana" in r.text and "<del" in r.text and "<ins" in r.text
    r = c.post("/dictation", data={"patient_id": "P001", "visit_id": "V3", "text": HEARD})
    assert "Typed by hyg.ana" in r.text


def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    from app.db import connect
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE sources (id INTEGER PRIMARY KEY, patient_id TEXT NOT NULL, visit_id TEXT NOT NULL,"
                " text TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL)")
    old.commit(); old.close()
    cols = {r["name"] for r in connect(path).execute("PRAGMA table_info(sources)")}
    assert {"raw_transcript", "capture_method"} <= cols
