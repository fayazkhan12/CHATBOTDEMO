"""Live buses from the DestinoWay company bus API (api-dev.destinoway.com/api/v1/bus).

The company flow (its Postman collection "Destinoway bus"):
  1. POST /bus/search            {from, to, onward}                                 -> a `tui` (the search's id)
  2. POST /bus/search/results    {tui}                                              -> the buses, each with a `busServiceId`
  3. POST /bus/cancellation-policy {tui, busServiceId}                              -> refund rules
  4. POST /bus/amenities         {tui, busServiceId}                                -> what the bus has
  5. POST /bus/seat-layout       {tui, busServiceId, journeyDate, providerCode}     -> seats, boarding / dropping points (buid, duid)
  6. POST /bus/travel-itinerary  (customer login) {tui, busServiceId, seatName, buid, duid, passenger, contact}  -> the booking
  7. Razorpay order / payment
Steps 1-5 are live here. 6 and 7 are NOT called: a booking made in this app is a demo (REAL_BUS_BOOKINGS), the same as hotels,
until the company's booking + payment flow is connected with live credentials.

The answers of the company bus API were not available when this was written (only the request side of the collection), so every
reader below accepts the usual names (busServiceId / serviceId / ..., fare / price / minFare / ...) and looks for them a few levels
deep. GET /api/buses/live/shape shows the KEYS (never the values) of the last answers, so the readers can be fixed to the real names.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import httpx
from fastapi import APIRouter, HTTPException, Request

try:
    import bus_filters
except ImportError:  # started from the repo root
    from backend import bus_filters
from pydantic import BaseModel, Field

log = logging.getLogger("destinoway.bus")
router = APIRouter(prefix="/api")

REAL_BUS_BOOKINGS = False        # the company travel-itinerary + payment are not connected: every bus booking here is a demo
MAX_SEATS = 6
SEARCH_TTL = int(os.environ.get("BUS_SEARCH_CACHE_S", "600"))   # a search (its tui) is reused for the same route and day
DETAIL_TTL = 120

TUI_RE = re.compile(r"^[A-Za-z0-9:_.\-]{1,160}$")
SID_RE = re.compile(r"^[A-Za-z0-9:_.\-]{1,80}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_\-]{0,20}$")

_SIGN: Optional[Callable[[str, float], str]] = None
_GET_ITEM: Optional[Callable] = None        # the bus card as it was searched (its list fare), kept on the server
_TAKEN: Optional[Callable] = None           # bus_book: seats of this bus already held or booked through the chatbot (by others)
_RATE: Optional[Callable[[str, int, int], None]] = None
_IP: Optional[Callable[[Request], str]] = None


def setup(sign: Callable[[str, float], str], rate_limit: Callable[[str, int, int], None], client_ip: Callable[[Request], str],
          get_item: Optional[Callable] = None) -> None:
    global _SIGN, _RATE, _IP, _GET_ITEM
    _SIGN, _RATE, _IP, _GET_ITEM = sign, rate_limit, client_ip, get_item


def _limit(request: Request, what: str, n: int = 40) -> None:
    if _RATE and _IP:
        _RATE(f"bus-{what}:{_IP(request)}", n, 60)


def base() -> str:
    host = (os.environ.get("NODE_API_BASE") or os.environ.get("AKBAR_API_HOST") or "").rstrip("/")
    return f"{host}/api/v1/bus" if host else ""


# ------------------------------------------------------------------------------------------------ tolerant readers
def _norm(k: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def _get(d: Any, *names: str) -> Any:
    """The first of these keys present in a dict (case, '_' and '-' ignored)."""
    if not isinstance(d, dict):
        return None
    want = [_norm(n) for n in names]
    keys = {_norm(k): k for k in d}
    for w in want:
        if w in keys:
            v = d[keys[w]]
            if v not in (None, "", [], {}):
                return v
    return None


def _deep(obj: Any, *names: str, depth: int = 4) -> Any:
    """The first of these keys anywhere in the first `depth` levels (breadth first)."""
    level = [obj]
    for _ in range(depth + 1):
        nxt: List[Any] = []
        for o in level:
            v = _get(o, *names)
            if v is not None:
                return v
            if isinstance(o, dict):
                nxt.extend(x for x in o.values() if isinstance(x, (dict, list)))
            elif isinstance(o, list):
                nxt.extend(x for x in o[:50] if isinstance(x, (dict, list)))
        level = nxt
        if not level:
            break
    return None


def _lists(obj: Any, depth: int = 5) -> Iterable[List[Dict[str, Any]]]:
    """Every list of dicts in the first `depth` levels."""
    if depth < 0:
        return
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj[:5]):
            yield obj
        for x in obj[:5]:
            yield from _lists(x, depth - 1)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _lists(v, depth - 1)


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d[\d,]*(?:\.\d+)?", v)
        if m:
            try:
                return float(m.group(0).replace(",", ""))
            except ValueError:
                return None
    if isinstance(v, dict):
        return _num(_get(v, "customerFare", "grossFare", "publishedPrice", "PublishedPrice", "offeredPrice", "seatFare", "fare", "total",
                         "totalFare", "amount", "value", "price"))
    if isinstance(v, list):
        nums = [n for n in (_num(x) for x in v) if n and n > 0]
        return min(nums) if nums else None
    return None


def _text(v: Any, limit: int = 120) -> str:
    if isinstance(v, (dict, list)) or v is None or isinstance(v, bool):
        return ""
    return " ".join(str(v).split())[:limit]


def _truthy(v: Any) -> Optional[bool]:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "y", "1", "available", "a", "open", "bookable"):
            return True
        if s in ("false", "no", "n", "0", "booked", "b", "blocked", "sold", "unavailable", "reserved", "na"):
            return False
    return None


# keys of the last answers (never values), for GET /api/buses/live/shape
_SHAPES: Dict[str, Any] = {}


def _shape(obj: Any, depth: int = 4) -> Any:
    if depth < 0:
        return "..."
    if isinstance(obj, dict):
        return {str(k)[:40]: _shape(v, depth - 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [_shape(obj[0], depth - 1), f"({len(obj)} items)"] if obj else []
    return type(obj).__name__


def _keep_shape(name: str, body: Any) -> None:
    _SHAPES[name] = {"at": datetime.utcnow().isoformat(timespec="seconds") + "Z", "keys": _shape(body)}


# ------------------------------------------------------------------------------------------------ times
def _clock(v: Any, day: date) -> Optional[datetime]:
    """'2026-12-10T21:30:00', '21:30', '9:30 PM', '10-12-2026 21:30', or minutes after midnight of the travel day (1290, '1290')."""
    if v is None or isinstance(v, bool):
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d{10}|\d{13}", s):                # epoch seconds / milliseconds, shown in India time
        secs = int(s) / (1000 if len(s) == 13 else 1)
        return datetime.utcfromtimestamp(secs) + timedelta(hours=5, minutes=30)
    if re.fullmatch(r"\d{1,5}", s):
        mins = int(s)
        if mins <= 4 * 1440 and not re.fullmatch(r"\d{1,2}", s):
            return datetime.combine(day, datetime.min.time()) + timedelta(minutes=mins)
        if re.fullmatch(r"\d{1,2}", s) and int(s) < 24:
            return datetime.combine(day, datetime.min.time()) + timedelta(hours=int(s))
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{1,2}):(\d{2})", s)
    if m:
        try:
            return datetime.fromisoformat(f"{m.group(1)}T{int(m.group(2)):02d}:{m.group(3)}:00")
        except ValueError:
            return None
    m = re.match(r"(\d{2})[-/](\d{2})[-/](\d{4})[T ]+(\d{1,2}):(\d{2})", s)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), int(m.group(4)), int(m.group(5)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?", s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if m.group(3):
            h = h % 12 + (12 if m.group(3).lower() == "pm" else 0)
        if h < 24 and mi < 60:
            return datetime.combine(day, datetime.min.time()) + timedelta(hours=h, minutes=mi)
    return None


def _duration(dep: Optional[datetime], arr: Optional[datetime], raw: Any) -> str:
    if dep and arr and arr > dep:
        mins = int((arr - dep).total_seconds() // 60)
        return f"{mins // 60}h {mins % 60:02d}m"
    n = _num(raw)
    if isinstance(raw, (int, float)) or (isinstance(raw, str) and re.fullmatch(r"\d+", raw.strip())):
        if n and n > 0:
            mins = int(n)
            return f"{mins // 60}h {mins % 60:02d}m"
    return _text(raw, 20)


# ------------------------------------------------------------------------------------------------ buses
_BUS_ID = ("busServiceId", "serviceId", "busServiceID", "routeScheduleId", "resultIndex", "busId", "scheduleId", "id")
_FARE = ("customerFare", "fare", "minFare", "lowestFare", "startingFare", "price", "totalFare", "netFare", "seatFare", "baseFare", "fares", "busPrice",
         "fareDetails", "amount")
_DEP = ("departureTime", "depTime", "departure", "startTime", "dt", "departureDateTime", "deptTime")
_ARR = ("arrivalTime", "arrTime", "arrival", "endTime", "at", "arrivalDateTime")


def _bus_list(body: Any) -> List[Dict[str, Any]]:
    best: List[Dict[str, Any]] = []
    for lst in _lists(body):
        sample = lst[0]
        if _get(sample, *_BUS_ID[:-1]) is not None or (_get(sample, "id") is not None and _get(sample, *_FARE) is not None
                                                        and _get(sample, *_DEP) is not None):
            if len(lst) > len(best):
                best = lst
    return best


def _has_bus_list(body: Any) -> bool:
    """The answer carries a list of buses, even an empty one (a filter nothing matched), not an error without one."""
    level = [body]
    for _ in range(4):
        nxt = []
        for o in level:
            if isinstance(o, dict):
                for k, v in o.items():
                    if _norm(k) in ("buses", "journey", "busresults", "results", "items") and isinstance(v, list):
                        return True
                    if isinstance(v, (dict, list)):
                        nxt.append(v)
        level = nxt
    return False


def _tui_of(body: Any) -> str:
    v = _deep(body, "tui", "searchTui", "traceId", "searchId", "token")
    s = _text(v, 160)
    return s if TUI_RE.match(s or "x!") else ""


def _bus_flags(kind: str, raw: Dict[str, Any]) -> Tuple[Optional[bool], Optional[str]]:
    """(AC?, berth): berth "sleeper" | "seater" | "both" ("Seater/Sleeper") | "semi" (a semi-sleeper is a reclining seat) | None."""
    k = kind.lower()
    ac = _truthy(_get(raw, "isAc", "ac", "isAC", "acBus"))
    if ac is None and k:
        ac = False if re.search(r"non[\s-]*a\.?c", k) else (True if re.search(r"\ba\.?c\b|a/c|air", k) else None)
    sl = _truthy(_get(raw, "isSleeper", "sleeper"))
    semi = bool(re.search(r"semi[\s-]*sleeper", k))
    has_sleeper = bool(re.search(r"(?<!semi )(?<!semi-)sleeper", k)) if k else bool(sl)
    has_seater = "seater" in k
    if semi and not has_sleeper:
        berth = "semi"
    elif has_sleeper and (has_seater or semi):
        berth = "both"
    elif has_sleeper or sl:
        berth = "sleeper"
    elif has_seater:
        berth = "seater"
    else:
        berth = None
    return ac, berth


def _place_names(v: Any) -> Optional[List[str]]:
    if not isinstance(v, list):
        return None
    out: List[str] = []
    for p in v[:30]:
        n = _text(p, 60) if not isinstance(p, dict) else _text(_get(p, "name", "address", "location", "landmark"), 60)
        if n and n not in out:
            out.append(n)
    return out or None


def clean_bus(raw: Dict[str, Any], *, tui: str, day: date, origin: str, destination: str, travellers: int) -> Optional[Dict[str, Any]]:
    sid = _text(_get(raw, *_BUS_ID), 80)
    fare = _num(_get(raw, *_FARE))
    if not sid or not SID_RE.match(sid) or not fare or fare <= 0:
        return None
    operator = _text(_get(raw, "travelsName", "travelName", "travels", "operatorName", "operator", "companyName", "busOperator",
                          "travelsname", "name"), 80) or "Bus"
    kind = _text(_get(raw, "busType", "busTypeName", "busCategory", "type", "coachType"), 80)
    dep = _clock(_get(raw, *_DEP), day)
    arr = _clock(_get(raw, *_ARR), day)
    if dep and arr and arr <= dep:
        arr += timedelta(days=1)                         # a night bus arrives the next day
    seats_left = _num(_get(raw, "availableSeats", "seatsAvailable", "availSeats", "available_seats", "availableSeat", "seats"))
    provider = _text(_get(raw, "providerCode", "provider", "supplierCode", "vendorCode", "source"), 20)
    rating = _num(_get(raw, "rating", "ratings", "busRating", "operatorRating"))
    ac, berth = _bus_flags(kind, raw)
    travellers = max(1, min(int(travellers or 1), MAX_SEATS))
    meta = []
    if ac is not None:
        meta.append("AC" if ac else "Non-AC")
    if berth:
        meta.append({"sleeper": "Sleeper", "seater": "Seater", "both": "Seater/Sleeper", "semi": "Semi-sleeper"}[berth])
    if seats_left:
        meta.append(f"{int(seats_left)} seats left")
    meta.append(f"₹{round(fare):,} per seat")
    item = {
        "id": "bl-" + hashlib.sha1(f"{tui}|{sid}".encode()).hexdigest()[:20],
        "type": "bus", "provider": "DestinoWay (live)", "mode": "LIVE",
        "title": operator, "brand": kind or "Bus", "origin": origin.title(), "destination": destination.title(),
        "departure": dep.isoformat() if dep else None, "arrival": arr.isoformat() if arr else None,
        "duration": _duration(dep, arr, _get(raw, "duration", "journeyDuration", "travelTime", "durationInMins")),
        "price": round(fare * travellers, 2), "fare_per_seat": round(fare, 2), "currency": "INR",
        "meta": meta[:4],          # no stock photo: the card shows a bus icon (the company gives no bus pictures)
        "seats_left": int(seats_left) if seats_left else None,
        "ac": ac, "berth": berth,
        "duration_min": int((arr - dep).total_seconds() // 60) if dep and arr and arr > dep
        else (int(_num(_get(raw, "durationMinutes", "durationInMins")) or 0) or None),
        "pickups": _place_names(_get(raw, "pickups", "boardingPoints", "pickPoints")),
        "drops": _place_names(_get(raw, "dropoffs", "droppingPoints", "dropPoints")),
        "free_cancel": bool(_truthy(_get(raw, "zeroCancellation", "freeCancellation")) or False) or None,
        "rating": round(rating, 1) if rating and 0 < rating <= 5 else None,
        "tui": tui, "bus_service_id": sid, "provider_code": provider if CODE_RE.match(provider) else "",
        "journey_date": day.isoformat(), "check_in": day.isoformat(), "guests": travellers,
    }
    return {k: v for k, v in item.items() if v is not None}


# ------------------------------------------------------------------------------------------------ talking to the company API
class BusError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


async def _post(client: httpx.AsyncClient, path: str, body: Dict[str, Any], shape: str) -> Any:
    b = base()
    if not b:
        raise BusError(503, "not configured")
    try:
        r = await client.post(f"{b}{path}", json=body, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise BusError(0, f"network: {type(exc).__name__}") from exc
    try:
        data = r.json()
    except ValueError:
        data = None
    if data is not None:
        _keep_shape(shape, data)
    if r.status_code >= 400:
        raise BusError(r.status_code, f"http {r.status_code}")
    if data is None:
        raise BusError(502, "not json")
    if isinstance(data, dict) and data.get("success") is False and not _bus_list(data):
        raise BusError(502, _text(data.get("message") or data.get("error"), 120) or "failed")
    return data


def _done(body: Any) -> bool:
    st = _text(_deep(body, "status", "searchStatus", "state", depth=2), 30).lower()
    if st in ("inprogress", "in_progress", "pending", "running", "searching", "processing"):
        return False
    more = _truthy(_deep(body, "isCompleted", "completed", "isComplete", depth=2))
    return more is not False


_SEARCHES: Dict[str, Tuple[str, float]] = {}
_LOCKS: Dict[str, asyncio.Lock] = {}


async def search(origin: str, destination: str, day: date, travellers: int = 1, sleep=asyncio.sleep,
                 filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{items, note, matched}. note: '' | 'none' (no bus on this route and day) | 'down' (the company server did not answer) | ...
    filters (bus_filters keys): the company's own filter first, then the exact time window and the order here. matched False =
    no bus fits them, so every bus is returned (in the asked order) and the chat says so."""
    filters = bus_filters.clean(filters or {})
    key = f"{origin.strip().lower()}|{destination.strip().lower()}|{day.isoformat()}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
        lock = _LOCKS.setdefault(key, asyncio.Lock())
        async with lock:
            raw: List[Dict[str, Any]] = []
            tui = ""
            last_status = 200
            hit = _SEARCHES.get(key)
            if hit and time.time() - hit[1] < SEARCH_TTL:
                try:
                    body = await _post(client, "/search/results", {"tui": hit[0]}, "results")
                    raw, tui = _bus_list(body), hit[0]
                except BusError:
                    raw = []
                if not raw:
                    _SEARCHES.pop(key, None)
            if not raw:
                try:
                    body = await _post(client, "/search", {"from": origin, "to": destination, "onward": day.isoformat()}, "search")
                except BusError as exc:
                    log.warning("bus search start failed: %s", exc)
                    return {"items": [], "note": "down"}
                tui = _tui_of(body)
                raw = _bus_list(body)
                if not tui and not raw:
                    log.warning("bus search: no tui and no buses in the answer")
                    return {"items": [], "note": "down"}
                tries, failed, last_status = 0, 0, 200
                while tui and tries < 12 and failed < 2 and (not raw or not _done(body)):
                    await sleep(2.5 if tries else 1.0)
                    tries += 1
                    try:
                        body = await _post(client, "/search/results", {"tui": tui}, "results")
                    except BusError as exc:
                        # 502 "AKBAR bus getexpresssearch failed": the supplier has nothing for this route (it says so at once);
                        # 504 "AKBAR bus API timed out": the supplier is slow. Neither gets better by asking 12 times.
                        log.warning("bus results failed: %s", exc)
                        failed += 1
                        last_status = exc.status
                        if exc.status in (400, 404, 410):
                            break
                        continue
                    got = _bus_list(body)
                    if got:
                        raw = got
                        if _done(body) or tries >= 4:
                            break
                if raw and tui:
                    _SEARCHES[key] = (tui, time.time())
                    if len(_SEARCHES) > 300:
                        for k, _ in sorted(_SEARCHES.items(), key=lambda kv: kv[1][1])[:100]:
                            _SEARCHES.pop(k, None)
                            _LOCKS.pop(k, None)
    matched = True
    company_did = False
    narrow = {k: v for k, v in filters.items() if k != "bus_order"}
    if raw and tui and narrow:
        wanted = bus_filters.to_company(filters, [_text(_get(b, "operatorName", "travelsName", "operator"), 80) for b in raw])
        if wanted and (not filters.get("bus_operator") or wanted.get("operators")):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
                    body = await _post(client, "/search/results", {"tui": tui, "filters": wanted}, "filtered")
                got = _bus_list(body)
                if not got and not _has_bus_list(body):
                    raise BusError(502, "no bus list in the filtered answer")
                company_did = True
                if got:
                    raw_f = got
                else:
                    raw_f, matched = raw, False
            except BusError as exc:
                log.warning("company bus filter failed, filtering here: %s", exc)
    items = [x for x in (clean_bus(b, tui=tui, day=day, origin=origin, destination=destination, travellers=travellers)
                         for b in (raw_f if company_did and matched else raw)) if x]
    if narrow and matched:
        # after the company's filter only what it cannot do (the exact window, a part of an operator's name); without it, all of it
        rest = {k: v for k, v in narrow.items() if k in ("bus_dep_from", "bus_dep_to", "bus_operator")} if company_did else narrow
        kept = [x for x in items if bus_filters.matches(x, rest)] if rest else items
        if kept:
            items = kept
        else:
            matched = False
            items = [x for x in (clean_bus(b, tui=tui, day=day, origin=origin, destination=destination, travellers=travellers) for b in raw) if x]
    # a bus that has already left (or leaves in the next 30 minutes) can not be booked: never show it
    soon = (datetime.utcnow() + timedelta(hours=5, minutes=30) + timedelta(minutes=30)).isoformat()
    left = [x for x in items if x.get("departure") and x["departure"] < soon]
    items = [x for x in items if not (x.get("departure") and x["departure"] < soon)]
    if left and not items:
        return {"items": [], "note": "gone"}
    seen, out = set(), []
    for it in items:
        if it["id"] not in seen:
            seen.add(it["id"])
            out.append(it)
    out = bus_filters.order(out, filters.get("bus_order"))
    if raw and not out:
        log.warning("bus search: %d buses came back but none could be read (see /api/buses/live/shape)", len(raw))
    if out:
        note = ""
        _WORKING[(origin.strip().title(), destination.strip().title())] = time.time()
    elif raw:
        note = "down"                   # buses came back but could not be read
    elif last_status in (0, 503, 504):
        note = "down"
    elif last_status == 502:
        note = "route"                  # the supplier fails this route outright ("AKBAR bus getexpresssearch failed"): another date won't help
    else:
        note = "none"                   # the route works, there is just no bus that day
    return {"items": out, "note": note, "matched": matched if out else True}


