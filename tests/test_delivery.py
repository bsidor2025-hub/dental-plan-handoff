"""C7 delivery and the coordinator (FR-06, NFR-12 failure path)."""
import pytest

from app.models import Status
from app.plans import Refused


def _confirmed(svc, ex, hygienist, dentist, text="Tooth 3 needs a filling. Tooth 30 needs a filling."):
    pid = svc.submit_dictation(hygienist, "P001", "V1", text, ex)
    svc.mark_reviewed(dentist, pid)
    return pid


def test_coordinator_copy_matches_field_by_field(svc, ex, hygienist, dentist):
    pid = _confirmed(svc, ex, hygienist, dentist)
    sent = svc.adapter.received(pid)
    stored = [(i["tooth"], i["procedure"]) for i in svc.items(pid)]
    assert [(i["tooth"], i["procedure"]) for i in sent["items"]] == stored == [(3, "filling"), (30, "filling")]
    assert sent["reviewed_by"] == "dr.patel" and sent["version"] == 1


def test_s1_no_treatment_plan_stays_in_file(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Routine exam. Everything looks good, no treatment today.", ex)
    assert svc.items(pid) == []
    svc.mark_reviewed(dentist, pid)
    assert svc.plan(pid)["status"] == Status.REVIEWED
    assert svc.adapter.received(pid) is None


def test_queue_down_three_retries_then_delivery_failed(svc, ex, hygienist, dentist, coordinator):
    svc.adapter.down = True
    pid = _confirmed(svc, ex, hygienist, dentist)
    p = svc.plan(pid)
    assert p["status"] == Status.DELIVERY_FAILED and p["delivery_attempts"] == 3
    svc.adapter.down = False
    svc.retry_delivery(coordinator, pid)
    assert svc.plan(pid)["status"] == Status.DELIVERED


def test_retry_only_from_delivery_failed(svc, ex, hygienist, dentist, coordinator):
    pid = _confirmed(svc, ex, hygienist, dentist)
    with pytest.raises(Refused):
        svc.retry_delivery(coordinator, pid)


def test_coordinator_adds_prices_only_after_confirmation(svc, ex, hygienist, dentist, coordinator):
    draft = svc.submit_dictation(hygienist, "P001", "V1", "Tooth 3 needs a filling.", ex)
    with pytest.raises(Refused):
        svc.set_price(coordinator, svc.items(draft)[0]["id"], 150)
    pid = _confirmed(svc, ex, hygienist, dentist)
    item = svc.items(pid)[0]["id"]
    svc.set_price(coordinator, item, 185.0)
    assert svc.item(item)["price"] == 185.0
    with pytest.raises(ValueError):
        svc.set_price(coordinator, item, -1)
