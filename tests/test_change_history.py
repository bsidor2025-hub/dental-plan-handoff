"""C8 change history: every change to a draft is recorded with who, when, and the value before and after."""
import pytest

from app.db import connect


def _changes(svc, pid):
    return [(r["username"], r["action"], r["before_value"], r["after_value"])
            for r in svc.audit_for(pid) if r["after_value"] is not None]


def test_ai_draft_is_the_first_entry(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on tooth 14. Filling on 3.", ex)
    drafted = [c for c in _changes(svc, pid) if c[1] == "AI drafted line"]
    assert drafted == [("system", "AI drafted line", "", "crown, tooth 14"),
                       ("system", "AI drafted line", "", "filling, tooth 3")]


def test_every_draft_change_has_who_when_before_after(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on tooth 2, no, 3. Filling on 30.", ex)
    first, second = svc.items(pid)
    svc.edit_item(hygienist, first["id"], 3, "crown")
    svc.mark_wrong(dentist, second["id"], "check the tooth")
    svc.approve_item(hygienist, second["id"])
    svc.add_item(dentist, pid, 19, "sealant")
    svc.remove_item(hygienist, second["id"])
    svc.defer_xray(hygienist, first["id"], "next visit")
    changes = _changes(svc, pid)
    assert ("hyg.ana", "edit line", "crown, tooth ?", "crown, tooth 3") in changes
    assert ("dr.patel", "mark line wrong", "no flag", "flag: check the tooth") in changes
    assert ("hyg.ana", "approve line", "flag: check the tooth", "approved") in changes
    assert ("dr.patel", "add line", "", "sealant, tooth 19") in changes
    assert ("hyg.ana", "remove line", "filling, tooth 30", "removed") in changes
    assert ("hyg.ana", "defer X-ray", "X-ray missing", "X-ray deferred: next visit") in changes
    assert all(r["ts"] for r in svc.audit_for(pid))


def test_review_and_price_are_in_the_history(svc, ex, hygienist, coordinator):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 3.", ex)
    svc.mark_reviewed(hygienist, pid, authorized_by="dr.okafor")
    svc.set_price(coordinator, svc.items(pid)[0]["id"], 150)
    changes = _changes(svc, pid)
    assert ("hyg.ana", "marked reviewed and locked", "Draft", "Reviewed (authorized by Dr. Okafor)") in changes
    assert ("coord.sam", "set price", "", "150.00") in changes


def test_history_cannot_be_changed(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 3.", ex)
    for sql in ("UPDATE audit SET after_value='x'", "DELETE FROM audit"):
        with pytest.raises(Exception, match="append-only"):
            svc.conn.execute(sql)
    assert _changes(svc, pid)


def test_old_database_gets_review_columns(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE plans (id INTEGER PRIMARY KEY, group_id INTEGER, version INTEGER NOT NULL, patient_id TEXT NOT NULL,"
        " visit_id TEXT NOT NULL, source_id INTEGER NOT NULL, status TEXT NOT NULL, note TEXT, rules_version TEXT,"
        " model_version TEXT, confirmed_by TEXT, confirmed_at TEXT, delivery_attempts INTEGER NOT NULL DEFAULT 0,"
        " delivered_at TEXT, superseded_by INTEGER, created_at TEXT NOT NULL);"
        "INSERT INTO plans (version, patient_id, visit_id, source_id, status, created_at)"
        " VALUES (1,'P001','V1',1,'Needs dentist attention','2026-12-01');"
        "CREATE TABLE audit (id INTEGER PRIMARY KEY, ts TEXT NOT NULL, username TEXT NOT NULL, role TEXT NOT NULL,"
        " action TEXT NOT NULL, outcome TEXT NOT NULL, plan_id INTEGER, from_status TEXT, to_status TEXT, detail TEXT,"
        " rules_version TEXT, model_version TEXT);")
    old.commit(); old.close()
    conn = connect(path)
    assert conn.execute("SELECT status FROM plans").fetchone()[0] == "Needs review"
    assert "before_value" in {r["name"] for r in conn.execute("PRAGMA table_info(audit)")}
