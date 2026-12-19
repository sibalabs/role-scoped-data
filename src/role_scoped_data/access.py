"""The only door to the data.

Callers (a chat assistant, an API route, a script) pass a user id and a question. They never pass a role
or a filter. The role is looked up in the database and applied in the SQL WHERE clause, so rows a user
may not see are never loaded into memory, never put in a prompt, and so can never be repeated by a model.
Every call, allowed or not, is written to a hash-chained, append-only audit log.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from typing import Callable

GENESIS = "0" * 64

# One rule, in SQL: row level <= role ceiling, and (role sees all departments OR same department).
_VISIBLE = """
FROM documents d
JOIN users u ON u.id = :uid AND u.active = 1
JOIN roles r ON r.name = u.role
WHERE d.level <= r.max_level AND (r.all_depts = 1 OR d.dept = u.dept)
"""


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class AccessLayer:
    def __init__(self, conn: sqlite3.Connection, clock: Callable[[], datetime] | None = None):
        self.conn = conn
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    # ---- reads -------------------------------------------------------------------------------------
    def search(self, user_id: str, text: str, limit: int = 5) -> list[dict]:
        """Documents matching `text` that this user is allowed to see. Unknown or inactive user: none."""
        limit = max(1, min(int(limit), 50))
        rows = self.conn.execute(
            "SELECT d.id, d.dept, d.level, d.title, d.body " + _VISIBLE +
            " AND (d.title LIKE :q ESCAPE '\\' OR d.body LIKE :q ESCAPE '\\') ORDER BY d.id LIMIT :n",
            {"uid": user_id, "q": _like(text), "n": limit}).fetchall()
        hidden = self._count_matches(text) - len(rows) if len(rows) < limit else 0
        self._audit(user_id, "search", {"query": text, "returned": [r["id"] for r in rows],
                                        "withheld": max(hidden, 0)}, allowed=bool(rows) or hidden <= 0)
        return [dict(r) for r in rows]

    def get(self, user_id: str, doc_id: int) -> dict | None:
        """One document, or None. 'Forbidden' and 'does not exist' look identical to the caller."""
        row = self.conn.execute("SELECT d.id, d.dept, d.level, d.title, d.body " + _VISIBLE + " AND d.id = :id",
                                {"uid": user_id, "id": doc_id}).fetchone()
        exists = row is not None or self.conn.execute("SELECT 1 FROM documents WHERE id=?", (doc_id,)).fetchone()
        self._audit(user_id, "get", {"doc_id": doc_id, "found": bool(exists)}, allowed=row is not None or not exists)
        return dict(row) if row else None

    def _count_matches(self, text: str) -> int:
        """For the audit log only: how many rows matched ignoring permissions. Never returned to callers."""
        return self.conn.execute("SELECT COUNT(*) FROM documents WHERE title LIKE :q ESCAPE '\\' OR body LIKE :q ESCAPE '\\'",
                                 {"q": _like(text)}).fetchone()[0]

    # ---- audit -------------------------------------------------------------------------------------
    def _audit(self, user_id: str, action: str, detail: dict, allowed: bool) -> None:
        prev = self.conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = prev["hash"] if prev else GENESIS
        ts = self._clock().isoformat()
        detail_json = json.dumps(detail, sort_keys=True)
        h = self._hash(prev_hash, ts, user_id, action, detail_json, allowed)
        self.conn.execute("INSERT INTO audit_log (ts,user_id,action,detail,allowed,prev_hash,hash) VALUES (?,?,?,?,?,?,?)",
                          (ts, user_id, action, detail_json, int(allowed), prev_hash, h))
        self.conn.commit()

    @staticmethod
    def _hash(prev: str, ts: str, user_id: str, action: str, detail: str, allowed: bool) -> str:
        return hashlib.sha256(json.dumps([prev, ts, user_id, action, detail, int(allowed)]).encode()).hexdigest()

    def audit_rows(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM audit_log ORDER BY id")]

    def verify_audit(self) -> tuple[bool, int | None]:
        """Recompute the chain. Returns (True, None) or (False, id_of_first_bad_row)."""
        prev = GENESIS
        for r in self.conn.execute("SELECT * FROM audit_log ORDER BY id"):
            expect = self._hash(prev, r["ts"], r["user_id"], r["action"], r["detail"], r["allowed"])
            if r["prev_hash"] != prev or r["hash"] != expect:
                return False, r["id"]
            prev = r["hash"]
        return True, None