# Routes that really gave buses lately (any visitor's search): the honest suggestion when a route is not served.
_WORKING: Dict[Tuple[str, str], float] = {}
WORKING_TTL = 6 * 3600


def working_routes(limit: int = 4, skip: Tuple[str, ...] = ()) -> List[str]:
    now = time.time()
    seen, out = set(), []
    for (a, b), at in sorted(_WORKING.items(), key=lambda kv: -kv[1]):
        if now - at > WORKING_TTL or a.lower() in skip and b.lower() in skip:
            continue
        key = (_same_city(a), _same_city(b))
        if key in seen:
            continue
        seen.add(key)
        out.append(f"{a} → {b}")
        if len(out) >= limit:
            break
    return out


_ALIASES = {"bengaluru": "bangalore", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata", "gurgaon": "gurugram",
            "vizag": "visakhapatnam", "trivandrum": "thiruvananthapuram", "cochin": "kochi"}


def _same_city(name: str) -> str:
    n = name.strip().lower()
    return _ALIASES.get(n, n)


# The company's own city list (POST /bus/stations: [{name, type: from | to | popular}]). Only "this city is on the partner's list",
# never a promise that buses run there (Delhi and Jaipur are on it and their route fails).
_STATIONS: Dict[str, Any] = {"until": 0.0, "names": []}


