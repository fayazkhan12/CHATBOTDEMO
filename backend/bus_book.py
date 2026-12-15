"""Bus booking: seat hold -> payment -> ticket -> cancel. A DEMO for now, built in the shape of the supplier's own flow.

The supplier (AKBAR / Benzy bus connect) flow, from its payload samples (Bus_API_Payloads_1.zip):
   8. GetTravelItinerary  passengers + contact + BUID/DUID + seat + NetFare/GrossFare   -> transactionID  (the seats are held)
   9. startpay            TransactionID, NetAmount, DepositPayment (the agent's wallet)   -> crspnr, bookStatus
  10. getbusitinerary     TransactionID, FyearID                                          -> the ticket: ticketNumber per passenger, PNR
  11. GetCancelBooking    TransactionID, the seats (PaxID, SeatName, TicketNumber)         -> cancellationID
The company's own API now has the whole flow (/travel-itinerary, /payments/{id}/order|verify|cancel, /bookings/{id}): with
BUS_REAL_BOOKING=1 and a DestinoWay login, bus_company.py sends each step there and the booking shows in the company's admin.
Otherwise (the default) this module does every step itself: the seats, fares, boarding/dropping points and cancellation rules are
LIVE (bus_live.py), the hold, the ticket and the cancellation are DEMO. No supplier booking is made, no ticket is issued.

Each step saves the request it WOULD send, in the supplier's own field names (booking.bus.requests), so wiring the real calls is a
matter of sending them to the company's endpoints once they exist.

Money order, when it goes live: the customer pays the company (Razorpay) -> the payment is verified -> only then startpay. Never
startpay before the payment is verified: startpay takes the money from the company's wallet.
"""
from __future__ import annotations

import logging
import random
import re
import string
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

try:
    import bus_live
    import bus_company
except ImportError:  # started from the repo root
    from backend import bus_live, bus_company

log = logging.getLogger("destinoway.busbook")
router = APIRouter(prefix="/api")

HOLD_MINUTES = 10                  # how long held seats wait for the payment
PAY_GRACE_MINUTES = 5              # a payment begun just before the hold ran out may finish a little after it
GST_PCT = 5                        # the supplier's fare = seat fare + 5% tax (Bus_API_Payloads_1.zip); shown as a breakup
IST = timezone(timedelta(hours=5, minutes=30))
TITLES = ("Mr", "Ms", "Mrs", "Miss", "Master")
MALE_TITLES = ("Mr", "Master")

_deps: Dict[str, Any] = {}


def setup(*, get_db: Callable[[], Any], current_user: Callable, sign: Callable[[str, float], str], get_item: Callable,
          razorpay_order: Callable, use_razorpay: Callable[[bool], bool], rate_limit: Callable, client_ip: Callable,
          safe_item: Callable[[Dict[str, Any]], Dict[str, Any]], razorpay_key: Callable[[], str]) -> None:
    _deps.update(get_db=get_db, sign=sign, get_item=get_item, razorpay_order=razorpay_order, use_razorpay=use_razorpay,
                 rate_limit=rate_limit, client_ip=client_ip, safe_item=safe_item, razorpay_key=razorpay_key)
    _deps["current_user"] = current_user
    bus_live.set_taken(_taken_for_request)
    bus_live.set_booking_info(lambda: {"real": bus_company.enabled(), "min_age": bus_company.MIN_AGE if bus_company.enabled() else 1,
                                       "titles": list(bus_company.TITLE) if bus_company.enabled() else list(TITLES)})


_DONE_STATES = ("confirmed", "paid", "confirmed_demo")


