"""python tests/test_guide_lines.py : the voice guides' English lines come back in the visitor's language, all in one go, kept."""
import os, sys, json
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

calls = []
async def fake(model, contents, system):
    lines = json.loads(contents[0].parts[0].text)
    calls.append((system, lines))
    return "Sure: " + json.dumps([f"[ta] {x}" for x in lines], ensure_ascii=False)
S._model_text = fake

async def post(body):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=S.app), base_url="http://t") as c:
        return await c.post("/api/voice/localize", json=body)

r = anyio.run(post, {"lang": "ta", "lines": ["Which seat would you like?", "Seat 5. Where will you board?"]})
eq(r.json()["lines"], ["[ta] Which seat would you like?", "[ta] Seat 5. Where will you board?"], "two lines, one model call")
eq(len(calls), 1, "one call for the turn")
eq("Tamil" in calls[0][0] and "seat number" in calls[0][0], True, "told the language, numbers kept")
anyio.run(post, {"lang": "ta", "lines": ["Which seat would you like?"]})
eq(len(calls), 1, "a line said before is not translated again")
eq(anyio.run(post, {"lang": "en", "lines": ["Hello"]}).json()["lines"], ["Hello"], "English stays")
eq(anyio.run(post, {"lang": "hinglish", "lines": ["Hello"]}).json()["lines"], ["[ta] Hello"], "Hinglish is translated too")
async def broken(model, contents, system):
    raise RuntimeError("quota")
S._model_text = broken
eq(anyio.run(post, {"lang": "ml", "lines": ["Say book now."]}).json()["lines"], ["Say book now."], "model down: English goes out")
eq(anyio.run(post, {"lang": "ta", "lines": ["x"] * 13}).status_code, 422, "at most 12 lines")
print("FAILS", fails)
sys.exit(1 if fails else 0)