async def stations() -> List[str]:
    if _STATIONS["until"] > time.time():
        return _STATIONS["names"]
    names: List[str] = []
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
            body = await _post(client, "/stations", {}, "stations")
        rows = body.get("data") if isinstance(body, dict) else body
        for r in rows if isinstance(rows, list) else []:
            n = _text(_get(r, "name", "cityName", "city") if isinstance(r, dict) else r, 40)
            if n and _same_city(n) not in {_same_city(x) for x in names}:
                names.append(n)
    except BusError as exc:
        log.warning("bus stations failed: %s", exc)
    _STATIONS.update(until=time.time() + (3600 if names else 120), names=names[:12])
    return _STATIONS["names"]


# ------------------------------------------------------------------------------------------------ one bus: seats, points, rules
def _seat_list(body: Any) -> List[Dict[str, Any]]:
    best: List[Dict[str, Any]] = []
    for lst in _lists(body, 6):
        s = lst[0]
        if _get(s, "seatName", "seatNo", "seatNumber", "seatId", "seat", "name", "id") is not None and (
                _get(s, *_FARE) is not None or _get(s, "available", "isAvailable", "seatStatus", "status", "bookable") is not None):
            if _get(s, "bpId", "boardingPointId", "bpName", "dpId", "droppingPointId") is not None:
                continue
            if len(lst) > len(best):
                best = lst
    return best


