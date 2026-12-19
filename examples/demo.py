"""Run: python examples/demo.py  -- the 'chat' below has no idea what the rules are."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
from role_scoped_data import AccessLayer, connect, init_db, seed_demo

conn = connect(); init_db(conn); seed_demo(conn)
data = AccessLayer(conn)


def chat(user_id: str, question: str) -> str:
    """Stand-in for an LLM assistant: it can only quote what the access layer returned."""
    hits = data.search(user_id, question)
    return "; ".join(f"{h['title']}: {h['body']}" for h in hits) or "I couldn't find that for your access level."


for who in ("sam", "maria", "ada"):
    print(f"{who:6} asks about 'salary' ->", chat(who, "salary"))

print("\naudit chain intact:", data.verify_audit()[0])
for r in data.audit_rows():
    print(f"  #{r['id']} {r['user_id']:6} {r['action']:6} allowed={r['allowed']} {r['detail']}")
