"""K3 and K5: only a dentist confirms, out-of-role actions are refused and logged (FR-05, NFR-03, NFR-09)."""
import pytest

from app.models import Status
from app.plans import Blocked, Refused

CLEAN = "Tooth 3 needs a filling."  # no X-ray needed, nothing ambiguous


def _plan(svc, hygienist, ex, text=CLEAN, patient="P001"):
    return svc.submit_dictation(hygienist, patient, "V1", text, ex)


def refused_count(svc):
    return svc.conn.execute("SELECT COUNT(*) FROM audit WHERE outcome='refused'").fetchone()[0]


@pytest.mark.parametrize("who", ["hygienist", "coordinator", "insurance"])
def test_only_dentist_can_confirm(svc, ex, hygienist, request, who):
    pid = _plan(svc, hygienist, ex)
    user = request.getfixturevalue(who)
    with pytest.raises(Refused):
        svc.confirm(user, pid)
    assert svc.plan(pid)["status"] == Status.DRAFT
    assert refused_count(svc) == 1


def test_dentist_confirms_clean_plan_and_it_is_delivered(svc, ex, hygienist, dentist):
    pid = _plan(svc, hygienist, ex)
    svc.confirm(dentist, pid)
    p = svc.plan(pid)
    assert p["status"] == Status.DELIVERED
    assert p["confirmed_by"] == "dr.patel"


def test_confirm_blocked_while_flags_open(svc, ex, hygienist, dentist):
    pid = _plan(svc, hygienist, ex, "Crown on tooth 2, no, 3.")
    assert svc.plan(pid)["status"] == Status.NEEDS_ATTENTION
    with pytest.raises(Blocked) as err:
        svc.confirm(dentist, pid)
    assert any("Unclear tooth" in r for r in err.value.reasons)
    assert svc.plan(pid)["status"] == Status.NEEDS_ATTENTION


def test_no_automatic_or_timeout_confirmation(svc, ex, hygienist):
    """NFR-09: nothing but a dentist action reaches Confirmed. Every Confirmed event has a dentist actor."""
    pid = _plan(svc, hygienist, ex)
    svc.edit_item(hygienist, svc.items(pid)[0]["id"], 4, "filling")
    rows = svc.conn.execute("SELECT * FROM audit WHERE to_status='Confirmed'").fetchall()
    assert rows == []
    assert svc.plan(pid)["status"] != Status.CONFIRMED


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


def test_hygienist_cannot_approve_or_remove(svc, ex, hygienist):
    pid = _plan(svc, hygienist, ex)
    item = svc.items(pid)[0]["id"]
    with pytest.raises(Refused):
        svc.approve_item(hygienist, item)
    with pytest.raises(Refused):
        svc.remove_item(hygienist, item)
    with pytest.raises(Refused):
        svc.defer_xray(hygienist, item, "reason")


def test_hygienist_edit_needs_dentist_approval(svc, ex, hygienist, dentist):
    pid = _plan(svc, hygienist, ex)
    item = svc.items(pid)[0]["id"]
    svc.edit_item(hygienist, item, 4, "filling")
    assert svc.plan(pid)["status"] == Status.NEEDS_ATTENTION
    assert "hygienist" in svc.item(item)["flag"]
    svc.approve_item(dentist, item)
    assert svc.plan(pid)["status"] == Status.DRAFT


def test_dentist_mark_wrong_moves_to_attention(svc, ex, hygienist, dentist):
    pid = _plan(svc, hygienist, ex)
    svc.mark_wrong(dentist, svc.items(pid)[0]["id"], "I said tooth 4")
    assert svc.plan(pid)["status"] == Status.NEEDS_ATTENTION