def clean_seat(s: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    name = _text(_get(s, "seatName", "seatNo", "seatNumber", "name", "seatId", "seat", "id"), 12)
    if not name:
        return None
    fare = _num(_get(s, *_FARE))
    avail = _truthy(_get(s, "available", "isAvailable", "seatAvailable", "bookable", "isBookable", "seatStatus", "status", "availability"))
    booked = _truthy(_get(s, "isBooked", "booked", "isReserved", "blocked"))
    if avail is None and booked is not None:
        avail = not booked
    ladies = _truthy(_get(s, "ladiesSeat", "isLadiesSeat", "ladies", "isLadies", "reservedForLadies", "femaleOnly"))
    upper = _truthy(_get(s, "isUpper", "upper", "upperDeck", "isUpperDeck"))
    deck = _text(_get(s, "zValue", "deck", "zIndex", "berth"), 10).lower()
    if upper is None and deck:
        upper = deck in ("1", "upper", "u", "true")
    kind = _text(_get(s, "seatType", "type", "berthType"), 20).lower()
    sleeper = _truthy(_get(s, "isSleeper", "sleeper"))
    if sleeper is None:
        length = _num(_get(s, "length"))
        sleeper = True if (length and length >= 2) or "sleep" in kind or "berth" in kind else (False if kind else None)
    row, col = _num(_get(s, "row", "rowNo", "rowNumber", "y")), _num(_get(s, "column", "col", "columnNo", "columnNumber", "x"))
    return {k: v for k, v in {
        "name": name, "fare": round(fare, 2) if fare and fare > 0 else None, "available": bool(avail) and bool(fare and fare > 0),
        "ladies": bool(ladies), "upper": bool(upper), "sleeper": sleeper,
        "row": int(row) if row is not None else None, "col": int(col) if col is not None else None,
    }.items() if v is not None}


def _hhmm(t: Any) -> str:
    m = re.search(r"T(\d{2}:\d{2})", str(t or ""))
    return m.group(1) if m else _text(t, 30)


def _points(body: Any, *names: str, id_keys: Tuple[str, ...] = ()) -> List[Dict[str, Any]]:
    """id_keys first: a boarding point's id is its buid, a dropping point's its duid (the other one is 0 or null there)."""
    v = _deep(body, *names, depth=5)
    if not isinstance(v, list):
        return []
    out = []
    for p in v[:60]:
        if not isinstance(p, dict):
            continue
        pid = next((_text(p.get(k), 40) for k in id_keys if _text(p.get(k), 40) not in ("", "0")), "") or _text(_get(p, "bpId", "dpId", "id", "pointId", "boardingPointId", "droppingPointId", "cityPointIndex",
                         "bpIdentifier", "dpIdentifier", "locationId"), 40)
        name = _text(_get(p, "name", "bpName", "dpName", "pointName", "location", "locationName", "cityPointName", "landmark"), 80)
        if not pid or not name:
            continue
        t = _get(p, "time", "bpTime", "dpTime", "pointTime", "cityPointTime", "prime", "departureTime", "arrivalTime")
        out.append({k: v for k, v in {
            "id": pid, "name": name, "time": _hhmm(t) if not isinstance(t, (int, float)) else str(int(t)),
            "address": _text(_get(p, "address", "cityPointAddress", "locationAddress"), 120),
            "landmark": _text(_get(p, "landMark", "landmark"), 120),
            "contact": _text(_get(p, "contactNumber", "phone", "contact"), 40),
        }.items() if v})
    return out


def _policy(body: Any) -> List[str]:
    out: List[str] = []
    for lst in _lists(body, 5):
        for r in lst[:12]:
            frm = _get(r, "fromHours", "from", "fromTime", "startHours", "minHours", "hoursBefore", "cutoffFrom", "timeFrom")
            to = _get(r, "toHours", "to", "toTime", "endHours", "maxHours", "cutoffTo", "timeTo")
            pct = _get(r, "percentageCharge", "percentage", "chargePercentage", "deductionPercent", "cancellationCharge",
                       "charge", "deduction", "penalty", "refundPercent")
            amt = _get(r, "amount", "chargeAmount", "cancellationAmount", "refundAmount")
            txt = _text(_get(r, "policy", "description", "text", "message", "rule", "condition"), 160)
            when_txt = _text(_get(r, "cancellationTime", "timeSlot", "window"), 60)
            ded = _text(_get(r, "deductionPercentage", "deductionPercent"), 10)
            chg = _num(_get(r, "cancellationCharges", "cancellationCharge", "charges"))
            if when_txt and (ded or chg is not None):
                parts = [p for p in (f"{ded} deducted" if ded else "", f"₹{round(chg):,}" if chg is not None else "") if p]
                out.append(f"{when_txt}: " + (f"{parts[0]} ({parts[1]})" if len(parts) == 2 else parts[0]))
            elif txt:
                out.append(txt)
            elif pct is not None or amt is not None:
                when = ""
                if frm is not None and to is not None:
                    when = f"{_text(frm, 20)} to {_text(to, 20)} hours before departure"
                elif frm is not None:
                    when = f"more than {_text(frm, 20)} hours before departure"
                elif to is not None:
                    when = f"less than {_text(to, 20)} hours before departure"
                charge = f"{_text(pct, 10)}% charge" if pct is not None else f"₹{_text(amt, 12)} charge"
                out.append(f"{when}: {charge}" if when else charge)
        if out:
            return out[:8]
    for k in ("policy", "cancellationPolicy", "description", "message", "terms"):
        v = _deep(body, k, depth=3)
        if isinstance(v, str) and len(v) > 8:
            return [p.strip() for p in re.split(r"[\n;|]+", v) if p.strip()][:8]
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            return [_text(x, 160) for x in v[:8]]
    return []


def _hours_window(label: str) -> Optional[Tuple[float, Optional[float]]]:
    """'Within 12 Hrs' -> (0, 12); 'Between 12 to 24 Hrs' -> (12, 24); 'Before 24 Hrs' / 'More than 24 Hrs' -> (24, None)."""
    t = label.lower()
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", t)]
    if not nums:
        return None
    if re.search(r"between|from", t) and len(nums) >= 2:
        return (min(nums[:2]), max(nums[:2]))
    if re.search(r"within|less\s*than|under|upto|up\s*to", t):
        return (0.0, nums[0])
    if re.search(r"before|more\s*than|above|after|over", t):
        return (nums[0], None)
    return None


def policy_rules(body: Any) -> List[Dict[str, Any]]:
    """The cancellation rules as numbers: [{label, from_h, to_h, pct, charge}] (hours before departure; to_h None = no limit).
    From the company's {cancellationTime, deductionPercentage, cancellationCharges}, or {fromHours, toHours, percentage}."""
    out: List[Dict[str, Any]] = []
    for lst in _lists(body, 5):
        for r in lst[:12]:
            label = _text(_get(r, "cancellationTime", "timeSlot", "window"), 60)
            pct = _num(_get(r, "deductionPercentage", "deductionPercent", "percentageCharge", "percentage", "chargePercentage"))
            charge = _num(_get(r, "cancellationCharges", "cancellationCharge", "charges", "chargeAmount"))
            # a rule given as a clock time, not hours: "Before 2026-12-11 13:00" (the company's dev API, 11 Dec). Kept as times;
            # bus_book turns them into hours before departure once the departure is known.
            stamps = re.findall(r"(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})", label or "")
            if stamps and pct is not None and 0 <= pct <= 100:
                at = [f"{d}T{int(h):02d}:{m}" for d, h, m in stamps[:2]]
                kind = "between" if len(at) == 2 else ("after" if re.search(r"\bafter\b|\bfrom\b|\bsince\b|baad", label, re.I) else "before")
                out.append({"label": label, "from_h": None, "to_h": None, "pct": pct,
                            "charge": round(charge, 2) if charge is not None else None, "at": at, "kind": kind})
                continue
            win = _hours_window(label) if label else None
            if not win:
                frm, to = _num(_get(r, "fromHours", "minHours", "startHours")), _num(_get(r, "toHours", "maxHours", "endHours"))
                if frm is not None or to is not None:
                    win = (frm or 0.0, to)
                    label = label or (f"{int(frm or 0)} to {int(to)} hours before departure" if to else f"More than {int(frm or 0)} hours before departure")
            if win and pct is not None and 0 <= pct <= 100:
                out.append({"label": label, "from_h": win[0], "to_h": win[1], "pct": pct,
                            "charge": round(charge, 2) if charge is not None else None})
        if out:
            break
    return sorted(out, key=lambda x: (x["from_h"] is None, x["from_h"] or 0))


def _amenities(body: Any) -> List[str]:
    out: List[str] = []
    for k in ("amenities", "amenityList", "busAmenities", "facilities", "features"):
        v = _deep(body, k, depth=4)
        if isinstance(v, list):
            for a in v[:30]:
                name = _text(a, 40) if not isinstance(a, dict) else _text(_get(a, "name", "amenityName", "title", "label", "value"), 40)
                if name and name not in out:
                    out.append(name)
            if out:
                return out
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, list) and data and all(isinstance(x, str) for x in data):
        return [_text(x, 40) for x in data[:30]]
    return out


