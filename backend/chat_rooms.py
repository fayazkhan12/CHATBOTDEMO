"""Rooms of a hotel on screen, asked in the chat: "pehle hotel ke rooms dikhao", "Hotel Sunrise me kaun se room hain",
"dusre wale me breakfast milega?". Pure functions (no network), so they are tested on their own (test_chat_rooms.py).

  rooms_request(results, text, selection) -> the hotel row asked about, or None when the message is not about rooms
  rooms_reply(row, details, lang)          -> the reply written from the company's rooms (never invented)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# what the visitor wants to know about the rooms
_ROOMS = re.compile(
    r"\brooms?\b(?!\s*(?:chahiye|chaiye|chahie|chahiyen|lene|book\s*karne|ke\s*liye|for))|\bkamr[ae]\b|room\s*types?|kaun\s*s[ae]\s*rooms?|"
    r"कमरे|रूम", re.I)
_ASK = re.compile(r"dikha|dikhao|show|batao|bata\s*do|bataiye|kaun|kaise|kitne|kitna|details?|options?|types?|list|kya|what|which|"
                  r"breakfast|naa?shta|cancel|refund|price|rate|daam|दिखा|बता|कौन|क्या|\?", re.I)
# a new search, not a question about one hotel ("2 rooms chahiye", "3 log 2 room")
_NEW_SEARCH = re.compile(r"\b\d+\s*rooms?\b|\brooms?\s*\d+\b|\b(?:ek|do|teen|char|chaar|one|two|three|four)\s*rooms?\b", re.I)

_ORDINALS = [
    (1, r"first|1st|pehl[aei]|pahl[aei]|pehle\s*wal[aei]|पहल[ाेी]|no\.?\s*1|number\s*1|#\s*1"),
    (2, r"second|2nd|dus?r[aei]|doosr[aei]|दूसर[ाेी]|no\.?\s*2|number\s*2|#\s*2"),
    (3, r"third|3rd|teesr[aei]|tisr[aei]|तीसर[ाेी]|no\.?\s*3|number\s*3|#\s*3"),
    (4, r"fourth|4th|chauth[aei]|चौथ[ाेी]|no\.?\s*4|number\s*4|#\s*4"),
    (5, r"fifth|5th|paanchv[aei]|panchv[aei]|पांचव[ाेी]|no\.?\s*5|number\s*5|#\s*5"),
    (-1, r"\blast\b|aakhri|akhri|आख़?िरी"),
]
_COMMON = {"hotel", "hotels", "resort", "inn", "the", "and", "stay", "palace", "grand", "suites", "residency", "guest", "house",
           "rooms", "room", "by", "with", "near", "city", "jaipur", "goa", "delhi", "new", "boutique", "homestay", "villa", "apartment"}


def _words(s: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9ऀ-ॿ]+", str(s or "").lower()) if len(w) >= 4 and w not in _COMMON]


def _pick(items: List[Dict[str, Any]], text: str, selection: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    live = [it for it in items if it.get("sid") and it.get("hid")]
    if not live:
        return None
    for n, rx in _ORDINALS:
        if re.search(rf"(?<![a-z])(?:{rx})(?![a-z])", text, re.I):
            if n == -1:
                return live[-1]
            return next((it for it in live if it.get("n") == n), None)
    t = text.lower()
    best, score = None, 0
    for it in live:
        hits = sum(1 for w in _words(it.get("title", "")) if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", t))
        if hits > score:
            best, score = it, hits
    if best:
        return best
    if selection and selection.get("name"):            # "is hotel ke rooms" after opening one
        name = str(selection["name"]).lower()
        hit = next((it for it in live if str(it.get("title", "")).lower() == name), None)
        if hit and re.search(r"\bis\b|\bisme\b|\biske\b|this|इस", text, re.I):
            return hit
    if len(live) == 1:
        return live[0]
    return None


def rooms_request(results: Optional[Dict[str, Any]], text: str, selection: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The hotel on screen whose rooms the visitor asks about, or None."""
    if not results or results.get("service") != "hotels" or not results.get("items"):
        return None
    t = str(text or "")
    if not _ROOMS.search(t) or not _ASK.search(t) or _NEW_SEARCH.search(t):
        return None
    return _pick(results["items"], t, selection)


def _money(v: Any) -> str:
    try:
        return f"₹{round(float(v)):,}"
    except (TypeError, ValueError):
        return ""


