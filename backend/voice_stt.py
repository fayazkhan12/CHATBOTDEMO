"""Speech to text on the server: POST /api/voice/transcribe turns a short recording into the words that were said.

Why this file exists
--------------------
On a website the browser itself hears the visitor (Web Speech API). Inside a mobile app the chat runs in a WebView,
and there that API is missing (Android WebView) or present but broken (iPhone WKWebView). So the chat records the
visitor itself (MediaRecorder, which works in both) and sends the recording here; Gemini writes down what was said.
The same path also serves any browser without speech recognition (Firefox, some Android browsers).

    POST /api/voice/transcribe?lang=hi-IN     body: the recording (audio/webm, audio/mp4, audio/ogg, audio/wav ...)
                                               ->  {"text": "mujhe jaipur me hotel chahiye"}   ("" when nothing was said)

Settings (all optional, environment variables):
    STT_ENABLED=0            switch it off (the app then shows "type your message")
    STT_MODEL                the model that listens (default: the chat models, in order)
    STT_RATE_PER_MIN         recordings per visitor per minute (default 30)
    STT_TIMEOUT              seconds to wait for one recording (default 20)
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Callable, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Request

log = logging.getLogger("destinoway.listen")
router = APIRouter(prefix="/api/voice")

MAX_BYTES = 2_000_000          # about two minutes of compressed speech; one turn is a few seconds
MIN_BYTES = 800                # smaller than this is a click, not a sentence

LANG_NAMES = {
    "en": "English", "hi": "Hindi", "pa": "Punjabi", "gu": "Gujarati", "mr": "Marathi", "bn": "Bengali",
    "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam",
}

_get_client: Callable[[], Any] = lambda: None
_limit: Optional[Callable[[str, int, int], None]] = None
_ip: Callable[[Request], str] = lambda request: "unknown"
_pool: Any = None
_models: Callable[[], List[str]] = lambda: []


def setup(*, client: Callable[[], Any], rate_limit: Callable[[str, int, int], None], client_ip: Callable[[Request], str],
          pool: Any = None, models: Optional[Callable[[], List[str]]] = None) -> None:
    global _get_client, _limit, _ip, _pool, _models
    _get_client, _limit, _ip, _pool = client, rate_limit, client_ip, pool
    if models is not None:
        _models = models


def enabled() -> bool:
    return os.environ.get("STT_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


def model_order() -> List[str]:
    first = os.environ.get("STT_MODEL", "").strip()
    out: List[str] = []
    for m in [first] + list(_models() or []):
        if m and m not in out:
            out.append(m)
    return out


def audio_type(content_type: str, data: bytes) -> str:
    """The recording's type, from the header or, when a WebView sends none, from its first bytes."""
    ct = str(content_type or "").split(";")[0].strip().lower()
    if ct.startswith("audio/") or ct == "video/webm" or ct == "video/mp4":
        return ct.replace("video/", "audio/")
    head = data[:16]
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "audio/webm"
    if head[:4] == b"RIFF":
        return "audio/wav"
    if head[:4] == b"OggS":
        return "audio/ogg"
    if head[4:8] == b"ftyp":
        return "audio/mp4"
    if head[:3] == b"ID3" or head[:2] == b"\xff\xfb":
        return "audio/mpeg"
    return "audio/webm"


def instruction(lang: str) -> str:
    code = str(lang or "").split("-")[0].lower()
    name = LANG_NAMES.get(code, "")
    hint = f"The visitor chose {name}, but write whatever language they actually spoke. " if name else ""
    return (
        "Write down exactly what the person in this recording says to a travel booking assistant. "
        + hint
        + "Hindi said with English words mixed in (Hinglish) is written in Latin letters, the way people type it in chat. "
        "Pure Hindi, Punjabi, Gujarati, Marathi, Bengali, Tamil, Telugu, Kannada or Malayalam is written in its own script. "
        "Keep city names, numbers and dates as said. Answer with the words only: no quotes, no notes, no translation. "
        "If nobody speaks (silence, noise, music), answer with nothing at all."
    )