async def fetch_detail(tui: str, sid: str, day: str, provider: str) -> Dict[str, Any]:
    key = f"{tui}|{sid}|{day}|{provider}"
    hit = _DETAILS.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    body = {"tui": tui, "busServiceId": sid}
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=8.0)) as client:
        layout, policy, amen = await asyncio.gather(
            _post(client, "/seat-layout", {**body, "journeyDate": day, "providerCode": provider}, "seat_layout"),
            _post(client, "/cancellation-policy", body, "cancellation"),
            _post(client, "/amenities", body, "amenities"),
            return_exceptions=True,
        )
    warnings = []
    if isinstance(layout, BusError) and layout.status in (404, 410):
        raise layout
    seats: List[Dict[str, Any]] = []
    boarding: List[Dict[str, Any]] = []
    dropping: List[Dict[str, Any]] = []
    if isinstance(layout, Exception):
        warnings.append("seat layout unavailable")
    else:
        seats = [x for x in (clean_seat(s) for s in _seat_list(layout)[:80]) if x]
        boarding = _points(layout, "pickPoints", "boardingPoints", "boardingPoint", "bpDetails", "boardingTimes", "boarding", "bpList",
                           id_keys=("buid", "BUID", "bpId"))
        dropping = _points(layout, "dropPoints", "droppingPoints", "droppingPoint", "dpDetails", "droppingTimes", "dropping", "dpList",
                           id_keys=("duid", "DUID", "dpId"))
    data = {
        "seats": seats,
        "has_upper": any(s.get("upper") for s in seats),
        "boarding": boarding, "dropping": dropping,
        "cancellation": [] if isinstance(policy, Exception) else _policy(policy),
        "cancellation_rules": [] if isinstance(policy, Exception) else policy_rules(policy),
        "amenities": [] if isinstance(amen, Exception) else _amenities(amen),
        "warnings": warnings + (["cancellation unavailable"] if isinstance(policy, Exception) else [])
                    + (["amenities unavailable"] if isinstance(amen, Exception) else []),
    }
    if seats or data["cancellation"] or data["amenities"]:
        _DETAILS[key] = (time.time() + DETAIL_TTL, data)
        if len(_DETAILS) > 300:
            for k in list(_DETAILS)[:100]:
                _DETAILS.pop(k, None)
    return data


