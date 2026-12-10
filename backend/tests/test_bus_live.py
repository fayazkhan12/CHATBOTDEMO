"""Live buses against a fake company bus API, in two answer shapes (the real one was not known when this was written)."""
import asyncio, os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import httpx
from fastapi.testclient import TestClient
import server, bus_live, chat_bus, chat_memory as cmem

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

TUI = "f4c6ba64-0c3b-425d-9b4d-cbdcb86adffc:1b7cb33a-77a3-44e9-a3e7-f95806e87e68:202612101553224022"
SHAPE = {"v": "A", "route": ""}
calls = {"search": 0, "results": 0}

def buses():
    if SHAPE["v"] == "A":       # camelCase, minutes after midnight, fares list
        return {"success": True, "data": {"tui": TUI, "status": "completed", "buses": [
            {"busServiceId": "2000005558080028889", "travelsName": "Shree Travels", "busType": "A/C Sleeper (2+1)",
             "departureTime": "1290", "arrivalTime": "1800", "fares": ["899.00", "1099.00"], "availableSeats": 23, "providerCode": "RB"},
            {"busServiceId": "2000005558120028889", "travelsName": "Jain Travels", "busType": "Non AC Seater",
             "departureTime": "1350", "arrivalTime": "1830", "fares": ["650"], "availableSeats": "12", "providerCode": "RB"}]}}
    return {"Result": {"TraceId": TUI, "BusResults": [   # PascalCase, ISO times, nested price
        {"ResultIndex": "77", "TravelName": "Hans Travels", "BusType": "Volvo AC Seater", "DepartureTime": f"{DAY}T22:15:00",
         "ArrivalTime": (dt.date.fromisoformat(DAY) + dt.timedelta(days=1)).isoformat() + "T05:45:00", "BusPrice": {"PublishedPrice": 1250.5}, "AvailableSeats": 30}]}}

def layout():
    return {"data": {"seats": [
        {"seatName": "1", "fare": 899, "available": True, "row": 0, "column": 0},
        {"seatName": "2", "fare": 899, "available": False, "row": 0, "column": 1},
        {"seatName": "U1", "fare": 1099, "available": "true", "isUpper": True, "ladiesSeat": True, "row": 0, "column": 0, "length": 2}],
        "boardingPoints": [{"buid": 18944739, "name": "Sindhi Camp", "time": "21:30"}, {"buid": 18944740, "name": "Narayan Singh Circle", "time": "21:50"}],
        "droppingPoints": [{"duid": 18944757, "name": "Kashmiri Gate", "time": "06:00"}]}}

def handler(r: httpx.Request):
    p = r.url.path
    if p.endswith("/bus/search"):
        calls["search"] += 1
        return httpx.Response(200, json={"success": True, "data": {"tui": TUI}} if SHAPE["v"] == "A" else buses())
    if p.endswith("/bus/search/results"):
        calls["results"] += 1
        return httpx.Response(200, json=buses())
    if p.endswith("/bus/seat-layout"): return httpx.Response(200, json=layout())
    if p.endswith("/bus/cancellation-policy"):
        return httpx.Response(200, json={"data": {"policies": [{"fromHours": 24, "toHours": 48, "percentageCharge": 10},
                                                               {"fromHours": 0, "toHours": 24, "percentageCharge": 50}]}})
    if p.endswith("/bus/amenities"): return httpx.Response(200, json={"data": {"amenities": [{"name": "Charging Point"}, {"name": "Blanket"}, "Water Bottle"]}})
    return httpx.Response(404)

Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
httpx.AsyncClient = Fake
bus_live.httpx.AsyncClient = Fake
server.httpx.AsyncClient = Fake
import datetime as dt
DAY = (dt.date.today() + dt.timedelta(days=10)).isoformat()

