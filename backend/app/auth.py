"""身份识别（/_supai/whoami 降级）与家长算术锁。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import random
import re
import time

from fastapi import HTTPException, Request

from .config import Settings

OWNER_RE = re.compile(r"^[\w.@:+-]{1,128}$")
LOCAL_OWNER = "local_owner"


def resolve_owner(request: Request, settings: Settings) -> tuple[str, str]:
    """返回 (owner_id, source)。身份头存在则用它；否则仅在允许时降级为 local_owner。"""
    for h in settings.whoami_headers:
        v = request.headers.get(h, "").strip()
        if v:
            if not OWNER_RE.match(v):
                raise HTTPException(400, "非法的访客身份")
            return v, f"header:{h}"
    if settings.allow_local_owner:
        return LOCAL_OWNER, "local_fallback"
    raise HTTPException(401, "未识别访客身份")


def _sign(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def _pack(secret: str, data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode() + "." + _sign(secret, raw)


def _unpack(secret: str, token: str) -> dict | None:
    try:
        b64, sig = token.rsplit(".", 1)
        raw = base64.urlsafe_b64decode(b64.encode())
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(sig, _sign(secret, raw)):
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def new_challenge(settings: Settings, owner: str, rng: random.Random | None = None, now: float | None = None) -> dict:
    """乘法算术题（孩子认不全的两位数乘一位数）；答案只存在于签名令牌里，服务端无状态。"""
    rng = rng or random.SystemRandom()
    a, b = rng.randint(12, 19), rng.randint(3, 9)
    exp = int((now if now is not None else time.time()) + settings.challenge_ttl_sec)
    token = _pack(settings.secret, {"t": "ch", "o": owner, "ans": a * b, "exp": exp, "n": rng.random()})
    return {"challenge": token, "question": f"{a} × {b} = ?", "expires_in": settings.challenge_ttl_sec}


def solve_challenge(settings: Settings, owner: str, token: str, answer: int, now: float | None = None) -> str | None:
    now = now if now is not None else time.time()
    d = _unpack(settings.secret, token)
    if not d or d.get("t") != "ch" or d.get("o") != owner or d.get("exp", 0) < now or d.get("ans") != answer:
        return None
    return _pack(settings.secret, {"t": "pt", "o": owner, "exp": int(now + settings.parent_token_ttl_sec)})


def check_parent_token(settings: Settings, owner: str, token: str | None, now: float | None = None) -> bool:
    if not token:
        return False
    d = _unpack(settings.secret, token)
    return bool(d and d.get("t") == "pt" and d.get("o") == owner
                and d.get("exp", 0) >= (now if now is not None else time.time()))