_DETAILS: Dict[str, Tuple[float, Dict[str, Any]]] = {}

# The company's dev API sometimes puts a wrong number in a seat's customerFare: ₹5.25 / ₹10.5 / ₹73.5 for a bus listed at
# ₹105 / ₹110 / ₹174 (about 5% of the fare: the tax, not the fare). A seat is never sold at such a price: a seat priced under
# FARE_FLOOR x the bus's own list fare is shown as not bookable, with a note. The real fix is in the company API.
FARE_FLOOR = 0.5


def guard_fares(data: Dict[str, Any], list_fare: Optional[float]) -> Dict[str, Any]:
    if not list_fare or list_fare <= 0:
        return data
    seats, bad = [], 0
    for x in data.get("seats") or []:
        if x.get("fare") and x["fare"] < list_fare * FARE_FLOOR:
            bad += 1
            x = {**x, "available": False, "price_problem": True}
        seats.append(x)
    if bad:
        log.warning("bus seat fares look wrong: %d seat(s) under %.0f%% of the list fare %.2f", bad, FARE_FLOOR * 100, list_fare)
    return {**data, "seats": seats, "price_problem": bad, "list_fare": list_fare}


async def checked_detail(tui: str, sid: str, day: str, provider: str) -> Dict[str, Any]:
    """fetch_detail + the fare guard, against the list fare of the card that was searched (server-side, never the browser's)."""
    data = await fetch_detail(tui, sid, day, provider)
    item = None
    if _GET_ITEM:
        try:
            item = await _GET_ITEM(item_id_for(tui, sid))
        except Exception:
            item = None
    return guard_fares(data, _num((item or {}).get("fare_per_seat")))


