"""Shared types: plan status, staff roles, X-ray alert values, and demo users."""
from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    """The one status a plan has at any time (NFR-05)."""
    DRAFT = "Draft"
    NEEDS_ATTENTION = "Needs dentist attention"
    CONFIRMED = "Confirmed"
    DELIVERED = "Delivered"
    DELIVERY_FAILED = "Delivery failed"


EDITABLE = {Status.DRAFT, Status.NEEDS_ATTENTION}
LOCKED = {Status.CONFIRMED, Status.DELIVERED, Status.DELIVERY_FAILED}


class Role(StrEnum):
    DENTIST = "dentist"
    HYGIENIST = "hygienist"
    COORDINATOR = "coordinator"
    INSURANCE = "insurance"
    SYSTEM = "system"


class Xray(StrEnum):
    """Result of the X-ray rule check (C4) for one plan line."""
    NOT_REQUIRED = "not required"
    ON_FILE = "on file"
    MISSING = "missing"
    NOT_DONE = "check not done"
    DEFERRED = "deferred"


# Alerts that block confirmation until resolved or deferred with a reason.
XRAY_BLOCKING = {Xray.MISSING, Xray.NOT_DONE}


@dataclass(frozen=True)
class User:
    username: str
    name: str
    role: Role


# Fictional demo staff. The prototype has no real sign-in (see README, Known limitations).
DEMO_USERS = {
    u.username: u
    for u in [
        User("dr.patel", "Dr. Patel", Role.DENTIST),
        User("dr.okafor", "Dr. Okafor", Role.DENTIST),
        User("hyg.ana", "Ana (hygienist)", Role.HYGIENIST),
        User("coord.sam", "Sam (coordinator)", Role.COORDINATOR),
        User("ins.kim", "Kim (insurance)", Role.INSURANCE),
    ]
}

SYSTEM = User("system", "System", Role.SYSTEM)  # actor for automatic steps (status changes, C7 delivery)
