import { BrowserRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Toaster } from "sonner";
import { AuthProvider } from "./lib/auth";
import Navbar from "./components/Navbar";
import Home from "./pages/Home";
import Results from "./pages/Results";
import Detail from "./pages/Detail";
import Checkout from "./pages/Checkout";
import Dashboard from "./pages/Dashboard";
import Login from "./pages/Login";
import BookingConfirm from "./pages/BookingConfirm";
import TripShare from "./pages/TripShare";
import Rides from "./pages/Rides";
import RideTrack from "./pages/RideTrack";
import RideReceipt from "./pages/RideReceipt";
import RideShare from "./pages/RideShare";
import Grocery from "./pages/Grocery";
import GroceryCart from "./pages/GroceryCart";
import GroceryOrder from "./pages/GroceryOrder";
import ActiveRideBar from "./components/ActiveRideBar";
import "./App.css";
import GlobalVoice from "./lib/GlobalVoice";
import ComingSoon from "./pages/ComingSoon";
import { GROCERY_LIVE } from "./lib/features";

function NotFound() {
  const navigate = useNavigate();
  return (
    <div className="empty-state not-found" data-testid="not-found-page">
      <h2>Page not found</h2>
      <p>This page does not exist or has moved.</p>
      <button className="btn-primary" onClick={() => navigate("/")} data-testid="not-found-home">Back to home</button>
    </div>
  );
}

function Shell() {
  // inside the website's chat popup the popup has its own top bar: the chat page shows no site menu there
  const { pathname } = useLocation();
  const popupChat = typeof window !== "undefined" && window.parent !== window && pathname === "/";
  return (
    <>
      {!popupChat && <Navbar />}
      <ActiveRideBar />
      <GlobalVoice />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/search" element={<Results />} />
        <Route path="/detail/:service/:id" element={<Detail />} />
        <Route path="/checkout/:bookingId" element={<Checkout />} />
        <Route path="/booking/:bookingId" element={<BookingConfirm />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/login" element={<Login />} />
        <Route path="/trip/:shareId" element={<TripShare />} />
        <Route path="/rides" element={<Rides />} />
        <Route path="/ride/share/:token" element={<RideShare />} />
        <Route path="/ride/:id" element={<RideTrack />} />
        <Route path="/ride/:id/receipt" element={<RideReceipt />} />
        <Route path="/grocery" element={GROCERY_LIVE ? <Grocery /> : <ComingSoon />} />
        <Route path="/grocery/cart" element={GROCERY_LIVE ? <GroceryCart /> : <ComingSoon />} />
        <Route path="/grocery/order/:id" element={GROCERY_LIVE ? <GroceryOrder /> : <ComingSoon />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Shell />
        <Toaster richColors position="top-right" theme="dark" />
      </BrowserRouter>
    </AuthProvider>
  );
}
