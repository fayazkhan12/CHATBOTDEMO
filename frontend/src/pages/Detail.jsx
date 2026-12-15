import { useEffect, useMemo, useState, useRef } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useVoiceDock, markVoiceFlow, takeReserveFlow } from "../lib/useVoiceDock";
import { createBusGuide } from "../lib/busvoice";
import { isReserveIntent, isBackIntent } from "../lib/voicecmd";
import { ArrowLeft, Car, Check, Clock3, Hotel, MapPin, Star, Users, CalendarDays } from "lucide-react";
import { toast } from "sonner";
import { http } from "../lib/api";
import { useAuth } from "../lib/auth";
import { noteSelection, selectionFromItem } from "../lib/chatstore";
import { rideUrl } from "../lib/rides";
import { money, shortDate, clockTime, dateRange, plural, guestLine } from "../lib/format";
import { companyHotelUrl } from "../lib/company";

// hotel ids on the website look like ak-<supplierHotelId>
function hotelIdOf(item) {
  if (!item) return "";
  if (item.hotel_id) return String(item.hotel_id);
  const id = String(item.id || "");
  return id.startsWith("ak-") ? id.slice(3) : "";
}

const TRIP_TITLE = { flight: "Flight details", bus: "Bus details", cab: "Ride details" };

// a live bus from the company bus API (search -> tui -> busServiceId); its seats, points and rules come from /buses/live/detail
function liveBusRef(item) {
  if (!item || item.type !== "bus" || item.mode !== "LIVE" || !item.tui || !item.bus_service_id) return null;
  return { tui: item.tui, bus_service_id: item.bus_service_id, journey_date: item.journey_date || String(item.departure || "").slice(0, 10), provider_code: item.provider_code || "" };
}

