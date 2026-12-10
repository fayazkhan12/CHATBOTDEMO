"""Bus filters: what the visitor says -> our keys -> the company's filter -> the buses shown, in the asked order."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import datetime as dt, json
import httpx
from fastapi.testclient import TestClient
import server, bus_live, bus_filters as bf

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

P = lambda t, ops=None: bf.parse(t, operators=ops, budget=server._budget_in_text)[0]
eq(P("AC sleeper bus dikhao"), {"bus_ac": True, "bus_berth": "sleeper"}, "AC sleeper")
eq(P("non ac wali chahiye"), {"bus_ac": False}, "non ac")
eq(P("semi sleeper chalega"), {"bus_berth": "seater"}, "semi sleeper = seater")
eq(P("raat 9 baje ke baad wali"), {"bus_dep_from": "21:00"}, "raat 9 ke baad")
eq(P("subah 10 baje se pehle"), {"bus_dep_to": "10:00"}, "subah 10 se pehle")
eq(P("raat wali bus"), {"bus_dep_from": "18:00", "bus_dep_to": "02:00"}, "raat")
eq(P("after 8 pm"), {"bus_dep_from": "20:00"}, "after 8 pm")
eq(P("1000 tak ki bus"), {"bus_fare_max": 1000}, "1000 tak")
eq(P("sabse sasti dikhao"), {"bus_order": "cheap"}, "cheapest")
eq(P("sabse jaldi pahunchne wali"), {"bus_order": "fast"}, "fastest")
eq(P("sabse pehle chalne wali"), {"bus_order": "early"}, "earliest")
eq(P("Hans travels ki bus"), {"bus_operator": "Hans"}, "operator by travels")
eq(P("VRL wali", ops=["VRL Travels", "SRS"]), {"bus_operator": "VRL Travels"}, "operator on screen")
eq(P("Vyttila se chadhna hai").get("bus_board"), "Vyttila", "boarding point")
eq(P("Domlur pe utarna hai").get("bus_drop"), "Domlur", "dropping point")
eq(P("free cancellation wali"), {"bus_free_cancel": True}, "free cancel")
eq(P("12 dec ko chennai se bangalore bus 2 log"), {}, "a plain search has no filters")
eq(bf.parse("filters hatao")[1], True, "clear")

eq(bf.to_company({"bus_ac": True, "bus_berth": "sleeper", "bus_dep_from": "21:00", "bus_fare_max": 1000}, []),
   {"busTypes": ["ac", "sleeper"], "departureSlots": ["after_6pm"], "maxPrice": 1000}, "company format")
eq(bf.to_company({"bus_dep_from": "18:00", "bus_dep_to": "02:00"}, [])["departureSlots"], ["before_6am", "after_6pm"], "raat across midnight")
eq(bf.to_company({"bus_operator": "travels"}, ["Hans Travels", "SRS", "VRL Travels"])["operators"], ["Hans Travels", "VRL Travels"], "operator names")
eq(bf.label({"bus_ac": True, "bus_berth": "sleeper", "bus_dep_from": "21:00", "bus_fare_max": 1000, "bus_order": "cheap"}, "hinglish"),
   "AC · sleeper · raat 9 ke baad · ₹1,000 per seat tak · sabse sasti pehle", "label")

# against a fake company API with its own filter (as checked live on 10 Dec)
DAY = (dt.date.today() + dt.timedelta(days=5)).isoformat()
TUI = "a1:b2:202612101553224022"
def bus(i, op, kind, dep, mins, fare, pickups):
    d = dt.datetime.fromisoformat(f"{DAY}T{dep}:00")
    return {"busServiceId": f"20000{i}", "provider": "RB", "operatorName": op, "busType": kind, "departureTime": d.isoformat(),
            "arrivalTime": (d + dt.timedelta(minutes=mins)).isoformat(), "durationMinutes": mins, "availableSeats": 20,
            "customerFare": fare, "refundable": False, "zeroCancellation": i == 3, "pickups": [{"address": p, "time": dep} for p in pickups]}
BUSES = [bus(1, "Hans Travels", "Volvo AC Sleeper (2+1)", "22:30", 480, 1200, ["Koyambedu", "Guindy"]),
         bus(2, "SRS Travels", "Non AC Seater (2+2)", "06:00", 420, 450, ["Koyambedu"]),
         bus(3, "VRL Travels", "AC Seater/Sleeper (2+1)", "21:15", 360, 900, ["Vadapalani"]),
         bus(4, "Hans Travels", "AC Semi Sleeper (2+2)", "14:00", 400, 700, ["Guindy"])]
sent = []
def company_filter(f):
    out = []
    for b in BUSES:
        k = b["busType"].lower(); h = int(b["departureTime"][11:13])
        ok = True
        for t in f.get("busTypes", []):
            ok &= {"ac": "non" not in k and "ac" in k, "non_ac": "non" in k, "sleeper": "sleeper" in k and "semi" not in k, "seater": "seater" in k or "semi" in k}[t]
        if f.get("departureSlots"):
            ok &= any({"before_6am": h < 6, "6am_to_noon": 6 <= h < 12, "noon_to_6pm": 12 <= h < 18, "after_6pm": h >= 18}[s] for s in f["departureSlots"])
        if f.get("maxPrice"): ok &= b["customerFare"] <= f["maxPrice"]
        if f.get("minPrice"): ok &= b["customerFare"] >= f["minPrice"]
        if f.get("operators"): ok &= b["operatorName"] in f["operators"]
        if f.get("boardingPoints"): ok &= any(f["boardingPoints"][0].lower() in p["address"].lower() for p in b["pickups"])
        if f.get("freeCancellation"): ok &= b["zeroCancellation"]
        if ok: out.append(b)
    return out
def handler(r):
    p = r.url.path
    if p.endswith("/bus/search"): return httpx.Response(200, json={"success": True, "data": {"tui": TUI, "completed": False, "buses": []}})
    if p.endswith("/bus/search/results"):
        body = json.loads(r.content or b"{}")
        if "filters" in body:
            sent.append(body["filters"])
            return httpx.Response(200, json={"success": True, "data": {"tui": TUI, "completed": True, "buses": company_filter(body["filters"])}})
        return httpx.Response(200, json={"success": True, "data": {"tui": TUI, "completed": True, "buses": BUSES}})
    return httpx.Response(404)
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = Fake
c = TestClient(server.app)
base = {"service": "buses", "origin": "Chennai", "destination": "Bangalore", "start_date": DAY, "end_date": DAY, "travellers": 1, "lang": "hinglish"}
S = lambda **f: c.post("/api/travel/search", json={**base, **f}).json()

r = S()
eq([x["title"] for x in r["results"]], ["SRS Travels", "Hans Travels", "VRL Travels", "Hans Travels"], "no filter: by departure")
eq((r["results"][0]["berth"], r["results"][1]["berth"], r["results"][2]["berth"], r["results"][3]["berth"]), ("seater", "semi", "both", "sleeper"), "berth kinds")
r = S(bus_ac=True, bus_berth="sleeper", bus_dep_from="21:00", bus_order="cheap")
eq([x["fare_per_seat"] for x in r["results"]], [900.0, 1200.0], "AC sleeper after 9 pm, cheapest first")
eq(sent[-1], {"busTypes": ["ac", "sleeper"], "departureSlots": ["after_6pm"]}, "sent to the company")
eq(r["filters"], "AC · sleeper · raat 9 ke baad · sabse sasti pehle", "label back")
r = S(bus_dep_from="22:00")
eq([x["title"] for x in r["results"]], ["Hans Travels"], "exact window applied after the company's slot")
r = S(bus_operator="hans", bus_order="fast")
eq([(x["title"], x["duration_min"]) for x in r["results"]], [("Hans Travels", 400), ("Hans Travels", 480)], "operator part + fastest")
r = S(bus_board="koyam")
eq(len(r["results"]), 2, "boarding point part")
r = S(bus_fare_max=100)
eq((len(r["results"]), "nahi mili" in (r["note"] or "")), (4, True), "nothing matches -> all buses + note")
# the company filter down -> the same answer from here
def broken(r):
    if json.loads(r.content or b"{}").get("filters"): return httpx.Response(500, json={"success": False})
    return handler(r)
class Broken(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(broken); super().__init__(*a, **k)
bus_live.httpx.AsyncClient = Broken
r = S(bus_ac=True, bus_berth="sleeper", bus_dep_from="21:00", bus_order="cheap")
eq([x["fare_per_seat"] for x in r["results"]], [900.0, 1200.0], "company filter down -> filtered here")
bus_live.httpx.AsyncClient = Fake

# the chat: filters in the message go into the bus search; a follow-up keeps the search and adds the filter
reply, block = server._apply_filters('Theek hai.\n<search>{"service":"buses","origin":"Chennai","destination":"Bangalore","start_date":"%s","end_date":"%s","travellers":1}</search>' % (DAY, DAY),
                                     {"service": "buses", "origin": "Chennai", "destination": "Bangalore", "start_date": DAY, "end_date": DAY, "travellers": 1},
                                     "kal chennai se bangalore AC sleeper raat wali")
eq((block.get("bus_ac"), block.get("bus_berth"), block.get("bus_dep_from")), (True, "sleeper", "18:00"), "chat message -> block")
trip = {"service": "buses", "origin": "Chennai", "destination": "Bangalore", "start_date": DAY, "end_date": DAY, "travellers": 1, "bus_ac": True}
res = {"service": "buses", "items": [{"n": 1, "title": "Hans Travels"}]}
f = server._filter_followup(trip, res, "sabse sasti dikhao")
eq((f[0].get("bus_ac"), f[0].get("bus_order"), f[1]), (True, "cheap", "bus_filters_on"), "follow-up keeps AC, adds cheapest")
eq(server._filter_followup(trip, res, "pehli bus ki cancellation kya hai?"), None, "a question is not a filter")
f = server._filter_followup(trip, res, "filters hatao")
eq(("bus_ac" in f[0], f[1]), (False, "bus_filters_off"), "clear")
import chat_memory as cmem
eq(cmem.clean_search({**trip, "bus_order": "cheap"}).get("bus_order"), "cheap", "trip memory keeps bus filters")
print("FAILS", fails)
