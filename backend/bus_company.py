"""Real bus bookings through the company's own API (destinoway-backend, /api/v1/bus), so a booking lands in the company's
database and shows in its admin.

On only when BUS_REAL_BOOKING=1 and the visitor has a DestinoWay login (chatbot OTP login or the website's token handoff):
the company endpoints need the customer's own access token (protectCustomer). Otherwise bus_book.py keeps its demo flow.

The company's flow (read from destinoway-backend develop, Dec 2026):
  POST /bus/travel-itinerary          {tui, busServiceId, seatNames, buid, duid, passengers[{title MR|MS|MRS, firstName, lastName,
                                       age >= 12}], contact{email, phone 10 digits}}  -> {bookingId, transactionId, amount, ...}
                                       the seats are held for 10 minutes from here; the company adds its markup and coupons
  POST /bus/payments/{id}/order       -> {checkout:{keyId, orderId, amount (paise), currency}}  (the company's Razorpay account)
  POST /bus/payments/{id}/verify      {orderId, paymentId, signature} -> state; the company then pays the supplier and gets the ticket
  POST /bus/payments/{id}/reconcile   -> state (a ticket that was still being issued)
  GET  /bus/bookings/{id}             -> passengers with their ticket numbers, PNR
  POST /bus/payments/{id}/cancel      {remarks} -> state; the whole booking only (no seat-by-seat cancellation)
state = {bookingId, amount, paymentStatus, supplierStatus, supplierPnr, ticketNumber, bookingReferenceNo, refundId,
         cancellationStatus, cancellationId, fareBreakdown{ticketFare, gstAmount, couponDiscount, finalPayable}}
"""
from __future__ import annotations

import logging
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

log = logging.getLogger("destinoway.buscompany")

TITLE = {"Mr": "MR", "Ms": "MS", "Miss": "MS", "Mrs": "MRS"}     # the company takes adults only: no "Master"
MIN_AGE = 12

_deps: Dict[str, Any] = {}


def setup(*, host: str, token: Callable) -> None:
    """host: the company API (AKBAR_API_HOST); token(user) -> the visitor's company access token ("" without a login)."""
    _deps.update(host=host.rstrip("/"), token=token)


def enabled() -> bool:
    return os.environ.get("BUS_REAL_BOOKING", "").strip() == "1" and bool(_deps.get("host"))


