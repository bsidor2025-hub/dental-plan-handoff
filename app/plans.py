"""C5 plan record: status rules, roles, lock and versioning. Every action is written to C8.

Controls enforced here:
  K3  a plan is marked reviewed only by the dentist, or by the hygienist naming the dentist who
      authorized it verbally; never with open flags or unresolved X-ray alerts
  K4  clinical fields lock on confirmation; a correction creates a new version
  K5  role-based permissions; refused actions are logged
  K6  append-only audit log with rule and model versions
"""
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

from .adapter import MockPracticeAdapter, QueueUnavailable
from .extraction import Extractor, verify
from .models import DEMO_USERS, EDITABLE, LOCKED, SYSTEM, XRAY_BLOCKING, Role, Status, User, Xray
from .vocab import FULL_MOUTH, PROCEDURES
from .xray_rules import RulesUnavailable, XrayRules, check_item

# The practice's real workflow: the hygienist goes over the draft with the dentist while the plan is
# presented to the patient, then marks it reviewed on the dentist's verbal authorization.
CLINICAL = {"submit_dictation", "edit_item", "add_item", "remove_item", "approve_item", "mark_wrong",
            "clear_note", "defer_xray", "record_xray", "recheck_xrays", "mark_reviewed", "reopen"}
PERMISSIONS: dict[Role, set[str]] = {
    Role.DENTIST: set(CLINICAL),
    Role.HYGIENIST: set(CLINICAL),
    Role.COORDINATOR: {"set_price", "retry_delivery"},
    Role.INSURANCE: set(),
    Role.SYSTEM: set(),
}

MAX_DELIVERY_ATTEMPTS = 3

CAPTURE_SPEECH = "speech, unedited"
CAPTURE_EDITED = "speech, then edited"
CAPTURE_TYPED = "typed"


class Refused(Exception):
    """The user's role or the plan's status does not allow this action."""


class Blocked(Exception):
    """The plan cannot be marked reviewed yet; `reasons` lists what is still open."""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _line(tooth, procedure) -> str:
    """How a plan line reads in the change history, e.g. 'crown, tooth 14'."""
    if procedure is None:
        return "procedure ?, tooth ?" if tooth is None else f"procedure ?, tooth {tooth}"
    if procedure in FULL_MOUTH:
        return procedure
    return f"{procedure}, tooth {tooth if tooth is not None else '?'}"


def dentists() -> list[User]:
    return [u for u in DEMO_USERS.values() if u.role == Role.DENTIST]


