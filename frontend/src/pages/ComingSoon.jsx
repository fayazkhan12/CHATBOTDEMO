import { useNavigate } from "react-router-dom";
import { ShoppingBag, ArrowLeft } from "lucide-react";
import { getChatLang } from "../lib/chatstore";
import { t } from "../lib/i18n";

// What a grocery page shows until grocery delivery opens (lib/features.js): coming soon, in the chat's language.
export default function ComingSoon() {
  const navigate = useNavigate();
  const lang = getChatLang() || "en";
  return (
    <div className="coming-soon" data-testid="coming-soon">
      <div className="coming-soon-icon"><ShoppingBag size={34} /></div>
      <span className="coming-soon-badge">{t(lang, "comingSoon")}</span>
      <h2>{t(lang, "grocerySoonTitle")}</h2>
      <p>{t(lang, "grocerySoonText")}</p>
      <button className="dw-feedback-btn" onClick={() => navigate("/")} data-testid="coming-soon-back">
        <ArrowLeft size={15} /> <span>{t(lang, "backToChat")}</span>
      </button>
    </div>
  );
}
