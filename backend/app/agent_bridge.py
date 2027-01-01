"""Agent 前端感知与操控桥（线程安全）：结构化状态、多端 client_id 仲裁、按需截图、沙箱 JS 回报、关键节点事件队列。"""
from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .bridge import strip_lone_surrogates

MAX_CLIENTS_PER_PROFILE = 8
CLIENT_ALIVE_SEC = 180
CLIENT_STALE_SEC = 1800
ACTIVE_HEARTBEAT_WINDOW_SEC = 90
MAX_STATE_BYTES = 24_000
MAX_SCREENSHOT_BYTES = 650_000
MAX_EVAL_RESULT_CHARS = 8_000
ALLOWED_IMG_PREFIXES = ("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")


@dataclass
class _ClientSnapshot:
    client_id: str
    updated_at: float
    visibility: str = "visible"
    call_active: bool = False
    state: dict[str, Any] = field(default_factory=dict)


@dataclass
class _ProfileBridge:
    clients: dict[str, _ClientSnapshot] = field(default_factory=dict)
    active_client_id: str | None = None
    screenshots: deque = field(default_factory=lambda: deque(maxlen=5))
    evals: dict[str, dict[str, Any]] = field(default_factory=dict)
    eval_order: deque = field(default_factory=lambda: deque(maxlen=25))
    interacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    interact_order: deque = field(default_factory=lambda: deque(maxlen=40))
    eval_waiters: dict[str, list[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = field(default_factory=dict)
    interact_waiters: dict[str, list[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = field(default_factory=dict)
    agent_events: deque = field(default_factory=lambda: deque(maxlen=40))


class FrontendBridgeHub:
    """每个档案一套内存状态桥，严格按 profile_id 隔离，避免高频截图，以轻量化结构化 JSON 为主。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._profiles: dict[int, _ProfileBridge] = {}
        self._event_seq = 0

    def _pb(self, pid: int) -> _ProfileBridge:
        pb = self._profiles.get(pid)
        if pb is None:
            pb = self._profiles[pid] = _ProfileBridge()
        return pb

    def _prune_clients(self, pb: _ProfileBridge, now: float) -> None:
        stale = [cid for cid, snap in pb.clients.items() if now - snap.updated_at > CLIENT_STALE_SEC]
        for cid in stale:
            pb.clients.pop(cid, None)
        if len(pb.clients) > MAX_CLIENTS_PER_PROFILE:
            oldest = sorted(pb.clients.values(), key=lambda c: c.updated_at)
            for snap in oldest[: len(pb.clients) - MAX_CLIENTS_PER_PROFILE]:
                pb.clients.pop(snap.client_id, None)

    def _pick_active(self, pb: _ProfileBridge, now: float | None = None) -> str | None:
        if not pb.clients:
            return None
        ts = now if now is not None else time.time()
        # 仲裁优先级（#987 + #989）：
        # 0) 优先处于近实时心跳窗口内（<= ACTIVE_HEARTBEAT_WINDOW_SEC=90s），次选存活窗口内（<= CLIENT_ALIVE_SEC=180s），
        #    严格压过已关闭/失活旧 tab，杜绝旧 call_active 劫持最新活跃端；
        # 1) 正在开启语音通话；2) 页面可见；3) 最近上报时间戳
        candidates = sorted(
            pb.clients.values(),
            key=lambda c: (
                1 if (ts - c.updated_at) <= ACTIVE_HEARTBEAT_WINDOW_SEC else 0,
                1 if (ts - c.updated_at) <= CLIENT_ALIVE_SEC else 0,
                1 if c.call_active else 0,
                1 if c.visibility == "visible" else 0,
                c.updated_at,
            ),
            reverse=True,
        )
        return candidates[0].client_id

    def get_client_liveness(self, pid: int, client_id: str | None = None, *, now: float | None = None) -> dict[str, Any]:
        ts = now if now is not None else time.time()
        with self._lock:
            pb = self._pb(pid)
            self._prune_clients(pb, ts)
            pb.active_client_id = self._pick_active(pb, ts)
            clients = [
                {
                    "client_id": c.client_id,
                    "updated_at": c.updated_at,
                    "last_seen_ms": max(0, int(round((ts - c.updated_at) * 1000))),
                    "alive": (ts - c.updated_at) <= CLIENT_ALIVE_SEC,
                    "visibility": c.visibility,
                    "call_active": c.call_active,
                }
                for c in pb.clients.values()
            ]
            req_info = next((c for c in clients if client_id and c["client_id"] == client_id), None)
            active_info = next((c for c in clients if c["client_id"] == pb.active_client_id), None)
            return {
                "active_client_id": pb.active_client_id,
                "active": active_info,
                "requested": req_info,
                "clients": clients,
            }

    def report_state(self, pid: int, client_id: str, payload: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
        clean_payload = strip_lone_surrogates(payload)
        raw_bytes = len(json.dumps(clean_payload, ensure_ascii=False).encode("utf-8"))
        if raw_bytes > MAX_STATE_BYTES:
            raise ValueError(f"前端状态快照超过 {MAX_STATE_BYTES} 字节上限")
        ts = now if now is not None else time.time()
        visibility = str(clean_payload.get("visibility") or "visible")[:24]
        call_active = bool(clean_payload.get("call_active"))
        with self._lock:
            pb = self._pb(pid)
            self._prune_clients(pb, ts)
            pb.clients[client_id] = _ClientSnapshot(
                client_id=client_id,
                updated_at=ts,
                visibility=visibility,
                call_active=call_active,
                state=clean_payload,
            )
            pb.active_client_id = self._pick_active(pb, ts)
            return {
                "ok": True,
                "client_id": client_id,
                "active_client_id": pb.active_client_id,
                "clients_count": len(pb.clients),
                "updated_at": round(ts, 3),
                "bytes": raw_bytes,
            }

    def get_state(self, pid: int, client_id: str | None = None) -> dict[str, Any]:
        now_ts = time.time()
        with self._lock:
            pb = self._pb(pid)
            self._prune_clients(pb, now_ts)
            pb.active_client_id = self._pick_active(pb, now_ts)
            target_id = client_id if (client_id and client_id in pb.clients) else pb.active_client_id
            snap = pb.clients.get(target_id) if target_id else None
            clients_summary = [
                {
                    "client_id": c.client_id,
                    "visibility": c.visibility,
                    "call_active": c.call_active,
                    "updated_at": round(c.updated_at, 3),
                    "stage_kind": (c.state.get("stage") or {}).get("kind") if isinstance(c.state.get("stage"), dict) else None,
                    "lesson_id": (c.state.get("lesson") or {}).get("id") if isinstance(c.state.get("lesson"), dict) else None,
                }
                for c in sorted(pb.clients.values(), key=lambda x: x.updated_at, reverse=True)
            ]
            return {
                "profile_id": pid,
                "active_client_id": pb.active_client_id,
                "client_id": snap.client_id if snap else None,
                "updated_at": round(snap.updated_at, 3) if snap else None,
                "state": snap.state if snap else None,
                "clients": clients_summary,
                "screenshot_count": len(pb.screenshots),
            }

    def push_agent_event(self, pid: int, kind: str, summary: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            self._event_seq += 1
            pb = self._pb(pid)
            snap = pb.clients.get(pb.active_client_id) if pb.active_client_id else None
            ev = {
                "seq": self._event_seq,
                "ts": round(time.time(), 3),
                "kind": kind,
                "summary": summary[:300],
                "payload": payload or {},
                "active_client_id": pb.active_client_id,
                "stage_snapshot": {
                    "lesson": snap.state.get("lesson"),
                    "stage": snap.state.get("stage"),
                    "template_state": snap.state.get("template_state"),
                } if snap else None,
            }
            pb.agent_events.append(ev)
            return ev

    def get_agent_events(self, pid: int, after: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            pb = self._pb(pid)
            return [e for e in pb.agent_events if e["seq"] > after]

    def new_request_id(self, prefix: str) -> str:
        return f"{prefix}-{secrets.token_hex(6)}"

    def save_screenshot(self, pid: int, request_id: str, client_id: str, data_url: str, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(data_url, str) or not data_url.startswith(ALLOWED_IMG_PREFIXES):
            raise ValueError("截图必须为 PNG/JPEG/WebP 的 data URL")
        if len(data_url.encode("utf-8")) > MAX_SCREENSHOT_BYTES:
            raise ValueError(f"截图体积超过 {MAX_SCREENSHOT_BYTES} 字节上限")
        item = {
            "request_id": request_id,
            "client_id": client_id,
            "data_url": data_url,
            "bytes": len(data_url.encode("utf-8")),
            "meta": meta or {},
            "captured_at": round(time.time(), 3),
        }
        with self._lock:
            pb = self._pb(pid)
            pb.screenshots.append(item)
        return {k: v for k, v in item.items() if k != "data_url"}

    def get_screenshot(self, pid: int, request_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            pb = self._pb(pid)
            if not pb.screenshots:
                return None
            if request_id:
                for item in reversed(pb.screenshots):
                    if item["request_id"] == request_id:
                        return dict(item)
                return None
            return dict(pb.screenshots[-1])

    def register_eval(
        self,
        pid: int,
        request_id: str,
        code_len: int,
        target_client_id: str | None,
        *,
        status: str = "pending",
        ok: bool | None = None,
        error: str | None = None,
        completed_at: float | None = None,
    ) -> dict[str, Any]:
        rec = {
            "request_id": request_id,
            "status": status,
            "code_len": code_len,
            "target_client_id": target_client_id,
            "created_at": round(time.time(), 3),
            "completed_at": round(completed_at, 3) if completed_at is not None else None,
            "ok": ok,
            "result": None,
            "error": str(error)[:500] if error else None,
        }
        with self._lock:
            pb = self._pb(pid)
            if len(pb.eval_order) == pb.eval_order.maxlen:
                oldest = pb.eval_order[0]
                pb.evals.pop(oldest, None)
                pb.eval_waiters.pop(oldest, None)
            pb.eval_order.append(request_id)
            pb.evals[request_id] = rec
            return dict(rec)

    def subscribe_eval_waiter(self, pid: int, request_id: str, loop: asyncio.AbstractEventLoop) -> asyncio.Event:
        ev = asyncio.Event()
        with self._lock:
            pb = self._pb(pid)
            rec = pb.evals.get(request_id)
            if rec is not None and rec.get("status") in ("done", "failed"):
                ev.set()
                return ev
            pb.eval_waiters.setdefault(request_id, []).append((loop, ev))
        return ev

    def unsubscribe_eval_waiter(self, pid: int, request_id: str, ev: asyncio.Event) -> None:
        with self._lock:
            pb = self._pb(pid)
            waiters = pb.eval_waiters.get(request_id)
            if not waiters:
                return
            remaining = [w for w in waiters if w[1] is not ev]
            if remaining:
                pb.eval_waiters[request_id] = remaining
            else:
                pb.eval_waiters.pop(request_id, None)

    def save_eval_result(self, pid: int, request_id: str, client_id: str, ok: bool, result: Any = None, error: str | None = None) -> dict[str, Any]:
        serialized = json.dumps(result, ensure_ascii=False) if result is not None else "null"
        if len(serialized) > MAX_EVAL_RESULT_CHARS:
            result = serialized[:MAX_EVAL_RESULT_CHARS] + "...(truncated)"
        with self._lock:
            pb = self._pb(pid)
            rec = pb.evals.get(request_id) or {
                "request_id": request_id,
                "created_at": round(time.time(), 3),
            }
            rec.update({
                "status": "done",
                "client_id": client_id,
                "ok": bool(ok),
                "result": result,
                "error": str(error)[:500] if error else None,
                "completed_at": round(time.time(), 3),
            })
            pb.evals[request_id] = rec
            if request_id not in pb.eval_order:
                pb.eval_order.append(request_id)
            waiters = pb.eval_waiters.pop(request_id, [])
            out = dict(rec)
        for loop, ev in waiters:
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass
        return out

    def get_eval_result(self, pid: int, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            pb = self._pb(pid)
            rec = pb.evals.get(request_id)
            return dict(rec) if rec else None

    def register_interact(
        self,
        pid: int,
        request_id: str,
        *,
        action_id: str | None = None,
        label: str | None = None,
        query: str | None = None,
        index: int | None = None,
        actions: list[dict[str, Any]] | None = None,
        target_client_id: str | None = None,
    ) -> dict[str, Any]:
        rec = {
            "request_id": request_id,
            "status": "pending",
            "action_id": action_id,
            "label": label,
            "query": query,
            "index": index,
            "total_steps": len(actions) if isinstance(actions, list) and actions else 1,
            "completed_steps": 0,
            "steps": [],
            "cleared": False,
            "stopped_reason": None,
            "target_client_id": target_client_id,
            "created_at": round(time.time(), 3),
            "completed_at": None,
            "ok": None,
            "matched": None,
            "ambiguous": False,
            "scope": None,
            "matched_action": None,
            "clicked_label": None,
            "candidates": [],
            "next_actions": [],
            "stage_context": None,
            "error": None,
        }
        with self._lock:
            pb = self._pb(pid)
            if len(pb.interact_order) == pb.interact_order.maxlen:
                oldest = pb.interact_order[0]
                pb.interacts.pop(oldest, None)
                pb.interact_waiters.pop(oldest, None)
            pb.interact_order.append(request_id)
            pb.interacts[request_id] = rec
            return dict(rec)

    def subscribe_interact_waiter(self, pid: int, request_id: str, loop: asyncio.AbstractEventLoop) -> asyncio.Event:
        ev = asyncio.Event()
        with self._lock:
            pb = self._pb(pid)
            rec = pb.interacts.get(request_id)
            if rec is not None and rec.get("status") in ("done", "failed"):
                ev.set()
                return ev
            pb.interact_waiters.setdefault(request_id, []).append((loop, ev))
        return ev

    def unsubscribe_interact_waiter(self, pid: int, request_id: str, ev: asyncio.Event) -> None:
        with self._lock:
            pb = self._pb(pid)
            waiters = pb.interact_waiters.get(request_id)
            if not waiters:
                return
            remaining = [w for w in waiters if w[1] is not ev]
            if remaining:
                pb.interact_waiters[request_id] = remaining
            else:
                pb.interact_waiters.pop(request_id, None)

    def save_interact_result(
        self,
        pid: int,
        request_id: str,
        client_id: str,
        *,
        ok: bool,
        matched: bool = False,
        ambiguous: bool = False,
        scope: str | None = None,
        matched_action: dict[str, Any] | None = None,
        clicked_label: str | None = None,
        candidates: list[dict[str, Any]] | None = None,
        next_actions: list[dict[str, Any]] | None = None,
        stage_context: dict[str, Any] | None = None,
        steps: list[dict[str, Any]] | None = None,
        cleared: bool = False,
        stopped_reason: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        clean_steps = [s for s in (steps or [])[:24] if isinstance(s, dict)]
        with self._lock:
            pb = self._pb(pid)
            rec = pb.interacts.get(request_id) or {
                "request_id": request_id,
                "created_at": round(time.time(), 3),
            }
            done_steps = sum(1 for s in clean_steps if s.get("ok") and s.get("matched", True)) if clean_steps else (1 if (ok and matched) else 0)
            rec.update({
                "status": "done",
                "client_id": client_id,
                "ok": bool(ok),
                "matched": bool(matched),
                "ambiguous": bool(ambiguous),
                "scope": scope,
                "matched_action": matched_action,
                "clicked_label": str(clicked_label)[:80] if clicked_label else None,
                "candidates": (candidates or [])[:8],
                "next_actions": (next_actions or [])[:28],
                "stage_context": stage_context if isinstance(stage_context, dict) else None,
                "steps": clean_steps,
                "completed_steps": done_steps,
                "cleared": bool(cleared),
                "stopped_reason": str(stopped_reason)[:64] if stopped_reason else None,
                "error": str(error)[:500] if error else None,
                "completed_at": round(time.time(), 3),
            })
            pb.interacts[request_id] = rec
            if request_id not in pb.interact_order:
                pb.interact_order.append(request_id)
            waiters = pb.interact_waiters.pop(request_id, [])
            out = dict(rec)
        for loop, ev in waiters:
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass
        return out

    def get_interact_result(self, pid: int, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            pb = self._pb(pid)
            rec = pb.interacts.get(request_id)
            return dict(rec) if rec else None

    def detach_client_from_profiles(
        self,
        profile_ids: list[int] | set[int],
        client_id: str | None,
        *,
        keep_pid: int,
        now: float | None = None,
    ) -> bool:
        """同属主切档后将 client_id 从旧档案的 FrontendBridgeHub 原子移除并重算 active_client_id（#1142）。"""
        if not client_id:
            return False
        ts = now if now is not None else time.time()
        removed = False
        with self._lock:
            for other_pid in profile_ids:
                if other_pid == keep_pid:
                    continue
                pb = self._profiles.get(other_pid)
                if pb is None:
                    continue
                if client_id in pb.clients:
                    pb.clients.pop(client_id, None)
                    pb.active_client_id = self._pick_active(pb, ts)
                    removed = True
        return removed

    def pick_most_active_profile(
        self,
        profile_ids: list[int],
        *,
        now: float | None = None,
    ) -> tuple[int | None, str | None]:
        """在同属主多个孩子档案中，从 FrontendBridgeHub 选举当前存活最活跃端所在的 (profile_id, client_id)（#1142）。"""
        ts = now if now is not None else time.time()
        best_key: tuple[int, int, int, int, float] | None = None
        best_pair: tuple[int | None, str | None] = (None, None)
        with self._lock:
            for pid in profile_ids:
                pb = self._profiles.get(pid)
                if pb is None:
                    continue
                self._prune_clients(pb, ts)
                for c in pb.clients.values():
                    if (ts - c.updated_at) > CLIENT_ALIVE_SEC:
                        continue
                    key = (
                        1 if (ts - c.updated_at) <= ACTIVE_HEARTBEAT_WINDOW_SEC else 0,
                        1 if (ts - c.updated_at) <= CLIENT_ALIVE_SEC else 0,
                        1 if c.call_active else 0,
                        1 if c.visibility == "visible" else 0,
                        c.updated_at,
                    )
                    if best_key is None or key > best_key:
                        best_key = key
                        best_pair = (pid, c.client_id)
        return best_pair

    def drop(self, pid: int) -> None:
        with self._lock:
            self._profiles.pop(pid, None)
