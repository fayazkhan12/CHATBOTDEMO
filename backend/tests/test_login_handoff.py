"""python tests/test_login_handoff.py : the website's access token logs the visitor into the chat (no second login)."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import httpx
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
import server

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

GOOD, OTHER = "a" * 40, "b" * 40
seen = []
def handler(r):
    seen.append((r.url.path, r.headers.get("authorization")))
    if r.url.path.endswith("/api/v1/customer/profile"):
        tok = r.headers.get("authorization", "")[7:]
        if tok == GOOD:
            return httpx.Response(200, json={"success": True, "message": "Profile fetched", "data": {"_id": "6650aa11bb22cc33dd44ee55",
                                  "name": "Fayaz Khan", "email": "Fayaz@Example.com", "mobile": "9876543210", "mobileCountryCode": "+91"}})
        if tok == OTHER:
            return httpx.Response(503, json={})
        return httpx.Response(401, json={"success": False, "code": "INVALID_ACCESS_TOKEN"})
    return httpx.Response(404)
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
server.httpx.AsyncClient = Fake
server.db = AsyncMongoMockClient()["t"]
c = TestClient(server.app)

r = c.post("/api/auth/company/handoff", json={"access_token": "Bearer " + GOOD})
eq(r.status_code, 200, "good website token: logged in")
d = r.json()
eq((d["user"]["name"], d["user"]["email"], d["user"]["phone"], d["provider"]), ("Fayaz Khan", "fayaz@example.com", "+919876543210", "destinoway"), "profile copied")
eq(seen[-1], ("/api/v1/customer/profile", "Bearer " + GOOD), "checked with the company profile API")
me = c.get("/api/auth/me", headers={"Authorization": f"Bearer {d['token']}"}).json()
eq(me["user_id"], d["user"]["user_id"], "chat token works")
eq(("company" in me, me["destinoway_login"]), (False, True), "tokens never sent to the browser")
import anyio
async def stored():
    return await server.db.users.find_one({"user_id": me["user_id"]})
u = anyio.run(stored)
eq("refresh" in u["company"], False, "no refresh token kept")
eq(server._unseal(u["company"]["access"]), GOOD, "access token kept, encrypted")
eq(anyio.run(server.company_access_token, u), GOOD, "used for company calls")
r2 = c.post("/api/auth/company/handoff", json={"access_token": GOOD}).json()
eq(r2["user"]["user_id"], d["user"]["user_id"], "same visitor again: same chat account")
eq(c.post("/api/auth/company/handoff", json={"access_token": "c" * 40}).status_code, 401, "bad or expired token refused")
eq(c.post("/api/auth/company/handoff", json={"access_token": OTHER}).status_code, 503, "company down: try again")
eq(c.post("/api/auth/company/handoff", json={"access_token": "short"}).status_code, 422, "junk refused")
print("FAILS", fails)
