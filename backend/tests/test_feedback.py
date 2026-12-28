"""python tests/test_feedback.py : "Give Feedback" in the chat saves a 1-5 rating and a comment; the team reads them with a key."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import anyio, httpx
import server as S

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a)[:200], "!=", repr(b)[:200])
    else: print("ok", m)

class Cursor:
    def __init__(self, rows): self.rows = rows
    def sort(self, key, order): self.rows = sorted(self.rows, key=lambda r: r[key], reverse=order < 0); return self
    def limit(self, n): self.rows = self.rows[:n]; return self
    async def to_list(self, n): return [{k: v for k, v in r.items() if k != "_id"} for r in self.rows[:n]]
class Coll:
    def __init__(self): self.rows = []
    async def insert_one(self, d): self.rows.append(dict(d, _id=len(self.rows)))
    def find(self, q, proj=None): return Cursor(list(self.rows))
class DB:
    feedback = Coll()
S.db = DB()

async def call(method, path, **kw):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=S.app), base_url="http://t") as c:
        return await c.request(method, path, **kw)

r = anyio.run(lambda: call("POST", "/api/feedback", json={"rating": 3, "comment": "  good   but slow  ", "lang": "hi", "session": "abc"}))
eq(r.status_code, 200, "a rating is saved")
row = DB.feedback.rows[-1]
eq((row["rating"], row["comment"], row["lang"], row["user_id"]), (3, "good but slow", "hi", None), "rating, tidy comment, language, no login needed")
eq(anyio.run(lambda: call("POST", "/api/feedback", json={"rating": 6})).status_code, 422, "rating above 5 refused")
eq(anyio.run(lambda: call("POST", "/api/feedback", json={"rating": 0})).status_code, 422, "rating 0 refused")
eq(anyio.run(lambda: call("POST", "/api/feedback", json={"rating": 2, "comment": "x" * 501})).status_code, 422, "comment over 500 refused")

os.environ.pop("FEEDBACK_ADMIN_KEY", None)
eq(anyio.run(lambda: call("GET", "/api/feedback")).status_code, 403, "no key set: nobody can read")
os.environ["FEEDBACK_ADMIN_KEY"] = "team-secret"
eq(anyio.run(lambda: call("GET", "/api/feedback", headers={"X-Admin-Key": "wrong"})).status_code, 403, "wrong key refused")
anyio.run(lambda: call("POST", "/api/feedback", json={"rating": 5}))
r = anyio.run(lambda: call("GET", "/api/feedback", headers={"X-Admin-Key": "team-secret"}))
eq((r.status_code, r.json()["count"], r.json()["average"]), (200, 2, 4.0), "the team sees the ratings and the average")

S._RATE.clear()
codes = [anyio.run(lambda: call("POST", "/api/feedback", json={"rating": 4})).status_code for _ in range(11)]
eq(codes[-1], 429, "ten ratings an hour from one place, then wait")

print("FAILS", fails)
sys.exit(1 if fails else 0)
