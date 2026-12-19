"""同路动态站点授权与每用户常驻 Agent Task 适配层（对齐平台目标 #699）。

设计要点：
1. 绑定维度：按 (site_id, owner_id) 在 SQLite site_agent_bindings 中持久化唯一专属常驻 Agent Task，
   同一用户刷新页面/换端稳定复用，旧 Task 被 clear/删除（404/410）时自动重建。
2. 零改造切换开关：配置 KIDS_TONGLU_API_BASE（或由可信反代注入 X-Supai-Api-Base）且平台附带短时
   X-Supai-Token 后自动走真实平台 API；平台 #699 未部署/断网/401/403/5xx/超时时，自动记录脱敏诊断
   状态并优雅降级到 fallback_provider（director 或 none），绝不阻断孩子游玩。
3. 零外部依赖：仅使用 Python 标准库 urllib.request，与生产精简容器零额外依赖冲突。
4. 安全红线：绝不把 X-Supai-Token / Cookie / 密钥写入日志、数据库或返回给前端。
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ai import AIProvider
from .bridge import serialized_size
from .config import Settings
from .db import connect

log = logging.getLogger("kids.tonglu")

SITE_AGENT_SYSTEM_PROMPT = (
    "你是小小AI启蒙岛的AI伙伴「波波」，陪伴4-5岁孩子边玩边学。"
    "请结合前端注入的<8KB舞台状态与统计摘要，用温暖简短的中文回应，并通过标准指令"
    "stage.show / subtitle.speak / stage.act 协助快速导航、分步引导或现场改题。"
    "日常仅依赖HTML状态，必要时才按需请求单张截图。"
    "【游戏结束通知与HTML小游戏协议】"
    "1) 平台严格克制事件推送，仅在整局游戏结束/通关等重要节点主动推送一条【游戏结束】通知，"
    "绝不在单步点击/小题中间推送高频微事件；收到通知后请第一时间鼓励孩子并引导下一步。"
    "2) 当你通过 stage_command（kind=html）或 remix_lesson 现场编写 HTML 小游戏时，"
    "必须在整局结束时调用标准 postMessage 协议汇报（整局仅发一次）："
    "window.parent.postMessage({type:'kids-island:game_finished',protocol:'kids-island-game',version:1,"
    "data:{game_name:'小熊森林数数',cleared:true,reason:'cleared',score:100,stars:3,correct_count:5,total_count:5,duration_sec:18}},'*') "
    "或 window.KidsGame&&window.KidsGame.finish({game_name:'小熊森林数数',cleared:true,score:100,stars:3,correct_count:5,total_count:5,duration_sec:18})。"
    "如需记录阶段进度（静默写入本地快照、不唤醒助手），可用 type:'kids-island:game_progress' 或 window.KidsGame?.progress({step,total_steps,correct_count})。"
    "【语音答题关单通道分流】在 speak_quest 开口说话闯关中，前端默认先本地判题，孩子说对直接过关不会打扰你；"
    "仅当孩子读错、未命中或求助时，前端会附当前目标词上下文推送一条【语音答题未命中/求助】通知，请温柔教读或自然回应孩子。"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TongluSiteProvider(AIProvider):
    """同路动态站点专属常驻 Agent Task 适配层，异常自动降级到 fallback。"""

    name = "tonglu"

    def __init__(self, settings: Settings, fallback: AIProvider, db_path: Path | None = None):
        self.settings = settings
        self.fallback = fallback
        self.db_path = db_path or settings.db_path
        self._lock = threading.Lock()
        self._last_status: dict[str, dict[str, Any]] = {}

    def _http_json(
        self,
        method: str,
        url: str,
        *,
        token: str,
        site_id: str,
        owner_id: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {
            "Accept": "application/json",
            "X-Supai-Site": site_id,
            "X-Supai-User": owner_id,
            "Authorization": f"Bearer {token}",
            "X-Supai-Token": token,
        }
        if body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.settings.tonglu_timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                return int(resp.status), data if isinstance(data, dict) else {"raw": data}
        except urllib.error.HTTPError as e:
            raw = ""
            try:
                raw = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            try:
                data = json.loads(raw) if raw.strip() else {}
            except ValueError:
                data = {"detail": raw[:200]}
            return int(e.code), data if isinstance(data, dict) else {"detail": raw[:200]}

    def get_binding(self, site_id: str, owner_id: str) -> dict[str, Any] | None:
        conn = connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT site_id, owner_id, task_id, task_no, status, last_error, created_at, updated_at "
                "FROM site_agent_bindings WHERE site_id=? AND owner_id=?",
                (site_id, owner_id),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def _save_binding(
        self,
        site_id: str,
        owner_id: str,
        task_id: str,
        task_no: int | None,
        status: str = "active",
        last_error: str = "",
    ) -> dict[str, Any]:
        now = _now_iso()
        conn = connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO site_agent_bindings(site_id, owner_id, task_id, task_no, status, last_error, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(site_id, owner_id) DO UPDATE SET "
                "task_id=excluded.task_id, task_no=excluded.task_no, status=excluded.status, "
                "last_error=excluded.last_error, updated_at=excluded.updated_at",
                (site_id, owner_id, task_id, task_no, status, last_error[:300], now, now),
            )
            conn.commit()
            return {
                "site_id": site_id,
                "owner_id": owner_id,
                "task_id": task_id,
                "task_no": task_no,
                "status": status,
                "last_error": last_error[:300],
                "updated_at": now,
            }
        finally:
            conn.close()

    def _ensure_task(self, api_base: str, site_id: str, owner_id: str, token: str, *, force_recreate: bool = False) -> tuple[str, int | None, bool]:
        """按 (site_id, owner_id) 复用或创建专属常驻 Agent Task。返回 (task_id, task_no, reused)。"""
        if not force_recreate:
            existing = self.get_binding(site_id, owner_id)
            if existing and existing.get("task_id") and existing.get("status") == "active":
                return str(existing["task_id"]), existing.get("task_no"), True

        url = f"{api_base}/supai/v1/site-agent/tasks"
        status, data = self._http_json(
            "POST",
            url,
            token=token,
            site_id=site_id,
            owner_id=owner_id,
            payload={
                "site_id": site_id,
                "user_ref": owner_id,
                "scope": "per_user",
                "reuse": not force_recreate,
                "system_prompt": SITE_AGENT_SYSTEM_PROMPT,
                "capabilities": ["site_agent:task", "site_agent:control", "voice:call"],
            },
        )
        if status not in (200, 201):
            raise RuntimeError(f"create_task_http_{status}:{str(data.get('detail', ''))[:120]}")
        task_id = str(data.get("task_id") or data.get("id") or "").strip()
        if not task_id:
            raise RuntimeError("create_task_missing_id")
        task_no = data.get("task_no") or data.get("no")
        task_no_int = int(task_no) if task_no is not None and str(task_no).isdigit() else None
        self._save_binding(site_id, owner_id, task_id, task_no_int, status="active", last_error="")
        return task_id, task_no_int, bool(data.get("reused", False))

    def _record_diag(self, owner_id: str, **info: Any) -> None:
        with self._lock:
            self._last_status[owner_id] = {**info, "ts": round(time.time(), 3)}

    def diag_for(self, owner_id: str, site_id: str | None = None) -> dict[str, Any]:
        sid = site_id or self.settings.tonglu_site_id or "kids-island"
        with self._lock:
            last = dict(self._last_status.get(owner_id) or {})
        binding = self.get_binding(sid, owner_id)
        return {
            "provider": self.name,
            "fallback": self.fallback.name,
            "configured": bool(self.settings.tonglu_api_base),
            "site_id": sid,
            "mode": last.get("mode") or ("ready" if self.settings.tonglu_api_base else "fallback_unconfigured"),
            "connected": bool(last.get("connected", False)),
            "last_reason": last.get("reason"),
            "last_http_status": last.get("http_status"),
            "last_ts": last.get("ts"),
            "task_binding": binding,
        }

    def on_signal(self, signal: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        owner_id = str(context.get("_owner_id") or "local_owner")
        site_id = str(context.get("_site_id") or self.settings.tonglu_site_id or "kids-island")
        api_base = str(context.get("_tonglu_api_base") or self.settings.tonglu_api_base or "").strip().rstrip("/")
        token = str(context.get("_supai_token") or "").strip()
        # 构造发送给远端与 fallback 的纯净上下文（绝不透传任何 _supai_token）
        clean_ctx = {k: v for k, v in context.items() if not str(k).startswith("_")}

        if not api_base:
            reason = "tonglu_api_base_unconfigured"
            self._record_diag(owner_id, mode="fallback", connected=False, reason=reason, http_status=None)
            return self.fallback.on_signal(signal, clean_ctx)

        if not token:
            reason = "missing_x_supai_token"
            self._record_diag(owner_id, mode="fallback", connected=False, reason=reason, http_status=401)
            log.info("tonglu fallback owner=%s signal=%s reason=%s", owner_id, signal, reason)
            return self.fallback.on_signal(signal, clean_ctx)

        try:
            task_id, task_no, reused = self._ensure_task(api_base, site_id, owner_id, token)
            is_silent = signal in ("stage.sync", "stage.changed")
            endpoint = "state" if is_silent else "events"
            payload = {
                "site_id": site_id,
                "user_ref": owner_id,
                "signal": signal,
                "silent": is_silent,
                "client_id": clean_ctx.get("client_id"),
                "active_client_id": clean_ctx.get("active_client_id"),
                "payload_bytes": serialized_size(clean_ctx),
                "context": clean_ctx,
            }
            url = f"{api_base}/supai/v1/site-agent/tasks/{task_id}/{endpoint}"
            status, data = self._http_json("POST", url, token=token, site_id=site_id, owner_id=owner_id, payload=payload)

            # 旧 Task 已被 clear / 删除：自动重建一次并重试
            if status in (404, 410):
                log.info("tonglu binding expired owner=%s site=%s old_task=%s http=%s; recreating", owner_id, site_id, task_id, status)
                task_id, task_no, reused = self._ensure_task(api_base, site_id, owner_id, token, force_recreate=True)
                url = f"{api_base}/supai/v1/site-agent/tasks/{task_id}/{endpoint}"
                status, data = self._http_json("POST", url, token=token, site_id=site_id, owner_id=owner_id, payload=payload)

            if status not in (200, 201, 202):
                reason = f"platform_http_{status}"
                self._record_diag(owner_id, mode="fallback", connected=False, reason=reason, http_status=status)
                log.warning("tonglu signal fallback owner=%s signal=%s http=%s fallback=%s", owner_id, signal, status, self.fallback.name)
                return self.fallback.on_signal(signal, clean_ctx)

            self._record_diag(
                owner_id,
                mode="tonglu_live",
                connected=True,
                reason="ok",
                http_status=status,
                task_id=task_id,
                task_no=task_no,
                reused=reused,
            )
            if is_silent:
                return []
            cmds = data.get("commands")
            return cmds if isinstance(cmds, list) else []
        except Exception as e:
            reason = f"tonglu_error:{type(e).__name__}"
            self._record_diag(owner_id, mode="fallback", connected=False, reason=reason, http_status=None)
            log.warning("tonglu exception fallback owner=%s signal=%s err=%s fallback=%s", owner_id, signal, str(e)[:160], self.fallback.name)
            return self.fallback.on_signal(signal, clean_ctx)