class PlanService:
    def __init__(self, conn: sqlite3.Connection, adapter: MockPracticeAdapter,
                 rules_path: str | Path, today=date.today):
        self.conn = conn
        self.adapter = adapter
        self.rules_path = Path(rules_path)
        self.today = today
        self.rules_down = False  # demo switch: rules file unavailable

    # ---------- reading ----------
    def plan(self, plan_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
        if row is None:
            raise KeyError(f"plan {plan_id} not found")
        return row

    def items(self, plan_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM items WHERE plan_id=? ORDER BY position, id", (plan_id,)).fetchall()

    def item(self, item_id: int) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(f"item {item_id} not found")
        return row

    def source(self, source_id: int) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()

    def versions(self, group_id: int) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM plans WHERE group_id=? ORDER BY version", (group_id,)).fetchall()

    def audit_for(self, plan_id: int | None = None) -> list[sqlite3.Row]:
        if plan_id is None:
            return self.conn.execute("SELECT * FROM audit ORDER BY id DESC").fetchall()
        group = self.plan(plan_id)["group_id"]
        return self.conn.execute(
            "SELECT * FROM audit WHERE plan_id IN (SELECT id FROM plans WHERE group_id=?) ORDER BY id", (group,)
        ).fetchall()

    def open_issues(self, plan_id: int) -> list[str]:
        """Everything that stops this plan from being marked reviewed."""
        p = self.plan(plan_id)
        reasons = []
        if p["note"]:
            reasons.append(f"Plan note: {p['note']}")
        for i, it in enumerate(self.items(plan_id), 1):
            if it["flag"]:
                reasons.append(f"Line {i}: {it['flag']}")
            elif it["procedure"] is None or (it["tooth"] is None and it["procedure"] not in FULL_MOUTH):
                reasons.append(f"Line {i}: tooth or procedure missing")
            if it["xray_status"] in XRAY_BLOCKING:
                reasons.append(f"Line {i}: X-ray {it['xray_status']} ({it['xray_required'] or 'rules'})")
        return reasons

    # ---------- audit (C8) ----------
    def _log(self, user: User, action: str, plan_id: int | None, outcome: str = "ok",
             from_status: str | None = None, to_status: str | None = None, detail: str = "",
             before: str | None = None, after: str | None = None) -> None:
        """One append-only row: who, when, what, and for changes to the plan the value before and after."""
        rv = mv = None
        if plan_id is not None:
            p = self.conn.execute("SELECT rules_version, model_version FROM plans WHERE id=?", (plan_id,)).fetchone()
            if p:
                rv, mv = p["rules_version"], p["model_version"]
        self.conn.execute(
            "INSERT INTO audit (ts, username, role, action, outcome, plan_id, from_status, to_status, detail,"
            " before_value, after_value, rules_version, model_version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_now(), user.username, user.role.value, action, outcome, plan_id, from_status, to_status, detail,
             before, after, rv, mv),
        )

    # ---------- guards (K3, K4, K5) ----------
    def _require(self, user: User, action: str, plan_id: int | None = None) -> None:
        if action not in PERMISSIONS[user.role]:
            self._log(user, action, plan_id, outcome="refused", detail=f"role {user.role.value} may not {action}")
            raise Refused(f"A {user.role.value} cannot {action.replace('_', ' ')}.")

    def _require_editable(self, user: User, action: str, plan_id: int) -> sqlite3.Row:
        p = self.plan(plan_id)
        if p["superseded_by"] is not None:
            self._log(user, action, plan_id, outcome="refused", detail="old version")
            raise Refused(f"Version {p['version']} was replaced by a newer version and cannot change.")
        if Status(p["status"]) not in EDITABLE:
            self._log(user, action, plan_id, outcome="refused", detail=f"plan is {p['status']} (locked)")
            raise Refused(f"The plan is {p['status']} and locked. Reopen it to make a correction.")
        return p

    @staticmethod
    def _check_values(tooth: int | None, procedure: str) -> None:
        if procedure not in PROCEDURES:
            raise ValueError(f"Unknown procedure '{procedure}'.")
        if procedure not in FULL_MOUTH and (tooth is None or not 1 <= tooth <= 32):
            raise ValueError("Tooth must be a number from 1 to 32.")

    # ---------- status ----------
    def _status_for(self, plan_id: int) -> Status:
        p = self.plan(plan_id)
        open_ = bool(p["note"]) or any(
            it["flag"] or it["procedure"] is None or (it["tooth"] is None and it["procedure"] not in FULL_MOUTH)
            for it in self.items(plan_id)
        )
        return Status.NEEDS_REVIEW if open_ else Status.DRAFT

    def _recompute(self, user: User, plan_id: int, action: str) -> None:
        """Draft when nothing is open, Needs review otherwise. Editable plans only."""
        p = self.plan(plan_id)
        if Status(p["status"]) not in EDITABLE:
            return
        new = self._status_for(plan_id)
        if new != p["status"]:
            self.conn.execute("UPDATE plans SET status=? WHERE id=?", (new.value, plan_id))
            self._log(user, f"status after {action}", plan_id, from_status=p["status"], to_status=new.value,
                      before=p["status"], after=new.value)

    # ---------- X-ray check (C4) ----------
    def _load_rules(self) -> XrayRules | None:
        if self.rules_down:
            return None
        try:
            return XrayRules.load(self.rules_path)
        except RulesUnavailable:
            return None

    def _check_xrays(self, plan_id: int) -> None:
        p = self.plan(plan_id)
        rules = self._load_rules()
        inventory = self.adapter.get_xrays(p["patient_id"])
        for it in self.items(plan_id):
            req, status = check_item(rules, inventory, it["procedure"], it["tooth"], self.today(), it["xray_status"])
            note = it["xray_note"] if status == Xray.DEFERRED else None
            self.conn.execute("UPDATE items SET xray_required=?, xray_status=?, xray_note=? WHERE id=?",
                              (req, status.value, note, it["id"]))
        self.conn.execute("UPDATE plans SET rules_version=? WHERE id=?",
                          (rules.version if rules else "unavailable", plan_id))

    # ---------- C1 capture -> C3 -> C4 -> C5 ----------
    @staticmethod
    def capture_method(text: str, raw_transcript: str | None) -> str:
        """How the dictation got into the system. Decided by the server, not the browser's claim."""
        if not (raw_transcript or "").strip():
            return CAPTURE_TYPED
        norm = lambda t: " ".join(t.split()).lower()
        return CAPTURE_SPEECH if norm(raw_transcript) == norm(text) else CAPTURE_EDITED

    def submit_dictation(self, user: User, patient_id: str, visit_id: str, text: str,
                         extractor: Extractor, raw_transcript: str | None = None) -> int:
        self._require(user, "submit_dictation")
        if not text.strip():
            raise ValueError("The dictation is empty.")
        if not self.conn.execute("SELECT 1 FROM patients WHERE id=?", (patient_id,)).fetchone():
            raise ValueError(f"Unknown patient '{patient_id}'.")
        method = self.capture_method(text, raw_transcript)
        cur = self.conn.execute(
            "INSERT INTO sources (patient_id, visit_id, text, created_by, created_at, raw_transcript, capture_method)"
            " VALUES (?,?,?,?,?,?,?)",
            (patient_id, visit_id, text, user.username, _now(),
             raw_transcript.strip() if method != CAPTURE_TYPED else None, method))
        source_id = cur.lastrowid
        result = extractor.extract(text)
        items = verify(text, result.items)
        notes = []
        if method == CAPTURE_EDITED:
            notes.append(f"The dictation was edited by {user.username} after speech capture. Check the highlighted "
                         "changes with the dentist, then clear this note.")
        if result.error:
            notes.append(f"AI extraction failed ({result.error}). Enter the plan lines by hand and check them "
                         "against the dictation.")
        note = " ".join(notes) or None
        cur = self.conn.execute(
            "INSERT INTO plans (version, patient_id, visit_id, source_id, status, note, model_version, created_at)"
            " VALUES (1,?,?,?,?,?,?,?)",
            (patient_id, visit_id, source_id, Status.DRAFT.value, note, result.model_version, _now()))
        plan_id = cur.lastrowid
        self.conn.execute("UPDATE plans SET group_id=? WHERE id=?", (plan_id, plan_id))
        for pos, c in enumerate(items):
            self.conn.execute(
                "INSERT INTO items (plan_id, position, tooth, procedure, excerpt_start, excerpt_end, origin, flag,"
                " xray_status) VALUES (?,?,?,?,?,?,?,?,?)",
                (plan_id, pos, c.tooth, c.procedure, c.excerpt_start, c.excerpt_end, "AI", c.flag, Xray.NOT_DONE.value))
        self._check_xrays(plan_id)
        initial = self._status_for(plan_id)
        self.conn.execute("UPDATE plans SET status=? WHERE id=?", (initial.value, plan_id))
        flagged = sum(1 for c in items if c.flag)
        self._log(user, "plan created from dictation", plan_id, to_status=initial.value,
                  detail=f"captured: {method}; {len(items)} lines, {flagged} flagged, {result.seconds:.2f}s"
                         + (f"; extraction error: {result.error}" if result.error else ""),
                  after=initial.value)
        for n, c in enumerate(items, 1):
            self._log(SYSTEM, "AI drafted line", plan_id, detail=f"line {n}" + (f"; flagged: {c.flag}" if c.flag else ""),
                      before="", after=_line(c.tooth, c.procedure))
        return plan_id

    def _number(self, item: sqlite3.Row) -> int:
        """The line number the user sees on the review screen."""
        ids = [it["id"] for it in self.items(item["plan_id"])]
        return ids.index(item["id"]) + 1 if item["id"] in ids else 0

    # ---------- review actions (C6) ----------
    def edit_item(self, user: User, item_id: int, tooth: int | None, procedure: str) -> None:
        it = self.item(item_id)
        self._require(user, "edit_item", it["plan_id"])
        self._require_editable(user, "edit_item", it["plan_id"])
        self._check_values(tooth, procedure)
        tooth = None if procedure in FULL_MOUTH else tooth
        # Editing the line during the review with the dentist resolves its flag; the history keeps both.
        self.conn.execute("UPDATE items SET tooth=?, procedure=?, origin=?, flag=NULL WHERE id=?",
                          (tooth, procedure, user.role.value, item_id))
        self._log(user, "edit line", it["plan_id"],
                  detail=f"line {self._number(it)}" + (f"; resolved flag: {it['flag']}" if it["flag"] else ""),
                  before=_line(it["tooth"], it["procedure"]), after=_line(tooth, procedure))
        self._check_xrays(it["plan_id"])
        self._recompute(user, it["plan_id"], "edit")

    def add_item(self, user: User, plan_id: int, tooth: int | None, procedure: str) -> None:
        self._require(user, "add_item", plan_id)
        self._require_editable(user, "add_item", plan_id)
        self._check_values(tooth, procedure)
        tooth = None if procedure in FULL_MOUTH else tooth
        pos = len(self.items(plan_id))
        self.conn.execute(
            "INSERT INTO items (plan_id, position, tooth, procedure, origin, xray_status) VALUES (?,?,?,?,?,?)",
            (plan_id, pos, tooth, procedure, user.role.value, Xray.NOT_DONE.value))
        self._log(user, "add line", plan_id, detail=f"line {len(self.items(plan_id))}", before="",
                  after=_line(tooth, procedure))
        self._check_xrays(plan_id)
        self._recompute(user, plan_id, "add")

    def remove_item(self, user: User, item_id: int) -> None:
        it = self.item(item_id)
        self._require(user, "remove_item", it["plan_id"])
        self._require_editable(user, "remove_item", it["plan_id"])
        number = self._number(it)
        self.conn.execute("DELETE FROM items WHERE id=?", (item_id,))
        self._log(user, "remove line", it["plan_id"], detail=f"line {number} (origin {it['origin']})",
                  before=_line(it["tooth"], it["procedure"]), after="removed")
        self._recompute(user, it["plan_id"], "remove")

    def approve_item(self, user: User, item_id: int) -> None:
        it = self.item(item_id)
        self._require(user, "approve_item", it["plan_id"])
        self._require_editable(user, "approve_item", it["plan_id"])
        if it["procedure"] is None or (it["tooth"] is None and it["procedure"] not in FULL_MOUTH):
            raise ValueError("Fill in the tooth and procedure before approving this line.")
        self.conn.execute("UPDATE items SET flag=NULL WHERE id=?", (item_id,))
        self._log(user, "approve line", it["plan_id"], detail=f"line {self._number(it)}: {_line(it['tooth'], it['procedure'])}",
                  before=f"flag: {it['flag']}" if it["flag"] else "no flag", after="approved")
        self._recompute(user, it["plan_id"], "approve")

    def mark_wrong(self, user: User, item_id: int, reason: str) -> None:
        it = self.item(item_id)
        self._require(user, "mark_wrong", it["plan_id"])
        self._require_editable(user, "mark_wrong", it["plan_id"])
        reason = reason.strip() or f"Marked wrong by {user.role.value}"
        self.conn.execute("UPDATE items SET flag=? WHERE id=?", (reason, item_id))
        self._log(user, "mark line wrong", it["plan_id"], detail=f"line {self._number(it)}: {_line(it['tooth'], it['procedure'])}",
                  before=f"flag: {it['flag']}" if it["flag"] else "no flag", after=f"flag: {reason}")
        self._recompute(user, it["plan_id"], "mark wrong")

    def clear_note(self, user: User, plan_id: int) -> None:
        self._require(user, "clear_note", plan_id)
        p = self._require_editable(user, "clear_note", plan_id)
        self.conn.execute("UPDATE plans SET note=NULL WHERE id=?", (plan_id,))
        self._log(user, "clear plan note", plan_id, before=p["note"] or "", after="cleared")
        self._recompute(user, plan_id, "clear note")

    def defer_xray(self, user: User, item_id: int, reason: str) -> None:
        it = self.item(item_id)
        self._require(user, "defer_xray", it["plan_id"])
        self._require_editable(user, "defer_xray", it["plan_id"])
        if not reason.strip():
            raise ValueError("A reason is required to defer an X-ray.")
        if it["xray_status"] not in XRAY_BLOCKING:
            raise ValueError("This line has no open X-ray alert.")
        self.conn.execute("UPDATE items SET xray_status=?, xray_note=? WHERE id=?",
                          (Xray.DEFERRED.value, reason.strip(), item_id))
        self._log(user, "defer X-ray", it["plan_id"], detail=f"line {self._number(it)}: {_line(it['tooth'], it['procedure'])}",
                  before=f"X-ray {it['xray_status']}", after=f"X-ray deferred: {reason.strip()}")

    def record_xray(self, user: User, item_id: int) -> None:
        """The hygienist took the missing X-ray; it goes into the (mock) inventory."""
        it = self.item(item_id)
        self._require(user, "record_xray", it["plan_id"])
        self._require_editable(user, "record_xray", it["plan_id"])
        if not it["xray_required"]:
            raise ValueError("This line needs no X-ray.")
        p = self.plan(it["plan_id"])
        self.adapter.add_xray(p["patient_id"], it["xray_required"], it["tooth"] if it["procedure"] not in FULL_MOUTH else None,
                              self.today().isoformat())
        self._log(user, "record X-ray taken", it["plan_id"], detail=f"line {self._number(it)}: {it['xray_required']}",
                  before=f"X-ray {it['xray_status']}", after="X-ray taken today")
        self._check_xrays(it["plan_id"])

    def recheck_xrays(self, user: User, plan_id: int) -> None:
        self._require(user, "recheck_xrays", plan_id)
        self._require_editable(user, "recheck_xrays", plan_id)
        self._check_xrays(plan_id)
        self._log(user, "re-run X-ray check", plan_id)

    # ---------- mark reviewed (K3) and deliver (C7) ----------
    def mark_reviewed(self, user: User, plan_id: int, authorized_by: str | None = None) -> None:
        """The plan was gone over with the dentist. A dentist authorizes it themself; a hygienist must
        name the dentist who gave the verbal authorization. Locks the plan and sends it to the front desk."""
        self._require(user, "mark_reviewed", plan_id)
        p = self._require_editable(user, "mark_reviewed", plan_id)
        if user.role == Role.DENTIST:
            authorized_by = user.username
        dentist = DEMO_USERS.get(authorized_by or "")
        if dentist is None or dentist.role != Role.DENTIST:
            self._log(user, "mark reviewed", plan_id, outcome="refused", detail="no authorizing dentist named")
            raise Refused("Choose the dentist who authorized this plan.")
        reasons = self.open_issues(plan_id)
        if reasons:
            self._log(user, "mark reviewed", plan_id, outcome="refused", detail="; ".join(reasons))
            raise Blocked(reasons)
        self._lock_and_send(user, plan_id, p["status"], dentist)

    def _lock_and_send(self, user: User, plan_id: int, from_status: str, dentist: User) -> None:
        self.conn.execute("UPDATE plans SET status=?, confirmed_by=?, confirmed_at=?, authorized_by=? WHERE id=?",
                          (Status.REVIEWED.value, user.username, _now(), dentist.username, plan_id))
        how = "by the dentist" if user.username == dentist.username else f"on {dentist.name}'s verbal authorization"
        self._log(user, "marked reviewed and locked", plan_id, from_status=from_status,
                  to_status=Status.REVIEWED.value, detail=how, before=from_status,
                  after=f"{Status.REVIEWED.value} (authorized by {dentist.name})")
        if self.items(plan_id):
            self.deliver(plan_id)
        else:
            self._log(SYSTEM, "no treatment: kept in patient file, not sent", plan_id)

    def payload(self, plan_id: int) -> dict:
        p = self.plan(plan_id)
        return {
            "plan_id": p["id"], "version": p["version"], "patient_id": p["patient_id"], "visit_id": p["visit_id"],
            "reviewed_by": p["confirmed_by"], "authorized_by": p["authorized_by"], "reviewed_at": p["confirmed_at"],
            "items": [{"tooth": it["tooth"], "procedure": it["procedure"], "xray": it["xray_status"],
                       "xray_note": it["xray_note"]} for it in self.items(plan_id)],
        }

    def deliver(self, plan_id: int) -> None:
        p = self.plan(plan_id)
        if p["status"] not in (Status.REVIEWED, Status.DELIVERY_FAILED) or p["superseded_by"] is not None:
            raise Refused("Only the current reviewed version can be delivered.")
        payload = self.payload(plan_id)
        for attempt in range(1, MAX_DELIVERY_ATTEMPTS + 1):
            try:
                self.adapter.deliver(plan_id, payload)
            except QueueUnavailable as exc:
                self.conn.execute("UPDATE plans SET delivery_attempts=delivery_attempts+1 WHERE id=?", (plan_id,))
                self._log(SYSTEM, "delivery attempt", plan_id, outcome="failed", detail=f"attempt {attempt}: {exc}")
                continue
            self.conn.execute("UPDATE plans SET status=?, delivered_at=?, delivery_attempts=delivery_attempts+1"
                              " WHERE id=?", (Status.DELIVERED.value, _now(), plan_id))
            self._log(SYSTEM, "delivered to coordinator queue", plan_id, from_status=p["status"],
                      to_status=Status.DELIVERED.value, detail=f"attempt {attempt}")
            return
        self.conn.execute("UPDATE plans SET status=? WHERE id=?", (Status.DELIVERY_FAILED.value, plan_id))
        self._log(SYSTEM, "delivery failed: coordinator alerted", plan_id, from_status=p["status"],
                  to_status=Status.DELIVERY_FAILED.value)

    def retry_delivery(self, user: User, plan_id: int) -> None:
        self._require(user, "retry_delivery", plan_id)
        if self.plan(plan_id)["status"] != Status.DELIVERY_FAILED:
            raise Refused("Only a plan in Delivery failed can be retried.")
        self._log(user, "retry delivery", plan_id)
        self.deliver(plan_id)

    # ---------- coordinator ----------
    def set_price(self, user: User, item_id: int, price: float) -> None:
        it = self.item(item_id)
        self._require(user, "set_price", it["plan_id"])
        p = self.plan(it["plan_id"])
        if p["status"] not in (Status.REVIEWED, Status.DELIVERED) or p["superseded_by"] is not None:
            self._log(user, "set price", it["plan_id"], outcome="refused", detail=f"plan is {p['status']}")
            raise Refused("Prices are added only to the current reviewed plan.")
        if price < 0:
            raise ValueError("Price cannot be negative.")
        self.conn.execute("UPDATE items SET price=? WHERE id=?", (price, item_id))
        self._log(user, "set price", it["plan_id"], detail=f"line {self._number(it)}: {_line(it['tooth'], it['procedure'])}",
                  before="" if it["price"] is None else f"{it['price']:.2f}", after=f"{price:.2f}")

    # ---------- correction after the lock (K4) ----------
    def reopen(self, user: User, plan_id: int, reason: str, item_id: int | None = None,
               tooth: int | None = None, procedure: str | None = None) -> int:
        """Correction after the plan was sent: a new version, the old one kept unchanged.
        A dentist's line correction is their own authorization, so it goes to the front desk at once
        (if nothing else is open). A hygienist's correction must be marked reviewed again."""
        self._require(user, "reopen", plan_id)
        p = self.plan(plan_id)
        if Status(p["status"]) not in LOCKED or p["superseded_by"] is not None:
            self._log(user, "reopen", plan_id, outcome="refused", detail=f"plan is {p['status']}")
            raise Refused("Only the current reviewed version can be corrected.")
        if not reason.strip():
            raise ValueError("A reason is required to correct a reviewed plan.")
        if item_id is not None:
            self._check_values(tooth, procedure)
        cur = self.conn.execute(
            "INSERT INTO plans (group_id, version, patient_id, visit_id, source_id, status, note, rules_version,"
            " model_version, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (p["group_id"], p["version"] + 1, p["patient_id"], p["visit_id"], p["source_id"],
             Status.NEEDS_REVIEW.value, None if item_id else f"Reopened: {reason.strip()}",
             p["rules_version"], p["model_version"], _now()))
        new_id = cur.lastrowid
        by_dentist = user.role == Role.DENTIST
        old_line = None
        for it in self.items(plan_id):
            fields = dict(it)
            if it["id"] == item_id:
                old_line = _line(it["tooth"], it["procedure"])
                fields.update(tooth=None if procedure in FULL_MOUTH else tooth, procedure=procedure,
                              origin=user.role.value,
                              flag=None if by_dentist else f"Correction after review: {reason.strip()}")
            self.conn.execute(
                "INSERT INTO items (plan_id, position, tooth, procedure, excerpt_start, excerpt_end, origin, flag,"
                " xray_required, xray_status, xray_note, price) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (new_id, fields["position"], fields["tooth"], fields["procedure"], fields["excerpt_start"],
                 fields["excerpt_end"], fields["origin"], fields["flag"], fields["xray_required"],
                 fields["xray_status"], fields["xray_note"], fields["price"]))
        self.conn.execute("UPDATE plans SET superseded_by=? WHERE id=?", (new_id, plan_id))
        self._log(user, "reopen: old version kept", plan_id, detail=f"replaced by version {p['version'] + 1}: {reason}")
        self._log(user, "reopen: new version", new_id, to_status=Status.NEEDS_REVIEW.value, detail=reason,
                  after=Status.NEEDS_REVIEW.value)
        if old_line is not None:
            self._log(user, "correct line", new_id, detail=reason.strip(), before=old_line,
                      after=_line(None if procedure in FULL_MOUTH else tooth, procedure))
        self._check_xrays(new_id)
        self._recompute(user, new_id, "correction")
        if by_dentist and not self.open_issues(new_id):
            self._lock_and_send(user, new_id, self.plan(new_id)["status"], user)
        return new_id

    # ---------- lists for screens ----------
    def plans_by_status(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT p.*, pt.name AS patient_name FROM plans p JOIN patients pt ON pt.id=p.patient_id"
            " WHERE p.superseded_by IS NULL ORDER BY p.id DESC").fetchall()

    def coordinator_queue(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT p.*, pt.name AS patient_name FROM plans p JOIN patients pt ON pt.id=p.patient_id"
            " WHERE p.status IN (?,?) ORDER BY p.id DESC",
            (Status.DELIVERED.value, Status.DELIVERY_FAILED.value)).fetchall()

    def xray_followups(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT i.*, p.patient_id, p.version, p.status, pt.name AS patient_name FROM items i"
            " JOIN plans p ON p.id=i.plan_id JOIN patients pt ON pt.id=p.patient_id"
            " WHERE p.superseded_by IS NULL AND i.xray_status IN (?,?,?) ORDER BY p.id DESC",
            (Xray.DEFERRED.value, Xray.MISSING.value, Xray.NOT_DONE.value)).fetchall()

    def patients(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM patients ORDER BY id").fetchall()

    def payload_json(self, plan_id: int) -> str:
        return json.dumps(self.payload(plan_id), indent=2)
