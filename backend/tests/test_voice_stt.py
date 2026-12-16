"""python tests/test_voice_stt.py : the server writes down what was said in a recording (the mic inside a mobile app),
moving to the next Gemini key at a limit, and answering 503 when none can listen."""
import os, sys, struct
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ["GEMINI_API_KEY"] = "key-A"; os.environ["GEMINI_API_KEYS"] = "key-B"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import anyio, httpx
import server, voice_stt

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

def wav(seconds=1.0):
    n = int(16000 * seconds)
    body = b"\x00\x10" * n
    return b"RIFF" + struct.pack("<I", 36 + len(body)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16) + b"data" + struct.pack("<I", len(body)) + body

eq(voice_stt.audio_type("audio/wav", b""), "audio/wav", "type from header")
eq(voice_stt.audio_type("", wav()), "audio/wav", "type from bytes: wav")
eq(voice_stt.audio_type("application/octet-stream", b"\x1a\x45\xdf\xa3...."), "audio/webm", "type from bytes: webm")
eq(voice_stt.audio_type("", b"\x00\x00\x00\x20ftypM4A "), "audio/mp4", "type from bytes: mp4")
eq(voice_stt.clean('  "mujhe   jaipur me hotel chahiye"  '), "mujhe jaipur me hotel chahiye", "quotes and spaces go")
eq(voice_stt.clean("[silence]"), "", "silence is nothing")
eq("Hindi" in voice_stt.instruction("hi-IN"), True, "the picked language is a hint")
eq(voice_stt.model_order()[0], server.GEMINI_MODEL, "listens with the chat model first")

P = server.GEMINI_POOL
keyof = {id(c): k for c, k in zip(P.clients, ["A", "B"])}
class Quota(Exception):
    code = 429
calls = []
LIMITED = set()
async def fake_ask(client, model, data, mime, lang):
    k = keyof[id(client)]; calls.append((k, model, mime, lang))
    if k in LIMITED: raise Quota("RESOURCE_EXHAUSTED")
    return "mujhe jaipur me hotel chahiye"
voice_stt._ask = fake_ask

async def post(body, lang="hi-IN", ctype="audio/wav"):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
        return await c.post(f"/api/voice/transcribe?lang={lang}", content=body, headers={"Content-Type": ctype})

r = anyio.run(post, wav())
eq(r.status_code, 200, "transcribe answers")
eq(r.json(), {"text": "mujhe jaipur me hotel chahiye"}, "the words that were said")
eq(calls[-1][2:], ("audio/wav", "hi-IN"), "type and language reach the model")

r = anyio.run(post, b"\x00" * 100)
eq(r.json(), {"text": ""}, "a click is not a sentence")

r = anyio.run(post, b"\x00" * (voice_stt.MAX_BYTES + 10))
eq(r.status_code, 413, "too long a recording")

LIMITED.add("A"); calls.clear()
r = anyio.run(post, wav())
eq((r.status_code, [c[0] for c in calls]), (200, ["A", "B"]), "key A at its limit: key B listens")

LIMITED.add("B"); P.rest.clear(); calls.clear()
r = anyio.run(post, wav())
eq(r.status_code, 503, "no key can listen: 503, the app says type your message")
P.rest.clear(); LIMITED.clear()

os.environ["STT_ENABLED"] = "0"
eq(anyio.run(post, wav()).status_code, 503, "switched off")
os.environ.pop("STT_ENABLED")

print("FAILS", fails)
sys.exit(1 if fails else 0)
