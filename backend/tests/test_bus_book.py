"""Bus booking (demo, in the supplier's shape): hold -> demo payment -> ticket -> refund quote -> cancel. Fake company API + mock Mongo."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import datetime as dt
import httpx
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
import server, bus_live, bus_book

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

TUI = "5c00c90c-7c02-4feb-9b8c-6d93339dddd6:e1774771-5f9e-4891-b1cf-7794caac3422:202612041146553314"
DAY = (dt.date.today() + dt.timedelta(days=3)).isoformat()
BUS = {"busServiceId": "2000005558220079254", "provider": "RB", "operatorName": "Surya Connect", "busType": "AC Seater/Sleeper (2+1)",
       "departureTime": f"{DAY}T22:00:00", "arrivalTime": f"{DAY}T23:30:00", "durationMinutes": 90, "availableSeats": 20, "customerFare": 945}
LAYOUT = {"success": True, "data": {"tui": TUI, "seats": [
    {"seatName": "1W", "seatType": "Lower seater", "isAvailable": True, "isLadies": 0, "columnNo": 0, "rowNo": 0, "zValue": 0, "customerFare": 945},
    {"seatName": "2W", "seatType": "Lower seater", "isAvailable": True, "isLadies": 1, "columnNo": 1, "rowNo": 0, "zValue": 0, "customerFare": 945},
    {"seatName": "3", "seatType": "Lower seater", "isAvailable": False, "isLadies": 0, "columnNo": 2, "rowNo": 0, "zValue": 0, "customerFare": 945}],
    "pickPoints": [{"name": "KSRTC Bus Stand", "time": f"{DAY}T22:00:00", "landMark": "Vyttila Junction", "address": "Ernakulam", "contactNumber": "9745300287", "buid": 18944739, "duid": 0}],
    "dropPoints": [{"name": "Thrissur Town", "time": f"{DAY}T23:30:00", "landMark": "Sakthan", "address": "Thrissur", "contactNumber": "9846200287", "buid": 0, "duid": 18944757}]}}
POLICY = {"success": True, "data": {"policies": [
    {"cancellationTime": "Within 12 Hrs", "cancellationCharges": 945, "deductionPercentage": "100%"},
    {"cancellationTime": "Between 12 to 24 Hrs", "cancellationCharges": 472, "deductionPercentage": "50%"},
    {"cancellationTime": "Before 24 Hrs", "cancellationCharges": 94, "deductionPercentage": "10%"}]}}

def handler(r):
    p = r.url.path
    if p.endswith("/bus/search"): return httpx.Response(200, json={"success": True, "data": {"tui": TUI, "completed": False, "buses": []}})
    if p.endswith("/bus/search/results"): return httpx.Response(200, json={"success": True, "data": {"tui": TUI, "completed": True, "buses": [BUS]}})
    if p.endswith("/bus/seat-layout"): return httpx.Response(200, json=LAYOUT)
    if p.endswith("/bus/cancellation-policy"): return httpx.Response(200, json=POLICY)
    if p.endswith("/bus/amenities"): return httpx.Response(200, json={"success": True, "data": {"amenities": ["Water Bottle"]}})
    return httpx.Response(404)
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = Fake

server.db = AsyncMongoMockClient()["t"]
USER = {"user_id": "u1", "email": "a@b.in", "name": "Asha Verma"}
async def fake_user(request=None): return USER
server.app.dependency_overrides[bus_book._user] = fake_user
server.app.dependency_overrides[server.current_user] = fake_user
server.app.dependency_overrides[server.optional_user] = fake_user
server.razorpay_client = None
c = TestClient(server.app)

r = c.post("/api/travel/search", json={"service": "buses", "origin": "Ernakulam", "destination": "Thrissur", "start_date": DAY, "end_date": DAY, "travellers": 2}).json()
bus = r["results"][0]
c.post("/api/travel/cache", json=r["results"])
ref = {k: bus[k] for k in ("tui", "bus_service_id", "journey_date", "provider_code")}
d = c.post("/api/buses/live/detail", json=ref).json()
eq([x["pct"] for x in d["cancellation_rules"]], [100.0, 50.0, 10.0], "rules as numbers")
eq((d["boarding"][0]["landmark"], d["boarding"][0]["contact"]), ("Vyttila Junction", "9745300287"), "point landmark + contact")

base = {**ref, "item_id": bus["id"], "boarding_id": "18944739", "dropping_id": "18944757",
        "contact": {"email": "asha@example.com", "phone": "+91 98765 43210"}}
P1 = {"seat": "1W", "title": "Mr", "first_name": "Rohit", "last_name": "Verma", "age": 34}
P2 = {"seat": "2W", "title": "Mrs", "first_name": "Asha", "last_name": "Verma", "age": 31}
bad = lambda **kw: c.post("/api/buses/book/hold", json={**base, **kw})
eq(bad(seats=["1W", "2W"], passengers=[P1]).status_code, 400, "one traveller per seat")
eq(bad(seats=["2W"], passengers=[{**P1, "seat": "2W"}]).status_code, 422, "ladies seat refused for Mr")
eq(bad(seats=["3"], passengers=[{**P1, "seat": "3"}]).status_code, 409, "booked seat refused")
eq(bad(seats=["1W"], passengers=[{**P1, "first_name": "R1"}]).status_code, 422, "bad name")
eq(bad(seats=["1W"], passengers=[P1], contact={"email": "x", "phone": "9876543210"}).status_code, 422, "bad email")
eq(bad(seats=["1W"], passengers=[P1], boarding_id="nope").status_code, 400, "boarding must be real")

h = c.post("/api/buses/book/hold", json={**base, "seats": ["1W", "2W"], "passengers": [P1, P2]})
eq(h.status_code, 200, "hold ok")
h = h.json(); bid = h["booking_id"]
eq((h["amount_rupees"], h["mode"], h["payment"]), (1890.0, "DEMO", "none"), "hold total from layout")
b = c.get(f"/api/bookings/{bid}").json()
req8 = b["bus"]["requests"]["GetTravelItinerary"]
eq((req8["NumberOfPassengers"], req8["GrossFare"], req8["travelItinerary"]["bUSTrvItiOnwardReq"][0]["busTrvItiBusDetails"]["BUID"],
    req8["travelItinerary"]["bUSTrvItiOnwardReq"][0]["busTrvItiBusDetails"]["SeatName"], req8["ContactDetails"]["PhoneNo"]),
   (2, 1890.0, "18944739", "1W,2W", "9876543210"), "supplier step 8 request built")
eq("ClientId" in req8 or "ApiKey" in str(req8), False, "no supplier secrets stored")
eq((b["status"], b["bus"]["status"], b["traveller"]["name"]), ("pending_payment", "held", "Rohit Verma"), "held, unpaid")
eq(c.get(f"/api/buses/book/{bid}/cancel-quote").status_code, 409, "no cancel before ticket")

# checkout attaches the contact (the same booking is reused), then the demo payment
o = c.post("/api/bookings", json={"item": b["item"], "traveller": {"name": "Rohit Verma", "email": "asha@example.com", "phone": "9876543210"},
                                  "amount_rupees": b["amount_rupees"], "service": "bus"}).json()
eq(o["booking_id"], bid, "checkout reuses the held booking")
eq(c.post("/api/bookings/demo-confirm", json={"booking_id": bid}).json()["status"], "confirmed_demo", "demo paid")
b = c.get(f"/api/bookings/{bid}").json()
t = b["bus"]["ticket"]
eq((b["bus"]["status"], len(t["pnr"]) > 4, all(len(p["ticket_number"]) == 8 for p in b["bus"]["passengers"])), ("ticketed", True, True), "ticket issued")
eq(b["bus"]["requests"]["startpay"]["DepositPayment"], True, "startpay request built (after payment only)")

q = c.get(f"/api/buses/book/{bid}/cancel-quote").json()
eq((q["seats"][0]["pct"], q["seats"][0]["refund"], q["refund"]), (10.0, 850.5, 1701.0), "refund: >24h before -> 10% off")
x = c.post(f"/api/buses/book/{bid}/cancel", json={"seats": ["1W"]}).json()
eq((x["refund"], x["status"]), (850.5, "confirmed_demo"), "cancel one seat")
b = c.get(f"/api/bookings/{bid}").json()
eq([p["status"] for p in b["bus"]["passengers"]], ["cancelled", "booked"], "seat 1W cancelled")
eq(b["bus"]["cancellations"][0]["request"]["CancellationReqPassengers"][0]["SeatName"], "1W", "supplier step 11 request built")
eq(c.post(f"/api/buses/book/{bid}/cancel", json={"seats": ["1W"]}).status_code, 400, "can't cancel twice")
x = c.post(f"/api/buses/book/{bid}/cancel", json={"seats": ["2W"]}).json()
eq(x["status"], "cancelled", "all seats -> booking cancelled")

# a seat whose price came through wrong (the company dev API: ₹47.25 for a ₹945 bus) is closed, never sold
LAYOUT["data"]["seats"].append({"seatName": "9", "seatType": "Lower seater", "isAvailable": True, "isLadies": 0, "columnNo": 3, "rowNo": 0, "zValue": 0, "customerFare": 47.25})
bus_live._DETAILS.clear()
d2 = c.post("/api/buses/live/detail", json=ref).json()
s9 = next(x for x in d2["seats"] if x["name"] == "9")
eq((s9["available"], s9.get("price_problem"), d2["price_problem"], d2["list_fare"]), (False, True, 1, 945.0), "wrong seat price closed")
x = c.post("/api/buses/book/hold", json={**base, "seats": ["9"], "passengers": [{**P1, "seat": "9"}]})
eq((x.status_code, "did not come through" in x.json()["detail"]), (409, True), "wrong-price seat can't be held")
q9 = c.post("/api/buses/live/quote", json={**ref, "item_id": bus["id"], "seats": ["9"], "boarding_id": "18944739", "dropping_id": "18944757"})
eq(q9.status_code, 409, "wrong-price seat can't be quoted")

# the refund window
rules = d["cancellation_rules"]
eq([bus_book.refund_for(1000, h_, rules)["refund"] for h_ in (2, 12, 30)], [0.0, 500.0, 900.0], "within 12h / 12-24h / >24h")
# a bus booked without its seat hold is refused (no seats, travellers or ticket)
x = c.post("/api/bookings", json={"item": {**bus}, "traveller": {"name": "Rohit Verma"}, "amount_rupees": bus["price"], "service": "bus"})
eq(x.status_code, 409, "bus without a seat hold refused")

# the seat hold runs out: the demo payment is refused and the seats are let go
h2 = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [P1]}).json()
import asyncio
async def expire():
    await server.db.bookings.update_one({"booking_id": h2["booking_id"]}, {"$set": {"bus.hold_until": "2000-01-01T00:00:00+00:00"}})
import anyio
anyio.run(expire)
x = c.post("/api/bookings/demo-confirm", json={"booking_id": h2["booking_id"]})
eq(x.status_code, 409, "expired hold -> no payment")
eq(c.get(f"/api/bookings/{h2['booking_id']}").json()["status"], "hold_expired", "booking marked expired")

# buses that already left today are not shown
import datetime as _dt
now_ist = _dt.datetime.utcnow() + _dt.timedelta(hours=5, minutes=30)
today = now_ist.date().isoformat()
BUS["departureTime"] = (now_ist - _dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:00")
BUS["arrivalTime"] = (now_ist + _dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:00")
bus_live._SEARCHES.clear()
r = c.post("/api/travel/search", json={"service": "buses", "origin": "Ernakulam", "destination": "Thrissur", "start_date": today, "end_date": today, "travellers": 1, "lang": "hinglish"}).json()
eq((r["results"], "nikal chuki" in (r["note"] or "")), ([], True), "departed buses hidden, told so")
# rules given as clock times (company dev API, 11 Dec): "Before 2026-12-11 13:00: 0% deducted"
from datetime import datetime as _D, timezone as _tz, timedelta as _td
dep = _D(2026, 12, 11, 13, 0, tzinfo=bus_book.IST)
legacy = [{"label": "Before 2026-12-11 13:00", "from_h": 2026.0, "to_h": None, "pct": 0.0, "charge": 0.0}]   # as saved before the fix
r = bus_book.hour_rules(legacy, dep)
eq((r[0]["from_h"], r[0]["to_h"]), (0.0, None), "a saved clock-time rule is read again from its label")
eq(bus_book.refund_for(142.07, 1.5, r)["refund"], 142.07, "before departure: 0% deducted, full refund")
pol = bus_live.policy_rules({"data": {"policies": [
    {"cancellationTime": "Before 2026-12-10 13:00", "cancellationCharges": 14, "deductionPercentage": "10%"},
    {"cancellationTime": "Between 2026-12-10 13:00 and 2026-12-11 01:00", "cancellationCharges": 71, "deductionPercentage": "50%"},
    {"cancellationTime": "After 2026-12-11 01:00", "cancellationCharges": 142, "deductionPercentage": "100%"}]}})
eq([x.get("kind") for x in pol], ["before", "between", "after"], "clock-time rules kept as times")
hr = bus_book.hour_rules(pol, dep)
eq([bus_book.refund_for(100, h, hr)["pct"] for h in (30, 18, 6)], [10.0, 50.0, 100.0], "30h / 18h / 6h before departure")
# ---- 12 Dec: one seat, one traveller; late payments; unknown refunds; the fare breakup
bus_live._DETAILS.clear()
server._RATE.clear()
bus_book._deps["current_user"] = fake_user       # the seat map asks who is looking (own holds stay choosable)
USER["user_id"] = "u1"
h3 = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [P1]})
eq(h3.status_code, 200, "u1 holds 1W")
h3 = h3.json()
eq(h3["fare_breakup"], {"base": 900.0, "gst": 45.0, "gst_pct": 5, "total": 945.0}, "fare breakup: base + 5% GST")
eq(next(x for x in c.post("/api/buses/live/detail", json=ref).json()["seats"] if x["name"] == "1W")["available"], True, "own hold: still choosable")
USER["user_id"] = "u2"
eq(next(x for x in c.post("/api/buses/live/detail", json=ref).json()["seats"] if x["name"] == "1W")["available"], False, "held by another: shown taken")
x = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [P1]})
eq((x.status_code, "just taken" in x.json().get("detail", "")), (409, True), "another traveller can't hold the same seat")
USER["user_id"] = "u1"
h4 = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [P1]}).json()
eq(c.get(f"/api/bookings/{h3['booking_id']}").json()["status"], "replaced", "choosing again replaces one's own older hold")

# paid after the hold (and the grace) ran out: no ticket, refund due
async def late():
    await server.db.bookings.update_one({"booking_id": h4["booking_id"]}, {"$set": {"bus.hold_until": "2000-01-01T00:00:00+00:00", "status": "confirmed"}})
    await bus_book.after_payment(h4["booking_id"])
anyio.run(late)
b4 = c.get(f"/api/bookings/{h4['booking_id']}").json()
eq((b4["status"], b4["bus"].get("ticket"), b4["bus"]["status"]), ("refund_due", None, "expired"), "late payment: no ticket, refund due")
USER["user_id"] = "u2"
eq(next(x for x in c.post("/api/buses/live/detail", json=ref).json()["seats"] if x["name"] == "1W")["available"], True, "seat free again after a late payment")
USER["user_id"] = "u1"

# operator rules not known: cancelling needs the visitor's yes to an unknown refund
h5 = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [P1]}).json()
c.post("/api/bookings/demo-confirm", json={"booking_id": h5["booking_id"]})
async def no_rules():
    await server.db.bookings.update_one({"booking_id": h5["booking_id"]}, {"$set": {"bus.rules": []}})
anyio.run(no_rules)
x = c.post(f"/api/buses/book/{h5['booking_id']}/cancel", json={"seats": ["1W"]})
eq(x.status_code, 409, "unknown refund: not cancelled without a yes")
x = c.post(f"/api/buses/book/{h5['booking_id']}/cancel", json={"seats": ["1W"], "accept_unknown_refund": True})
eq((x.status_code, x.json()["refund"]), (200, None), "unknown refund accepted: cancelled")
print("FAILS", fails)
