import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { CheckCircle2, Clock3, Download, Copy, Car, Share2, Repeat } from "lucide-react";
import { toast } from "sonner";
import { http } from "../lib/api";
import { money, tripLine, busFareBreakup } from "../lib/format";
import { noteSelection, selectionFromItem, sendMessage } from "../lib/chatstore";
import { rideUrl } from "../lib/rides";

const MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
const LABEL = { color: "var(--muted)", fontSize: 11, textTransform: "uppercase", letterSpacing: "0.1em" };

// a bus ticket: passengers with seat + ticket number, boarding / dropping, and cancelling seats with the refund shown first
function BusTicket({ booking, onChanged }) {
  const bus = booking.bus || {};
  const ticket = bus.ticket;
  const people = bus.passengers || [];
  const [pick, setPick] = useState([]);
  const [quote, setQuote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [acceptUnknown, setAcceptUnknown] = useState(false);
  const active = people.filter((p) => p.status !== "cancelled");
  const canCancel = !!ticket && ["confirmed", "paid", "confirmed_demo"].includes(booking.status) && active.length > 0;
  const real = !!bus.company;                     // booked through DestinoWay's own API: a real ticket, cancelled whole
  const pending = real && bus.status === "ticket_pending";

  // a real ticket saved before the company's three numbers were kept: fetch them once from the company
  useEffect(() => {
    if (real && ticket && !ticket.company_booking_id && ["confirmed", "paid"].includes(booking.status)) {
      http.post(`/buses/book/${booking.booking_id}/refresh`).then(() => onChanged()).catch(() => {});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [booking.booking_id]);

  const checkAgain = async () => {
    setBusy(true);
    try {
      const { data } = await http.post(`/buses/book/${booking.booking_id}/refresh`);
      if (data.status === "confirmed") toast.success("Your ticket is ready.");
      else toast.info("The ticket is still being issued. Please check again in a minute.");
      onChanged();
    } catch (e) {
      const d = e && e.response && e.response.data && e.response.data.detail;
      toast.error(typeof d === "string" ? d : "Could not check right now.");
    } finally { setBusy(false); }
  };

  const askQuote = async () => {
    setBusy(true);
    try {
      const { data } = await http.get(`/buses/book/${booking.booking_id}/cancel-quote`);
      setQuote(data);
      setPick(data.seats.map((x) => x.seat));
    } catch (e) {
      const d = e && e.response && e.response.data && e.response.data.detail;
      toast.error(typeof d === "string" ? d : "Could not check the cancellation right now.");
    } finally { setBusy(false); }
  };
  const doCancel = async () => {
    if (!pick.length) { toast.info("Choose the seats to cancel."); return; }
    setBusy(true);
    try {
      const { data } = await http.post(`/buses/book/${booking.booking_id}/cancel`, { seats: pick, accept_unknown_refund: refund == null && acceptUnknown });
      toast.success(real
        ? (data.refund != null ? `Cancelled. Refund of about ${money(data.refund)} goes back to your payment method.` : "Cancelled. The operator's refund goes back to your payment method.")
        : (data.refund != null ? `Cancelled. Refund ${money(data.refund)} (demo: no real money moves).` : "Cancelled (demo)."));
      setQuote(null); setPick([]); setAcceptUnknown(false);
      onChanged();
    } catch (e) {
      const d = e && e.response && e.response.data && e.response.data.detail;
      toast.error(typeof d === "string" ? d : "Could not cancel right now.");
    } finally { setBusy(false); }
  };
  const chosen = quote ? quote.seats.filter((x) => pick.includes(x.seat)) : [];
  const refund = chosen.every((x) => x.refund != null) ? chosen.reduce((a, x) => a + x.refund, 0) : null;
  const fares = busFareBreakup(booking);

  return (
    <div className="bus-ticket" data-testid="bus-ticket">
      <h3>{ticket ? "Bus ticket" : "Seats held"}{ticket && ticket.pnr ? <> · PNR <code style={{fontFamily:MONO}}>{ticket.pnr}</code></> : null}</h3>
      {ticket && (ticket.company_booking_id || ticket.booking_reference) ? (
        <dl className="bus-ticket-ids" data-testid="ticket-ids">
          {ticket.company_booking_id ? <><dt>DestinoWay booking ID</dt><dd><code style={{fontFamily:MONO}}>{ticket.company_booking_id}</code></dd></> : null}
          {ticket.pnr ? <><dt>PNR</dt><dd><code style={{fontFamily:MONO}}>{ticket.pnr}</code></dd></> : null}
          {ticket.booking_reference ? <><dt>Booking reference</dt><dd><code style={{fontFamily:MONO}}>{ticket.booking_reference}</code></dd></> : null}
        </dl>
      ) : null}
      {pending ? (
        <div className="dl-note" role="status" data-testid="ticket-pending">
          Payment received. The operator is issuing your ticket; this usually takes a minute.
          <button className="btn-ghost no-print" onClick={checkAgain} disabled={busy} style={{marginLeft:8}} data-testid="ticket-check-again">Check again</button>
        </div>
      ) : null}
      {!ticket && bus.hold_until && booking.status === "pending_payment" ? <p style={{color:'var(--muted)',fontSize:13}}>Your seats are held until {new Date(bus.hold_until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}. Complete the payment to get the ticket.</p> : null}
      <table>
        <thead><tr><th>Seat</th><th>Traveller</th><th>Ticket no.</th><th>Fare</th></tr></thead>
        <tbody>
          {people.map((p) => (
            <tr key={p.seat} className={p.status === "cancelled" ? "is-cancelled" : ""} data-testid={`ticket-seat-${p.seat}`}>
              <td>{p.seat}</td><td>{p.title} {p.first_name} {p.last_name}, {p.age}</td>
              <td style={{fontFamily:MONO}}>{p.ticket_number || "-"}</td><td>{money(p.fare)}{p.status === "cancelled" ? " · cancelled" : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="bus-ticket-points">
        {bus.boarding && bus.boarding.name ? <div><small>Boarding</small><strong>{bus.boarding.time ? `${bus.boarding.time} · ` : ""}{bus.boarding.name}</strong>{bus.boarding.landmark ? <small>{bus.boarding.landmark}</small> : null}{bus.boarding.contact ? <small>Call {bus.boarding.contact}</small> : null}</div> : null}
        {bus.dropping && bus.dropping.name ? <div><small>Dropping</small><strong>{bus.dropping.time ? `${bus.dropping.time} · ` : ""}{bus.dropping.name}</strong>{bus.dropping.landmark ? <small>{bus.dropping.landmark}</small> : null}</div> : null}
      </div>
      {fares ? (
        <div style={{fontSize:13,margin:'8px 0'}} data-testid="ticket-fare">
          Base fare {money(fares.base)} + {fares.gst_pct ? `GST (${fares.gst_pct}%)` : "GST"} {money(fares.gst)}{fares.coupon ? ` − coupon ${money(fares.coupon)}` : ""} = <strong>{money(fares.total)}</strong>
        </div>
      ) : null}
      {bus.refund_note ? <div className="dl-note" role="note" data-testid="ticket-refund-note">{bus.refund_note}</div> : null}
      {(bus.cancellation || []).length ? (
        <div style={{fontSize:12,color:'var(--muted)'}}>Cancellation: {bus.cancellation.join(" · ")}</div>
      ) : null}
      {(bus.cancellations || []).map((c) => (
        <div key={c.cancellation_id} style={{fontSize:13,marginTop:8}} data-testid="ticket-cancellation">
          Cancelled seats {c.seats.join(", ")} · cancellation no. <code style={{fontFamily:MONO}}>{c.cancellation_id}</code>{c.refund != null ? ` · refund ${money(c.refund)}` : ""}{c.demo ? " (demo)" : ""}
        </div>
      ))}
      {canCancel && (
        <div className="bus-cancel no-print">
          {!quote ? (
            <button className="btn-ghost" onClick={askQuote} disabled={busy} data-testid="bus-cancel-start">{real ? "Cancel ticket" : "Cancel seats"}</button>
          ) : (
            <>
              <div className="bus-cancel-quote">{Math.round(quote.hours_left)} hours before departure.{real ? " This ticket is cancelled as a whole." : ""}</div>
              {quote.seats.map((x) => (
                <label key={x.seat}>
                  <input type="checkbox" checked={pick.includes(x.seat)} disabled={real} onChange={(e) => setPick((cur) => e.target.checked ? [...cur, x.seat] : cur.filter((s) => s !== x.seat))} data-testid={`bus-cancel-${x.seat}`}/>
                  Seat {x.seat} ({x.name}){x.refund != null ? `: ${x.pct}% deducted, refund ${money(x.refund)}` : ": refund not known"}
                </label>
              ))}
              <div className="bus-cancel-quote" data-testid="bus-cancel-refund">{refund != null ? `Refund ${money(refund)}` : "The operator's rules are not known, so the refund can't be worked out here."}</div>
              {refund == null && pick.length ? (
                <label data-testid="bus-cancel-accept">
                  <input type="checkbox" checked={acceptUnknown} onChange={(e) => setAcceptUnknown(e.target.checked)}/>
                  I understand the refund is not known, and I accept whatever refund the operator gives.
                </label>
              ) : null}
              <button className="btn-primary" onClick={doCancel} disabled={busy || !pick.length || (refund == null && !acceptUnknown)} data-testid="bus-cancel-confirm">Cancel {pick.length || ""} seat{pick.length === 1 ? "" : "s"}</button>
              <button className="btn-ghost" onClick={() => setQuote(null)} disabled={busy} style={{marginLeft:8}}>Keep my ticket</button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

// the ticket as a message, to send to oneself or family (no email or SMS service is connected yet)
function busShareText(booking) {
  const item = booking.item || {};
  const bus = booking.bus || {};
  const seats = (bus.passengers || []).filter((p) => p.status !== "cancelled").map((p) => `${p.seat} ${p.first_name} ${p.last_name}`);
  return [
    `DestinoWay bus ticket${bus.ticket && bus.ticket.pnr ? ` · PNR ${bus.ticket.pnr}` : ""}${bus.ticket && bus.ticket.demo ? " (demo)" : ""}`,
    [item.origin, item.destination].filter(Boolean).join(" to "),
    tripLine(item),
    item.brand,
    seats.length ? `Seats: ${seats.join(", ")}` : "",
    bus.boarding && bus.boarding.name ? `Boarding: ${bus.boarding.time ? `${bus.boarding.time}, ` : ""}${bus.boarding.name}` : "",
    bus.dropping && bus.dropping.name ? `Dropping: ${bus.dropping.name}` : "",
    bus.ticket && bus.ticket.booking_reference ? `Booking reference: ${bus.ticket.booking_reference}` : "",
    `Booking ID: ${(bus.company && bus.company.booking_id) || booking.booking_id}`,
  ].filter(Boolean).join("\n");
}

// Inside the website's chat popup: tell the website a booking was confirmed (embed.js onBooking / "destinoway:booking"),
// once per booking, so it can refresh its own "My bookings" or show a note.
function useTellWebsite(booking) {
  const id = booking && booking.booking_id;
  const status = booking && booking.status;
  useEffect(() => {
    if (!id || typeof window === "undefined" || window.parent === window) return;
    if (!["confirmed", "paid", "confirmed_demo"].includes(status)) return;
    const key = `dw_told_${id}`;
    try { if (window.sessionStorage.getItem(key)) return; window.sessionStorage.setItem(key, "1"); } catch (e) { /* ignore */ }
    const bus = booking.bus || {};
    window.parent.postMessage({
      type: "dw:booking",
      bookingId: (bus.company && bus.company.booking_id) || id,
      service: booking.service || (booking.item && booking.item.type) || "",
      status,
    }, "*");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, status]);
}

export default function BookingConfirm() {
  const { bookingId } = useParams();
  const [booking, setBooking] = useState(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  useTellWebsite(booking);

  const load = () => http.get(`/bookings/${bookingId}`).then(({ data }) => setBooking(data)).catch(() => {}).finally(() => setLoading(false));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bookingId]);

  // the chat remembers the stay that was booked ("a cab to my hotel")
  useEffect(() => {
    if (!booking) return;
    const done = ["confirmed", "paid", "confirmed_demo"].includes(booking.status);
    noteSelection(selectionFromItem(booking.item, done ? "booked" : "viewed", booking.booking_id));
  }, [booking]);

  if (loading) return <div className="empty-state" style={{maxWidth:600,margin:'80px auto'}}><span className="spinner"/> Loading voucher&hellip;</div>;
  if (!booking) return <div className="empty-state" style={{maxWidth:600,margin:'80px auto'}}>Booking not found.</div>;

  const confirmed = booking.status === "confirmed" || booking.status === "paid" || booking.status === "confirmed_demo";
  const cancelled = booking.status === "cancelled";
  const lapsed = ["hold_expired", "replaced", "refund_due"].includes(booking.status);   // bus seats let go: nothing to pay for here
  const item = booking.item || {};
  const isDemo = booking.status === "confirmed_demo" || item.mode === "DEMO";
  const roomName = item.room_name || "";
  const heading = roomName && item.title && item.title.endsWith(` - ${roomName}`)
    ? item.title.slice(0, -(roomName.length + 3))
    : item.title;
  const when = tripLine(item);
  const isHotel = (item.type || booking.service) === "hotel";
  const sel = isHotel ? selectionFromItem(item, "booked", booking.booking_id) : null;
  const hotelPlace = sel ? { name: sel.lat ? sel.name : [sel.name, sel.city].filter(Boolean).join(", "), lat: sel.lat, lng: sel.lng } : null;

  const copyId = async () => {
    try {
      await navigator.clipboard.writeText(booking.booking_id);
      toast.success("Booking ID copied");
    } catch {
      toast.error("Could not copy. Please select the ID and copy it.");
    }
  };

  return (
    <div className="voucher-page" style={{maxWidth:720,margin:'40px auto 80px',padding:'0 24px'}} data-testid="confirm-page">
      <div style={{background:'var(--surface)',border:'1px solid var(--line-strong)',borderRadius:20,padding:40,textAlign:'center'}}>
        <div style={{width:72,height:72,margin:'0 auto 20px',borderRadius:'50%',background:confirmed?'rgba(232,130,12,0.15)':'rgba(245,158,11,0.15)',display:'grid',placeItems:'center',color:confirmed?'var(--teal)':'var(--gold)'}}>
          {confirmed ? <CheckCircle2 size={36}/> : <Clock3 size={36}/>}
        </div>
        <h1 style={{fontFamily:'Jost, sans-serif',fontSize:36,margin:'0 0 8px'}} data-testid="confirm-heading">{cancelled ? "Booking cancelled" : booking.status === "refund_due" ? "Paid too late: refund due" : lapsed ? "Time to pay ran out" : confirmed ? (isDemo ? "Demo booking confirmed!" : "Booking confirmed!") : "Payment pending"}</h1>
        <p style={{color:'var(--muted)',marginBottom:28}}>Reference <code style={{color:'var(--teal)',fontFamily:MONO}}>{(booking.bus && booking.bus.company && booking.bus.company.booking_id) || booking.booking_id}</code>{isDemo && <span className="badge-demo" style={{marginLeft:8}} data-testid="confirm-demo-badge">DEMO</span>}</p>

        {isDemo && (
          <div className="dl-note dl-demo" style={{textAlign:'left',marginBottom:24}} role="note" data-testid="confirm-demo-note">
            {isHotel
              ? "This is a demo booking. The room and price were live, but no reservation was made at the hotel and no real money was charged."
              : "This is a demo booking. No real ticket was issued and no real money was charged."}
          </div>
        )}

        {item.image && <img src={item.image} alt="" style={{width:'100%',maxHeight:220,objectFit:'cover',borderRadius:14,marginBottom:24}} onError={(e) => { e.currentTarget.style.display = 'none'; }}/>}

        {heading ? (
          <div style={{textAlign:'left',marginBottom:24}}>
            <div style={{fontFamily:'Jost, sans-serif',fontSize:22}} data-testid="confirm-title">{heading}</div>
            {item.brand ? <div style={{color:'var(--muted)',fontSize:13}}>{item.brand}</div> : null}
          </div>
        ) : null}

        {booking.bus ? <BusTicket booking={booking} onChanged={load}/> : null}

        <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:16,textAlign:'left',marginBottom:28}} className="voucher-grid">
          <div><div style={LABEL}>Service</div><strong style={{textTransform:'capitalize'}}>{booking.service}</strong></div>
          <div><div style={LABEL}>{confirmed && !isDemo ? "Total paid" : "Total"}</div><strong>{money(booking.amount_rupees)}</strong></div>
          {roomName ? <div><div style={LABEL}>Room</div><strong>{roomName}</strong></div> : null}
          {when ? <div><div style={LABEL}>{isHotel ? "Stay" : "Trip"}</div><strong data-testid="confirm-when">{when}</strong></div> : null}
          {item.cancellation ? <div><div style={LABEL}>Cancellation</div><strong>{item.cancellation}</strong></div> : null}
          <div><div style={LABEL}>Traveller</div><strong>{booking.traveller?.name}</strong></div>
          <div><div style={LABEL}>Contact</div><strong style={{wordBreak:'break-word'}}>{booking.traveller?.email}</strong></div>
        </div>

        <div className="no-print" style={{display:'flex',gap:12,justifyContent:'center',flexWrap:'wrap'}}>
          {!confirmed && !cancelled && !lapsed && <button className="btn-primary" onClick={() => navigate(`/checkout/${booking.booking_id}`)} data-testid="complete-payment-btn">Complete payment</button>}
          {lapsed && booking.bus && item.id ? <button className="btn-primary" onClick={() => navigate(`/detail/buses/${encodeURIComponent(item.id)}`)} data-testid="choose-again">Choose seats again</button> : null}
          {confirmed && booking.bus && booking.bus.ticket ? (
            <a className="btn-ghost" href={`https://wa.me/?text=${encodeURIComponent(busShareText(booking))}`} target="_blank" rel="noopener noreferrer" data-testid="ticket-whatsapp"><Share2 size={14}/> Send ticket on WhatsApp</a>
          ) : null}
          {confirmed && booking.bus && item.origin && item.destination ? (
            <button className="btn-ghost" onClick={() => { sendMessage(`Return bus from ${item.destination} to ${item.origin}`); navigate("/"); }} data-testid="return-bus"><Repeat size={14}/> Book the return bus</button>
          ) : null}
          <button className={confirmed ? "btn-primary" : "btn-ghost"} onClick={() => window.print()} data-testid="print-btn"><Download size={14}/> Print voucher</button>
          <button className="btn-ghost" onClick={copyId} data-testid="share-btn"><Copy size={14}/> Copy booking ID</button>
          {confirmed && isHotel && hotelPlace && (
            <button className="btn-ghost" onClick={() => navigate(rideUrl({ drop: hotelPlace }))} data-testid="ride-to-hotel"><Car size={14}/> Book a ride to your hotel</button>
          )}
          <button className="btn-ghost" onClick={() => navigate("/dashboard")} data-testid="dashboard-btn">My bookings</button>
        </div>
      </div>
    </div>
  );
}
