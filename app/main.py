"""FastAPI app: the screens (C1 capture form, C6 review screen, coordinator queue, insurance view).

Run:  uvicorn app.main:app --reload
"""
import difflib
import os
import secrets
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .adapter import MockPracticeAdapter
from .db import connect, seed
from .extraction import get_extractor
from .models import DEMO_USERS, Role, Status, User
from .plans import Blocked, PlanService, Refused, dentists
from .vocab import FULL_MOUTH, PROCEDURES

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent


class LoginRequired(Exception):
    def __init__(self, locked: bool = False):
        self.locked = locked


def _int_or_none(v: str | None) -> int | None:
    v = (v or "").strip()
    return int(v) if v.isdigit() else None


def highlight(text: str, items) -> list[tuple[str, int | None]]:
    """Split the dictation into (text, line number) pieces so cited words can be highlighted."""
    spans = sorted(((it["excerpt_start"], it["excerpt_end"], n) for n, it in enumerate(items, 1)
                    if it["excerpt_start"] is not None), key=lambda s: s[0])
    out, pos = [], 0
    for s, e, n in spans:
        if s < pos:  # overlapping citation: keep the first highlight
            continue
        if s > pos:
            out.append((text[pos:s], None))
        out.append((text[s:e], n))
        pos = e
    if pos < len(text):
        out.append((text[pos:], None))
    return out


def word_diff(heard: str | None, submitted: str) -> list[tuple[str, str]]:
    """Words the hygienist changed after speech capture: ('same'|'removed'|'added', text)."""
    if not heard:
        return []
    a, b = heard.split(), submitted.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=[w.lower() for w in a], b=[w.lower() for w in b]).get_opcodes():
        if op == "equal":
            out.append(("same", " ".join(b[j1:j2])))
        else:
            if i2 > i1:
                out.append(("removed", " ".join(a[i1:i2])))
            if j2 > j1:
                out.append(("added", " ".join(b[j1:j2])))
    return out


