import { useState } from "react";
import { Bot } from "lucide-react";

// Destino AI's robot. The picture comes from the design (public/destino/mascot.png); until it is there, a robot icon.
export const MASCOT_SRC = "/destino/mascot.png";

export default function Mascot({ size = 40, className = "" }) {
  const [broken, setBroken] = useState(false);
  return (
    <span className={`destino-mascot ${className}`} style={{ width: size, height: size }} aria-hidden="true">
      {broken
        ? <Bot size={Math.round(size * 0.55)} />
        : <img src={MASCOT_SRC} alt="" onError={() => setBroken(true)} />}
    </span>
  );
}