async def _call(method: str, path: str, token: str, body: Optional[Dict[str, Any]] = None) -> Tuple[int, Dict[str, Any], str]:
    url = f"{_deps['host']}/api/v1/bus{path}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=8.0)) as c:
            r = await c.request(method, url, json=body, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        log.warning("company bus %s %s failed: %s", method, path.split("/")[1] if "/" in path else path, type(exc).__name__)
        return 0, {}, ""
    try:
        payload = r.json()
    except ValueError:
        payload = {}
    data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else {}
    message = str(payload.get("message") or "") if isinstance(payload, dict) else ""
    return r.status_code, data, message[:300]


def _fail(status: int, message: str, what: str) -> None:
    if status == 401:
        raise HTTPException(status_code=401, detail="Your DestinoWay login has expired. Please log in again to book.")
    if status == 503:
        raise HTTPException(status_code=503, detail="Online bus booking is not switched on at DestinoWay yet. Please try later.")
    if status in (400, 404, 409) and message:
        raise HTTPException(status_code=409 if status != 404 else 404, detail=message)
    raise HTTPException(status_code=502, detail=f"DestinoWay could not {what} right now. Please try again.")


async def token_for(user: Dict[str, Any]) -> str:
    tok = await _deps["token"](user)
    if not tok:
        raise HTTPException(status_code=401, detail="Please log in with your DestinoWay account to book this bus.")
    return tok


def check_people(passengers: List[Dict[str, Any]]) -> None:
    for p in passengers:
        if p["title"] not in TITLE:
            raise HTTPException(status_code=422, detail=f"Seat {p['seat']}: online booking is for travellers aged {MIN_AGE} and above "
                                                        f"(Mr, Ms or Mrs) for now.")
        if p["age"] < MIN_AGE:
            raise HTTPException(status_code=422, detail=f"Seat {p['seat']}: online booking is for travellers aged {MIN_AGE} and above for now.")


async def hold(user: Dict[str, Any], *, tui: str, service_id: str, boarding_id: str, dropping_id: str,
               passengers: List[Dict[str, Any]], contact: Dict[str, str]) -> Dict[str, Any]:
    check_people(passengers)
    tok = await token_for(user)
    body = {
        "tui": tui, "busServiceId": service_id, "seatNames": [p["seat"] for p in passengers],
        "buid": int(boarding_id) if str(boarding_id).isdigit() else boarding_id,
        "duid": int(dropping_id) if str(dropping_id).isdigit() else dropping_id,
        "passengers": [{"title": TITLE[p["title"]], "firstName": p["first_name"], "lastName": p["last_name"], "age": int(p["age"])}
                       for p in passengers],
        "contact": {"email": contact["email"], "phone": contact["phone"]},
    }
    status, data, message = await _call("POST", "/travel-itinerary", tok, body)
    if status != 200 or not data.get("bookingId"):
        _fail(status, message, "hold these seats")
    return data


async def pay_order(user: Dict[str, Any], company_id: str) -> Dict[str, Any]:
    status, data, message = await _call("POST", f"/payments/{company_id}/order", await token_for(user))
    checkout = data.get("checkout") or {}
    if status != 200 or not checkout.get("orderId"):
        _fail(status, message, "start the payment")
    return data


async def verify(user: Dict[str, Any], company_id: str, order_id: str, payment_id: str, signature: str) -> Dict[str, Any]:
    status, data, message = await _call("POST", f"/payments/{company_id}/verify", await token_for(user),
                                        {"orderId": order_id, "paymentId": payment_id, "signature": signature})
    if status != 200:
        _fail(status, message, "confirm the payment")
    return data


async def refresh(user: Dict[str, Any], company_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The newest state, asking the company to look the ticket up again when it was still being issued; and the booking detail."""
    tok = await token_for(user)
    status, state, message = await _call("GET", f"/payments/{company_id}/status", tok)
    if status != 200:
        _fail(status, message, "check this booking")
    if state.get("paymentStatus") == "captured" and state.get("supplierStatus") in ("pending_confirmation", "unknown"):
        s2, st2, _ = await _call("POST", f"/payments/{company_id}/reconcile", tok)
        if s2 == 200 and st2:
            state = st2
    s3, detail, _ = await _call("GET", f"/bookings/{company_id}", tok)
    return state, (detail if s3 == 200 else {})


async def cancel(user: Dict[str, Any], company_id: str, remarks: str = "") -> Dict[str, Any]:
    status, data, message = await _call("POST", f"/payments/{company_id}/cancel", await token_for(user), {"remarks": remarks[:500]})
    if status != 200:
        _fail(status, message, "cancel this ticket")
    return data


def apply_state(booking: Dict[str, Any], state: Dict[str, Any], detail: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The company's state -> the chatbot booking's fields ($set). The ticket shows only once the company has it."""
    bus = booking.get("bus") or {}
    pay, supplier = state.get("paymentStatus"), state.get("supplierStatus")
    cancel_status = state.get("cancellationStatus")
    changes: Dict[str, Any] = {"bus.company.state": {k: state.get(k) for k in (
        "bookingId", "paymentStatus", "supplierStatus", "supplierBookStatus", "supplierPnr", "ticketNumber", "bookingReferenceNo",
        "refundId", "cancellationStatus", "cancellationId")}}
    if state.get("amount"):
        changes["amount_rupees"] = state["amount"]
    if cancel_status in ("submitted", "processing", "unknown"):
        people = [{**p, "status": "cancelled"} for p in bus.get("passengers") or []]
        changes.update({"status": "cancelled", "bus.status": "cancelled", "bus.passengers": people})
        return changes
    if pay == "captured" and supplier == "confirmed":
        tickets = {str(p.get("seatName")): p.get("ticketNumber") for p in (detail or {}).get("passengers") or []}
        people = [{**p, "ticket_number": tickets.get(p["seat"]) or p.get("ticket_number") or state.get("ticketNumber")}
                  for p in bus.get("passengers") or []]
        changes.update({
            "status": "confirmed", "bus.status": "ticketed", "bus.passengers": people,
            # the same three numbers the company admin shows, under the company's own names:
            #   bookingId = DestinoWay's booking ID, supplierPnr = the PNR, bookingReferenceNo = the operator's booking reference
            "bus.ticket": {"pnr": state.get("supplierPnr") or "", "booking_reference": state.get("bookingReferenceNo") or "",
                           "company_booking_id": state.get("bookingId") or (bus.get("company") or {}).get("booking_id") or "",
                           "status": state.get("supplierBookStatus") or "", "status_text": "Booked", "demo": False},
        })
    elif pay == "captured" and supplier in ("processing", "pending_confirmation", "unknown"):
        changes.update({"status": "paid", "bus.status": "ticket_pending"})
    elif pay in ("refund_pending", "refunded") or supplier == "failed":
        changes.update({"status": "refund_due", "bus.status": "failed",
                        "bus.refund_note": "The operator could not issue this ticket, so DestinoWay is refunding the full amount."})
    return changes
