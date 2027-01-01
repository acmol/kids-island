"""状态注入桥核心（architecture §4.2 + 平台 #699 契约对齐）。

职责：
1. 维护按档案隔离的 <8KB 结构化前端/HTML 状态快照，自动剥离敏感字段（Cookie/Token/家长锁等）。
2. 多浏览器标签页 client_id 活跃仲裁：开启语音通话的可见端优先成为 active_client_id，防多端打架。
3. 按需单张压缩截图通道：仅在显式请求后接受单张压缩图（带冷却与真图魔数校验，绝不高频截图）。
4. 脱敏诊断日志环形缓冲：记录每次静默同步、黄金节点触发、按需截图与同路降级依据，便于排障。
"""
from __future__ import annotations

import base64
import hmac
import json
import re
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

SENSITIVE_KEY_RE = re.compile(
    r"(cookie|token|secret|password|passwd|authorization|auth_header|parent_lock|challenge|session_id|api_key)",
    re.IGNORECASE,
)
SENSITIVE_VAL_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-+/=]{8,}|supai_session=[^;\s]+|X-Supai-Token\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{4,64}$")
LONE_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")


def strip_lone_surrogates(value: Any, *, _depth: int = 0) -> Any:
    """递归移除 UTF-16 孤立代理码点（如前端 JS .slice() 截断 emoji 留下的 \\ud83d），防止 UTF-8 编码报 422。"""
    if _depth > 10:
        return value
    if isinstance(value, str):
        return LONE_SURROGATE_RE.sub("", value)
    if isinstance(value, dict):
        return {
            (LONE_SURROGATE_RE.sub("", k) if isinstance(k, str) else k): strip_lone_surrogates(v, _depth=_depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [strip_lone_surrogates(x, _depth=_depth + 1) for x in value]
    return value

ALLOWED_SHOT_MIMES = {"image/jpeg", "image/webp", "image/png"}
MAX_RECENT_ACTIONS = 20
GOLDEN_SIGNALS = {
    "lesson.completed": "golden_complete",
    "stage.wrong": "golden_stuck_wrong",
    "stage.idle": "golden_stuck_idle",
    "child.speak": "golden_child_speak",
    "eyecare.reached": "golden_eyecare",
}


def sanitize_value(value: Any, *, depth: int = 0) -> Any:
    """递归清洗敏感键名与敏感凭证片段，保证快照与诊断日志绝不泄露密钥/Cookie/家长锁。"""
    if depth > 6:
        return None
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            ks = str(k)
            if SENSITIVE_KEY_RE.search(ks):
                continue
            cleaned[ks[:64]] = sanitize_value(v, depth=depth + 1)
        return cleaned
    if isinstance(value, list):
        return [sanitize_value(item, depth=depth + 1) for item in value[:30]]
    if isinstance(value, str):
        text = LONE_SURROGATE_RE.sub("", value)
        text = SENSITIVE_VAL_RE.sub("[REDACTED]", text)
        return text[:1024]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:256]


def validate_client_id(client_id: str | None) -> str | None:
    if not client_id:
        return None
    cid = client_id.strip()
    if not CLIENT_ID_RE.match(cid):
        raise ValueError("非法的 client_id 格式")
    return cid


def serialized_size(obj: Any) -> int:
    return len(json.dumps(strip_lone_surrogates(obj), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def check_image_magic(mime: str, raw: bytes) -> bool:
    """校验真图片魔数，严格拒绝 SVG/HTML 伪装成图片。"""
    if mime == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


@dataclass
class ClientSession:
    client_id: str
    visibility: str = "visible"  # visible | hidden
    voice_active: bool = False
    voice_reported: bool = False
    voice_explicit_off: bool | None = None
    voice_seq: int = 0
    client_secret: str | None = None
    viewport: dict[str, int] = field(default_factory=dict)
    stage_token: int = 0
    last_seen: float = field(default_factory=time.time)

    def to_dict(self, active: bool = False) -> dict[str, Any]:
        return {
            "client_id": self.client_id,
            "visibility": self.visibility,
            "voice_active": self.voice_active,
            "voice_reported": self.voice_reported,
            "voice_explicit_off": self.voice_explicit_off,
            "viewport": dict(self.viewport),
            "stage_token": self.stage_token,
            "last_seen": round(self.last_seen, 3),
            "active": active,
        }


@dataclass
class ScreenshotRequest:
    request_id: str
    reason: str
    requested_by: str
    target_client_id: str | None
    max_bytes: int
    created_at: float
    fulfilled: bool = False


@dataclass
class ScreenshotRecord:
    request_id: str
    client_id: str
    mime: str
    size_bytes: int
    width: int
    height: int
    data_url: str
    captured_at: float

    def meta(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "client_id": self.client_id,
            "mime": self.mime,
            "size_bytes": self.size_bytes,
            "width": self.width,
            "height": self.height,
            "captured_at": round(self.captured_at, 3),
        }


@dataclass
class _ProfileBridge:
    clients: dict[str, ClientSession] = field(default_factory=dict)
    snapshot: dict[str, Any] = field(default_factory=dict)
    snapshot_bytes: int = 0
    last_sync_at: float = 0.0
    sync_count: int = 0
    recent_actions: deque = field(default_factory=lambda: deque(maxlen=MAX_RECENT_ACTIONS))
    pending_shot: ScreenshotRequest | None = None
    last_shot_req_at: float = 0.0
    latest_shot: ScreenshotRecord | None = None
    shot_count: int = 0
    post_clear_choices: dict[str, Any] | None = None
    logs: deque = field(default_factory=lambda: deque(maxlen=50))


class StateBridge:
    """线程安全的状态注入桥：每个档案独立维护客户端会话、精简状态快照、按需截图与诊断日志。"""

    def __init__(
        self,
        *,
        max_snapshot_bytes: int = 8 * 1024,
        screenshot_cooldown_sec: int = 10,
        screenshot_max_bytes: int = 200 * 1024,
        client_ttl_sec: int = 180,
    ):
        self.max_snapshot_bytes = max_snapshot_bytes
        self.screenshot_cooldown_sec = screenshot_cooldown_sec
        self.screenshot_max_bytes = screenshot_max_bytes
        self.client_ttl_sec = client_ttl_sec
        self._lock = threading.Lock()
        self._profiles: dict[int, _ProfileBridge] = {}

    def _get(self, pid: int) -> _ProfileBridge:
        pb = self._profiles.get(pid)
        if pb is None:
            pb = self._profiles[pid] = _ProfileBridge()
        return pb

    def _prune_clients(self, pb: _ProfileBridge, now: float) -> None:
        stale = [cid for cid, c in pb.clients.items() if now - c.last_seen > self.client_ttl_sec]
        for cid in stale:
            pb.clients.pop(cid, None)

    def _elect_active(self, pb: _ProfileBridge, now: float) -> str | None:
        """多端活跃仲裁：开启语音通话的可见端 > 开启语音通话端 > 可见端 > 最近活跃端。"""
        self._prune_clients(pb, now)
        if not pb.clients:
            return None

        def rank(c: ClientSession) -> tuple[int, int, float]:
            return (1 if c.voice_active else 0, 1 if c.visibility == "visible" else 0, c.last_seen)

        best = max(pb.clients.values(), key=rank)
        return best.client_id

    def sync_state(
        self,
        pid: int,
        *,
        client_id: str,
        visibility: str = "visible",
        voice_active: bool | None = None,
        voice_explicit_off: bool | None = None,
        client_seq: int | None = None,
        reason: str = "periodic",
        snapshot: dict[str, Any] | None = None,
        recent_actions: list[dict[str, Any]] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        cid = validate_client_id(client_id)
        assert cid is not None
        ts = now if now is not None else time.time()
        vis = "hidden" if visibility == "hidden" else "visible"
        voice_reported = voice_active is not None
        voice_on = bool(voice_active) if voice_reported else False
        raw_snap = snapshot if isinstance(snapshot, dict) else {}
        if serialized_size(raw_snap) > self.max_snapshot_bytes:
            raise ValueError(f"状态快照超过 {self.max_snapshot_bytes} 字节上限")
        cleaned = sanitize_value(raw_snap)
        if not isinstance(cleaned, dict):
            cleaned = {}

        if isinstance(recent_actions, list):
            clean_actions = [sanitize_value(a) for a in recent_actions[-MAX_RECENT_ACTIONS:] if isinstance(a, dict)]
            cleaned["recent_actions"] = clean_actions[-MAX_RECENT_ACTIONS:]
        elif isinstance(cleaned.get("recent_actions"), list):
            cleaned["recent_actions"] = [a for a in cleaned["recent_actions"][-MAX_RECENT_ACTIONS:] if isinstance(a, dict)]

        cleaned["client_id"] = cid
        cleaned["visibility"] = vis
        cleaned["voice_active"] = voice_on
        cleaned["sync_reason"] = str(reason or "periodic")[:32]
        cleaned["updated_at"] = round(ts, 3)

        size_bytes = serialized_size(cleaned)
        if size_bytes > self.max_snapshot_bytes and isinstance(cleaned.get("recent_actions"), list):
            for lim in (10, 5, 3):
                cleaned["recent_actions"] = cleaned["recent_actions"][-lim:]
                size_bytes = serialized_size(cleaned)
                if size_bytes <= self.max_snapshot_bytes:
                    break
        if size_bytes > self.max_snapshot_bytes:
            raise ValueError(f"状态快照超过 {self.max_snapshot_bytes} 字节上限")

        with self._lock:
            pb = self._get(pid)
            vp = cleaned.get("viewport") if isinstance(cleaned.get("viewport"), dict) else {}
            prev_cs = pb.clients.get(cid)
            st_tok = int(cleaned.get("stage_token") or 0) if str(cleaned.get("stage_token") or "0").isdigit() else 0
            seq_in = int(client_seq) if isinstance(client_seq, int) and client_seq > 0 else 0
            stale_voice_ignored = False
            if prev_cs is not None and seq_in > 0 and prev_cs.voice_seq > 0 and seq_in < prev_cs.voice_seq:
                stale_voice_ignored = True
                eff_voice_on = prev_cs.voice_active
                eff_voice_reported = prev_cs.voice_reported
                eff_voice_explicit_off = prev_cs.voice_explicit_off
                eff_voice_seq = prev_cs.voice_seq
                cleaned["voice_active"] = eff_voice_on
            else:
                eff_voice_on = voice_on
                eff_voice_reported = voice_reported
                eff_voice_explicit_off = voice_explicit_off
                eff_voice_seq = max(prev_cs.voice_seq if prev_cs else 0, seq_in)
            pb.clients[cid] = ClientSession(
                client_id=cid,
                visibility=vis,
                voice_active=eff_voice_on,
                voice_reported=eff_voice_reported,
                voice_explicit_off=eff_voice_explicit_off,
                voice_seq=eff_voice_seq,
                client_secret=prev_cs.client_secret if prev_cs else None,
                viewport={k: int(v) for k, v in vp.items() if k in ("width", "height") and isinstance(v, (int, float))},
                stage_token=st_tok,
                last_seen=ts,
            )
            active_id = self._elect_active(pb, ts)
            # 只有当前活跃端或尚无快照时更新主快照，避免后台隐藏标签页覆盖前台视野
            if active_id == cid or not pb.snapshot:
                pb.snapshot = cleaned
                pb.snapshot_bytes = size_bytes
            if cleaned.get("post_clear_dismissed") is True or cleaned.get("sync_reason") == "post_clear_dismissed":
                pb.post_clear_choices = None
            pb.last_sync_at = ts
            pb.sync_count += 1
            if isinstance(cleaned.get("recent_actions"), list):
                pb.recent_actions.clear()
                for act in cleaned["recent_actions"][-MAX_RECENT_ACTIONS:]:
                    pb.recent_actions.append(act)
            pb.logs.append({
                "ts": round(ts, 3),
                "kind": "sync",
                "signal": "stage.sync",
                "trigger_type": f"silent:{cleaned['sync_reason']}",
                "client_id": cid,
                "active_client_id": active_id,
                "payload_bytes": size_bytes,
                "outcome": "synced",
                "command_ops": [],
            })
            return {
                "ok": True,
                "silent": True,
                "client_id": cid,
                "active_client_id": active_id,
                "is_active": active_id == cid,
                "snapshot_bytes": size_bytes,
                "sync_count": pb.sync_count,
                "stale_voice_ignored": stale_voice_ignored,
                "snapshot": dict(pb.snapshot),
            }

    def bind_client_secret(self, pid: int, client_id: str, secret: str | None, *, now: float | None = None) -> None:
        if not secret or not isinstance(secret, str):
            return
        sec = secret.strip()
        if len(sec) < 8 or len(sec) > 128:
            return
        cid = validate_client_id(client_id)
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._get(pid)
            cs = pb.clients.get(cid)
            if cs is None:
                pb.clients[cid] = ClientSession(client_id=cid, client_secret=sec, last_seen=ts)
            elif not cs.client_secret:
                cs.client_secret = sec

    def verify_client_secret(self, pid: int, client_id: str, secret: str | None) -> tuple[bool, bool]:
        """返回 (该 client_id 是否已绑定本地 Tab 密钥, 请求携带密钥是否匹配)。"""
        with self._lock:
            cs = self._get(pid).clients.get(client_id)
            if cs is None or not cs.client_secret:
                return (False, False)
            if not secret or not isinstance(secret, str):
                return (True, False)
            return (True, hmac.compare_digest(cs.client_secret, secret.strip()))

    def record_action(self, pid: int, action: dict[str, Any], now: float | None = None) -> None:
        ts = now if now is not None else time.time()
        clean = sanitize_value(action)
        if not isinstance(clean, dict):
            return
        clean.setdefault("ts", round(ts, 3))
        with self._lock:
            self._get(pid).recent_actions.append(clean)

    def set_post_clear_choices(self, pid: int, choices: dict[str, Any] | None) -> None:
        clean = sanitize_value(choices) if isinstance(choices, dict) else None
        with self._lock:
            self._get(pid).post_clear_choices = clean if isinstance(clean, dict) and clean.get("items") else None

    def clear_post_clear_choices(self, pid: int) -> None:
        with self._lock:
            self._get(pid).post_clear_choices = None

    def build_context(
        self,
        pid: int,
        *,
        base: dict[str, Any],
        client_id: str | None = None,
        inline_snapshot: dict[str, Any] | None = None,
        recent_actions: list[dict[str, Any]] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """构造严格 <8KB、已脱敏的 AI 注入上下文，合并实时快照与最近 3 步操作。"""
        ts = now if now is not None else time.time()
        cid = validate_client_id(client_id) if client_id else None
        if inline_snapshot is not None:
            if not isinstance(inline_snapshot, dict) or serialized_size(inline_snapshot) > self.max_snapshot_bytes:
                raise ValueError(f"附带状态快照超过 {self.max_snapshot_bytes} 字节上限")
        with self._lock:
            pb = self._get(pid)
            if cid and cid in pb.clients:
                pb.clients[cid].last_seen = ts
            active_id = self._elect_active(pb, ts)
            snap = dict(pb.snapshot)
            if isinstance(inline_snapshot, dict):
                snap.update(sanitize_value(inline_snapshot))
                pb.snapshot = snap
                pb.snapshot_bytes = serialized_size(snap)
            actions = list(pb.recent_actions)[-MAX_RECENT_ACTIONS:]
            if isinstance(recent_actions, list) and recent_actions:
                actions = [sanitize_value(a) for a in recent_actions[-MAX_RECENT_ACTIONS:] if isinstance(a, dict)]
                pb.recent_actions.clear()
                for a in actions:
                    pb.recent_actions.append(a)
        ctx = sanitize_value(base)
        if not isinstance(ctx, dict):
            ctx = {}
        ctx["client_id"] = cid or active_id
        ctx["active_client_id"] = active_id
        ctx["snapshot"] = snap
        ctx["recent_actions"] = actions[-MAX_RECENT_ACTIONS:]
        # 确保最终注入给 AI 的总上下文仍严格 <8KB
        if serialized_size(ctx) > self.max_snapshot_bytes:
            ctx["recent_actions"] = actions[-8:]
            snap_trim = dict(snap)
            if isinstance(snap_trim.get("stage_html_summary"), str):
                snap_trim["stage_html_summary"] = snap_trim["stage_html_summary"][:200]
            if isinstance(snap_trim.get("recent_actions"), list):
                snap_trim["recent_actions"] = snap_trim["recent_actions"][-5:]
            ctx["snapshot"] = snap_trim
            if serialized_size(ctx) > self.max_snapshot_bytes:
                ctx["recent_actions"] = actions[-3:]
                ctx["snapshot"] = {
                    k: snap_trim.get(k)
                    for k in ("stage_kind", "template", "lesson_id", "lesson_title", "domain", "scene", "visibility", "voice_active")
                    if k in snap_trim
                }
        return ctx

    def active_client(self, pid: int, now: float | None = None) -> str | None:
        ts = now if now is not None else time.time()
        with self._lock:
            return self._elect_active(self._get(pid), ts)

    def touch_client(self, pid: int, client_id: str | None, *, now: float | None = None) -> bool:
        """SSE 建连/心跳或 /stage/events 轮询续活客户端 last_seen，防止首页长停超 TTL 失活。
        严格保留已有 voice_active / voice_explicit_off / client_secret，绝不绕过关闭 AI 通话与隔离门禁。"""
        if not client_id:
            return False
        cid = validate_client_id(client_id)
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._get(pid)
            cs = pb.clients.get(cid)
            if cs is not None:
                cs.last_seen = max(cs.last_seen, ts)
                return True
            pb.clients[cid] = ClientSession(
                client_id=cid,
                visibility="visible",
                voice_active=False,
                voice_reported=False,
                voice_explicit_off=False,
                last_seen=ts,
            )
            return True

    def client_liveness(self, pid: int, client_id: str | None = None, now: float | None = None) -> dict[str, Any]:
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._get(pid)
            active_id = self._elect_active(pb, ts)
            clients = [
                {
                    "client_id": c.client_id,
                    "updated_at": c.last_seen,
                    "last_seen_ms": max(0, int(round((ts - c.last_seen) * 1000))),
                    "alive": (ts - c.last_seen) <= self.client_ttl_sec,
                    "visibility": c.visibility,
                    "call_active": c.voice_active,
                }
                for c in pb.clients.values()
            ]
            req_info = next((c for c in clients if client_id and c["client_id"] == client_id), None)
            active_info = next((c for c in clients if c["client_id"] == active_id), None)
            return {
                "active_client_id": active_id,
                "active": active_info,
                "requested": req_info,
                "clients": clients,
            }

    def is_voice_explicitly_off(
        self,
        pid: int,
        client_id: str | None = None,
        now: float | None = None,
        *,
        strict_explicit: bool = False,
    ) -> bool:
        """判断目标端/活跃端是否已关闭语音通话（#972 / #1010）。
        strict_explicit=True 用于远端切屏门禁：若客户端显式上报了 voice_explicit_off，以该布尔值为准；
        若客户端未传 voice_explicit_off（如直接调接口的后端单测），退化为 voice_reported and not voice_active。
        """
        ts = now if now is not None else time.time()
        cid = validate_client_id(client_id) if client_id else None
        with self._lock:
            pb = self._get(pid)
            active_id = self._elect_active(pb, ts)
            sess = pb.clients.get(cid) if cid else None
            if sess is None and active_id:
                sess = pb.clients.get(active_id)
            if sess is None:
                return False
            if strict_explicit and sess.voice_explicit_off is not None:
                return bool(sess.voice_explicit_off)
            return bool(sess.voice_reported and not sess.voice_active)

    def alive_client_count(self, pid: int, now: float | None = None) -> int:
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._get(pid)
            self._prune_clients(pb, ts)
            return len(pb.clients)

    def detach_client_from_profiles(
        self,
        profile_ids: list[int] | set[int],
        client_id: str | None,
        *,
        keep_pid: int,
        migrate_state_if_missing: bool = False,
        now: float | None = None,
    ) -> bool:
        """同属主多孩切档时，将 client_id 从旧档案原子摘除，杜绝旧档案滞留僵尸端与过期语音/家长区快照（#1142）。"""
        if not client_id:
            return False
        cid = validate_client_id(client_id)
        if not cid:
            return False
        ts = now if now is not None else time.time()
        removed = False
        migrated: ClientSession | None = None
        with self._lock:
            for other_pid in profile_ids:
                if other_pid == keep_pid:
                    continue
                pb_old = self._profiles.get(other_pid)
                if pb_old is None:
                    continue
                old_cs = pb_old.clients.pop(cid, None)
                if old_cs is not None:
                    removed = True
                    if migrated is None or old_cs.last_seen >= migrated.last_seen:
                        migrated = old_cs
                    if isinstance(pb_old.snapshot, dict) and pb_old.snapshot.get("client_id") == cid:
                        pb_old.snapshot = {}
            if migrated is not None:
                pb_keep = self._get(keep_pid)
                cur = pb_keep.clients.get(cid)
                if cur is None and migrate_state_if_missing:
                    pb_keep.clients[cid] = ClientSession(
                        client_id=cid,
                        visibility=migrated.visibility,
                        voice_active=migrated.voice_active,
                        voice_reported=migrated.voice_reported,
                        voice_explicit_off=migrated.voice_explicit_off,
                        voice_seq=migrated.voice_seq,
                        client_secret=migrated.client_secret,
                        viewport=dict(migrated.viewport),
                        stage_token=0,
                        last_seen=max(migrated.last_seen, ts),
                    )
                elif cur is not None and not cur.client_secret and migrated.client_secret:
                    cur.client_secret = migrated.client_secret
        return removed

    def pick_most_active_profile(
        self,
        profile_ids: list[int],
        *,
        now: float | None = None,
    ) -> tuple[int | None, str | None]:
        """在同属主多个孩子档案中，选举当前存活且最活跃浏览器客户端所在的 (profile_id, client_id)（#1142）。"""
        ts = now if now is not None else time.time()
        best_key: tuple[int, int, float] | None = None
        best_pair: tuple[int | None, str | None] = (None, None)
        with self._lock:
            for pid in profile_ids:
                pb = self._profiles.get(pid)
                if pb is None:
                    continue
                self._prune_clients(pb, ts)
                for c in pb.clients.values():
                    voice_on = 1 if (c.voice_active and c.voice_explicit_off is not True) else 0
                    vis_on = 1 if c.visibility == "visible" else 0
                    key = (voice_on, vis_on, c.last_seen)
                    if best_key is None or key > best_key:
                        best_key = key
                        best_pair = (pid, c.client_id)
        return best_pair

    def record_client_voice(
        self,
        pid: int,
        client_id: str | None,
        voice_active: bool | None,
        now: float | None = None,
        *,
        voice_explicit_off: bool | None = None,
        client_seq: int | None = None,
    ) -> bool:
        """同步记录客户端最近一次上报的语音开关状态，确保先 navigate 后 sync 时也不漏判关语音门禁（#1010 / #1142）。"""
        if not client_id or (voice_active is None and voice_explicit_off is None):
            return False
        cid = validate_client_id(client_id)
        if not cid:
            return False
        ts = now if now is not None else time.time()
        seq_in = int(client_seq) if isinstance(client_seq, int) and client_seq > 0 else 0
        with self._lock:
            pb = self._get(pid)
            cur = pb.clients.get(cid)
            if cur is None:
                pb.clients[cid] = ClientSession(
                    client_id=cid,
                    visibility="visible",
                    voice_active=bool(voice_active) if voice_active is not None else False,
                    voice_reported=voice_active is not None,
                    voice_explicit_off=voice_explicit_off,
                    voice_seq=seq_in,
                    last_seen=ts,
                )
                return True
            if seq_in > 0 and cur.voice_seq > 0 and seq_in < cur.voice_seq:
                cur.last_seen = max(cur.last_seen, ts)
                return False
            if voice_active is not None:
                cur.voice_active = bool(voice_active)
                cur.voice_reported = True
            if voice_explicit_off is not None:
                cur.voice_explicit_off = voice_explicit_off
            if seq_in > 0:
                cur.voice_seq = max(cur.voice_seq, seq_in)
            cur.last_seen = max(cur.last_seen, ts)
            return True

    def request_screenshot(
        self,
        pid: int,
        *,
        reason: str = "agent_inspect",
        requested_by: str = "agent",
        now: float | None = None,
    ) -> ScreenshotRequest:
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._get(pid)
            elapsed = ts - pb.last_shot_req_at
            if pb.last_shot_req_at > 0 and elapsed < self.screenshot_cooldown_sec:
                remain = max(1, int(self.screenshot_cooldown_sec - elapsed + 0.99))
                raise PermissionError(f"按需截图冷却中，禁止高频抓拍，请 {remain} 秒后再试")
            active_id = self._elect_active(pb, ts)
            req = ScreenshotRequest(
                request_id=f"shot-{secrets.token_hex(6)}",
                reason=str(reason or "agent_inspect")[:120],
                requested_by=str(requested_by or "agent")[:64],
                target_client_id=active_id,
                max_bytes=self.screenshot_max_bytes,
                created_at=ts,
            )
            pb.pending_shot = req
            pb.last_shot_req_at = ts
            pb.logs.append({
                "ts": round(ts, 3),
                "kind": "screenshot",
                "signal": "stage.snapshot.request",
                "trigger_type": "on_demand",
                "client_id": active_id,
                "active_client_id": active_id,
                "payload_bytes": 0,
                "outcome": f"requested:{req.request_id}",
                "command_ops": ["stage.act"],
            })
            return req

    def submit_screenshot(
        self,
        pid: int,
        *,
        request_id: str,
        client_id: str,
        data_url: str,
        width: int = 0,
        height: int = 0,
        now: float | None = None,
    ) -> ScreenshotRecord:
        cid = validate_client_id(client_id)
        assert cid is not None
        ts = now if now is not None else time.time()
        if not isinstance(data_url, str) or not data_url.startswith("data:") or ";base64," not in data_url:
            raise ValueError("截图必须是 base64 data URL")
        header, b64 = data_url.split(";base64,", 1)
        mime = header[5:].strip().lower()
        if mime not in ALLOWED_SHOT_MIMES:
            raise ValueError(f"不支持的截图格式 {mime!r}，仅允许 jpeg/webp/png")
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception as e:
            raise ValueError("截图 base64 编码非法") from e
        if not raw:
            raise ValueError("截图内容为空")
        if len(raw) > self.screenshot_max_bytes:
            raise ValueError(f"单张截图超过 {self.screenshot_max_bytes} 字节上限")
        if not check_image_magic(mime, raw):
            raise ValueError("截图二进制头与声明的图像格式不匹配")

        with self._lock:
            pb = self._get(pid)
            pending = pb.pending_shot
            if pending is None or pending.request_id != request_id or pending.fulfilled:
                raise PermissionError("未收到有效的按需截图请求，拒绝非按需上传")
            pending.fulfilled = True
            rec = ScreenshotRecord(
                request_id=request_id,
                client_id=cid,
                mime=mime,
                size_bytes=len(raw),
                width=max(0, min(int(width or 0), 4096)),
                height=max(0, min(int(height or 0), 4096)),
                data_url=data_url,
                captured_at=ts,
            )
            pb.latest_shot = rec
            pb.shot_count += 1
            pb.logs.append({
                "ts": round(ts, 3),
                "kind": "screenshot",
                "signal": "stage.snapshot.uploaded",
                "trigger_type": "on_demand",
                "client_id": cid,
                "active_client_id": self._elect_active(pb, ts),
                "payload_bytes": len(raw),
                "outcome": f"stored:{rec.request_id}",
                "command_ops": [],
            })
            return rec

    def latest_screenshot(self, pid: int) -> ScreenshotRecord | None:
        with self._lock:
            return self._get(pid).latest_shot

    def record_trigger(
        self,
        pid: int,
        *,
        signal: str,
        provider: str,
        client_id: str | None,
        payload_bytes: int,
        command_ops: list[str],
        outcome: str = "ok",
        fallback_reason: str | None = None,
        now: float | None = None,
    ) -> None:
        ts = now if now is not None else time.time()
        trigger_type = GOLDEN_SIGNALS.get(signal, f"signal:{signal}")
        with self._lock:
            pb = self._get(pid)
            pb.logs.append({
                "ts": round(ts, 3),
                "kind": "golden" if signal in GOLDEN_SIGNALS else "director",
                "signal": signal,
                "trigger_type": trigger_type,
                "client_id": client_id,
                "active_client_id": self._elect_active(pb, ts),
                "payload_bytes": payload_bytes,
                "provider": provider,
                "outcome": outcome,
                "fallback_reason": fallback_reason,
                "command_ops": list(command_ops),
            })

    def status(self, pid: int, now: float | None = None) -> dict[str, Any]:
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._get(pid)
            active_id = self._elect_active(pb, ts)
            clients = [c.to_dict(active=(c.client_id == active_id)) for c in pb.clients.values()]
            pending = pb.pending_shot
            return {
                "active_client_id": active_id,
                "clients": clients,
                "snapshot": dict(pb.snapshot),
                "snapshot_bytes": pb.snapshot_bytes,
                "max_snapshot_bytes": self.max_snapshot_bytes,
                "last_sync_at": round(pb.last_sync_at, 3) if pb.last_sync_at else None,
                "sync_count": pb.sync_count,
                "recent_actions": list(pb.recent_actions)[-MAX_RECENT_ACTIONS:],
                "screenshot_count": pb.shot_count,
                "pending_screenshot": (
                    {
                        "request_id": pending.request_id,
                        "reason": pending.reason,
                        "target_client_id": pending.target_client_id,
                        "created_at": round(pending.created_at, 3),
                    }
                    if pending and not pending.fulfilled
                    else None
                ),
                "latest_screenshot": pb.latest_shot.meta() if pb.latest_shot else None,
                "post_clear_choices": dict(pb.post_clear_choices) if isinstance(pb.post_clear_choices, dict) else None,
                "recent_logs": list(pb.logs)[-10:],
            }

    def logs(self, pid: int, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._get(pid).logs)[-max(1, min(limit, 50)):]

    def drop(self, pid: int) -> None:
        with self._lock:
            self._profiles.pop(pid, None)
