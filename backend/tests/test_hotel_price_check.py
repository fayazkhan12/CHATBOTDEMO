"""python tests/test_hotel_price_check.py : the company's price check now answers with a draft itinerary; the price comes
from /hotelDetails/itinerary/{id}/pricing."""
import os, sys
os.environ.setdefault("AKBAR_API_HOST", "https://api-dev.example"); os.environ.setdefault("MONGO_URL", "mongodb://localhost:1")
os.environ.setdefault("DB_NAME", "t"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import httpx
from fastapi.testclient import TestClient
import server, hotel_live

fails = 0
def eq(a, b, m):
    global fails
    if a != b: fails += 1; print("FAIL", m, repr(a), "!=", repr(b))
    else: print("ok", m)

seen = []
NEW = True
def handler(r):
    seen.append((r.method, r.url.path, r.headers.get("authorization")))
    if r.url.path.endswith("/price-check"):
        if NEW:
            return httpx.Response(200, json={"success": True, "data": {"itineraryId": "6650aa11bb22cc33dd44ee55", "pricing": {"rooms": [{"roomCount": 1}]}}})
        return httpx.Response(200, json={"success": True, "data": {"totalPayable": 900, "currency": "INR", "pricing": {"rooms": []}}})
    if r.url.path.endswith("/itinerary/6650aa11bb22cc33dd44ee55/pricing"):
        return httpx.Response(200, json={"success": True, "data": {"totalPayable": 929.75, "currency": "INR", "couponDiscount": 0,
            "pricing": {"rooms": [{"customerPrice": {"basePrice": 885.48, "platform&servicetax": 44.27}}]}, "availableCoupons": []}})
    return httpx.Response(404)
Real = httpx.AsyncClient
class Fake(Real):
    def __init__(self, *a, **k): k["transport"] = httpx.MockTransport(handler); super().__init__(*a, **k)
hotel_live.httpx.AsyncClient = Fake
async def tok(request, fresh=False): return "company-token"
hotel_live._TOKEN_SRC = tok
c = TestClient(server.app)
body = {"search_id": "2c9c7848-c38d-4ab6-b6d6-741c139c5273", "hotel_id": "54007877", "recommendation_id": "0a682555-e166-4ead-8514-947752a27fc2"}
d = c.post("/api/hotels/price-check", json=body).json()
eq((d["available"], d["price"]["total"], d["price"]["base"], d["price"]["service_tax"], d["price"]["itinerary_id"]),
   (True, 929.75, 885.48, 44.27, "6650aa11bb22cc33dd44ee55"), "new answer: price from the itinerary pricing")
eq(seen[-1], ("GET", "/api/v1/hotelDetails/itinerary/6650aa11bb22cc33dd44ee55/pricing", "Bearer company-token"), "with the customer's login")
NEW = False; hotel_live._PC_CACHE.clear()
d = c.post("/api/hotels/price-check", json={**body, "recommendation_id": "b97180aa-ad6a-42e6-93c6-b3c692326547"}).json()
eq((d["available"], d["price"]["total"]), (True, 900.0), "old answer still read")
print("FAILS", fails)
