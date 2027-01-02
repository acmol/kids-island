"""小小AI启蒙岛 · 后端确定性底座（FastAPI + SQLite）。无 AI 也能完整承载课程、记分、统计与舞台指令。"""
import asyncio
from collections import OrderedDict
import hashlib
import json
import logging
import mimetypes
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Iterator, Literal, Union
from zoneinfo import ZoneInfo

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import auth, daily_quest, eval_safety, hanzi_bank, learning_memory, learning_prefs, scoring, star_policy
from .agent_bridge import FrontendBridgeHub
from .ai import AIProvider, make_provider
from .bridge import StateBridge, serialized_size, validate_client_id
from .config import Settings
from .courses import (
    CourseStore,
    Lesson,
    catalog,
    catalog_summary,
    is_explicit_subtraction_query,
    is_retired_lesson_spec,
    is_subtraction_or_reverse_bond_lesson,
    lesson_command,
    lesson_summary,
    resolve_retired_trial_redirect,
    resolve_url,
)
from .db import connect, connection_pragmas, init_db
from .director import build_remix_commands, validate_sandbox_html
from .knowledge import (
    LessonMeta,
    compact_meta,
    compute_coverage,
    load_knowledge_catalog,
    micro_meta,
    query_hanzi_stage,
    validate_meta_against_catalog,
)
from .pinyin_rules import load_pinyin_curriculum, validate_pinyin_pack_coverage
from .phonics_rules import load_phonics_curriculum_summary, validate_english_pack_coverage
from .stage import StageHub, parse_command
from .tonglu import TongluSiteProvider
from .tts_codec import DiskTtsCache, encode_wav_to_mp3, mp3_encoder_available

log = logging.getLogger("kids.app")
MAX_PROFILES_PER_OWNER = 8


# ---------- 请求模型 ----------
class ProfileCreate(BaseModel):
    nickname: str = Field(min_length=1, max_length=20)
    theme: str = Field(default="default", max_length=32)


class ProfilePatch(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=20)
    theme: str | None = Field(default=None, max_length=32)
    equipped_outfit: str | None = Field(default=None, max_length=64)


class SundayTaskBody(BaseModel):
    completed: bool = True
    note: str = Field(default="", max_length=200)


class ParentSettings(BaseModel):
    daily_limit_minutes: int | None = Field(default=None, ge=1, le=180)
    eyecare_enabled: bool | None = None
    difficulty: Literal["easy", "normal", "hard"] | None = None
    parent_note: str | None = Field(default=None, max_length=500)


class UnlockBody(BaseModel):
    challenge: str
    answer: int
    set_cookie: bool = False


class StageWrong(BaseModel):
    event: Literal["stage.wrong"]
    lesson_id: str
    consecutive_wrong: int = Field(ge=0)
    selected: Any = None
    expected: Any = None
    client_id: str | None = None
    voice_active: bool | None = None
    snapshot: dict[str, Any] | None = None
    recent_actions: list[dict[str, Any]] | None = None


class StageIdle(BaseModel):
    event: Literal["stage.idle"]
    lesson_id: str | None = None
    idle_sec: int = Field(ge=0)
    client_id: str | None = None
    voice_active: bool | None = None
    snapshot: dict[str, Any] | None = None
    recent_actions: list[dict[str, Any]] | None = None


class ChildSpeak(BaseModel):
    event: Literal["child.speak"]
    transcript: str = Field(max_length=500)
    client_id: str | None = None
    voice_active: bool | None = None
    snapshot: dict[str, Any] | None = None
    recent_actions: list[dict[str, Any]] | None = None


UpEvent = Annotated[Union[scoring.LessonResult, StageWrong, StageIdle, ChildSpeak], Field(discriminator="event")]


class Navigate(BaseModel):
    profile_id: int
    lesson_id: str | None = None
    pack_id: str | None = None
    scene: str | None = None  # 无 lesson_id 时回到伙伴态
    client_id: str | None = None
    client_secret: str | None = Field(default=None, max_length=128)
    voice_active: bool | None = None
    voice_explicit_off: bool | None = None
    quest_slot: int | None = Field(default=None, ge=0, le=2)


class DailyQuestRerollBody(BaseModel):
    slot_index: int = Field(ge=0, le=2)
    pack_id: str | None = Field(default=None, max_length=64)


class PushCommand(BaseModel):
    profile_id: int
    command: dict[str, Any]
    target_client_id: str | None = None
    client_secret: str | None = Field(default=None, max_length=128)


class Playtime(BaseModel):
    seconds: int = Field(ge=1, le=300)
    client_id: str | None = None
    voice_active: bool | None = None
    report_id: str | None = Field(default=None, max_length=64)


class PlaytimeExtend(BaseModel):
    minutes: int = Field(default=15, ge=5, le=60)


class TtsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=240)
    lang: str = Field(default="zh-CN", max_length=24)
    format: Literal["wav", "mp3"] = "wav"


class BridgeSyncBody(BaseModel):
    client_id: str = Field(min_length=4, max_length=64)
    client_secret: str | None = Field(default=None, max_length=128)
    visibility: Literal["visible", "hidden"] = "visible"
    voice_active: bool | None = None
    voice_explicit_off: bool | None = None
    client_seq: int | None = Field(default=None, ge=0)
    reason: str = Field(default="periodic", max_length=32)
    snapshot: dict[str, Any] = Field(default_factory=dict)
    recent_actions: list[dict[str, Any]] | None = None


class BridgeScreenshotRequestBody(BaseModel):
    action: Literal["request", "latest"] = "request"
    reason: str = Field(default="agent_inspect", max_length=120)
    profile_id: int | None = None
    request_id: str | None = Field(default=None, max_length=64)


class BridgeScreenshotUploadBody(BaseModel):
    request_id: str = Field(min_length=4, max_length=64)
    client_id: str = Field(min_length=4, max_length=64)
    data_url: str = Field(min_length=20)
    width: int = Field(default=0, ge=0, le=4096)
    height: int = Field(default=0, ge=0, le=4096)


class RemixBody(BaseModel):
    profile_id: int | None = None
    client_id: str | None = Field(default=None, max_length=80)
    theme: str | None = Field(default=None, max_length=64)
    target: int | None = Field(default=None, ge=1, le=20)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    template: str | None = Field(default=None, max_length=64)
    args_patch: dict[str, Any] | None = None
    html: str | None = None
    subtitle: str | None = Field(default=None, max_length=500)


class AgentNavigateBody(BaseModel):
    profile_id: int | None = None
    client_id: str | None = Field(default=None, max_length=80)
    lesson_id: str | None = None
    pack_id: str | None = None
    kind: str | None = Field(default=None, max_length=32)
    template: str | None = Field(default=None, max_length=64)
    query: str | None = Field(default=None, max_length=120)
    q: str | None = Field(default=None, max_length=120)
    args: dict[str, Any] | None = None
    scene: str | None = None
    media_id: str | None = Field(default=None, max_length=80)
    subtitle: str | None = Field(default=None, max_length=500)
    speak: str | None = Field(default=None, max_length=500)


class AgentCommandBody(BaseModel):
    profile_id: int | None = None
    command: dict[str, Any] | None = None
    commands: list[dict[str, Any]] | None = None
    target_client_id: str | None = None


class FrontendStateReport(BaseModel):
    client_id: str = Field(min_length=1, max_length=80)
    visibility: str = Field(default="visible", max_length=24)
    call_active: bool = False
    call_enabled: bool = True
    voice_explicit_off: bool | None = None
    client_seq: int | None = Field(default=None, ge=0)
    viewport: dict[str, Any] = Field(default_factory=dict)
    stage: dict[str, Any] = Field(default_factory=dict)
    lesson: dict[str, Any] | None = None
    template_state: dict[str, Any] | None = None
    html_summary: dict[str, Any] | None = None
    interactive_actions: list[dict[str, Any]] | None = None
    stage_context: dict[str, Any] | None = None
    subtitle: dict[str, Any] | None = None
    localSpeech: dict[str, Any] | None = None
    shadowProtectTerms: list[str] | None = None
    last_read_prompt: str | None = None
    open_layer: str | None = None


class ScreenshotRequestBody(BaseModel):
    reason: str = Field(default="agent_inspect", max_length=200)
    client_id: str | None = Field(default=None, max_length=80)


class ScreenshotUploadBody(BaseModel):
    request_id: str = Field(min_length=1, max_length=64)
    client_id: str = Field(min_length=1, max_length=80)
    data_url: str = Field(min_length=24, max_length=700_000)
    meta: dict[str, Any] = Field(default_factory=dict)


class StageEvalRequestBody(BaseModel):
    code: str = Field(min_length=1, max_length=16000)
    readonly: bool | None = None
    client_id: str | None = Field(default=None, max_length=80)
    wait_ms: int = Field(default=0, ge=0, le=5000)


class AgentFrontendEvalBody(BaseModel):
    code: str = Field(min_length=1, max_length=16000)
    readonly: bool | None = None
    profile_id: int | None = None
    client_id: str | None = Field(default=None, max_length=80)
    wait_ms: int = Field(default=3000, ge=0, le=5000)


class StageEvalResultBody(BaseModel):
    request_id: str = Field(min_length=1, max_length=64)
    client_id: str = Field(min_length=1, max_length=80)
    ok: bool = True
    result: Any = None
    error: str | None = Field(default=None, max_length=500)
    dom_mutated: bool = False


class AgentStageInteractBody(BaseModel):
    profile_id: int | None = None
    action_id: str | None = Field(default=None, max_length=120)
    label: str | None = Field(default=None, max_length=120)
    query: str | None = Field(default=None, max_length=120)
    index: int | None = Field(default=None, ge=1, le=50)
    value: str | int | float | None = None
    repeat: int = Field(default=1, ge=1, le=40)
    actions: list[dict[str, Any] | str] | None = Field(default=None, max_length=20)
    step_delay_ms: int = Field(default=40, ge=0, le=1000)
    stop_on_error: bool = True
    stop_on_clear: bool = True
    compact: bool = False
    client_id: str | None = Field(default=None, max_length=80)
    wait_ms: int = Field(default=3000, ge=0, le=15000)


class StageInteractResultBody(BaseModel):
    request_id: str = Field(min_length=1, max_length=64)
    client_id: str = Field(min_length=1, max_length=80)
    ok: bool = True
    matched: bool = False
    ambiguous: bool = False
    scope: str | None = Field(default=None, max_length=24)
    matched_action: dict[str, Any] | None = None
    clicked_label: str | None = Field(default=None, max_length=80)
    candidates: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    next_actions: list[dict[str, Any]] = Field(default_factory=list, max_length=32)
    stage_context: dict[str, Any] | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list, max_length=24)
    cleared: bool = False
    stopped_reason: str | None = Field(default=None, max_length=64)
    error: str | None = Field(default=None, max_length=500)


class DynamicLessonCreate(BaseModel):
    lesson_id: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
    pack_id: str = Field(default="island", max_length=64)
    week: int = Field(default=99, ge=1, le=999)
    title: str = Field(min_length=1, max_length=80)
    domain: str = Field(default="literacy", max_length=32)
    kind: Literal["template", "html"] = "template"
    template: str | None = Field(default=None, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)
    html: str | None = None
    subtitle: str | None = Field(default=None, max_length=500)
    hanzi: list[str] = Field(default_factory=list, max_length=32)
    meta: LessonMeta | None = None
    profile_id: int | None = None
    client_id: str | None = Field(default=None, max_length=80)
    navigate_now: bool | None = None
    open_now: bool | None = None

    def should_navigate(self) -> bool:
        if self.navigate_now is not None:
            return bool(self.navigate_now)
        if self.open_now is not None:
            return bool(self.open_now)
        return False


_PRECOMPRESSED_SUFFIXES = frozenset({
    ".woff2", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mp3", ".ogg", ".zip", ".gz", ".br",
})


class _SafeGZipMiddleware:
    """SSE 与已压缩二进制文件直通，文本/JSON/HTML/CSS/JS/SVG 自动 Gzip 压缩（1 Mbps 弱网省流 70%+）。"""

    def __init__(self, app, minimum_size: int = 500, compresslevel: int = 6):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size, compresslevel=compresslevel)

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = (scope.get("path") or "").lower()
        if path.endswith("/stage/stream") or Path(path).suffix in _PRECOMPRESSED_SUFFIXES:
            await self.app(scope, receive, send)
            return
        await self.gzip(scope, receive, send)


class _NoCacheDirs(StaticFiles):
    """课程包静态服务：不暴露 course-pack.json 与 weeks/*.json（含答案/配置），媒体与音频长效缓存。"""

    async def get_response(self, path, scope):
        if Path(path).suffix.lower() == ".json":
            raise HTTPException(404)
        resp = await super().get_response(path, scope)
        if resp.status_code in (200, 206, 304):
            resp.headers.setdefault("Cache-Control", "public, max-age=86400")
        return resp


class _CachedStatic(StaticFiles):
    """通用静态目录（/templates、/media）：开启明确 Cache-Control 与 ETag 条件缓存。"""

    def __init__(self, *args, max_age: int = 3600, **kwargs):
        super().__init__(*args, **kwargs)
        self._cache_control = f"public, max-age={max_age}"

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code in (200, 206, 304):
            resp.headers.setdefault("Cache-Control", self._cache_control)
        return resp


# 明确注册现代字体 MIME 类型（最小容器镜像的 /etc/mime.types 常缺失 .woff2，默认会落回 application/octet-stream）
_FONT_MIME_TYPES: dict[str, str] = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}
for _font_ext, _font_mime in _FONT_MIME_TYPES.items():
    mimetypes.add_type(_font_mime, _font_ext)


_HASHED_DIST_ASSET_RE = re.compile(r"^dist/[a-zA-Z0-9_-]+\.[0-9a-f]{8,16}\.(?:js|css)$")


class _FrontendStatic(StaticFiles):
    """前端 PWA 托管：入口、SW 与 manifest 不缓存，哈希打包产物与字体分片不可变长效缓存，其余短时缓存 + ETag。"""

    async def get_response(self, path, scope):
        norm_path = str(path or "").lstrip("/")
        is_font = norm_path.startswith("fonts/")
        is_hashed_dist = bool(_HASHED_DIST_ASSET_RE.match(norm_path))
        if is_font and scope.get("method") == "OPTIONS":
            return Response(status_code=204, headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
                "Access-Control-Allow-Headers": "*",
                "Access-Control-Max-Age": "86400",
                "Cross-Origin-Resource-Policy": "cross-origin",
            })
        resp = await super().get_response(path, scope)
        if norm_path in {"", ".", "index.html", "sw.js", "manifest.webmanifest"} or norm_path.endswith(".html"):
            resp.headers["Cache-Control"] = "no-cache"
        elif is_hashed_dist and resp.status_code in (200, 206, 304):
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif is_font:
            if norm_path.endswith(".woff2"):
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                resp.headers["Cache-Control"] = "public, max-age=86400"
        elif resp.status_code in (200, 206, 304):
            resp.headers.setdefault("Cache-Control", "public, max-age=300")
        # 仅对 /fonts/ 静态字体资源补充最小范围跨域头与标准字体 MIME（沙箱 srcdoc iframe 需跨域放行）
        if is_font and resp.status_code in (200, 206, 304):
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Methods"] = "GET, HEAD, OPTIONS"
            resp.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
            font_mime = _FONT_MIME_TYPES.get(Path(norm_path).suffix.lower())
            if font_mime:
                resp.headers["content-type"] = font_mime
        return resp


