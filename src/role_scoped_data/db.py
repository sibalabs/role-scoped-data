"""Schema. The security rules live here, in the database, not in application or prompt code."""
import sqlite3

SCHEMA = """
CREATE TABLE roles (
    name      TEXT PRIMARY KEY,
    max_level INTEGER NOT NULL CHECK (max_level BETWEEN 1 AND 3),  -- 1 public, 2 internal, 3 restricted
    all_depts INTEGER NOT NULL DEFAULT 0                           -- 1 = may read every department
);
CREATE TABLE users (
    id     TEXT PRIMARY KEY,
    role   TEXT NOT NULL REFERENCES roles(name),
    dept   TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE documents (
    id    INTEGER PRIMARY KEY,
    dept  TEXT NOT NULL,
    level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 3),
    title TEXT NOT NULL,
    body  TEXT NOT NULL
);
CREATE TABLE audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    user_id   TEXT,
    action    TEXT NOT NULL,
    detail    TEXT NOT NULL,
    allowed   INTEGER NOT NULL,
    prev_hash TEXT NOT NULL,
    hash      TEXT NOT NULL
);
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def seed_demo(conn: sqlite3.Connection) -> None:
    """Invented data for the demo and tests."""
    conn.executemany("INSERT INTO roles VALUES (?,?,?)",
                     [("staff", 2, 0), ("manager", 3, 0), ("admin", 3, 1)])
    conn.executemany("INSERT INTO users VALUES (?,?,?,1)",
                     [("sam", "staff", "ops"), ("maria", "manager", "ops"), ("ada", "admin", "it")])
    conn.executemany("INSERT INTO documents (dept,level,title,body) VALUES (?,?,?,?)", [
        ("ops", 1, "Holiday calendar", "Office closed on public holidays."),
        ("ops", 2, "Returns process", "Returns are accepted within 30 days with a receipt."),
        ("ops", 3, "Ops salary bands", "Senior coordinator salary band: 62,000 to 71,000."),
        ("fin", 2, "Expense policy", "Client meals are reimbursed up to $75 per person."),
        ("fin", 3, "Payroll run notes", "Payroll salary file is exported on the 25th."),
    ])
    conn.commit()
