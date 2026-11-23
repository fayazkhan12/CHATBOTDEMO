import asyncio, json, os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example")
os.environ.setdefault("MONGO_URL", "mongodb://localhost:1"); os.environ.setdefault("DB_NAME", "t")
os.environ.setdefault("JWT_SECRET", "x"*40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import httpx, server, chat_rooms, chat_memory as cmem

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

# ---- guest rating parsing
F = lambda t: server._filters_in_text(t)[0]
eq(F("4+ rating wale hotel dikhao").get("min_review"), 4, "4+ rating")
eq(F("4.5 rated hotels").get("min_review"), 4.5, "4.5 rated")
eq(F("rating 4 se upar wale").get("min_review"), 4, "rating 4 se upar")
eq(F("top rated hotels dikhao").get("min_review"), 4, "top rated")
eq(F("achhe reviews wale hotel").get("min_review"), 4, "achhe reviews")
eq(F("4 star hotel"), {"stars": [4]}, "4 star is not review")
f = F("4 star 4+ rating wale"); eq((f.get("stars"), f.get("min_review")), ([4], 4), "both")
eq(F("rating 4 star wale").get("min_review"), None, "rating 4 star -> stars")
eq(F("2000 ka hotel").get("min_review"), None, "budget not rating")
eq(F("top rated").get("order"), None, "top rated no longer star order")
req = server.SearchRequest(service="hotels", destination="Jaipur", start_date="2026-12-10", end_date="2026-12-12", min_review=4)
eq(server._filter_params(req).get("minReviewRating"), 4, "param sent")
eq(cmem.filters_label({"min_review": 4}, "hinglish"), "4+ guest rating", "label")
eq(cmem.clean_filters({"min_review": "9"}), {}, "bad review dropped")
m = server._merge_filters({"service": "hotels"}, {"min_review": 4.5}, False)
eq(m.get("min_review"), 4.5, "merge keeps")

# ---- rooms request
res = cmem.clean_results({"results": {"service": "hotels", "items": [
    {"title": "Hotel Sunrise Palace", "price": 4000, "search_id": "S1", "hotel_id": "11", "nights": 2},
    {"title": "Ginger Jaipur", "price": 3000, "search_id": "S1", "hotel_id": "22", "nights": 2},
    {"title": "Zostel", "price": 900, "search_id": "S1", "hotel_id": "33", "nights": 2}]}})
eq(res["items"][0].get("hid"), "11", "ids kept")
eq("S1" in cmem.describe_results(res), False, "ids not shown to model")
R = lambda t: (chat_rooms.rooms_request(res, t) or {}).get("hid")
eq(R("pehle hotel ke rooms dikhao"), "11", "pehle")
eq(R("dusre wale me kaun se room hain"), "22", "dusre")
eq(R("Ginger ke rooms batao"), "22", "by name")
eq(R("last wale ke room options"), "33", "last")
eq(R("2 rooms chahiye"), None, "new search")
eq(R("mujhe goa me hotel chahiye"), None, "not rooms")
eq(R("rooms dikhao"), None, "which hotel unknown")
eq(R("teesre hotel ka room price kya hai?"), "33", "teesre price")
det = {"rooms": [
    {"name": "Deluxe Room", "price": {"total": 4200.5}, "breakfast_included": True, "refundable": True, "free_cancellation_until": "2026-12-08"},
    {"name": "Suite", "price": {"total": 9000}, "breakfast_included": False, "refundable": False, "rooms_left": 2}]}
txt = chat_rooms.rooms_reply(res["items"][0], det, "hinglish")
print(txt)
eq("₹4,200" in txt and "8 Dec tak free cancellation" in txt and "sirf 2 bache" in txt, True, "reply content")
eq("no room" in chat_rooms.rooms_reply(res["items"][0], {"rooms": []}, "en"), True, "none")

# ---- search cache with a fake company server
calls = {"start": 0, "get": 0}
def handler(r: httpx.Request):
    if r.url.path.endswith("/destination/search"):
        return httpx.Response(200, json={"success": True, "data": [{"id": "d1", "displayName": "Jaipur", "type": "city", "country": "IN",
                                         "coordinates": {"lat": 26.9, "long": 75.8}, "supplierData": {"supplierLocationId": "L1"}}]})
    if r.method == "POST" and r.url.path.endswith("/hotelSearch/search"):
        calls["start"] += 1
        return httpx.Response(200, json={"message": {"searchId": f"SID{calls['start']}"}})
    if r.method == "GET" and "/hotelSearch/search/" in r.url.path:
        calls["get"] += 1
        sid = r.url.path.rsplit("/", 1)[1]
        if sid == "GONE": return httpx.Response(404, json={})
        q = dict(r.url.params)
        items = [{"supplierHotelId": str(i), "name": f"H{i}", "price": {"totalPrice": 1000 * i}, "starRating": 3,
                  "userReview": {"rating": 3 + i * 0.3}} for i in range(1, 6)]
        if "minReviewRating" in q:
            items = [h for h in items if h["userReview"]["rating"] >= float(q["minReviewRating"])]
        return httpx.Response(200, json={"data": {"items": items, "status": "completed", "pagination": {"total": len(items)}}})
    return httpx.Response(404)
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k):
        k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
server.httpx.AsyncClient = Fake
real_sleep = asyncio.sleep
server.asyncio.sleep = lambda s: real_sleep(0)

async def main():
    base = dict(service="hotels", destination="Jaipur", start_date="2026-12-10", end_date="2026-12-12")
    a = await server._akbar_hotels(server.SearchRequest(**base))
    eq(len(a["items"]) > 0 and calls["start"], 1, "first search starts")
    b = await server._akbar_hotels(server.SearchRequest(**base, min_review=4))
    eq(calls["start"], 1, "filter reuses search")
    eq(all(c["rating"] >= 4 for c in b["items"]) and len(b["items"]) > 0, True, "review filter applied")
    eq(a["items"][0]["search_id"], b["items"][0]["search_id"], "same sid")
    c = await server._akbar_hotels(server.SearchRequest(**{**base, "end_date": "2026-12-13"}))
    eq(calls["start"], 2, "other dates start new")
    # two at once share one start
    await asyncio.gather(*(server._akbar_hotels(server.SearchRequest(**{**base, "travellers": 3})) for _ in range(3)))
    eq(calls["start"], 3, "concurrent same search starts once")
    # an expired cached search starts again
    for k in list(server._SEARCH_CACHE): server._SEARCH_CACHE[k] = ("GONE", server._SEARCH_CACHE[k][1])
    d = await server._akbar_hotels(server.SearchRequest(**base))
    eq((calls["start"], len(d["items"]) > 0), (4, True), "expired -> new search")
asyncio.run(main())
print("FAILS", fails)
