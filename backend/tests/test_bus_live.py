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
SHAPE = {"v": "A"}
calls = {"search": 0, "results": 0}

def buses():
    if SHAPE["v"] == "A":       # camelCase, minutes after midnight, fares list
        return {"success": True, "data": {"tui": TUI, "status": "completed", "buses": [
            {"busServiceId": "2000005558080028889", "travelsName": "Shree Travels", "busType": "A/C Sleeper (2+1)",
             "departureTime": "1290", "arrivalTime": "1800", "fares": ["899.00", "1099.00"], "availableSeats": 23, "providerCode": "RB"},
            {"busServiceId": "2000005558120028889", "travelsName": "Jain Travels", "busType": "Non AC Seater",
             "departureTime": "1350", "arrivalTime": "1830", "fares": ["650"], "availableSeats": "12", "providerCode": "RB"}]}}
    return {"Result": {"TraceId": TUI, "BusResults": [   # PascalCase, ISO times, nested price
        {"ResultIndex": "77", "TravelName": "Hans Travels", "BusType": "Volvo AC Seater", "DepartureTime": "2026-12-10T22:15:00",
         "ArrivalTime": "2026-12-11T05:45:00", "BusPrice": {"PublishedPrice": 1250.5}, "AvailableSeats": 30}]}}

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

# the company server down -> sample buses, clearly marked
def down(r): return httpx.Response(503)
class Down(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(down); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = Down
r = c.post("/api/travel/search", json={**body, "destination": "Udaipur", "lang": "hinglish"}).json()
eq((r["mode"], r["results"][0]["id"][:3], "SAMPLE" in (r["note"] or "")), ("DEMO", "bu-", True), "fallback demo + note")
print("FAILS", fails)
