"""A booked bus ticket, from the chat: "meri bus ticket dikhao", "PNR batao", "boarding point ka number do", "seat 2 cancel karo".
Pure functions (tests/test_chat_ticket.py); server.py looks the bookings up (bus_book.user_bus_bookings) and cancels
(bus_book.cancel_booking_seats) only after the visitor said yes to the refund it was told.

  ticket_request(text)              -> ("show" | "cancel", [seat names]) | None
  is_yes(text) / is_no(text)        -> the answer to "pakka cancel karun?"
  ticket_reply(booking, lang)       -> the ticket in a few lines
  cancel_question(booking, quote, lang) / cancel_done(result, lang) / line(key, lang)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_TICKET = re.compile(r"\bticket|\btikat|\bpnr\b|meri\s*(?:bus\s*)?booking|my\s*(?:bus\s*)?booking|booking\s*(?:details|dikha|batao|status)|"
                     r"टिकट|बुकिंग", re.I)
_BUSISH = re.compile(r"\bbus|\bseat|\bboarding|\bpnr\b|\bticket|टिकट|बस", re.I)
_SHOW = re.compile(r"dikha|dikhao|show|batao|bata\s*do|kya\s*hai|kahan|kaha|details?|status|number|kab|which|what|where|दिखा|बता|\?", re.I)
_CANCEL = re.compile(r"cancel|radd|रद्द|कैंसिल", re.I)
_POINT_INFO = re.compile(r"boarding\s*point|kahan\s*se\s*(?:chadh|pakad|milegi)|bus\s*kahan\s*milegi|driver|conductor|contact\s*number|phone\s*number", re.I)
_YES = re.compile(r"^\s*(?:haan|han|ha|yes|yeah|yep|ok|okay|theek\s*hai|thik\s*hai|kar\s*do|kardo|karo|confirm|pakka|sure|ji|ji\s*haan|हाँ|हां|जी)\b", re.I)
_NO = re.compile(r"^\s*(?:nahi|nahin|na|no|mat|ruko|rehne\s*do|cancel\s*mat|नहीं|मत)\b", re.I)


def ticket_request(text: str) -> Optional[Tuple[str, List[str]]]:
    t = str(text or "")
    seats = [m.group(1) for m in re.finditer(r"\bseat\s*(?:no\.?|number)?\s*([A-Za-z]{0,2}\d{1,2}[A-Za-z]?)\b", t, re.I)]
    seats += [m.group(1) for m in re.finditer(r"\b(?:aur|and|,)\s*([A-Za-z]{0,2}\d{1,2}[A-Za-z]?)\b", t, re.I) if seats]
    if _CANCEL.search(t) and (_TICKET.search(t) or seats or re.search(r"\bbus\b|बस", t, re.I)) and not re.search(r"policy|rules|niyam|kitna\s*kat|charges?\b", t, re.I):
        return "cancel", list(dict.fromkeys(seats))
    if (_TICKET.search(t) and _SHOW.search(t)) or (_POINT_INFO.search(t) and re.search(r"\bmeri\b|\bmera\b|\bmy\b|booked|book\s*ki", t, re.I)):
        return "show", []
    return None


def is_yes(text: str) -> bool:
    return bool(_YES.search(str(text or ""))) and not _NO.search(str(text or ""))


def is_no(text: str) -> bool:
    return bool(_NO.search(str(text or "")))


def _money(v: Any) -> str:
    try:
        return f"₹{round(float(v)):,}"
    except (TypeError, ValueError):
        return ""


_L = {
    "login": {"en": "Please log in first, then I can show your bus tickets.", "hinglish": "Pehle login karo, phir main aapki bus ticket dikha dungi.",
              "hi": "पहले लॉग इन कीजिए, फिर मैं आपकी बस टिकट दिखा दूँगा।"},
    "none": {"en": "I don't see a booked bus ticket on your account yet.", "hinglish": "Aapke account pe abhi koi booked bus ticket nahi dikh rahi.",
             "hi": "आपके अकाउंट पर अभी कोई बुक की हुई बस टिकट नहीं दिख रही।"},
    "ticket": {"en": "{bus}, {route}, {when}. PNR {pnr}. {seats}.", "hinglish": "{bus}, {route}, {when}. PNR {pnr}. {seats}.",
               "hi": "{bus}, {route}, {when}। PNR {pnr}। {seats}।"},
    "board": {"en": "Board at {name}{time}{landmark}{phone}.", "hinglish": "Boarding: {name}{time}{landmark}{phone}.",
              "hi": "चढ़ने की जगह: {name}{time}{landmark}{phone}।"},
    "demo": {"en": "(Demo booking: no real ticket was issued.)", "hinglish": "(Demo booking hai: asli ticket nahi bani.)",
             "hi": "(डेमो बुकिंग है: असली टिकट नहीं बनी।)"},
    "more": {"en": "You have {n} more bus bookings on the My bookings page.", "hinglish": "My bookings page pe {n} aur bus bookings hain.",
             "hi": "My bookings पेज पर {n} और बस बुकिंग हैं।"},
    "ask": {"en": "Cancelling {what} gives a refund of {refund} ({rule}). Shall I cancel? Say yes or no.",
            "hinglish": "{what} cancel karne pe {refund} wapas milenge ({rule}). Pakka cancel karun? Haan ya nahi bolo.",
            "hi": "{what} रद्द करने पर {refund} वापस मिलेंगे ({rule})। पक्का रद्द करूँ? हाँ या नहीं बोलिए।"},
    "ask_unknown": {"en": "The operator's refund rules are not known, so I can't say the refund. Shall I still cancel {what}? Say yes or no.",
                    "hinglish": "Operator ke refund rules nahi pata, isliye refund nahi bata sakti. Phir bhi {what} cancel karun? Haan ya nahi bolo.",
                    "hi": "ऑपरेटर के रिफंड नियम नहीं पता, इसलिए रिफंड नहीं बता सकता। फिर भी {what} रद्द करूँ? हाँ या नहीं बोलिए।"},
    "which_seat": {"en": "Which seats should I cancel: {seats}? Or say all.", "hinglish": "Kaun si seat cancel karun: {seats}? Ya bolo saari.",
                   "hi": "कौन सी सीट रद्द करूँ: {seats}? या बोलिए सारी।"},
    "bad_seat": {"en": "Seat {seat} isn't on this ticket. Booked seats: {seats}.", "hinglish": "Seat {seat} is ticket pe nahi hai. Booked seats: {seats}.",
                 "hi": "सीट {seat} इस टिकट पर नहीं है। बुक सीटें: {seats}।"},
    "done": {"en": "Cancelled {what}. Cancellation no. {cid}, refund {refund}.", "hinglish": "{what} cancel ho gayi. Cancellation no. {cid}, refund {refund}.",
             "hi": "{what} रद्द हो गई। रद्दीकरण नंबर {cid}, रिफंड {refund}।"},
    "kept": {"en": "Okay, your ticket stays as it is.", "hinglish": "Theek hai, ticket waisi hi rahegi.", "hi": "ठीक है, टिकट वैसी ही रहेगी।"},
    "cant": {"en": "This ticket can't be cancelled here: {why}", "hinglish": "Ye ticket yahan cancel nahi ho sakti: {why}", "hi": "यह टिकट यहाँ रद्द नहीं हो सकती: {why}"},
}


def line(key: str, lang: str) -> str:
    return _L[key].get(lang) or _L[key]["en"]


def _when(booking: Dict[str, Any]) -> str:
    dep = str((booking.get("item") or {}).get("departure") or "")
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})", dep)
    if not m:
        return str((booking.get("bus") or {}).get("journey_date") or "")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{int(m.group(3))} {months[int(m.group(2)) - 1]} {m.group(4)}:{m.group(5)}"


def _seat_word(people: List[Dict[str, Any]]) -> str:
    return ", ".join(f"seat {p['seat']} {p['first_name']}" + (" (cancelled)" if p.get("status") == "cancelled" else "") for p in people)


def ticket_reply(booking: Dict[str, Any], lang: str = "en", more: int = 0) -> str:
    lang = lang if lang in ("en", "hinglish", "hi") else "en"
    item, bus = booking.get("item") or {}, booking.get("bus") or {}
    people = bus.get("passengers") or []
    out = [line("ticket", lang).format(
        bus=item.get("title") or "Bus", route=f"{item.get('origin', '')} → {item.get('destination', '')}".strip(" →"),
        when=_when(booking), pnr=(bus.get("ticket") or {}).get("pnr", "-"),
        seats=_seat_word(people) + (f", ticket {', '.join(p['ticket_number'] for p in people if p.get('ticket_number'))}" if people else ""))]
    b = bus.get("boarding") or {}
    if b.get("name"):
        out.append(line("board", lang).format(name=b["name"], time=f" {b['time']}" if b.get("time") else "",
                                              landmark=f", {b['landmark']}" if b.get("landmark") else "",
                                              phone=f", phone {b['contact']}" if b.get("contact") else ""))
    if bus.get("demo"):
        out.append(line("demo", lang))
    if more:
        out.append(line("more", lang).format(n=more))
    return " ".join(out)


def _what(rows: List[Dict[str, Any]], lang: str) -> str:
    names = " and ".join(f"seat {r['seat']} ({r['name'].split()[0]})" for r in rows)
    return names if lang == "en" else names.replace(" and ", " aur ")


def cancel_question(quote: Dict[str, Any], lang: str = "en") -> str:
    lang = lang if lang in ("en", "hinglish", "hi") else "en"
    rows = quote.get("seats") or []
    what = _what(rows, lang)
    if quote.get("refund") is None:
        return line("ask_unknown", lang).format(what=what)
    rules = sorted({f"{int(r['pct']) if r.get('pct') == int(r.get('pct') or 0) else r.get('pct')}% kategi" if lang != "en" else
                    f"{int(r['pct']) if r.get('pct') == int(r.get('pct') or 0) else r.get('pct')}% is deducted" for r in rows})
    return line("ask", lang).format(what=what, refund=_money(quote["refund"]), rule=", ".join(rules))


def cancel_done(result: Dict[str, Any], rows: List[Dict[str, Any]], lang: str = "en") -> str:
    lang = lang if lang in ("en", "hinglish", "hi") else "en"
    out = line("done", lang).format(what=_what(rows, lang), cid=result.get("cancellation_id", "-"),
                                    refund=_money(result["refund"]) if result.get("refund") is not None else "-")
    return out + (" " + line("demo", lang) if result.get("demo") else "")