function SeatDeck({ seats, picked, onToggle, label }) {
  if (!seats.length) return null;
  const grid = seats.every((s) => Number.isFinite(s.row) && Number.isFinite(s.col));
  return (
    <div className="bus-deck">
      {label ? <small className="bus-deck-label">{label}</small> : null}
      <div className={grid ? "bus-seats bus-seats-grid" : "bus-seats"} role="group" aria-label={label || "Seats"}>
        {seats.map((s) => {
          const on = picked.includes(s.name);
          const cls = ["bus-seat", s.sleeper ? "is-sleeper" : "", s.available ? "" : "is-booked", on ? "is-on" : "", s.ladies ? "is-ladies" : ""].filter(Boolean).join(" ");
          return (
            <button
              type="button"
              key={s.name}
              className={cls}
              style={grid ? { gridRow: s.row + 1, gridColumn: s.col + 1 } : undefined}
              disabled={!s.available}
              aria-pressed={on}
              title={s.available ? `Seat ${s.name}${s.fare ? ` · ₹${Math.round(s.fare)}` : ""}${s.ladies ? " · ladies" : ""}` : s.price_problem ? `Seat ${s.name} · price not available` : `Seat ${s.name} · booked`}
              onClick={() => onToggle(s.name)}
              data-testid="bus-seat"
            >
              {s.name}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default function Detail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();
  const [item, setItem] = useState(null);
  const [loading, setLoading] = useState(true);
  const [booking, setBooking] = useState(false);
  // live hotel details (photos, amenities, rooms) from the company hotel API
  const [live, setLive] = useState(null);
  const [liveState, setLiveState] = useState("idle"); // idle | loading | ready | failed | expired
  const [pickedRoom, setPickedRoom] = useState(null);
  const [photo, setPhoto] = useState(0);
  // live bus: seats, boarding / dropping points, cancellation and amenities
  const [bus, setBus] = useState(null);
  const [busState, setBusState] = useState("idle"); // idle | loading | ready | failed | expired
  const [seatPick, setSeatPick] = useState([]);
  const [boardId, setBoardId] = useState("");
  const [dropId, setDropId] = useState("");
  const [busTry, setBusTry] = useState(0);       // "Try again" after the seat map failed to load
  const [pax, setPax] = useState({});            // seat -> { title, first_name, last_name, age }
  const [paxContact, setPaxContact] = useState({ email: "", phone: "" });
  const [brokenPhotos, setBrokenPhotos] = useState({});

  // opened from a shared link or a new tab? then there is no page to go back to
  const goBack = () => {
    if (location.key !== "default") navigate(-1);
    else navigate("/");
  };

  useEffect(() => {
    http.get(`/travel/detail/${encodeURIComponent(id)}`)
      .then(({ data }) => setItem(data))
      .catch(() => toast.error("This option is no longer available. Please search again."))
      .finally(() => setLoading(false));
  }, [id]);

  // the chat remembers which hotel the visitor is looking at ("which one is nearest to the airport?", "a cab to my hotel")
  useEffect(() => { if (item) noteSelection(selectionFromItem(item, "viewed")); }, [item]);

  useEffect(() => {
    if (!item) return undefined;
    const hotelId = hotelIdOf(item);
    if ((item.type || "hotel") !== "hotel" || item.mode !== "LIVE" || !item.search_id || !hotelId) {
      setLiveState("failed");
      return undefined;
    }
    let stale = false;
    setLiveState("loading");
    http.get(`/hotels/live/${encodeURIComponent(item.search_id)}/${encodeURIComponent(hotelId)}`, {
      params: item.nights ? { nights: item.nights } : undefined,
      timeout: 45000,
    })
      .then(({ data }) => {
        if (stale) return;
        setLive(data);
        setLiveState((data.rooms && data.rooms.length) || data.content ? "ready" : "failed");
      })
      .catch((e) => {
        if (stale) return;
        setLiveState(e && e.response && e.response.status === 410 ? "expired" : "failed");
      });
    return () => { stale = true; };
  }, [item]);

  useEffect(() => {
    const ref = liveBusRef(item);
    if (!ref) return undefined;
    let stale = false;
    setBusState("loading");
    http.post("/buses/live/detail", ref, { timeout: 45000 })
      .then(({ data }) => {
        if (stale) return;
        setBus(data);
        setBusState("ready");
        if (data.boarding && data.boarding.length === 1) setBoardId(data.boarding[0].id);
        if (data.dropping && data.dropping.length === 1) setDropId(data.dropping[0].id);
      })
      .catch((e) => { if (!stale) setBusState(e && e.response && e.response.status === 410 ? "expired" : "failed"); });
    return () => { stale = true; };
  }, [item, busTry]);

  // on a phone the reserve bar sits at the bottom, so the floating mic must sit above it
  const hasItem = !!item;
  useEffect(() => {
    if (!hasItem) return undefined;
    document.body.classList.add("has-reserve-bar");
    return () => document.body.classList.remove("has-reserve-bar");
  }, [hasItem]);

  const content = live && live.content ? live.content : null;
  const rooms = live && Array.isArray(live.rooms) ? live.rooms : [];
  const room = rooms.find((r) => r.recommendation_id === pickedRoom) || rooms[0] || null;

  // the booking price of the chosen room, from the DestinoWay website's own price check (supplier asked again, the website's coupon)
  const [checks, setChecks] = useState({});
  const roomId = room ? room.recommendation_id : "";
  useEffect(() => {
    if (!item || !roomId || item.mode !== "LIVE" || !item.search_id || (checks[roomId] && checks[roomId].reason !== "login")) return undefined;
    let stale = false;
    setChecks((c) => ({ ...c, [roomId]: { state: "loading" } }));
    http.post("/hotels/price-check", { search_id: item.search_id, hotel_id: hotelIdOf(item), recommendation_id: roomId }, { timeout: 40000 })
      .then(({ data }) => { if (!stale) setChecks((c) => ({ ...c, [roomId]: data && data.available ? { state: "ok", ...data.price } : { state: "off", reason: data && data.reason } })); })
      .catch(() => { if (!stale) setChecks((c) => ({ ...c, [roomId]: { state: "off", reason: "unavailable" } })); });
    return () => { stale = true; };
  }, [item, roomId, user]); // eslint-disable-line react-hooks/exhaustive-deps
  const check = roomId ? checks[roomId] : null;
  const checked = check && check.state === "ok" ? check : null;

  const photos = useMemo(() => {
    const out = [];
    const seen = new Set();
    const add = (url, caption) => {
      if (url && !seen.has(url) && !brokenPhotos[url]) {
        seen.add(url);
        out.push({ url, caption: caption || "" });
      }
    };
    ((live && live.content && live.content.images) || []).forEach((p) => add(p.url, p.caption));
    add(item && item.image, "");
    return out;
  }, [live, item, brokenPhotos]);

  const book = async () => {
    if (!user) {
      toast.info("Please log in to continue to checkout.");
      navigate(`/login?redirect=${encodeURIComponent(window.location.pathname)}`);
      return;
    }
    if (liveState === "expired") {
      toast.error("These live prices have expired. Please go back and search again.");
      return;
    }
    if (liveState === "loading") {
      toast.info("Loading the room options. One moment.");
      return;
    }
    const busRef = liveBusRef(item);
    if (busRef) {
      if (busState === "loading") { toast.info("Loading the seats. One moment."); return; }
      if (busState === "expired") { toast.error("These live bus prices have expired. Please go back and search again."); return; }
      if (busState !== "ready") { toast.info("The seats did not load. Tap Try again to load them."); return; }
      if (busState === "ready") {
        const need = Math.max(1, Math.min(6, Number(item.guests) || 1));
        if (seatPick.length !== need) { toast.info(`Choose ${need === 1 ? "a seat" : `${need} seats`} first.`); return; }
        if (bus.boarding && bus.boarding.length && !boardId) { toast.info("Choose your boarding point."); return; }
        if (bus.dropping && bus.dropping.length && !dropId) { toast.info("Choose your dropping point."); return; }
        for (const seat of seatPick) {
          const p = pax[seat] || {};
          const age = Number(p.age);
          if (busBookInfo.real && age >= 1 && age < busMinAge) {
            toast.info(`Online booking is for travellers aged ${busMinAge} and above for now (seat ${seat}).`);
            return;
          }
          if (!p.title || !(p.first_name || "").trim() || !(p.last_name || "").trim() || !(age >= 1 && age <= 110)) {
            toast.info(`Fill in the traveller for seat ${seat}: title, first name, last name and age.`);
            const el = document.querySelector(`[data-testid="pax-${seat}-first"]`);
            if (el && el.focus) el.focus();
            return;
          }
          const seatInfo = busSeats.find((x) => x.name === seat) || {};
          if (seatInfo.ladies && (p.title === "Mr" || p.title === "Master")) { toast.error(`Seat ${seat} is reserved for ladies.`); return; }
        }
        const email = (paxContact.email || user.email || "").trim();
        if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(email)) { toast.info("Enter the email the ticket goes to."); return; }
        if (!/^(?:\+91|91|0)?[6-9]\d{9}$/.test((paxContact.phone || "").replace(/[\s\-()]/g, ""))) { toast.info("Enter a 10 digit mobile number for the ticket."); return; }
      }
    }
    setBooking(true);
    try {
      if (busRef && busState === "ready") {
        // the seats are held on the server (supplier step 8, GetTravelItinerary); their price comes from the live seat layout
        const { data } = await http.post("/buses/book/hold", {
          ...busRef, item_id: item.id, seats: seatPick, boarding_id: boardId, dropping_id: dropId,
          passengers: seatPick.map((seat) => ({ seat, title: pax[seat].title, first_name: pax[seat].first_name.trim(), last_name: pax[seat].last_name.trim(), age: Number(pax[seat].age) })),
          contact: { email: (paxContact.email || user.email || "").trim(), phone: paxContact.phone.trim() },
        }, { timeout: 45000 });
        navigate(`/checkout/${data.booking_id}`);
        return;
      }
      // when a live room is chosen, the booking carries that room and its own signed price
      const chosen = room && room.price_token
        ? {
            ...item,
            id: room.booking_id,
            title: `${item.title} - ${room.name}`,
            price: checked && checked.price_token ? checked.total : room.price.payable,
            price_token: checked && checked.price_token ? checked.price_token : room.price_token,
            recommendation_id: room.recommendation_id,
            room_name: room.name,
            cancellation: room.cancellation,
            board: room.board || "",
          }
        : item;
      const { data } = await http.post("/bookings", {
        item: chosen,
        traveller: { name: user.name, email: user.email, contact: user.contact || "" },
        amount_rupees: Math.round(Number(chosen.price) * 100) / 100,
        service: item.type || "hotel",
      });
      navigate(`/checkout/${data.booking_id}`);
    } catch (e) {
      const why = e && e.response && e.response.data && e.response.data.detail;
      toast.error(typeof why === "string" ? why : "Could not start checkout. Try again.");
    } finally {
      setBooking(false);
    }
  };

  useEffect(() => {
    if (!item || liveState === "idle" || liveState === "loading") return;
    if (takeReserveFlow()) { markVoiceFlow(); book(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [item, liveState]);

  // a live bus by voice: seats -> boarding / dropping -> a traveller per seat -> email / mobile -> book (lib/busvoice.js)
  const bookRef = useRef(null);
  bookRef.current = book;
  const busGuideRef = useRef(null);
  const busLive = useRef({});
  busLive.current = {
    seats: bus && Array.isArray(bus.seats) ? bus.seats : [], need: Math.max(1, Math.min(6, Number(item && item.guests) || 1)),
    picked: seatPick, boarding: (bus && bus.boarding) || [], dropping: (bus && bus.dropping) || [], boardId, dropId, pax,
    contact: { email: paxContact.email, phone: paxContact.phone }, userEmail: user && user.email,
    total: seatPick.reduce((a, n) => a + (Number(((bus && bus.seats) || []).find((x) => x.name === n)?.fare) || 0), 0),
  };
  if (!busGuideRef.current) {
    busGuideRef.current = createBusGuide(() => busLive.current, {
      setSeats: (names) => setSeatPick(names),
      setBoard: (id) => setBoardId(id),
      setDrop: (id) => setDropId(id),
      setPax: (seat, fields) => setPax((all) => ({ ...all, [seat]: { ...(all[seat] || {}), ...fields } })),
      setContact: (fields) => setPaxContact((c) => ({ ...c, ...fields })),
      book: () => { markVoiceFlow(); bookRef.current && bookRef.current(); },
      back: () => goBack(),
    });
  }
  const busVoice = !!liveBusRef(item) && busState === "ready";

  useVoiceDock({
    maxTurns: busVoice ? 30 : 5,
    onStart: () => (busVoice ? busGuideRef.current.start()
      : { say: "Want me to reserve this one? Just say reserve now, or say back to see the other options.", listen: true }),
    onText: (said) => {
      if (busVoice) return busGuideRef.current.handle(said);
      if (isBackIntent(said)) { goBack(); return { listen: false }; }
      if (isReserveIntent(said)) { markVoiceFlow(); book(); return { say: "Alright, reserving it for you.", listen: false }; }
      return { say: "Sorry, I didn't get that. Say reserve now, or back.", listen: true };
    },
  });

  if (loading) return <div className="empty-state" style={{maxWidth:600,margin:'80px auto'}}><span className="spinner"/> Loading details&hellip;</div>;

  if (!item) return <div className="empty-state" style={{maxWidth:600,margin:'80px auto'}}>Option not found. <button className="btn-primary" onClick={goBack} style={{marginTop:14}}>Go back</button></div>;

  const type = item.type || "hotel";
  const isHotel = type === "hotel";
  const isDemo = item.mode !== "LIVE";
  // the website's hotel page for the SAME search (same prices, to the paisa). Not its booking page: that one fails without a
  // website login ("No token provided"); from the hotel page the website asks for its own login when the visitor books.
  const siteUrl = isHotel ? companyHotelUrl(item, hotelIdOf(item)) : "";
  const isLiveHotel = isHotel && !isDemo;

  const isLiveBus = !!liveBusRef(item);
  const busSeats = bus && Array.isArray(bus.seats) ? bus.seats : [];
  // a real booking (through DestinoWay's own API) takes adults only for now: the server says which titles and the youngest age
  const busBookInfo = (bus && bus.booking) || {};
  const busTitles = Array.isArray(busBookInfo.titles) && busBookInfo.titles.length ? busBookInfo.titles : ["Mr", "Ms", "Mrs", "Miss", "Master"];
  const busMinAge = Number(busBookInfo.min_age) || 1;
  const seatNeed = Math.max(1, Math.min(6, Number(item.guests) || 1));
  const seatTotal = seatPick.reduce((sum, n) => sum + (Number((busSeats.find((x) => x.name === n) || {}).fare) || 0), 0);
  const toggleSeat = (name) => setSeatPick((cur) => {
    if (cur.includes(name)) return cur.filter((n) => n !== name);
    if (cur.length >= seatNeed) {
      if (seatNeed === 1) return [name];
      toast.info(`You can choose ${seatNeed} seats. Tap a chosen seat to free it.`);
      return cur;
    }
    return [...cur, name];
  });
  const amenities = isHotel
    ? ((content && content.amenities && content.amenities.length) ? content.amenities : (item.amenities || []))
    : (bus && bus.amenities && bus.amenities.length ? bus.amenities : (item.meta || []));
  const nights = Number(item.nights) || (live && Number(live.nights)) || 0;
  const guests = Number(item.guests) || 0;
  const guestText = isHotel ? guestLine(item) : "";
  const shownPrice = checked ? checked.total : room ? room.price.payable
    : isLiveBus && seatPick.length ? Math.round(seatTotal * 100) / 100
    : Math.round((Number(item.price) || 0) * 100) / 100;
  const hero = photos.length ? photos[Math.min(photo, photos.length - 1)] : null;
  const reserveLabel = booking ? "Preparing…" : liveState === "loading" ? "Loading rooms…" : busState === "loading" ? "Loading seats…" : "Reserve now";
  const reserveOff = booking || liveState === "loading" || liveState === "expired" || busState === "loading" || busState === "expired" || (isLiveBus && busState === "failed");

  const address = (content && content.address) || item.location;
  // where a ride to this hotel should end (the hotel's own coordinates when the supplier gave them)
  const hotelSel = isHotel ? selectionFromItem(item, "viewed") : null;
  const hotelPlace = hotelSel ? { name: hotelSel.lat ? hotelSel.name : [hotelSel.name, hotelSel.city].filter(Boolean).join(", "), lat: hotelSel.lat, lng: hotelSel.lng } : null;
  // the guests' rating only (the hotel's star class is never shown as a rating); the search card's rating is the same supplier data
  const hasGuestRating = !!(content && content.rating && Number(content.rating.value) > 0);
  const ratingValue = hasGuestRating ? Number(content.rating.value) : Number(item.rating) || 0;
  const ratingCount = hasGuestRating ? Number(content.rating.count) || 0 : Number(item.review_count) || 0;

  // hotels: the stay; flights, buses and cabs: the travel day
  const tripDay = shortDate(item.check_in || item.departure);
  const stay = isHotel ? dateRange(item.check_in, item.check_out) : tripDay;
  const priceNote = isHotel && nights ? `${plural(nights, "night")} total` : "per booking";

  // flight / bus / cab summary
  const dep = clockTime(item.departure);
  const arr = clockTime(item.arrival);
  const stops = item.stops;
  const stopsLabel = stops === undefined || stops === null ? "" : stops === 0 ? "Non-stop" : plural(Number(stops), "stop");
  const facts = [["Date", tripDay], ["Cabin", item.cabin], ["Baggage", item.baggage]].filter((f) => f[1]);

  let policy;
  if (room) policy = `${room.cancellation}. Please check the exact terms before you pay.`;
  else if (isLiveBus && bus && bus.cancellation && bus.cancellation.length) policy = "";
  else if (isLiveBus) policy = "The bus operator has not shared its cancellation rules here. Please check them before you pay.";
  else if (isDemo) policy = "This is a demo listing, so no real cancellation terms apply.";
  else if ((item.meta || []).includes("Free cancellation")) policy = "The supplier lists free cancellation on this rate. Please check the exact terms before you pay.";
  else policy = "Cancellation terms depend on the rate you choose. Please check them before you pay.";

  const showNotes = !!content && (!!content.check_in_from || !!content.check_out_by || (content.notes && content.notes.length > 0));

  return (
    <div className="detail-page" data-testid="detail-page">
      <button className="btn-ghost" onClick={goBack} style={{marginBottom:20}} data-testid="back-btn"><ArrowLeft size={14}/> Back</button>
      {hero && (
        <div className={isHotel ? "detail-hero" : "detail-hero dl-hero-flat"}>
          <img src={hero.url} alt={isHotel ? (hero.caption || item.title) : ""} onError={() => setBrokenPhotos((b) => ({ ...b, [hero.url]: true }))}/>
        </div>
      )}
      {!hero && isHotel && liveState !== "loading" && liveState !== "idle" && (
        <div className="detail-hero detail-hero-none" role="img" aria-label="No photo available" data-testid="no-photo">
          <Hotel size={56}/>
          <span>No photo available for this hotel</span>
        </div>
      )}
      {photos.length > 1 && (
        <div className="dl-thumbs" data-testid="photo-strip">
          {photos.slice(0, 12).map((p, i) => (
            <button
              type="button"
              key={p.url}
              className="dl-thumb"
              aria-label={`Show picture ${i + 1} of ${Math.min(photos.length, 12)}`}
              aria-current={i === Math.min(photo, photos.length - 1) ? "true" : undefined}
              onClick={() => setPhoto(i)}
            >
              <img src={p.url} alt="" loading="lazy" onError={() => setBrokenPhotos((b) => ({ ...b, [p.url]: true }))}/>
            </button>
          ))}
        </div>
      )}
      <div className="detail-grid">
        <div className="detail-body">
          <span className={isDemo ? "badge-demo" : "badge-live"}>{isDemo ? "DEMO" : "LIVE"}</span>
          <h1 data-testid="detail-title">{item.title}</h1>
          <div className="detail-brand">{item.brand}</div>
          <div className="dl-meta">
            {address && <span><MapPin size={14}/> {address}</span>}
            {ratingValue > 0 && (
              <span data-testid="detail-rating">
                <Star size={14} style={{color:'var(--gold)',fill:'var(--gold)'}}/> {ratingValue} guest rating
                {ratingCount > 0 ? ` (${plural(ratingCount, "review")})` : ""}
              </span>
            )}
            {item.duration && <span><Clock3 size={14}/> {item.duration}</span>}
          </div>

          {isDemo && (
            <div className="dl-note dl-demo" role="note" data-testid="demo-note">
              Demo listing. This is sample data to show how booking works. No real ticket is issued and no real money is charged.
            </div>
          )}
          {isLiveHotel && (
            <div className="dl-note dl-demo" role="note" data-testid="booking-demo-note">
              The rooms and prices on this page are live. Booking on this site is still a demo: your reservation is not sent to the hotel and no real money is charged.
            </div>
          )}

          {isHotel && (
            <p style={{color:'var(--muted)',lineHeight:1.7}} data-testid="detail-about">
              {content && content.description ? content.description : `${item.title}${item.brand ? ` — ${item.brand}` : ""}.`}
            </p>
          )}

          {!isHotel && (
            <div className="detail-section" data-testid="trip-section">
              <h3>{TRIP_TITLE[type] || "Trip details"}</h3>
              <div className="dl-trip">
                <div className="dl-leg">
                  <div className="dl-stop">
                    <strong>{dep || item.origin}</strong>
                    <span>{dep ? item.origin : "Pickup"}</span>
                  </div>
                  <div className="dl-leg-mid" aria-hidden="true">
                    {item.duration ? <small>{item.duration}</small> : null}
                    <i/>
                    {stopsLabel ? <small>{stopsLabel}</small> : null}
                  </div>
                  <div className="dl-stop dl-stop-end">
                    <strong>{arr || item.destination}</strong>
                    <span>{arr ? item.destination : "Drop"}</span>
                    {dep && arr && arr < dep ? <em>next day</em> : null}
                  </div>
                </div>
                {facts.length > 0 && (
                  <dl className="dl-facts">
                    {facts.map((f) => <div key={f[0]}><dt>{f[0]}</dt><dd>{f[1]}</dd></div>)}
                  </dl>
                )}
              </div>
            </div>
          )}

          {isLiveBus && (
            <div className="dl-note dl-demo" role="note" data-testid="bus-demo-note">
              Seats, fares, boarding points and rules on this page are live. Booking on this site is still a demo: no ticket is issued and no real money is charged.
            </div>
          )}
          {isLiveBus && busState === "loading" && (
            <div className="detail-section" data-testid="bus-loading">
              <h3>Choose your seat</h3>
              <div className="dl-skel" aria-busy="true"><span className="spinner"/> Loading live seats&hellip;</div>
            </div>
          )}
          {isLiveBus && busState === "expired" && (
            <div className="detail-section dl-note" role="alert" data-testid="bus-expired">
              These live bus prices have expired. Please go back and search again.
            </div>
          )}
          {isLiveBus && busState === "failed" && (
            <div className="detail-section dl-note" data-testid="bus-failed">
              The seats could not be loaded right now. A seat has to be chosen to book this bus.{" "}
              <button type="button" className="btn-ghost" onClick={() => setBusTry((n) => n + 1)} data-testid="bus-retry">Try again</button>
            </div>
          )}
          {isLiveBus && busState === "ready" && (
            <div className="detail-section" data-testid="bus-seats-section">
              <h3>{seatNeed === 1 ? "Choose your seat" : `Choose ${seatNeed} seats`}</h3>
              {bus.price_problem > 0 && (
                <p className="dl-note" role="note" data-testid="bus-price-problem">
                  {busSeats.some((x) => x.available)
                    ? `The price of ${bus.price_problem} seat${bus.price_problem === 1 ? "" : "s"} did not come through correctly from the bus partner, so ${bus.price_problem === 1 ? "it is" : "they are"} closed. The other seats are fine to book.`
                    : "The seat prices of this bus did not come through correctly from the bus partner, so it can't be booked right now. Please choose another bus."}
                </p>
              )}
              {busSeats.length ? (
                <>
                  <SeatDeck seats={busSeats.filter((x) => !x.upper)} picked={seatPick} onToggle={toggleSeat} label={bus.has_upper ? "Lower deck" : ""}/>
                  {bus.has_upper ? <SeatDeck seats={busSeats.filter((x) => x.upper)} picked={seatPick} onToggle={toggleSeat} label="Upper deck"/> : null}
                  <div className="bus-legend" aria-hidden="true">
                    <span><i className="bus-seat-dot"/> Free</span><span><i className="bus-seat-dot is-on"/> Chosen</span>
                    <span><i className="bus-seat-dot is-booked"/> Booked</span><span><i className="bus-seat-dot is-ladies"/> Ladies</span>
                  </div>
                  {seatPick.length > 0 && <p className="bus-picked" data-testid="bus-picked">Seats {seatPick.join(", ")} · {money(seatTotal)}</p>}
                </>
              ) : <p className="dl-note">The seat map is not available for this bus.</p>}
              {(bus.boarding && bus.boarding.length > 0) || (bus.dropping && bus.dropping.length > 0) ? (
                <div className="bus-points">
                  {bus.boarding && bus.boarding.length > 0 && (
                    <label>Boarding point
                      <select value={boardId} onChange={(e) => setBoardId(e.target.value)} data-testid="bus-boarding">
                        <option value="">Choose…</option>
                        {bus.boarding.map((p) => <option key={p.id} value={p.id}>{p.time ? `${p.time} · ` : ""}{p.name}</option>)}
                      </select>
                    </label>
                  )}
                  {bus.dropping && bus.dropping.length > 0 && (
                    <label>Dropping point
                      <select value={dropId} onChange={(e) => setDropId(e.target.value)} data-testid="bus-dropping">
                        <option value="">Choose…</option>
                        {bus.dropping.map((p) => <option key={p.id} value={p.id}>{p.time ? `${p.time} · ` : ""}{p.name}</option>)}
                      </select>
                    </label>
                  )}
                </div>
              ) : null}
              {seatPick.length > 0 && (
                <div className="bus-pax" data-testid="bus-pax">
                  <h3>Traveller details</h3>
                  <p className="bus-pax-note">Names as on a photo ID. One traveller per seat.{busBookInfo.real ? ` Travellers aged ${busMinAge}+ only, and you need to be logged in with your DestinoWay account.` : ""}</p>
                  {seatPick.map((seat) => {
                    const p = pax[seat] || {};
                    const set = (k, v) => setPax((all) => ({ ...all, [seat]: { ...(all[seat] || {}), [k]: v } }));
                    const ladies = (busSeats.find((x) => x.name === seat) || {}).ladies;
                    return (
                      <fieldset className="bus-pax-row" key={seat}>
                        <legend>Seat {seat}{ladies ? " · ladies seat" : ""}</legend>
                        <select value={p.title || ""} onChange={(e) => set("title", e.target.value)} aria-label={`Seat ${seat} title`} data-testid={`pax-${seat}-title`}>
                          <option value="">Title</option>
                          {busTitles.filter((t) => !ladies || !["Mr", "Master"].includes(t)).map((t) => <option key={t} value={t}>{t}</option>)}
                        </select>
                        <input value={p.first_name || ""} onChange={(e) => set("first_name", e.target.value)} placeholder="First name" aria-label={`Seat ${seat} first name`} autoComplete="given-name" data-testid={`pax-${seat}-first`}/>
                        <input value={p.last_name || ""} onChange={(e) => set("last_name", e.target.value)} placeholder="Last name" aria-label={`Seat ${seat} last name`} autoComplete="family-name" data-testid={`pax-${seat}-last`}/>
                        <input value={p.age || ""} onChange={(e) => set("age", e.target.value.replace(/\D/g, "").slice(0, 3))} placeholder="Age" inputMode="numeric" aria-label={`Seat ${seat} age`} data-testid={`pax-${seat}-age`}/>
                      </fieldset>
                    );
                  })}
                  <div className="bus-pax-contact">
                    <label>Email for the ticket<input type="email" value={paxContact.email || (user && user.email) || ""} onChange={(e) => setPaxContact((c) => ({ ...c, email: e.target.value }))} autoComplete="email" data-testid="pax-email"/></label>
                    <label>Mobile<input type="tel" value={paxContact.phone} onChange={(e) => setPaxContact((c) => ({ ...c, phone: e.target.value }))} placeholder="98XXXXXXXX" autoComplete="tel" data-testid="pax-phone"/></label>
                  </div>
                </div>
              )}
            </div>
          )}

          {isLiveHotel && liveState === "loading" && (
            <div className="detail-section" data-testid="rooms-loading">
              <h3>Choose your room</h3>
              <div className="dl-skel" aria-busy="true"><span className="spinner"/> Loading live rooms and prices&hellip;</div>
            </div>
          )}
          {isLiveHotel && liveState === "expired" && (
            <div className="detail-section dl-note" role="alert" data-testid="rooms-expired">
              These live prices have expired. Please go back and search again to see the latest rooms and rates.
            </div>
          )}
          {isLiveHotel && liveState === "failed" && (
            <div className="detail-section dl-note" data-testid="rooms-failed">
              Room options are not available right now. You can still reserve at the listed price.
            </div>
          )}

          {rooms.length > 0 && (
            <div className="detail-section" data-testid="rooms-section">
              <h3>Choose your room</h3>
              <div className="dl-rooms" role="radiogroup" aria-label="Room options">
                {rooms.map((r) => {
                  const on = !!room && r.recommendation_id === room.recommendation_id;
                  const extras = (r.amenities || []).slice(0, 4).join(" · ");
                  return (
                    <label key={r.recommendation_id} className={`dl-room${on ? " is-on" : ""}`} data-testid="room-option">
                      <input
                        type="radio"
                        name="room"
                        className="dl-radio"
                        checked={on}
                        onChange={() => setPickedRoom(r.recommendation_id)}
                      />
                      {r.images && r.images[0]
                        ? <img className="dl-room-img" src={r.images[0]} alt="" loading="lazy"/>
                        : <span className="dl-room-img dl-room-noimg" aria-hidden="true"/>}
                      <span className="dl-room-main">
                        <strong className="dl-room-name">{r.name}</strong>
                        {r.beds && <span className="dl-room-sub">{r.beds}</span>}
                        {extras && <span className="dl-room-sub">{extras}</span>}
                        <span className="dl-chips">
                          {r.board && <span className="dl-chip">{r.breakfast_included ? "Breakfast included" : r.board}</span>}
                          <span className={`dl-chip${r.free_cancellation_until ? " dl-chip-good" : r.refundable ? "" : " dl-chip-warn"}`}>{r.cancellation}</span>
                          {r.rooms_left ? <span className="dl-chip dl-chip-warn">Only {r.rooms_left} left</span> : null}
                          {r.pay_at_hotel ? <span className="dl-chip">Pay at hotel</span> : null}
                          {r.smoking ? <span className="dl-chip">{r.smoking}</span> : null}
                          {r.all_guests_required ? <span className="dl-chip">All guest details required</span> : null}
                          {r.available ? <span className="dl-chip dl-chip-good">{r.available} available</span> : null}
                        </span>
                      </span>
                      <span className="dl-room-price">
                        {r.price.before_coupon ? <s>{money(r.price.before_coupon)}</s> : null}
                        <strong>{money(r.price.payable)}</strong>
                        <small>{plural(nights || 1, "night")} total</small>
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {amenities.length > 0 && (
            <div className="detail-section">
              <h3>{isHotel && content ? "Hotel amenities" : "What's included"}</h3>
              <div className="amen-grid">
                {amenities.map(a => <span key={a}><Check size={14} style={{color:'var(--teal)'}}/> {a}</span>)}
              </div>
            </div>
          )}

          {content && content.nearby && content.nearby.length > 0 && (
            <div className="detail-section" data-testid="nearby-section">
              <h3>What&apos;s nearby</h3>
              <ul className="dl-near">
                {content.nearby.map((p) => (
                  <li key={p.name}><span>{p.name}</span><span>{p.distance_km === null || p.distance_km === undefined ? "" : `${p.distance_km} km`}</span></li>
                ))}
              </ul>
            </div>
          )}

          <div className="detail-section">
            <h3>Cancellation policy</h3>
            {policy ? <p style={{color:'var(--muted)',fontSize:13,lineHeight:1.6}} data-testid="detail-policy">{policy}</p> : null}
            {isLiveBus && bus && bus.cancellation && bus.cancellation.length > 0 && (
              <ul className="bus-rules" data-testid="bus-cancellation">
                {bus.cancellation.map((r) => <li key={r}>{r}</li>)}
              </ul>
            )}
          </div>

          {showNotes && (
            <details className="dl-notes" data-testid="hotel-notes">
              <summary>Check-in and hotel notes</summary>
              {content.check_in_from && <p>Check-in from {content.check_in_from}.</p>}
              {content.check_out_by && <p>Check-out by {content.check_out_by}.</p>}
              {(content.notes || []).map((n) => <p key={n}>{n}</p>)}
            </details>
          )}
        </div>

        <aside className="booking-sticky" data-testid="booking-card">
          <h4>Total price</h4>
          <div className="booking-price" data-testid="booking-price">{money(shownPrice)}</div>
          <div style={{color:'var(--muted)',fontSize:12,marginBottom:16}}>Taxes &amp; fees included &middot; {item.currency}</div>
          {checked ? (
            <div className="dl-breakup" data-testid="price-breakup">
              <div className="dl-save" style={{marginBottom:8}}>Booking price, the same as on destinoway.com</div>
              {checked.base ? <div className="booking-row"><span>Base price</span><span>{money(checked.base)}</span></div> : null}
              {checked.service_tax ? <div className="booking-row"><span>Platform &amp; service tax</span><span>{money(checked.service_tax)}</span></div> : null}
              {checked.before_coupon ? <div className="booking-row"><span>Price before coupon</span><span><s>{money(checked.before_coupon)}</s></span></div> : null}
              {checked.coupon ? <div className="booking-row" style={{color:'var(--ok, #15803d)'}}><span>Coupon {checked.coupon}</span><span>−{money(checked.coupon_discount)}</span></div> : null}
            </div>
          ) : (
            <>
              {room && room.price.before_coupon ? <div className="dl-save" data-testid="booking-save">You save {money(room.price.savings)} (was {money(room.price.before_coupon)})</div> : null}
              {isLiveHotel && room && check && check.state === "loading" ? (
                <div style={{color:'var(--muted)',fontSize:12,margin:'6px 0 10px'}} data-testid="price-note">Checking the booking price…</div>
              ) : null}
              {isLiveHotel && room && check && check.state === "off" && check.reason === "login" ? (
                <button type="button" className="btn-ghost" style={{width:'100%',margin:'6px 0 10px'}} data-testid="price-login"
                        onClick={() => navigate(`/login?redirect=${encodeURIComponent(window.location.pathname)}`)}>
                  Log in with your DestinoWay account to see your booking price
                </button>
              ) : null}
            </>
          )}
          {room && <div className="booking-row"><span>Room</span><span className="dl-row-val">{room.name}</span></div>}
          {isLiveBus && seatPick.length > 0 && <div className="booking-row"><span>Seats</span><span className="dl-row-val">{seatPick.join(", ")}</span></div>}
          {stay ? <div className="booking-row"><span className="dl-row-label"><CalendarDays size={13}/>{isHotel ? "Stay" : "Date"}</span><span>{stay}</span></div> : null}
          {isHotel && nights > 0 ? <div className="booking-row"><span>Length</span><span>{plural(nights, "night")}</span></div> : null}
          {isHotel
            ? (guestText ? <div className="booking-row" data-testid="booking-guests"><span className="dl-row-label"><Users size={13}/>Guests</span><span className="dl-row-val">{guestText}</span></div> : null)
            : (guests > 0 ? <div className="booking-row"><span className="dl-row-label"><Users size={13}/>Travellers</span><span>{guests}</span></div> : null)}
          <div className="booking-row"><span>Total</span><span>{money(shownPrice)}</span></div>
          <button
            className="btn-primary"
            style={{width:'100%',padding:'14px',marginTop:16,fontSize:15}}
            onClick={book}
            disabled={reserveOff}
            data-testid="book-now-btn"
          >
            {reserveLabel}
          </button>
          <p style={{color:'var(--muted)',fontSize:11,textAlign:'center',marginTop:10,lineHeight:1.5}}>
            {isDemo ? "Demo listing. No real payment is taken." : isLiveBus ? "Demo booking for now: no bus ticket is issued and no real money is charged." : "Demo booking for now: this reservation is not sent to the hotel and no real money is charged."}
          </p>
          {siteUrl && (
            <a className="btn-ghost dl-site-cta" href={siteUrl} target="_blank" rel="noopener noreferrer" data-testid="book-on-site"
               style={{display:'block',width:'100%',marginTop:12,padding:'12px',textAlign:'center',boxSizing:'border-box'}}>
              Book on destinoway.com
            </a>
          )}
          {siteUrl && <p style={{color:'var(--muted)',fontSize:11,textAlign:'center',marginTop:6,lineHeight:1.5}}>Opens this hotel on the DestinoWay website with the same dates, rooms and prices.</p>}
          {isHotel && (
            <button className="btn-ghost detail-ride-cta" style={{width:'100%',marginTop:12}} onClick={() => navigate(rideUrl({ drop: hotelPlace }))} data-testid="ride-to-hotel">
              <Car size={14}/> Book a ride to this hotel
            </button>
          )}
        </aside>
      </div>

      <div className="dl-mobile-bar" data-testid="mobile-reserve-bar">
        <div className="dl-mobile-price">
          <strong>{money(shownPrice)}</strong>
          <small>{priceNote}</small>
        </div>
        <button className="btn-primary" onClick={book} disabled={reserveOff} data-testid="book-now-mobile">{reserveLabel}</button>
      </div>
    </div>
  );
}