c = TestClient(server.app)
body = {"service": "buses", "origin": "Jaipur", "destination": "Delhi", "start_date": DAY, "end_date": DAY, "travellers": 2}
r = c.post("/api/travel/search", json=body).json()
eq(r["mode"], "LIVE", "live mode")
items = r["results"]
eq([i["title"] for i in items], ["Shree Travels", "Jain Travels"], "operators sorted by time")
a = items[0]
eq((a["departure"][11:16], a["arrival"][11:16], a["duration"]), ("21:30", "06:00", "8h 30m"), "minutes -> times, next day")
eq((a["fare_per_seat"], a["price"]), (899.0, 1798.0), "fare x 2 travellers")
eq(a["meta"][:3], ["AC", "Sleeper", "23 seats left"], "meta")
eq(a["id"].startswith("bl-") and a["tui"] == TUI and a["provider_code"] == "RB", True, "ids kept")
eq(bool(a.get("price_token")), True, "price token")
r2 = c.post("/api/travel/search", json=body).json()
eq(calls["search"], 1, "same route reuses tui")

# detail + quote
ref = {k: a[k] for k in ("tui", "bus_service_id", "journey_date", "provider_code")}
d = c.post("/api/buses/live/detail", json=ref).json()
eq([s["name"] for s in d["seats"] if s["available"]], ["1", "U1"], "free seats")
eq(d["has_upper"], True, "upper deck")
eq([p["id"] for p in d["boarding"]], ["18944739", "18944740"], "boarding ids (buid)")
eq(d["cancellation"], ["24 to 48 hours before departure: 10% charge", "0 to 24 hours before departure: 50% charge"], "policy")
eq(d["amenities"], ["Charging Point", "Blanket", "Water Bottle"], "amenities")
q = c.post("/api/buses/live/quote", json={**ref, "item_id": a["id"], "seats": ["1", "U1"], "boarding_id": "18944739", "dropping_id": "18944757"})
eq((q.status_code, q.json().get("total")), (200, 1998.0), "quote total from layout")
eq(server._price_from_token(q.json()["price_token"], a["id"]), 1998.0, "signed")
eq(c.post("/api/buses/live/quote", json={**ref, "item_id": a["id"], "seats": ["2"], "boarding_id": "18944739", "dropping_id": "18944757"}).status_code, 409, "booked seat refused")
eq(c.post("/api/buses/live/quote", json={**ref, "item_id": a["id"], "seats": ["1"], "boarding_id": "", "dropping_id": "18944757"}).status_code, 400, "boarding needed")
eq(c.post("/api/buses/live/quote", json={**ref, "item_id": "bl-wrong", "seats": ["1"], "boarding_id": "18944739", "dropping_id": "18944757"}).status_code, 400, "item mismatch")
eq(server._is_demo_item(a["id"]), True, "bus booking stays demo")

# chat questions
res = cmem.clean_results({"results": {"service": "buses", "items": items}})
eq(res["items"][0].get("tui"), TUI, "chat keeps tui")
eq(TUI in cmem.describe_results(res), False, "tui not shown to model")
q1 = chat_bus.bus_request(res, "pehli bus ki cancellation policy kya hai")
eq((q1[0]["bsid"], q1[1]), (a["bus_service_id"], "cancel"), "cancel q")
eq(chat_bus.bus_request(res, "dusri bus me kya kya milega")[1], "amenities", "amenities q")
eq(chat_bus.bus_request(res, "Jain travels me kitni seat khali hain")[0]["title"], "Jain Travels", "seats by name")
eq(chat_bus.bus_request(res, "pehli bus kahan se chalegi")[1], "points", "points q")
eq(chat_bus.bus_request(res, "kal jaipur se delhi bus"), None, "not a question")
txt = asyncio.run(server._bus_text(q1[0], "cancel", "hinglish")); print(txt)
eq("10% charge" in txt, True, "cancel reply")
print(asyncio.run(server._bus_text(chat_bus.bus_request(res, "pehli bus me kitni seat khali hain")[0], "seats", "hinglish")))
print(asyncio.run(server._bus_text(q1[0], "points", "en")))

