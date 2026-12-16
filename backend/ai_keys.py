"""When one AI key runs out of its limit, the next one takes over by itself.

Gemini keys (chat and voice): GEMINI_API_KEY plus any in GEMINI_API_KEYS (comma separated). A key that answers 429
(limit reached) rests for a while for that job only (chat or voice: Google counts them apart) and the next key is used;
it comes back by itself after the rest. Several keys keep the SAME voice (Kore) when one key's limit is reached.

Groq (chat only, the last step): GROQ_API_KEY, model GROQ_MODEL (default openai/gpt-oss-120b). Used only when every Gemini
key and model failed for a reply. It is not used for the voice: it has no Indian-language voice, and a different voice would
change the sound of the chat.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

log = logging.getLogger("destinoway.aikeys")


def _split(value: str) -> List[str]:
    return [k.strip() for k in str(value or "").replace("\n", ",").split(",") if k.strip()]


def is_quota(exc: BaseException) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    return code == 429 or "resource_exhausted" in text or "quota" in text or "rate limit" in text


def is_key_problem(exc: BaseException) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    return code in (401, 403) or "api key not valid" in text or "api_key_invalid" in text


class KeyPool:
    def __init__(self, keys: List[str], make: Any):
        seen: List[str] = []
        for k in keys:
            if k and k not in seen:
                seen.append(k)
        self.keys = seen
        self.clients = [make(k) for k in seen]
        self.rest: Dict[Tuple[str, int], float] = {}      # (job, key number) -> resting until

    def __len__(self) -> int:
        return len(self.clients)

    def order(self, job: str) -> List[Tuple[int, Any]]:
        """The keys to try for `job`, in order: rested ones first (as configured), resting ones never."""
        now = time.time()
        return [(i, c) for i, c in enumerate(self.clients) if self.rest.get((job, i), 0) <= now]

    def first(self, job: str) -> Optional[Any]:
        ready = self.order(job)
        return ready[0][1] if ready else (self.clients[0] if self.clients else None)

    def tire(self, job: str, i: int, seconds: float) -> None:
        self.rest[(job, i)] = time.time() + max(5.0, seconds)
        left = len(self.order(job))
        log.warning("AI key #%d reached its %s limit; resting %ds, %d other key(s) ready", i + 1, job, int(seconds), left)

    def all_resting_for(self, job: str) -> float:
        """Seconds until a key is ready again for `job` (0 when one is ready now)."""
        if not self.clients or self.order(job):
            return 0.0
        return max(0.0, min(self.rest.get((job, i), 0) for i in range(len(self.clients))) - time.time())


def gemini_keys() -> List[str]:
    return _split(os.environ.get("GEMINI_API_KEY", "")) + _split(os.environ.get("GEMINI_API_KEYS", ""))


# ------------------------------------------------------------------------------------------------ Groq, the last step for chat
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def groq_ready() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


def _messages(contents: list, system_text: str) -> List[Dict[str, str]]:
    msgs = [{"role": "system", "content": system_text}]
    for c in contents or []:
        role = getattr(c, "role", None) or (c.get("role") if isinstance(c, dict) else "user")
        parts = getattr(c, "parts", None) or (c.get("parts") if isinstance(c, dict) else []) or []
        text = "".join(str(getattr(p, "text", None) or (p.get("text") if isinstance(p, dict) else "") or "") for p in parts)
        if text:
            msgs.append({"role": "assistant" if role == "model" else "user", "content": text})
    return msgs


async def groq_reply(contents: list, system_text: str, *, timeout: float = 25.0) -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return ""
    body = {"model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"), "messages": _messages(contents, system_text),
            "temperature": 0.5, "max_completion_tokens": 1500}
    if "gpt-oss" in body["model"]:
        body["reasoning_effort"] = "low"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=6.0)) as c:
            r = await c.post(GROQ_URL, json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code != 200:
            log.warning("Groq answered %s", r.status_code)
            return ""
        data = r.json()
        return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Groq failed: %s", type(exc).__name__)
        return ""
