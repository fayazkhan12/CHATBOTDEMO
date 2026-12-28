"""python tests/test_grocery_soon.py : grocery delivery is "coming soon" until GROCERY_LIVE=1: the model is told so, a grocery
block is not searched, and the visitor hears "coming soon" in their language."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import anyio
import server as S
import chat_memory as C

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a)[:200], "!=", repr(b)[:200])
    else: print("ok", m)

os.environ.pop("GROCERY_LIVE", None)
p = S._system_prompt()
eq("COMING SOON" in p and "{GROCERY}" not in p, True, "off: the model is told grocery is coming soon")
eq('"service":"grocery","items"' in p, False, "off: the model is not shown the grocery block")
block, why = anyio.run(S._fix_search_block, {"service": "grocery", "items": ["2 milk"]}, "order milk", S._today_ist())
eq((block, why), (None, "grocery_soon"), "off: a grocery block is not searched")
eq(C.fixed(S._REFUSAL_TEXT[why], "ta").startswith("மளிகை டெலிவரி"), True, "off: the visitor hears coming soon in Tamil")
for lg in C.LANG_CODES:
    if "DestinoWay" not in C.fixed("grocery_soon", lg): fails += 1; print("FAIL", lg)

os.environ["GROCERY_LIVE"] = "1"
p = S._system_prompt()
eq("COMING SOON" in p, False, "on: no coming soon")
eq('"service":"grocery","items"' in p, True, "on: the grocery block is back")
block, why = anyio.run(S._fix_search_block, {"service": "grocery", "items": ["2 milk"]}, "order milk", S._today_ist())
eq((block or {}).get("service"), "grocery", "on: a grocery list is searched again")
os.environ.pop("GROCERY_LIVE")

print("FAILS", fails)
sys.exit(1 if fails else 0)
