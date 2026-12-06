"""K3 and K5: who may mark a plan reviewed, and out-of-role actions refused and logged (FR-05, NFR-03, NFR-09).

The practice's workflow: the hygienist goes over the draft with the dentist while the plan is presented
to the patient, and marks it reviewed on the dentist's verbal authorization. The dentist can also do it.
"""
import pytest

from app.models import Status
from app.plans import Blocked, Refused

CLEAN = "Tooth 3 needs a filling."  # no X-ray needed, nothing ambiguous


def _plan(svc, hygienist, ex, text=CLEAN, patient="P001"):
    return svc.submit_dictation(hygienist, patient, "V1", text, ex)


def refused_count(svc):
    return svc.conn.execute("SELECT COUNT(*) FROM audit WHERE outcome='refused'").fetchone()[0]


def test_hygienist_marks_reviewed_on_dentist_authorization(svc, ex, hygienist):
    pid = _plan(svc, hygienist, ex)
    svc.mark_reviewed(hygienist, pid, authorized_by="dr.patel")
    p = svc.plan(pid)
    assert p["status"] == Status.DELIVERED                    # sent to the front desk automatically
    assert p["confirmed_by"] == "hyg.ana" and p["authorized_by"] == "dr.patel"
    sent = svc.adapter.received(pid)
    assert sent["reviewed_by"] == "hyg.ana" and sent["authorized_by"] == "dr.patel"
    row = svc.conn.execute("SELECT * FROM audit WHERE action='marked reviewed and locked'").fetchone()
    assert row["username"] == "hyg.ana" and "Dr. Patel" in row["detail"]


@pytest.mark.parametrize("authorizer", [None, "", "hyg.ana", "coord.sam", "nobody"])
def test_hygienist_must_name_a_dentist(svc, ex, hygienist, authorizer):
    pid = _plan(svc, hygienist, ex)
    with pytest.raises(Refused):
        svc.mark_reviewed(hygienist, pid, authorized_by=authorizer)
    assert svc.plan(pid)["status"] == Status.DRAFT
    assert refused_count(svc) == 1


def test_dentist_marks_reviewed_as_own_authorization(svc, ex, hygienist, dentist):
    pid = _plan(svc, hygienist, ex)
    svc.mark_reviewed(dentist, pid, authorized_by="dr.okafor")   # a dentist can't sign for another
    p = svc.plan(pid)
    assert p["status"] == Status.DELIVERED and p["confirmed_by"] == p["authorized_by"] == "dr.patel"


@pytest.mark.parametrize("who", ["coordinator", "insurance"])
def test_front_desk_and_insurance_cannot_mark_reviewed(svc, ex, hygienist, request, who):
    pid = _plan(svc, hygienist, ex)
    with pytest.raises(Refused):
        svc.mark_reviewed(request.getfixturevalue(who), pid, authorized_by="dr.patel")
    assert svc.plan(pid)["status"] == Status.DRAFT
    assert refused_count(svc) == 1


def test_review_blocked_while_flags_open(svc, ex, hygienist):
    pid = _plan(svc, hygienist, ex, "Crown on tooth 2, no, 3.")
    assert svc.plan(pid)["status"] == Status.NEEDS_REVIEW
    with pytest.raises(Blocked) as err:
        svc.mark_reviewed(hygienist, pid, authorized_by="dr.patel")
    assert any("Unclear tooth" in r for r in err.value.reasons)
    assert svc.plan(pid)["status"] == Status.NEEDS_REVIEW


def test_no_automatic_or_timeout_review(svc, ex, hygienist):
    """NFR-09: only a person's 'mark reviewed' reaches Reviewed; edits never do."""
    pid = _plan(svc, hygienist, ex)
    svc.edit_item(hygienist, svc.items(pid)[0]["id"], 4, "filling")
    assert svc.conn.execute("SELECT * FROM audit WHERE to_status='Reviewed'").fetchall() == []
    assert svc.plan(pid)["status"] == Status.DRAFT


def test_coordinator_cannot_edit_clinical_fields(svc, ex, hygienist, coordinator):
    pid = _plan(svc, hygienist, ex)
    item = svc.items(pid)[0]["id"]
    for call in (lambda: svc.edit_item(coordinator, item, 5, "crown"),
                 lambda: svc.add_item(coordinator, pid, 5, "crown"),
                 lambda: svc.approve_item(coordinator, item),
                 lambda: svc.reopen(coordinator, pid, "x")):
        with pytest.raises(Refused):
            call()
    assert refused_count(svc) == 4


def test_insurance_specialist_is_read_only(svc, ex, hygienist, insurance):
    pid = _plan(svc, hygienist, ex)
    with pytest.raises(Refused):
        svc.edit_item(insurance, svc.items(pid)[0]["id"], 5, "crown")
    with pytest.raises(Refused):
        svc.submit_dictation(insurance, "P001", "V2", CLEAN, ex)


def test_hygienist_can_resolve_flags_during_review(svc, ex, hygienist):
    pid = _plan(svc, hygienist, ex, "Crown on tooth 2, no, 3. Crown on tooth 30.")
    first, second = svc.items(pid)
    svc.edit_item(hygienist, first["id"], 3, "crown")
    svc.approve_item(hygienist, first["id"])
    svc.remove_item(hygienist, second["id"])
    svc.defer_xray(hygienist, first["id"], "Dr. Patel: take it at the crown prep visit")
    svc.mark_reviewed(hygienist, pid, authorized_by="dr.patel")
    assert svc.plan(pid)["status"] == Status.DELIVERED


def test_hygienist_edit_is_not_flagged_but_recorded(svc, ex, hygienist):
    pid = _plan(svc, hygienist, ex)
    item = svc.items(pid)[0]["id"]
    svc.edit_item(hygienist, item, 4, "filling")
    assert svc.item(item)["flag"] is None and svc.plan(pid)["status"] == Status.DRAFT
    row = svc.conn.execute("SELECT * FROM audit WHERE action='edit line'").fetchone()
    assert (row["username"], row["before_value"], row["after_value"]) == ("hyg.ana", "filling, tooth 3", "filling, tooth 4")


def test_mark_wrong_moves_to_review(svc, ex, hygienist, dentist):
    pid = _plan(svc, hygienist, ex)
    svc.mark_wrong(dentist, svc.items(pid)[0]["id"], "I said tooth 4")
    assert svc.plan(pid)["status"] == Status.NEEDS_REVIEW