async def taken_seats(service_id: str, journey_date: str, *, except_user: str = "") -> set:
    """Seats of this bus (service + day) already held (unpaid, inside the hold time) or booked through the chatbot, by anyone but
    `except_user`. The demo makes no hold at the supplier, so without this two visitors could book the same seat."""
    now = _now().isoformat()
    cur = _db().bookings.find({"service": "bus", "bus.service_id": service_id, "bus.journey_date": journey_date,
                               "status": {"$in": list(_DONE_STATES) + ["pending_payment"]}},
                              {"_id": 0, "user_id": 1, "status": 1, "bus.hold_until": 1, "bus.passengers": 1})
    out = set()
    async for b in cur:
        if except_user and b.get("user_id") == except_user:
            continue
        bus = b.get("bus") or {}
        if b.get("status") == "pending_payment" and str(bus.get("hold_until") or "") <= now:
            continue                       # the hold ran out: the seats are free again
        out.update(p.get("seat") for p in bus.get("passengers") or [] if p.get("status") != "cancelled")
    out.discard(None)
    return out


async def _taken_for_request(request: Request, service_id: str, journey_date: str) -> set:
    try:
        user = await _deps["current_user"](request)
    except Exception:
        user = None
    return await taken_seats(service_id, journey_date, except_user=(user or {}).get("user_id", ""))


def fare_breakup(total: float) -> Dict[str, float]:
    """The customer fare already includes the 5% GST: base = total / 1.05."""
    base = round(total / (1 + GST_PCT / 100), 2)
    return {"base": base, "gst": round(total - base, 2), "gst_pct": GST_PCT, "total": round(total, 2)}


async def _user(request: Request) -> Dict[str, Any]:
    return await _deps["current_user"](request)


def _db():
    return _deps["get_db"]()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _digits(n: int) -> str:
    return str(random.SystemRandom().randint(10 ** (n - 1), 10 ** n - 1))


def _ticket_no() -> str:
    rnd = random.SystemRandom()
    return "".join(rnd.choice(string.ascii_uppercase + string.digits) for _ in range(8))


# ------------------------------------------------------------------------------------------------ the hold (supplier step 8)
class PassengerIn(BaseModel):
    seat: str = Field(..., max_length=12)
    title: str = Field(..., max_length=8)
    first_name: str = Field(..., max_length=40)
    last_name: str = Field(..., max_length=40)
    age: int = Field(..., ge=1, le=110)


class ContactIn(BaseModel):
    email: str = Field(..., max_length=120)
    phone: str = Field(..., max_length=20)


class HoldIn(bus_live.BusRef):
    item_id: str = Field(..., max_length=40)
    seats: List[str] = Field(..., min_length=1, max_length=bus_live.MAX_SEATS)
    boarding_id: str = Field("", max_length=40)
    dropping_id: str = Field("", max_length=40)
    passengers: List[PassengerIn] = Field(..., min_length=1, max_length=bus_live.MAX_SEATS)
    contact: ContactIn


