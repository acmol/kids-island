#!/usr/bin/env python3
"""目标 #1018 护栏 B：活体巡检与测试会话物理隔离防串台守卫模块。

2026-12-29 04:31 UTC 线上事故（#1010）复盘表明：
活体巡检（Task #2963）与属主真机复用同一账号（profile_id=1）且未采用独立 client_id/client_secret
隔离会话，直接触发 /api/agent/navigate 与 /api/stage/navigate，造成属主真机关语音游玩被强行切屏。

本模块为所有线上活体巡检脚本、live/testenv E2E 测试及自动化探针提供强制会话隔离原语：
1. 生成带明确隔离前缀（probe-/patrol-/test-/e2e-）的唯一 client_id 与高熵 client_secret；
2. 任何写入/切屏/交互/改题/截图请求发出前必须经 ensure_isolated_stage_payload() 强校验：
   - 严禁缺省 client_id / target_client_id（杜绝无定向广播或回退命中属主手机 active_client_id）；
   - 严禁指向非本巡检会话的在线真实客户端（active_clients 碰撞即抛 ProbeIsolationViolation）；
   - 对 /api/stage/navigate 与 /api/stage/command（含 stage.show / stage.interact）强制要求携带本会话 client_secret。
"""
from __future__ import annotations

import re
import secrets
import time
from typing import Any

# 允许用于巡检/自动化测试的 client_id 隔离前缀
ISOLATED_PROBE_PREFIXES: tuple[str, ...] = ("probe-", "patrol-", "test-", "e2e-")

# 与 backend/app/bridge.py validate_client_id 保持一致
_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{3,80}$")

# 所有涉及舞台切屏/交互/改题/截图的写接口路径模式（需严格会话隔离）
STAGE_WRITE_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^/api/agent/navigate/?$"),
    re.compile(r"^/api/agent/command/?$"),
    re.compile(r"^/api/agent/stage/interact/?$"),
    re.compile(r"^/api/agent/remix/?$"),
    re.compile(r"^/api/agent/screenshot/?$"),
    re.compile(r"^/api/stage/navigate/?$"),
    re.compile(r"^/api/stage/command/?$"),
    re.compile(r"^/api/profiles/\d+/bridge/remix/?$"),
    re.compile(r"^/api/courses/dynamic/lessons/?$"),
)

# 本端直写舞台接口（除了 client_id，还必须校验本 Tab client_secret）
LOCAL_SECRET_REQUIRED_PATHS: tuple[str, ...] = (
    "/api/stage/navigate",
    "/api/stage/command",
)


class ProbeIsolationViolation(ValueError):
    """巡检或测试请求违反会话物理隔离铁律（存在向真实用户端串台风险）时抛出。"""


def is_isolated_client_id(client_id: str | None) -> bool:
    """判断 client_id 是否符合格式规范且带有明确的巡检/测试隔离前缀。"""
    if not isinstance(client_id, str):
        return False
    cid = client_id.strip()
    if not _CLIENT_ID_RE.match(cid):
        return False
    return any(cid.startswith(prefix) for prefix in ISOLATED_PROBE_PREFIXES)


def new_isolated_client_id(prefix: str = "probe") -> str:
    """生成带隔离前缀的唯一 client_id，严禁与生产浏览器 tab 命名空间冲突。"""
    clean_prefix = prefix.strip().rstrip("-")
    norm_prefix = f"{clean_prefix}-"
    if norm_prefix not in ISOLATED_PROBE_PREFIXES:
        raise ProbeIsolationViolation(
            f"非法巡检隔离前缀 {prefix!r}，必须属于 {ISOLATED_PROBE_PREFIXES}"
        )
    ts_ms = int(time.time() * 1000)
    rand = secrets.token_hex(4)
    return f"{norm_prefix}{ts_ms}-{rand}"


def new_isolated_client_secret() -> str:
    """生成巡检/测试会话专属的高熵本端密钥（永不写入日志或响应外泄）。"""
    return secrets.token_hex(16)