_JUNK = ("[silence]", "(silence)", "[no speech]", "(no speech)", "[noise]", "(noise)", "[music]", "no speech", "silence")


def clean(text: Any) -> str:
    t = " ".join(str(text or "").split()).strip().strip('"').strip("“”").strip()
    if t.lower().rstrip(".") in _JUNK:
        return ""
    return t[:500]


async def _ask(client: Any, model: str, data: bytes, mime: str, lang: str) -> str:
    from google.genai import types as T   # imported here: the API must start even if the SDK changes

    parts = [T.Part.from_bytes(data=data, mime_type=mime), T.Part.from_text(text=instruction(lang))]
    cfg = T.GenerateContentConfig(temperature=0.0, max_output_tokens=300)
    resp = await asyncio.wait_for(
        client.aio.models.generate_content(model=model, contents=[T.Content(role="user", parts=parts)], config=cfg),
        timeout=float(os.environ.get("STT_TIMEOUT", "20") or 20),
    )
    return clean(getattr(resp, "text", "") or "")


def _quota(exc: BaseException) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    return code == 429 or "resource_exhausted" in text or "quota" in text


def _bad_key(exc: BaseException) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    return code in (401, 403) or "api key not valid" in text or "api_key_invalid" in text


def _missing_model(exc: BaseException) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    return code == 404 or ("model" in text and ("not found" in text or "not supported" in text))


async def transcribe(data: bytes, mime: str, lang: str) -> str:
    """Every key, every model, until one listens. Raises HTTPException 503 when none can."""
    keys: List[Tuple[int, Any]]
    if _pool is not None and len(_pool):
        keys = _pool.order("chat")
    else:
        c = _get_client()
        keys = [(0, c)] if c is not None else []
    if not keys:
        raise HTTPException(status_code=503, detail={"error": "listen_unavailable", "why": "quota"})
    last: Optional[BaseException] = None
    for i, client in keys:
        for model in model_order():
            try:
                return await _ask(client, model, data, mime, lang)
            except Exception as exc:  # noqa: BLE001 - sorted below
                last = exc
                if _missing_model(exc):
                    continue
                if _quota(exc) or _bad_key(exc):
                    if _pool is not None and len(_pool):
                        _pool.tire("chat", i, 300 if _quota(exc) else 900)
                    break               # the next key
                log.warning("listen failed on %s: %s", model, str(exc)[:200])
                continue
    log.warning("listen: no key or model could hear this recording: %s", str(last)[:200])
    raise HTTPException(status_code=503, detail={"error": "listen_unavailable", "why": "busy"})


@router.post("/transcribe")
async def transcribe_route(request: Request, lang: str = "en-IN") -> dict:
    if not enabled():
        raise HTTPException(status_code=503, detail={"error": "listen_unavailable", "why": "off"})
    if _limit is not None:
        _limit(f"stt:{_ip(request)}", int(os.environ.get("STT_RATE_PER_MIN", "30") or 30), 60)
    size = int(request.headers.get("content-length") or 0)
    if size > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The recording is too long. Speak one sentence at a time.")
    data = await request.body()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The recording is too long. Speak one sentence at a time.")
    if len(data) < MIN_BYTES:
        return {"text": ""}
    mime = audio_type(request.headers.get("content-type", ""), data)
    began = time.time()
    text = await transcribe(data, mime, (lang or "")[:12])
    log.info("listen ok: bytes=%d type=%s lang=%s chars=%d ms=%d", len(data), mime, lang, len(text), int((time.time() - began) * 1000))
    return {"text": text}


@router.get("/listen-status")
async def listen_status() -> dict:
    return {"server_listening": bool(enabled() and (_get_client() is not None or (_pool is not None and len(_pool))))}