_T = {
    "head": {"en": "Rooms at {name} ({nights}):", "hinglish": "{name} ke rooms ({nights}):", "hi": "{name} के कमरे ({nights}):"},
    "nights": {"en": "{n} night total", "hinglish": "{n} raat ka total", "hi": "{n} रात का कुल"},
    "nights_pl": {"en": "{n} nights total", "hinglish": "{n} raat ka total", "hi": "{n} रात का कुल"},
    "price_total": {"en": "total price", "hinglish": "total price", "hi": "कुल कीमत"},
    "breakfast": {"en": "breakfast included", "hinglish": "breakfast included", "hi": "नाश्ता शामिल"},
    "no_breakfast": {"en": "room only", "hinglish": "sirf room", "hi": "सिर्फ़ कमरा"},
    "free_till": {"en": "free cancellation till {d}", "hinglish": "{d} tak free cancellation", "hi": "{d} तक फ्री कैंसिलेशन"},
    "refundable": {"en": "refundable (charges may apply)", "hinglish": "refundable (charges lag sakte hain)", "hi": "रिफंडेबल (शुल्क लग सकता है)"},
    "non_ref": {"en": "non-refundable", "hinglish": "non-refundable", "hi": "नॉन-रिफंडेबल"},
    "left": {"en": "only {n} left", "hinglish": "sirf {n} bache", "hi": "सिर्फ़ {n} बचे"},
    "pay_hotel": {"en": "pay at hotel", "hinglish": "hotel pe payment", "hi": "होटल पर भुगतान"},
    "more": {"en": "and {n} more room types.", "hinglish": "aur {n} room types bhi hain.", "hi": "और {n} तरह के कमरे भी हैं।"},
    "tail": {"en": "Tap View on the hotel card to see photos and book a room.",
             "hinglish": "Photos dekhne aur room book karne ke liye hotel card pe View dabao.",
             "hi": "फ़ोटो देखने और कमरा बुक करने के लिए होटल कार्ड पर View दबाइए।"},
    "none": {"en": "{name} has no room available for these dates right now. Shall I show the rooms of another hotel?",
             "hinglish": "{name} me in dates ke liye abhi koi room available nahi hai. Kisi aur hotel ke rooms dikhaun?",
             "hi": "{name} में इन तारीख़ों के लिए अभी कोई कमरा उपलब्ध नहीं है। किसी और होटल के कमरे दिखाऊँ?"},
    "expired": {"en": "These prices have expired. Shall I search again for the same dates?",
                "hinglish": "Ye prices purane ho gaye hain. Same dates ke liye dobara search karun?",
                "hi": "ये कीमतें पुरानी हो गई हैं। उन्हीं तारीख़ों के लिए दोबारा खोजूँ?"},
    "down": {"en": "I couldn't load the rooms of {name} just now. Tap View on its card, or ask me again in a moment.",
             "hinglish": "{name} ke rooms abhi load nahi ho paaye. Card pe View dabao, ya thodi der me dobara pucho.",
             "hi": "{name} के कमरे अभी लोड नहीं हो पाए। कार्ड पर View दबाइए, या थोड़ी देर में फिर पूछिए।"},
}


def line(key: str, lang: str) -> str:
    table = _T[key]
    return table.get(lang) or table["en"]


def rooms_reply(row: Dict[str, Any], details: Optional[Dict[str, Any]], lang: str = "en", why: str = "", limit: int = 4) -> str:
    """The rooms as a short list: name, total price, breakfast, cancellation. `why`: 'expired' / 'down' when they could not be loaded."""
    lang = lang if lang in ("en", "hinglish", "hi") else "en"
    name = str(row.get("title") or "this hotel")
    if why in ("expired", "down"):
        return line(why, lang).format(name=name)
    rooms = [r for r in ((details or {}).get("rooms") or []) if isinstance(r, dict) and (r.get("price") or {}).get("total")]
    if not rooms:
        return line("none", lang).format(name=name)
    n = row.get("nights") or (details or {}).get("nights")
    nights = line("nights" if n == 1 else "nights_pl", lang).format(n=n) if n else line("price_total", lang)
    out = [line("head", lang).format(name=name, nights=nights)]
    for i, r in enumerate(rooms[:limit], start=1):
        bits = [f"{_money(r['price']['total'])}"]
        bits.append(line("breakfast" if r.get("breakfast_included") else "no_breakfast", lang))
        until = r.get("free_cancellation_until")
        if r.get("refundable") and until:
            bits.append(line("free_till", lang).format(d=_pretty(until)))
        elif r.get("refundable"):
            bits.append(line("refundable", lang))
        else:
            bits.append(line("non_ref", lang))
        if r.get("pay_at_hotel"):
            bits.append(line("pay_hotel", lang))
        if r.get("rooms_left"):
            bits.append(line("left", lang).format(n=r["rooms_left"]))
        title = re.sub(r"\s+,", ",", re.sub(r"\s+", " ", str(r.get("name") or "Room"))).strip()[:80]
        out.append(f"{i}) {title}: " + ", ".join(bits) + ".")
    if len(rooms) > limit:
        out.append(line("more", lang).format(n=len(rooms) - limit))
    out.append(line("tail", lang))
    return " ".join(out)      # the chat shows plain text in one paragraph (no markdown, line breaks are not kept)


def _pretty(iso: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    if not m:
        return str(iso or "")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{int(m.group(3))} {months[int(m.group(2)) - 1]}"
