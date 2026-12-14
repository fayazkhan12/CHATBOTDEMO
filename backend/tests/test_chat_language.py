"""python tests/test_chat_language.py : the reply language follows the visitor, and the language picked at the start fills the gaps."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server as S
import voice_tts as V

FAILS = 0


def check(got, want, what):
    global FAILS
    if want not in got:
        FAILS += 1
        print("FAIL", what, "->", got[:160])


d = S._language_directive
check(d("Jaipur", [], "hi"), "Hindi (Devanagari", "picked Hindi decides an unclear message")
check(d("i want a hotel in goa", [], "hi"), "Hindi (Devanagari", "picked Hindi stays, even for words in English letters")
check(d("hotel in jaipur for two people", [], "hinglish"), "Hinglish", "picked Hinglish stays when speech comes through as English")
check(d("mujhe hotel chahiye jaipur mein", [], "en"), ": English.", "picked English stays")
check(d("சென்னையில் ஹோட்டல் வேண்டும்", [], "hi"), "Tamil", "another script: the visitor switched")
check(d("2", ["mujhe hotel chahiye jaipur mein"], ""), "Hinglish", "nothing picked: the last clear message")
check(d("i want a hotel in goa", [], ""), ": English.", "nothing picked: the message's language")
if S._lang_code("hotel in jaipur please", [], "hinglish") != "hinglish":
    FAILS += 1
    print("FAIL fixed lines follow the pick")
check(d("जयपुर में होटल चाहिए", [], "mr"), "Marathi", "Marathi pick: Devanagari read as Marathi")
check(d("yes", [], "ta"), "Tamil", "Tamil pick")
if d("Jaipur", [], "auto") != "":
    FAILS += 1
    print("FAIL nothing picked, nothing clear: no directive")
if V.voice_name("female") != os.environ.get("TTS_VOICE_FEMALE", "Kore"):
    FAILS += 1
    print("FAIL female voice")
for code, name in (("en", "English"), ("hi", "Hindi"), ("hinglish", "Hinglish"), ("ta", "Tamil")):
    check(V.directive(code, name), "same young Indian woman", f"one speaker in {name}")
    check(V.directive(code, name), "bold, clear", f"bold and clear in {name}")
print(f"FAILS {FAILS}")
