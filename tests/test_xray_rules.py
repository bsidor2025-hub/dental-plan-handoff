"""C4 X-ray rule check (FR-04, FR-08, NFR-10)."""
import pytest

from app.models import Status, Xray
from app.plans import Blocked


def _line(svc, pid, n=0):
    return svc.items(pid)[n]


def test_s2_crown_without_periapical_is_flagged(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on tooth 14.", ex)
    it = _line(svc, pid)
    assert it["xray_required"] == "periapical" and it["xray_status"] == Xray.MISSING
    with pytest.raises(Blocked) as err:
        svc.mark_reviewed(dentist, pid)
    assert any("X-ray missing" in r for r in err.value.reasons)


def test_s2_negative_case_periapical_on_file(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P002", "V1", "Crown on tooth 30.", ex)
    assert _line(svc, pid)["xray_status"] == Xray.ON_FILE


def test_old_xray_does_not_count(svc, ex, hygienist):
    # P002 has a periapical of 14 from 2024, older than the 365-day limit
    pid = svc.submit_dictation(hygienist, "P002", "V1", "Crown on tooth 14.", ex)
    assert _line(svc, pid)["xray_status"] == Xray.MISSING


def test_filling_needs_no_xray(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 3.", ex)
    assert _line(svc, pid)["xray_status"] == Xray.NOT_REQUIRED


def test_srp_needs_full_mouth_series(svc, ex, hygienist):
    on_file = svc.submit_dictation(hygienist, "P003", "V1", "Scaling and root planing, all four quadrants.", ex)
    missing = svc.submit_dictation(hygienist, "P001", "V1", "Scaling and root planing, all four quadrants.", ex)
    assert _line(svc, on_file)["xray_status"] == Xray.ON_FILE
    assert _line(svc, missing)["xray_status"] == Xray.MISSING


def test_hygienist_takes_missing_xray_then_confirm(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on tooth 14.", ex)
    svc.record_xray(hygienist, _line(svc, pid)["id"])
    assert _line(svc, pid)["xray_status"] == Xray.ON_FILE
    svc.mark_reviewed(dentist, pid)
    assert svc.plan(pid)["status"] == Status.DELIVERED


def test_dentist_defers_with_reason_and_it_travels(svc, ex, hygienist, dentist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Crown on tooth 14.", ex)
    item = _line(svc, pid)["id"]
    with pytest.raises(ValueError):
        svc.defer_xray(dentist, item, "")
    svc.defer_xray(dentist, item, "Sensor broken today; patient returns Friday")
    svc.mark_reviewed(dentist, pid)
    sent = svc.adapter.received(pid)["items"][0]
    assert sent["xray"] == Xray.DEFERRED and "Friday" in sent["xray_note"]
    assert any(r["id"] == item for r in svc.xray_followups())  # insurance specialist sees it


def test_rules_unavailable_means_check_not_done(svc, ex, hygienist, dentist, tmp_path):
    svc.rules_path = tmp_path / "missing.json"
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 3.", ex)
    assert _line(svc, pid)["xray_status"] == Xray.NOT_DONE
    assert svc.plan(pid)["rules_version"] == "unavailable"
    with pytest.raises(Blocked):
        svc.mark_reviewed(dentist, pid)


def test_inventory_unavailable_means_check_not_done(svc, ex, hygienist):
    svc.adapter.xrays_down = True
    pid = svc.submit_dictation(hygienist, "P002", "V1", "Crown on tooth 30.", ex)
    assert _line(svc, pid)["xray_status"] == Xray.NOT_DONE


def test_rules_version_recorded_on_plan(svc, ex, hygienist):
    pid = svc.submit_dictation(hygienist, "P001", "V1", "Filling on tooth 3.", ex)
    assert svc.plan(pid)["rules_version"] == "2026-12-06.1"