# ------------------------------------------------------------------------------------------------ routes
class BusRef(BaseModel):
    tui: str = Field(..., max_length=160)
    bus_service_id: str = Field(..., max_length=80)
    journey_date: str = Field(..., max_length=10)
    provider_code: str = Field("", max_length=20)


class QuoteIn(BusRef):
    item_id: str = Field(..., max_length=40)
    seats: List[str] = Field(..., min_length=1, max_length=MAX_SEATS)
    boarding_id: str = Field("", max_length=40)
    dropping_id: str = Field("", max_length=40)


def _check(ref: BusRef) -> None:
    if not TUI_RE.match(ref.tui) or not SID_RE.match(ref.bus_service_id) or not CODE_RE.match(ref.provider_code) \
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ref.journey_date):
        raise HTTPException(status_code=400, detail="Invalid bus reference.")


def item_id_for(tui: str, sid: str) -> str:
    return "bl-" + hashlib.sha1(f"{tui}|{sid}".encode()).hexdigest()[:20]


_BOOKING_INFO: Optional[Callable] = None    # bus_book: real or demo booking, and who can be booked (titles, youngest age)


def set_booking_info(fn: Callable) -> None:
    global _BOOKING_INFO
    _BOOKING_INFO = fn


def set_taken(fn: Callable) -> None:
    global _TAKEN
    _TAKEN = fn