# ---------- 应用工厂 ----------
def create_app(settings: Settings | None = None, ai: AIProvider | None = None, clock=None) -> FastAPI:
    settings = settings or Settings()
    init_db(settings.db_path)
    # 启动迁移：仅清理 dynamic_lessons 中已下线的旧课（island-hanzi* / speak-energy* / 含 energy 回合），
    # 绝不删除 profiles / results / wrong_items / known_hanzi，完整保留用户既有星星与历史统计。
    _mig_conn = connect(settings.db_path)
    try:
        _dyn_rows = _mig_conn.execute("SELECT id, lesson_id, title, template, args_json, html FROM dynamic_lessons").fetchall()
        _retire_ids: list[int] = []
        for _r in _dyn_rows:
            try:
                _parsed_args = json.loads(_r["args_json"] or "{}")
            except Exception:
                _parsed_args = {}
            _is_ret, _ = is_retired_lesson_spec(
                lesson_id=_r["lesson_id"],
                title=_r["title"],
                template=_r["template"],
                args=_parsed_args,
                html=_r["html"],
            )
            if _is_ret:
                _retire_ids.append(int(_r["id"]))
        if _retire_ids:
            _mig_conn.executemany("DELETE FROM dynamic_lessons WHERE id=?", [(_i,) for _i in _retire_ids])
            _mig_conn.commit()
            log.info("retired dynamic_lessons cleaned on startup: count=%s", len(_retire_ids))
    finally:
        _mig_conn.close()
    app = FastAPI(title="小小AI启蒙岛 后端", version="0.1.0",
                  description="阶段1：确定性底座——课程包、档案、记分统计、舞台指令通道、家长算术锁。")
    app.add_middleware(_SafeGZipMiddleware, minimum_size=400, compresslevel=9)
    tz = ZoneInfo(settings.timezone)
    app.state.settings = settings
    app.state.courses = CourseStore(settings.courses_dir)
    app.state.hub = StageHub(settings.event_buffer_size)
    app.state.bridge = FrontendBridgeHub()
    app.state.state_bridge = StateBridge(
        max_snapshot_bytes=settings.bridge_max_snapshot_bytes,
        screenshot_cooldown_sec=settings.bridge_screenshot_cooldown_sec,
        screenshot_max_bytes=settings.bridge_screenshot_max_bytes,
    )
    app.state.ai = ai or make_provider(settings.ai_provider, settings=settings, courses=app.state.courses)
    app.state.clock = clock or (lambda: datetime.now(tz))
    app.state.courses.refresh()
    log.info("kids backend up: packs=%s invalid=%s ai=%s fallback=%s", [p.pack.pack_id for p in app.state.courses.packs()],
             list(app.state.courses.invalid), app.state.ai.name, settings.ai_fallback)

    # ---- 依赖 ----
    def owner_dep(request: Request) -> str:
        return auth.resolve_owner(request, settings)[0]

    def db_dep(request: Request) -> Iterator[sqlite3.Connection]:
        conn = connect(settings.db_path)
        t0 = time.monotonic()
        try:
            yield conn
        except sqlite3.OperationalError as exc:
            err_msg = str(exc)
            if "locked" in err_msg.lower() or "busy" in err_msg.lower():
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                diag = connection_pragmas(conn, settings.db_path)
                log.warning(
                    "sqlite.lock_error method=%s path=%s elapsed_ms=%s journal_mode=%s busy_timeout_ms=%s "
                    "synchronous=%s in_tx=%s err=%s",
                    request.method,
                    request.url.path,
                    elapsed_ms,
                    diag.get("journal_mode"),
                    diag.get("busy_timeout"),
                    diag.get("synchronous"),
                    diag.get("in_transaction"),
                    err_msg[:160],
                )
            if conn.in_transaction:
                conn.rollback()
            raise
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    Owner = Annotated[str, Depends(owner_dep)]
    Db = Annotated[sqlite3.Connection, Depends(db_dep)]

    def try_owner(request: Request) -> str | None:
        try:
            return auth.resolve_owner(request, settings)[0]
        except HTTPException:
            return None

    def row_to_dynamic_lesson(row: sqlite3.Row) -> tuple[str, Lesson, int]:
        raw_meta: dict[str, Any] | None = None
        if "meta_json" in row.keys() and row["meta_json"]:
            try:
                parsed_meta = json.loads(row["meta_json"])
                if isinstance(parsed_meta, dict) and parsed_meta.get("category") and parsed_meta.get("knowledge_points"):
                    raw_meta = parsed_meta
            except Exception:
                raw_meta = None
        meta_obj = LessonMeta.model_validate(raw_meta) if raw_meta else None
        les = Lesson(
            id=row["lesson_id"],
            title=row["title"],
            domain=row["domain"],
            kind=row["kind"],
            template=row["template"],
            args=json.loads(row["args_json"] or "{}"),
            html=row["html"],
            subtitle=row["subtitle"],
            hanzi=json.loads(row["hanzi_json"] or "[]"),
            meta=meta_obj,
        )
        return row["pack_id"], les, int(row["week"])

    def find_dynamic_lesson(conn: sqlite3.Connection, owner: str, lesson_id: str, pack_id: str | None = None) -> tuple[str, Lesson, int] | None:
        if pack_id:
            row = conn.execute(
                "SELECT * FROM dynamic_lessons WHERE owner_id=? AND lesson_id=? AND pack_id=?",
                (owner, lesson_id, pack_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM dynamic_lessons WHERE owner_id=? AND lesson_id=? ORDER BY id DESC LIMIT 1",
                (owner, lesson_id),
            ).fetchone()
        if not row:
            return None
        pk, les, wk = row_to_dynamic_lesson(row)
        retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
        if retired:
            return None
        return pk, les, wk

    def own_profile(conn: sqlite3.Connection, owner: str, pid: int) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM profiles WHERE id=? AND owner_id=?", (pid, owner)).fetchone()
        if row is None:  # 不区分“不存在”和“不是你的”，避免枚举
            raise HTTPException(404, "档案不存在")
        return row

    owner_active_profile_lock = threading.Lock()
    owner_active_profile: dict[str, tuple[int, float]] = {}
    profile_open_layer: dict[int, str | None] = {}

    def _owner_profile_ids(conn: sqlite3.Connection, owner: str) -> list[int]:
        return [int(r["id"]) for r in conn.execute("SELECT id FROM profiles WHERE owner_id=? ORDER BY id", (owner,)).fetchall()]

    def _mark_client_profile_active(
        conn: sqlite3.Connection,
        owner: str,
        pid: int,
        client_id: str | None,
        *,
        now_ts: float,
        migrate_state_if_missing: bool = False,
    ) -> None:
        with owner_active_profile_lock:
            owner_active_profile[owner] = (pid, now_ts)
        if not client_id:
            return
        pids = _owner_profile_ids(conn, owner)
        if len(pids) <= 1:
            return
        sb_detached = app.state.state_bridge.detach_client_from_profiles(
            pids,
            client_id,
            keep_pid=pid,
            migrate_state_if_missing=migrate_state_if_missing,
            now=now_ts,
        )
        hub_detached = app.state.bridge.detach_client_from_profiles(
            pids,
            client_id,
            keep_pid=pid,
        )
        if sb_detached or hub_detached:
            log.info(
                "client.profile_migrated owner=%s client_id=%s keep_pid=%s sb=%s hub=%s",
                owner,
                client_id,
                pid,
                sb_detached,
                hub_detached,
            )

    def _record_profile_open_layer(pid: int, open_layer: Any) -> None:
        val = str(open_layer) if open_layer else None
        with owner_active_profile_lock:
            profile_open_layer[pid] = val

    def _resolve_latest_open_layer(pid: int, *, now_ts: float) -> str | None:
        with owner_active_profile_lock:
            if pid in profile_open_layer:
                return profile_open_layer[pid]
        bridge_st = app.state.state_bridge.status(pid, now=now_ts)
        hub_state = app.state.bridge.get_state(pid)
        sb_snap = bridge_st.get("snapshot") if isinstance(bridge_st.get("snapshot"), dict) else {}
        hub_snap = hub_state.get("state") if isinstance(hub_state.get("state"), dict) else {}
        return sb_snap.get("open_layer") or hub_snap.get("open_layer")

    def resolve_agent_profile(conn: sqlite3.Connection, owner: str, pid: int | None) -> sqlite3.Row:
        if pid is not None:
            return own_profile(conn, owner, pid)
        rows = conn.execute("SELECT * FROM profiles WHERE owner_id=? ORDER BY id", (owner,)).fetchall()
        if not rows:
            raise HTTPException(404, "当前访客尚未创建孩子档案")
        if len(rows) == 1:
            return rows[0]
        by_id = {int(r["id"]): r for r in rows}
        pids = list(by_id.keys())
        now_ts = app.state.clock().timestamp()
        sb_pid, sb_cid = app.state.state_bridge.pick_most_active_profile(pids, now=now_ts)
        if sb_pid in by_id:
            log.info("agent.profile.resolved owner=%s resolved_pid=%s source=state_bridge client_id=%s", owner, sb_pid, sb_cid)
            return by_id[sb_pid]
        hub_pid, hub_cid = app.state.bridge.pick_most_active_profile(pids)
        if hub_pid in by_id:
            log.info("agent.profile.resolved owner=%s resolved_pid=%s source=frontend_hub client_id=%s", owner, hub_pid, hub_cid)
            return by_id[hub_pid]
        with owner_active_profile_lock:
            last_rec = owner_active_profile.get(owner)
        if last_rec and last_rec[0] in by_id:
            log.info("agent.profile.resolved owner=%s resolved_pid=%s source=last_active", owner, last_rec[0])
            return by_id[last_rec[0]]
        return rows[0]

    def tonglu_meta(request: Request | None, owner: str) -> dict[str, str]:
        if request is None:
            return {"_owner_id": owner, "_site_id": settings.tonglu_site_id or "kids-island"}
        return {
            "_owner_id": owner,
            "_site_id": (request.headers.get("x-supai-site") or settings.tonglu_site_id or "kids-island").strip()[:64],
            "_supai_token": (request.headers.get("x-supai-token") or "").strip(),
            "_tonglu_api_base": (request.headers.get("x-supai-api-base") or settings.tonglu_api_base or "").strip().rstrip("/"),
        }

    def parent_guard(request: Request, owner: Owner, x_parent_token: Annotated[str | None, Header()] = None,
                     parent_token: str | None = Query(default=None)) -> str:
        # 优先请求头 -> HttpOnly Cookie -> query 兜底（兼容站点反向代理剥离自定义请求头/Cookie，令牌本身为短时 owner 绑定 HMAC）
        token = x_parent_token or request.cookies.get("kids_parent_token") or parent_token
        if not auth.check_parent_token(settings, owner, token, app.state.clock().timestamp()):
            raise HTTPException(403, "需要先通过家长算术锁")
        return owner

    Parent = Annotated[str, Depends(parent_guard)]

    def day_now() -> tuple[str, str]:
        n = app.state.clock()
        return n.date().isoformat(), n.isoformat(timespec="seconds")

    def week_key() -> str:
        y, w, _ = app.state.clock().isocalendar()
        return f"{y}-W{w:02d}"

    def profile_out(row: sqlite3.Row) -> dict[str, Any]:
        keys = row.keys()
        eq = row["equipped_outfit"] if "equipped_outfit" in keys else ""
        eyecare = bool(row["eyecare_enabled"]) if "eyecare_enabled" in keys else True
        return {"id": row["id"], "nickname": row["nickname"], "theme": row["theme"], "stars": row["stars"],
                "unlocked_outfits": json.loads(row["unlocked_outfits"]),
                "equipped_outfit": eq or "",
                "daily_limit_minutes": row["daily_limit_minutes"],
                "eyecare_enabled": eyecare,
                "difficulty": row["difficulty"],
                "parent_note": row["parent_note"], "parent_note_week": row["parent_note_week"],
                "created_at": row["created_at"]}

    def _validate_optional_client_id(raw: str | None) -> str | None:
        if raw is None or raw == "":
            return None
        try:
            return validate_client_id(raw)
        except ValueError as e:
            raise HTTPException(
                422,
                detail={"error": "invalid_client_id", "message": str(e)},
            ) from e

    def _read_client_secret(request: Request, body_secret: str | None = None) -> str | None:
        raw = body_secret if (isinstance(body_secret, str) and body_secret.strip()) else request.headers.get("x-kids-client-secret")
        return raw.strip() if raw and raw.strip() else None

    def _guard_agent_stage_switch_voice_on(pid: int, target_cid: str | None, *, now_ts: float, action: str) -> None:
        """目标 #1010 硬门禁：目标端明确处于关闭语音通话态时，严禁远端 Agent 主动切走玩家当前关卡。"""
        if app.state.state_bridge.is_voice_explicitly_off(pid, client_id=target_cid, now=now_ts, strict_explicit=True):
            log.warning(
                "agent.stage_switch.blocked_voice_off profile=%s action=%s target_client_id=%s",
                pid,
                action,
                target_cid,
            )
            raise HTTPException(
                409,
                detail={
                    "error": "target_voice_call_off",
                    "message": "当前玩家已关闭语音通话，严禁远端自动切换关卡",
                    "target_client_id": target_cid,
                    "correction_hint": "请先引导孩子或家长点击顶栏语音通话按钮开启通话，待语音状态同步后再发起切课。",
                },
            )

    def _guard_agent_stage_switch_parent_private(pid: int, target_cid: str | None, *, now_ts: float, action: str) -> None:
        """目标 #1142 透明反馈门禁：当前活跃端处于家长私密区（家长锁或家长看板）时，保护家长隐私与未保存操作，
        返回清晰结构化 409 target_parent_private_open，杜绝无声阻断或误报为语音关闭。"""
        open_layer = _resolve_latest_open_layer(pid, now_ts=now_ts)
        if str(open_layer or "") in ("parent_private", "parent-lock-layer", "parent-layer"):
            log.warning(
                "agent.stage_switch.blocked_parent_private profile=%s action=%s target_client_id=%s open_layer=%s",
                pid,
                action,
                target_cid,
                open_layer,
            )
            raise HTTPException(
                409,
                detail={
                    "error": "target_parent_private_open",
                    "message": "当前页面停留在家长区（家长锁或家长看板），为保护家长隐私与操作暂不自动切课；请先关闭家长区后再试",
                    "open_layer": "parent_private",
                    "target_client_id": target_cid,
                    "user_prompt_hint": "请先点右上角关掉家长区回到主界面，波波马上帮你切到这节课哦",
                },
            )

    def emit(
        pid: int,
        commands: list[dict[str, Any]],
        *,
        target_client_id: str | None = None,
        source: str | None = None,
    ) -> list[int]:
        ids = []
        for raw in commands:
            try:
                cmd = parse_command(raw, settings.max_html_bytes)
                if cmd.get("op") == "stage.show" and cmd.get("kind") == "html":
                    validate_sandbox_html(cmd["html"], max_html_bytes=settings.max_html_bytes)
                ids.append(app.state.hub.publish(pid, cmd, target_client_id=target_client_id, source=source)["id"])
            except (ValidationError, ValueError) as e:
                log.warning("drop invalid command profile=%s err=%s", pid, str(e)[:200])
        return ids

    def signal(
        pid: int,
        name: str,
        ctx: dict[str, Any],
        *,
        owner: str = "",
        request: Request | None = None,
        client_id: str | None = None,
        inline_snapshot: dict[str, Any] | None = None,
        recent_actions: list[dict[str, Any]] | None = None,
        silent: bool = False,
        voice_active: bool | None = None,
    ) -> list[int]:
        bridge: StateBridge = app.state.state_bridge
        now_ts = app.state.clock().timestamp()
        try:
            merged = bridge.build_context(
                pid,
                base=ctx,
                client_id=client_id,
                inline_snapshot=inline_snapshot,
                recent_actions=recent_actions,
                now=now_ts,
            )
        except ValueError as e:
            raise HTTPException(422, str(e))
        payload_bytes = serialized_size(merged)
        provider_ctx = {**merged, **tonglu_meta(request, owner or "local_owner")} if owner or request else dict(merged)
        target_cid = client_id or merged.get("active_client_id")
        snap_voice = inline_snapshot.get("voice_active") if isinstance(inline_snapshot, dict) else None
        explicit_voice_off = bridge.is_voice_explicitly_off(pid, client_id=target_cid, now=now_ts, strict_explicit=True)
        if explicit_voice_off:
            provider_ctx["_voice_explicit_off"] = True
            provider_ctx["_voice_call_off"] = True
        elif voice_active is False or (voice_active is None and snap_voice is False):
            provider_ctx["_voice_call_off"] = True
        elif voice_active is None and bridge.is_voice_explicitly_off(pid, client_id=target_cid, now=now_ts):
            provider_ctx["_voice_call_off"] = True
        raw_cmds = app.state.ai.on_signal(name, provider_ctx)
        if silent:
            raw_cmds = []
        elif explicit_voice_off and raw_cmds:
            blocked_ops = [c.get("op") for c in raw_cmds if isinstance(c, dict) and c.get("op") in ("stage.show", "stage.interact")]
            if blocked_ops:
                log.warning(
                    "signal.stage_switch.blocked_voice_off profile=%s signal=%s target_client_id=%s ops=%s",
                    pid,
                    name,
                    target_cid,
                    blocked_ops,
                )
                raw_cmds = [c for c in raw_cmds if not (isinstance(c, dict) and c.get("op") in ("stage.show", "stage.interact"))]
        ids = emit(pid, raw_cmds, target_client_id=target_cid, source=f"signal:{name}")
        fb_reason = None
        if isinstance(app.state.ai, TongluSiteProvider) and owner:
            diag = app.state.ai.diag_for(owner, provider_ctx.get("_site_id"))
            if diag.get("mode") == "fallback":
                fb_reason = diag.get("last_reason")
        bridge.record_trigger(
            pid,
            signal=name,
            provider=app.state.ai.name,
            client_id=merged.get("client_id"),
            payload_bytes=payload_bytes,
            command_ops=[c.get("op", "?") for c in raw_cmds if isinstance(c, dict)],
            outcome="silent" if silent else ("ok" if ids else "noop"),
            fallback_reason=fb_reason,
            now=now_ts,
        )
        return ids

    # ---- 基础 ----
    @app.get("/healthz", tags=["system"])
    def healthz(conn: Db):
        conn.execute("SELECT 1").fetchone()
        courses: CourseStore = app.state.courses
        return {"status": "ok", "db": "ok", "bridge": "ok", "packs": [p.pack.pack_id for p in courses.packs()],
                "invalid_packs": courses.invalid, "ai_provider": app.state.ai.name, "ai_fallback": settings.ai_fallback}

    @app.get("/_supai/whoami", tags=["system"])
    def whoami(request: Request):
        oid, source = auth.resolve_owner(request, settings)
        return {"id": oid, "source": source, "local": source == "local_fallback"}

    _SPOOF_TRUST_KEYS = {
        "viewer_is_site_owner_or_admin",
        "viewer_trust",
        "viewer_role",
        "allow_debug_and_master_notify",
        "is_admin",
        "is_owner",
        "is_site_owner",
    }

    def _strip_spoofed_trust(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: _strip_spoofed_trust(v) for k, v in obj.items() if k not in _SPOOF_TRUST_KEYS}
        if isinstance(obj, list):
            return [_strip_spoofed_trust(v) for v in obj]
        return obj

    # ---- 档案 ----
    @app.get("/api/profiles", tags=["profiles"])
    def list_profiles(owner: Owner, conn: Db):
        rows = conn.execute("SELECT * FROM profiles WHERE owner_id=? ORDER BY id", (owner,)).fetchall()
        return [profile_out(r) for r in rows]

    @app.post("/api/profiles", status_code=201, tags=["profiles"])
    def create_profile(body: ProfileCreate, owner: Owner, conn: Db):
        n = conn.execute("SELECT COUNT(*) FROM profiles WHERE owner_id=?", (owner,)).fetchone()[0]
        if n >= MAX_PROFILES_PER_OWNER:
            raise HTTPException(409, f"每个账号最多 {MAX_PROFILES_PER_OWNER} 个孩子档案")
        cur = conn.execute("INSERT INTO profiles(owner_id,nickname,theme,daily_limit_minutes,created_at) VALUES (?,?,?,?,?)",
                           (owner, body.nickname.strip(), body.theme, settings.default_daily_limit_minutes, day_now()[1]))
        conn.commit()
        return profile_out(own_profile(conn, owner, cur.lastrowid))

    @app.get("/api/profiles/{pid}", tags=["profiles"])
    def get_profile(pid: int, owner: Owner, conn: Db):
        return profile_out(own_profile(conn, owner, pid))

    @app.patch("/api/profiles/{pid}", tags=["profiles"])
    def patch_profile(pid: int, body: ProfilePatch, owner: Owner, conn: Db):
        row = own_profile(conn, owner, pid)
        eq = row["equipped_outfit"] if "equipped_outfit" in row.keys() else ""
        if body.equipped_outfit is not None:
            cand = body.equipped_outfit.strip()
            if cand:
                owned = set(json.loads(row["unlocked_outfits"])) | set(scoring.unlocked_for(row["stars"], app.state.courses.outfits()))
                if cand not in owned:
                    raise HTTPException(403, "该配饰尚未解锁")
            eq = cand
        conn.execute("UPDATE profiles SET nickname=?, theme=?, equipped_outfit=? WHERE id=?",
                     ((body.nickname or row["nickname"]).strip(), body.theme or row["theme"], eq, pid))
        conn.commit()
        return profile_out(own_profile(conn, owner, pid))

    _PROFILE_CASCADE_TABLES = (
        "wrong_review_queue",
        "wrong_items",
        "results",
        "known_hanzi",
        "daily_usage",
        "profile_star_settings",
        "game_sessions",
        "star_ledger",
        "learning_skills",
        "learning_memory_meta",
        "learning_memory_revisions",
        "sunday_task_logs",
        "daily_quests",
        "profile_category_prefs",
    )

    @app.delete("/api/profiles/{pid}", tags=["profiles"])
    def delete_profile(pid: int, owner: Owner, conn: Db):
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        own_profile(conn, owner, pid)
        total = conn.execute("SELECT COUNT(*) FROM profiles WHERE owner_id=?", (owner,)).fetchone()[0]
        if total <= 1:
            if conn.in_transaction:
                conn.rollback()
            raise HTTPException(409, "至少保留 1 个孩子档案，不能删除最后一个档案")
        for tbl in _PROFILE_CASCADE_TABLES:
            conn.execute(f"DELETE FROM {tbl} WHERE profile_id=?", (pid,))
        conn.execute("DELETE FROM profiles WHERE id=? AND owner_id=?", (pid, owner))
        conn.commit()
        try:
            learning_memory.delete_memory_file(settings.resolved_learning_memory_dir(), pid)
        except Exception as exc:
            log.warning("delete profile memory file failed owner=%s pid=%s err=%s", owner, pid, exc)
        # 顺手清理内存态中该档案的舞台/桥接残留，防止内存泄露
        app.state.state_bridge.drop(pid)
        app.state.bridge.drop(pid)
        with owner_active_profile_lock:
            cur_act = owner_active_profile.get(owner)
            if cur_act and cur_act[0] == pid:
                owner_active_profile.pop(owner, None)
            profile_open_layer.pop(pid, None)
        for attr in ("_events", "_state", "_subs", "_queues", "_clients", "_states", "_actions", "_screenshots"):
            for obj in (app.state.hub, app.state.bridge, app.state.state_bridge):
                store = getattr(obj, attr, None)
                if isinstance(store, dict):
                    store.pop(pid, None)
        remaining = max(0, int(total) - 1)
        log.info("profile deleted owner=%s pid=%s remaining=%s", owner, pid, remaining)
        return {"deleted": True, "deleted_id": pid, "remaining_count": remaining}

    # ---- 家长算术锁与后台 ----
    @app.post("/api/parent/challenge", tags=["parent"])
    def parent_challenge(owner: Owner):
        return auth.new_challenge(settings, owner, now=app.state.clock().timestamp())

    @app.post("/api/parent/unlock", tags=["parent"])
    def parent_unlock(body: UnlockBody, owner: Owner, request: Request, response: Response):
        tok = auth.solve_challenge(settings, owner, body.challenge, body.answer, app.state.clock().timestamp())
        if tok is None:
            log.info("parent unlock rejected owner=%s", owner)
            raise HTTPException(403, "答案不对或题目已过期")
        if body.set_cookie:
            is_https = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower().startswith("https")
            response.set_cookie(
                key="kids_parent_token",
                value=tok,
                max_age=settings.parent_token_ttl_sec,
                path="/api/parent",
                httponly=True,
                samesite="lax",
                secure=is_https,
            )
        return {"parent_token": tok, "expires_in": settings.parent_token_ttl_sec}

    @app.get("/api/parent/profiles/{pid}/report", tags=["parent"])
    def parent_report(pid: int, owner: Parent, conn: Db, days: int = Query(7, ge=1, le=90), weeks: int = Query(4, ge=1, le=12)):
        row = own_profile(conn, owner, pid)
        today, now = day_now()
        now_ts = app.state.clock().timestamp()
        mem_dir = settings.resolved_learning_memory_dir()
        note_text = (row["parent_note"] or "").strip()
        return {
            "profile": profile_out(row),
            "stats": scoring.stats(conn, row, sorted(app.state.courses.domain_ids()), today, days, courses=app.state.courses),
            "weekly_trend": scoring.weekly_trend(conn, pid, today, weeks),
            "hanzi_heatmap": scoring.hanzi_heatmap(conn, pid, app.state.courses),
            "sunday_tasks": scoring.sunday_tasks(conn, pid, app.state.courses),
            "wrong_book": scoring.wrong_book(conn, pid, courses=app.state.courses),
            "known_hanzi": scoring.known_hanzi(conn, pid),
            "playtime": scoring.playtime_status(conn, row, today),
            "parent_note_sync": {
                "note": note_text,
                "week": row["parent_note_week"] or "",
                "synced_to_director": bool(note_text),
                "ai_provider": app.state.ai.name,
            },
            "star_quota": star_policy.get_quota(conn, row, day=today, now=now, now_ts=now_ts),
            "star_settings": star_policy.get_star_settings(conn, pid, now),
            "star_ledger": star_policy.list_ledger(conn, pid, limit=20),
            "learning_memory": learning_memory.get_learning_memory(
                conn, row, mem_dir, now=now, section="full", include_revisions=True
            ),
            "learning_preferences": learning_prefs.get_profile_preferences(conn, pid, courses=app.state.courses),
        }

    @app.get("/api/parent/profiles/{pid}/learning-preferences", tags=["parent"])
    def parent_get_learning_preferences(pid: int, owner: Parent, conn: Db):
        own_profile(conn, owner, pid)
        return learning_prefs.get_profile_preferences(conn, pid, courses=app.state.courses)

    @app.put("/api/parent/profiles/{pid}/learning-preferences", tags=["parent"])
    def parent_set_learning_preferences(
        pid: int,
        body: learning_prefs.LearningPreferencesUpdateBody,
        request: Request,
        owner: Parent,
        conn: Db,
    ):
        row = own_profile(conn, owner, pid)
        today, now_s = day_now()
        try:
            updated = learning_prefs.set_profile_preferences(
                conn,
                pid,
                body.modes,
                now=now_s,
                reset_default=body.reset_default,
                courses=app.state.courses,
            )
        except ValueError as e:
            msg = str(e)
            if msg == "at_least_one_open_category":
                raise HTTPException(
                    400,
                    detail={
                        "error": "at_least_one_open_category",
                        "message": "至少需要保留 1 个开放课程类别，防止孩子没有课程可玩",
                    },
                )
            raise HTTPException(422, detail={"error": "invalid_learning_preferences", "message": msg})

        quest_refreshed = daily_quest.reconcile_daily_quest_with_prefs(
            conn,
            row,
            app.state.courses,
            today,
            now_s,
            force_refresh_uncompleted=True,
        )
        app.state.state_bridge.record_action(
            pid,
            {
                "action": "parent.learning_prefs_updated",
                "prioritized": updated["prioritized"],
                "blocked": updated["blocked"],
                "reset_default": body.reset_default,
            },
            now=app.state.clock().timestamp(),
        )
        app.state.bridge.push_agent_event(
            pid,
            "parent.learning_prefs_updated",
            (
                f"家长更新学习方向：重点多推={','.join(updated['prioritized_names']) or '无'}；"
                f"完全屏蔽={','.join(updated['blocked_names']) or '无'}"
            ),
            {
                "prioritized": updated["prioritized"],
                "blocked": updated["blocked"],
                "reset_default": body.reset_default,
            },
        )
        log.info(
            "parent learning prefs saved profile=%s prioritized=%s blocked=%s quest_refreshed=%s",
            pid,
            updated["prioritized"],
            updated["blocked"],
            quest_refreshed,
        )
        return {**updated, "daily_quest_refreshed": quest_refreshed}

    @app.get("/api/profiles/{pid}/learning-preferences", tags=["profiles"])
    def get_profile_learning_preferences(pid: int, owner: Owner, conn: Db):
        """孩子端只读查询当前档案的课程方向偏好（用于前端目录过滤与提示，不含家长敏感信息）。"""
        own_profile(conn, owner, pid)
        return learning_prefs.get_profile_preferences(conn, pid, courses=app.state.courses)

    @app.post("/api/parent/profiles/{pid}/sunday-tasks/{week}", tags=["parent"])
    def toggle_sunday_task(pid: int, week: int, body: SundayTaskBody, owner: Parent, conn: Db):
        own_profile(conn, owner, pid)
        if week < 1 or week > 12:
            raise HTTPException(422, "周次必须在 1～12 之间")
        now = day_now()[1]
        res = scoring.set_sunday_task(conn, pid, week, body.completed, body.note, now)
        log.info("parent sunday_task profile=%s week=%s completed=%s", pid, week, res["completed"])
        return {**res, "sunday_tasks": scoring.sunday_tasks(conn, pid, app.state.courses)}

    @app.post("/api/parent/profiles/{pid}/note/deliver", tags=["parent"])
    def deliver_parent_note(pid: int, request: Request, owner: Parent, conn: Db):
        """将当前已保存的家长叮嘱交由 AI 导演立刻轻声转达给孩子，便于家长验证直达闭环。"""
        row = own_profile(conn, owner, pid)
        note_text = (row["parent_note"] or "").strip()
        if not note_text:
            raise HTTPException(422, "请先填写并保存爸爸妈妈的叮嘱")
        ids = signal(
            pid,
            "parent.note_updated",
            {
                "nickname": row["nickname"],
                "total_stars": row["stars"],
                "parent_note": note_text,
                "parent_note_week": row["parent_note_week"],
                "deliver_now": True,
            },
            owner=owner,
            request=request,
        )
        # 当 ai_provider=none 时，仍发一条确定性温柔字幕保证家长测试可验证
        if not ids:
            ids = emit(pid, [{
                "op": "subtitle.speak",
                "text": f"波波悄悄告诉你，爸爸妈妈给{row['nickname']}留了小叮嘱：{note_text[:80]}",
                "mood": "gentle",
                "advisory": True,
                "event_kind": "parent_note",
            }])
        app.state.bridge.push_agent_event(pid, "parent.note_delivered", f"已转达家长叮嘱：{note_text[:60]}", {"parent_note": note_text[:200]})
        return {"ok": True, "event_ids": ids, "parent_note": note_text, "ai_provider": app.state.ai.name}

    @app.patch("/api/parent/profiles/{pid}/star-settings", tags=["parent"])
    def parent_star_settings(pid: int, body: star_policy.StarSettingsPatchBody, owner: Parent, conn: Db):
        own_profile(conn, owner, pid)
        today, now = day_now()
        now_ts = app.state.clock().timestamp()
        updated = star_policy.update_star_settings(conn, pid, body, now)
        row = own_profile(conn, owner, pid)
        log.info("parent star settings saved profile=%s cfg=%s", pid, updated)
        return {
            "star_settings": updated,
            "star_quota": star_policy.get_quota(conn, row, day=today, now=now, now_ts=now_ts),
        }

    @app.post("/api/parent/profiles/{pid}/stars/adjust", tags=["parent"])
    def parent_stars_adjust(pid: int, body: star_policy.ParentStarAdjustBody, owner: Parent, conn: Db):
        row = own_profile(conn, owner, pid)
        today, now = day_now()
        now_ts = app.state.clock().timestamp()
        res = star_policy.parent_adjust_stars(
            conn, row, body, outfits=app.state.courses.outfits(), day=today, now=now, now_ts=now_ts
        )
        sync_cmd = res.pop("sync_command", None)
        event_ids = emit(pid, [sync_cmd]) if sync_cmd else []
        return {**res, "event_ids": event_ids}

    @app.get("/api/parent/profiles/{pid}/star-ledger", tags=["parent"])
    def parent_star_ledger(pid: int, owner: Parent, conn: Db, limit: int = Query(20, ge=1, le=100)):
        own_profile(conn, owner, pid)
        return {"ledger": star_policy.list_ledger(conn, pid, limit=limit)}

    @app.get("/api/parent/profiles/{pid}/learning-memory", tags=["parent"])
    def parent_learning_memory(pid: int, owner: Parent, conn: Db):
        row = own_profile(conn, owner, pid)
        _, now = day_now()
        return learning_memory.get_learning_memory(
            conn, row, settings.resolved_learning_memory_dir(), now=now, section="full", include_revisions=True
        )

    @app.post("/api/parent/profiles/{pid}/learning-memory/edit", tags=["parent"])
    def parent_learning_memory_edit(pid: int, body: learning_memory.LearningMemoryPatchRequest, owner: Parent, conn: Db):
        row = own_profile(conn, owner, pid)
        today, now = day_now()
        try:
            res = learning_memory.patch_learning_memory(
                conn,
                row,
                settings.resolved_learning_memory_dir(),
                body.ops,
                actor="parent",
                summary=body.summary or "家长看板校正",
                day=today,
                now=now,
            )
        except ValueError as e:
            raise HTTPException(422, str(e))
        return res

    class RollbackMemoryBody(BaseModel):
        revision_id: int = Field(ge=1)

    @app.post("/api/parent/profiles/{pid}/learning-memory/rollback", tags=["parent"])
    def parent_learning_memory_rollback(pid: int, body: RollbackMemoryBody, owner: Parent, conn: Db):
        row = own_profile(conn, owner, pid)
        _, now = day_now()
        try:
            return learning_memory.rollback_learning_memory(
                conn, row, settings.resolved_learning_memory_dir(), body.revision_id, now=now
            )
        except KeyError as e:
            raise HTTPException(404, str(e))

    @app.patch("/api/parent/profiles/{pid}/settings", tags=["parent"])
    def parent_settings(pid: int, body: ParentSettings, request: Request, owner: Parent, conn: Db):
        row = own_profile(conn, owner, pid)
        note, note_week = row["parent_note"], row["parent_note_week"]
        note_changed = body.parent_note is not None
        if note_changed:
            note, note_week = body.parent_note.strip(), week_key()
        cur_eyecare = int(row["eyecare_enabled"]) if "eyecare_enabled" in row.keys() else 1
        new_eyecare = cur_eyecare if body.eyecare_enabled is None else (1 if body.eyecare_enabled else 0)
        conn.execute(
            "UPDATE profiles SET daily_limit_minutes=?, eyecare_enabled=?, difficulty=?, parent_note=?, parent_note_week=? WHERE id=?",
            (body.daily_limit_minutes or row["daily_limit_minutes"], new_eyecare, body.difficulty or row["difficulty"],
             note, note_week, pid),
        )
        conn.commit()
        if note_changed:
            app.state.state_bridge.record_action(
                pid,
                {"action": "parent.note_updated", "week": note_week, "has_note": bool(note)},
                now=app.state.clock().timestamp(),
            )
            app.state.bridge.push_agent_event(
                pid,
                "parent.note_updated",
                f"家长更新本周叮嘱（{note_week}）" if note else "家长清空本周叮嘱",
                {"parent_note": note[:200], "parent_note_week": note_week},
            )
            signal(
                pid,
                "parent.note_updated",
                {
                    "nickname": row["nickname"],
                    "total_stars": row["stars"],
                    "parent_note": note,
                    "parent_note_week": note_week,
                    "deliver_now": False,
                },
                owner=owner,
                request=request,
                silent=True,
            )
        log.info("parent settings saved profile=%s fields=%s", pid, sorted(body.model_dump(exclude_none=True)))
        return profile_out(own_profile(conn, owner, pid))

    @app.delete("/api/parent/profiles/{pid}", status_code=204, tags=["parent"])
    def parent_delete(pid: int, owner: Parent, conn: Db):
        own_profile(conn, owner, pid)
        conn.execute("DELETE FROM profiles WHERE id=?", (pid,))
        conn.commit()
        learning_memory.delete_memory_file(settings.resolved_learning_memory_dir(), pid)
        app.state.hub.drop(pid)
        app.state.state_bridge.drop(pid)

    # ---- 课程 ----
    def _platform_tts_configured() -> bool:
        base = (settings.supai_platform_url or "").strip().rstrip("/")
        return bool(base and (base.startswith("http://") or base.startswith("https://")))

    def _optional_profile_prefs(
        conn: sqlite3.Connection,
        request: Request,
        profile_id: int | None,
    ) -> dict[str, Any] | None:
        if profile_id is None:
            return None
        owner = try_owner(request)
        if not owner:
            return None
        row = conn.execute("SELECT id FROM profiles WHERE id=? AND owner_id=?", (profile_id, owner)).fetchone()
        if row is None:
            return None
        return learning_prefs.get_profile_preferences(conn, profile_id)

    @app.get("/api/courses", tags=["courses"])
    def list_courses(
        request: Request,
        conn: Db,
        profile_id: int | None = Query(default=None, ge=1),
    ):
        cs: CourseStore = app.state.courses
        prefs = _optional_profile_prefs(conn, request, profile_id)
        blocked_set = set((prefs or {}).get("blocked") or ())
        packs_out = []
        for lp in cs.packs():
            if prefs and blocked_set:
                kept_lessons = 0
                kept_weeks = 0
                used_domains: set[str] = set()
                for w in lp.pack.weeks:
                    w_kept = 0
                    for les in w.lessons:
                        cid = learning_prefs.resolve_lesson_category(les, pack_id=lp.pack.pack_id)
                        if cid not in blocked_set:
                            w_kept += 1
                            used_domains.add(les.domain)
                    if w_kept > 0:
                        kept_weeks += 1
                        kept_lessons += w_kept
                doms = [d.model_dump() for d in lp.pack.domains if d.id in used_domains]
            else:
                kept_weeks = len(lp.pack.weeks)
                kept_lessons = len(lp.lessons)
                doms = [d.model_dump() for d in lp.pack.domains]
            packs_out.append({
                "pack_id": lp.pack.pack_id,
                "title": lp.pack.title,
                "description": lp.pack.description,
                "weeks": kept_weeks,
                "lessons": kept_lessons,
                "domains": doms,
                "outfits": [o.model_dump() for o in lp.pack.outfits],
            })
        resp: dict[str, Any] = {
            "packs": packs_out,
            "invalid": cs.invalid,
            "platform_tts_configured": _platform_tts_configured(),
        }
        if prefs is not None:
            resp["learning_preferences"] = {
                "prioritized": prefs["prioritized"],
                "blocked": prefs["blocked"],
                "hanzi_curriculum_blocked": learning_prefs.is_category_blocked("literacy", prefs),
            }
        return resp

    def _pack_or_404(pack_id: str):
        lp = app.state.courses.get(pack_id)
        if lp is None:
            raise HTTPException(404, "课程包不存在")
        return lp

    @app.get("/api/courses/{pack_id}/catalog", tags=["courses"])
    def course_catalog(
        pack_id: str,
        request: Request,
        conn: Db,
        view: str = Query(default="full"),
        profile_id: int | None = Query(default=None, ge=1),
    ):
        if view not in ("full", "summary"):
            raise HTTPException(422, "不支持的 view 参数，仅支持 full 或 summary")
        lp = _pack_or_404(pack_id)
        out = catalog_summary(lp) if view == "summary" else catalog(lp)
        owner = try_owner(request)
        if owner:
            rows = conn.execute(
                "SELECT * FROM dynamic_lessons WHERE owner_id=? AND pack_id=? ORDER BY week, id",
                (owner, pack_id),
            ).fetchall()
            if rows:
                by_week: dict[int, list[dict[str, Any]]] = {}
                for r in rows:
                    _, les, wk = row_to_dynamic_lesson(r)
                    retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
                    if retired:
                        continue
                    item = {
                        "id": les.id, "pack_id": pack_id, "title": les.title, "domain": les.domain,
                        "kind": les.kind, "template": les.template, "week": wk, "order": len(by_week.get(wk, [])),
                        "placeholder": False, "asset_exists": True, "dynamic": True,
                    }
                    if view == "full" and les.hanzi:
                        item["hanzi"] = list(les.hanzi)
                    if les.meta is not None:
                        item["meta"] = compact_meta(les.meta)
                    by_week.setdefault(wk, []).append(item)
                    if "by_domain" in out:
                        out["by_domain"].setdefault(les.domain, []).append(les.id)
                for wk, items in sorted(by_week.items()):
                    out["weeks"].append({"week": wk, "title": "波波现场定制关", "stage": "AI", "lessons": items})
        prefs = _optional_profile_prefs(conn, request, profile_id)
        if prefs is not None:
            out = learning_prefs.filter_catalog_by_prefs(out, prefs)
        records_index: dict[str, Any] | None = None
        if owner and profile_id is not None:
            prow_cat = conn.execute(
                "SELECT id FROM profiles WHERE id=? AND owner_id=?",
                (profile_id, owner),
            ).fetchone()
            if prow_cat is not None:
                records_index = scoring.lesson_learning_records(conn, int(prow_cat["id"]))
                for w in out.get("weeks") or []:
                    for les_item in w.get("lessons") or []:
                        lid = str(les_item.get("id") or "")
                        if lid:
                            rec = scoring.resolve_lesson_record(records_index, pack_id, lid)
                            scoring.attach_learning_record(les_item, rec, compact=True)
        raw_bytes = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        etag = f'"cat-{hashlib.sha256((f"{pack_id}|{view}|{owner or ""}|{profile_id or ""}|").encode("utf-8") + raw_bytes).hexdigest()[:24]}"'
        cache_ctrl = "private, no-cache, must-revalidate" if records_index is not None else "private, max-age=60, must-revalidate"
        headers = {"ETag": etag, "Cache-Control": cache_ctrl, "Vary": "Accept-Encoding"}
        inm = (request.headers.get("if-none-match") or "").strip()
        if inm and (inm == etag or etag in {t.strip() for t in inm.split(",")}):
            return Response(status_code=304, headers=headers)
        return JSONResponse(content=out, headers=headers)

    @app.post("/api/courses/dynamic/lessons", status_code=201, tags=["courses"])
    def upsert_dynamic_lesson(body: DynamicLessonCreate, owner: Owner, conn: Db):
        """Agent / 调试用：动态新增或更新一节互动关卡（持久化到当前账号 SQLite），可选立即跳关展示。"""
        cs: CourseStore = app.state.courses
        allowed_domains = cs.domain_ids() | {c.domain for c in load_knowledge_catalog().categories}
        if body.domain not in allowed_domains:
            raise HTTPException(422, f"未知领域 {body.domain!r}，可选: {sorted(allowed_domains)}")
        if body.kind == "template" and not body.template:
            raise HTTPException(422, "kind=template 必须指定 template")
        if body.kind == "html":
            if not body.html or not body.html.strip():
                raise HTTPException(422, "kind=html 必须提供 html 内容")
            if len(body.html.encode("utf-8")) > settings.max_html_bytes:
                raise HTTPException(422, f"html 超过 {settings.max_html_bytes} 字节上限")
        retired, retire_reason = is_retired_lesson_spec(
            lesson_id=body.lesson_id,
            title=body.title,
            template=body.template,
            args=body.args,
            html=body.html,
        )
        if retired:
            raise HTTPException(422, f"该类型关卡已下线，禁止创建：{retire_reason}")
        if body.meta is not None:
            meta_errs = validate_meta_against_catalog(body.meta)
            if meta_errs:
                raise HTTPException(422, f"关卡 meta 不合法：{'; '.join(meta_errs)}")
        now = day_now()[1]
        meta_json = json.dumps(body.meta.model_dump(exclude_none=True), ensure_ascii=False) if body.meta else "{}"
        conn.execute(
            """INSERT INTO dynamic_lessons(owner_id,pack_id,week,lesson_id,title,domain,kind,template,args_json,html,subtitle,hanzi_json,meta_json,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(owner_id, lesson_id) DO UPDATE SET
                 pack_id=excluded.pack_id, week=excluded.week, title=excluded.title, domain=excluded.domain,
                 kind=excluded.kind, template=excluded.template, args_json=excluded.args_json,
                 html=excluded.html, subtitle=excluded.subtitle, hanzi_json=excluded.hanzi_json,
                 meta_json=excluded.meta_json, created_at=excluded.created_at""",
            (owner, body.pack_id, body.week, body.lesson_id, body.title.strip(), body.domain, body.kind,
             body.template, json.dumps(body.args, ensure_ascii=False), body.html, body.subtitle,
             json.dumps(body.hanzi, ensure_ascii=False), meta_json, now),
        )
        conn.commit()
        les = Lesson(
            id=body.lesson_id, title=body.title.strip(), domain=body.domain, kind=body.kind,
            template=body.template, args=body.args, html=body.html, subtitle=body.subtitle,
            hanzi=body.hanzi, meta=body.meta,
        )
        cmd = lesson_command(body.pack_id, les)
        event_ids: list[int] = []
        nav_now = body.should_navigate()
        if nav_now and body.profile_id is not None:
            own_profile(conn, owner, body.profile_id)
            _, now_s = day_now()
            now_ts_dyn = app.state.clock().timestamp()
            dyn_cid = _validate_optional_client_id(body.client_id) or app.state.state_bridge.active_client(body.profile_id, now=now_ts_dyn)
            _guard_agent_stage_switch_voice_on(body.profile_id, dyn_cid, now_ts=now_ts_dyn, action="dynamic_lesson_navigate")
            star_policy.start_game_session(
                conn,
                body.profile_id,
                source_type="dynamic_lesson",
                lesson_id=body.lesson_id,
                title=body.title.strip(),
                domain=body.domain,
                template=body.template or body.kind,
                now=now_s,
                now_ts=now_ts_dyn,
            )
            cmds = [cmd]
            if body.subtitle:
                cmds.append({"op": "subtitle.speak", "text": body.subtitle})
            event_ids = emit(body.profile_id, cmds, target_client_id=dyn_cid, source="agent_nav")
            app.state.bridge.push_agent_event(body.profile_id, "lesson.created", f"新增并打开定制关卡 {body.title}", {"lesson_id": body.lesson_id})
        log.info("dynamic_lesson.upsert owner=%s lesson=%s kind=%s navigate_now=%s has_meta=%s", owner, body.lesson_id, body.kind, nav_now, body.meta is not None)
        lesson_meta: dict[str, Any] = {"id": les.id, "pack_id": body.pack_id, "week": body.week, "title": les.title,
                       "domain": les.domain, "kind": les.kind, "template": les.template}
        if les.meta is not None:
            lesson_meta["meta"] = compact_meta(les.meta)
        return {"lesson_id": body.lesson_id, "pack_id": body.pack_id, "week": body.week, "title": les.title,
                "domain": les.domain, "kind": les.kind, "template": les.template, "navigate_now": nav_now,
                "lesson": lesson_meta, "stage": cmd, "event_ids": event_ids}

    @app.get("/api/courses/dynamic/lessons", tags=["courses"])
    def list_dynamic_lessons(owner: Owner, conn: Db, pack_id: str | None = None):
        sql = "SELECT * FROM dynamic_lessons WHERE owner_id=?"
        params: list[Any] = [owner]
        if pack_id:
            sql += " AND pack_id=?"
            params.append(pack_id)
        sql += " ORDER BY id DESC"
        rows = conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            pk, les, wk = row_to_dynamic_lesson(r)
            retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
            if retired:
                continue
            item_out: dict[str, Any] = {
                "lesson_id": les.id, "pack_id": pk, "week": wk, "title": les.title,
                "domain": les.domain, "kind": les.kind, "template": les.template, "created_at": r["created_at"],
            }
            if les.meta is not None:
                item_out["meta"] = compact_meta(les.meta)
            out.append(item_out)
        return {"lessons": out}

    @app.delete("/api/courses/dynamic/lessons/{lesson_id}", status_code=204, tags=["courses"])
    def delete_dynamic_lesson(lesson_id: str, owner: Owner, conn: Db):
        cur = conn.execute("DELETE FROM dynamic_lessons WHERE owner_id=? AND lesson_id=?", (owner, lesson_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(404, "动态关卡不存在")

    @app.get("/api/courses/{pack_id}/lessons/{lesson_id}", tags=["courses"])
    def course_lesson(
        pack_id: str,
        lesson_id: str,
        request: Request,
        conn: Db,
        profile_id: int | None = Query(default=None, ge=1),
    ):
        lp = _pack_or_404(pack_id)
        eff_pack_id = pack_id
        eff_lesson_id = lesson_id
        redirected_from: str | None = None
        if eff_lesson_id not in lp.lessons:
            redir = resolve_retired_trial_redirect(lesson_id)
            if redir is not None:
                target_pk, target_lid = redir
                target_lp = app.state.courses.get(target_pk)
                if target_lp is not None and target_lid in target_lp.lessons:
                    lp = target_lp
                    eff_pack_id = target_pk
                    eff_lesson_id = target_lid
                    redirected_from = lesson_id
                    log.info("course_lesson.trial_redirect old_id=%s -> %s/%s", lesson_id, target_pk, target_lid)
        if eff_lesson_id not in lp.lessons:
            raise HTTPException(404, "课程不存在")
        les, week = lp.lessons[eff_lesson_id]
        prefs = _optional_profile_prefs(conn, request, profile_id)
        if prefs is not None:
            blocked, cid, cname = learning_prefs.is_lesson_blocked(les, prefs, pack_id=eff_pack_id)
            if blocked:
                raise HTTPException(403, detail=learning_prefs.blocked_navigation_detail(cid, cname))
        order = next(i for w in lp.pack.weeks if w.week == week for i, x in enumerate(w.lessons) if x.id == eff_lesson_id)
        detail = les.model_dump(exclude_none=True)
        out = {**detail, **lesson_summary(lp, les, week, order), "stage": lesson_command(eff_pack_id, les)}
        if redirected_from is not None:
            out["redirected_from"] = redirected_from
        return out

    @app.get("/api/templates", tags=["courses"])
    def list_templates():
        d = settings.templates_dir
        return {"templates": sorted(p.stem for p in d.glob("*.html")) if d.is_dir() else []}

    # ---- 权威知识点总清单、分年级字表与覆盖度统计（弱网按需拉取，绝不首屏全量下发） ----
    def _load_owner_dynamic_lessons(conn: sqlite3.Connection, owner: str | None) -> list[tuple[str, Lesson, int]]:
        if not owner:
            return []
        rows = conn.execute("SELECT * FROM dynamic_lessons WHERE owner_id=? ORDER BY id", (owner,)).fetchall()
        out: list[tuple[str, Lesson, int]] = []
        for r in rows:
            pk, les, wk = row_to_dynamic_lesson(r)
            retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
            if not retired:
                out.append((pk, les, wk))
        return out

    @app.get("/api/knowledge/catalog", tags=["knowledge"])
    def knowledge_catalog(
        category: str | None = Query(default=None, max_length=40),
        stage: str | None = Query(default=None, max_length=40),
        stage_group: str | None = Query(default=None, max_length=40),
    ):
        """按需返回权威分龄/分年级知识点总清单（支持按学科/学段/学段组过滤，避免弱网多余传输）。"""
        cat = load_knowledge_catalog()
        if category and category not in cat.category_map:
            raise HTTPException(404, f"未知学科类别 {category!r}")
        if stage and stage not in cat.stage_map:
            raise HTTPException(404, f"未知学段 {stage!r}")
        group_stages: set[str] | None = None
        if stage_group:
            group_stages = {s.id for s in cat.stages if (s.stage_group or s.id) == stage_group}
            if not group_stages:
                raise HTTPException(404, f"未知学段组 {stage_group!r}")
        kps = [
            kp.model_dump()
            for kp in cat.knowledge_points
            if (not category or kp.category == category)
            and (not stage or kp.stage == stage)
            and (group_stages is None or kp.stage in group_stages)
        ]
        return {
            "version": cat.version,
            "title": cat.title,
            "standards": cat.standards,
            "stages": [s.model_dump() for s in cat.stages],
            "categories": [c.model_dump() for c in cat.categories],
            "knowledge_points": kps,
        }

    @app.get("/api/knowledge/coverage", tags=["knowledge"])
    def knowledge_coverage(
        request: Request,
        conn: Db,
        pack_id: str | None = Query(default=None, max_length=64),
        category: str | None = Query(default=None, max_length=40),
        stage: str | None = Query(default=None, max_length=40),
        stage_group: str | None = Query(default=None, max_length=40),
        view: Literal["coverage", "catalog"] = Query(default="coverage"),
        include_sample: bool = Query(default=False),
        include_dynamic: bool = Query(default=False),
        include_all_missing_hanzi: bool = Query(default=False),
        include_all_gaps: bool = Query(default=False),
    ):
        """统计全站/按课程包/按学科/按学段的知识点与分年级识字覆盖度及缺口清单；view=catalog 时返回权威分龄/分年级知识点总清单。"""
        if view == "catalog":
            return knowledge_catalog(category=category, stage=stage, stage_group=stage_group)
        cat = load_knowledge_catalog()
        if pack_id:
            _pack_or_404(pack_id)
        if category and category not in cat.category_map:
            raise HTTPException(404, f"未知学科类别 {category!r}")
        if stage and stage not in cat.stage_map:
            raise HTTPException(404, f"未知学段 {stage!r}")
        dyn = _load_owner_dynamic_lessons(conn, try_owner(request)) if include_dynamic else None
        return compute_coverage(
            app.state.courses,
            catalog=cat,
            pack_id=pack_id,
            category=category,
            stage=stage,
            include_sample=include_sample,
            include_all_missing_hanzi=include_all_missing_hanzi,
            include_all_gaps=include_all_gaps,
            dynamic_lessons=dyn,
        )

    @app.get("/api/knowledge/hanzi", tags=["knowledge"])
    def knowledge_hanzi_stage(
        request: Request,
        conn: Db,
        stage: str = Query(..., max_length=40),
        status: Literal["all", "covered", "missing"] = Query(default="all"),
        offset: int = Query(default=0, ge=0, le=5000),
        limit: int = Query(default=60, ge=1, le=200),
        pack_id: str | None = Query(default=None, max_length=64),
        include_sample: bool = Query(default=False),
        include_dynamic: bool = Query(default=False),
    ):
        """弱网按需分页查询单个学段（学前/一上/一下/二上/二下）的权威识字表与缺失字明细。"""
        if pack_id:
            _pack_or_404(pack_id)
        dyn = _load_owner_dynamic_lessons(conn, try_owner(request)) if include_dynamic else None
        res = query_hanzi_stage(
            app.state.courses,
            stage,
            offset=offset,
            limit=limit,
            status=status,
            pack_id=pack_id,
            include_sample=include_sample,
            dynamic_lessons=dyn,
        )
        if res is None:
            raise HTTPException(404, f"未知识字学段 {stage!r}")
        return res

    @app.get("/api/knowledge/pinyin", tags=["knowledge"])
    def knowledge_pinyin_curriculum(
        stage: str | None = Query(default=None, max_length=40),
        pack_id: str = Query(default="pinyin", max_length=64),
    ):
        """弱网按需查询权威 5 阶段汉语拼音教学大纲与实时课程覆盖审计。"""
        lp = _pack_or_404(pack_id)
        cur = load_pinyin_curriculum()
        stages = list(cur.get("stages") or [])
        if stage:
            stages = [s for s in stages if s.get("id") == stage]
            if not stages:
                raise HTTPException(404, f"未知拼音阶段 {stage!r}")
        raw_pack = lp.pack.model_dump()
        coverage = validate_pinyin_pack_coverage(raw_pack)
        return {
            "version": cur.get("version"),
            "title": cur.get("title"),
            "standards": cur.get("standards", []),
            "tone_rules": cur.get("tone_rules", {}),
            "jqxy_u_rule": cur.get("jqxy_u_rule", {}),
            "stages": stages,
            "inventory": cur.get("inventory", {}),
            "coverage": coverage,
        }

    @app.get("/api/knowledge/phonics", tags=["knowledge"])
    def knowledge_phonics_curriculum(
        stage: str | None = Query(default=None, max_length=40),
        pack_id: str = Query(default="english", max_length=64),
    ):
        """弱网按需查询自然拼读魔法岛 K–G2 教学大纲与实时课程覆盖审计。"""
        lp = _pack_or_404(pack_id)
        cur = load_phonics_curriculum_summary()
        stages = list(cur.get("stages") or [])
        if stage:
            stages = [s for s in stages if s.get("id") == stage]
            if not stages:
                raise HTTPException(404, f"未知自然拼读阶段 {stage!r}")
        raw_pack = lp.pack.model_dump()
        coverage = validate_english_pack_coverage(raw_pack)
        return {
            **cur,
            "stages": stages,
            "coverage": coverage,
        }

    # ---- 分年级全量识字大纲按需懒加载（目标 #791 + #737 弱网红线） ----
    def _hanzi_progress_for_profile(
        conn: sqlite3.Connection, owner: str | None, profile_id: int | None
    ) -> tuple[dict[str, dict[str, Any]], set[str]]:
        if not owner or profile_id is None:
            return {}, set()
        row = conn.execute("SELECT id FROM profiles WHERE id=? AND owner_id=?", (profile_id, owner)).fetchone()
        if row is None:
            return {}, set()
        prog = scoring.progress(conn, profile_id)
        known = {r["hanzi"] for r in scoring.known_hanzi(conn, profile_id)}
        return prog, known

    @app.get("/api/hanzi/index", tags=["hanzi"])
    def hanzi_grade_index(
        request: Request,
        conn: Db,
        profile_id: int | None = Query(default=None, ge=1),
    ):
        """按需返回幼儿园至五年级轻量目录索引（不含单字条目，gzip ~1.1KB），支持 ETag 条件缓存。"""
        owner = try_owner(request)
        prefs = _optional_profile_prefs(conn, request, profile_id)
        if prefs is not None and learning_prefs.is_category_blocked("literacy", prefs):
            out = {
                "pack_id": hanzi_bank.VIRTUAL_PACK_ID,
                "blocked_by_parent": True,
                "blocked_category": "literacy",
                "total_unique_chars": 0,
                "total_units": 0,
                "grades": [],
            }
        else:
            prog, known = _hanzi_progress_for_profile(conn, owner, profile_id)
            out = hanzi_bank.index_with_progress(progress_map=prog, known_chars=known)
        raw_bytes = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        etag = f'"hzidx-{hashlib.sha256(raw_bytes).hexdigest()[:24]}"'
        headers = {"ETag": etag, "Cache-Control": "private, max-age=60, must-revalidate", "Vary": "Accept-Encoding"}
        inm = (request.headers.get("if-none-match") or "").strip()
        if inm and (inm == etag or etag in {t.strip() for t in inm.split(",")}):
            return Response(status_code=304, headers=headers)
        return JSONResponse(content=out, headers=headers)

    @app.get("/api/hanzi/grades/{grade_id}", tags=["hanzi"])
    def hanzi_grade_units(
        grade_id: str,
        request: Request,
        conn: Db,
        stage_id: str | None = Query(default=None, max_length=32),
        profile_id: int | None = Query(default=None, ge=1),
    ):
        """按需拉取单个年级或单个学期的单元目录（不含单字完整词条与题干，保障弱网流畅）。"""
        owner = try_owner(request)
        prefs = _optional_profile_prefs(conn, request, profile_id)
        if prefs is not None and learning_prefs.is_category_blocked("literacy", prefs):
            cat_info = load_knowledge_catalog().category_map.get("literacy")
            raise HTTPException(
                403,
                detail=learning_prefs.blocked_navigation_detail("literacy", cat_info.name if cat_info else "识字与阅读"),
            )
        prog, known = _hanzi_progress_for_profile(conn, owner, profile_id)
        out = hanzi_bank.get_grade_or_stage_units(grade_id, stage_id=stage_id, progress_map=prog, known_chars=known)
        if out is None:
            raise HTTPException(404, f"未知识字年级或学段 {grade_id!r}")
        raw_bytes = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        etag = f'"hzgrd-{hashlib.sha256(raw_bytes).hexdigest()[:24]}"'
        headers = {"ETag": etag, "Cache-Control": "private, max-age=60, must-revalidate", "Vary": "Accept-Encoding"}
        inm = (request.headers.get("if-none-match") or "").strip()
        if inm and (inm == etag or etag in {t.strip() for t in inm.split(",")}):
            return Response(status_code=304, headers=headers)
        return JSONResponse(content=out, headers=headers)

    @app.get("/api/hanzi/units/{unit_id}", tags=["hanzi"])
    def hanzi_unit_detail(unit_id: str, request: Request):
        """按需拉取单个 6–10 字识字单元完整条目与 Meta。"""
        unit = hanzi_bank.get_unit_raw(unit_id)
        if unit is None:
            raise HTTPException(404, f"未知识字单元 {unit_id!r}")
        raw_bytes = json.dumps(unit, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        etag = f'"hzunit-{hashlib.sha256(raw_bytes).hexdigest()[:24]}"'
        headers = {"ETag": etag, "Cache-Control": "public, max-age=3600, must-revalidate", "Vary": "Accept-Encoding"}
        inm = (request.headers.get("if-none-match") or "").strip()
        if inm and (inm == etag or etag in {t.strip() for t in inm.split(",")}):
            return Response(status_code=304, headers=headers)
        return JSONResponse(content=unit, headers=headers)

    # ---- 游玩上报与统计 ----
    @app.post("/api/profiles/{pid}/lesson-result", tags=["play"])
    def lesson_result(pid: int, body: scoring.LessonResult, request: Request, owner: Owner, conn: Db):
        return _handle_result(pid, body, owner, conn, request=request)

    def _handle_result(pid: int, r: scoring.LessonResult, owner: str, conn: sqlite3.Connection,
                       request: Request | None = None) -> dict[str, Any]:
        row = own_profile(conn, owner, pid)
        cs: CourseStore = app.state.courses
        found = cs.find_lesson(r.lesson_id, r.pack_id)
        is_dynamic = False
        is_builtin_virtual = False
        lesson_title = r.lesson_id
        lesson_meta_obj: dict[str, Any] | None = None
        if found:
            lp, les, _ = found
            pack_id, domain, template, hanzi = lp.pack.pack_id, les.domain, les.template or les.kind, les.hanzi
            lesson_title = les.title or les.id
            lesson_meta_obj = getattr(les, "meta", None)
        else:
            redir = resolve_retired_trial_redirect(r.lesson_id)
            redir_found = cs.find_lesson(redir[1], redir[0]) if redir is not None else None
            if redir_found:
                lp, les, _ = redir_found
                pack_id, domain, template, hanzi = lp.pack.pack_id, les.domain, les.template or les.kind, les.hanzi
                lesson_title = les.title or les.id
                lesson_meta_obj = getattr(les, "meta", None)
            else:
                hz_unit = hanzi_bank.build_unit_lesson(r.lesson_id) if r.pack_id in (None, "", hanzi_bank.VIRTUAL_PACK_ID) else None
                if hz_unit:
                    is_builtin_virtual = True
                    pack_id, les, _ = hz_unit
                    domain, template, hanzi = les.domain, les.template or les.kind, les.hanzi
                    lesson_title = les.title or les.id
                    lesson_meta_obj = getattr(les, "meta", None)
                else:
                    dyn = find_dynamic_lesson(conn, owner, r.lesson_id, r.pack_id)
                    if dyn:
                        is_dynamic = True
                        pack_id, les, _ = dyn
                        domain, template, hanzi = les.domain, les.template or les.kind, les.hanzi
                        lesson_title = les.title or les.id
                        lesson_meta_obj = getattr(les, "meta", None)
                    else:  # 现场改题等不在目录里的课：必须自带合法领域
                        if r.pack_id:
                            raise HTTPException(404, "课程不存在")
                        allowed_domains = cs.domain_ids() | {c.domain for c in load_knowledge_catalog().categories}
                        if r.domain not in allowed_domains:
                            raise HTTPException(422, "未知课程需要提供合法的 domain")
                        pack_id, domain, template, hanzi = "", r.domain, r.template or "adhoc", []
        day, now = day_now()
        now_ts = app.state.clock().timestamp()

        # 统一 tainted_by_ai 安全阀判定：覆盖 AI 演示/代玩、AI 自定义/改题/动态关、JS 注入（含 #716 与 stage.eval）
        # 防跨局残留（#987 / #988）：若前端传入了上一关的旧 game_session_id（lesson_id 不匹配）且后端已有属于本关的最新活跃干净会话，
        # 则以本关真实会话为准，绝不让旧局污点误伤干净新局。
        sess = star_policy.get_active_session(conn, pid, r.game_session_id)
        stale_session_ignored = False
        if (
            sess is not None
            and r.game_session_id
            and sess["lesson_id"]
            and r.lesson_id
            and sess["lesson_id"] != r.lesson_id
        ):
            latest_sess = star_policy.get_active_session(conn, pid, None)
            if (
                latest_sess is not None
                and latest_sess["session_id"] != sess["session_id"]
                and (not latest_sess["lesson_id"] or latest_sess["lesson_id"] == r.lesson_id)
            ):
                log.info(
                    "lesson_result.stale_session_replaced profile=%s stale_sid=%s(lesson=%s) -> active_sid=%s(lesson=%s)",
                    pid,
                    sess["session_id"],
                    sess["lesson_id"],
                    latest_sess["session_id"],
                    latest_sess["lesson_id"],
                )
                sess = latest_sess
                stale_session_ignored = True

        sess_matches = False
        if sess is not None:
            if (r.game_session_id and sess["session_id"] == r.game_session_id) or stale_session_ignored:
                sess_matches = True
            elif sess["status"] == "active" and (
                sess["play_mode"] == "demo"
                or bool(sess["js_injected"])
                or (sess["lesson_id"] and sess["lesson_id"] == r.lesson_id)
                or sess["source_type"] in ("ai_custom_game", "remix", "dynamic_lesson")
            ):
                sess_matches = True

        is_custom_or_remix = (
            is_dynamic
            or r.lesson_id.startswith("remix-")
            or (r.template in ("ai_remix_html", "html"))
            or (not found and not is_builtin_virtual and not is_dynamic)
        )
        play_mode = "normal"
        tainted_by_ai = False
        taint_reason = ""
        js_injected = False
        session_id = sess["session_id"] if (sess is not None and sess_matches) else ""
        req_tainted = False if stale_session_ignored else bool(r.tainted_by_ai)
        req_play_mode = "normal" if stale_session_ignored else r.play_mode

        if req_play_mode == "demo" or (sess_matches and sess is not None and sess["play_mode"] == "demo"):
            play_mode = "demo"
            tainted_by_ai = True
            taint_reason = "ai_demo"
            js_injected = bool(sess["js_injected"]) if (sess_matches and sess is not None) else False
        elif sess_matches and sess is not None and bool(sess["js_injected"]):
            tainted_by_ai = True
            js_injected = True
            taint_reason = sess["taint_reason"] or "host_js_injected"
        elif is_custom_or_remix or req_tainted or (sess_matches and sess is not None and bool(sess["tainted_by_ai"])):
            tainted_by_ai = True
            taint_reason = ("" if stale_session_ignored else (r.taint_reason or "")) or (
                sess["taint_reason"] if (sess_matches and sess is not None and sess["taint_reason"]) else "ai_custom_game"
            )

        # 同步回写会话客观游玩凭证，便于后续受控发星（award_stars / keep_score_after_js_inject）读取
        if sess_matches and sess is not None:
            elapsed = max(0, int(round(now_ts - float(sess["started_ts"]))))
            obj_dur = max(int(sess["host_duration_sec"]), elapsed)
            q_total = max(int(r.attempts), int(sess["valid_questions"]))
            c_total = max(int(sess["correct_count"]), max(0, int(r.attempts) - int(r.wrong_count)))
            next_status = "finished" if tainted_by_ai else "settled"
            conn.execute(
                "UPDATE game_sessions SET ended_at=?, ended_ts=?, host_duration_sec=?, valid_questions=?, "
                "correct_count=?, wrong_count=?, score=?, cleared=?, status=? WHERE session_id=?",
                (now, now_ts, obj_dur, q_total, c_total, int(r.wrong_count), int(r.score), 1 if r.score >= 40 else 0, next_status, sess["session_id"]),
            )
            conn.commit()

        out = scoring.record_result(
            conn,
            row,
            r,
            pack_id=pack_id,
            domain=domain,
            template=template,
            lesson_hanzi=hanzi,
            outfits=cs.outfits(),
            day=day,
            now=now,
            now_ts=now_ts,
            play_mode=play_mode,
            tainted_by_ai=tainted_by_ai,
            taint_reason=taint_reason,
            js_injected=js_injected,
            game_session_id=session_id,
            lesson_title=lesson_title,
            auto_resolve_wrong_items=not bool(r.is_wrong_review),
        )
        # 目标 #1035：若本局在通关前已由助手经 keep_score_after_js_inject 预开启纯样式/无损辅助保分资格，
        # 且孩子独立通关（score>=40）且期间无二次注入，自动按防刷星配额与家长标红审计规则兑现星星。
        if js_injected and play_mode != "demo" and sess_matches and sess is not None and r.score >= 40:
            fresh_sess = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (sess["session_id"],)).fetchone()
            fresh_profile = conn.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
            kept = star_policy.settle_preauth_keep_score(
                conn,
                fresh_profile or row,
                fresh_sess,
                earned_stars=int(out["stars"]),
                score=int(r.score),
                lesson_id=r.lesson_id,
                lesson_title=lesson_title,
                domain=domain,
                is_builtin_lesson=bool(found or is_builtin_virtual),
                outfits=cs.outfits(),
                day=day,
                now=now,
                now_ts=now_ts,
            )
            if kept and kept.get("ok") and int(kept.get("awarded_stars") or 0) > 0:
                conn.execute(
                    "UPDATE results SET stars_awarded=? WHERE id=?",
                    (int(kept["awarded_stars"]), int(out["result_id"])),
                )
                conn.commit()
                out["stars_awarded"] = int(kept["awarded_stars"])
                out["total_stars"] = int(kept["total_stars"])
                out["new_outfits"] = kept["new_outfits"]
                out["decision_status"] = "awarded_js_keep_score"
                out["keep_score_applied"] = True
                out["keep_score_rejected"] = False
                out["flagged_for_parent"] = True
                out["keep_score_reason"] = kept.get("keep_score_reason") or ""
                out["daily_earned"] = int(kept["daily_earned"])
                out["ai_daily_earned"] = int(kept["ai_daily_earned"])
            elif kept and kept.get("keep_score_rejected"):
                out["decision_status"] = str(kept.get("decision_status") or out["decision_status"])
                out["keep_score_applied"] = False
                out["keep_score_rejected"] = True
                out["keep_score_rejected_code"] = str(kept.get("keep_score_rejected_code") or kept.get("decision_status") or "")
                out["keep_score_rejected_reason"] = str(kept.get("keep_score_rejected_reason") or "")
                out["keep_score_rejected_badge"] = str(kept.get("keep_score_rejected_badge") or "")
                out["cooldown_remaining_sec"] = int(kept.get("cooldown_remaining_sec") or 0)
                out["daily_earned"] = int(kept.get("daily_earned", out["daily_earned"]))
                out["ai_daily_earned"] = int(kept.get("ai_daily_earned", out["ai_daily_earned"]))
        if not (play_mode == "demo" or tainted_by_ai or js_injected):
            out["daily_quest"] = daily_quest.record_quest_completion(
                conn,
                row,
                cs,
                lesson_id=r.lesson_id,
                score=r.score,
                wrong_count=r.wrong_count,
                today=day,
                now=now,
                quest_slot=r.quest_slot,
                is_wrong_review=bool(r.is_wrong_review),
            )
        compact_choices: dict[str, Any] | None = None
        # 通关推荐与防刷星安全阀解耦（#988）：只要孩子正常模式通关（score>=40），即使本局曾被助手
        # frontend_eval / host_js_injected 标污（stars_awarded 仍受 #714 安全阀保护为 0），也必须展示 3 选 1 推荐
        if r.score >= 40 and play_mode == "normal":
            out["next_choices"] = daily_quest.build_post_clear_choices(
                conn,
                row,
                cs,
                lesson_id=r.lesson_id,
                today=day,
                now=now,
                pack_id=pack_id or r.pack_id,
                domain=domain,
                template=template,
            )
            compact_choices = daily_quest.compact_post_clear_choices(out["next_choices"])
            app.state.state_bridge.set_post_clear_choices(pid, compact_choices)
        if lesson_meta_obj:
            out["lesson_meta"] = star_policy.extract_meta_knowledge(
                lesson_meta_obj, fallback_domain=domain, fallback_skill_tag=r.lesson_id
            )
        app.state.state_bridge.record_action(
            pid,
            {"action": "lesson.result", "lesson_id": r.lesson_id, "score": r.score, "stars": out["stars"], "stars_awarded": out["stars_awarded"]},
            now=now_ts,
        )
        choices_note = ""
        if compact_choices and compact_choices.get("items"):
            slots_txt = " ".join(f"{it['slot']}.{it['title'][:12]}({it['lesson_id']})" for it in compact_choices["items"][:3])
            choices_note = f"；推荐3关：{slots_txt}"
        keep_hint_extra: dict[str, Any] = {}
        taint_note = ""
        if out.get("keep_score_rejected"):
            keep_hint_extra = {
                "game_session_id": session_id,
                "score_tainted": True,
                "keep_score_available": False,
                "keep_score_rejected": True,
                "keep_score_rejected_code": out.get("keep_score_rejected_code") or out.get("decision_status"),
                "keep_score_rejected_reason": out.get("keep_score_rejected_reason") or "",
            }
            taint_note = f"（预保分未发放：{out.get('keep_score_rejected_badge') or out.get('decision_status')}）"
        elif tainted_by_ai and js_injected and play_mode != "demo" and int(out.get("stars_awarded") or 0) == 0:
            keep_hint_extra = {
                "game_session_id": session_id,
                "score_tainted": True,
                "keep_score_available": True,
                "keep_score_tool": "keep_score_after_js_inject",
                "keep_score_hint": star_policy.JS_INJECT_KEEP_SCORE_HINT,
            }
            taint_note = "（波波调整过画面或题目暂未计星，若仅纯样式调整请在切关前主动保分或温和提醒）"
        out["event_ids"] = signal(pid, "lesson.completed", {
            "nickname": row["nickname"], "lesson_id": r.lesson_id, "pack_id": pack_id, "domain": domain,
            "score": r.score, "stars": out["stars"], "stars_awarded": out["stars_awarded"],
            "total_stars": out["total_stars"], "play_mode": play_mode, "tainted_by_ai": tainted_by_ai,
            "js_injected": js_injected, "decision_status": out.get("decision_status"),
            "keep_score_applied": bool(out.get("keep_score_applied")),
            "post_clear_choices": compact_choices,
            "parent_note": row["parent_note"], "parent_note_week": row["parent_note_week"], **keep_hint_extra},
            owner=owner, request=request, client_id=r.client_id, voice_active=r.voice_active)
        app.state.bridge.push_agent_event(pid, "lesson.completed", f"完成 {r.lesson_id}，得分 {r.score}，获 {out['stars_awarded']} 颗星{taint_note}{choices_note}", {
            "lesson_id": r.lesson_id, "score": r.score, "stars": out["stars"], "stars_awarded": out["stars_awarded"],
            "total_stars": out["total_stars"], "tainted_by_ai": tainted_by_ai, "taint_reason": taint_reason,
            "decision_status": out.get("decision_status"),
            "post_clear_choices": compact_choices, **keep_hint_extra})
        log.info("lesson.result profile=%s lesson=%s score=%s stars=%s awarded=%s tainted=%s reason=%s next_choices=%s", pid, r.lesson_id, r.score,
                 out["stars"], out["stars_awarded"], tainted_by_ai, taint_reason, len((out.get("next_choices") or {}).get("items", [])))
        return out

    @app.post("/api/profiles/{pid}/events", tags=["play"])
    def up_event(pid: int, body: Annotated[UpEvent, Body()], request: Request, owner: Owner, conn: Db):
        if isinstance(body, scoring.LessonResult):
            return _handle_result(pid, body, owner, conn, request=request)
        row = own_profile(conn, owner, pid)
        raw = body.model_dump()
        cid = raw.pop("client_id", None)
        voice_act = raw.pop("voice_active", None)
        inline_snap = raw.pop("snapshot", None)
        recent_acts = raw.pop("recent_actions", None)
        app.state.state_bridge.record_action(
            pid,
            {"action": body.event, **{k: v for k, v in raw.items() if k in ("lesson_id", "consecutive_wrong", "idle_sec", "transcript")}},
            now=app.state.clock().timestamp(),
        )
        app.state.bridge.push_agent_event(pid, body.event, f"前端行为信号 {body.event}", body.model_dump())
        ctx = {"nickname": row["nickname"], "total_stars": row["stars"],
               "parent_note": row["parent_note"], "parent_note_week": row["parent_note_week"], **raw}
        ids = signal(
            pid,
            body.event,
            ctx,
            owner=owner,
            request=request,
            client_id=cid,
            inline_snapshot=inline_snap,
            recent_actions=recent_acts,
            voice_active=voice_act,
        )
        return {"event_ids": ids}

    @app.get("/api/profiles/{pid}/progress", tags=["play"])
    def get_progress(pid: int, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        return scoring.progress(conn, pid)

    @app.get("/api/profiles/{pid}/stats", tags=["play"])
    def get_stats(pid: int, owner: Owner, conn: Db, days: int = Query(7, ge=1, le=90)):
        row = own_profile(conn, owner, pid)
        return scoring.stats(conn, row, sorted(app.state.courses.domain_ids()), day_now()[0], days, courses=app.state.courses)

    @app.get("/api/profiles/{pid}/wrong-book", tags=["play"])
    def get_wrong_book(pid: int, owner: Owner, conn: Db, include_resolved: bool = False):
        own_profile(conn, owner, pid)
        return scoring.wrong_book(conn, pid, include_resolved, courses=app.state.courses)

    @app.get("/api/profiles/{pid}/next-choices", tags=["play"])
    def get_next_choices(
        pid: int,
        owner: Owner,
        conn: Db,
        lesson_id: str = Query(..., min_length=1, max_length=120),
        pack_id: str | None = Query(default=None, max_length=64),
    ):
        """通关后通用 3 选 1 选关推荐（选项 1 为当前游戏下一更高难度关，另 2 项为推荐的其他游戏）。"""
        row = own_profile(conn, owner, pid)
        if pack_id and pack_id != hanzi_bank.VIRTUAL_PACK_ID:
            _pack_or_404(pack_id)
        today, now_s = day_now()
        return daily_quest.build_post_clear_choices(
            conn,
            row,
            app.state.courses,
            lesson_id=lesson_id.strip(),
            today=today,
            now=now_s,
            pack_id=pack_id,
        )

    @app.get("/api/profiles/{pid}/daily-quest", tags=["play"])
    def get_daily_quest(
        pid: int,
        owner: Owner,
        conn: Db,
        pack_id: str | None = Query(default=None, max_length=64),
    ):
        """获取或确定性生成今日 3 关小探险（自动盘活 wrong_items 进入错题变式复习闭环）。"""
        row = own_profile(conn, owner, pid)
        if pack_id:
            _pack_or_404(pack_id)
        today, now_s = day_now()
        return daily_quest.get_or_create_daily_quest(conn, row, app.state.courses, today, now_s, pack_id=pack_id)

    @app.post("/api/profiles/{pid}/daily-quest/reroll", tags=["play"])
    def reroll_daily_quest(pid: int, body: DailyQuestRerollBody, owner: Owner, conn: Db):
        """单槽换一关（已完成槽位返回 409）。"""
        row = own_profile(conn, owner, pid)
        if body.pack_id:
            _pack_or_404(body.pack_id)
        today, now_s = day_now()
        try:
            return daily_quest.reroll_slot(conn, row, app.state.courses, today, now_s, body.slot_index, pack_id=body.pack_id)
        except ValueError as e:
            code = str(e)
            if code == "slot_already_completed":
                raise HTTPException(409, "这一关已经完成啦，不能再换咯")
            raise HTTPException(422, "无效的探险槽位")

    @app.post("/api/profiles/{pid}/daily-quest/chest", tags=["play"])
    def open_daily_quest_chest(pid: int, owner: Owner, conn: Db):
        """3/3 完成后开启每日小岛宝箱（视觉印章/宝物奖励，不突破每日星星上限，重复开启幂等）。"""
        row = own_profile(conn, owner, pid)
        today, now_s = day_now()
        try:
            return daily_quest.open_chest(conn, row, app.state.courses, today, now_s)
        except ValueError as e:
            if str(e) == "quest_not_completed":
                raise HTTPException(409, "先把今天的 3 关小探险全部走完，再来开宝箱吧")
            raise HTTPException(400, str(e))

    @app.get("/api/profiles/{pid}/hanzi", tags=["play"])
    def get_hanzi(pid: int, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        return scoring.known_hanzi(conn, pid)

    playtime_dedup_lock = threading.Lock()
    playtime_seen_reports: OrderedDict[tuple[int, str, str], float] = OrderedDict()

    @app.get("/api/profiles/{pid}/playtime", tags=["play"])
    def get_playtime(pid: int, owner: Owner, conn: Db):
        return scoring.playtime_status(conn, own_profile(conn, owner, pid), day_now()[0])

    @app.post("/api/profiles/{pid}/playtime", tags=["play"])
    def add_playtime(pid: int, body: Playtime, request: Request, owner: Owner, conn: Db):
        """前端心跳：每次上报实际游玩秒数（支持 report_id 幂等去重）。首次越过每日上限时触发一次护眼信号。"""
        row = own_profile(conn, owner, pid)
        day = day_now()[0]
        rep_id = (body.report_id or "").strip()
        if rep_id:
            dedup_key = (pid, day, rep_id)
            with playtime_dedup_lock:
                if dedup_key in playtime_seen_reports:
                    cur = scoring.playtime_status(conn, row, day)
                    log.info("playtime dedup profile=%s report_id=%s used=%s", pid, rep_id[:32], cur["used_seconds"])
                    return {**cur, "just_reached": False, "event_ids": [], "deduplicated": True}
                playtime_seen_reports[dedup_key] = app.state.clock().timestamp()
                while len(playtime_seen_reports) > 2048:
                    playtime_seen_reports.popitem(last=False)
        before = scoring.playtime_status(conn, row, day)
        scoring.add_playtime(conn, pid, day, body.seconds)
        after = scoring.playtime_status(conn, row, day)
        ids: list[int] = []
        if after["reached"] and not before["reached"]:
            log.info("eyecare reached profile=%s used=%s limit=%s", pid, after["used_seconds"], after["limit_seconds"])
            ids = signal(
                pid,
                "eyecare.reached",
                {"nickname": row["nickname"], "total_stars": row["stars"],
                 "parent_note": row["parent_note"], "parent_note_week": row["parent_note_week"], **after},
                owner=owner,
                request=request,
                client_id=body.client_id,
                voice_active=body.voice_active,
            )
        return {**after, "just_reached": bool(after["reached"] and not before["reached"]), "event_ids": ids}

    @app.post("/api/profiles/{pid}/playtime/extend", tags=["play"])
    def extend_playtime(pid: int, body: PlaytimeExtend, owner: Owner, conn: Db):
        """当日临时续时（温和护眼提醒一键继续 / 家长看板快捷续时），次日自动恢复基础上限。"""
        row = own_profile(conn, owner, pid)
        day = day_now()[0]
        scoring.extend_playtime_limit(conn, pid, day, body.minutes * 60, row["daily_limit_minutes"] * 60)
        after = scoring.playtime_status(conn, row, day)
        log.info("playtime extended profile=%s minutes=%s used=%s limit=%s", pid, body.minutes, after["used_seconds"], after["limit_seconds"])
        return after

    # ---- 舞台指令通道 ----
    @app.post("/api/stage/navigate", tags=["stage"])
    def navigate(body: Navigate, request: Request, owner: Owner, conn: Db, _nav_source: str = "user_nav"):
        """人工点播与 AI 导航共用：把一节课（或伙伴态）变成 stage.show 推给该档案的目标客户端舞台。"""
        profile_row = own_profile(conn, owner, body.profile_id)
        nav_cid = _validate_optional_client_id(body.client_id)
        warnings: list[str] = []
        cmds: list[dict[str, Any]]
        lesson_meta: dict[str, Any] | None = None
        session_info: dict[str, Any] | None = None
        quest_meta: dict[str, Any] | None = None
        today_s, now_s = day_now()
        now_ts = app.state.clock().timestamp()
        req_secret = _read_client_secret(request, body.client_secret)
        verified_local = False
        if nav_cid:
            has_bound, matched = app.state.state_bridge.verify_client_secret(body.profile_id, nav_cid, req_secret)
            if _nav_source == "user_nav" and has_bound and not matched:
                log.warning(
                    "stage.navigate.blocked_remote_forged profile=%s target_client_id=%s",
                    body.profile_id,
                    nav_cid,
                )
                raise HTTPException(
                    409,
                    detail={
                        "error": "remote_stage_navigate_blocked",
                        "message": "检测到非本机标签页通过 /api/stage/navigate 尝试远程切关，已拦截",
                        "target_client_id": nav_cid,
                    },
                )
            if matched:
                verified_local = True
            elif _nav_source == "user_nav" and req_secret:
                app.state.state_bridge.bind_client_secret(body.profile_id, nav_cid, req_secret, now=now_ts)
                verified_local = True
        if _nav_source == "user_nav":
            _mark_client_profile_active(conn, owner, body.profile_id, nav_cid, now_ts=now_ts)
        if nav_cid and (body.voice_active is not None or body.voice_explicit_off is not None):
            app.state.state_bridge.record_client_voice(
                body.profile_id,
                nav_cid,
                body.voice_active,
                now=now_ts,
                voice_explicit_off=body.voice_explicit_off,
            )
        redirected_from: str | None = None
        eff_lesson_id: str | None = body.lesson_id
        eff_pack_id: str | None = body.pack_id
        if body.lesson_id:
            found = app.state.courses.find_lesson(body.lesson_id, body.pack_id)
            is_dyn = False
            if found:
                lp, les, _ = found
                pk = lp.pack.pack_id
            else:
                redir = resolve_retired_trial_redirect(body.lesson_id)
                redir_found = app.state.courses.find_lesson(redir[1], redir[0]) if redir is not None else None
                if redir_found:
                    lp, les, _ = redir_found
                    pk = lp.pack.pack_id
                    redirected_from = body.lesson_id
                    eff_lesson_id = les.id
                    eff_pack_id = pk
                    log.info(
                        "stage.navigate.trial_redirect profile=%s old_id=%s -> %s/%s",
                        body.profile_id,
                        body.lesson_id,
                        pk,
                        les.id,
                    )
                else:
                    hz_unit = hanzi_bank.build_unit_lesson(body.lesson_id) if body.pack_id in (None, "", hanzi_bank.VIRTUAL_PACK_ID) else None
                    if hz_unit:
                        pk, les, _ = hz_unit
                    else:
                        dyn = find_dynamic_lesson(conn, owner, body.lesson_id, body.pack_id)
                        if not dyn:
                            raise HTTPException(
                                404,
                                detail={
                                    "error": "lesson_not_found",
                                    "message": "课程不存在",
                                    "requested_lesson_id": body.lesson_id,
                                    "correction_hint": (
                                        f"未找到关卡 {body.lesson_id!r}：请先调用 list_lessons（可传 q / domain / template）"
                                        "查询有效 lesson_id，切勿臆造 ID。"
                                    ),
                                },
                            )
                        pk, les, _ = dyn
                        is_dyn = True
            eff_lesson_id = les.id
            eff_pack_id = pk
            # 防绕过直链拦截：家长完全屏蔽的课程类别禁止通过导航直接进入
            prefs = learning_prefs.get_profile_preferences(conn, body.profile_id)
            blocked, blk_cid, blk_cname = learning_prefs.is_lesson_blocked(les, prefs, pack_id=pk)
            if blocked:
                log.info("stage.navigate blocked by parent prefs profile=%s lesson=%s category=%s", body.profile_id, les.id, blk_cid)
                raise HTTPException(403, detail=learning_prefs.blocked_navigation_detail(blk_cid, blk_cname))
            lesson_meta = {
                "id": les.id, "title": les.title or les.id, "domain": les.domain,
                "kind": les.kind, "template": les.template, "pack_id": pk,
            }
            if les.meta is not None:
                lesson_meta["meta"] = compact_meta(les.meta)
            session_info = star_policy.start_game_session(
                conn,
                body.profile_id,
                source_type="dynamic_lesson" if is_dyn else "builtin",
                lesson_id=les.id,
                title=les.title or les.id,
                domain=les.domain,
                template=les.template or les.kind,
                play_mode="normal",
                now=now_s,
                now_ts=now_ts,
            )
            stage_cmd = lesson_command(pk, les)
            if body.quest_slot is not None:
                stage_cmd, quest_meta = daily_quest.resolve_slot_command(
                    conn,
                    profile_row,
                    app.state.courses,
                    today_s,
                    now_s,
                    body.quest_slot,
                    stage_cmd,
                    les,
                )
            cmds = [stage_cmd]
            fallback_intro = (
                (les.args.get("intro") or "").strip()
                if isinstance(les.args, dict) and isinstance(les.args.get("intro"), str)
                else ""
            ) or None
            intro_subtitle = (
                quest_meta.get("variant_summary")
                if (quest_meta and quest_meta.get("is_wrong_review") and quest_meta.get("variant_summary"))
                else (les.subtitle or fallback_intro)
            )
            if intro_subtitle:
                lesson_meta["subtitle"] = intro_subtitle
                audio_url = None if (quest_meta and quest_meta.get("is_wrong_review")) else resolve_url(pk, les.audio_url)
                cmds.append({
                    "op": "subtitle.speak",
                    "text": intro_subtitle,
                    "advisory": True,
                    "event_kind": "lesson_intro",
                    **({"audio_url": audio_url} if audio_url else {}),
                })
            if les.kind == "template" and les.template not in list_templates()["templates"]:
                warnings.append(f"模板 {les.template} 尚未提供")
        else:
            cmds = [{"op": "stage.show", "kind": "companion", "scene": body.scene or "default"}]
        eff_source = _nav_source
        if _nav_source == "user_nav":
            eff_source = "local_nav" if (nav_cid and verified_local) else "remote_nav"
        ids = emit(body.profile_id, cmds, target_client_id=nav_cid, source=eff_source)
        log.info(
            "stage.navigate profile=%s source=%s target_client_id=%s lesson_id=%s scene=%s",
            body.profile_id,
            eff_source,
            nav_cid,
            eff_lesson_id,
            body.scene,
        )
        app.state.state_bridge.clear_post_clear_choices(body.profile_id)
        app.state.state_bridge.record_action(
            body.profile_id,
            {"action": "navigate", "lesson_id": eff_lesson_id, "scene": body.scene},
            now=now_ts,
        )
        app.state.bridge.push_agent_event(body.profile_id, "stage.navigate", f"切换舞台到 {eff_lesson_id or (body.scene or 'companion')}", {"lesson_id": eff_lesson_id})
        ids += signal(
            body.profile_id,
            "stage.changed",
            {"lesson_id": eff_lesson_id, "pack_id": eff_pack_id, "scene": body.scene},
            owner=owner,
            request=request,
            client_id=body.client_id,
            silent=True,
            voice_active=body.voice_active,
        )
        out_nav: dict[str, Any] = {
            "event_ids": ids,
            "command": cmds[0],
            "lesson": lesson_meta,
            "warnings": warnings,
            "game_session": session_info,
        }
        if redirected_from is not None:
            out_nav["redirected_from"] = redirected_from
        if quest_meta is not None:
            out_nav["quest"] = quest_meta
        return out_nav

    @app.post("/api/stage/command", tags=["stage"])
    def push_command(body: PushCommand, request: Request, owner: Owner, conn: Db):
        """AI 导演 / 调试用：直接推一条标准指令（经协议校验、client_id 校验、关语音与本端密钥防线）。"""
        own_profile(conn, owner, body.profile_id)
        target_cid = _validate_optional_client_id(body.target_client_id)
        try:
            cmd = parse_command(body.command, settings.max_html_bytes)
            if cmd.get("op") == "stage.show" and cmd.get("kind") == "html":
                validate_sandbox_html(cmd["html"], max_html_bytes=settings.max_html_bytes)
        except (ValidationError, ValueError) as e:
            raise HTTPException(422, f"指令不合法: {str(e)[:300]}")
        now_ts = app.state.clock().timestamp()
        matched_local = False
        if cmd.get("op") in ("stage.show", "stage.interact"):
            _guard_agent_stage_switch_voice_on(body.profile_id, target_cid, now_ts=now_ts, action="stage_command")
            if target_cid:
                req_secret = _read_client_secret(request, body.client_secret)
                has_bound, matched = app.state.state_bridge.verify_client_secret(body.profile_id, target_cid, req_secret)
                if has_bound and not matched:
                    log.warning(
                        "stage.command.blocked_remote_forged profile=%s target_client_id=%s op=%s",
                        body.profile_id,
                        target_cid,
                        cmd.get("op"),
                    )
                    raise HTTPException(
                        409,
                        detail={
                            "error": "remote_stage_command_blocked",
                            "message": "检测到非本机标签页通过 /api/stage/command 尝试远程切屏或操控，已拦截",
                            "target_client_id": target_cid,
                        },
                    )
                matched_local = matched
        if cmd.get("op") == "stage.show" and cmd.get("kind") == "html":
            _, now_s = day_now()
            star_policy.start_game_session(
                conn,
                body.profile_id,
                source_type="ai_custom_game",
                lesson_id=cmd.get("lesson_id") or "",
                title=cmd.get("lesson_title") or cmd.get("caption") or "AI 现场小游戏",
                domain=cmd.get("domain") or "math",
                template="html",
                now=now_s,
                now_ts=now_ts,
            )
        ev = app.state.hub.publish(
            body.profile_id,
            cmd,
            target_client_id=target_cid,
            source="local_command" if matched_local else "stage_command",
        )
        return {"event_id": ev["id"], "command": cmd}

    # ---- 前端宿主游戏会话、污点安全阀与配额端点 ----
    @app.post("/api/profiles/{pid}/game-sessions/start", tags=["play"])
    def start_profile_game_session(pid: int, body: star_policy.GameSessionStartBody, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        _, now_s = day_now()
        return star_policy.start_game_session(
            conn,
            pid,
            source_type=body.source_type,
            lesson_id=body.lesson_id,
            title=body.title,
            domain=body.domain,
            template=body.template,
            play_mode=body.play_mode,
            now=now_s,
            now_ts=app.state.clock().timestamp(),
        )

    @app.post("/api/profiles/{pid}/game-sessions/taint", tags=["play"])
    def taint_profile_game_session(pid: int, body: star_policy.GameSessionTaintBody, owner: Owner, conn: Db):
        """前端宿主捕获平台 #716 supai:agent-js-injected 等事件后即时上报污点；若附带源码且经后端严格复验为纯样式调整，自动预开启保分。"""
        own_profile(conn, owner, pid)
        _, now_s = day_now()
        sess = star_policy.mark_session_taint(
            conn,
            pid,
            taint_reason=body.taint_reason,
            session_id=body.session_id,
            detail=body.detail,
            now=now_s,
            now_ts=app.state.clock().timestamp(),
        )
        # 安全红线：仅当后端独立复验 body.code 严格为纯样式且非 demo 局时才自动预开启保分，绝不轻信前端自报布尔标志
        if body.code and sess and sess.get("play_mode") != "demo" and body.taint_reason in ("host_js_injected", "sandbox_js_injected"):
            verdict = eval_safety.classify_eval_code(body.code)
            if verdict.is_pure_style:
                armed_sess, _ = star_policy.arm_auto_pure_style_keep_score(
                    conn, pid, sess["session_id"], now=now_s, detail=body.detail or "pure_style_css"
                )
                if armed_sess:
                    sess = armed_sess
        return {"ok": True, "session": sess, **star_policy.build_js_inject_keep_score_hint(sess)}

    @app.post("/api/profiles/{pid}/game-sessions/finish", tags=["play"])
    def finish_profile_game_session(pid: int, body: star_policy.GameSessionFinishBody, owner: Owner, conn: Db):
        """前端宿主在收到 #713 HTML 沙箱 game_finished 时写入客观耗时与有效题数凭证（绝不直接加星）。"""
        row = own_profile(conn, owner, pid)
        today_s, now_s = day_now()
        sess = star_policy.record_session_finish(
            conn,
            pid,
            body,
            now=now_s,
            now_ts=app.state.clock().timestamp(),
        )
        out_fin: dict[str, Any] = {"ok": True, "session": sess}
        if body.cleared and sess.get("play_mode") == "normal" and (body.score is None or int(body.score) >= 40):
            nc = daily_quest.build_post_clear_choices(
                conn,
                row,
                app.state.courses,
                lesson_id=(body.lesson_id or sess.get("lesson_id") or "ai-custom-html").strip() or "ai-custom-html",
                today=today_s,
                now=now_s,
                domain=(body.domain or sess.get("domain") or "math").strip() or "math",
                template=str(sess.get("template") or "ai_remix_html"),
            )
            out_fin["next_choices"] = nc
            app.state.state_bridge.set_post_clear_choices(pid, daily_quest.compact_post_clear_choices(nc))
        return out_fin

    @app.get("/api/profiles/{pid}/star-quota", tags=["play"])
    def profile_star_quota(pid: int, owner: Owner, conn: Db):
        row = own_profile(conn, owner, pid)
        today, now_s = day_now()
        return star_policy.get_quota(conn, row, day=today, now=now_s, now_ts=app.state.clock().timestamp())

    # ---- 状态注入桥（Program -> AI，对齐 architecture §4.2 与 #699） ----
    @app.post("/api/profiles/{pid}/bridge/sync", tags=["bridge"])
    def bridge_sync(pid: int, body: BridgeSyncBody, request: Request, owner: Owner, conn: Db):
        """定期/切页静默同步：上报 <8KB 前端/HTML 状态与多端 client_id，不打断孩子游玩。"""
        row = own_profile(conn, owner, pid)
        now_ts = app.state.clock().timestamp()
        try:
            _mark_client_profile_active(conn, owner, pid, body.client_id, now_ts=now_ts)
            res = app.state.state_bridge.sync_state(
                pid,
                client_id=body.client_id,
                visibility=body.visibility,
                voice_active=body.voice_active,
                voice_explicit_off=body.voice_explicit_off,
                client_seq=body.client_seq,
                reason=body.reason,
                snapshot=_strip_spoofed_trust(body.snapshot),
                recent_actions=body.recent_actions,
                now=now_ts,
            )
            if isinstance(body.snapshot, dict) and "open_layer" in body.snapshot and res.get("is_active"):
                _record_profile_open_layer(pid, body.snapshot.get("open_layer"))
            if res.get("stale_voice_ignored"):
                log.warning(
                    "bridge.sync.stale_voice_ignored owner=%s profile=%s client_id=%s client_seq=%s reason=%s",
                    owner,
                    pid,
                    body.client_id,
                    body.client_seq,
                    body.reason,
                )
            app.state.state_bridge.bind_client_secret(
                pid, body.client_id, _read_client_secret(request, body.client_secret), now=now_ts
            )
        except ValueError as e:
            raise HTTPException(422, str(e))
        # 静默通知 AI 适配层更新上下文，silent=True 保证不返回任何打断指令
        signal(
            pid,
            "stage.sync",
            {"nickname": row["nickname"], "total_stars": row["stars"], "sync_reason": body.reason},
            owner=owner,
            request=request,
            client_id=body.client_id,
            silent=True,
            voice_active=body.voice_active,
        )
        return res

    @app.get("/api/profiles/{pid}/bridge/status", tags=["bridge"])
    def bridge_status(pid: int, request: Request, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        st = app.state.state_bridge.status(pid, now=app.state.clock().timestamp())
        site_id = (request.headers.get("x-supai-site") or settings.tonglu_site_id or "kids-island").strip()[:64]
        tonglu_diag = (
            app.state.ai.diag_for(owner, site_id)
            if isinstance(app.state.ai, TongluSiteProvider)
            else {
                "provider": app.state.ai.name,
                "fallback": settings.ai_fallback,
                "configured": bool(settings.tonglu_api_base),
                "site_id": site_id,
                "mode": f"local_{app.state.ai.name}",
                "connected": False,
                "task_binding": None,
            }
        )
        return {
            **st,
            "ai_provider": app.state.ai.name,
            "sync_interval_sec": settings.bridge_sync_interval_sec,
            "idle_threshold_sec": settings.bridge_idle_threshold_sec,
            "tonglu": tonglu_diag,
        }

    @app.get("/api/profiles/{pid}/bridge/logs", tags=["bridge"])
    def bridge_logs(pid: int, owner: Owner, conn: Db, limit: int = Query(50, ge=1, le=50)):
        own_profile(conn, owner, pid)
        return {"logs": app.state.state_bridge.logs(pid, limit=limit)}

    @app.post("/api/profiles/{pid}/bridge/screenshot/request", tags=["bridge"])
    def bridge_screenshot_request(pid: int, body: BridgeScreenshotRequestBody, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        try:
            req = app.state.state_bridge.request_screenshot(
                pid, reason=body.reason, requested_by="bridge_api", now=app.state.clock().timestamp()
            )
        except PermissionError as e:
            raise HTTPException(429, str(e))
        ev = app.state.hub.publish(
            pid,
            {
                "op": "stage.act",
                "action": "capture_snapshot",
                "payload": {"request_id": req.request_id, "max_bytes": req.max_bytes, "reason": req.reason},
            },
            target_client_id=req.target_client_id,
        )
        return {
            "request_id": req.request_id,
            "target_client_id": req.target_client_id,
            "max_bytes": req.max_bytes,
            "event_id": ev["id"],
        }

    @app.post("/api/profiles/{pid}/bridge/screenshot", tags=["bridge"])
    def bridge_screenshot_upload(pid: int, body: BridgeScreenshotUploadBody, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        try:
            rec = app.state.state_bridge.submit_screenshot(
                pid,
                request_id=body.request_id,
                client_id=body.client_id,
                data_url=body.data_url,
                width=body.width,
                height=body.height,
                now=app.state.clock().timestamp(),
            )
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"ok": True, "screenshot": rec.meta()}

    @app.get("/api/profiles/{pid}/bridge/screenshot/latest", tags=["bridge"])
    def bridge_screenshot_latest(pid: int, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        rec = app.state.state_bridge.latest_screenshot(pid)
        if rec is None:
            raise HTTPException(404, "暂无按需截图")
        return {**rec.meta(), "data_url": rec.data_url}

    @app.post("/api/profiles/{pid}/bridge/remix", tags=["bridge"])
    def bridge_remix(pid: int, body: RemixBody, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        st = app.state.state_bridge.status(pid, now=app.state.clock().timestamp())
        cur_lid = (st.get("snapshot") or {}).get("lesson_id")
        try:
            cmds = build_remix_commands(
                courses=app.state.courses,
                max_html_bytes=settings.max_html_bytes,
                theme=body.theme,
                target=body.target,
                difficulty=body.difficulty,
                template=body.template,
                args_patch=body.args_patch,
                custom_html=body.html,
                subtitle=body.subtitle,
                current_lesson_id=cur_lid,
            )
        except ValueError as e:
            raise HTTPException(422, str(e))
        _, now_s = day_now()
        now_ts = app.state.clock().timestamp()
        req_cid = _validate_optional_client_id(body.client_id)
        target_cid = req_cid or st.get("active_client_id")
        _guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="bridge_remix")
        sess = star_policy.start_game_session(
            conn,
            pid,
            source_type="remix",
            lesson_id=cur_lid or "",
            title=body.theme or "AI 现场改题",
            domain="math",
            template=body.template or ("html" if body.html else "ai_remix_html"),
            now=now_s,
            now_ts=now_ts,
        )
        ids = emit(pid, cmds, target_client_id=target_cid, source="agent_remix")
        app.state.state_bridge.record_trigger(
            pid,
            signal="director.remix",
            provider=app.state.ai.name,
            client_id=st.get("active_client_id"),
            payload_bytes=serialized_size(cmds),
            command_ops=[c["op"] for c in cmds],
            outcome="remixed",
            now=now_ts,
        )
        return {"event_ids": ids, "commands": cmds, "game_session": sess}

    # ---- 标准化站点 Agent 工具接口（对齐 site.json api[] 与 #699 site_agent:control） ----
    @app.get("/api/agent/state", tags=["agent"])
    def agent_state(request: Request, owner: Owner, conn: Db, profile_id: int | None = Query(default=None)):
        """供专属 Agent 查询当前访客的实时紧凑（<4KB 常规态）前端/HTML 状态、统计摘要、星星配额与不可伪造的站长/管理员身份标记，绝不含家长锁/凭据。"""
        row = resolve_agent_profile(conn, owner, profile_id)
        pid = row["id"]
        today, now_s = day_now()
        now_ts = app.state.clock().timestamp()
        bridge_st = app.state.state_bridge.status(pid, now=now_ts)
        stats_full = scoring.stats(conn, row, sorted(app.state.courses.domain_ids()), today, days=7, courses=app.state.courses)
        playtime = scoring.playtime_status(conn, row, today)
        trust = auth.resolve_viewer_trust_context(request, settings)
        quota = star_policy.get_quota(conn, row, day=today, now=now_s, now_ts=now_ts)
        daily_quest_summary = daily_quest.compact_agent_summary(conn, row, app.state.courses, today, now_s)
        hub_state = app.state.bridge.get_state(pid)
        hub_snap = hub_state.get("state") if isinstance(hub_state.get("state"), dict) else {}
        sb_snap = _strip_spoofed_trust(bridge_st["snapshot"])
        sb_snap_dict = sb_snap if isinstance(sb_snap, dict) else {}
        resolved_active_cid = bridge_st["active_client_id"] or hub_state.get("active_client_id")

        stage = app.state.hub.state(pid, client_id=resolved_active_cid) if resolved_active_cid else app.state.hub.state(pid)
        if stage.get("stage") is None and resolved_active_cid:
            stage = app.state.hub.state(pid)
        raw_cur_stage = stage.get("stage")
        hub_stage_ts = float(stage.get("stage_ts") or 0.0)
        hub_ts = float(hub_state.get("updated_at") or 0.0)
        sb_ts = float(sb_snap_dict.get("updated_at") or 0.0)
        active_fe_ts = max(hub_ts, sb_ts)

        # 对齐活跃前端真实舞台状态（目标 #1157：防止 hub 停留在旧 companion 而用户已在真实模板关）
        fe_stage_obj = hub_snap.get("stage") if isinstance(hub_snap.get("stage"), dict) else {}
        fe_lesson_obj = hub_snap.get("lesson") if isinstance(hub_snap.get("lesson"), dict) else {}
        use_hub_first = hub_ts >= sb_ts and bool(fe_stage_obj.get("kind"))
        fe_kind = str((fe_stage_obj.get("kind") if use_hub_first else sb_snap_dict.get("stage_kind")) or fe_stage_obj.get("kind") or sb_snap_dict.get("stage_kind") or "").strip()
        fe_lid = str((fe_lesson_obj.get("id") if use_hub_first else sb_snap_dict.get("lesson_id")) or fe_lesson_obj.get("id") or sb_snap_dict.get("lesson_id") or "").strip() or None
        fe_ltitle = str((fe_lesson_obj.get("title") if use_hub_first else sb_snap_dict.get("lesson_title")) or fe_lesson_obj.get("title") or sb_snap_dict.get("lesson_title") or "").strip() or None
        fe_tpl = str((fe_stage_obj.get("template") or fe_lesson_obj.get("template") if use_hub_first else sb_snap_dict.get("template")) or fe_stage_obj.get("template") or sb_snap_dict.get("template") or "").strip() or None
        fe_domain = str((fe_lesson_obj.get("domain") if use_hub_first else sb_snap_dict.get("domain")) or fe_lesson_obj.get("domain") or sb_snap_dict.get("domain") or "").strip() or None
        fe_pack = str(sb_snap_dict.get("pack_id") or "").strip() or None
        fe_scene = str((fe_stage_obj.get("scene") if use_hub_first else sb_snap_dict.get("scene")) or fe_stage_obj.get("scene") or sb_snap_dict.get("scene") or "").strip() or None

        reconciled_stage: dict[str, Any] | None = dict(raw_cur_stage) if isinstance(raw_cur_stage, dict) else None
        if fe_kind and fe_kind != "loading":
            hub_kind = str((reconciled_stage or {}).get("kind") or "")
            hub_lid = (reconciled_stage or {}).get("lesson_id")
            fe_newer = active_fe_ts > hub_stage_ts + 0.05
            if reconciled_stage is None or (fe_newer and (hub_kind != fe_kind or (fe_lid and hub_lid != fe_lid))):
                reconciled_stage = {
                    "op": "stage.show",
                    "kind": fe_kind,
                    **({"template": fe_tpl} if fe_tpl else {}),
                    **({"scene": fe_scene or ("island" if fe_kind == "companion" else None)} if (fe_scene or fe_kind == "companion") else {}),
                    **({"lesson_id": fe_lid} if fe_lid else {}),
                    **({"lesson_title": fe_ltitle} if fe_ltitle else {}),
                    **({"domain": fe_domain} if fe_domain else {}),
                    **({"pack_id": fe_pack} if fe_pack else {}),
                }
        cur_stage = reconciled_stage or {}
        cur_lesson_meta: dict[str, Any] | None = None
        if isinstance(cur_stage, dict):
            if isinstance(cur_stage.get("meta"), dict):
                cur_lesson_meta = cur_stage["meta"]
            elif cur_stage.get("lesson_id"):
                lid = str(cur_stage["lesson_id"])
                found_cur = app.state.courses.find_lesson(lid, cur_stage.get("pack_id"))
                if found_cur and found_cur[1].meta is not None:
                    cur_lesson_meta = micro_meta(found_cur[1].meta)
                else:
                    hz_cur = hanzi_bank.build_unit_lesson(lid) if cur_stage.get("pack_id") in (None, "", hanzi_bank.VIRTUAL_PACK_ID) else None
                    if hz_cur and hz_cur[1].meta is not None:
                        cur_lesson_meta = micro_meta(hz_cur[1].meta)
                    else:
                        dyn_cur = find_dynamic_lesson(conn, owner, lid, cur_stage.get("pack_id"))
                        if dyn_cur and dyn_cur[1].meta is not None:
                            cur_lesson_meta = micro_meta(dyn_cur[1].meta)

        open_layer = _resolve_latest_open_layer(pid, now_ts=now_ts)
        is_parent_private = str(open_layer or "") in ("parent_private", "parent-lock-layer", "parent-layer")
        if is_parent_private:
            interactive_actions: list[dict[str, Any]] = []
            stage_context: dict[str, Any] = {"open_layer": "parent_private"}
        else:
            primary_src = hub_snap if hub_ts >= sb_ts and hub_snap.get("interactive_actions") is not None else sb_snap_dict
            fallback_src = sb_snap_dict if primary_src is hub_snap else hub_snap
            raw_actions = primary_src.get("interactive_actions")
            if not isinstance(raw_actions, list):
                raw_actions = fallback_src.get("interactive_actions") if isinstance(fallback_src.get("interactive_actions"), list) else []
            if not raw_actions and isinstance(hub_snap.get("html_summary"), dict):
                btns = hub_snap["html_summary"].get("buttons") or []
                raw_actions = [
                    {
                        "action_id": b.get("testid") or f"btn-{i}",
                        "label": str(b.get("text") or "").strip(),
                        "role": "control",
                        "scope": "stage",
                        "disabled": bool(b.get("disabled")),
                        "testid": b.get("testid"),
                    }
                    for i, b in enumerate(btns[:24])
                    if isinstance(b, dict) and str(b.get("text") or "").strip()
                ]
            interactive_actions = [dict(a) for a in raw_actions[:24] if isinstance(a, dict)]
            seen_aids = {str(a.get("action_id") or "") for a in interactive_actions}
            cur_kind = cur_stage.get("kind") if isinstance(cur_stage, dict) else None
            sb_kind = sb_snap_dict.get("stage_kind") if isinstance(sb_snap_dict, dict) else None
            is_companion_stage = (cur_kind in (None, "", "companion")) and (sb_kind in (None, "", "companion"))
            if is_companion_stage and not any(aid.startswith("shell:lesson:") for aid in seen_aids):
                dq_full = daily_quest.get_or_create_daily_quest(conn, row, app.state.courses, today, now_s)
                for s_idx, slot in enumerate((dq_full.get("slots") or [])[:3]):
                    if not isinstance(slot, dict) or not slot.get("lesson_id"):
                        continue
                    aid = f"shell:lesson:{slot['lesson_id']}"
                    if aid in seen_aids or len(interactive_actions) >= 24:
                        continue
                    seen_aids.add(aid)
                    title_s = str(slot.get("title") or slot["lesson_id"]).strip()
                    interactive_actions.append({
                        "action_id": aid,
                        "label": title_s[:36],
                        "role": "option",
                        "scope": "shell",
                        "disabled": False,
                        "keywords": [f"第{s_idx + 1}个", "开始玩", title_s[:16]],
                        "testid": "quick-play-card",
                    })
            if isinstance(cur_stage, dict) and cur_stage.get("kind") == "template" and "shell:replay" not in seen_aids:
                interactive_actions.append({"action_id": "shell:replay", "label": "再玩一次", "role": "nav", "scope": "shell", "disabled": False, "keywords": ["重玩", "重新开始"]})
            for sh in (
                {"action_id": "shell:home", "label": "回首页", "role": "nav", "scope": "shell", "disabled": False, "keywords": ["返回首页", "回家"]},
                {"action_id": "shell:lessons", "label": "选课", "role": "nav", "scope": "shell", "disabled": False, "keywords": ["打开选课", "换个游戏"]},
            ):
                if sh["action_id"] not in seen_aids and len(interactive_actions) < 28:
                    interactive_actions.append(sh)
            raw_ctx = primary_src.get("stage_context")
            if not isinstance(raw_ctx, dict) or not raw_ctx:
                raw_ctx = fallback_src.get("stage_context") if isinstance(fallback_src.get("stage_context"), dict) else {}
            stage_context = dict(raw_ctx) if isinstance(raw_ctx, dict) else {}
            if not stage_context and isinstance(hub_snap.get("html_summary"), dict):
                hs = hub_snap["html_summary"]
                stage_context = {
                    k: v
                    for k, v in {
                        "title": hs.get("title"),
                        "prompt": hs.get("prompt"),
                        "hint": hs.get("hint"),
                    }.items()
                    if v
                }
            if is_companion_stage:
                stage_context.setdefault("stage", "companion")
                stage_context.setdefault(
                    "quick_nav_hint",
                    "当前在首页（仅平铺今日3关与选课按钮）；孩子说打开某类游戏（如“帮我打开编程游戏”“科学实验”“识字”）请直调 navigate_stage(query=...) 秒切未玩关。",
                )
                stage_context.setdefault(
                    "quick_nav_domains",
                    [
                        {"label": "编程游戏", "query": "编程游戏", "template": "block_maze"},
                        {"label": "数学算术", "query": "算术", "template": "count_bond"},
                        {"label": "识字游戏", "query": "识字", "template": "hanzi_magic"},
                        {"label": "英语拼读", "query": "英语", "template": "english_phonics_lab"},
                        {"label": "科学实验", "query": "科学实验", "template": "science_lab"},
                        {"label": "古诗故事", "query": "古诗", "template": "poetry_garden"},
                    ],
                )

        # 紧凑裁剪 stage / frontend_snapshot / clients / recent_actions（目标 #1157：杜绝 12KB+ 触发 MCP >4KB 落盘）
        compact_stage: dict[str, Any] | None = None
        if isinstance(reconciled_stage, dict) and reconciled_stage:
            compact_stage = {
                k: reconciled_stage[k]
                for k in ("op", "kind", "template", "scene", "lesson_id", "lesson_title", "domain", "pack_id", "caption", "src")
                if k in reconciled_stage and reconciled_stage[k] is not None
            }
            raw_args = reconciled_stage.get("args")
            if isinstance(raw_args, dict):
                if isinstance(raw_args.get("levels"), list):
                    compact_stage["levels_count"] = len(raw_args["levels"])
                if isinstance(raw_args.get("rounds"), list):
                    compact_stage["rounds_count"] = len(raw_args["rounds"])
                if isinstance(raw_args.get("title"), str) and raw_args["title"].strip():
                    compact_stage["args_title"] = raw_args["title"].strip()[:48]
            if isinstance(reconciled_stage.get("html"), str):
                compact_stage["html_bytes"] = len(reconciled_stage["html"].encode("utf-8"))

        compact_fe_snap: dict[str, Any] | None = None
        if isinstance(sb_snap, dict) and sb_snap:
            _DUP_KEYS = {"interactive_actions", "stage_context", "recent_actions", "shadowProtectTerms", "playtime"}
            compact_fe_snap = {k: v for k, v in sb_snap.items() if k not in _DUP_KEYS}
            if isinstance(compact_fe_snap.get("stage_html_summary"), str):
                compact_fe_snap["stage_html_summary"] = compact_fe_snap["stage_html_summary"][:140]
            ls_val = compact_fe_snap.get("localSpeech")
            if isinstance(ls_val, dict):
                compact_fe_snap["localSpeech"] = {
                    k: (str(ls_val[k])[:64] if isinstance(ls_val[k], str) else ls_val[k])
                    for k in ("speaking", "text", "lastSpokenText", "endedAt", "source")
                    if k in ls_val and ls_val[k] not in (None, "")
                }

        raw_clients = bridge_st.get("clients") if isinstance(bridge_st.get("clients"), list) else []
        real_clients = [c for c in raw_clients if isinstance(c, dict) and not str(c.get("client_id") or "").startswith("probe-")]
        clean_clients = (real_clients if real_clients else raw_clients)[:3]

        compact_recent = [
            {
                k: (str(a[k])[:36] if isinstance(a[k], str) else a[k])
                for k in ("action", "ts", "lesson_id", "target", "detail", "repeat")
                if k in a and a[k] not in (None, "")
            }
            for a in (bridge_st.get("recent_actions") or [])
            if isinstance(a, dict)
        ]

        compact_actions: list[dict[str, Any]] = []
        for a in interactive_actions:
            ca = {k: v for k, v in a.items() if k != "keywords"}
            if ca.get("testid") and ca.get("testid") == ca.get("action_id"):
                ca.pop("testid", None)
            if ca.get("disabled") is False:
                ca.pop("disabled", None)
            kws = a.get("keywords")
            if isinstance(kws, list) and kws:
                lbl_s = str(a.get("label") or "").strip()
                kept = [str(w)[:16] for w in kws if str(w).strip() and str(w).strip() != lbl_s][:2]
                if kept:
                    ca["keywords"] = kept
            compact_actions.append(ca)

        raw_sess = quota["active_session"]
        compact_sess = (
            {
                k: raw_sess[k]
                for k in (
                    "session_id", "source_type", "lesson_id", "title", "domain", "template",
                    "play_mode", "tainted_by_ai", "taint_reason", "js_injected",
                    "keep_score_applied", "keep_score_armed", "auto_pure_style_keep_score",
                    "status", "cleared", "score",
                )
                if k in raw_sess
            }
            if isinstance(raw_sess, dict)
            else None
        )

        out = {
            "profile": {
                "id": pid,
                "nickname": row["nickname"],
                "stars": row["stars"],
                "difficulty": row["difficulty"],
                "daily_limit_minutes": row["daily_limit_minutes"],
                "eyecare_enabled": bool(row["eyecare_enabled"]) if "eyecare_enabled" in row.keys() else True,
                "parent_note": row["parent_note"][:120],
            },
            "viewer_trust": trust,
            "viewer_is_site_owner_or_admin": trust["viewer_is_site_owner_or_admin"],
            "active_client_id": resolved_active_cid,
            "clients": clean_clients,
            "stage": compact_stage,
            "current_lesson_meta": cur_lesson_meta,
            "subtitle": stage["subtitle"],
            "interactive_actions": compact_actions,
            "stage_context": stage_context,
            "voice_interaction_ready": bool(resolved_active_cid),
            "frontend_snapshot": compact_fe_snap if compact_fe_snap is not None else sb_snap,
            "recent_actions": compact_recent,
            "summary": stats_full.get("summary", {}),
            "weak_points": (stats_full.get("weak_points") or [])[:3],
            "daily_quest": daily_quest_summary,
            "post_clear_choices": bridge_st["post_clear_choices"],
            "learning_preferences": learning_prefs.compact_agent_preferences(conn, pid),
            "playtime": playtime,
            "star_quota": {
                "today_total_earned": quota["today_total_earned"],
                "daily_total_limit": quota["daily_total_limit"],
                "daily_total_remaining": quota["daily_total_remaining"],
                "today_ai_earned": quota["today_ai_earned"],
                "daily_ai_limit": quota["daily_ai_limit"],
                "daily_ai_remaining": quota["daily_ai_remaining"],
                "ai_award_paused": quota["ai_award_paused"],
                "repeat_decay_enabled": quota["repeat_decay_enabled"],
            },
            "active_game_session": compact_sess,
            "latest_screenshot": bridge_st["latest_screenshot"],
            "ai_provider": app.state.ai.name,
        }

        def _out_bytes() -> int:
            return len(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

        if _out_bytes() > 3600:
            for item in out["interactive_actions"]:
                item.pop("keywords", None)
        if _out_bytes() > 3600 and len(out["weak_points"]) > 1:
            out["weak_points"] = out["weak_points"][:1]
        if _out_bytes() > 3600 and isinstance(out.get("frontend_snapshot"), dict):
            for trim_k in ("stage_html_summary", "subtitle_text", "subtitle_mood", "viewport", "stars", "video_playing", "domain", "pack_id", "lesson_title"):
                out["frontend_snapshot"].pop(trim_k, None)
        if _out_bytes() > 3600 and isinstance(out.get("current_lesson_meta"), dict):
            out["current_lesson_meta"] = {
                k: out["current_lesson_meta"][k]
                for k in ("category", "category_name", "difficulty", "age_range")
                if k in out["current_lesson_meta"]
            }
        if _out_bytes() > 3600 and isinstance(out.get("daily_quest"), dict) and isinstance(out["daily_quest"].get("slots"), list):
            out["daily_quest"] = {
                **out["daily_quest"],
                "slots": [
                    {k: s[k] for k in ("lesson_id", "title", "done") if k in s}
                    for s in out["daily_quest"]["slots"][:3]
                    if isinstance(s, dict)
                ],
            }
        if _out_bytes() > 3600 and isinstance(out.get("clients"), list) and len(out["clients"]) > 1:
            out["clients"] = out["clients"][:1]
        if _out_bytes() > 3600 and isinstance(out.get("active_game_session"), dict):
            out["active_game_session"] = {
                k: out["active_game_session"][k]
                for k in ("session_id", "lesson_id", "play_mode", "tainted_by_ai", "keep_score_armed", "status")
                if k in out["active_game_session"]
            }
        if _out_bytes() > 3600 and isinstance(out.get("subtitle"), dict) and isinstance(out["subtitle"].get("text"), str):
            out["subtitle"] = {**out["subtitle"], "text": out["subtitle"]["text"][:120]}
        if _out_bytes() > 3500 and isinstance(out.get("frontend_snapshot"), dict):
            out["frontend_snapshot"] = {
                k: out["frontend_snapshot"][k]
                for k in ("open_layer", "page_context", "last_game_finish")
                if k in out["frontend_snapshot"] and out["frontend_snapshot"][k] is not None
            }
        if _out_bytes() > 3500 and isinstance(out.get("clients"), list):
            out["clients"] = [
                {k: c[k] for k in ("client_id", "active", "voice_active", "voice_explicit_off") if k in c}
                for c in out["clients"][:1]
                if isinstance(c, dict)
            ]
        if _out_bytes() > 3500 and isinstance(out.get("viewer_trust"), dict):
            out["viewer_trust"] = {
                k: out["viewer_trust"][k]
                for k in ("viewer_is_site_owner_or_admin", "viewer_role", "allow_debug_and_master_notify")
                if k in out["viewer_trust"]
            }
        if _out_bytes() > 3500 and isinstance(out.get("daily_quest"), dict):
            out["daily_quest"] = {
                k: out["daily_quest"][k]
                for k in ("day", "completed_count", "total_slots", "chest_opened", "pending_wrong_count")
                if k in out["daily_quest"]
            }
        if _out_bytes() > 3500 and isinstance(out.get("stage_context"), dict):
            # 保留完整结构化业务字段（如 role_persona / supported_actions / scenario），仅裁剪超长字符串
            out["stage_context"] = {
                k: (v[:100] if isinstance(v, str) and len(v) > 100 else v)
                for k, v in out["stage_context"].items()
            }
        if _out_bytes() > 3500 and isinstance(out.get("learning_preferences"), dict) and not out["learning_preferences"].get("has_custom"):
            out["learning_preferences"] = {"has_custom": False}
        if _out_bytes() > 3500 and isinstance(out.get("summary"), dict):
            out["summary"] = {k: v for k, v in out["summary"].items() if not isinstance(v, (dict, list))}
        if _out_bytes() > 3500 and isinstance(out.get("star_quota"), dict):
            out["star_quota"] = {
                k: out["star_quota"][k]
                for k in ("daily_total_remaining", "daily_ai_remaining", "ai_award_paused")
                if k in out["star_quota"]
            }
        if _out_bytes() > 3500 and isinstance(out.get("playtime"), dict):
            out["playtime"] = {
                k: out["playtime"][k]
                for k in ("used_seconds", "remaining_seconds", "reached")
                if k in out["playtime"]
            }
        if _out_bytes() > 3500 and isinstance(out.get("profile"), dict) and not out["profile"].get("parent_note"):
            out["profile"].pop("parent_note", None)
        if _out_bytes() > 3500 and len(out["interactive_actions"]) > 12:
            shell_keep = [a for a in out["interactive_actions"] if a.get("scope") == "shell"]
            stage_keep = [a for a in out["interactive_actions"] if a.get("scope") != "shell"]
            room = max(9, 12 - len(shell_keep))
            out["interactive_actions"] = stage_keep[:room] + shell_keep
        if _out_bytes() > 3500:
            for item in out["interactive_actions"]:
                if item.get("role") == "control":
                    item.pop("role", None)
                if isinstance(item.get("label"), str) and len(item["label"]) > 12:
                    item["label"] = item["label"][:12]
        if _out_bytes() > 3500 and isinstance(out.get("subtitle"), dict) and isinstance(out["subtitle"].get("text"), str):
            out["subtitle"] = {**out["subtitle"], "text": out["subtitle"]["text"][:60]}
        if _out_bytes() > 3500 and isinstance(out.get("current_lesson_meta"), dict):
            out["current_lesson_meta"] = {
                k: out["current_lesson_meta"][k]
                for k in ("category", "difficulty")
                if k in out["current_lesson_meta"]
            }
        if _out_bytes() > 3500 and len(out["recent_actions"]) > 1:
            # 优先保留完整环形队列条数与末条 detail（兼容 #993 20 条审计轨迹），先压缩历史条冗余字段
            trimmed_recent = []
            last_idx = len(out["recent_actions"]) - 1
            for idx, item in enumerate(out["recent_actions"]):
                keep_keys = ("action", "ts", "target", "detail") if idx == last_idx else ("action", "ts", "target")
                trimmed_recent.append({k: item[k] for k in keep_keys if k in item})
            out["recent_actions"] = trimmed_recent
        if _out_bytes() > 3900 and len(out["recent_actions"]) > 6:
            out["recent_actions"] = out["recent_actions"][-6:]
        return out

    @app.get("/api/agent/lessons", tags=["agent"])
    def agent_lessons(
        owner: Owner,
        conn: Db,
        profile_id: int | None = Query(default=None),
        pack_id: str | None = Query(default=None),
        domain: str | None = Query(default=None),
        category: str | None = Query(default=None, max_length=40),
        knowledge_point: str | None = Query(default=None, max_length=80),
        difficulty: Literal["L1", "L2", "L3", "L4", "L5"] | None = Query(default=None),
        kind: str | None = Query(default=None),
        template: str | None = Query(default=None, max_length=64),
        play_status: str | None = Query(default=None, max_length=32),
        q: str | None = Query(default=None, max_length=64),
        query: str | None = Query(default=None, max_length=64),
        include_subtraction: bool = Query(default=False),
        limit: int = Query(30, ge=1, le=100),
    ):
        """供专属 Agent 单次查询可导航课程列表并天然附带当前孩子逐关学习记录（自动排除已下线与家长屏蔽类别，未玩优先排序，无需另调接口拼凑）。"""
        if play_status is not None and play_status not in ("unplayed", "played_not_passed", "passed", "played"):
            raise HTTPException(
                422,
                "不支持的 play_status 参数，仅支持 unplayed / played_not_passed / passed / played",
            )
        prow: sqlite3.Row | None = None
        prefs: dict[str, Any] | None = None
        records_index: dict[str, Any] | None = None
        if profile_id is not None:
            prow = resolve_agent_profile(conn, owner, profile_id)
        else:
            try:
                prow = resolve_agent_profile(conn, owner, None)
            except HTTPException:
                prow = None
        if prow is not None:
            pid_resolved = int(prow["id"])
            prefs = learning_prefs.get_profile_preferences(conn, pid_resolved)
            records_index = scoring.lesson_learning_records(conn, pid_resolved)

        def _meta_matches(les: Lesson) -> bool:
            if category:
                if les.meta is None:
                    return False
                if les.meta.category != category and category not in les.meta.secondary_categories:
                    return False
            if knowledge_point:
                if les.meta is None or knowledge_point not in les.meta.knowledge_points:
                    return False
            if difficulty:
                if les.meta is None or les.meta.difficulty != difficulty:
                    return False
            return True

        packs = [app.state.courses.get(pack_id)] if pack_id else app.state.courses.packs()
        items: list[dict[str, Any]] = []
        kw = (q or query or "").strip().lower()
        allow_sub = bool(include_subtraction) or is_explicit_subtraction_query(kw)
        tpl_filter = (template or "").strip().lower()
        for lp in packs:
            if lp is None:
                continue
            for w in sorted(lp.pack.weeks, key=lambda x: x.week):
                for idx, les in enumerate(w.lessons):
                    retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
                    if retired:
                        continue
                    if not allow_sub and is_subtraction_or_reverse_bond_lesson(les)[0]:
                        continue
                    if prefs and learning_prefs.is_lesson_blocked(les, prefs, pack_id=lp.pack.pack_id)[0]:
                        continue
                    if domain and les.domain != domain:
                        continue
                    if kind and les.kind != kind:
                        continue
                    if tpl_filter and (les.template or "").lower() != tpl_filter:
                        continue
                    if not _meta_matches(les):
                        continue
                    meta_hay = " ".join((les.meta.tags if les.meta else []) + (les.meta.knowledge_points if les.meta else [])).lower()
                    if kw and kw not in (les.title or "").lower() and kw not in les.id.lower() and kw not in (les.template or "").lower() and kw not in meta_hay:
                        continue
                    s = lesson_summary(lp, les, w.week, idx)
                    if prefs and learning_prefs.preference_priority_rank(les, prefs, pack_id=lp.pack.pack_id) == 0:
                        s["prioritized"] = True
                    rec = scoring.resolve_lesson_record(records_index, lp.pack.pack_id, les.id)
                    scoring.attach_learning_record(s, rec)
                    items.append(s)
        # 补充当前用户未下线且未屏蔽的动态关卡
        sql = "SELECT * FROM dynamic_lessons WHERE owner_id=?"
        params: list[Any] = [owner]
        if pack_id:
            sql += " AND pack_id=?"
            params.append(pack_id)
        sql += " ORDER BY id DESC"
        for idx, r in enumerate(conn.execute(sql, params).fetchall()):
            pk, les, wk = row_to_dynamic_lesson(r)
            retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
            if retired:
                continue
            if not allow_sub and is_subtraction_or_reverse_bond_lesson(les)[0]:
                continue
            if prefs and learning_prefs.is_lesson_blocked(les, prefs, pack_id=pk)[0]:
                continue
            if domain and les.domain != domain:
                continue
            if kind and les.kind != kind:
                continue
            if tpl_filter and (les.template or "").lower() != tpl_filter:
                continue
            if not _meta_matches(les):
                continue
            meta_hay = " ".join((les.meta.tags if les.meta else []) + (les.meta.knowledge_points if les.meta else [])).lower()
            if kw and kw not in (les.title or "").lower() and kw not in les.id.lower() and kw not in (les.template or "").lower() and kw not in meta_hay:
                continue
            dyn_item: dict[str, Any] = {
                "id": les.id, "pack_id": pk, "title": les.title, "domain": les.domain,
                "kind": les.kind, "template": les.template, "week": wk, "order": idx,
                "placeholder": False, "asset_exists": True, "dynamic": True,
            }
            if les.meta is not None:
                dyn_item["meta"] = compact_meta(les.meta)
            if prefs and learning_prefs.preference_priority_rank(les, prefs, pack_id=pk) == 0:
                dyn_item["prioritized"] = True
            rec = scoring.resolve_lesson_record(records_index, pk, les.id)
            scoring.attach_learning_record(dyn_item, rec)
            items.append(dyn_item)

        progress_summary = scoring.build_progress_summary(items)
        recommendation_hint = scoring.build_recommendation_hint(progress_summary)

        if play_status == "played":
            items = [it for it in items if it.get("played")]
        elif play_status is not None:
            items = [it for it in items if it.get("play_status") == play_status]

        def _lesson_sort_key(pair: tuple[int, dict[str, Any]]) -> tuple[Any, ...]:
            orig_i, it = pair
            prio_rank = 0 if it.get("prioritized") else 1
            st = str(it.get("play_status") or scoring.LESSON_STATUS_UNPLAYED)
            st_rank = scoring.LESSON_STATUS_RANK.get(st, 0)
            if st == scoring.LESSON_STATUS_PASSED:
                return (prio_rank, st_rank, int(it.get("best_stars") or 0), str(it.get("last_played_at") or ""), orig_i)
            return (prio_rank, st_rank, 0, "", orig_i)

        items = [it for _, it in sorted(enumerate(items), key=_lesson_sort_key)]

        out_resp: dict[str, Any] = {
            "profile_id": int(prow["id"]) if prow is not None else None,
            "lessons": items[:limit],
            "templates": list_templates()["templates"],
            "progress_summary": progress_summary,
            "status_legend": scoring.LESSON_STATUS_LEGEND,
            "recommendation_hint": recommendation_hint,
            "subtraction_policy": "default_excluded" if not allow_sub else "explicitly_included",
        }
        if prefs is not None:
            out_resp["learning_preferences"] = {
                "prioritized": prefs["prioritized"],
                "prioritized_names": prefs["prioritized_names"],
                "blocked": prefs["blocked"],
                "blocked_names": prefs["blocked_names"],
            }
        return out_resp

    def _find_lesson_for_agent_navigate(
        conn: sqlite3.Connection,
        owner: str,
        *,
        pack_id: str | None = None,
        kind: str | None = None,
        template: str | None = None,
        query: str | None = None,
        prefs: dict[str, Any] | None = None,
        records_index: dict[str, Any] | None = None,
    ) -> tuple[str, Lesson] | None:
        packs = [app.state.courses.get(pack_id)] if pack_id else sorted(
            app.state.courses.packs(),
            key=lambda lp: (0 if lp.pack.pack_id == "age-4-5" else (1 if lp.pack.pack_id == "island" else 2), lp.pack.pack_id),
        )
        kw = (query or "").strip().lower()
        query_template_aliases = {
            "英语绘本": "english_reader", "英文绘本": "english_reader", "分级阅读": "english_reader",
            "英语阅读": "english_reader", "英文阅读": "english_reader", "绘本馆": "english_reader",
            "蓝思": "english_reader", "raz": "english_reader", "lexile": "english_reader",
            "英文故事": "english_reader", "英语科普": "english_reader", "english_reader": "english_reader",
            "统计图": "data_chart_lab", "条形图": "data_chart_lab", "折线图": "data_chart_lab",
            "复式条形图": "data_chart_lab", "平均数": "data_chart_lab", "移多补少": "data_chart_lab",
            "概率转盘": "data_chart_lab", "概率": "data_chart_lab", "可能性": "data_chart_lab",
            "摸球": "data_chart_lab", "公平游戏": "data_chart_lab", "韦恩图": "data_chart_lab",
            "容斥原理": "data_chart_lab", "容斥": "data_chart_lab", "搭配树": "data_chart_lab",
            "乘法原理": "data_chart_lab", "加法原理": "data_chart_lab", "找次品": "data_chart_lab",
            "三分法": "data_chart_lab", "抽屉原理": "data_chart_lab", "鸽巢原理": "data_chart_lab",
            "最不利原则": "data_chart_lab", "报数博弈": "data_chart_lab", "取石子": "data_chart_lab",
            "data_chart_lab": "data_chart_lab",
            "几何沙盒": "geometry_sandbox", "几何空间": "geometry_sandbox", "量角器": "geometry_sandbox",
            "量角": "geometry_sandbox", "画角": "geometry_sandbox", "内角和": "geometry_sandbox",
            "跨时空": "ai_roleplay_world", "情境对话": "ai_roleplay_world", "对话屋": "ai_roleplay_world",
            "角色扮演": "ai_roleplay_world", "面包店": "ai_roleplay_world", "星际小老板": "ai_roleplay_world",
            "杂货铺": "ai_roleplay_world", "李白": "ai_roleplay_world", "恐龙探险": "ai_roleplay_world",
            "ai_roleplay_world": "ai_roleplay_world",
            "脑筋急转弯": "ai_brain_teaser", "脑洞急转弯": "ai_brain_teaser", "急转弯": "ai_brain_teaser",
            "脑洞擂台": "ai_brain_teaser", "猜谜": "ai_brain_teaser", "猜谜语": "ai_brain_teaser",
            "考波波": "ai_brain_teaser", "ai_brain_teaser": "ai_brain_teaser",
            "魔法神笔": "ai_magic_studio", "造物主": "ai_magic_studio", "神笔造物": "ai_magic_studio",
            "魔法工坊": "ai_magic_studio", "星际神兽": "ai_magic_studio", "超级潜艇": "ai_magic_studio",
            "深海潜艇": "ai_magic_studio", "魔法树屋": "ai_magic_studio", "未来发明": "ai_magic_studio",
            "ai_magic_studio": "ai_magic_studio", "ai_magic_brush": "ai_magic_studio",
            "锐角": "geometry_sandbox", "钝角": "geometry_sandbox", "平角": "geometry_sandbox",
            "周角": "geometry_sandbox", "面积割补": "geometry_sandbox", "割补": "geometry_sandbox",
            "周长平移": "geometry_sandbox", "平行四边形面积": "geometry_sandbox", "梯形面积": "geometry_sandbox",
            "三角形面积": "geometry_sandbox", "展开图": "geometry_sandbox", "3d展开": "geometry_sandbox",
            "三视图": "geometry_sandbox", "表面积": "geometry_sandbox", "棱长": "geometry_sandbox",
            "排水法": "geometry_sandbox", "量筒": "geometry_sandbox", "阿基米德": "geometry_sandbox",
            "体积": "geometry_sandbox", "容积": "geometry_sandbox",
            "数数": "count_bond", "算术": "count_bond", "加法": "count_bond", "减法": "count_bond", "恐龙蛋": "stage_count",
            "迷宫": "block_maze", "积木": "block_maze", "编程": "block_maze",
            "编程游戏": "block_maze", "编程小游戏": "block_maze", "积木编程": "block_maze",
            "积木游戏": "block_maze", "写代码": "block_maze", "代码": "block_maze",
            "coding": "block_maze", "机器人迷宫": "block_maze", "走迷宫": "block_maze",
            "规律": "pattern_strip", "排排队": "pattern_strip",
            "实验": "science_lab", "科普": "science_lab", "科学": "science_lab", "造雨": "science_lab", "浮沉": "science_lab", "混色": "science_lab",
            "水三态": "science_lab", "热传递": "science_lab", "热传导": "science_lab", "热对流": "science_lab",
            "电路": "science_lab", "串联": "science_lab", "并联": "science_lab", "短路": "science_lab",
            "导体": "science_lab", "绝缘体": "science_lab", "潜望镜": "science_lab", "反射角": "science_lab",
            "三棱镜": "science_lab", "音高": "science_lab", "杠杆": "science_lab", "力矩": "science_lab",
            "定滑轮": "science_lab", "动滑轮": "science_lab", "滑轮组": "science_lab", "斜面": "science_lab", "物理实验": "science_lab",
            "光合作用": "science_lab", "种子发芽": "science_lab", "磁铁": "science_lab", "食物链": "science_lab", "食物网": "science_lab",
            "呼吸": "science_lab", "消化": "science_lab", "血液循环": "science_lab", "膳食宝塔": "science_lab", "生命周期": "science_lab",
            "月相": "science_lab", "三球仪": "science_lab", "日食": "science_lab", "月食": "science_lab", "岩石": "science_lab", "土壤": "science_lab",
            "水循环": "science_lab", "桁架桥": "science_lab", "净水器": "science_lab", "活性炭": "science_lab", "保温杯": "science_lab", "工程原型": "science_lab",
            "查字典": "idiom_vocab_arena", "字典": "idiom_vocab_arena", "音序": "idiom_vocab_arena",
            "部首": "idiom_vocab_arena", "检字表": "idiom_vocab_arena", "多音字": "idiom_vocab_arena",
            "近义词": "idiom_vocab_arena", "反义词": "idiom_vocab_arena", "成语接龙": "idiom_vocab_arena",
            "成语擂台": "idiom_vocab_arena", "词语擂台": "idiom_vocab_arena", "词语辨析": "idiom_vocab_arena",
            "感情色彩": "idiom_vocab_arena", "褒义": "idiom_vocab_arena", "贬义": "idiom_vocab_arena",
            "排队问题": "word_problem_atelier", "等量代换": "word_problem_atelier", "天平代换": "word_problem_atelier",
            "线段图": "word_problem_atelier", "和差": "word_problem_atelier", "和倍": "word_problem_atelier",
            "差倍": "word_problem_atelier", "鸡兔同笼": "word_problem_atelier", "鸡兔": "word_problem_atelier",
            "抬脚": "word_problem_atelier", "相遇": "word_problem_atelier", "追及": "word_problem_atelier",
            "行程": "word_problem_atelier", "火车过桥": "word_problem_atelier", "植树": "word_problem_atelier",
            "逻辑游乐场": "word_problem_atelier", "思维建模": "word_problem_atelier",
            "分数": "math_lab_g35", "约分": "math_lab_g35", "通分": "math_lab_g35",
            "小数点": "math_lab_g35", "小数滑轨": "math_lab_g35", "分配律": "math_lab_g35",
            "结合律": "math_lab_g35", "运算律": "math_lab_g35", "质数": "math_lab_g35",
            "质数筛": "math_lab_g35", "埃氏筛": "math_lab_g35", "公因数": "math_lab_g35",
            "公倍数": "math_lab_g35", "gcd": "math_lab_g35", "lcm": "math_lab_g35",
            "解方程": "math_lab_g35", "方程天平": "math_lab_g35", "代数天平": "math_lab_g35",
            "等式天平": "math_lab_g35", "数论": "math_lab_g35", "高阶计算": "math_lab_g35",
            "阅读策略": "reading_detective", "阅读侦探": "reading_detective", "阅读小侦探": "reading_detective",
            "预测小侦探": "reading_detective", "预测策略": "reading_detective", "提问批注": "reading_detective",
            "批注本": "reading_detective", "速读": "reading_detective", "追光灯": "reading_detective",
            "提高阅读速度": "reading_detective", "说明方法": "reading_detective", "解剖台": "reading_detective",
            "列数字": "reading_detective", "作比较": "reading_detective", "打比方": "reading_detective",
            "举例子": "reading_detective", "中心句": "reading_detective",
            "奇幻探案局": "ai_detective", "奇幻探案": "ai_detective", "探案局": "ai_detective", "探案": "ai_detective",
            "大侦探": "ai_detective", "小侦探": "ai_detective", "侦探推理": "ai_detective", "破案": "ai_detective",
            "20问": "ai_detective", "二十问": "ai_detective", "蜂蜜派": "ai_detective", "彩虹药水": "ai_detective",
            "神秘百宝箱": "ai_detective", "消失的恐龙蛋": "ai_detective", "ai_detective": "ai_detective",
            "造句": "sentence_builder", "句型": "sentence_builder", "语法": "sentence_builder", "标点": "sentence_builder",
            "句号": "sentence_builder", "问号": "sentence_builder", "感叹号": "sentence_builder", "把字句": "sentence_builder",
            "被字句": "sentence_builder", "关联词": "sentence_builder", "病句": "sentence_builder", "修辞": "sentence_builder",
            "扩句": "sentence_builder", "缩句": "sentence_builder", "反问句": "sentence_builder",
            "古诗": "poetry_garden", "诗词": "poetry_garden", "飞花令": "poetry_garden", "成语": "poetry_garden", "寓言": "poetry_garden",
            "小古文": "poetry_garden", "文言文": "poetry_garden", "竹简": "poetry_garden", "断句": "poetry_garden",
            "司马光": "poetry_garden", "守株待兔": "poetry_garden", "精卫填海": "poetry_garden", "自相矛盾": "poetry_garden", "杨氏之子": "poetry_garden",
            "我是小老师": "ai_tutor_bot", "小老师": "ai_tutor_bot", "教机器人": "ai_tutor_bot", "笨笨机器人": "ai_tutor_bot", "迷糊波比": "ai_tutor_bot",
            "故事": "ai_theater", "剧场": "ai_theater", "绘本": "ai_theater", "编故事": "ai_theater",
            "分类": "classify_lab", "小ai": "classify_lab",
            "识字": "hanzi_magic", "汉字": "hanzi_magic", "认字": "hanzi_magic",
            "造字": "hanzi_magic", "拼字": "hanzi_magic", "手电筒": "hanzi_magic", "魔法剧场": "hanzi_magic",
            "自然拼读": "english_phonics_lab", "英语": "english_phonics_lab", "英文": "english_phonics_lab",
            "phonics": "english_phonics_lab", "字母": "english_phonics_lab", "cvc": "english_phonics_lab",
            "magic-e": "english_phonics_lab", "魔法e": "english_phonics_lab", "高频词": "english_phonics_lab",
            "sight words": "english_phonics_lab", "二合字母": "english_phonics_lab",
            "拼音": "pinyin_magic", "声母": "pinyin_magic", "韵母": "pinyin_magic", "声调": "pinyin_magic",
            "拼读": "pinyin_magic", "整体认读": "pinyin_magic", "摘帽子": "pinyin_magic",
            "说话": "speak_quest", "开口": "speak_quest", "口令": "speak_quest", "念字": "speak_quest",
            "生活数学": "life_math_studio", "立体图形": "life_math_studio", "正方体": "life_math_studio",
            "长方体": "life_math_studio", "圆柱": "life_math_studio", "球体": "life_math_studio",
            "钟表": "life_math_studio", "拨钟": "life_math_studio", "看时间": "life_math_studio",
            "人民币": "life_math_studio", "找零": "life_math_studio", "超市": "life_math_studio",
            "直尺": "life_math_studio", "测量": "life_math_studio", "厘米": "life_math_studio",
            "数学游戏": "count_bond", "数学小游戏": "count_bond", "数学": "count_bond",
            "语文游戏": "hanzi_magic", "语文小游戏": "hanzi_magic", "语文": "hanzi_magic",
        }
        alias_tpl = None
        if kw and not template:
            for alias_kw, tpl_name in query_template_aliases.items():
                if alias_kw in kw:
                    alias_tpl = tpl_name
                    break

        allow_sub = is_explicit_subtraction_query(kw)
        candidates: list[tuple[str, Lesson]] = []
        for lp in packs:
            if lp is None:
                continue
            for w in sorted(lp.pack.weeks, key=lambda x: x.week):
                for les in w.lessons:
                    retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
                    if retired:
                        continue
                    if not allow_sub and is_subtraction_or_reverse_bond_lesson(les)[0]:
                        continue
                    candidates.append((lp.pack.pack_id, les))
        sql = "SELECT * FROM dynamic_lessons WHERE owner_id=?"
        params: list[Any] = [owner]
        if pack_id:
            sql += " AND pack_id=?"
            params.append(pack_id)
        for r in conn.execute(sql + " ORDER BY id DESC", params).fetchall():
            pk, les, _ = row_to_dynamic_lesson(r)
            retired, _ = is_retired_lesson_spec(lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html)
            if retired:
                continue
            if not allow_sub and is_subtraction_or_reverse_bond_lesson(les)[0]:
                continue
            candidates.append((pk, les))

        def _match(les: Lesson, use_alias: bool = False) -> bool:
            if kind and les.kind != kind:
                return False
            if template and les.template != template:
                return False
            if kw:
                hay = f"{les.id} {les.title or ''} {les.template or ''} {les.domain or ''} {les.subtitle or ''}".lower()
                if kw in hay:
                    return True
                if use_alias and alias_tpl and les.template == alias_tpl:
                    return True
                return False
            return True

        def _pick_first(seq: list[tuple[str, Lesson]]) -> tuple[str, Lesson] | None:
            if not seq:
                return None
            if prefs and prefs.get("blocked"):
                open_seq = [
                    it for it in seq
                    if not learning_prefs.is_lesson_blocked(it[1], prefs, pack_id=it[0])[0]
                ]
                if open_seq:
                    seq = open_seq
                else:
                    # 全部候选均被家长屏蔽：返回首个匹配，由下游 navigate() 明确抛出 403 category_blocked
                    return seq[0]

            def _nav_rank(pair: tuple[int, tuple[str, Lesson]]) -> tuple[Any, ...]:
                orig_i, (pk, les) = pair
                pref_rank = learning_prefs.preference_priority_rank(les, prefs, pack_id=pk) if prefs else 1
                if records_index is None:
                    return (pref_rank, 0, 0, "", orig_i)
                rec = scoring.resolve_lesson_record(records_index, pk, les.id)
                st = rec["status"]
                st_rank = scoring.LESSON_STATUS_RANK.get(st, 0)
                if st == scoring.LESSON_STATUS_PASSED:
                    return (pref_rank, st_rank, int(rec["best_stars"] or 0), str(rec["last_played_at"] or ""), orig_i)
                return (pref_rank, st_rank, 0, "", orig_i)

            ranked = [it for _, it in sorted(enumerate(seq), key=_nav_rank)]
            return ranked[0] if ranked else None

        if alias_tpl and kw in query_template_aliases:
            alias_exact = [
                (pk, les) for pk, les in candidates
                if (not kind or les.kind == kind) and (not template or les.template == template) and les.template == alias_tpl
            ]
            picked = _pick_first(alias_exact)
            if picked:
                return picked
        direct_hits = [(pk, les) for pk, les in candidates if _match(les, use_alias=False)]
        picked = _pick_first(direct_hits)
        if picked:
            return picked
        if alias_tpl:
            alias_hits = [(pk, les) for pk, les in candidates if _match(les, use_alias=True)]
            picked = _pick_first(alias_hits)
            if picked:
                return picked
        return None

    @app.post("/api/agent/navigate", tags=["agent"])
    def agent_navigate(body: AgentNavigateBody, request: Request, owner: Owner, conn: Db):
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        now_ts = app.state.clock().timestamp()
        req_cid = _validate_optional_client_id(body.client_id)
        target_cid = req_cid or app.state.state_bridge.active_client(pid, now=now_ts)
        cid_source = "request" if req_cid else ("state_bridge" if target_cid else "none")
        if not target_cid:
            hub_cid = app.state.bridge.get_state(pid).get("active_client_id")
            if hub_cid:
                target_cid = hub_cid
                cid_source = "frontend_hub"
        _guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="agent_navigate")
        _guard_agent_stage_switch_parent_private(pid, target_cid, now_ts=now_ts, action="agent_navigate")

        def _attach_delivery_meta(resp_obj: dict[str, Any]) -> dict[str, Any]:
            warns = list(resp_obj.get("warnings") or [])
            warning_code: str | None = None
            hint_msg: str | None = None
            if not target_cid:
                warning_code = "no_active_client"
                if warning_code not in warns:
                    warns.append(warning_code)
                hint_msg = (
                    "当前未检测到在线活跃浏览器标签页（target_client_id=null），后端异步导航事件可能无法投递到前台页面；"
                    "请改用平台 SDK 动作 site_agent_control(kind='action', action='navigate_stage', params={...}) 直达当前页面。"
                )
            les_info = resp_obj.get("lesson") if isinstance(resp_obj.get("lesson"), dict) else {}
            log.info(
                "agent.navigate profile=%s query=%r template=%r lesson_id=%r target_cid=%s cid_source=%s warning=%s",
                pid,
                (body.query or body.q or "")[:40],
                (body.template or "")[:40],
                les_info.get("id") or (body.lesson_id or "")[:48],
                target_cid,
                cid_source,
                warning_code or "ok",
            )
            out_r = {**resp_obj, "warnings": warns, "target_client_id": target_cid, "client_source": cid_source}
            if warning_code:
                out_r["warning"] = warning_code
                out_r["delivery_hint"] = hint_msg
            return out_r
        available_templates = list_templates()["templates"]
        valid_kinds = ("template", "html", "image", "video", "companion")
        req_kind = (body.kind or "").strip() or None
        req_template = (body.template or "").strip() or None
        req_query = (body.query or body.q or "").strip() or None
        req_lesson_id = (body.lesson_id or body.media_id or "").strip() or None
        req_subtitle = (body.subtitle or body.speak or "").strip() or None

        if req_kind and req_kind not in valid_kinds:
            raise HTTPException(
                422,
                detail={
                    "error": "invalid_kind",
                    "message": f"不支持的舞台类型 kind={req_kind!r}，可选: {', '.join(valid_kinds)}",
                    "available_kinds": list(valid_kinds),
                    "available_templates": available_templates,
                    "correction_hint": f"请改传合法 kind（{', '.join(valid_kinds)}），或先调 list_lessons 查目标关卡。",
                },
            )

        # 1. 明确按 lesson_id 导航（找不到直接 404，绝不静默回退 companion/default）
        if req_lesson_id:
            res = navigate(
                Navigate(profile_id=pid, lesson_id=req_lesson_id, pack_id=body.pack_id, scene=body.scene, client_id=target_cid),
                request=request,
                owner=owner,
                conn=conn,
                _nav_source="agent_nav",
            )
            if req_subtitle:
                extra_ids = emit(pid, [{"op": "subtitle.speak", "text": req_subtitle, "mood": "happy"}], target_client_id=target_cid, source="agent_nav")
                res["event_ids"] = [*res["event_ids"], *extra_ids]
            return _attach_delivery_meta({"profile_id": pid, "target_client_id": target_cid, **res})

        # 2. 按 template 或 kind="template" 导航：校验合法模板，未知模板明确返回 422 + 合法模板清单
        if req_template or req_kind == "template":
            if not req_template:
                raise HTTPException(
                    422,
                    detail={
                        "error": "missing_template",
                        "message": f"kind='template' 必须指定 template；可用模板: {', '.join(available_templates)}",
                        "available_templates": available_templates,
                        "correction_hint": "请补充 template 字段（从 available_templates 选取），或改调 list_lessons 获取 lesson_id。",
                    },
                )
            if req_template not in available_templates:
                raise HTTPException(
                    422,
                    detail={
                        "error": "unknown_template",
                        "message": f"未知模板 {req_template!r}；可用模板: {', '.join(available_templates)}",
                        "requested_template": req_template,
                        "available_templates": available_templates,
                        "correction_hint": "请从 available_templates 选取合法模板名，或调用 list_lessons / search_site_apis 查表后重试。",
                    },
                )
            if body.args is not None:
                prefs = learning_prefs.get_profile_preferences(conn, pid)
                tpl_cat = learning_prefs.resolve_template_category(req_template)
                if tpl_cat and learning_prefs.is_category_blocked(tpl_cat, prefs):
                    c_info = load_knowledge_catalog().category_map.get(tpl_cat)
                    raise HTTPException(
                        403,
                        detail=learning_prefs.blocked_navigation_detail(tpl_cat, c_info.name if c_info else tpl_cat),
                    )
                _, now_s = day_now()
                now_ts = app.state.clock().timestamp()
                sess_tpl = star_policy.start_game_session(
                    conn,
                    pid,
                    source_type="builtin",
                    lesson_id="",
                    title=req_template,
                    domain=tpl_cat or "math",
                    template=req_template,
                    play_mode="normal",
                    now=now_s,
                    now_ts=now_ts,
                )
                cmd: dict[str, Any] = {
                    "op": "stage.show",
                    "kind": "template",
                    "template": req_template,
                    "args": body.args,
                    "game_session_id": sess_tpl["session_id"],
                }
                cmds = [cmd]
                if req_subtitle:
                    cmds.append({"op": "subtitle.speak", "text": req_subtitle, "mood": "happy"})
                ids = emit(pid, cmds, target_client_id=target_cid, source="agent_nav")
                app.state.state_bridge.clear_post_clear_choices(pid)
                app.state.state_bridge.record_action(
                    pid,
                    {"action": "navigate", "template": req_template},
                    now=app.state.clock().timestamp(),
                )
                return _attach_delivery_meta({
                    "profile_id": pid,
                    "target_client_id": target_cid,
                    "event_ids": ids,
                    "command": cmd,
                    "lesson": None,
                    "warnings": [],
                })
            prefs = learning_prefs.get_profile_preferences(conn, pid)
            records_index = scoring.lesson_learning_records(conn, pid)
            matched = _find_lesson_for_agent_navigate(
                conn, owner, pack_id=body.pack_id, kind="template", template=req_template, query=req_query, prefs=prefs, records_index=records_index
            )
            if not matched:
                raise HTTPException(
                    404,
                    detail={
                        "error": "lesson_not_found_for_template",
                        "message": f"未找到匹配模板 {req_template!r}（query={req_query or ''}）的课程，请传 args 或改用 list_lessons 查询具体 lesson_id",
                        "available_templates": available_templates,
                        "correction_hint": f"请调用 list_lessons(template={req_template!r}) 查询具体 lesson_id 后再导航。",
                    },
                )
            pk, les = matched
            res = navigate(
                Navigate(profile_id=pid, lesson_id=les.id, pack_id=pk, client_id=target_cid),
                request=request,
                owner=owner,
                conn=conn,
                _nav_source="agent_nav",
            )
            if req_subtitle:
                extra_ids = emit(pid, [{"op": "subtitle.speak", "text": req_subtitle, "mood": "happy"}], target_client_id=target_cid, source="agent_nav")
                res["event_ids"] = [*res["event_ids"], *extra_ids]
            return _attach_delivery_meta({"profile_id": pid, "target_client_id": target_cid, **res})

        # 3. 按 query 或非 companion kind（image / video / html）检索课程并导航，找不到明确 404 不静默回退
        if req_query or (req_kind and req_kind != "companion"):
            prefs = learning_prefs.get_profile_preferences(conn, pid)
            records_index = scoring.lesson_learning_records(conn, pid)
            matched = _find_lesson_for_agent_navigate(
                conn, owner, pack_id=body.pack_id, kind=req_kind, query=req_query, prefs=prefs, records_index=records_index
            )
            if not matched:
                raise HTTPException(
                    404,
                    detail={
                        "error": "lesson_not_found",
                        "message": f"未找到匹配条件的课程（kind={req_kind or ''}, query={req_query or ''}），请先调用 list_lessons 查看可用课程",
                        "available_templates": available_templates,
                        "correction_hint": "当前关键词未匹配课程：请先调用 list_lessons 按学科/模板浏览有效关卡列表后再导航。",
                    },
                )
            pk, les = matched
            res = navigate(
                Navigate(profile_id=pid, lesson_id=les.id, pack_id=pk, client_id=target_cid),
                request=request,
                owner=owner,
                conn=conn,
                _nav_source="agent_nav",
            )
            if req_subtitle:
                extra_ids = emit(pid, [{"op": "subtitle.speak", "text": req_subtitle, "mood": "happy"}], target_client_id=target_cid, source="agent_nav")
                res["event_ids"] = [*res["event_ids"], *extra_ids]
            return _attach_delivery_meta({"profile_id": pid, "target_client_id": target_cid, **res})

        # 4. 明确回到伙伴态（kind="companion" / 指定 scene / 全空）
        res = navigate(
            Navigate(profile_id=pid, lesson_id=None, pack_id=body.pack_id, scene=body.scene, client_id=target_cid),
            request=request,
            owner=owner,
            conn=conn,
            _nav_source="agent_nav",
        )
        if req_subtitle:
            extra_ids = emit(pid, [{"op": "subtitle.speak", "text": req_subtitle, "mood": "happy"}], target_client_id=target_cid, source="agent_nav")
            res["event_ids"] = [*res["event_ids"], *extra_ids]
        return {"profile_id": pid, "target_client_id": target_cid, **res}

    @app.post("/api/agent/command", tags=["agent"])
    def agent_command(body: AgentCommandBody, owner: Owner, conn: Db):
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        raw_list = body.commands if body.commands is not None else ([body.command] if body.command is not None else [])
        if not raw_list or len(raw_list) > 10:
            raise HTTPException(
                422,
                detail={
                    "error": "invalid_command_count",
                    "message": "需要提供 1~10 条合法指令",
                    "correction_hint": "请在 commands 传入 1~10 条对象（支持 op: stage.show / stage.act / subtitle.speak）；记不清参数可调 search_site_apis 查询 stage_command。",
                },
            )
        validated: list[dict[str, Any]] = []
        for raw in raw_list:
            try:
                cmd = parse_command(raw, settings.max_html_bytes)
                if cmd.get("op") == "stage.show" and cmd.get("kind") == "html":
                    validate_sandbox_html(cmd["html"], max_html_bytes=settings.max_html_bytes)
                validated.append(cmd)
            except (ValidationError, ValueError) as e:
                raise HTTPException(
                    422,
                    detail={
                        "error": "invalid_command",
                        "message": f"指令不合法: {str(e)[:300]}",
                        "correction_hint": "请核对指令 op（stage.show / stage.act / subtitle.speak）与必填字段；记不清参数可调 search_site_apis 查询 stage_command。",
                    },
                )
        now_ts = app.state.clock().timestamp()
        req_cid = _validate_optional_client_id(body.target_client_id)
        target_cid = req_cid or app.state.state_bridge.active_client(pid, now=now_ts)
        if any(cmd.get("op") in ("stage.show", "stage.interact") for cmd in validated):
            _guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="agent_command")
        _, now_s = day_now()
        for cmd in validated:
            if cmd.get("op") == "stage.show" and cmd.get("kind") == "html":
                star_policy.start_game_session(
                    conn,
                    pid,
                    source_type="ai_custom_game",
                    lesson_id=cmd.get("lesson_id") or "",
                    title=cmd.get("lesson_title") or cmd.get("caption") or "AI 现场小游戏",
                    domain=cmd.get("domain") or "math",
                    template="html",
                    now=now_s,
                    now_ts=now_ts,
                )
        ids = [app.state.hub.publish(pid, cmd, target_client_id=target_cid, source="agent_cmd")["id"] for cmd in validated]
        app.state.state_bridge.record_trigger(
            pid,
            signal="agent.command",
            provider="site_agent",
            client_id=target_cid,
            payload_bytes=serialized_size(validated),
            command_ops=[c["op"] for c in validated],
            outcome="ok",
            now=now_ts,
        )
        return {"profile_id": pid, "target_client_id": target_cid, "ack": True, "event_ids": ids, "commands": validated}

    @app.post("/api/agent/stage/demo-mode", tags=["agent"])
    def agent_set_demo_mode(body: star_policy.DemoModeBody, owner: Owner, conn: Db):
        """开启当前局「AI 演示/代玩模式」（单向锁定 play_mode=demo，自动关闭本局加星并广播角落角标）。"""
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        _, now_s = day_now()
        now_ts = app.state.clock().timestamp()
        res = star_policy.set_session_demo_mode(
            conn, pid, enabled=body.enabled, session_id=body.session_id, now=now_s, now_ts=now_ts
        )
        sess = res.get("session")
        event_ids: list[int] = []
        if body.enabled:
            cmd = {
                "op": "stage.demo_mode",
                "enabled": True,
                "tainted_by_ai": True,
                "taint_reason": "ai_demo",
                "play_mode": "demo",
                "session_id": sess["session_id"] if sess else None,
                "label": "波波示范中 · 本局不计星",
            }
            event_ids = emit(pid, [cmd])
        return {"profile_id": pid, "event_ids": event_ids, **res}

    @app.get("/api/agent/stars/quota", tags=["agent"])
    def agent_star_quota(
        owner: Owner,
        conn: Db,
        profile_id: int | None = Query(default=None),
        domain: str | None = Query(default=None),
        skill_tag: str | None = Query(default=None),
        difficulty_tier: str | None = Query(default=None),
    ):
        """查询今日星星总池与 AI 子上限剩余额度、冷却状态及指定知识点重复衰减预览。"""
        row = resolve_agent_profile(conn, owner, profile_id)
        today, now_s = day_now()
        return star_policy.get_quota(
            conn,
            row,
            day=today,
            now=now_s,
            now_ts=app.state.clock().timestamp(),
            domain=domain,
            skill_tag=skill_tag,
            difficulty_tier=difficulty_tier,
        )

    @app.post("/api/agent/stars/award", tags=["agent"])
    def agent_award_stars(body: star_policy.AwardStarsBody, owner: Owner, conn: Db):
        """自定义/AI 生成游戏或语音突破显式发星（必须显式传 reward_stars 1~3 且逐字匹配自定义游戏专属 ack，否则 HTTP 400）。"""
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        today, now_s = day_now()
        res = star_policy.award_ai_stars(
            conn,
            row,
            body,
            outfits=app.state.courses.outfits(),
            day=today,
            now=now_s,
            now_ts=app.state.clock().timestamp(),
        )
        sync_cmd = res.pop("sync_command", None)
        event_ids = emit(pid, [sync_cmd]) if sync_cmd else []
        return {"profile_id": pid, "event_ids": event_ids, **res}

    @app.post("/api/agent/stars/keep-score", tags=["agent"])
    def agent_keep_score_after_js_inject(body: star_policy.KeepScoreAfterJsInjectBody, owner: Owner, conn: Db):
        """JS 注入默认清 0 后显式保留积分（必须显式传 keep_score=1..3 + reason + 逐字匹配 JS 注入专属 ack；显式 demo 局 409 拒绝）。"""
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        today, now_s = day_now()
        res = star_policy.keep_score_after_js_inject(
            conn,
            row,
            body,
            outfits=app.state.courses.outfits(),
            day=today,
            now=now_s,
            now_ts=app.state.clock().timestamp(),
        )
        sync_cmd = res.pop("sync_command", None)
        event_ids = emit(pid, [sync_cmd]) if sync_cmd else []
        return {"profile_id": pid, "event_ids": event_ids, **res}

    @app.get("/api/agent/learning-memory", tags=["agent"])
    def agent_get_learning_memory(
        owner: Owner,
        conn: Db,
        profile_id: int | None = Query(default=None),
        section: str = Query(default="summary"),
        domain: str | None = Query(default=None),
    ):
        """按需读取孩子细颗粒度学习程度记忆档案（section=summary|full 或按 domain=math|literacy|pinyin|coding|english|science 查询）。"""
        row = resolve_agent_profile(conn, owner, profile_id)
        _, now_s = day_now()
        try:
            return learning_memory.get_learning_memory(
                conn,
                row,
                settings.resolved_learning_memory_dir(),
                now=now_s,
                section="full" if section == "full" else "summary",
                domain=domain,
            )
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/agent/learning-memory/patch", tags=["agent"])
    def agent_patch_learning_memory(body: learning_memory.LearningMemoryPatchRequest, owner: Owner, conn: Db):
        """结构化增量更新孩子学习程度记忆档案（单次 ≤5 条、禁删已掌握、演示局禁晋级已熟练、写前自动快照）。"""
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        today, now_s = day_now()
        sess = star_policy.get_active_session(conn, pid, body.game_session_id)
        is_demo = bool(sess is not None and (sess["play_mode"] == "demo" or sess["taint_reason"] == "ai_demo"))
        try:
            return learning_memory.patch_learning_memory(
                conn,
                row,
                settings.resolved_learning_memory_dir(),
                body.ops,
                actor="agent",
                summary=body.summary or "波波记录学习进展",
                day=today,
                now=now_s,
                is_demo_session=is_demo,
            )
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/agent/remix", tags=["agent"])
    def agent_remix(body: RemixBody, owner: Owner, conn: Db):
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        now_ts = app.state.clock().timestamp()
        req_cid = _validate_optional_client_id(body.client_id)
        target_cid = req_cid or app.state.state_bridge.active_client(pid, now=now_ts)
        _guard_agent_stage_switch_voice_on(pid, target_cid, now_ts=now_ts, action="agent_remix")
        return {"profile_id": pid, **bridge_remix(pid, body, owner=owner, conn=conn)}

    @app.post("/api/agent/screenshot", tags=["agent"])
    def agent_screenshot(body: BridgeScreenshotRequestBody, owner: Owner, conn: Db):
        if body.action == "latest":
            return agent_get_screenshot(owner=owner, conn=conn, profile_id=body.profile_id, request_id=body.request_id)
        row = resolve_agent_profile(conn, owner, body.profile_id)
        res = bridge_screenshot_request(row["id"], body, owner=owner, conn=conn)
        return {"profile_id": row["id"], **res}

    @app.get("/api/agent/screenshot", tags=["agent"])
    def agent_get_screenshot(
        owner: Owner,
        conn: Db,
        profile_id: int | None = Query(default=None),
        request_id: str | None = Query(default=None),
    ):
        """免路径参数读取最新按需单张脱敏截图（优先查 StateBridge，回退 FrontendBridgeHub）。"""
        row = resolve_agent_profile(conn, owner, profile_id)
        pid = row["id"]
        rec = app.state.state_bridge.latest_screenshot(pid)
        if rec is not None and (not request_id or rec.request_id == request_id):
            return {"profile_id": pid, **rec.meta(), "data_url": rec.data_url}
        item = app.state.bridge.get_screenshot(pid, request_id)
        if item is None:
            raise HTTPException(404, "暂无对应截图")
        return {"profile_id": pid, **item}

    def _resolve_eval_target(
        pid: int,
        requested_client_id: str | None,
        now_ts: float,
    ) -> dict[str, Any]:
        """融合 FrontendBridgeHub + StateBridge + StageHub SSE 订阅数，校验目标 tab 存活并支持失活自动回退或快速失败（#987 + #989）。"""
        # FrontendBridgeHub 内部记录基于 wall-clock time.time()，StateBridge 基于 app.state.clock()；
        # 各自按对应时钟计算相对年龄 last_seen_ms 后合并，确保测试冻结时钟与生产真实时钟下均精确一致。
        fb = app.state.bridge.get_client_liveness(pid, requested_client_id, now=time.time())
        sb = app.state.state_bridge.client_liveness(pid, requested_client_id, now=now_ts)
        sse_subs = int(app.state.hub.state(pid).get("subscribers") or 0)

        merged: dict[str, dict[str, Any]] = {}
        for src in (fb["clients"], sb["clients"]):
            for c in src:
                cid = c["client_id"]
                prev = merged.get(cid)
                if prev is None or c["last_seen_ms"] < prev["last_seen_ms"]:
                    merged[cid] = dict(c)
                elif prev is not None:
                    prev["call_active"] = bool(prev["call_active"] or c["call_active"])
                    prev["alive"] = bool(prev["alive"] or c["alive"])
                    if c["visibility"] == "visible":
                        prev["visibility"] = "visible"

        alive_candidates = sorted(
            [c for c in merged.values() if c["alive"]],
            key=lambda c: (
                1 if c["last_seen_ms"] <= 90_000 else 0,
                1 if c["call_active"] else 0,
                1 if c["visibility"] == "visible" else 0,
                -c["last_seen_ms"],
            ),
            reverse=True,
        )
        stale_candidates = sorted(
            [c for c in merged.values() if not c["alive"]],
            key=lambda c: c["last_seen_ms"],
        )
        best_alive = alive_candidates[0] if alive_candidates else None
        best_stale = stale_candidates[0] if stale_candidates else None

        if requested_client_id:
            req_rec = merged.get(requested_client_id)
            if req_rec and req_rec["alive"]:
                return {
                    "target_client_id": requested_client_id,
                    "requested_client_id": requested_client_id,
                    "client_alive": True,
                    "last_seen_ms": req_rec["last_seen_ms"],
                    "sse_subscribers": sse_subs,
                    "fallback_used": False,
                    "failure_reason": None,
                }
            if best_alive:
                return {
                    "target_client_id": best_alive["client_id"],
                    "requested_client_id": requested_client_id,
                    "client_alive": True,
                    "last_seen_ms": best_alive["last_seen_ms"],
                    "sse_subscribers": sse_subs,
                    "fallback_used": True,
                    "failure_reason": None,
                }
            if sse_subs > 0:
                return {
                    "target_client_id": None,
                    "requested_client_id": requested_client_id,
                    "client_alive": True,
                    "last_seen_ms": req_rec["last_seen_ms"] if req_rec else None,
                    "sse_subscribers": sse_subs,
                    "fallback_used": True,
                    "failure_reason": None,
                }
            return {
                "target_client_id": requested_client_id,
                "requested_client_id": requested_client_id,
                "client_alive": False,
                "last_seen_ms": req_rec["last_seen_ms"] if req_rec else None,
                "sse_subscribers": sse_subs,
                "fallback_used": False,
                "failure_reason": "target_client_stale" if req_rec else "target_client_offline",
            }

        if best_alive:
            return {
                "target_client_id": best_alive["client_id"],
                "requested_client_id": None,
                "client_alive": True,
                "last_seen_ms": best_alive["last_seen_ms"],
                "sse_subscribers": sse_subs,
                "fallback_used": False,
                "failure_reason": None,
            }
        if sse_subs > 0:
            return {
                "target_client_id": None,
                "requested_client_id": None,
                "client_alive": True,
                "last_seen_ms": best_stale["last_seen_ms"] if best_stale else None,
                "sse_subscribers": sse_subs,
                "fallback_used": False,
                "failure_reason": None,
            }
        return {
            "target_client_id": best_stale["client_id"] if best_stale else None,
            "requested_client_id": None,
            "client_alive": False,
            "last_seen_ms": best_stale["last_seen_ms"] if best_stale else None,
            "sse_subscribers": sse_subs,
            "fallback_used": False,
            "failure_reason": "target_client_stale" if best_stale else "no_active_client",
        }

    def _dispatch_stage_eval(
        conn: sqlite3.Connection,
        pid: int,
        code: str,
        client_id: str | None = None,
        *,
        readonly: bool | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None, dict[str, Any], eval_safety.EvalSafetyVerdict]:
        """向 sandbox='allow-scripts' 舞台 iframe 派发 stage.eval（融合 #987 只读零污染校验与 #989 活跃 tab 路由/快退）：
        - 严格只读查询（通过 eval_safety.classify_eval_code）：绝不触发 tainted_by_ai、不广播污点角标；
        - 声明 readonly=True 但含写操作：HTTP 422 拒绝（防绕过安全阀）；
        - 无活跃端：0ms 快速失败，绝不拖垮实时语音；
        - 真正写操作/改画：触发默认清零安全阀，并广播儿童友好温和角标「波波魔法改题中 · 自由玩耍模式」。
        """
        try:
            verdict = eval_safety.classify_eval_code(code, requested_readonly=readonly)
        except eval_safety.ReadonlyViolationError as e:
            raise HTTPException(
                422,
                detail={
                    "error": "readonly_violation",
                    "message": str(e),
                    "matched_rule": e.matched_rule,
                    "matched_token": e.matched_token,
                    "reasons": list(e.reasons),
                    "matches": [m.to_dict() for m in e.matches[:5]],
                    "correction_hint": "请根据 matched_rule / matched_token 修正只读探查代码（避免赋值、跳转、存储写入或 DOM/事件写方法）；如需只读查看舞台按钮请直接调 get_stage_state；如需替孩子点按钮请调 click_stage_action；如需真正改画请去掉 readonly=true。",
                },
            )
        except ValueError as e:
            raise HTTPException(
                422,
                detail={
                    "error": "readonly_violation",
                    "message": str(e),
                    "matched_rule": None,
                    "matched_token": None,
                    "reasons": [],
                    "matches": [],
                    "correction_hint": "如需只读查看舞台按钮请直接调 get_stage_state；如需替孩子点按钮请调 click_stage_action；如需真正改画请去掉 readonly=true。",
                },
            )
        _, now_s = day_now()
        now_ts = app.state.clock().timestamp()
        sess: dict[str, Any] | None
        if verdict.is_readonly:
            raw_sess = star_policy.get_active_session(conn, pid)
            sess = star_policy._session_dict(raw_sess) if raw_sess is not None else None
        else:
            sess = star_policy.mark_session_taint(
                conn,
                pid,
                taint_reason="sandbox_js_injected",
                detail="stage.eval:pure_style" if verdict.is_pure_style else "stage.eval",
                now=now_s,
                now_ts=now_ts,
            )
            if verdict.is_pure_style and sess is not None and sess.get("play_mode") != "demo":
                armed_sess, _ = star_policy.arm_auto_pure_style_keep_score(
                    conn, pid, sess["session_id"], now=now_s, detail="stage_eval_pure_style"
                )
                if armed_sess:
                    sess = armed_sess
        req_id = app.state.bridge.new_request_id("eval")
        routing = _resolve_eval_target(pid, client_id, now_ts)
        target = routing["target_client_id"]
        if not routing["client_alive"]:
            reason = routing["failure_reason"] or "no_active_client"
            rec = app.state.bridge.register_eval(
                pid,
                req_id,
                len(code),
                target,
                status="failed",
                ok=False,
                error=f"fast_fail:{reason}",
                completed_at=now_ts,
            )
            rec["readonly"] = verdict.is_readonly
            log.warning(
                "frontend.eval.fast_fail profile=%s req=%s target=%s requested=%s reason=%s last_seen_ms=%s sse_subs=%s readonly=%s",
                pid,
                req_id,
                target,
                client_id,
                reason,
                routing["last_seen_ms"],
                routing["sse_subscribers"],
                verdict.is_readonly,
            )
            return rec, None, sess, routing, verdict
        is_auto_kept_for_eval = bool(
            not verdict.is_readonly
            and sess is not None
            and sess.get("auto_pure_style_keep_score")
            and sess.get("play_mode") != "demo"
        )
        cmd: dict[str, Any] = {
            "op": "stage.eval",
            "request_id": req_id,
            "code": code,
            "readonly": verdict.is_readonly,
            "keep_score_armed": is_auto_kept_for_eval,
            "auto_pure_style": is_auto_kept_for_eval,
        }
        if target:
            cmd["target_client_id"] = target
        ev = app.state.hub.publish(pid, parse_command(cmd, settings.max_html_bytes), target_client_id=target)
        if not verdict.is_readonly and sess is not None:
            is_auto_kept = is_auto_kept_for_eval
            emit(
                pid,
                [{
                    "op": "stage.demo_mode",
                    "enabled": not is_auto_kept,
                    "tainted_by_ai": True,
                    "taint_reason": sess["taint_reason"],
                    "play_mode": sess["play_mode"],
                    "keep_score_armed": is_auto_kept,
                    "auto_pure_style": is_auto_kept,
                    "session_id": sess["session_id"],
                    "label": (
                        "波波调好画面啦 · 独立通关正常赢星星"
                        if is_auto_kept
                        else "波波魔法改题中 · 这局先不计星星（只调画面可让波波留住星星）"
                    ),
                }],
                target_client_id=target,
            )
        rec = app.state.bridge.register_eval(pid, req_id, len(code), target)
        rec["readonly"] = verdict.is_readonly
        log.info(
            "frontend.eval.request profile=%s req=%s code_len=%s target=%s fallback=%s last_seen_ms=%s sse_subs=%s readonly=%s tainted=%s",
            pid,
            req_id,
            len(code),
            target,
            routing["fallback_used"],
            routing["last_seen_ms"],
            routing["sse_subscribers"],
            verdict.is_readonly,
            not verdict.is_readonly,
        )
        return rec, ev, sess, routing, verdict

    async def _await_eval_result(pid: int, req_id: str, wait_ms: int) -> dict[str, Any] | None:
        cur = app.state.bridge.get_eval_result(pid, req_id)
        if wait_ms <= 0 or (cur is not None and cur.get("status") in ("done", "failed")):
            return cur
        loop = asyncio.get_running_loop()
        waiter = app.state.bridge.subscribe_eval_waiter(pid, req_id, loop)
        try:
            await asyncio.wait_for(waiter.wait(), timeout=min(int(wait_ms), 5000) / 1000.0)
        except asyncio.TimeoutError:
            pass
        finally:
            app.state.bridge.unsubscribe_eval_waiter(pid, req_id, waiter)
        return app.state.bridge.get_eval_result(pid, req_id)

    async def _await_interact_result(pid: int, req_id: str, wait_ms: int) -> dict[str, Any] | None:
        cur = app.state.bridge.get_interact_result(pid, req_id)
        if wait_ms <= 0 or (cur is not None and cur.get("status") in ("done", "failed")):
            return cur
        loop = asyncio.get_running_loop()
        waiter = app.state.bridge.subscribe_interact_waiter(pid, req_id, loop)
        try:
            await asyncio.wait_for(waiter.wait(), timeout=min(int(wait_ms), 15000) / 1000.0)
        except asyncio.TimeoutError:
            pass
        finally:
            app.state.bridge.unsubscribe_interact_waiter(pid, req_id, waiter)
        return app.state.bridge.get_interact_result(pid, req_id)

    def _normalize_interact_actions(raw_actions: list[dict[str, Any] | str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx_item, item in enumerate(raw_actions):
            if isinstance(item, str):
                tok = item.strip()
                if not tok:
                    raise HTTPException(
                        422,
                        detail={
                            "error": "invalid_interact_action",
                            "message": f"actions[{idx_item}] 不能为空字符串",
                        },
                    )
                out.append({"action_id": tok[:120], "label": tok[:120]})
                continue
            if not isinstance(item, dict):
                raise HTTPException(
                    422,
                    detail={"error": "invalid_interact_action", "message": f"actions[{idx_item}] 必须为对象或字符串"},
                )
            aid = (str(item.get("action_id") or "")).strip()[:120] or None
            lbl = (str(item.get("label") or "")).strip()[:120] or None
            qry = (str(item.get("query") or "")).strip()[:120] or None
            raw_idx = item.get("index")
            idx_val: int | None = None
            if raw_idx is not None:
                try:
                    idx_val = int(raw_idx)
                except (TypeError, ValueError) as exc:
                    raise HTTPException(
                        422,
                        detail={"error": "invalid_interact_action", "message": f"actions[{idx_item}].index 必须为 1~50 整数"},
                    ) from exc
                if idx_val < 1 or idx_val > 50:
                    raise HTTPException(
                        422,
                        detail={"error": "invalid_interact_action", "message": f"actions[{idx_item}].index 须在 1~50 之间"},
                    )
            if not (aid or lbl or qry or idx_val is not None):
                raise HTTPException(
                    422,
                    detail={
                        "error": "missing_interact_target",
                        "message": f"actions[{idx_item}] 至少需要提供 action_id、label、query 或 index 之一",
                    },
                )
            step: dict[str, Any] = {}
            if aid:
                step["action_id"] = aid
            if lbl:
                step["label"] = lbl
            if qry:
                step["query"] = qry
            if idx_val is not None:
                step["index"] = idx_val
            if item.get("value") is not None:
                step["value"] = str(item.get("value"))[:120]
            raw_rep = item.get("repeat")
            rep_n = 1
            if raw_rep is not None:
                try:
                    rep_n = max(1, min(40, int(raw_rep)))
                except (TypeError, ValueError):
                    rep_n = 1
            for _ in range(rep_n):
                if len(out) >= 45:
                    break
                out.append(dict(step))
        return out

    def _compact_stage_context(ctx: dict[str, Any] | None, max_chars: int = 140) -> str:
        if not isinstance(ctx, dict) or not ctx:
            return ""
        parts: list[str] = []
        for k in ("prompt", "question", "maze", "level", "dir", "sample_name", "title", "phase", "round", "hint"):
            v = ctx.get(k)
            if v is not None and str(v).strip():
                s = " ".join(str(v).split())
                if s and s not in parts:
                    parts.append(s)
        joined = " | ".join(parts)
        return joined[:max_chars]

    def _compact_interact_response(full_resp: dict[str, Any], *, max_bytes: int = 880) -> dict[str, Any]:
        """将 click_stage_action 回包裁剪至严格 < 900 字节 UTF-8，避免触发平台 MCP >1KB 落盘。"""
        def _size(obj: dict[str, Any]) -> int:
            return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

        raw_next = full_resp.get("next_actions") if isinstance(full_resp.get("next_actions"), list) else []
        enabled_next = [a for a in raw_next if isinstance(a, dict) and not a.get("disabled")]
        stage_first = sorted(enabled_next, key=lambda a: (0 if a.get("scope") != "shell" else 1))
        compact_next = [
            {
                "id": str(a.get("action_id") or "")[:40],
                "l": str(a.get("label") or "")[:18],
            }
            for a in stage_first[:16]
            if a.get("action_id") or a.get("label")
        ]
        raw_steps = full_resp.get("steps") if isinstance(full_resp.get("steps"), list) else []
        compact_steps = [
            {
                "i": int(s.get("step", idx + 1)),
                "ok": bool(s.get("ok") and s.get("matched", True)),
                **({"l": str(s.get("clicked_label") or "")[:14]} if s.get("clicked_label") else {}),
                **({"e": str(s.get("error") or "")[:24]} if s.get("error") else {}),
            }
            for idx, s in enumerate(raw_steps[:20])
            if isinstance(s, dict)
        ]

        out: dict[str, Any] = {
            "ok": bool(full_resp.get("ok")),
            "ack": bool(full_resp.get("ack")),
            "matched": bool(full_resp.get("matched")),
            "tainted": bool(full_resp.get("tainted_by_ai")),
        }
        if compact_steps:
            out["steps"] = compact_steps
            out["done"] = int(full_resp.get("completed_steps") or sum(1 for s in compact_steps if s["ok"]))
            out["total"] = int(full_resp.get("total_steps") or len(compact_steps))
        elif full_resp.get("clicked_label"):
            out["clicked"] = str(full_resp.get("clicked_label"))[:28]
        if full_resp.get("cleared"):
            out["cleared"] = True
        if full_resp.get("timed_out"):
            out["timed_out"] = True
        if full_resp.get("ambiguous"):
            out["amb"] = True
            cands = full_resp.get("candidates") if isinstance(full_resp.get("candidates"), list) else []
            out["cand"] = [
                {"id": str(c.get("action_id") or "")[:32], "l": str(c.get("label") or "")[:16]}
                for c in cands[:4]
                if isinstance(c, dict)
            ]
        if full_resp.get("stopped_reason"):
            out["stop"] = str(full_resp["stopped_reason"])[:32]
        if full_resp.get("error"):
            out["err"] = str(full_resp["error"])[:60]
        ctx_str = _compact_stage_context(full_resp.get("stage_context"), 96)
        if ctx_str:
            out["ctx"] = ctx_str
        if compact_next:
            out["next"] = compact_next
            if len(stage_first) > len(compact_next):
                out["more"] = len(stage_first) - len(compact_next)

        # 渐进裁剪确保 UTF-8 JSON 严格 <= max_bytes (< 900B)
        if _size(out) > max_bytes and "ctx" in out:
            out["ctx"] = out["ctx"][:48]
        if _size(out) > max_bytes and "ctx" in out:
            out["ctx"] = out["ctx"][:24]
        if _size(out) > max_bytes and "next" in out:
            omitted = int(out.get("more") or 0)
            while out["next"] and _size(out) > max_bytes:
                out["next"].pop()
                omitted += 1
            if omitted:
                out["more"] = omitted
            if not out["next"]:
                out.pop("next", None)
        if _size(out) > max_bytes and "ctx" in out:
            out.pop("ctx", None)
        if _size(out) > max_bytes and "steps" in out:
            out["steps"] = f"{out.get('done', 0)}/{out.get('total', len(compact_steps))}"
        if _size(out) > max_bytes and "cand" in out:
            out["cand"] = out["cand"][:2]
        if _size(out) > max_bytes and "err" in out:
            out["err"] = out["err"][:28]
        return out

    @app.post("/api/agent/stage/interact", tags=["agent"], deprecated=True)
    async def agent_stage_interact(body: AgentStageInteractBody, owner: Owner, conn: Db):
        """纯语音游玩一等公民语义点击接口（目标 #987 / #1083）：支持单步与 actions[] 批量顺序点击及 compact=true <900B 极简回包，绝不污染计分（tainted_by_ai=false）。"""
        t0 = time.monotonic()
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        action_id = (body.action_id or "").strip() or None
        label = (body.label or "").strip() or None
        query = (body.query or "").strip() or None
        norm_actions = _normalize_interact_actions(body.actions) if body.actions else None
        if not norm_actions and not (action_id or label or query or body.index is not None):
            raise HTTPException(
                422,
                detail={
                    "error": "missing_interact_target",
                    "message": "至少需要提供 actions[]，或提供 action_id、label、query、index 之一来指定要点击的按钮",
                    "correction_hint": "先调 get_stage_state 读取 interactive_actions，再传 action_id/label，或多步直接传 actions=[...] + compact=true。",
                },
            )
        now_ts = app.state.clock().timestamp()
        req_cid = _validate_optional_client_id(body.client_id)
        req_id = app.state.bridge.new_request_id("act")
        routing = _resolve_eval_target(pid, req_cid, now_ts)
        target = routing["target_client_id"]
        _guard_agent_stage_switch_voice_on(pid, target, now_ts=now_ts, action="agent_stage_interact")
        cmd: dict[str, Any] = {
            "op": "stage.interact",
            "request_id": req_id,
            **({"action_id": action_id} if action_id else {}),
            **({"label": label} if label else {}),
            **({"query": query} if query else {}),
            **({"index": body.index} if body.index is not None else {}),
            **({"value": str(body.value)[:120]} if body.value is not None else {}),
            **({"repeat": body.repeat} if body.repeat > 1 and not norm_actions else {}),
            **({"actions": norm_actions, "step_delay_ms": body.step_delay_ms, "stop_on_error": body.stop_on_error, "stop_on_clear": body.stop_on_clear} if norm_actions else {}),
            **({"target_client_id": target} if target else {}),
        }
        ev = app.state.hub.publish(pid, parse_command(cmd, settings.max_html_bytes), target_client_id=target, source="agent_interact")
        rec = app.state.bridge.register_interact(
            pid,
            req_id,
            action_id=action_id,
            label=label,
            query=query,
            index=body.index,
            actions=norm_actions,
            target_client_id=target,
        )
        log.info(
            "stage.interact.request profile=%s req=%s steps=%s compact=%s action_id=%s label=%s query=%s index=%s target=%s client_alive=%s fallback=%s",
            pid,
            req_id,
            len(norm_actions) if norm_actions else 1,
            body.compact,
            action_id,
            label,
            query,
            body.index,
            target,
            routing["client_alive"],
            routing["fallback_used"],
        )
        eff_wait_ms = body.wait_ms
        if norm_actions and len(norm_actions) > 1 and body.wait_ms > 0:
            eff_wait_ms = min(15000, max(body.wait_ms, len(norm_actions) * 1800))
        if routing["client_alive"] and eff_wait_ms > 0:
            final_rec = await _await_interact_result(pid, req_id, eff_wait_ms) or rec
        else:
            final_rec = rec
        elapsed_ms = max(0, int(round((time.monotonic() - t0) * 1000)))
        done = final_rec.get("status") == "done"
        ack = bool(done and final_rec.get("ok") is True and final_rec.get("matched") is True)
        raw_sess = star_policy.get_active_session(conn, pid)
        sess = star_policy._session_dict(raw_sess) if raw_sess is not None else None
        full_resp = {
            **final_rec,
            "profile_id": pid,
            "event_id": ev["id"] if ev else None,
            "ack": ack,
            "timed_out": bool(routing["client_alive"] and not done and eff_wait_ms > 0),
            "client_alive": routing["client_alive"],
            "fallback_used": routing["fallback_used"],
            "elapsed_ms": elapsed_ms,
            "tainted_by_ai": bool(sess["tainted_by_ai"]) if sess else False,
            "game_session": sess,
        }
        if body.compact:
            return _compact_interact_response(full_resp, max_bytes=880)
        return full_resp

    @app.get("/api/agent/stage/interact", tags=["agent"], deprecated=True)
    def agent_get_stage_interact(
        owner: Owner,
        conn: Db,
        request_id: str = Query(min_length=1, max_length=64),
        profile_id: int | None = Query(default=None),
    ):
        """按 request_id 补查语音点击交互结果。"""
        row = resolve_agent_profile(conn, owner, profile_id)
        pid = row["id"]
        rec = app.state.bridge.get_interact_result(pid, request_id)
        if rec is None:
            raise HTTPException(404, "交互记录不存在")
        ack = bool(rec.get("status") == "done" and rec.get("ok") is True and rec.get("matched") is True)
        return {**rec, "profile_id": pid, "ack": ack}

    @app.post("/api/agent/frontend/eval", tags=["agent"], deprecated=True)
    async def agent_frontend_eval(body: AgentFrontendEvalBody, owner: Owner, conn: Db):
        """[Deprecated · 兼容保留] 后端队列式沙箱 JS 执行接口；自动区分只读探查（绝不污染计分）与写操作改画（温和角标+默认清零安全阀）。站点助手请优先用 get_stage_state / click_stage_action / site_agent_control(action='stage_eval')。"""
        t0 = time.monotonic()
        row = resolve_agent_profile(conn, owner, body.profile_id)
        pid = row["id"]
        rec, ev, sess, routing, verdict = _dispatch_stage_eval(
            conn,
            pid,
            body.code,
            body.client_id,
            readonly=body.readonly,
        )
        if routing["client_alive"]:
            final_rec = await _await_eval_result(pid, rec["request_id"], body.wait_ms) or rec
        else:
            final_rec = rec
        elapsed_ms = max(0, int(round((time.monotonic() - t0) * 1000)))
        status = final_rec.get("status")
        done = status == "done"
        ack = bool(done and final_rec.get("ok") is True)
        timed_out = bool(routing["client_alive"] and not done and status != "failed" and body.wait_ms > 0)
        failure_reason = routing["failure_reason"]
        if not failure_reason:
            if timed_out:
                failure_reason = "eval_timeout"
            elif done and final_rec.get("ok") is False:
                err_txt = str(final_rec.get("error") or "")
                failure_reason = "sandbox_unavailable" if "沙箱" in err_txt else "eval_error"
        if timed_out:
            log.warning(
                "frontend.eval.timeout profile=%s req=%s target=%s elapsed_ms=%s wait_ms=%s last_seen_ms=%s sse_subs=%s fallback=%s",
                pid,
                rec["request_id"],
                routing["target_client_id"],
                elapsed_ms,
                body.wait_ms,
                routing["last_seen_ms"],
                routing["sse_subscribers"],
                routing["fallback_used"],
            )
        raw_latest = star_policy.get_active_session(conn, pid)
        latest_sess = star_policy._session_dict(raw_latest) if raw_latest is not None else sess
        hint_fields = star_policy.build_js_inject_keep_score_hint(latest_sess)
        out: dict[str, Any] = {
            **final_rec,
            "profile_id": pid,
            "event_id": ev["id"] if ev else None,
            "ack": ack,
            "readonly": verdict.is_readonly,
            "pure_style": verdict.is_pure_style,
            "timed_out": timed_out,
            "client_alive": routing["client_alive"],
            "last_seen_ms": routing["last_seen_ms"],
            "sse_subscribers": routing["sse_subscribers"],
            "fallback_used": routing["fallback_used"],
            "failure_reason": failure_reason,
            "elapsed_ms": elapsed_ms,
            "deprecated": True,
            "recommended_channel": "site_agent_control(kind='action', action='stage_eval')",
            "game_session": latest_sess,
            **hint_fields,
        }
        if routing["fallback_used"] and routing["requested_client_id"]:
            out["requested_client_id"] = routing["requested_client_id"]
        return out

    @app.get("/api/agent/frontend/eval", tags=["agent"], deprecated=True)
    def agent_get_frontend_eval(
        owner: Owner,
        conn: Db,
        request_id: str = Query(min_length=1, max_length=64),
        profile_id: int | None = Query(default=None),
    ):
        """[Deprecated · 兼容保留] 免路径参数查询沙箱 JS 注入执行结果与 ack 状态。"""
        row = resolve_agent_profile(conn, owner, profile_id)
        pid = row["id"]
        rec = app.state.bridge.get_eval_result(pid, request_id)
        if rec is None:
            raise HTTPException(404, "执行记录不存在")
        ack = bool(rec.get("status") == "done" and rec.get("ok") is True)
        return {
            **rec,
            "profile_id": pid,
            "ack": ack,
            "deprecated": True,
            "recommended_channel": "site_agent_control(kind='action', action='stage_eval')",
        }

    @app.get("/api/profiles/{pid}/stage/state", tags=["stage"])
    def stage_state(pid: int, owner: Owner, conn: Db, client_id: str | None = Query(default=None)):
        own_profile(conn, owner, pid)
        cid = _validate_optional_client_id(client_id)
        single = app.state.state_bridge.alive_client_count(pid, now=app.state.clock().timestamp()) <= 1
        st = app.state.hub.state(pid, client_id=cid, allow_untargeted_subtitle=single)
        stage_obj = st.get("stage") if isinstance(st, dict) else None
        if isinstance(stage_obj, dict) and stage_obj.get("lesson_id"):
            redir = resolve_retired_trial_redirect(str(stage_obj.get("lesson_id")))
            if redir is not None:
                found_redir = app.state.courses.find_lesson(redir[1], redir[0])
                if found_redir is not None:
                    lp_r, les_r, _ = found_redir
                    st = {**st, "stage": lesson_command(lp_r.pack.pack_id, les_r), "redirected_from": str(stage_obj.get("lesson_id"))}
        return st

    @app.get("/api/profiles/{pid}/stage/events", tags=["stage"])
    def stage_events(pid: int, owner: Owner, conn: Db, after: int = Query(0, ge=0), client_id: str | None = Query(default=None)):
        own_profile(conn, owner, pid)
        cid = _validate_optional_client_id(client_id)
        if cid:
            now_ts = app.state.clock().timestamp()
            _mark_client_profile_active(conn, owner, pid, cid, now_ts=now_ts, migrate_state_if_missing=True)
            app.state.state_bridge.touch_client(pid, cid, now=now_ts)
        return {"events": app.state.hub.since(pid, after, client_id=cid)}

    # ---- Agent 前端状态感知、按需截图、沙箱 JS 注入与常开通话配置 ----
    tts_cache_lock = threading.Lock()
    tts_cache: OrderedDict[tuple[str, str, str], tuple[bytes, str]] = OrderedDict()
    tts_cache_bytes = [0]
    tts_inflight: dict[tuple[tuple[str, str, str], str], asyncio.Future] = {}
    tts_disk_cache = DiskTtsCache(
        settings.db_path.parent / "tts_cache",
        max_bytes=settings.tts_disk_cache_max_bytes,
        max_files=settings.tts_disk_cache_max_files,
        max_item_bytes=settings.tts_cache_max_item_bytes,
    )

    def _tts_cache_get(key: tuple[str, str, str]) -> tuple[bytes, str] | None:
        with tts_cache_lock:
            item = tts_cache.get(key)
            if item is not None:
                tts_cache.move_to_end(key)
            return item

    def _tts_cache_put(key: tuple[str, str, str], audio: bytes, media_type: str) -> None:
        max_entries = max(1, int(settings.tts_cache_max_entries))
        max_bytes = max(64 * 1024, int(settings.tts_cache_max_bytes))
        max_item = max(64 * 1024, int(settings.tts_cache_max_item_bytes))
        size = len(audio)
        if size <= 0 or size > min(max_item, max_bytes):
            return
        with tts_cache_lock:
            old = tts_cache.pop(key, None)
            if old is not None:
                tts_cache_bytes[0] -= len(old[0])
            while tts_cache and (len(tts_cache) >= max_entries or tts_cache_bytes[0] + size > max_bytes):
                _, evicted = tts_cache.popitem(last=False)
                tts_cache_bytes[0] -= len(evicted[0])
            tts_cache[key] = (audio, media_type)
            tts_cache_bytes[0] += size

    def _fetch_platform_tts(base_url: str, token: str, text: str, fmt: str, timeout: float) -> tuple[bytes, str]:
        # 平台内网 /_platform/site/voice/tts 仅接受 wav/pcm，mp3 由本站后端实时压缩编码
        upstream_fmt = "wav" if fmt == "mp3" else fmt
        payload = json.dumps({"text": text, "format": upstream_fmt}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{base_url}/_platform/site/voice/tts",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "audio/wav, application/octet-stream",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            audio = resp.read(4 * 1024 * 1024 + 1)
            if len(audio) > 4 * 1024 * 1024:
                raise ValueError("tts_audio_too_large")
            media_type = (resp.headers.get("Content-Type") or "audio/wav").split(";", 1)[0].strip() or "audio/wav"
            return audio, media_type

    def _synthesize_and_encode_tts(
        base_url: str,
        token: str,
        text: str,
        fmt: str,
        timeout: float,
        bitrate_kbps: int,
    ) -> tuple[bytes, str, dict[str, int]]:
        t0 = time.monotonic()
        raw_audio, raw_media = _fetch_platform_tts(base_url, token, text, fmt, timeout)
        t1 = time.monotonic()
        raw_bytes = len(raw_audio)
        out_audio, out_media = raw_audio, raw_media
        encode_ms = 0
        if fmt == "mp3" and raw_audio:
            out_audio, out_media, _ = encode_wav_to_mp3(raw_audio, bitrate_kbps=bitrate_kbps)
            encode_ms = int(round((time.monotonic() - t1) * 1000))
        return (
            out_audio,
            out_media,
            {
                "raw_bytes": raw_bytes,
                "out_bytes": len(out_audio),
                "upstream_ms": int(round((t1 - t0) * 1000)),
                "encode_ms": encode_ms,
            },
        )

    def _tts_audio_response(audio: bytes, media_type: str, *, cache_status: str) -> Response:
        actual_fmt = "mp3" if media_type == "audio/mpeg" else "wav"
        return Response(
            audio,
            media_type=media_type,
            headers={
                "Cache-Control": "private, max-age=86400",
                "X-Kids-Tts-Cache": cache_status,
                "X-Kids-Tts-Format": actual_fmt,
                "X-Kids-Tts-Bytes": str(len(audio)),
            },
        )

    def _tts_error_response(kind: str, detail_val: Any) -> JSONResponse:
        if kind == "http_err":
            status = int(detail_val or 502)
            if status == 403:
                return JSONResponse(
                    status_code=503,
                    content={"ok": False, "code": "tts_forbidden", "detail": "站点未获批平台语音合成权限（voice:tts）"},
                    headers={"Cache-Control": "no-store"},
                )
            if status == 429:
                return JSONResponse(
                    status_code=429,
                    content={"ok": False, "code": "tts_rate_limited", "detail": "语音合成请求过于频繁，请稍后再试"},
                    headers={"Cache-Control": "no-store"},
                )
            return JSONResponse(
                status_code=502,
                content={"ok": False, "code": "tts_upstream_error", "detail": f"平台语音合成暂不可用（HTTP {status}）"},
                headers={"Cache-Control": "no-store"},
            )
        if kind == "empty":
            return JSONResponse(
                status_code=502,
                content={"ok": False, "code": "tts_empty_audio", "detail": "平台语音合成返回空音频"},
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(
            status_code=502,
            content={"ok": False, "code": "tts_network_error", "detail": "平台语音合成连接失败或超时"},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/tts", tags=["voice-call"])
    async def synthesize_tts(body: TtsRequest, request: Request, owner: Owner):
        """Android WebView 无 window.speechSynthesis 时的同源服务端 TTS 兜底（走平台内网 voice:tts，不向前端暴露令牌）。"""
        del owner
        clean_text = " ".join((body.text or "").split()).strip()
        if not clean_text:
            raise HTTPException(422, "朗读文本不能为空")
        lang_norm = (body.lang or "zh-CN").strip()[:24] or "zh-CN"
        fmt = body.format or "wav"

        base_url = (settings.supai_platform_url or "").strip().rstrip("/")
        if not base_url or not (base_url.startswith("http://") or base_url.startswith("https://")):
            return JSONResponse(
                status_code=503,
                content={"ok": False, "code": "tts_unavailable", "detail": "平台语音合成地址未配置"},
                headers={"Cache-Control": "no-store"},
            )
        platform_token = (request.headers.get("x-supai-token") or "").strip()
        if not platform_token:
            return JSONResponse(
                status_code=503,
                content={"ok": False, "code": "tts_missing_token", "detail": "缺少平台代理语音合成令牌"},
                headers={"Cache-Control": "no-store"},
            )

        bitrate_kbps = max(16, min(128, int(settings.tts_mp3_bitrate_kbps)))
        cache_key = (clean_text, lang_norm.lower(), fmt)
        cached = _tts_cache_get(cache_key)
        if cached is not None:
            log.info(
                "tts.ok cache=hit fmt=%s text_len=%d out_bytes=%d",
                fmt,
                len(clean_text),
                len(cached[0]),
            )
            return _tts_audio_response(cached[0], cached[1], cache_status="hit")

        disk_cached = await asyncio.to_thread(tts_disk_cache.get, cache_key, bitrate_kbps=bitrate_kbps)
        if disk_cached is not None:
            _tts_cache_put(cache_key, disk_cached[0], disk_cached[1])
            log.info(
                "tts.ok cache=disk_hit fmt=%s text_len=%d out_bytes=%d",
                fmt,
                len(clean_text),
                len(disk_cached[0]),
            )
            return _tts_audio_response(disk_cached[0], disk_cached[1], cache_status="disk_hit")

        # 单飞行合并：同一令牌 + 同一 (文本, 语言, 格式) 并发请求只打 1 次上游，避免重复合成
        token_fp = hashlib.sha256(platform_token.encode("utf-8")).hexdigest()[:16]
        inflight_key = (cache_key, token_fp)
        existing_fut = tts_inflight.get(inflight_key)
        if existing_fut is not None:
            outcome = await asyncio.shield(existing_fut)
            if outcome[0] == "ok":
                return _tts_audio_response(outcome[1], outcome[2], cache_status="coalesced")
            return _tts_error_response(outcome[0], outcome[1])

        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        tts_inflight[inflight_key] = fut
        try:
            try:
                audio, media_type, stats = await asyncio.to_thread(
                    _synthesize_and_encode_tts,
                    base_url,
                    platform_token,
                    clean_text,
                    fmt,
                    max(1.0, float(settings.tts_timeout_sec)),
                    bitrate_kbps,
                )
            except urllib.error.HTTPError as exc:
                status = int(getattr(exc, "code", 502) or 502)
                log.warning("tts.upstream_http_error status=%s fmt=%s text_len=%d", status, fmt, len(clean_text))
                outcome = ("http_err", status)
                if not fut.done():
                    fut.set_result(outcome)
                return _tts_error_response("http_err", status)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                log.warning("tts.upstream_network_error err=%s fmt=%s text_len=%d", type(exc).__name__, fmt, len(clean_text))
                outcome = ("net_err", type(exc).__name__)
                if not fut.done():
                    fut.set_result(outcome)
                return _tts_error_response("net_err", type(exc).__name__)

            if not audio:
                outcome = ("empty", None)
                if not fut.done():
                    fut.set_result(outcome)
                return _tts_error_response("empty", None)

            _tts_cache_put(cache_key, audio, media_type)
            await asyncio.to_thread(tts_disk_cache.put, cache_key, audio, media_type, bitrate_kbps=bitrate_kbps)
            log.info(
                "tts.ok cache=miss fmt=%s out_media=%s text_len=%d raw_bytes=%d out_bytes=%d upstream_ms=%d encode_ms=%d",
                fmt,
                media_type,
                len(clean_text),
                stats["raw_bytes"],
                stats["out_bytes"],
                stats["upstream_ms"],
                stats["encode_ms"],
            )
            if not fut.done():
                fut.set_result(("ok", audio, media_type))
            return _tts_audio_response(audio, media_type, cache_status="miss")
        finally:
            if tts_inflight.get(inflight_key) is fut:
                tts_inflight.pop(inflight_key, None)
            if not fut.done():
                fut.set_result(("net_err", "cancelled"))

    def _voice_trigger_defaults() -> dict[str, Any]:
        default_words = ["波波", "宝宝", "伯伯", "播播"]
        out: dict[str, Any] = {
            "mode": "wake_word",
            "wake_words": list(default_words),
            "primary_wake_word": default_words[0],
            "reply_window_ms": 6000,
        }
        site_json = Path(__file__).resolve().parents[2] / "site.json"
        try:
            raw = json.loads(site_json.read_text("utf-8"))
            blk = raw.get("agent") if isinstance(raw.get("agent"), dict) else {}
            if not blk.get("wake_words") and isinstance(raw.get("site_agent"), dict):
                blk = raw["site_agent"]
            words = [
                str(w).strip()
                for w in (blk.get("wake_words") or [])
                if isinstance(w, str) and 1 <= len(w.strip()) <= 20 and "<" not in w and ">" not in w
            ][:12]
            if words:
                out["wake_words"] = words
                out["primary_wake_word"] = words[0]
            mode = str(blk.get("voice_trigger_mode") or "").strip().lower()
            if mode in ("wake_word", "free_talk"):
                out["mode"] = mode
            rw = blk.get("reply_window_ms")
            if isinstance(rw, int) and not isinstance(rw, bool) and (rw == 0 or 1000 <= rw <= 15000):
                out["reply_window_ms"] = rw
        except Exception:
            pass
        return out

    @app.get("/api/voice-call/config", tags=["voice-call"])
    def voice_call_config():
        """站点默认常开通话配置：对齐同路 /web/vcall/ws 与 #1189 默认唤醒词四态协议。"""
        vt = _voice_trigger_defaults()
        return {
            "default_enabled": True,
            "allow_explicit_disable": True,
            "task_scope": "per_user",
            "voice_trigger": vt,
            "voice_trigger_mode": vt["mode"],
            "wake_words": vt["wake_words"],
            "reply_window_ms": vt["reply_window_ms"],
            "audio": {"uplink_format": "pcm_s16le", "uplink_rate": 16000, "downlink_rate": 24000, "channels": 1},
            "endpoints": {
                "info": "/_supai/voice-call/info",
                "ticket": "/_supai/voice-call/ticket",
                "ws": "/_supai/voice-call/ws",
                "tts": "/api/tts",
            },
            "platform_tts_configured": _platform_tts_configured(),
            "tts_formats": ["mp3", "wav"] if mp3_encoder_available() else ["wav"],
            "platform_prereq_goal": 699,
        }

    @app.post("/api/profiles/{pid}/frontend/state", tags=["agent-bridge"])
    def report_frontend_state(pid: int, body: FrontendStateReport, owner: Owner, conn: Db):
        """前端节流上报当前浏览器状态与 HTML 摘要（<24KB JSON，不含截图）。"""
        own_profile(conn, owner, pid)
        try:
            cleaned = _strip_spoofed_trust(body.model_dump(exclude_none=True))
            cleaned["open_layer"] = body.open_layer
            now_ts = app.state.clock().timestamp()
            _mark_client_profile_active(conn, owner, pid, body.client_id, now_ts=now_ts)
            _record_profile_open_layer(pid, body.open_layer)
            if body.voice_explicit_off is not None:
                app.state.state_bridge.record_client_voice(
                    pid,
                    body.client_id,
                    bool(body.call_active),
                    now=now_ts,
                    voice_explicit_off=bool(body.voice_explicit_off),
                    client_seq=body.client_seq,
                )
            return app.state.bridge.report_state(pid, body.client_id, cleaned)
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/profiles/{pid}/frontend/state", tags=["agent-bridge"])
    def get_frontend_state(pid: int, request: Request, owner: Owner, conn: Db, client_id: str | None = None):
        """Agent 主感知接口：随时查询当前活跃浏览器端的游戏进度、题目与 HTML 结构化状态（零截图流量）。"""
        row = own_profile(conn, owner, pid)
        snap = app.state.bridge.get_state(pid, client_id)
        trust = auth.resolve_viewer_trust_context(request, settings)
        snap["profile"] = {
            "id": row["id"], "nickname": row["nickname"], "stars": row["stars"],
            "difficulty": row["difficulty"], "parent_note": (row["parent_note"] or "")[:200],
            "parent_note_week": row["parent_note_week"] or "",
        }
        snap["viewer_trust"] = trust
        snap["viewer_is_site_owner_or_admin"] = trust["viewer_is_site_owner_or_admin"]
        return snap

    @app.get("/api/profiles/{pid}/agent/events", tags=["agent-bridge"])
    def get_agent_events(pid: int, owner: Owner, conn: Db, after: int = Query(0, ge=0)):
        """Agent 黄金节点事件流：切关、过关、答错、孩子开口等关键事件（附带精简前端快照）。"""
        own_profile(conn, owner, pid)
        return {"events": app.state.bridge.get_agent_events(pid, after)}

    @app.post("/api/profiles/{pid}/frontend/screenshot/request", tags=["agent-bridge"])
    def request_frontend_screenshot(pid: int, body: ScreenshotRequestBody, owner: Owner, conn: Db):
        """Agent 按需单张截图请求：仅在确实需要看画面时触发一次 stage.capture，绝不常态高频抓拍。"""
        own_profile(conn, owner, pid)
        req_id = app.state.bridge.new_request_id("shot")
        target = body.client_id or app.state.bridge.get_state(pid).get("active_client_id")
        cmd: dict[str, Any] = {"op": "stage.capture", "request_id": req_id, "reason": body.reason}
        if target:
            cmd["target_client_id"] = target
        ev = app.state.hub.publish(pid, parse_command(cmd, settings.max_html_bytes))
        log.info("frontend.screenshot.request profile=%s req=%s target=%s", pid, req_id, target)
        return {"request_id": req_id, "event_id": ev["id"], "target_client_id": target}

    @app.post("/api/profiles/{pid}/frontend/screenshot", tags=["agent-bridge"])
    def upload_frontend_screenshot(pid: int, body: ScreenshotUploadBody, owner: Owner, conn: Db):
        """前端响应 stage.capture 后回传单张压缩图。"""
        own_profile(conn, owner, pid)
        try:
            return app.state.bridge.save_screenshot(pid, body.request_id, body.client_id, body.data_url, body.meta)
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/profiles/{pid}/frontend/screenshot", tags=["agent-bridge"])
    def get_frontend_screenshot(pid: int, owner: Owner, conn: Db, request_id: str | None = None):
        """Agent 获取按需抓拍的单张截图。"""
        own_profile(conn, owner, pid)
        item = app.state.bridge.get_screenshot(pid, request_id)
        if item is None:
            raise HTTPException(404, "暂无对应截图")
        return item

    @app.post("/api/profiles/{pid}/frontend/eval", tags=["agent-bridge"])
    async def request_stage_eval(pid: int, body: StageEvalRequestBody, owner: Owner, conn: Db):
        """Agent 向模板沙箱（sandbox='allow-scripts' iframe）执行只读查询或写操作改画；仅写操作触发默认清零安全阀。"""
        t0 = time.monotonic()
        own_profile(conn, owner, pid)
        rec, ev, sess, routing, verdict = _dispatch_stage_eval(
            conn,
            pid,
            body.code,
            body.client_id,
            readonly=body.readonly,
        )
        if routing["client_alive"] and body.wait_ms > 0:
            final_rec = await _await_eval_result(pid, rec["request_id"], body.wait_ms) or rec
        else:
            final_rec = rec
        elapsed_ms = max(0, int(round((time.monotonic() - t0) * 1000)))
        status = final_rec.get("status")
        done = status == "done"
        timed_out = bool(routing["client_alive"] and not done and status != "failed" and body.wait_ms > 0)
        failure_reason = routing["failure_reason"] or ("eval_timeout" if timed_out else None)
        raw_latest = star_policy.get_active_session(conn, pid)
        latest_sess = star_policy._session_dict(raw_latest) if raw_latest is not None else sess
        hint_fields = star_policy.build_js_inject_keep_score_hint(latest_sess)
        return {
            **final_rec,
            "event_id": ev["id"] if ev else None,
            "ack": bool(done and final_rec.get("ok") is True),
            "readonly": verdict.is_readonly,
            "pure_style": verdict.is_pure_style,
            "timed_out": timed_out,
            "client_alive": routing["client_alive"],
            "last_seen_ms": routing["last_seen_ms"],
            "sse_subscribers": routing["sse_subscribers"],
            "fallback_used": routing["fallback_used"],
            "failure_reason": failure_reason,
            "elapsed_ms": elapsed_ms,
            "game_session": latest_sess,
            **hint_fields,
        }

    @app.post("/api/profiles/{pid}/frontend/eval/result", tags=["agent-bridge"])
    def submit_stage_eval_result(pid: int, body: StageEvalResultBody, owner: Owner, conn: Db):
        """前端回传沙箱内 JS 执行结果（若只读模式下意外发生 DOM 变更则兜底补标污点）。"""
        own_profile(conn, owner, pid)
        if body.dom_mutated:
            _, now_s = day_now()
            now_ts = app.state.clock().timestamp()
            sess = star_policy.mark_session_taint(
                conn,
                pid,
                taint_reason="sandbox_js_injected",
                detail="stage.eval:readonly_dom_mutated",
                now=now_s,
                now_ts=now_ts,
            )
            emit(
                pid,
                [{
                    "op": "stage.demo_mode",
                    "enabled": True,
                    "tainted_by_ai": True,
                    "taint_reason": sess["taint_reason"],
                    "play_mode": sess["play_mode"],
                    "session_id": sess["session_id"],
                    "label": "波波魔法改题中 · 这局先不计星星（只调画面可让波波留住星星）",
                }],
                target_client_id=body.client_id,
            )
        return app.state.bridge.save_eval_result(pid, body.request_id, body.client_id, body.ok, body.result, body.error)

    @app.post("/api/profiles/{pid}/frontend/interact/result", tags=["agent-bridge"])
    def submit_stage_interact_result(pid: int, body: StageInteractResultBody, owner: Owner, conn: Db):
        """前端回传纯语音点击按钮（stage.interact）的执行结果，绝不触发 tainted_by_ai。"""
        own_profile(conn, owner, pid)
        return app.state.bridge.save_interact_result(
            pid,
            body.request_id,
            body.client_id,
            ok=body.ok,
            matched=body.matched,
            ambiguous=body.ambiguous,
            scope=body.scope,
            matched_action=body.matched_action,
            clicked_label=body.clicked_label,
            candidates=body.candidates,
            next_actions=body.next_actions,
            stage_context=body.stage_context,
            steps=body.steps,
            cleared=body.cleared,
            stopped_reason=body.stopped_reason,
            error=body.error,
        )

    @app.get("/api/profiles/{pid}/frontend/eval/{request_id}", tags=["agent-bridge"])
    def get_stage_eval_result(pid: int, request_id: str, owner: Owner, conn: Db):
        """Agent 查询沙箱 JS 注入执行结果。"""
        own_profile(conn, owner, pid)
        rec = app.state.bridge.get_eval_result(pid, request_id)
        if rec is None:
            raise HTTPException(404, "执行记录不存在")
        return rec

    @app.get("/api/profiles/{pid}/stage/stream", tags=["stage"])
    async def stage_stream(pid: int, request: Request, after: int = Query(0, ge=0),
                           client_id: str | None = Query(default=None),
                           max_events: int | None = Query(None, ge=1), heartbeat: float = Query(15.0, gt=0, le=60),
                           last_event_id: Annotated[str | None, Header()] = None):
        """SSE：每条 data 是一条标准指令，id 为通道内单调序号；按 client_id 严格隔离，支持 Last-Event-ID/after 断线重放。
        max_events 仅供测试与脚本：推满 N 条后正常结束。"""
        owner = auth.resolve_owner(request, settings)[0]
        cid = _validate_optional_client_id(client_id)
        conn = connect(settings.db_path)
        try:
            own_profile(conn, owner, pid)
            if cid:
                _mark_client_profile_active(conn, owner, pid, cid, now_ts=app.state.clock().timestamp(), migrate_state_if_missing=True)
        finally:
            conn.close()
        if last_event_id and last_event_id.isdigit():
            after = max(after, int(last_event_id))
        hub: StageHub = app.state.hub

        def fmt(ev: dict[str, Any]) -> str:
            payload = dict(ev["command"])
            if ev.get("target_client_id") and not payload.get("target_client_id"):
                payload["target_client_id"] = ev["target_client_id"]
            if ev.get("source"):
                payload["_source"] = ev["source"]
            payload["_event_ts"] = ev["ts"]
            return f"id: {ev['id']}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        async def gen():
            sub = hub.subscribe(pid)
            sent, last = 0, after
            if cid:
                app.state.state_bridge.touch_client(pid, cid, now=app.state.clock().timestamp())
            try:
                yield "retry: 3000\n: connected\n\n"
                initial_evs = hub.since(pid, after, client_id=cid) if cid else hub.since(pid, after)
                for ev in initial_evs:
                    if not hub.event_visible_to(ev, cid):
                        last = ev["id"]
                        continue
                    last = ev["id"]
                    yield fmt(ev)
                    sent += 1
                    if max_events and sent >= max_events:
                        return
                while True:
                    try:
                        ev = await asyncio.wait_for(sub.queue.get(), timeout=heartbeat)
                    except asyncio.TimeoutError:
                        if cid:
                            app.state.state_bridge.touch_client(pid, cid, now=app.state.clock().timestamp())
                        yield ": ping\n\n"
                        continue
                    if ev["id"] <= last:
                        continue
                    if not hub.event_visible_to(ev, cid):
                        last = ev["id"]
                        continue
                    last = ev["id"]
                    yield fmt(ev)
                    sent += 1
                    if max_events and sent >= max_events:
                        return
            finally:
                hub.unsubscribe(pid, sub)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---- 静态资源 ----
    app.mount("/templates", _CachedStatic(directory=settings.templates_dir, check_dir=False, max_age=3600), name="templates")
    app.mount("/media", _CachedStatic(directory=settings.media_dir, check_dir=False, max_age=86400), name="media")
    app.mount("/courses", _NoCacheDirs(directory=settings.courses_dir, check_dir=False), name="courses")
    # 根路径最后挂载：/api、/_supai、/templates、/media、/courses 均先匹配；其余路径交给前端 PWA
    app.mount("/", _FrontendStatic(directory=settings.frontend_dir, html=True, check_dir=False), name="frontend")
    return app


def app_factory() -> FastAPI:  # uvicorn backend.app.main:app_factory --factory
    return create_app()
