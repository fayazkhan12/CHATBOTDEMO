import { useEffect, useRef, useState } from "react";
import { X, MessageSquareText, Angry, Frown, Meh, Smile, Laugh } from "lucide-react";
import { toast } from "sonner";
import { http } from "../lib/api";
import { t } from "../lib/i18n";

// "How was your experience?": five faces from very bad to excellent, a comment, and the rating sent to POST /api/feedback.
// The faces are the design's pictures (public/destino/face-1.png ... face-5.png); until they are there, icons.
const FACE_ICON = [Angry, Frown, Meh, Smile, Laugh];
const MAX = 500;

function Face({ n, size }) {
  const [broken, setBroken] = useState(false);
  const Icon = FACE_ICON[n - 1];
  return broken
    ? <Icon size={Math.round(size * 0.5)} />
    : <img src={`/destino/face-${n}.png`} alt="" width={size} height={size} onError={() => setBroken(true)} />;
}

export default function FeedbackModal({ open, onClose, lang = "en", session = "" }) {
  const [rating, setRating] = useState(3);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const boxRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    setTimeout(() => boxRef.current && boxRef.current.focus(), 0);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const submit = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await http.post("/feedback", { rating, comment: comment.trim(), lang, session });
      toast.success(t(lang, "thanks"));
      setComment("");
      setRating(3);
      onClose();
    } catch (e) {
      toast.error(t(lang, "feedbackFail"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fb-overlay" onClick={onClose} data-testid="feedback-overlay">
      <div
        className="fb-box" role="dialog" aria-modal="true" aria-labelledby="fb-title" tabIndex={-1} ref={boxRef}
        onClick={(e) => e.stopPropagation()} data-testid="feedback-modal"
      >
        <div className="fb-head">
          <span className="fb-head-icon"><MessageSquareText size={15} /></span>
          <span className="fb-head-title">{t(lang, "feedback")}</span>
          <button type="button" className="fb-close" onClick={onClose} aria-label={t(lang, "close")} data-testid="feedback-close"><X size={18} /></button>
        </div>
        <h3 id="fb-title" className="fb-title">{t(lang, "howWas")}</h3>
        <p className="fb-sub">{t(lang, "feedbackHelp")}</p>
        <div className="fb-faces" role="radiogroup" aria-label={t(lang, "pickRating")}>
          {[1, 2, 3, 4, 5].map((n) => (
            <button
              key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n}: ${t(lang, `r${n}`)}`}
              className={rating === n ? "fb-face on" : "fb-face"} onClick={() => setRating(n)} data-testid={`feedback-face-${n}`}
            >
              <Face n={n} size={rating === n ? 72 : 46} />
              {rating === n && <span className="fb-face-label">{t(lang, `r${n}`)}</span>}
            </button>
          ))}
        </div>
        <textarea
          className="fb-comment" value={comment} maxLength={MAX} placeholder={t(lang, "addComment")}
          onChange={(e) => setComment(e.target.value.slice(0, MAX))} data-testid="feedback-comment"
        />
        <div className="fb-count">{comment.length}/{MAX}</div>
        <button type="button" className="fb-submit" disabled={busy} onClick={submit} data-testid="feedback-submit">
          {t(lang, "submitRating", { n: rating })}
        </button>
      </div>
    </div>
  );
}
