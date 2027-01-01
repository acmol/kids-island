"""统一舞台指令协议（architecture §3.1）与按档案分流的实时通道。"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter, model_validator


class StageShow(BaseModel):
    op: Literal["stage.show"]
    kind: Literal["template", "html", "image", "video", "companion"]
    template: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    html: str | None = None
    src: str | None = None
    caption: str | None = None
    autoplay: bool | None = None
    scene: str | None = None
    lesson_id: str | None = None
    lesson_title: str | None = None
    domain: str | None = None
    pack_id: str | None = None
    meta: dict[str, Any] | None = None
    game_session_id: str | None = Field(default=None, max_length=80)
    target_client_id: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _check(self) -> "StageShow":
        need = {"template": self.template, "html": self.html, "image": self.src, "video": self.src, "companion": True}
        if not need[self.kind]:
            raise ValueError(f"stage.show kind={self.kind} 缺少必要字段")
        return self


class SubtitleSpeak(BaseModel):
    op: Literal["subtitle.speak"]
    text: str = Field(min_length=1, max_length=500)
    audio_url: str | None = None
    mood: str | None = None
    advisory: bool | None = None
    event_kind: str | None = Field(default=None, max_length=40)


class StageAct(BaseModel):
    op: Literal["stage.act"]
    action: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)
    target_client_id: str | None = Field(default=None, max_length=80)


class StageEval(BaseModel):
    op: Literal["stage.eval"]
    request_id: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=16000)
    readonly: bool | None = None
    keep_score_armed: bool | None = None
    auto_pure_style: bool | None = None
    target_client_id: str | None = Field(default=None, max_length=80)


class StageInteract(BaseModel):
    op: Literal["stage.interact"]
    request_id: str = Field(min_length=1, max_length=64)
    action_id: str | None = Field(default=None, max_length=120)
    label: str | None = Field(default=None, max_length=120)
    query: str | None = Field(default=None, max_length=120)
    index: int | None = Field(default=None, ge=1, le=50)
    actions: list[dict[str, Any]] | None = None
    step_delay_ms: int | None = Field(default=None, ge=0, le=1000)
    stop_on_error: bool | None = None
    stop_on_clear: bool | None = None
    target_client_id: str | None = Field(default=None, max_length=80)


class StageCapture(BaseModel):
    op: Literal["stage.capture"]
    request_id: str = Field(min_length=1, max_length=64)
    reason: str = Field(default="", max_length=200)
    target_client_id: str | None = Field(default=None, max_length=80)


class StarsSync(BaseModel):
    op: Literal["stars.sync"]
    awarded: int = Field(ge=-100, le=100)
    total_stars: int = Field(ge=0)
    daily_earned: int = Field(default=0, ge=0)
    daily_limit: int = Field(default=15, ge=0)
    ai_daily_earned: int = Field(default=0, ge=0)
    ai_daily_limit: int = Field(default=8, ge=0)
    reason: str = Field(default="", max_length=240)
    source_type: str = Field(default="ai_custom_game", max_length=40)
    js_injected: bool = False
    new_outfits: list[str] = Field(default_factory=list)
    decision_status: str | None = Field(default=None, max_length=40)
    rejected_reason: str | None = Field(default=None, max_length=240)
    rejected_badge: str | None = Field(default=None, max_length=120)


class StageDemoMode(BaseModel):
    op: Literal["stage.demo_mode"]
    enabled: bool = True
    tainted_by_ai: bool = True
    taint_reason: str = Field(default="ai_demo", max_length=40)
    play_mode: Literal["normal", "demo"] = "demo"
    keep_score_armed: bool = False
    auto_pure_style: bool = False
    session_id: str | None = Field(default=None, max_length=80)
    label: str = Field(default="波波示范中 · 本局不计星", max_length=120)


Command = Annotated[
    Union[StageShow, SubtitleSpeak, StageAct, StageEval, StageInteract, StageCapture, StarsSync, StageDemoMode],
    Field(discriminator="op"),
]
command_adapter: TypeAdapter = TypeAdapter(Command)


def parse_command(raw: dict[str, Any], max_html_bytes: int) -> dict[str, Any]:
    cmd = command_adapter.validate_python(raw)
    if isinstance(cmd, StageShow) and cmd.html and len(cmd.html.encode()) > max_html_bytes:
        raise ValueError(f"html 超过 {max_html_bytes} 字节")
    out = cmd.model_dump(exclude_none=True)
    if out.get("op") == "stage.show" and out["kind"] != "template":
        out.pop("args", None)
    return out


@dataclass
class _Sub:
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue


@dataclass
class _Channel:
    events: deque
    subs: list[_Sub] = field(default_factory=list)
    stage: dict[str, Any] | None = None  # 当前主舞台（最近一次 stage.show）
    stage_ts: float = 0.0
    subtitle: dict[str, Any] | None = None  # 最近一次字幕
    subtitle_eid: int = 0
    stage_by_client: dict[str, dict[str, Any]] = field(default_factory=dict)
    stage_meta_by_client: dict[str, dict[str, Any]] = field(default_factory=dict)
    subtitle_by_client: dict[str, dict[str, Any]] = field(default_factory=dict)
    subtitle_by_client_eid: dict[str, int] = field(default_factory=dict)


class StageHub:
    """每个档案一条通道：环形缓冲（可重放）+ 订阅者队列。线程安全，可从同步端点发布。"""

    def __init__(self, buffer_size: int = 200):
        self._size = buffer_size
        self._lock = threading.Lock()
        self._chans: dict[int, _Channel] = {}
        self._seq = 0

    def _chan(self, pid: int) -> _Channel:
        ch = self._chans.get(pid)
        if ch is None:
            ch = self._chans[pid] = _Channel(events=deque(maxlen=self._size))
        return ch

    def publish(
        self,
        pid: int,
        command: dict[str, Any],
        target_client_id: str | None = None,
        *,
        source: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            ev: dict[str, Any] = {"id": self._seq, "ts": time.time(), "command": command}
            if target_client_id:
                ev["target_client_id"] = target_client_id
            if source:
                ev["source"] = source
            ch = self._chan(pid)
            ch.events.append(ev)
            is_transient_sleepy_stage = (
                command["op"] == "stage.show"
                and command.get("kind") == "companion"
                and command.get("scene") == "sleepy"
            )
            is_transient_sleepy_subtitle = (
                command["op"] == "subtitle.speak"
                and (command.get("event_kind") == "eyecare_reached" or command.get("mood") == "sleepy")
            )
            if command["op"] == "stage.show" and not is_transient_sleepy_stage:
                ch.stage = command
                ch.stage_ts = ev["ts"]
                if target_client_id:
                    ch.stage_by_client[target_client_id] = command
                    ch.stage_meta_by_client[target_client_id] = {
                        "source": source or "",
                        "ts": ev["ts"],
                        "event_id": self._seq,
                    }
                    # 切关/回大厅立即清零本端旧字幕并推进事件水位，防旧关或更早无定向字幕跨关残留（#1061 F3）
                    ch.subtitle_by_client.pop(target_client_id, None)
                    ch.subtitle_by_client_eid[target_client_id] = self._seq
                else:
                    ch.subtitle = None
                    ch.subtitle_eid = self._seq
            elif command["op"] == "subtitle.speak" and not is_transient_sleepy_subtitle:
                if target_client_id:
                    ch.subtitle_by_client[target_client_id] = command
                    ch.subtitle_by_client_eid[target_client_id] = self._seq
                else:
                    ch.subtitle = command
                    ch.subtitle_eid = self._seq
            subs = list(ch.subs)
        for s in subs:
            s.loop.call_soon_threadsafe(s.queue.put_nowait, ev)
        return ev

    @staticmethod
    def event_visible_to(ev: dict[str, Any], client_id: str | None) -> bool:
        """严格会话隔离（目标 #1010 G1/G2）：携带 client_id 时，任何无定向或他端的 stage.show / stage.interact 一律丢弃，绝无单端豁免。"""
        if not client_id:
            return True
        cmd = ev.get("command") if isinstance(ev.get("command"), dict) else {}
        target = ev.get("target_client_id") or cmd.get("target_client_id")
        if target:
            return target == client_id
        if cmd.get("op") in ("stage.show", "stage.interact"):
            return False
        return True

    def since(
        self,
        pid: int,
        after: int = 0,
        client_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            return [
                e for e in self._chan(pid).events
                if e["id"] > after and self.event_visible_to(e, client_id)
            ]

    def state(
        self,
        pid: int,
        client_id: str | None = None,
        *,
        allow_untargeted_subtitle: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            ch = self._chan(pid)
            last = ch.events[-1]["id"] if ch.events else 0
            if client_id:
                st_stage = ch.stage_by_client.get(client_id)
                st_meta = ch.stage_meta_by_client.get(client_id) if st_stage is not None else None
                st_sub = ch.subtitle_by_client.get(client_id) if st_stage is not None else None
                if (
                    st_stage is not None
                    and allow_untargeted_subtitle
                    and ch.subtitle is not None
                    and ch.subtitle_eid > ch.subtitle_by_client_eid.get(client_id, 0)
                ):
                    st_sub = ch.subtitle
                return {
                    "stage": st_stage,
                    "stage_source": (st_meta or {}).get("source", ""),
                    "stage_ts": (st_meta or {}).get("ts"),
                    "subtitle": st_sub,
                    "last_event_id": last,
                    "subscribers": len(ch.subs),
                }
            return {"stage": ch.stage, "stage_source": "", "stage_ts": ch.stage_ts or None, "subtitle": ch.subtitle, "last_event_id": last, "subscribers": len(ch.subs)}

    def subscribe(self, pid: int) -> _Sub:
        sub = _Sub(asyncio.get_running_loop(), asyncio.Queue())
        with self._lock:
            self._chan(pid).subs.append(sub)
        return sub

    def unsubscribe(self, pid: int, sub: _Sub) -> None:
        with self._lock:
            subs = self._chan(pid).subs
            if sub in subs:
                subs.remove(sub)

    def drop(self, pid: int) -> None:
        with self._lock:
            self._chans.pop(pid, None)
