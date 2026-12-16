"""python tests/test_ai_keys.py : a Gemini key at its limit rests and the next key answers (chat and voice); Groq answers
the chat when every Gemini key fails."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ["GEMINI_API_KEY"] = "key-A"; os.environ["GEMINI_API_KEYS"] = "key-B, key-C"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import anyio, httpx
import server, voice_tts, ai_keys

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

class Quota(Exception):
    code = 429
P = server.GEMINI_POOL
eq(len(P), 3, "three keys in the pool")
keyof = {id(c): k for c, k in zip(P.clients, ["A", "B", "C"])}

asked = []
LIMITED = {"A"}
async def fake_chat(client, model, contents, system):
    k = keyof[id(client)]; asked.append(k)
    if k in LIMITED: raise Quota("RESOURCE_EXHAUSTED")
    return f"reply from {k}"
server._model_text_with = fake_chat
eq(anyio.run(server._model_text, "m", [], "s"), "reply from B", "key A at its limit: key B answers")
asked.clear()
eq(anyio.run(server._model_text, "m", [], "s"), "reply from B", "key A rests: not asked again")
eq(asked, ["B"], "resting key skipped")

async def fake_voice(client, prompt, voice):
    k = keyof[id(client)]
    if k in VOICE_LIMITED: raise voice_tts.Unavailable("quota", 300)
    return (b"wav-" + k.encode(), "audio/wav")
voice_tts._synthesize_with = fake_voice
VOICE_LIMITED = {"A", "B"}
eq(anyio.run(voice_tts._synthesize, "p", "Kore"), (b"wav-C", "audio/wav"), "voice: A and B at their limit, C speaks (same voice)")
eq(voice_tts.blocked_for(), 0.0, "natural voice not paused while a key is ready")
VOICE_LIMITED = {"C"}
try:
    anyio.run(voice_tts._synthesize, "p", "Kore"); got = "spoke"
except voice_tts.Unavailable as exc:
    got = exc.why
eq(got, "quota", "every key at its limit: the browser voice takes over")
eq(P.order("chat")[0][0], 1, "chat and voice limits are counted apart")

# Groq: every Gemini key fails -> Groq answers
LIMITED = {"A", "B", "C"}
os.environ["GROQ_API_KEY"] = "gsk-test"
seen = {}
def handler(r):
    import json
    seen["auth"] = r.headers.get("authorization"); seen["body"] = json.loads(r.content)
    return httpx.Response(200, json={"choices": [{"message": {"content": "reply from Groq"}}]})
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
ai_keys.httpx.AsyncClient = Fake
server.GEMINI_DEADLINE = 3
contents = [server.genai_types.Content(role="user", parts=[server.genai_types.Part.from_text(text="hotel in goa")])]
eq(anyio.run(server._gemini_reply, contents, "SYSTEM"), "reply from Groq", "all Gemini keys out: Groq answers the chat")
eq((seen["auth"], seen["body"]["model"], [m["role"] for m in seen["body"]["messages"]]),
   ("Bearer gsk-test", "openai/gpt-oss-120b", ["system", "user"]), "Groq request")
print("FAILS", fails)
