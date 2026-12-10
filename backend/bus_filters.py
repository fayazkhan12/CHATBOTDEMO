"""Bus filters and sort, from what the visitor types or says: "AC sleeper", "raat 9 baje ke baad", "1000 tak", "sabse sasti",
"sabse jaldi pahunchne wali", "VRL wali", "Vyttila se chadhna hai". Pure functions (tests/test_bus_filters.py).

The company bus API takes only from / to / date, so the filtering and the order are done here, on the buses it returned.
A search block (and the trip memory) carries them under these keys:
  bus_ac       True (AC) | False (non-AC)
  bus_berth    "sleeper" | "seater"            (a "Seater/Sleeper" bus has both; a semi-sleeper is a seater)
  bus_dep_from "HH:MM"  bus_dep_to "HH:MM"     (departure window; from > to = across midnight, "raat" 18:00-02:00)
  bus_fare_min, bus_fare_max                    (per seat, INR)
  bus_operator text                             (part of the operator's name)
  bus_board    text                             (part of a boarding point's name)
  bus_drop     text                             (part of a dropping point's name)
  bus_free_cancel True                          (free cancellation)
  bus_order    "cheap" | "early" | "late" | "fast"

The company's own filter (POST /search/results {tui, filters}) does the filtering when it can (to_company): busTypes ac / non_ac /
sleeper / seater (all must hold), departureSlots before_6am / 6am_to_noon / noon_to_6pm / after_6pm (any), minPrice / maxPrice per
seat, boardingPoints / droppingPoints (a part of the name), operators (full names), freeCancellation. It has no sort and only four
time slots, so the exact window ("after 9 pm") and the order are applied here after it; when its call fails, everything is done here.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

KEYS = ("bus_ac", "bus_berth", "bus_dep_from", "bus_dep_to", "bus_fare_min", "bus_fare_max", "bus_operator", "bus_board", "bus_drop",
        "bus_free_cancel", "bus_order")
ORDERS = ("cheap", "early", "late", "fast")
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _text(v: Any, n: int) -> str:
    return " ".join(str(v or "").split())[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def clean(raw: Any) -> Dict[str, Any]:
    """Only the known keys, right types."""
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    if isinstance(raw.get("bus_ac"), bool):
        out["bus_ac"] = raw["bus_ac"]
    if raw.get("bus_berth") in ("sleeper", "seater"):
        out["bus_berth"] = raw["bus_berth"]
    for k in ("bus_dep_from", "bus_dep_to"):
        if isinstance(raw.get(k), str) and _HHMM.match(raw[k]):
            out[k] = raw[k]
    for k in ("bus_fare_min", "bus_fare_max"):
        try:
            v = float(raw.get(k))
            if 1 <= v <= 100_000:
                out[k] = round(v)
        except (TypeError, ValueError):
            pass
    if out.get("bus_fare_min") and out.get("bus_fare_max") and out["bus_fare_min"] > out["bus_fare_max"]:
        out["bus_fare_min"], out["bus_fare_max"] = out["bus_fare_max"], out["bus_fare_min"]
    if raw.get("bus_free_cancel") is True:
        out["bus_free_cancel"] = True
    for k, n in (("bus_operator", 40), ("bus_board", 40), ("bus_drop", 40)):
        t = _text(raw.get(k), n)
        if len(t) >= 2:
            out[k] = t
    if raw.get("bus_order") in ORDERS:
        out["bus_order"] = raw["bus_order"]
    return out


# ------------------------------------------------------------------------------------------------ reading what was said
_NON_AC = re.compile(r"\bnon[\s-]*a\.?\s?c\b|\bbina\s*(?:a\.?\s?c|एसी)|\bwithout\s*a\.?c\b|नॉन\s*एसी|बिना\s*एसी", re.I)
_AC = re.compile(r"(?<![a-z])a\.?\s?c(?![a-z])|\bair\s*-?\s*condition|ए\.?\s?सी|\bएसी\b", re.I)
_SLEEPER = re.compile(r"(?<!semi\s)(?<!semi-)\bsleeper\b|स्लीपर|let\s*ke\s*ja|lete\s*hue|berth|बर्थ", re.I)
_SEATER = re.compile(r"\bseater\b|semi[\s-]*sleeper|सीटर|baith\s*ke\s*ja|baithne\s*wali", re.I)
_ORDER = [
    ("fast", re.compile(r"sabse\s*(?:jaldi|jldi|pehle)\s*pahunch|jaldi\s*pahunch|kam\s*(?:se\s*kam\s*)?time|fastest|quickest|shortest|"
                        r"सबसे\s*जल्दी\s*पहुँच", re.I)),
    ("early", re.compile(r"sabse\s*(?:pehle|pahle|jaldi)\s*(?:chal|nikal|jaa?ne|wali|ki)?|earliest|first\s*bus|pehli\s*wali\s*bus|"
                         r"सबसे\s*पहले", re.I)),
    ("late", re.compile(r"sabse\s*(?:der|late|baad)\s*(?:se|me|mein|wali)?|\blatest\b|last\s*bus|aakhri\s*bus|akhri\s*bus|"
                        r"सबसे\s*देर", re.I)),
    ("cheap", re.compile(r"sabse\s*sast[aie]|\bsast[aie]\s*(?:wali|bus|se\s*sasti)|cheapest|lowest\s*(?:price|fare)|kam\s*(?:price|daam|kiraya)|"
                         r"सबसे\s*सस्त|सस्ती", re.I)),
]
_CLEAR = re.compile(r"filters?\s*(?:hata|hatao|remove|clear|band|nikal)|sab\s*(?:buses|bus)\s*dikha|all\s*buses|koi\s*bhi\s*bus|"
                    r"फ़िल्टर\s*हटा", re.I)

_PARTS = [  # a part of the day -> departure window
    (re.compile(r"\b(?:subah|savere|morning|सुबह)\b", re.I), ("05:00", "11:59")),
    (re.compile(r"\b(?:dopahar|dopeher|afternoon|दोपहर)\b", re.I), ("12:00", "16:59")),
    (re.compile(r"\b(?:shaam|sham|evening|शाम)\b", re.I), ("16:00", "20:59")),
    (re.compile(r"\b(?:raat|rat|night|overnight|रात)\b", re.I), ("18:00", "02:00")),
]
_EVENING_WORDS = re.compile(r"raat|rat\b|shaam|sham\b|night|evening|\bpm\b|p\.m|रात|शाम", re.I)
_MORNING_WORDS = re.compile(r"subah|savere|morning|\bam\b|a\.m|सुबह", re.I)
_TIME = re.compile(r"(?<![\d:])(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?|baje|bje|o'?clock)?\s*"
                   r"(ke\s*baad|ke\s*bad|baad|after|se\s*(?:upar|baad|pehle|pahle)|before|tak|se\s*pehle|ke\s*pehle|ke\s*pahle)", re.I)


def _hour(h: int, mins: int, ampm: str, text: str) -> Optional[str]:
    if not 0 <= h <= 23 or not 0 <= mins <= 59:
        return None
    a = (ampm or "").lower().replace(".", "")
    if a == "pm" and h < 12:
        h += 12
    elif a == "am" and h == 12:
        h = 0
    elif not a.startswith(("am", "pm")) and h < 12:
        if _EVENING_WORDS.search(text) and h >= 5:
            h += 12                                       # "raat 9 baje" = 21:00; "raat 2 baje" stays 02:00
        elif not _MORNING_WORDS.search(text) and 1 <= h <= 4:
            pass
    return f"{h:02d}:{mins:02d}"


_TIME_PRE = re.compile(r"\b(after|before|since|baad|pehle)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?|baje|bje)?", re.I)


def _times(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for m in _TIME_PRE.finditer(text):                     # "after 8 pm", "before 10"
        if not (m.group(4) or _EVENING_WORDS.search(text) or _MORNING_WORDS.search(text)):
            continue
        hhmm = _hour(int(m.group(2)), int(m.group(3) or 0), m.group(4) or "", text)
        if hhmm:
            out["bus_dep_from" if m.group(1).lower() in ("after", "since", "baad") else "bus_dep_to"] = hhmm
    for m in _TIME.finditer(text):
        if not (m.group(3) or re.search(r"baje|bje|am|pm|o'?clock", m.group(0), re.I) or _EVENING_WORDS.search(text) or _MORNING_WORDS.search(text)):
            continue                                       # "2 ke baad" alone is not a time ("2 log ke baad"?)
        hhmm = _hour(int(m.group(1)), int(m.group(2) or 0), m.group(3) or "", text)
        if not hhmm:
            continue
        rel = m.group(4).lower()
        if re.search(r"baad|bad|after|upar", rel):
            out["bus_dep_from"] = hhmm
        else:
            out["bus_dep_to"] = hhmm
    return out


_OPERATOR = re.compile(r"\b([A-Za-z][A-Za-z0-9&.\- ]{1,30}?)\s+(?:travels?|tours?|transports?|roadways|bus\s*service|holidays)\b", re.I)
_BOARD = re.compile(r"(?:boarding|pick\s*-?\s*up)\s*(?:point)?\s*(?:at|pe|par|:|-)?\s*([A-Za-z][A-Za-z .\-]{2,30}?)(?=\s*(?:se|ho|hona|chahiye|wali|$|,|\.))|"
                    r"([A-Za-z][A-Za-z .\-]{2,30}?)\s+se\s+(?:chadh|chad|board|pakad|baith)", re.I)
_DROP = re.compile(r"(?:dropping|drop)\s*(?:point)?\s*(?:at|pe|par|:|-)?\s*([A-Za-z][A-Za-z .\-]{2,30}?)(?=\s*(?:ho|hona|chahiye|wali|$|,|\.))|"
                   r"([A-Za-z][A-Za-z .\-]{2,30}?)\s+(?:pe|par|me|mein)\s+(?:utar|utrn|utarna|drop)", re.I)
_FREE_CANCEL = re.compile(r"free\s*cancel|cancel(?:lation)?\s*free|refundable|full\s*refund|फ्री\s*कैंसिल", re.I)
_PRICE_CUE = re.compile(r"₹|\brs\.?\b|rupe|rupay|रुपय|रुपए|\btak\b|under|below|se\s*kam|budget|price|kiraya|kiraaya|fare|daam|"
                        r"\d\s*(?:k|hazar|hajar|हज़ार)\b|\d{3,}\s*(?:wali|wala|ka|ki|ke|me|mein|around|lagbhag)", re.I)
_GENERIC = {"travels", "travel", "tours", "tour", "bus", "buses", "transport", "transports", "roadways", "service", "holidays", "the", "and"}
_NOT_PLACE = {"mere paas", "ghar", "yahan", "wahan", "kahan", "kaha", "is", "us", "bus", "mujhe", "hum", "main", "mai"}


def parse(text: str, operators: Optional[List[str]] = None,
          budget: Optional[Callable[[str], Optional[Tuple[Optional[float], Optional[float]]]]] = None) -> Tuple[Dict[str, Any], bool]:
    """(filters found in this message, "clear them all" was said). `operators`: the operator names on screen, matched by name.
    `budget`: the chat's own price reader (per seat here): "1000 tak" -> max 1000, "500 se 1000" -> both."""
    t = str(text or "")
    found: Dict[str, Any] = {}
    clear = bool(_CLEAR.search(t))
    if _NON_AC.search(t):
        found["bus_ac"] = False
    elif _AC.search(t):
        found["bus_ac"] = True
    if _SEATER.search(t):
        found["bus_berth"] = "seater"
    elif _SLEEPER.search(t):
        found["bus_berth"] = "sleeper"
    found.update(_times(t))
    if "bus_dep_from" not in found and "bus_dep_to" not in found:
        for rx, (a, b) in _PARTS:
            if rx.search(t):
                found["bus_dep_from"], found["bus_dep_to"] = a, b
                break
    for name, rx in _ORDER:
        if rx.search(t):
            found["bus_order"] = name
            break
    if budget and _PRICE_CUE.search(t):                    # "12 dec ko ... 2 log" has numbers, not a price
        rng = budget(t)
        if rng:
            lo, hi = rng
            if hi:
                found["bus_fare_max"] = round(hi)
            if lo and (not hi or lo < hi) and not re.search(r"\btak\b|under|se\s*kam|below|max", t, re.I):
                found["bus_fare_min"] = round(lo)
    low = t.lower()
    def _says(op: str) -> bool:
        words = [w for w in re.findall(r"[a-z0-9]+", op.lower()) if len(w) >= 3 and w not in _GENERIC]
        return op.lower() in low or any(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", low) for w in words)
    named = next((o for o in (operators or []) if len(o) >= 3 and _says(o)), None)
    if named:
        found["bus_operator"] = named
    else:
        m = _OPERATOR.search(t)
        if m:
            name = m.group(1).strip()
            words = name.split()
            name = " ".join(words[-2:]) if len(words) > 2 else name          # "mujhe hans travels" -> "hans"
            if name.lower() not in _NOT_PLACE and len(name) >= 2:
                found["bus_operator"] = name
    m = _BOARD.search(t)
    if m:
        place = (m.group(1) or m.group(2) or "").strip()
        place = " ".join(place.split()[-2:])
        if place and place.lower() not in _NOT_PLACE and not re.search(r"\b(?:bus|wali|wala)\b", place, re.I):
            found["bus_board"] = place
    m = _DROP.search(t)
    if m:
        place = " ".join((m.group(1) or m.group(2) or "").strip().split()[-2:])
        if place and place.lower() not in _NOT_PLACE and not re.search(r"\b(?:bus|wali|wala)\b", place, re.I):
            found["bus_drop"] = place
    if _FREE_CANCEL.search(t):
        found["bus_free_cancel"] = True
    return clean(found), clear


def merge(block: Dict[str, Any], found: Dict[str, Any], clear: bool) -> Dict[str, Any]:
    out = {k: v for k, v in block.items() if not (clear and k in KEYS)}
    if found.get("bus_dep_from") and not found.get("bus_dep_to") and out.get("bus_dep_to") and out["bus_dep_to"] < found["bus_dep_from"]:
        out.pop("bus_dep_to", None)                       # a new "after 9" ends an older "before 8"
    out.update(found)
    return out


# ------------------------------------------------------------------------------------------------ applying them to the buses
def _mins(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def _dep_ok(dep: str, a: Optional[str], b: Optional[str]) -> bool:
    if not dep or len(dep) < 16:
        return not (a or b)
    m = _mins(dep[11:16])
    lo = _mins(a) if a else 0
    hi = _mins(b) if b else 24 * 60 - 1
    return lo <= m <= hi if lo <= hi else (m >= lo or m <= hi)       # a window across midnight


def matches(bus: Dict[str, Any], f: Dict[str, Any]) -> bool:
    if "bus_ac" in f and bus.get("ac") is not None and bus["ac"] != f["bus_ac"]:
        return False
    if "bus_ac" in f and bus.get("ac") is None:
        return False
    if f.get("bus_berth"):
        berth = bus.get("berth")
        if not berth or (f["bus_berth"] == "sleeper" and berth not in ("sleeper", "both")) or \
                (f["bus_berth"] == "seater" and berth not in ("seater", "semi", "both")):
            return False
    if not _dep_ok(str(bus.get("departure") or ""), f.get("bus_dep_from"), f.get("bus_dep_to")):
        return False
    fare = bus.get("fare_per_seat") or bus.get("price")
    if f.get("bus_fare_max") and fare and fare > f["bus_fare_max"]:
        return False
    if f.get("bus_fare_min") and fare and fare < f["bus_fare_min"]:
        return False
    if f.get("bus_operator") and f["bus_operator"].lower() not in str(bus.get("title") or "").lower():
        return False
    if f.get("bus_board"):
        want = f["bus_board"].lower()
        if not any(want in str(p).lower() for p in (bus.get("pickups") or [])):
            return False
    if f.get("bus_drop"):
        want = f["bus_drop"].lower()
        if not any(want in str(p).lower() for p in (bus.get("drops") or [])):
            return False
    if f.get("bus_free_cancel") and not bus.get("free_cancel"):
        return False
    return True


# ------------------------------------------------------------------------------------------------ the company's own filter
_SLOTS = (("before_6am", 0, 359), ("6am_to_noon", 360, 719), ("noon_to_6pm", 720, 1079), ("after_6pm", 1080, 1439))


def _slots(a: Optional[str], b: Optional[str]) -> List[str]:
    lo = _mins(a) if a else 0
    hi = _mins(b) if b else 1439
    spans = [(lo, hi)] if lo <= hi else [(lo, 1439), (0, hi)]          # "raat" 18:00-02:00 runs across midnight
    out = [name for name, s0, s1 in _SLOTS if any(s0 <= y and x <= s1 for x, y in spans)]
    return [] if len(out) == len(_SLOTS) else out


def to_company(f: Dict[str, Any], operator_names: List[str]) -> Dict[str, Any]:
    """Our filters in the company's format. Only what it can do; the rest (exact window, order) is done after it."""
    f = clean(f)
    out: Dict[str, Any] = {}
    types = []
    if "bus_ac" in f:
        types.append("ac" if f["bus_ac"] else "non_ac")
    if f.get("bus_berth"):
        types.append(f["bus_berth"])
    if types:
        out["busTypes"] = types
    slots = _slots(f.get("bus_dep_from"), f.get("bus_dep_to"))
    if slots:
        out["departureSlots"] = slots
    if f.get("bus_fare_min"):
        out["minPrice"] = f["bus_fare_min"]
    if f.get("bus_fare_max"):
        out["maxPrice"] = f["bus_fare_max"]
    if f.get("bus_board"):
        out["boardingPoints"] = [f["bus_board"]]
    if f.get("bus_drop"):
        out["droppingPoints"] = [f["bus_drop"]]
    if f.get("bus_operator"):
        want = f["bus_operator"].lower()
        names = sorted({n for n in operator_names if want in n.lower()})
        if names:
            out["operators"] = names[:10]
    if f.get("bus_free_cancel"):
        out["freeCancellation"] = True
    return out


def order(items: List[Dict[str, Any]], how: Optional[str]) -> List[Dict[str, Any]]:
    if how == "cheap":
        return sorted(items, key=lambda x: (x.get("fare_per_seat") or x.get("price") or 0, x.get("departure") or ""))
    if how == "late":
        return sorted(items, key=lambda x: x.get("departure") or "", reverse=True)
    if how == "fast":
        return sorted(items, key=lambda x: (x.get("duration_min") or 10 ** 6, x.get("departure") or ""))
    return sorted(items, key=lambda x: (x.get("departure") or "9999", x.get("price") or 0))      # early, and the default


def apply(items: List[Dict[str, Any]], f: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], bool]:
    """(the buses to show, the filters matched). Nothing matches -> every bus, in the asked order, and False."""
    f = clean(f)
    narrow = {k: v for k, v in f.items() if k != "bus_order"}
    kept = [b for b in items if matches(b, narrow)] if narrow else list(items)
    ok = bool(kept) or not narrow
    return order(kept if kept else list(items), f.get("bus_order")), ok


# ------------------------------------------------------------------------------------------------ saying them
def _clock(hhmm: str, lang: str) -> str:
    h, m = int(hhmm[:2]), int(hhmm[3:])
    if lang == "en":
        return f"{(h % 12) or 12}{':%02d' % m if m else ''} {'am' if h < 12 else 'pm'}"
    part = "subah" if 4 <= h < 12 else "dopahar" if 12 <= h < 16 else "shaam" if 16 <= h < 20 else "raat"
    if lang == "hi":
        part = {"subah": "सुबह", "dopahar": "दोपहर", "shaam": "शाम", "raat": "रात"}[part]
    return f"{part} {(h % 12) or 12}{':%02d' % m if m else ''}"


def label(f: Dict[str, Any], lang: str = "en") -> str:
    f = clean(f)
    lang = lang if lang in ("en", "hinglish", "hi") else "en"
    bits: List[str] = []
    if "bus_ac" in f:
        bits.append("AC" if f["bus_ac"] else "Non-AC")
    if f.get("bus_berth"):
        bits.append({"sleeper": {"en": "sleeper", "hinglish": "sleeper", "hi": "स्लीपर"},
                     "seater": {"en": "seater", "hinglish": "seater", "hi": "सीटर"}}[f["bus_berth"]][lang])
    a, b = f.get("bus_dep_from"), f.get("bus_dep_to")
    if a and b:
        bits.append({"en": f"leaving {_clock(a, lang)} to {_clock(b, lang)}", "hinglish": f"{_clock(a, lang)} se {_clock(b, lang)} ke beech",
                     "hi": f"{_clock(a, lang)} से {_clock(b, lang)} के बीच"}[lang])
    elif a:
        bits.append({"en": f"leaving after {_clock(a, lang)}", "hinglish": f"{_clock(a, lang)} ke baad", "hi": f"{_clock(a, lang)} के बाद"}[lang])
    elif b:
        bits.append({"en": f"leaving before {_clock(b, lang)}", "hinglish": f"{_clock(b, lang)} se pehle", "hi": f"{_clock(b, lang)} से पहले"}[lang])
    lo, hi = f.get("bus_fare_min"), f.get("bus_fare_max")
    if lo and hi:
        bits.append({"en": f"₹{lo:,}-₹{hi:,} a seat", "hinglish": f"₹{lo:,}-₹{hi:,} per seat", "hi": f"₹{lo:,}-₹{hi:,} प्रति सीट"}[lang])
    elif hi:
        bits.append({"en": f"up to ₹{hi:,} a seat", "hinglish": f"₹{hi:,} per seat tak", "hi": f"₹{hi:,} प्रति सीट तक"}[lang])
    elif lo:
        bits.append({"en": f"from ₹{lo:,} a seat", "hinglish": f"₹{lo:,} per seat se upar", "hi": f"₹{lo:,} प्रति सीट से ऊपर"}[lang])
    if f.get("bus_operator"):
        bits.append({"en": f"by {f['bus_operator']}", "hinglish": f"{f['bus_operator']} ki", "hi": f"{f['bus_operator']} की"}[lang])
    if f.get("bus_board"):
        bits.append({"en": f"boarding at {f['bus_board']}", "hinglish": f"{f['bus_board']} se boarding", "hi": f"{f['bus_board']} से बोर्डिंग"}[lang])
    if f.get("bus_drop"):
        bits.append({"en": f"dropping at {f['bus_drop']}", "hinglish": f"{f['bus_drop']} pe drop", "hi": f"{f['bus_drop']} पर ड्रॉप"}[lang])
    if f.get("bus_free_cancel"):
        bits.append({"en": "free cancellation", "hinglish": "free cancellation", "hi": "फ्री कैंसिलेशन"}[lang])
    if f.get("bus_order"):
        bits.append({
            "cheap": {"en": "cheapest first", "hinglish": "sabse sasti pehle", "hi": "सबसे सस्ती पहले"},
            "early": {"en": "earliest first", "hinglish": "sabse pehle chalne wali pehle", "hi": "सबसे पहले चलने वाली पहले"},
            "late": {"en": "latest first", "hinglish": "sabse der wali pehle", "hi": "सबसे देर वाली पहले"},
            "fast": {"en": "fastest first", "hinglish": "sabse jaldi pahunchne wali pehle", "hi": "सबसे जल्दी पहुँचने वाली पहले"},
        }[f["bus_order"]][lang])
    return " · ".join(bits)