def mark_taken(data: Dict[str, Any], taken: set) -> Dict[str, Any]:
    """Seats held or booked through the chatbot by someone else are shown as taken. (The demo makes no supplier hold, so the
    supplier's own layout does not know them yet.)"""
    if not taken:
        return data
    seats = [{**x, "available": False, "held": True} if x.get("name") in taken and x.get("available") else x for x in data.get("seats") or []]
    return {**data, "seats": seats}


@router.post("/buses/live/detail")
async def bus_detail(ref: BusRef, request: Request):
    _check(ref)
    _limit(request, "detail")
    try:
        data = await checked_detail(ref.tui, ref.bus_service_id, ref.journey_date, ref.provider_code)
        if _TAKEN:
            try:
                data = mark_taken(data, await _TAKEN(request, ref.bus_service_id, ref.journey_date))
            except Exception as exc:          # never lose the seat map over this
                log.warning("bus taken seats skipped: %s", type(exc).__name__)
        if _BOOKING_INFO:
            data = {**data, "booking": _BOOKING_INFO()}
        return data
    except BusError as exc:
        if exc.status in (404, 410):
            raise HTTPException(status_code=410, detail="This bus search has expired. Please search again.")
        log.warning("bus detail failed: %s", exc)
        raise HTTPException(status_code=502, detail="Bus details are not available right now. Please try again.")


@router.post("/buses/live/quote")
async def bus_quote(body: QuoteIn, request: Request):
    """The price of the chosen seats, from the company's own seat layout (asked again here, never taken from the browser), signed
    for /bookings."""
    _check(body)
    _limit(request, "quote", 20)
    if body.item_id != item_id_for(body.tui, body.bus_service_id):
        raise HTTPException(status_code=400, detail="This bus does not match the search. Please search again.")
    names = list(dict.fromkeys(_text(s, 12) for s in body.seats if _text(s, 12)))
    if not names:
        raise HTTPException(status_code=400, detail="Choose a seat.")
    try:
        data = await checked_detail(body.tui, body.bus_service_id, body.journey_date, body.provider_code)
    except BusError as exc:
        raise HTTPException(status_code=410 if exc.status in (404, 410) else 502,
                            detail="This bus search has expired. Please search again." if exc.status in (404, 410)
                            else "Seats could not be checked right now. Please try again.")
    by_name = {s["name"]: s for s in data["seats"]}
    chosen = []
    for n in names:
        s = by_name.get(n)
        if not s or not s.get("available") or not s.get("fare"):
            raise HTTPException(status_code=409, detail=f"The price of seat {n} did not come through correctly. Please choose another seat."
                                if s and s.get("price_problem") else f"Seat {n} is no longer available. Please choose another seat.")
        chosen.append({"name": n, "fare": s["fare"]})
    if data["boarding"] and body.boarding_id not in {p["id"] for p in data["boarding"]}:
        raise HTTPException(status_code=400, detail="Choose a boarding point.")
    if data["dropping"] and body.dropping_id not in {p["id"] for p in data["dropping"]}:
        raise HTTPException(status_code=400, detail="Choose a dropping point.")
    total = round(sum(s["fare"] for s in chosen), 2)
    if not _SIGN:
        raise HTTPException(status_code=503, detail="Booking is not available right now.")
    return {"seats": chosen, "total": total, "price_token": _SIGN(body.item_id, total), "currency": "INR"}


@router.get("/buses/live/shape")
async def bus_shape(request: Request):
    """The KEYS of the company's last bus answers (no values, no ids): what the readers above have to understand."""
    _limit(request, "shape", 10)
    return {"base_set": bool(base()), "answers": _SHAPES}
