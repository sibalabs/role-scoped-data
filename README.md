<div align="center">

# role-scoped-data

**Filter by role in the database, not in the chat. Log every access in a log nobody can quietly edit.**

![python](https://img.shields.io/badge/python-3.10%2B-blue) ![deps](https://img.shields.io/badge/dependencies-0-brightgreen) ![tests](https://img.shields.io/badge/tests-12%20passing-brightgreen) ![license](https://img.shields.io/badge/license-MIT-lightgrey)

</div>

---

## The problem

A common way to build an "AI assistant over company data" is to load everything into the prompt and write *"don't reveal salary data to staff"*. That is a polite request to a model, and a clever question can undo it.

The safe version is simpler: **a person who isn't allowed to see a row never has that row loaded at all.** If the data never reaches the model, the model can't repeat it, however it's asked.

```
 user id + question ──► AccessLayer ──► SQL WHERE (role looked up in the DB) ──► only permitted rows ──► model / UI
                             │
                             └──► audit_log  (append-only, hash-chained; denied attempts are recorded too)
```

## Quick start

```bash
pip install -e .
python examples/demo.py
```

```python
from role_scoped_data import AccessLayer, connect, init_db, seed_demo

conn = connect(); init_db(conn); seed_demo(conn)
data = AccessLayer(conn)

data.search("sam", "salary")     # staff   -> []                               (hidden by the database)
data.search("maria", "salary")   # manager -> [Ops salary bands]               (own department, restricted ok)
data.search("ada", "salary")     # admin   -> [Ops salary bands, Payroll run notes]
data.verify_audit()              # (True, None)
```

## The access rule

One rule, written once, in SQL (`access.py`):

> A row is visible if its `level` is at most the user's role ceiling, **and** (the role may see all departments **or** the row is in the user's own department).

| Role | Max level | Departments |
|---|---|---|
| `staff` | 2 (internal) | own only |
| `manager` | 3 (restricted) | own only |
| `admin` | 3 (restricted) | all |

Levels: `1` public, `2` internal, `3` restricted. Edit the `roles` table to change who sees what. No code changes.

## Security properties (and the tests that prove them)

| Property | How | Test |
|---|---|---|
| Role comes from the database, never from the caller | Callers pass a user id only; the role is joined in SQL | `test_staff_sees_only_own_department...` |
| Hidden rows are never loaded | Filtering is in `WHERE`, not after fetching | `test_restricted_rows_never_reach_a_staff_user...` |
| Default deny | Unknown or inactive users match no rows | `test_unknown_and_inactive_users_get_nothing` |
| No existence leaks | `get()` returns `None` for forbidden and missing alike | `test_get_hides_forbidden_and_missing_the_same_way` |
| No injection through the question | Parameterised queries; `%` and `_` are escaped | `test_like_wildcards...` |
| Every access is logged, denied ones too | Written on every `search` / `get`, with how many rows were withheld | `test_every_access_is_logged...` |
| Log can't be edited or deleted | `BEFORE UPDATE/DELETE` triggers abort | `test_audit_log_cannot_be_updated_or_deleted` |
| Tampering is detectable anyway | Each row hashes the previous one (SHA-256 chain) | `test_chain_detects_tampering...`, `..._deleted_row` |

## Design decisions

- **Two layers on the log.** Triggers stop casual edits. The hash chain catches someone with enough access to drop the triggers. Neither is a substitute for database permissions.
- **The audit log knows more than the caller.** It records how many rows were *withheld*, so you can spot someone probing, but that number is never returned to the user.
- **SQLite here, same idea in Postgres.** SQLite keeps the repo runnable with zero setup. In Postgres/Supabase you'd express the same rule as row-level security policies and revoke `UPDATE`/`DELETE` on the audit table from the application role.

## Limits (read these)

- Uses SQLite, which has no per-user database permissions. In production, also restrict the application's own database role so the log is protected at the permission level, not just by triggers.
- The hash chain is written by one process at a time. Under heavy concurrent writes you'd serialise appends (or use a database sequence/lock).
- A hash chain proves the log was *altered*, not *who* altered it. Ship the latest hash somewhere separate if you need stronger guarantees.
- Search is simple `LIKE` matching, to keep the focus on the access rule.

## Project layout

```
src/role_scoped_data/db.py      schema, roles table, append-only triggers, demo seed (invented data)
src/role_scoped_data/access.py  the access layer: search, get, audit, verify_audit
tests/test_access.py            12 tests
examples/demo.py                a 'chat' that can only repeat what the database allowed
```

## Development

```bash
pip install -e ".[dev]" && pytest
```

---

Built by [Siba Labs](https://sibalabs.vercel.app). All example data is invented. MIT licensed.