# the other answer shape
SHAPE["v"] = "B"; bus_live._SEARCHES.clear()
r = c.post("/api/travel/search", json={**body, "destination": "Agra"}).json()
b = r["results"][0]
eq((r["mode"], b["title"], b["fare_per_seat"], b["departure"][11:16], b["duration"]), ("LIVE", "Hans Travels", 1250.5, "22:15", "7h 30m"), "shape B")
eq(bool(c.get("/api/buses/live/shape").json()["answers"].get("search")), True, "shape endpoint")

# the real company answers (captured from api-dev on 4 Dec 2026, Chennai -> Bangalore)
REAL_BUS = {"busServiceId": "2000005558220079254", "provider": "RB", "operatorName": "RB", "operatorId": 28497314,
            "busType": "scania AC Seater/Sleeper Luxury (1+1)", "from": "Chennai", "to": "Bangalore", "departureTime": f"{DAY}T13:00:00",
            "arrivalTime": (dt.date.fromisoformat(DAY) + dt.timedelta(days=1)).isoformat() + "T05:00:00", "durationMinutes": 960, "availableSeats": 20, "customerFare": 229, "refundable": False,
            "partialCancellation": True, "zeroCancellation": False, "pickups": [{"address": "Adyar", "time": "13:00"}],
            "dropoffs": [{"address": "asd", "time": "05:00"}]}
REAL_LAYOUT = {"success": True, "message": "Bus seat layout fetched successfully", "data": {"tui": TUI, "totalNoofRows": 0, "totalNoofColumns": 0,
    "seats": [{"seatName": "1", "seatType": "Lower seater", "isAvailable": True, "seatStatus": 0, "isLadies": 0, "malesSeat": False,
               "columnNo": 1, "rowNo": 0, "height": 1, "width": 1, "xValue": 0, "yValue": 1, "zValue": 0, "customerFare": 229},
              {"seatName": "6", "seatType": "Lower seater", "isAvailable": False, "seatStatus": 0, "isLadies": 1, "columnNo": 1, "rowNo": 1,
               "zValue": 0, "customerFare": 229},
              {"seatName": "21", "seatType": "Upper sleeper", "isAvailable": True, "seatStatus": 0, "isLadies": 0, "columnNo": 0, "rowNo": 0,
               "height": 1, "width": 2, "zValue": 1, "customerFare": 229}],
    "pickPoints": [{"name": "Adyar", "time": "2026-12-10T13:00:00", "landMark": "bjks", "address": "Adyar", "contactNumber": "234567890", "buid": "198723", "duid": None}],
    "dropPoints": [{"name": "7th Block", "time": "2026-12-11T05:00:00", "landMark": "fghj", "address": "7th Block", "contactNumber": "2345", "buid": None, "duid": "198726"}]}}
REAL_POLICY = {"success": True, "data": {"tui": TUI, "policies": [
    {"cancellationTime": "Within 12 Hrs", "cancellationCharges": 1045, "deductionPercentage": "100%"},
    {"cancellationTime": "Between 12 to 24 Hrs", "cancellationCharges": 522, "deductionPercentage": "50%"},
    {"cancellationTime": "Before 24 Hrs", "cancellationCharges": 104, "deductionPercentage": "10%"}]}}
