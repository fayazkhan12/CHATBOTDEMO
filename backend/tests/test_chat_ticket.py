"""The chat and a booked bus ticket: show it, cancel a seat only after the refund was said and the visitor said yes."""
import os, sys, asyncio
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import datetime as dt
from mongomock_motor import AsyncMongoMockClient
import server, chat_ticket as ct

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

eq(ct.ticket_request("meri bus ticket dikhao"), ("show", []), "show")
eq(ct.ticket_request("PNR batao"), ("show", []), "pnr")
eq(ct.ticket_request("mera boarding point ka number do"), ("show", []), "boarding info")
eq(ct.ticket_request("seat 2 cancel karo"), ("cancel", ["2"]), "cancel seat 2")
eq(ct.ticket_request("seat 1 aur 2 cancel kar do"), ("cancel", ["1", "2"]), "cancel two seats")
eq(ct.ticket_request("bus ticket cancel karni hai"), ("cancel", []), "cancel ticket")
eq(ct.ticket_request("pehli bus ki cancellation policy kya hai"), None, "a bus's policy is not my ticket")
eq(ct.ticket_request("kal chennai se bangalore bus"), None, "a search is not a ticket")
eq((ct.is_yes("haan kar do"), ct.is_yes("nahi"), ct.is_no("nahi rehne do")), (True, False, True), "yes / no")

server.db = AsyncMongoMockClient()["t"]
dep = (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=5, minutes=30) + dt.timedelta(days=3)).strftime("%Y-%m-%dT22:00:00")
BOOK = {"booking_id": "DWTEST1", "user_id": "u1", "service": "bus", "status": "confirmed_demo", "amount_rupees": 1890,
        "item": {"title": "Surya Connect", "origin": "Ernakulam", "destination": "Thrissur", "departure": dep},
        "bus": {"demo": True, "status": "ticketed", "transaction_id": "123456789", "tui": "t", "journey_date": dep[:10],
                "ticket": {"pnr": "DEMOAB12CD34", "status": "BO0"},
                "boarding": {"id": "b1", "name": "KSRTC Bus Stand", "time": "22:00", "landmark": "Vyttila", "contact": "9745300287"},
                "passengers": [{"seat": "1W", "fare": 945, "title": "Mr", "first_name": "Rohit", "last_name": "Verma", "age": 34, "status": "booked", "ticket_number": "6BHFYJTV", "pax_id": 1},
                               {"seat": "2W", "fare": 945, "title": "Mrs", "first_name": "Asha", "last_name": "Verma", "age": 31, "status": "booked", "ticket_number": "7CJGZKUW", "pax_id": 2}],
                "rules": [{"label": "Within 12 Hrs", "from_h": 0, "to_h": 12, "pct": 100, "charge": None},
                          {"label": "Between 12 to 24 Hrs", "from_h": 12, "to_h": 24, "pct": 50, "charge": None},
                          {"label": "Before 24 Hrs", "from_h": 24, "to_h": None, "pct": 10, "charge": None}]}}
asyncio.run(server.db.bookings.insert_one(dict(BOOK)))
USER = {"user_id": "u1"}
async def logged_in(request): return USER
async def logged_out(request): return None
server.optional_user = logged_in
say = lambda t, lang="hinglish": asyncio.run(server._ticket_text(None, t, lang))

r = say("meri bus ticket dikhao"); print("  ", r)
eq(("DEMOAB12CD34" in r, "KSRTC Bus Stand 22:00" in r, "9745300287" in r, "Demo booking" in r), (True, True, True, True), "ticket shown")
r = say("ticket cancel karo"); print("  ", r)
eq("Kaun si seat" in r, True, "two seats -> which one")
r = say("seat 2W"); print("  ", r)
eq(("₹850" in r, "10% kategi" in r, "Pakka cancel" in r), (True, True, True), "refund said before cancel")
r = say("haan"); print("  ", r)
eq("cancel ho gayi" in r, True, "cancelled after yes")
b = asyncio.run(server.db.bookings.find_one({"booking_id": "DWTEST1"}, {"_id": 0}))
eq([p["status"] for p in b["bus"]["passengers"]], ["booked", "cancelled"], "only seat 2W cancelled")
r = say("seat 1W cancel karo"); print("  ", r)
eq("Pakka cancel" in r, True, "asks again")
r = say("nahi rehne do"); print("  ", r)
eq(r, ct.line("kept", "hinglish"), "no -> kept")
eq(say("haan"), "", "a later yes does nothing")
r = say("seat 9 cancel karo")
eq("nahi hai" in r, True, "a seat not on the ticket")
eq(say("hello, Goa me hotel chahiye"), "", "not about a ticket")
server.optional_user = logged_out
eq(say("meri bus ticket dikhao"), ct.line("login", "hinglish"), "logged out -> log in")
import chat_bus as cb
res = {"service": "buses", "items": [{"n": 1, "title": "Hans Travels", "price": 1200, "extra": "22:30-06:30, 8h 00m", "meta": ["AC", "Sleeper"]},
                                     {"n": 2, "title": "VRL Travels", "price": 900, "extra": "21:15-03:15, 6h 00m", "meta": ["AC"]}]}
eq([x["title"] for x in cb.compare_request(res, "pehli aur dusri compare karo")], ["Hans Travels", "VRL Travels"], "compare by order")
eq([x["title"] for x in cb.compare_request(res, "Hans vs VRL")], ["Hans Travels", "VRL Travels"], "compare by name")
eq("₹300 sasti" in cb.compare_reply(*cb.compare_request(res, "dono me kaun si behtar"), "hinglish"), True, "compare says the difference")
eq(cb.compare_request(res, "pehli bus ki cancellation"), None, "not a comparison")
print("FAILS", fails)
