"""Questions about a live bus on screen, answered from the company bus API: "pehli bus ki cancellation policy kya hai",
"dusri bus me kya kya milega", "VRL me kitni seat khali hain", "pehli bus kahan se chalegi". Pure functions (tested in
tests/test_bus_live.py); server.py fetches the details with bus_live.fetch_detail.

  bus_request(results, text, selection) -> (row, topic) or None.  topic: cancel | amenities | seats | points
  bus_reply(row, topic, details, lang, why)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from chat_rooms import _pick
except ImportError:  # started from the repo root
    from backend.chat_rooms import _pick

_TOPICS = [
    ("cancel", re.compile(r"cancel|refund|cancellation|radd|रद्द|कैंसिल|रिफंड", re.I)),
    ("amenities", re.compile(r"amenit|facilit|suvidha|सुविधा|kya\s*kya\s*mile|what.*(?:get|includ)|charging|blanket|wi-?fi|water\s*bottle|"
                             r"pani|पानी|toilet|washroom", re.I)),
    ("points", re.compile(r"boarding|dropping|pick\s*-?\s*up\s*point|drop\s*point|kahan\s*se\s*(?:chal|chadh|milegi|pakad)|"
                          r"kaha\s*se\s*(?:chal|chadh|milegi|pakad)|kahan\s*(?:utar|chhod)|kaha\s*(?:utar|chhod)|where.*(?:board|drop|pick)|"
                          r"चढ़|उतर", re.I)),
    ("seats", re.compile(r"\bseats?\b|sleeper\s*(?:khali|bache|available)|berth|सीट", re.I)),
]
_ASK = re.compile(r"dikha|show|bata|kaun|kaise|kitn|details?|kya|what|which|where|kahan|kaha|policy|khali|bache|available|milega|\?|"
                  r"दिखा|बता|कौन|क्या|कहाँ|कितन", re.I)
_NEW_SEARCH = re.compile(r"\b\d+\s*seats?\s*(?:chahiye|chaiye|book|for)|\bse\b.+\b(?:tak|ke\s*liye)\b.*\bbus\b", re.I)


def bus_request(results: Optional[Dict[str, Any]], text: str, selection: Optional[Dict[str, Any]] = None) -> Optional[Tuple[Dict[str, Any], str]]:
    if not results or results.get("service") != "buses" or not results.get("items"):
        return None
    t = str(text or "")
    topic = next((name for name, rx in _TOPICS if rx.search(t)), None)
    if not topic or not _ASK.search(t) or _NEW_SEARCH.search(t):
        return None
    rows = [dict(it, sid=it.get("tui"), hid=it.get("bsid")) for it in results["items"] if it.get("tui") and it.get("bsid")]
    row = _pick(rows, t, selection)
    return (row, topic) if row else None


_T = {
    "cancel_head": {"en": "Cancellation for {name}:", "hinglish": "{name} ki cancellation policy:", "hi": "{name} की कैंसिलेशन पॉलिसी:"},
    "cancel_none": {"en": "{name} has not shared its cancellation rules. Please check them on the bus card before you book.",
                    "hinglish": "{name} ne cancellation rules nahi diye hain. Book karne se pehle bus card pe check kar lo.",
                    "hi": "{name} ने कैंसिलेशन के नियम नहीं दिए हैं। बुक करने से पहले बस कार्ड पर देख लीजिए।"},
    "amen_head": {"en": "{name} has:", "hinglish": "{name} me ye milega:", "hi": "{name} में ये मिलेगा:"},
    "amen_none": {"en": "{name} has not listed any amenities.", "hinglish": "{name} ne koi amenities nahi batayi hain.",
                  "hi": "{name} ने कोई सुविधा नहीं बताई है।"},
    "seats": {"en": "{name}: {free} seats free{ladies}{low}.", "hinglish": "{name} me {free} seats khali hain{ladies}{low}.",
              "hi": "{name} में {free} सीटें खाली हैं{ladies}{low}।"},
    "ladies": {"en": " ({n} for ladies)", "hinglish": " ({n} ladies ke liye)", "hi": " ({n} महिलाओं के लिए)"},
    "low": {"en": ", from ₹{f}", "hinglish": ", ₹{f} se shuru", "hi": ", ₹{f} से शुरू"},
    "seats_none": {"en": "{name} has no free seat right now.", "hinglish": "{name} me abhi koi seat khali nahi hai.",
                   "hi": "{name} में अभी कोई सीट खाली नहीं है।"},
    "board": {"en": "Boarding: {list}.", "hinglish": "Boarding: {list}.", "hi": "चढ़ने की जगह: {list}।"},
    "drop": {"en": "Dropping: {list}.", "hinglish": "Dropping: {list}.", "hi": "उतरने की जगह: {list}।"},
    "points_none": {"en": "{name} has not shared its boarding and dropping points yet.",
                    "hinglish": "{name} ne abhi boarding aur dropping points nahi diye hain.",
                    "hi": "{name} ने अभी चढ़ने-उतरने की जगहें नहीं दी हैं।"},
    "tail": {"en": "Tap View on the bus card to pick your seat.", "hinglish": "Seat chunne ke liye bus card pe View dabao.",
             "hi": "सीट चुनने के लिए बस कार्ड पर View दबाइए।"},
    "expired": {"en": "These bus prices have expired. Shall I search again?", "hinglish": "Ye bus prices purane ho gaye hain. Dobara search karun?",
                "hi": "ये बस की कीमतें पुरानी हो गई हैं। फिर से खोजूँ?"},
    "down": {"en": "I couldn't load the details of {name} just now. Tap View on its card, or ask me again in a moment.",
             "hinglish": "{name} ki details abhi load nahi ho paayi. Card pe View dabao, ya thodi der me dobara pucho.",
             "hi": "{name} की जानकारी अभी लोड नहीं हो पाई। कार्ड पर View दबाइए, या थोड़ी देर में फिर पूछिए।"},
}


def _line(key: str, lang: str) -> str:
    return _T[key].get(lang) or _T[key]["en"]


def _pt(p: Dict[str, Any]) -> str:
    return f"{p['name']} ({p['time']})" if p.get("time") else p["name"]


def bus_reply(row: Dict[str, Any], topic: str, details: Optional[Dict[str, Any]], lang: str = "en", why: str = "") -> str:
    lang = lang if lang in ("en", "hinglish", "hi") else "en"
    name = str(row.get("title") or "this bus")
    if why in ("expired", "down"):
        return _line(why, lang).format(name=name)
    d = details or {}
    if topic == "cancel":
        rules: List[str] = d.get("cancellation") or []
        if not rules:
            return _line("cancel_none", lang).format(name=name)
        return _line("cancel_head", lang).format(name=name) + " " + " ".join(f"{i}) {r.rstrip('.')}." for i, r in enumerate(rules[:6], 1))
    if topic == "amenities":
        am = d.get("amenities") or []
        if not am:
            return _line("amen_none", lang).format(name=name)
        return _line("amen_head", lang).format(name=name) + " " + ", ".join(am[:12]) + "."
    if topic == "points":
        b, dr = d.get("boarding") or [], d.get("dropping") or []
        if not b and not dr:
            return _line("points_none", lang).format(name=name)
        out = [name + ":"]
        if b:
            out.append(_line("board", lang).format(list=", ".join(_pt(p) for p in b[:5])))
        if dr:
            out.append(_line("drop", lang).format(list=", ".join(_pt(p) for p in dr[:5])))
        out.append(_line("tail", lang))
        return " ".join(out)
    free = [s for s in (d.get("seats") or []) if s.get("available")]
    if not free:
        return _line("seats_none", lang).format(name=name)
    ladies = sum(1 for s in free if s.get("ladies"))
    low = min(s["fare"] for s in free if s.get("fare"))
    return " ".join([
        _line("seats", lang).format(name=name, free=len(free),
                                    ladies=_line("ladies", lang).format(n=ladies) if ladies else "",
                                    low=_line("low", lang).format(f=f"{round(low):,}") if low else ""),
        _line("tail", lang),
    ])