REAL_AMEN = {"success": True, "data": {"tui": TUI, "amenities": [], "amenitiesProvided": False}}
calls2 = {"results": 0}
def real(r: httpx.Request):
    p = r.url.path
    if p.endswith("/bus/search"):
        return httpx.Response(200, json={"success": True, "message": "Bus search started", "data": {"tui": TUI, "completed": False, "buses": [], "notices": []}, "meta": None})
    if p.endswith("/bus/search/results"):
        calls2["results"] += 1
        if "Jaipur" in SHAPE["route"]:
            return httpx.Response(502, json={"success": False, "message": "AKBAR bus getexpresssearch failed", "error": {"statusCode": 502}})
        return httpx.Response(200, json={"success": True, "message": "Bus search completed", "data": {"tui": TUI, "completed": True, "buses": [REAL_BUS], "notices": []}})
    if p.endswith("/bus/seat-layout"): return httpx.Response(200, json=REAL_LAYOUT)
    if p.endswith("/bus/cancellation-policy"): return httpx.Response(200, json=REAL_POLICY)
    if p.endswith("/bus/amenities"): return httpx.Response(200, json=REAL_AMEN)
    if p.endswith("/bus/stations"):
        return httpx.Response(200, json={"success": True, "data": [{"name": n, "type": t, "alternateCity": None} for n, t in
                                         [("Chennai", "from"), ("Delhi", "from"), ("Bangalore", "to"), ("Chennai", "to"), ("Bengaluru", "popular"), ("Pune", "popular")]]})
    return httpx.Response(404)
class RealFake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(real); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = RealFake
bus_live._SEARCHES.clear(); bus_live._DETAILS.clear(); SHAPE["route"] = "Chennai"
r = c.post("/api/travel/search", json={**body, "origin": "Chennai", "destination": "Bangalore", "travellers": 1}).json()
x = r["results"][0]
eq((r["mode"], x["title"], x["fare_per_seat"], x["departure"][11:16], x["duration"], x["meta"][:2]),
   ("LIVE", "RB", 229.0, "13:00", "16h 00m", ["AC", "Seater/Sleeper"]), "real bus card")
ref = {k: x[k] for k in ("tui", "bus_service_id", "journey_date", "provider_code")}
d = c.post("/api/buses/live/detail", json=ref).json()
eq([(s["name"], s["available"], s["upper"], s.get("ladies")) for s in d["seats"]], [("1", True, False, False), ("6", False, False, True), ("21", True, True, False)], "real seats")
eq((d["boarding"][0]["id"], d["boarding"][0]["time"], d["dropping"][0]["id"]), ("198723", "13:00", "198726"), "real points (buid / duid)")
eq(d["cancellation"][0], "Within 12 Hrs: 100% deducted (₹1,045)", "real policy")
eq(d["amenities"], [], "no amenities")
q = c.post("/api/buses/live/quote", json={**ref, "item_id": x["id"], "seats": ["21"], "boarding_id": "198723", "dropping_id": "198726"}).json()
eq(q.get("total"), 229.0, "real quote")
SHAPE["route"] = "Jaipur"; calls2["results"] = 0
import time as _t; t0 = _t.time()
r = c.post("/api/travel/search", json={**body, "origin": "Delhi", "destination": "Jaipur", "lang": "hinglish"}).json()
print(r["note"])
eq((r["results"], calls2["results"] <= 2, "route abhi" in (r["note"] or ""), "kisi bhi date" in (r["note"] or "")), ([], True, True, True), "supplier 502 -> route not served, stops after 2 tries")
eq("Chennai → Bangalore" in r["note"] and "chal rahe" in r["note"], True, "suggests a route that really gave buses")
bus_live._WORKING.clear(); bus_live._STATIONS["until"] = 0
r = c.post("/api/travel/search", json={**body, "origin": "Delhi", "destination": "Jaipur", "lang": "hinglish", "start_date": DAY}).json()
print(r["note"])
eq(("partner ki list" in r["note"], "mil rahi" in r["note"]), (True, False), "no working route known -> cities, without a promise")

# the company server down -> sample buses, clearly marked
def down(r): return httpx.Response(503)
class Down(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(down); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = Down
r = c.post("/api/travel/search", json={**body, "destination": "Udaipur", "lang": "hinglish"}).json()
eq((r["mode"], r["results"][0]["id"][:3], "SAMPLE" in (r["note"] or "")), ("DEMO", "bu-", True), "fallback demo + note")
print("FAILS", fails)
