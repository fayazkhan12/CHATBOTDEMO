"""python tests/test_all_languages.py : a visitor who picks any of the 11 languages gets every answer in it - the model's
replies (hotel, bus, cab), the fixed replies the server writes, the search notes, and answers the server builds itself."""
import os, sys, re, json
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("GEMINI_API_KEY", "key-A")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import anyio, httpx
import server as S
import chat_memory as C
import voice_tts as V

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a)[:160], "!=", repr(b)[:160])
    else: print("ok", m)

LANGS = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "pa": "Punjabi",
         "gu": "Gujarati", "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam"}
SCRIPT = {"hi": r"[\u0900-\u097F]", "mr": r"[\u0900-\u097F]", "bn": r"[\u0980-\u09FF]", "pa": r"[\u0A00-\u0A7F]", "gu": r"[\u0A80-\u0AFF]",
          "ta": r"[\u0B80-\u0BFF]", "te": r"[\u0C00-\u0C7F]", "kn": r"[\u0C80-\u0CFF]", "ml": r"[\u0D00-\u0D7F]"}
ph = lambda t: sorted(re.findall(r"\{[a-z_]+\}", t))

# 1. every fixed reply exists in every language, in its own script, with the same blanks to fill
for code in LANGS:
    missing = [k for k in C.FIXED if code not in C.FIXED[k]]
    eq(missing, [], f"{code}: all {len(C.FIXED)} fixed replies written")
    bad = [k for k in C.FIXED if code in C.FIXED[k] and ph(C.FIXED[k][code]) != ph(C.FIXED[k]["en"])]
    eq(bad, [], f"{code}: blanks match English")
    if code in SCRIPT:
        latin_only = [k for k in C.FIXED if not re.search(SCRIPT[code], C.FIXED[k].get(code, ""))]
        eq(latin_only, [], f"{code}: written in its own script")
    for k in C.FIXED:
        C.FIXED[k][code].format(amount="3,000", area="MI Road", what="AC", from_="Pune", to="Goa", cities="", list="A, B", dest="Jaipur")

# 2. the pick decides the language code of the fixed replies; English letters (speech) do not move it
for code in LANGS:
    eq(S._lang_code("hotel in jaipur please", [], code), code, f"{code}: fixed replies follow the pick")
eq(S._lang_code("ஜெய்ப்பூரில் ஹோட்டல்", [], "hi"), "ta", "another script: the visitor switched")
for code in LANGS:
    S.SearchRequest(service="hotels", destination="Jaipur", lang=code)
print("ok search accepts every language")

# 3. one question that does not fit (a date for a place) is answered in the picked language
turns = [("user", "hotel"), ("model", "Which city should I look in?")]
for code in ("ta", "pa", "ml"):
    out = C.pre_check(turns, "25 december", S._today_ist(), code) or ""
    eq(bool(re.search(SCRIPT[code], out)), True, f"{code}: 'that is a date, not a place' in the picked language")

# 4. answers the server builds itself (ticket, bus comparison, rooms) are put into the picked language, once
calls = []
async def fake_model(model, contents, system):
    calls.append(system)
    return "தமிழில் பதில் PNR ABC123"
S._model_text = fake_model
eq(anyio.run(S._in_language, "Your ticket PNR ABC123 is confirmed.", "en"), "Your ticket PNR ABC123 is confirmed.", "English: not translated")
eq(anyio.run(S._in_language, "Aapka ticket PNR ABC123 confirm hai.", "hinglish"), "Aapka ticket PNR ABC123 confirm hai.", "Hinglish: not translated")
eq(anyio.run(S._in_language, "Your ticket PNR ABC123 is confirmed.", "ta"), "தமிழில் பதில் PNR ABC123", "Tamil: translated")
anyio.run(S._in_language, "Your ticket PNR ABC123 is confirmed.", "ta")
eq(len(calls), 1, "the same answer is translated once")
eq("PNR" in calls[0] and "Tamil" in calls[0], True, "numbers and PNR are kept")
async def broken(model, contents, system):
    raise RuntimeError("quota")
S._model_text = broken
eq(anyio.run(S._in_language, "Seat 4 is free.", "bn"), "Seat 4 is free.", "model down: the English answer still goes out")

# 5. the whole chat, every module, every language: the model is told the picked language
seen = []
async def fake_answer(contents, system_text, named, today, trip, user_text, lang, nights_ok):
    seen.append((system_text, lang))
    return "OK", None
async def no_place(*a, **k):
    return None, False
async def no_dest(*a, **k):
    return []
S._answer = fake_answer
S._visitor_place = no_place
S._akbar_destinations = no_dest
S._spawn = lambda coro: coro.close()

async def chat(msg, language, voice="female"):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=S.app), base_url="http://t") as c:
        r = await c.post("/api/chat/stream", json={"message": msg, "language": language, "history": [], "context": {"voice": voice}})
        return r.status_code

MODULES = {"hotel": "Hotels in Jaipur", "bus": "Bangalore to Chennai bus", "cab": "Airport cab Bangalore", "ride": "Bike ride in Jaipur"}
for code, name in LANGS.items():
    for mod, msg in MODULES.items():
        seen.clear()
        S._RATE = {} if hasattr(S, "_RATE") else None
        status = anyio.run(chat, msg, code)
        ok = status == 200 and seen and name in seen[0][0].split("REPLY LANGUAGE FOR THIS TURN")[-1] and seen[0][1] == code
        eq(bool(ok), True, f"{code} {mod}: reply asked in {name}")

# 6. the natural voice speaks each language as a native speaker, in the same woman's voice
for code, name in LANGS.items():
    if code in ("en", "hinglish"):
        continue
    line = V.directive(code, name)
    eq(name in line and "same young Indian woman" in line, True, f"voice: {name}")
for code in ("ta", "ml", "pa"):
    eq("native" in V.directive(code, LANGS[code]), True, f"voice: native {LANGS[code]} pronunciation")

print("FAILS", fails)
sys.exit(1 if fails else 0)
