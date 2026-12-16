"""Real bus bookings through the company API (BUS_REAL_BOOKING=1): hold -> company Razorpay order -> verify -> ticket -> cancel.
Fake company API + mock Mongo; the visitor's company token is a fixed string."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ["BUS_REAL_BOOKING"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import datetime as dt, json
import httpx
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
import server, bus_live, bus_book, bus_company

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
    {"seatName": "2W", "seatType": "Lower seater", "isAvailable": True, "isLadies": 0, "columnNo": 1, "rowNo": 0, "zValue": 0, "customerFare": 945}],
    "pickPoints": [{"name": "KSRTC Bus Stand", "time": f"{DAY}T22:00:00", "buid": 18944739, "duid": 0}],
    "dropPoints": [{"name": "Thrissur Town", "time": f"{DAY}T23:30:00", "buid": 0, "duid": 18944757}]}}
POLICY = {"success": True, "data": {"policies": [{"cancellationTime": "Before 24 Hrs", "cancellationCharges": 94, "deductionPercentage": "10%"}]}}
TOKEN = "company-access-token"
calls = []
STATE = {"bookingId": "BUS-0001", "amount": 1990, "paymentStatus": "unpaid", "supplierStatus": "not_started", "supplierPnr": None,
         "bookingReferenceNo": None, "ticketNumber": None, "cancellationStatus": None, "cancellationId": None,
         "fareBreakdown": {"ticketFare": 1990, "gstAmount": 94.76, "couponDiscount": 0, "finalPayable": 1990}}

def ok(data): return httpx.Response(200, json={"success": True, "message": "ok", "data": data})
def handler(r):
    p = r.url.path
    if p.endswith("/bus/search"): return ok({"tui": TUI, "completed": False, "buses": []})
    if p.endswith("/bus/search/results"): return ok({"tui": TUI, "completed": True, "buses": [BUS]})
    if p.endswith("/bus/seat-layout"): return httpx.Response(200, json=LAYOUT)
    if p.endswith("/bus/cancellation-policy"): return httpx.Response(200, json=POLICY)
    if p.endswith("/bus/amenities"): return ok({"amenities": []})
    calls.append((r.method, p, r.headers.get("authorization"), json.loads(r.content or b"null")))
    if r.headers.get("authorization") != f"Bearer {TOKEN}": return httpx.Response(401, json={"success": False})
    if p.endswith("/bus/travel-itinerary"): return ok({**STATE, "transactionId": "987654321", "availableCoupons": []})
    if p.endswith("/payments/BUS-0001/order"):
        STATE["paymentStatus"] = "order_created"
        return ok({**STATE, "checkout": {"keyId": "rzp_test_company", "orderId": "order_C1", "amount": 199000, "currency": "INR"}})
    if p.endswith("/payments/BUS-0001/verify"):
        STATE.update(paymentStatus="captured", supplierStatus="confirmed", supplierPnr="OP123", bookingReferenceNo="BRN555", ticketNumber="T1")
        return ok(STATE)
    if p.endswith("/payments/BUS-0001/status"): return ok(STATE)
    if p.endswith("/bookings/BUS-0001"):
        return ok({**STATE, "passengers": [{"seatName": "1W", "ticketNumber": "T1"}, {"seatName": "2W", "ticketNumber": "T2"}]})
    if p.endswith("/payments/BUS-0001/cancel"):
        STATE.update(cancellationStatus="submitted", cancellationId="C77")
        return ok(STATE)
    return httpx.Response(404)
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = Fake
bus_company.httpx.AsyncClient = Fake

server.db = AsyncMongoMockClient()["t"]
USER = {"user_id": "u1", "email": "a@b.in", "name": "Asha Verma"}
async def fake_user(request=None): return USER
server.app.dependency_overrides[bus_book._user] = fake_user
server.app.dependency_overrides[server.current_user] = fake_user
server.app.dependency_overrides[server.optional_user] = fake_user
bus_book._deps["current_user"] = fake_user
server.razorpay_client = None
c = TestClient(server.app)

r = c.post("/api/travel/search", json={"service": "buses", "origin": "Ernakulam", "destination": "Thrissur", "start_date": DAY, "end_date": DAY, "travellers": 2}).json()
bus = r["results"][0]
eq(c.get(f"/api/travel/detail/{bus['id']}").json().get("journey_date"), DAY, "a search keeps its own cards: details by id at once")
c.post("/api/travel/cache", json=r["results"])
ref = {k: bus[k] for k in ("tui", "bus_service_id", "journey_date", "provider_code")}
d = c.post("/api/buses/live/detail", json=ref).json()
eq((d["booking"]["real"], d["booking"]["min_age"], "Master" in d["booking"]["titles"]), (True, 12, False), "seat page told: real, adults only")
base = {**ref, "item_id": bus["id"], "boarding_id": "18944739", "dropping_id": "18944757", "contact": {"email": "asha@example.com", "phone": "+91 98765 43210"}}
P1 = {"seat": "1W", "title": "Mr", "first_name": "Rohit", "last_name": "Verma", "age": 34}
P2 = {"seat": "2W", "title": "Miss", "first_name": "Asha", "last_name": "Verma", "age": 19}

# no DestinoWay login: no real booking
bus_company._deps["token"] = lambda user: _tok("")
async def _tok(v): return v
x = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [P1]})
eq((x.status_code, "log in" in x.json()["detail"]), (401, True), "no company login: asked to log in")
bus_company._deps["token"] = lambda user: _tok(TOKEN)
x = c.post("/api/buses/book/hold", json={**base, "seats": ["1W"], "passengers": [{**P1, "title": "Master", "age": 8}]})
eq(x.status_code, 422, "children: not online yet")

h = c.post("/api/buses/book/hold", json={**base, "seats": ["1W", "2W"], "passengers": [P1, P2]})
eq(h.status_code, 200, "real hold")
h = h.json()
eq((h["payment"], h["mode"], h["amount_rupees"], h["razorpay_order_id"]), ("company", "LIVE", 1990.0, None), "company price, no chatbot order")
sent = [c_ for c_ in calls if c_[1].endswith("/travel-itinerary")][-1][3]
eq((sent["seatNames"], sent["buid"], sent["duid"], [p["title"] for p in sent["passengers"]], sent["contact"]["phone"]),
   (["1W", "2W"], 18944739, 18944757, ["MR", "MS"], "9876543210"), "company itinerary body")
bid = h["booking_id"]
b = c.get(f"/api/bookings/{bid}").json()
eq((b["bus"]["company"]["booking_id"], b["bus"]["demo"], b["bus"]["fare_breakup"]["gst"]), ("BUS-0001", False, 94.76), "stored with company id")
eq(c.post("/api/bookings/demo-confirm", json={"booking_id": bid}).status_code, 409, "demo button refused for a real booking")
eq(c.post("/api/bookings", json={"item": b["item"], "traveller": {"name": "Rohit Verma", "email": "asha@example.com", "phone": "9876543210"},
                                  "amount_rupees": b["amount_rupees"], "service": "buses"}).status_code, 409, "no chatbot payment order for it")

o = c.post(f"/api/buses/book/{bid}/pay").json()
eq((o["key_id"], o["order_id"], o["amount_paise"]), ("rzp_test_company", "order_C1", 199000), "company Razorpay order")
v = c.post(f"/api/buses/book/{bid}/verify", json={"order_id": "order_C1", "payment_id": "pay_1", "signature": "a" * 64}).json()
eq((v["status"], v["bus_status"]), ("confirmed", "ticketed"), "paid + ticket")
b = c.get(f"/api/bookings/{bid}").json()
eq((b["bus"]["ticket"]["pnr"], b["bus"]["ticket"]["booking_reference"], b["bus"]["ticket"]["company_booking_id"]),
   ("OP123", "BRN555", "BUS-0001"), "PNR, booking reference and booking ID as the company admin has them")
eq(([p["ticket_number"] for p in b["bus"]["passengers"]], b["bus"]["ticket"]["demo"]), (["T1", "T2"], False), "real ticket numbers")

x = c.post(f"/api/buses/book/{bid}/cancel", json={"seats": ["1W"]})
eq(x.status_code, 409, "company: whole ticket only")
x = c.post(f"/api/buses/book/{bid}/cancel", json={"seats": ["1W", "2W"]}).json()
eq((x["status"], x["cancellation_id"], x["demo"]), ("cancelled", "C77", False), "cancelled at the company")
eq(c.get(f"/api/bookings/{bid}").json()["status"], "cancelled", "booking cancelled")
eq(all(a == f"Bearer {TOKEN}" for _, _, a, _ in calls if a), True, "every company call with the visitor's token")
print("FAILS", fails)
