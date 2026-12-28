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
    target_client_id: str | None = Field(default=None, max_length=80)


class StageInteract(BaseModel):
    op: Literal["stage.interact"]
    request_id: str = Field(min_length=1, max_length=64)
    action_id: str | None = Field(default=None, max_length=120)
    label: str | None = Field(default=None, max_length=120)
    query: str | None = Field(default=None, max_length=120)
    index: int | None = Field(default=None, ge=1, le=50)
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


class StageDemoMode(BaseModel):
    op: Literal["stage.demo_mode"]
    enabled: bool = True
    tainted_by_ai: bool = True
    taint_reason: str = Field(default="ai_demo", max_length=40)
    play_mode: Literal["normal", "demo"] = "demo"
    session_id: str | None = Field(default=None, max_length=80)
    label: str = Field(default="波波示范中 · 本局不计星", max_length=80)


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
    subtitle: dict[str, Any] | None = None  # 最近一次字幕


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

    def publish(self, pid: int, command: dict[str, Any], target_client_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            ev: dict[str, Any] = {"id": self._seq, "ts": time.time(), "command": command}
            if target_client_id:
                ev["target_client_id"] = target_client_id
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
            elif command["op"] == "subtitle.speak" and not is_transient_sleepy_subtitle:
                ch.subtitle = command
            subs = list(ch.subs)
        for s in subs:
            s.loop.call_soon_threadsafe(s.queue.put_nowait, ev)
        return ev

    def since(self, pid: int, after: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            return [e for e in self._chan(pid).events if e["id"] > after]

    def state(self, pid: int) -> dict[str, Any]:
        with self._lock:
            ch = self._chan(pid)
            last = ch.events[-1]["id"] if ch.events else 0
            return {"stage": ch.stage, "subtitle": ch.subtitle, "last_event_id": last, "subscribers": len(ch.subs)}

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