def is_stage_write_path(path: str) -> bool:
    """判断请求路径是否属于受隔离约束的舞台写/切屏/代理操控端点。"""
    clean = (path or "").split("?", 1)[0].strip()
    return any(pat.match(clean) for pat in STAGE_WRITE_PATH_PATTERNS)


def ensure_isolated_stage_payload(
    path: str,
    payload: dict[str, Any],
    *,
    own_client_id: str,
    own_client_secret: str | None = None,
    active_clients: list[str] | set[str] | tuple[str, ...] | None = None,
    allow_non_isolated_prefix: bool = False,
) -> dict[str, Any]:
    """在发送舞台写请求前强制校验并规范化会话隔离字段。

    规则：
    1. own_client_id 必须合法；巡检模式下必须以 ISOLATED_PROBE_PREFIXES 开头（除非浏览器 live 页显式传入自身随机 tab clientId 并设 allow_non_isolated_prefix=True）；
    2. active_clients 若提供，其中除 own_client_id 外的其他在线客户端 ID 严禁出现在 payload 中；
    3. 对于所有受控舞台写接口，payload 必须显式指定 client_id（或 /api/stage/command、/api/agent/command 的 target_client_id），且必须严格等于 own_client_id；
    4. 对于 /api/stage/navigate 与 /api/stage/command（涉及 stage.show/stage.interact），必须提供匹配的 own_client_secret。
    """
    if not isinstance(payload, dict):
        raise ProbeIsolationViolation("payload 必须为 dict")

    cid = (own_client_id or "").strip()
    if not _CLIENT_ID_RE.match(cid):
        raise ProbeIsolationViolation(f"own_client_id 非法: {own_client_id!r}")
    if not allow_non_isolated_prefix and not is_isolated_client_id(cid):
        raise ProbeIsolationViolation(
            f"巡检会话 client_id={cid!r} 必须带隔离前缀 {ISOLATED_PROBE_PREFIXES}，防止与真实用户端混淆"
        )

    clean_path = (path or "").split("?", 1)[0].strip()
    out = dict(payload)

    if active_clients:
        other_clients = {str(c).strip() for c in active_clients if str(c).strip() and str(c).strip() != cid}
        for key in ("client_id", "target_client_id"):
            val = out.get(key)
            if isinstance(val, str) and val.strip() in other_clients:
                raise ProbeIsolationViolation(
                    f"禁止跨端串台：{clean_path} 试图将 {key}={val!r} 投递到非本会话活跃端（本会话={cid!r}）"
                )

    if not is_stage_write_path(clean_path):
        return out

    uses_target_field = clean_path in ("/api/stage/command", "/api/agent/command")
    field_name = "target_client_id" if uses_target_field else "client_id"

    req_cid = out.get(field_name)
    if req_cid is None or (isinstance(req_cid, str) and not req_cid.strip()):
        raise ProbeIsolationViolation(
            f"严禁无定向广播：{clean_path} 必须显式携带 {field_name}={cid!r}"
        )
    if str(req_cid).strip() != cid:
        raise ProbeIsolationViolation(
            f"严禁跨端操控：{clean_path} 的 {field_name}={req_cid!r} 与本隔离会话 {cid!r} 不一致"
        )

    if clean_path in LOCAL_SECRET_REQUIRED_PATHS:
        needs_secret = True
        if clean_path == "/api/stage/command":
            cmd = out.get("command")
            op = cmd.get("op") if isinstance(cmd, dict) else None
            needs_secret = op in ("stage.show", "stage.interact")
        if needs_secret:
            sec = out.get("client_secret")
            if not isinstance(sec, str) or not sec.strip():
                raise ProbeIsolationViolation(
                    f"本地舞台写接口 {clean_path} 必须携带本会话 client_secret"
                )
            if own_client_secret and sec.strip() != own_client_secret.strip():
                raise ProbeIsolationViolation(
                    f"{clean_path} 携带的 client_secret 与当前隔离会话不匹配"
                )

    return out
