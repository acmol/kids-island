"""Agent 前端感知与操控桥（线程安全）：结构化状态、多端 client_id 仲裁、按需截图、沙箱 JS 回报、关键节点事件队列。"""
from __future__ import annotations

import json
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

MAX_CLIENTS_PER_PROFILE = 8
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
        ref_now = now if now is not None else time.time()
        # 仲裁优先级（#987 修复旧通话标签页劫持）：
        # 1) 优先处于近实时活跃窗口内（90s）的端，避免已关闭旧标签页的 call_active 压过最新活跃端；
        # 2) 同活跃窗口内：正在语音通话 > 页面可见 > 最近上报时间戳。
        candidates = sorted(
            pb.clients.values(),
            key=lambda c: (
                1 if (ref_now - c.updated_at) <= ACTIVE_HEARTBEAT_WINDOW_SEC else 0,
                1 if c.call_active else 0,
                1 if c.visibility == "visible" else 0,
                c.updated_at,
            ),
            reverse=True,
        )
        return candidates[0].client_id

    def report_state(self, pid: int, client_id: str, payload: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
        raw_bytes = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        if raw_bytes > MAX_STATE_BYTES:
            raise ValueError(f"前端状态快照超过 {MAX_STATE_BYTES} 字节上限")
        ts = now if now is not None else time.time()
        visibility = str(payload.get("visibility") or "visible")[:24]
        call_active = bool(payload.get("call_active"))
        with self._lock:
            pb = self._pb(pid)
            self._prune_clients(pb, ts)
            pb.clients[client_id] = _ClientSnapshot(
                client_id=client_id,
                updated_at=ts,
                visibility=visibility,
                call_active=call_active,
                state=payload,
            )
            pb.active_client_id = self._pick_active(pb, now=ts)
            return {
                "ok": True,
                "client_id": client_id,
                "active_client_id": pb.active_client_id,
                "clients_count": len(pb.clients),
                "updated_at": round(ts, 3),
                "bytes": raw_bytes,
            }

    def get_state(self, pid: int, client_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            pb = self._pb(pid)
            now_ts = time.time()
            self._prune_clients(pb, now_ts)
            pb.active_client_id = self._pick_active(pb, now=now_ts)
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

    def register_eval(self, pid: int, request_id: str, code_len: int, target_client_id: str | None) -> dict[str, Any]:
        rec = {
            "request_id": request_id,
            "status": "pending",
            "code_len": code_len,
            "target_client_id": target_client_id,
            "created_at": round(time.time(), 3),
            "completed_at": None,
            "ok": None,
            "result": None,
            "error": None,
        }
        with self._lock:
            pb = self._pb(pid)
            if len(pb.eval_order) == pb.eval_order.maxlen:
                oldest = pb.eval_order[0]
                pb.evals.pop(oldest, None)
            pb.eval_order.append(request_id)
            pb.evals[request_id] = rec
            return dict(rec)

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
            return dict(rec)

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
        target_client_id: str | None = None,
    ) -> dict[str, Any]:
        rec = {
            "request_id": request_id,
            "status": "pending",
            "action_id": action_id,
            "label": label,
            "query": query,
            "index": index,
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
            pb.interact_order.append(request_id)
            pb.interacts[request_id] = rec
            return dict(rec)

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
        error: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            pb = self._pb(pid)
            rec = pb.interacts.get(request_id) or {
                "request_id": request_id,
                "created_at": round(time.time(), 3),
            }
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
                "error": str(error)[:500] if error else None,
                "completed_at": round(time.time(), 3),
            })
            pb.interacts[request_id] = rec
            if request_id not in pb.interact_order:
                pb.interact_order.append(request_id)
            return dict(rec)

    def get_interact_result(self, pid: int, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            pb = self._pb(pid)
            rec = pb.interacts.get(request_id)
            return dict(rec) if rec else None

    def drop(self, pid: int) -> None:
        with self._lock:
            self._profiles.pop(pid, None)