def create_app(db_path: str | Path | None = None, idle_seconds: int | None = None, extractor=None) -> FastAPI:
    db_path = db_path or os.environ.get("DPH_DB", ROOT / "data" / "app.db")
    idle = idle_seconds if idle_seconds is not None else int(os.environ.get("DPH_IDLE_SECONDS", "120"))
    conn = connect(db_path)
    seed(conn, ROOT / "data" / "synthetic" / "seed.json")
    adapter = MockPracticeAdapter(conn)
    svc = PlanService(conn, adapter, ROOT / "config" / "xray_rules.json")
    sessions: dict[str, dict] = {}

    app = FastAPI(title="Verified Treatment-Plan Handoff", version="1.0.0",
                  description="Prototype for a dental practice. Synthetic data only.")
    app.state.svc, app.state.adapter, app.state.sessions = svc, adapter, sessions
    app.state.extractor = extractor or get_extractor()
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(Status=Status, Role=Role, PROCEDURES=list(PROCEDURES), FULL_MOUTH=FULL_MOUTH,
                                 idle_seconds=idle, DENTISTS=dentists(),
                                 NAMES={u.username: u.name for u in [*DEMO_USERS.values()]} | {"system": "System"})

    # ---------- session and screen lock (K5, NFR-02) ----------
    def current_user(request: Request) -> User:
        token = request.cookies.get("dph_session")
        s = sessions.get(token or "")
        if s is None:
            raise LoginRequired()
        if time.monotonic() - s["last"] > idle:
            sessions.pop(token, None)
            raise LoginRequired(locked=True)
        s["last"] = time.monotonic()
        return DEMO_USERS[s["user"]]

    @app.exception_handler(LoginRequired)
    async def _login(request: Request, exc: LoginRequired):
        return RedirectResponse("/login?locked=1" if exc.locked else "/login", status_code=303)

    def render(request: Request, name: str, user: User | None, **ctx):
        ctx.update(user=user, msg=request.query_params.get("msg"), error=request.query_params.get("error"),
                   extractor_name=app.state.extractor.model_version)
        return templates.TemplateResponse(request, name, ctx)

    def back(url: str, msg: str | None = None, error: str | None = None) -> RedirectResponse:
        q = f"?msg={quote(msg)}" if msg else f"?error={quote(error)}" if error else ""
        return RedirectResponse(url + q, status_code=303)

    def act(url: str, fn, ok: str) -> RedirectResponse:
        """Run a plan action and come back to the page with the result or the refusal."""
        try:
            fn()
        except Blocked as exc:
            return back(url, error="Cannot mark reviewed yet: " + " | ".join(exc.reasons))
        except (Refused, ValueError, KeyError) as exc:
            return back(url, error=str(exc))
        return back(url, msg=ok)

    # ---------- sign-in ----------
    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, locked: int = 0):
        return render(request, "login.html", None, users=DEMO_USERS.values(), locked=locked)

    @app.post("/login")
    def login(username: str = Form(...)):
        if username not in DEMO_USERS:
            return back("/login", error="Unknown user")
        token = secrets.token_urlsafe(24)
        sessions[token] = {"user": username, "last": time.monotonic()}
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie("dph_session", token, httponly=True, samesite="strict")
        return resp

    @app.post("/keepalive")
    def keepalive(request: Request):
        """Sent every 30 s by the dictation page while Dictate is listening (NFR-02 lock paused, not removed)."""
        current_user(request)
        return {"ok": True}

    @app.post("/logout")
    def logout(request: Request):
        sessions.pop(request.cookies.get("dph_session", ""), None)
        return RedirectResponse("/login", status_code=303)

    # ---------- home ----------
    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        user = current_user(request)
        if user.role == Role.COORDINATOR:
            return RedirectResponse("/queue", status_code=303)
        if user.role == Role.INSURANCE:
            return RedirectResponse("/insurance", status_code=303)
        return render(request, "home.html", user, plans=svc.plans_by_status())

    # ---------- C1 capture ----------
    @app.get("/dictation/new", response_class=HTMLResponse)
    def new_dictation(request: Request):
        user = current_user(request)
        return render(request, "dictation.html", user, patients=svc.patients())

    @app.post("/dictation")
    def submit_dictation(request: Request, patient_id: str = Form(...), visit_id: str = Form(...),
                         text: str = Form(...), raw_transcript: str = Form("")):
        user = current_user(request)
        try:
            pid = svc.submit_dictation(user, patient_id, visit_id.strip() or "visit", text, app.state.extractor,
                                       raw_transcript=raw_transcript)
        except (Refused, ValueError) as exc:
            return back("/dictation/new", error=str(exc))
        return back(f"/plans/{pid}", msg="Draft plan created. Check each line against the highlighted words.")

    # ---------- C6 review screen ----------
    @app.get("/plans/{plan_id}", response_class=HTMLResponse)
    def plan_page(request: Request, plan_id: int):
        user = current_user(request)
        try:
            p = svc.plan(plan_id)
        except KeyError:
            return back("/", error=f"Plan {plan_id} not found")
        items = svc.items(plan_id)
        src = svc.source(p["source_id"])
        return render(request, "plan.html", user, p=p, items=items, src=src,
                      pieces=highlight(src["text"], items), issues=svc.open_issues(plan_id),
                      diff=word_diff(src["raw_transcript"], src["text"]),
                      versions=svc.versions(p["group_id"]), audit=svc.audit_for(plan_id),
                      patient=svc.conn.execute("SELECT * FROM patients WHERE id=?", (p["patient_id"],)).fetchone())

    @app.post("/plans/{plan_id}/review")
    def mark_reviewed(request: Request, plan_id: int, authorized_by: str = Form("")):
        user = current_user(request)
        return act(f"/plans/{plan_id}", lambda: svc.mark_reviewed(user, plan_id, authorized_by or None),
                   "Plan marked reviewed, locked and sent to the front desk.")

    @app.post("/plans/{plan_id}/add")
    def add_item(request: Request, plan_id: int, procedure: str = Form(...), tooth: str = Form("")):
        user = current_user(request)
        return act(f"/plans/{plan_id}", lambda: svc.add_item(user, plan_id, _int_or_none(tooth), procedure),
                   "Line added.")

    @app.post("/plans/{plan_id}/clear-note")
    def clear_note(request: Request, plan_id: int):
        user = current_user(request)
        return act(f"/plans/{plan_id}", lambda: svc.clear_note(user, plan_id), "Plan note cleared.")

    @app.post("/plans/{plan_id}/recheck")
    def recheck(request: Request, plan_id: int):
        user = current_user(request)
        return act(f"/plans/{plan_id}", lambda: svc.recheck_xrays(user, plan_id), "X-ray check re-run.")

    @app.post("/plans/{plan_id}/reopen")
    def reopen(request: Request, plan_id: int, reason: str = Form(""), item_id: str = Form(""),
               procedure: str = Form(""), tooth: str = Form("")):
        user = current_user(request)
        try:
            new = svc.reopen(user, plan_id, reason, _int_or_none(item_id), _int_or_none(tooth), procedure or None)
        except (Refused, ValueError, KeyError) as exc:
            return back(f"/plans/{plan_id}", error=str(exc))
        if svc.plan(new)["status"] in (Status.DELIVERED, Status.REVIEWED, Status.DELIVERY_FAILED):
            return back(f"/plans/{new}", msg="Dentist's correction saved as a new version and sent to the front desk.")
        return back(f"/plans/{new}", msg="New version created. Go over it with the dentist and mark it reviewed again.")

    @app.post("/plans/{plan_id}/retry")
    def retry(request: Request, plan_id: int):
        user = current_user(request)
        return act("/queue", lambda: svc.retry_delivery(user, plan_id), "Delivery retried.")

    def item_plan(item_id: int) -> int:
        return svc.item(item_id)["plan_id"]

    @app.post("/items/{item_id}/edit")
    def edit_item(request: Request, item_id: int, procedure: str = Form(...), tooth: str = Form("")):
        user = current_user(request)
        return act(f"/plans/{item_plan(item_id)}",
                   lambda: svc.edit_item(user, item_id, _int_or_none(tooth), procedure), "Line updated.")

    @app.post("/items/{item_id}/approve")
    def approve(request: Request, item_id: int):
        user = current_user(request)
        return act(f"/plans/{item_plan(item_id)}", lambda: svc.approve_item(user, item_id), "Line approved.")

    @app.post("/items/{item_id}/wrong")
    def wrong(request: Request, item_id: int, reason: str = Form("")):
        user = current_user(request)
        return act(f"/plans/{item_plan(item_id)}", lambda: svc.mark_wrong(user, item_id, reason), "Line flagged.")

    @app.post("/items/{item_id}/remove")
    def remove(request: Request, item_id: int):
        user = current_user(request)
        pid = item_plan(item_id)
        return act(f"/plans/{pid}", lambda: svc.remove_item(user, item_id), "Line removed.")

    @app.post("/items/{item_id}/defer")
    def defer(request: Request, item_id: int, reason: str = Form("")):
        user = current_user(request)
        return act(f"/plans/{item_plan(item_id)}", lambda: svc.defer_xray(user, item_id, reason), "X-ray deferred.")

    @app.post("/items/{item_id}/xray-taken")
    def xray_taken(request: Request, item_id: int):
        user = current_user(request)
        return act(f"/plans/{item_plan(item_id)}", lambda: svc.record_xray(user, item_id), "X-ray recorded.")

    @app.post("/items/{item_id}/price")
    def price(request: Request, item_id: int, price: str = Form(...)):
        user = current_user(request)
        try:
            value = float(price)
        except ValueError:
            return back("/queue", error="Price must be a number.")
        return act("/queue", lambda: svc.set_price(user, item_id, value), "Price saved.")

    # ---------- coordinator, insurance, audit, demo switches ----------
    @app.get("/queue", response_class=HTMLResponse)
    def queue(request: Request):
        user = current_user(request)
        plans = [(p, svc.items(p["id"])) for p in svc.coordinator_queue()]
        return render(request, "queue.html", user, plans=plans)

    @app.get("/insurance", response_class=HTMLResponse)
    def insurance(request: Request):
        user = current_user(request)
        rules = svc._load_rules()
        return render(request, "insurance.html", user, followups=svc.xray_followups(), rules=rules)

    @app.get("/audit", response_class=HTMLResponse)
    def audit(request: Request):
        user = current_user(request)
        return render(request, "audit.html", user, rows=svc.audit_for())

    @app.get("/demo", response_class=HTMLResponse)
    def demo(request: Request):
        user = current_user(request)
        return render(request, "demo.html", user, adapter=adapter, svc=svc)

    @app.post("/demo")
    def demo_set(request: Request, queue_down: str = Form(""), xrays_down: str = Form(""), rules_down: str = Form("")):
        current_user(request)
        adapter.down, adapter.xrays_down, svc.rules_down = bool(queue_down), bool(xrays_down), bool(rules_down)
        return back("/demo", msg="Failure switches updated.")

    return app


app = create_app() if os.environ.get("DPH_NO_AUTOAPP") != "1" else None
