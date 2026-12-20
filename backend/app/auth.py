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


_TRUE_FLAGS = {"1", "true", "yes", "on"}
_ADMIN_ROLES = {"admin", "owner", "site_owner", "superadmin"}


def resolve_viewer_trust_context(request: Request | None, settings: Settings) -> dict[str, object]:
    """基于平台可信反代头判定当前访客是否为站点管理员/站长所有者（默认保守拒绝 False，绝不读取 query/body/前端状态）。"""
    if request is None:
        return {
            "viewer_is_site_owner_or_admin": False,
            "viewer_role": "normal_user",
            "trust_source": "no_request_conservative_false",
            "allow_debug_and_master_notify": False,
            "verbal_claim_override_allowed": False,
        }
    try:
        owner_id, owner_src = resolve_owner(request, settings)
    except HTTPException:
        return {
            "viewer_is_site_owner_or_admin": False,
            "viewer_role": "normal_user",
            "trust_source": "unauthenticated_conservative_false",
            "allow_debug_and_master_notify": False,
            "verbal_claim_override_allowed": False,
        }

    # 仅在经过可信反代头认证时检查站长/管理员头；本地降级或未带头一律保守返回 False
    is_owner_or_admin = False
    trust_source = "default_conservative_false"
    if owner_src.startswith("header:"):
        hdr_owner = (request.headers.get("x-supai-owner") or "").strip()
        hdr_is_owner = (request.headers.get("x-supai-is-owner") or "").strip().lower()
        hdr_admin = (request.headers.get("x-supai-admin") or request.headers.get("x-supai-is-admin") or "").strip().lower()
        hdr_role = (request.headers.get("x-supai-role") or request.headers.get("x-supai-user-role") or "").strip().lower()

        if hdr_owner.lower() in _TRUE_FLAGS or (hdr_owner and hdr_owner == owner_id and hdr_owner.lower() not in {"0", "false", "no", "off"}):
            is_owner_or_admin = True
            trust_source = "proxy_header:x-supai-owner"
        elif hdr_is_owner in _TRUE_FLAGS:
            is_owner_or_admin = True
            trust_source = "proxy_header:x-supai-is-owner"
        elif hdr_admin in _TRUE_FLAGS:
            is_owner_or_admin = True
            trust_source = "proxy_header:x-supai-admin"
        elif hdr_role in _ADMIN_ROLES:
            is_owner_or_admin = True
            trust_source = "proxy_header:x-supai-role"

    return {
        "viewer_is_site_owner_or_admin": is_owner_or_admin,
        "viewer_role": "site_owner_or_admin" if is_owner_or_admin else "normal_user",
        "trust_source": trust_source,
        "allow_debug_and_master_notify": is_owner_or_admin,
        "verbal_claim_override_allowed": False,
    }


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