_NAME = re.compile(r"^[A-Za-z][A-Za-z .'\-]{0,39}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _phone(raw: str) -> Optional[str]:
    m = re.match(r"^(?:\+91|0091|91|0)?([6-9]\d{9})$", re.sub(r"[\s\-()]", "", raw or ""))
    return m.group(1) if m and len(set(m.group(1))) > 1 else None


def _check_people(body: HoldIn) -> Dict[str, str]:
    seats = [s.strip() for s in body.seats]
    if len(set(seats)) != len(seats):
        raise HTTPException(status_code=400, detail="The same seat is chosen twice.")
    by_seat: Dict[str, PassengerIn] = {}
    for p in body.passengers:
        if p.seat not in seats or p.seat in by_seat:
            raise HTTPException(status_code=400, detail="Every chosen seat needs exactly one traveller.")
        if p.title not in TITLES:
            raise HTTPException(status_code=422, detail=f"Seat {p.seat}: choose Mr, Ms, Mrs, Miss or Master.")
        for part, label in ((p.first_name, "first name"), (p.last_name, "last name")):
            if not _NAME.match(part.strip()) or sum(ch.isalpha() for ch in part) < (2 if label == "first name" else 1):
                raise HTTPException(status_code=422, detail=f"Seat {p.seat}: please enter a valid {label}, as on the ID.")
        by_seat[p.seat] = p
    if len(by_seat) != len(seats):
        raise HTTPException(status_code=400, detail="Every chosen seat needs exactly one traveller.")
    email = body.contact.email.strip()
    if len(email) > 120 or ".." in email or not _EMAIL.match(email):
        raise HTTPException(status_code=422, detail="Please enter a valid email address.")
    phone = _phone(body.contact.phone)
    if not phone:
        raise HTTPException(status_code=422, detail="Please enter a valid 10 digit Indian mobile number.")
    return {"email": email, "phone": phone}


def _point(points: List[Dict[str, Any]], pid: str) -> Dict[str, Any]:
    return next((p for p in points if p["id"] == pid), {})


def itinerary_request(*, tui: str, service_id: str, provider: str, origin: str, destination: str, bus_type: str,
                      boarding: Dict[str, Any], dropping: Dict[str, Any], passengers: List[Dict[str, Any]],
                      contact: Dict[str, str], total: float) -> Dict[str, Any]:
    """Supplier step 8 (GetTravelItinerary), field for field. ClientId and keys are added by the company backend, never here.
    NetFare: the company passes only the customer's fare (customerFare) through, so both fares are that until it sends netFare."""
    return {
        "TUI": tui, "NumberOfPassengers": len(passengers), "IsTrvavelerSave": False,
        "NetFare": total, "GrossFare": total, "FareChangeAcceptor": False, "PassengerType": "A", "SearchType": "O",
        "Passengers": [{"PassengerID": i, "Title": p["title"], "FirstName": p["first_name"], "LastName": p["last_name"], "Age": str(p["age"])}
                       for i, p in enumerate(passengers, 1)],
        "ContactDetails": {"EmailID": contact["email"], "PhoneNo": contact["phone"], "CountryCode": "+91"},
        "travelItinerary": {"bUSTrvItiOnwardReq": [{
            "ProviderCode": provider, "RowNumber": "0",
            "busTrvItiBusDetails": {
                "BUID": boarding.get("id"), "DUID": dropping.get("id"), "ServiceID": service_id,
                "SourceName": origin, "DestinationName": destination,
                "BoardingPointName": boarding.get("name"), "DroppingPointName": dropping.get("name"), "BPName": boarding.get("name"),
                "BusTypeDet": bus_type, "SeatName": ",".join(p["seat"] for p in passengers), "AllowPartialCancellation": True,
            },
        }]},
    }


@router.post("/buses/book/hold")
async def hold_seats(body: HoldIn, request: Request, user=Depends(_user)):
    bus_live._check(body)
    _deps["rate_limit"](f"bus-hold:{_deps['client_ip'](request)}", 10, 60)
    if body.item_id != bus_live.item_id_for(body.tui, body.bus_service_id):
        raise HTTPException(status_code=400, detail="This bus does not match the search. Please search again.")
    contact = _check_people(body)
    item = await _deps["get_item"](body.item_id)
    if not item:
        raise HTTPException(status_code=410, detail="This bus search has expired. Please search again.")
    try:
        data = await bus_live.checked_detail(body.tui, body.bus_service_id, body.journey_date, body.provider_code)
    except bus_live.BusError as exc:
        gone = exc.status in (404, 410)
        raise HTTPException(status_code=410 if gone else 502, detail="This bus search has expired. Please search again." if gone
                            else "Seats could not be checked right now. Please try again.")
    seat_map = {s["name"]: s for s in data["seats"]}
    people: List[Dict[str, Any]] = []
    for p in body.passengers:
        s = seat_map.get(p.seat)
        if s and s.get("price_problem"):
            raise HTTPException(status_code=409, detail=f"The price of seat {p.seat} did not come through correctly. Please choose another seat.")
        if not s or not s.get("available") or not s.get("fare"):
            raise HTTPException(status_code=409, detail=f"Seat {p.seat} is no longer available. Please choose another seat.")
        if s.get("ladies") and p.title in MALE_TITLES:
            raise HTTPException(status_code=422, detail=f"Seat {p.seat} is reserved for ladies. Please choose another seat for {p.first_name}.")
        people.append({"seat": p.seat, "fare": s["fare"], "title": p.title, "first_name": " ".join(p.first_name.split()),
                       "last_name": " ".join(p.last_name.split()), "age": p.age,
                       "gender": "Male" if p.title in MALE_TITLES else "Female", "status": "booked"})
    clash = sorted(set(p["seat"] for p in people) & await taken_seats(body.bus_service_id, body.journey_date, except_user=user["user_id"]))
    if clash:
        raise HTTPException(status_code=409, detail=f"Seat {', '.join(clash)} was just taken by another traveller. Please choose another seat.")
    boarding, dropping = _point(data["boarding"], body.boarding_id), _point(data["dropping"], body.dropping_id)
    if data["boarding"] and not boarding:
        raise HTTPException(status_code=400, detail="Choose a boarding point.")
    if data["dropping"] and not dropping:
        raise HTTPException(status_code=400, detail="Choose a dropping point.")
    total = round(sum(p["fare"] for p in people), 2)
    real = bus_company.enabled()
    company: Dict[str, Any] = {}
    if real:   # the company holds the seats at the supplier and makes its own booking (shows in its admin)
        company = await bus_company.hold(user, tui=body.tui, service_id=body.bus_service_id, boarding_id=boarding.get("id", ""),
                                         dropping_id=dropping.get("id", ""), passengers=people, contact=contact)
        try:
            total = round(float(company.get("amount") or total), 2)       # the company's price: its markup and coupons included
        except (TypeError, ValueError):
            pass

    safe = _deps["safe_item"](item) or {"id": body.item_id}
    safe.update(price=total, price_token=_deps["sign"](body.item_id, total), mode="LIVE" if real else "DEMO", guests=len(people),
                seats=", ".join(p["seat"] for p in people), boarding=boarding.get("name", ""), dropping=dropping.get("name", ""))
    request_8 = itinerary_request(tui=body.tui, service_id=body.bus_service_id, provider=body.provider_code,
                                  origin=str(item.get("origin") or ""), destination=str(item.get("destination") or ""),
                                  bus_type=str(item.get("brand") or ""), boarding=boarding, dropping=dropping,
                                  passengers=people, contact=contact, total=total)
    lead = people[0]
    booking_id = f"DW{uuid.uuid4().hex[:10].upper()}"
    use_rzp = not real and _deps["use_razorpay"](True)       # a real booking is paid to the company's own Razorpay order (/pay)
    order = await _deps["razorpay_order"](booking_id, total, "bus") if use_rzp else None
    now = _now()
    doc = {
        "booking_id": booking_id, "user_id": user["user_id"], "service": "bus", "item": safe,
        "traveller": {"name": f"{lead['first_name']} {lead['last_name']}", "email": contact["email"], "phone": contact["phone"]},
        "amount_rupees": total, "currency": "INR", "status": "pending_payment", "created_at": now.isoformat(),
        "bus": {
            "demo": not real, "status": "held",
            "tui": body.tui, "service_id": body.bus_service_id, "provider": body.provider_code, "journey_date": body.journey_date,
            "transaction_id": str(company.get("transactionId") or _digits(9)),   # step 8 answers a transactionID; the demo makes one up
            "hold_until": (now + timedelta(minutes=HOLD_MINUTES)).isoformat(),
            "passengers": people, "contact": contact,
            "boarding": boarding, "dropping": dropping,
            "cancellation": data.get("cancellation") or [], "rules": data.get("cancellation_rules") or [],
            "requests": {"GetTravelItinerary": request_8},
        },
    }
    doc["bus"]["fare_breakup"] = fare_breakup(total)
    if real:
        fb = company.get("fareBreakdown") or {}
        gst = fb.get("gstAmount")
        if isinstance(gst, (int, float)) and gst >= 0:
            doc["bus"]["fare_breakup"] = {"base": round(total - gst + float(fb.get("couponDiscount") or 0), 2), "gst": round(gst, 2),
                                          "gst_pct": None, "coupon": float(fb.get("couponDiscount") or 0), "total": total}
        doc["bus"]["company"] = {"booking_id": str(company["bookingId"]), "transaction_id": company.get("transactionId")}
        doc["bus"]["hold_until"] = (now + timedelta(minutes=HOLD_MINUTES - 0.5)).isoformat()   # the company counts from its own clock
    if order:
        doc["razorpay_order_id"] = order["id"]
    # the visitor's own earlier unpaid hold on this bus (went back and chose again) is let go: one hold per visitor per bus
    await _db().bookings.update_many({"user_id": user["user_id"], "service": "bus", "status": "pending_payment",
                                      "bus.service_id": body.bus_service_id, "bus.journey_date": body.journey_date},
                                     {"$set": {"status": "replaced", "bus.status": "replaced"}})
    await _db().bookings.insert_one(dict(doc))
    return {"booking_id": booking_id, "amount_rupees": total, "razorpay_order_id": order["id"] if order else None,
            "razorpay_key_id": _deps["razorpay_key"]() if order else None, "mode": "LIVE" if real else "DEMO",
            "payment": "company" if real else "test" if order else "none", "hold_until": doc["bus"]["hold_until"], "fare_breakup": doc["bus"]["fare_breakup"]}


# ------------------------------------------------------------------------------------------------ the ticket (supplier steps 9-10)
async def after_payment(booking_id: str) -> None:
    """Called once a bus booking is paid (verified Razorpay payment) or demo-confirmed: issue the ticket.
    Real: startpay {TransactionID, NetAmount, DepositPayment} then getbusitinerary {TransactionID, FyearID}. Demo: made up here."""
    db = _db()
    booking = await db.bookings.find_one({"booking_id": booking_id}, {"_id": 0})
    bus = (booking or {}).get("bus")
    if not bus or bus.get("ticket") or bus.get("company"):
        return                         # a real booking: the company pays the supplier and issues the ticket (see /verify)
    held = str(bus.get("hold_until") or "")
    if held and (_now() - timedelta(minutes=PAY_GRACE_MINUTES)).isoformat() > held:
        # paid after the seats were let go: no ticket; the money has to go back (real: a Razorpay refund)
        await db.bookings.update_one({"booking_id": booking_id}, {"$set": {
            "status": "refund_due", "bus.status": "expired",
            "bus.refund_note": "Paid after the 10 minutes to pay were over, so the seats had been let go. The full amount is refunded."}})
        log.warning("bus booking %s paid after its hold ran out: refund due", booking_id)
        return
    pnr = "DEMO" + _ticket_no()
    people = [{**p, "pax_id": int(_digits(5)), "ticket_number": _ticket_no()} for p in bus.get("passengers", [])]
    ticket = {"pnr": pnr, "status": "BO0", "status_text": "Booked", "issued_at": _now().isoformat(), "demo": True}
    requests = dict(bus.get("requests") or {})
    requests["startpay"] = {"TransactionID": int(bus["transaction_id"]), "NetAmount": booking["amount_rupees"], "PaymentAmount": 0,
                            "OnlinePayment": False, "DepositPayment": True, "TUI": bus["tui"], "Hold": False}
    requests["getbusitinerary"] = {"TransactionID": bus["transaction_id"]}
    await db.bookings.update_one({"booking_id": booking_id}, {"$set": {
        "bus.ticket": ticket, "bus.passengers": people, "bus.status": "ticketed", "bus.requests": requests}})


# ------------------------------------------------------------------------------------------------ cancel (supplier step 11)
_DONE = ("confirmed", "paid", "confirmed_demo")


def _departure(booking: Dict[str, Any]) -> Optional[datetime]:
    dep = str((booking.get("item") or {}).get("departure") or "")
    try:
        return datetime.fromisoformat(dep[:19]).replace(tzinfo=IST)     # the company's times are India time, without a zone
    except ValueError:
        return None


def hour_rules(rules: List[Dict[str, Any]], departure: Optional[datetime]) -> List[Dict[str, Any]]:
    """Rules given as clock times ("Before 2026-12-11 13:00") -> hours before departure, like the others. A booking saved before
    11 Dec has such a rule read as hours (from_h 2026): it is read again from its label here."""
    out = []
    for r in rules or []:
        stamps = r.get("at") or [f"{d}T{int(h):02d}:{m}" for d, h, m in re.findall(r"(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})", str(r.get("label") or ""))][:2]
        if not stamps:
            out.append(r)
            continue
        if not departure:
            continue
        try:
            hrs = [(departure - datetime.fromisoformat(x).replace(tzinfo=IST)).total_seconds() / 3600 for x in stamps]
        except ValueError:
            continue
        label = str(r.get("label") or "")
        kind = r.get("kind") or ("between" if len(hrs) == 2 else ("after" if re.search(r"\bafter\b|\bfrom\b|\bsince\b|baad", label, re.I) else "before"))
        if kind == "between":
            lo, hi = sorted(hrs)
            fr, to = max(lo, 0.0), hi
        elif kind == "after":
            fr, to = 0.0, max(hrs[0], 0.0)              # cancelled after that time = fewer hours left than that
        else:
            fr, to = max(hrs[0], 0.0), None             # cancelled before that time = at least that many hours left
        out.append({**r, "from_h": fr, "to_h": to})
    return sorted(out, key=lambda x: x["from_h"])


def refund_for(fare: float, hours_left: float, rules: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The deduction for one seat, from the operator's rules (hours before departure)."""
    rule = next((r for r in rules if hours_left >= r["from_h"] and (r["to_h"] is None or hours_left < r["to_h"])), None)
    if not rule:
        return {"rule": "", "pct": None, "charge": None, "refund": None}
    charge = round(fare * rule["pct"] / 100, 2)
    return {"rule": rule["label"], "pct": rule["pct"], "charge": charge, "refund": round(fare - charge, 2)}


async def _owned(booking_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    booking = await _db().bookings.find_one({"booking_id": str(booking_id)[:40], "user_id": user["user_id"]}, {"_id": 0})
    if not booking or not booking.get("bus"):
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


def _quote(booking: Dict[str, Any], seats: Optional[List[str]] = None) -> Dict[str, Any]:
    bus = booking["bus"]
    if booking.get("status") not in _DONE or not bus.get("ticket"):
        raise HTTPException(status_code=409, detail="Only a booked ticket can be cancelled.")
    dep = _departure(booking)
    if not dep:
        raise HTTPException(status_code=409, detail="The departure time of this bus is not known, so it cannot be cancelled here.")
    hours_left = (dep - _now()).total_seconds() / 3600
    if hours_left <= 0:
        raise HTTPException(status_code=409, detail="This bus has already left, so the ticket cannot be cancelled.")
    active = [p for p in bus["passengers"] if p.get("status") != "cancelled"]
    if seats is not None:
        unknown = [s for s in seats if s not in {p["seat"] for p in active}]
        if unknown or not seats:
            raise HTTPException(status_code=400, detail="Choose the booked seats to cancel.")
        active = [p for p in active if p["seat"] in seats]
    rules = hour_rules(bus.get("rules") or [], dep)
    rows = [{"seat": p["seat"], "name": f"{p['first_name']} {p['last_name']}", "fare": p["fare"],
             **refund_for(p["fare"], hours_left, rules)} for p in active]
    known = all(r["refund"] is not None for r in rows)
    return {"hours_left": round(hours_left, 1), "seats": rows, "rules_known": known,
            "refund": round(sum(r["refund"] for r in rows), 2) if known else None,
            "charge": round(sum(r["charge"] for r in rows), 2) if known else None}


class CancelIn(BaseModel):
    seats: List[str] = Field(..., min_length=1, max_length=bus_live.MAX_SEATS)
    accept_unknown_refund: bool = False    # the visitor was told the refund is not known and still wants to cancel


@router.get("/buses/book/{booking_id}/cancel-quote")
async def cancel_quote(booking_id: str, user=Depends(_user)):
    return _quote(await _owned(booking_id, user))


@router.post("/buses/book/{booking_id}/cancel")
async def cancel_seats(booking_id: str, body: CancelIn, request: Request, user=Depends(_user)):
    _deps["rate_limit"](f"bus-cancel:{_deps['client_ip'](request)}", 10, 60)
    booking = await _owned(booking_id, user)
    return await cancel_booking_seats(booking, list(dict.fromkeys(s.strip() for s in body.seats)),
                                      accept_unknown_refund=body.accept_unknown_refund)


async def user_bus_bookings(user_id: str, limit: int = 5) -> List[Dict[str, Any]]:
    """The visitor's ticketed bus bookings, the next departure first (past ones last)."""
    cur = _db().bookings.find({"user_id": user_id, "service": "bus", "bus.ticket": {"$exists": True}}, {"_id": 0})
    rows = [b async for b in cur]
    now = _now()
    def key(b):
        dep = _departure(b)
        return (0 if dep and dep > now else 1, abs((dep - now).total_seconds()) if dep else 1e12)
    return sorted(rows, key=key)[:limit]


def quote_for(booking: Dict[str, Any], seats: Optional[List[str]] = None) -> Dict[str, Any]:
    return _quote(booking, seats)


async def cancel_booking_seats(booking: Dict[str, Any], seats: List[str], *, accept_unknown_refund: bool = False) -> Dict[str, Any]:
    q = _quote(booking, seats)
    if q["refund"] is None and not accept_unknown_refund:
        raise HTTPException(status_code=409, detail="The operator's refund rules are not known, so the refund can't be worked out. "
                                                    "Cancel only if you accept whatever refund the operator gives.")
    bus = booking["bus"]
    if bus.get("company"):
        active = [p["seat"] for p in bus["passengers"] if p.get("status") != "cancelled"]
        if sorted(seats) != sorted(active):
            raise HTTPException(status_code=409, detail="This ticket can only be cancelled as a whole: choose all its seats.")
        owner = await _db().users.find_one({"user_id": booking["user_id"]}, {"_id": 0}) or {}
        state = await bus_company.cancel(owner, bus["company"]["booking_id"], "Cancelled from the DestinoWay chatbot")
        changes = bus_company.apply_state(booking, state)
        changes["bus.cancellations"] = (bus.get("cancellations") or []) + [
            {"cancellation_id": state.get("cancellationId"), "seats": seats, "refund": q["refund"], "charge": q["charge"],
             "at": _now().isoformat(), "demo": False}]
        changes.setdefault("status", "cancelled")
        changes.setdefault("bus.status", "cancelled")
        changes.setdefault("bus.passengers", [{**p, "status": "cancelled"} for p in bus["passengers"]])
        changes["cancelled_at"] = _now().isoformat()
        await _db().bookings.update_one({"booking_id": booking["booking_id"]}, {"$set": changes})
        return {"cancellation_id": state.get("cancellationId"), "seats": seats, "refund": q["refund"], "charge": q["charge"],
                "status": "cancelled", "demo": False}
    cancellation = {
        "cancellation_id": _digits(9), "seats": seats, "refund": q["refund"], "charge": q["charge"],
        "at": _now().isoformat(), "demo": True,
        # supplier step 11, as it would be sent (GetCancelBooking)
        "request": {"TransactionID": int(bus["transaction_id"]), "AutoCancellation": True, "CancellationReqPassengers": [
            {"PaxID": p.get("pax_id"), "SeatName": p["seat"], "ToCancel": True, "TicketNumber": p.get("ticket_number")}
            for p in bus["passengers"] if p["seat"] in seats]},
    }
    people = [{**p, "status": "cancelled"} if p["seat"] in seats else p for p in bus["passengers"]]
    all_gone = all(p.get("status") == "cancelled" for p in people)
    changes: Dict[str, Any] = {"bus.passengers": people, "bus.cancellations": (bus.get("cancellations") or []) + [cancellation]}
    if all_gone:
        changes.update({"status": "cancelled", "bus.status": "cancelled", "cancelled_at": cancellation["at"]})
    await _db().bookings.update_one({"booking_id": booking["booking_id"]}, {"$set": changes})
    return {"cancellation_id": cancellation["cancellation_id"], "seats": seats, "refund": q["refund"], "charge": q["charge"],
            "status": "cancelled" if all_gone else booking.get("status"), "demo": True}


# ------------------------------------------------------------------------------------------------ real bookings: pay, verify, refresh
class VerifyIn(BaseModel):
    order_id: str = Field(..., max_length=80)
    payment_id: str = Field(..., max_length=80)
    signature: str = Field(..., max_length=128)


def _company_booking(booking: Dict[str, Any]) -> str:
    cid = ((booking.get("bus") or {}).get("company") or {}).get("booking_id")
    if not cid:
        raise HTTPException(status_code=409, detail="This is a demo booking.")
    return cid


async def _apply(booking: Dict[str, Any], state: Dict[str, Any], detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    changes = bus_company.apply_state(booking, state, detail)
    await _db().bookings.update_one({"booking_id": booking["booking_id"]}, {"$set": changes})
    fresh = await _db().bookings.find_one({"booking_id": booking["booking_id"]}, {"_id": 0}) or {}
    return {"booking_id": booking["booking_id"], "status": fresh.get("status"), "bus_status": (fresh.get("bus") or {}).get("status")}


@router.post("/buses/book/{booking_id}/pay")
async def pay_real(booking_id: str, request: Request, user=Depends(_user)):
    """The company's Razorpay order for a real booking: the page opens Razorpay with these values."""
    _deps["rate_limit"](f"bus-pay:{_deps['client_ip'](request)}", 10, 60)
    booking = await _owned(booking_id, user)
    cid = _company_booking(booking)
    if booking.get("status") != "pending_payment":
        raise HTTPException(status_code=409, detail="This booking is not waiting for a payment.")
    if str(booking["bus"].get("hold_until") or "") <= _now().isoformat():
        raise HTTPException(status_code=409, detail="The 10 minutes to pay are over. Please choose your seats again.")
    data = await bus_company.pay_order(user, cid)
    co = data["checkout"]
    await _db().bookings.update_one({"booking_id": booking_id}, {"$set": {"bus.company.order_id": co["orderId"]}})
    if data.get("amount"):
        await _db().bookings.update_one({"booking_id": booking_id}, {"$set": {"amount_rupees": data["amount"]}})
    return {"booking_id": booking_id, "key_id": co.get("keyId"), "order_id": co["orderId"], "amount_paise": co.get("amount"),
            "currency": co.get("currency") or "INR"}


@router.post("/buses/book/{booking_id}/verify")
async def verify_real(booking_id: str, body: VerifyIn, request: Request, user=Depends(_user)):
    _deps["rate_limit"](f"bus-verify:{_deps['client_ip'](request)}", 20, 60)
    booking = await _owned(booking_id, user)
    cid = _company_booking(booking)
    state = await bus_company.verify(user, cid, body.order_id, body.payment_id, body.signature)
    detail: Dict[str, Any] = {}
    if state.get("supplierStatus") == "confirmed":
        state, detail = await bus_company.refresh(user, cid)
    return await _apply(booking, state, detail)


@router.post("/buses/book/{booking_id}/refresh")
async def refresh_real(booking_id: str, request: Request, user=Depends(_user)):
    """A ticket that was still being issued: ask the company again."""
    _deps["rate_limit"](f"bus-refresh:{_deps['client_ip'](request)}", 20, 60)
    booking = await _owned(booking_id, user)
    state, detail = await bus_company.refresh(user, _company_booking(booking))
    return await _apply(booking, state, detail)
