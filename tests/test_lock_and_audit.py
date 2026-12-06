"""K4 lock and versioning (FR-07), K6 append-only audit (NFR-04), and every status rule (NFR-05)."""
import sqlite3

import pytest

from app.models import Status
from app.plans import Refused


def _confirmed(svc, ex, hygienist, dentist, text="Tooth 3 needs a filling."):
    pid = svc.submit_dictation(hygienist, "P001", "V1", text, ex)
    svc.confirm(dentist, pid)
    return pid


def test_confirmed_plan_is_locked_for_everyone(svc, ex, hygienist, dentist):
    pid = _confirmed(svc, ex, hygienist, dentist)
    item = svc.items(pid)[0]["id"]
    for user in (dentist, hygienist):
        with pytest.raises(Refused):
            svc.edit_item(user, item, 4, "crown")
        with pytest.raises(Refused):
            svc.add_item(user, pid, 5, "filling")
    assert svc.item(item)["tooth"] == 3


def test_correction_creates_new_version_and_keeps_old(svc, ex, hygienist, dentist):
    pid = _confirmed(svc, ex, hygienist, dentist)
    item = svc.items(pid)[0]["id"]
    new = svc.reopen(hygienist, pid, "dentist said 4 at checkout", item, 4, "filling")
    old, cur = svc.plan(pid), svc.plan(new)
    assert old["superseded_by"] == new and old["status"] == Status.DELIVERED
    assert svc.item(item)["tooth"] == 3                       # version 1 unchanged
    assert cur["version"] == 2 and cur["status"] == Status.NEEDS_ATTENTION
    assert svc.items(new)[0]["tooth"] == 4
    with pytest.raises(Refused):                              # old version can't be reopened again
        svc.reopen(dentist, pid, "again")
    svc.approve_item(dentist, svc.items(new)[0]["id"])
    svc.confirm(dentist, new)
    assert svc.plan(new)["status"] == Status.DELIVERED
    assert svc.adapter.received(new)["items"][0]["tooth"] == 4


def test_even_dentist_correction_needs_reconfirmation(svc, ex, hygienist, dentist):
    pid = _confirmed(svc, ex, hygienist, dentist)
    new = svc.reopen(dentist, pid, "wrong tooth", svc.items(pid)[0]["id"], 4, "filling")
    assert svc.plan(new)["status"] == Status.NEEDS_ATTENTION


def test_reopen_needs_reason(svc, ex, hygienist, dentist):
    pid = _confirmed(svc, ex, hygienist, dentist)
    with pytest.raises(ValueError):
        svc.reopen(dentist, pid, "  ")


def test_cannot_reopen_a_draft(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Tooth 3 needs a filling.", ex)
    with pytest.raises(Refused):
        svc.reopen(dentist, pid, "x")


def test_audit_log_is_append_only(svc, ex, hygienist, dentist):
    _confirmed(svc, ex, hygienist, dentist)
    with pytest.raises(sqlite3.DatabaseError):
        svc.conn.execute("UPDATE audit SET detail='changed'")
    with pytest.raises(sqlite3.DatabaseError):
        svc.conn.execute("DELETE FROM audit")


def test_source_dictation_is_unchanged(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Tooth 3 needs a filling.", ex)
    with pytest.raises(sqlite3.DatabaseError):
        svc.conn.execute("UPDATE sources SET text='x' WHERE id=?", (svc.plan(pid)["source_id"],))


def test_audit_records_versions_and_every_action(svc, ex, hygienist, dentist):
    pid = _confirmed(svc, ex, hygienist, dentist)
    rows = svc.audit_for(pid)
    actions = [r["action"] for r in rows]
    assert "plan created from dictation" in actions
    assert "confirm and lock" in actions
    assert "delivered to coordinator queue" in actions
    assert all(r["rules_version"] and r["model_version"] for r in rows)


def test_no_path_to_delivered_skips_confirmed(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Tooth 3 needs a filling.", ex)
    with pytest.raises(Refused):
        svc.deliver(pid)
    assert svc.adapter.received(pid) is None
    svc.confirm(dentist, pid)
    transitions = [(r["from_status"], r["to_status"]) for r in svc.audit_for(pid) if r["to_status"]]
    assert ("Confirmed", "Delivered") in transitions
    assert all(t[1] != "Delivered" or t[0] in ("Confirmed", "Delivery failed") for t in transitions)


@pytest.mark.parametrize("text,status", [
    ("Tooth 3 needs a filling.", Status.DRAFT),            # (new) -> Draft
    ("Crown on tooth 2, no, 3.", Status.NEEDS_ATTENTION),  # (new) -> Needs dentist attention
    ("Needs a crown.", Status.NEEDS_ATTENTION),            # no tooth number -> flagged
])
def test_initial_status(svc, ex, hygienist, text, status):
    pid = svc.submit_dictation(hygienist, "P001", "V1", text, ex)
    assert svc.plan(pid)["status"] == status


def test_resolving_all_flags_returns_to_draft(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 2, no, 3.", ex)
    svc.edit_item(dentist, svc.items(pid)[0]["id"], 3, "filling")
    assert svc.plan(pid)["status"] == Status.DRAFT
