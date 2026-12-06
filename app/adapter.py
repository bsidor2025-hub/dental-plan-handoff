"""C7 practice software adapter. A mock: the practice's real software is not known yet (A2, open question Q1).

It reads the X-ray inventory and writes confirmed plans to the coordinator's queue.
`down` and `xrays_down` let the demo show the failure paths.
"""
import json
import sqlite3
from datetime import datetime


class QueueUnavailable(Exception):
    pass


class MockPracticeAdapter:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.down = False        # coordinator queue unreachable
        self.xrays_down = False  # X-ray inventory unreachable

    def get_xrays(self, patient_id: str) -> list[dict] | None:
        if self.xrays_down:
            return None
        rows = self.conn.execute(
            "SELECT kind, tooth, taken_on FROM xrays WHERE patient_id=?", (patient_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def add_xray(self, patient_id: str, kind: str, tooth: int | None, taken_on: str) -> None:
        self.conn.execute(
            "INSERT INTO xrays (patient_id, kind, tooth, taken_on) VALUES (?,?,?,?)",
            (patient_id, kind, tooth, taken_on),
        )

    def deliver(self, plan_id: int, payload: dict) -> None:
        if self.down:
            raise QueueUnavailable("coordinator queue did not answer")
        self.conn.execute(
            "INSERT INTO coordinator_queue (plan_id, payload, received_at) VALUES (?,?,?)",
            (plan_id, json.dumps(payload, sort_keys=True), datetime.now().isoformat(timespec="seconds")),
        )

    def received(self, plan_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT payload FROM coordinator_queue WHERE plan_id=? ORDER BY id DESC LIMIT 1", (plan_id,)
        ).fetchone()
        return json.loads(row["payload"]) if row else None
