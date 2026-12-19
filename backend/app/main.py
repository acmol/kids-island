"""小小AI启蒙岛 · 后端确定性底座（FastAPI + SQLite）。无 AI 也能完整承载课程、记分、统计与舞台指令。"""
import asyncio
import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Iterator, Literal, Union
from zoneinfo import ZoneInfo

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import auth, scoring
from .agent_bridge import FrontendBridgeHub
from .ai import AIProvider, make_provider
from .config import Settings
from .courses import CourseStore, Lesson, catalog, lesson_command, lesson_summary, resolve_url
from .db import connect, init_db
from .stage import StageHub, parse_command

log = logging.getLogger("kids.app")
MAX_PROFILES_PER_OWNER = 8


# ---------- 请求模型 ----------
class ProfileCreate(BaseModel):
    nickname: str = Field(min_length=1, max_length=20)
    theme: str = Field(default="default", max_length=32)


class ProfilePatch(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=20)
    theme: str | None = Field(default=None, max_length=32)


class ParentSettings(BaseModel):
    daily_limit_minutes: int | None = Field(default=None, ge=1, le=180)
    difficulty: Literal["easy", "normal", "hard"] | None = None
    parent_note: str | None = Field(default=None, max_length=500)


class UnlockBody(BaseModel):
    challenge: str
    answer: int


class StageWrong(BaseModel):
    event: Literal["stage.wrong"]
    lesson_id: str
    consecutive_wrong: int = Field(ge=0)
    selected: Any = None
    expected: Any = None


class StageIdle(BaseModel):
    event: Literal["stage.idle"]
    lesson_id: str | None = None
    idle_sec: int = Field(ge=0)


class ChildSpeak(BaseModel):
    event: Literal["child.speak"]
    transcript: str = Field(max_length=500)


UpEvent = Annotated[Union[scoring.LessonResult, StageWrong, StageIdle, ChildSpeak], Field(discriminator="event")]


class Navigate(BaseModel):
    profile_id: int
    lesson_id: str | None = None
    pack_id: str | None = None
    scene: str | None = None  # 无 lesson_id 时回到伙伴态


class PushCommand(BaseModel):
    profile_id: int
    command: dict[str, Any]


class Playtime(BaseModel):
    seconds: int = Field(ge=1, le=300)


class FrontendStateReport(BaseModel):
    client_id: str = Field(min_length=1, max_length=80)
    visibility: str = Field(default="visible", max_length=24)
    call_active: bool = False
    call_enabled: bool = True
    viewport: dict[str, Any] = Field(default_factory=dict)
    stage: dict[str, Any] = Field(default_factory=dict)
    lesson: dict[str, Any] | None = None
    template_state: dict[str, Any] | None = None
    html_summary: dict[str, Any] | None = None
    subtitle: dict[str, Any] | None = None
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
    client_id: str | None = Field(default=None, max_length=80)


class StageEvalResultBody(BaseModel):
    request_id: str = Field(min_length=1, max_length=64)
    client_id: str = Field(min_length=1, max_length=80)
    ok: bool = True
    result: Any = None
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
    profile_id: int | None = None
    navigate_now: bool = False


class _NoCacheDirs(StaticFiles):
    """课程包静态服务：不暴露 course-pack.json 与 weeks/*.json（含答案/配置），只给媒体与音频。"""

    async def get_response(self, path, scope):
        if Path(path).suffix.lower() == ".json":
            raise HTTPException(404)
        return await super().get_response(path, scope)


class _FrontendStatic(StaticFiles):
    """前端 PWA 托管：入口、SW 与 manifest 不缓存，保证更新后立即生效。"""

    async def get_response(self, path, scope):
        if path.startswith("fonts/") and scope.get("method") == "OPTIONS":
            from starlette.responses import Response
            return Response(status_code=204, headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
                "Access-Control-Allow-Headers": "*",
                "Access-Control-Max-Age": "86400",
            })
        resp = await super().get_response(path, scope)
        if path in {"", ".", "index.html", "sw.js", "manifest.webmanifest"} or path.endswith(".html"):
            resp.headers["Cache-Control"] = "no-cache"
        # 沙箱 iframe（opaque origin）加载 @font-face 需要跨域头
        if path.startswith("fonts/"):
            resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp


# ---------- 应用工厂 ----------
def create_app(settings: Settings | None = None, ai: AIProvider | None = None, clock=None) -> FastAPI:
    settings = settings or Settings()
    init_db(settings.db_path)
    app = FastAPI(title="小小AI启蒙岛 后端", version="0.1.0",
                  description="阶段1：确定性底座——课程包、档案、记分统计、舞台指令通道、家长算术锁。")
    tz = ZoneInfo(settings.timezone)
    app.state.settings = settings
    app.state.courses = CourseStore(settings.courses_dir)
    app.state.hub = StageHub(settings.event_buffer_size)
    app.state.bridge = FrontendBridgeHub()
    app.state.ai = ai or make_provider(settings.ai_provider)
    app.state.clock = clock or (lambda: datetime.now(tz))
    app.state.courses.refresh()
    log.info("kids backend up: packs=%s invalid=%s ai=%s", [p.pack.pack_id for p in app.state.courses.packs()],
             list(app.state.courses.invalid), app.state.ai.name)

    # ---- 依赖 ----
    def owner_dep(request: Request) -> str:
        return auth.resolve_owner(request, settings)[0]

    def db_dep() -> Iterator[sqlite3.Connection]:
        conn = connect(settings.db_path)
        try:
            yield conn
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
        return row_to_dynamic_lesson(row) if row else None

    def own_profile(conn: sqlite3.Connection, owner: str, pid: int) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM profiles WHERE id=? AND owner_id=?", (pid, owner)).fetchone()
        if row is None:  # 不区分“不存在”和“不是你的”，避免枚举
            raise HTTPException(404, "档案不存在")
        return row

    def parent_guard(request: Request, owner: Owner, x_parent_token: Annotated[str | None, Header()] = None,
                     parent_token: str | None = Query(default=None)) -> str:
        # 首选请求头；平台站点反向代理会剥离自定义请求头，因此也接受 query 参数（令牌本身是短时 HMAC 签名）
        token = x_parent_token or parent_token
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
        return {"id": row["id"], "nickname": row["nickname"], "theme": row["theme"], "stars": row["stars"],
                "unlocked_outfits": json.loads(row["unlocked_outfits"]),
                "daily_limit_minutes": row["daily_limit_minutes"], "difficulty": row["difficulty"],
                "parent_note": row["parent_note"], "parent_note_week": row["parent_note_week"],
                "created_at": row["created_at"]}

    def emit(pid: int, commands: list[dict[str, Any]]) -> list[int]:
        ids = []
        for raw in commands:
            try:
                ids.append(app.state.hub.publish(pid, parse_command(raw, settings.max_html_bytes))["id"])
            except (ValidationError, ValueError) as e:
                log.warning("drop invalid command profile=%s err=%s", pid, str(e)[:200])
        return ids

    def signal(pid: int, name: str, ctx: dict[str, Any]) -> list[int]:
        return emit(pid, app.state.ai.on_signal(name, ctx))

    # ---- 基础 ----
    @app.get("/healthz", tags=["system"])
    def healthz(conn: Db):
        conn.execute("SELECT 1").fetchone()
        courses: CourseStore = app.state.courses
        return {"status": "ok", "db": "ok", "packs": [p.pack.pack_id for p in courses.packs()],
                "invalid_packs": courses.invalid, "ai_provider": app.state.ai.name}

    @app.get("/_supai/whoami", tags=["system"])
    def whoami(request: Request):
        oid, source = auth.resolve_owner(request, settings)
        return {"id": oid, "source": source, "local": source == "local_fallback"}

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
        conn.execute("UPDATE profiles SET nickname=?, theme=? WHERE id=?",
                     ((body.nickname or row["nickname"]).strip(), body.theme or row["theme"], pid))
        conn.commit()
        return profile_out(own_profile(conn, owner, pid))

    # ---- 家长算术锁与后台 ----
    @app.post("/api/parent/challenge", tags=["parent"])
    def parent_challenge(owner: Owner):
        return auth.new_challenge(settings, owner, now=app.state.clock().timestamp())

    @app.post("/api/parent/unlock", tags=["parent"])
    def parent_unlock(body: UnlockBody, owner: Owner):
        tok = auth.solve_challenge(settings, owner, body.challenge, body.answer, app.state.clock().timestamp())
        if tok is None:
            log.info("parent unlock rejected owner=%s", owner)
            raise HTTPException(403, "答案不对或题目已过期")
        return {"parent_token": tok, "expires_in": settings.parent_token_ttl_sec}

    @app.get("/api/parent/profiles/{pid}/report", tags=["parent"])
    def parent_report(pid: int, owner: Parent, conn: Db, days: int = Query(7, ge=1, le=90)):
        row = own_profile(conn, owner, pid)
        today = day_now()[0]
        return {"profile": profile_out(row),
                "stats": scoring.stats(conn, row, sorted(app.state.courses.domain_ids()), today, days),
                "wrong_book": scoring.wrong_book(conn, pid),
                "known_hanzi": scoring.known_hanzi(conn, pid),
                "playtime": scoring.playtime_status(conn, row, today)}

    @app.patch("/api/parent/profiles/{pid}/settings", tags=["parent"])
    def parent_settings(pid: int, body: ParentSettings, owner: Parent, conn: Db):
        row = own_profile(conn, owner, pid)
        note, note_week = row["parent_note"], row["parent_note_week"]
        if body.parent_note is not None:
            note, note_week = body.parent_note.strip(), week_key()
        conn.execute("UPDATE profiles SET daily_limit_minutes=?, difficulty=?, parent_note=?, parent_note_week=? WHERE id=?",
                     (body.daily_limit_minutes or row["daily_limit_minutes"], body.difficulty or row["difficulty"],
                      note, note_week, pid))
        conn.commit()
        log.info("parent settings saved profile=%s fields=%s", pid, sorted(body.model_dump(exclude_none=True)))
        return profile_out(own_profile(conn, owner, pid))

    @app.delete("/api/parent/profiles/{pid}", status_code=204, tags=["parent"])
    def parent_delete(pid: int, owner: Parent, conn: Db):
        own_profile(conn, owner, pid)
        conn.execute("DELETE FROM profiles WHERE id=?", (pid,))
        conn.commit()
        app.state.hub.drop(pid)
        app.state.bridge.drop(pid)

    # ---- 课程 ----
    @app.get("/api/courses", tags=["courses"])
    def list_courses():
        cs: CourseStore = app.state.courses
        return {"packs": [{"pack_id": lp.pack.pack_id, "title": lp.pack.title, "description": lp.pack.description,
                           "weeks": len(lp.pack.weeks), "lessons": len(lp.lessons),
                           "domains": [d.model_dump() for d in lp.pack.domains]} for lp in cs.packs()],
                "invalid": cs.invalid}

    def _pack_or_404(pack_id: str):
        lp = app.state.courses.get(pack_id)
        if lp is None:
            raise HTTPException(404, "课程包不存在")
        return lp

    @app.get("/api/courses/{pack_id}/catalog", tags=["courses"])
    def course_catalog(pack_id: str, request: Request, conn: Db):
        lp = _pack_or_404(pack_id)
        out = catalog(lp)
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
                    item = {
                        "id": les.id, "pack_id": pack_id, "title": les.title, "domain": les.domain,
                        "kind": les.kind, "template": les.template, "week": wk, "order": len(by_week.get(wk, [])),
                        "placeholder": False, "asset_exists": True, "dynamic": True,
                    }
                    if les.hanzi:
                        item["hanzi"] = list(les.hanzi)
                    by_week.setdefault(wk, []).append(item)
                    out["by_domain"].setdefault(les.domain, []).append(les.id)
                for wk, items in sorted(by_week.items()):
                    out["weeks"].append({"week": wk, "title": "波波现场定制关", "stage": "AI", "lessons": items})
        return out

    @app.post("/api/courses/dynamic/lessons", status_code=201, tags=["courses"])
    def upsert_dynamic_lesson(body: DynamicLessonCreate, owner: Owner, conn: Db):
        """Agent / 调试用：动态新增或更新一节互动关卡（持久化到当前账号 SQLite），可选立即跳关展示。"""
        cs: CourseStore = app.state.courses
        if body.domain not in cs.domain_ids():
            raise HTTPException(422, f"未知领域 {body.domain!r}")
        if body.kind == "template" and not body.template:
            raise HTTPException(422, "kind=template 必须指定 template")
        if body.kind == "html":
            if not body.html or not body.html.strip():
                raise HTTPException(422, "kind=html 必须提供 html 内容")
            if len(body.html.encode("utf-8")) > settings.max_html_bytes:
                raise HTTPException(422, f"html 超过 {settings.max_html_bytes} 字节上限")
        now = day_now()[1]
        conn.execute(
            """INSERT INTO dynamic_lessons(owner_id,pack_id,week,lesson_id,title,domain,kind,template,args_json,html,subtitle,hanzi_json,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(owner_id, lesson_id) DO UPDATE SET
                 pack_id=excluded.pack_id, week=excluded.week, title=excluded.title, domain=excluded.domain,
                 kind=excluded.kind, template=excluded.template, args_json=excluded.args_json,
                 html=excluded.html, subtitle=excluded.subtitle, hanzi_json=excluded.hanzi_json, created_at=excluded.created_at""",
            (owner, body.pack_id, body.week, body.lesson_id, body.title.strip(), body.domain, body.kind,
             body.template, json.dumps(body.args, ensure_ascii=False), body.html, body.subtitle,
             json.dumps(body.hanzi, ensure_ascii=False), now),
        )
        conn.commit()
        les = Lesson(
            id=body.lesson_id, title=body.title.strip(), domain=body.domain, kind=body.kind,
            template=body.template, args=body.args, html=body.html, subtitle=body.subtitle, hanzi=body.hanzi,
        )
        cmd = lesson_command(body.pack_id, les)
        event_ids: list[int] = []
        if body.navigate_now and body.profile_id is not None:
            own_profile(conn, owner, body.profile_id)
            cmds = [cmd]
            if body.subtitle:
                cmds.append({"op": "subtitle.speak", "text": body.subtitle})
            event_ids = emit(body.profile_id, cmds)
            app.state.bridge.push_agent_event(body.profile_id, "lesson.created", f"新增并打开定制关卡 {body.title}", {"lesson_id": body.lesson_id})
        log.info("dynamic_lesson.upsert owner=%s lesson=%s kind=%s", owner, body.lesson_id, body.kind)
        return {"lesson_id": body.lesson_id, "pack_id": body.pack_id, "week": body.week, "title": les.title,
                "domain": les.domain, "kind": les.kind, "template": les.template, "stage": cmd, "event_ids": event_ids}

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
            out.append({"lesson_id": les.id, "pack_id": pk, "week": wk, "title": les.title,
                        "domain": les.domain, "kind": les.kind, "template": les.template, "created_at": r["created_at"]})
        return {"lessons": out}

    @app.delete("/api/courses/dynamic/lessons/{lesson_id}", status_code=204, tags=["courses"])
    def delete_dynamic_lesson(lesson_id: str, owner: Owner, conn: Db):
        cur = conn.execute("DELETE FROM dynamic_lessons WHERE owner_id=? AND lesson_id=?", (owner, lesson_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(404, "动态关卡不存在")

    @app.get("/api/courses/{pack_id}/lessons/{lesson_id}", tags=["courses"])
    def course_lesson(pack_id: str, lesson_id: str):
        lp = _pack_or_404(pack_id)
        if lesson_id not in lp.lessons:
            raise HTTPException(404, "课程不存在")
        les, week = lp.lessons[lesson_id]
        order = next(i for w in lp.pack.weeks if w.week == week for i, x in enumerate(w.lessons) if x.id == lesson_id)
        detail = les.model_dump(exclude_none=True)
        return {**detail, **lesson_summary(lp, les, week, order), "stage": lesson_command(pack_id, les)}

    @app.get("/api/templates", tags=["courses"])
    def list_templates():
        d = settings.templates_dir
        return {"templates": sorted(p.stem for p in d.glob("*.html")) if d.is_dir() else []}

    # ---- 游玩上报与统计 ----
    @app.post("/api/profiles/{pid}/lesson-result", tags=["play"])
    def lesson_result(pid: int, body: scoring.LessonResult, owner: Owner, conn: Db):
        return _handle_result(pid, body, owner, conn)

    def _handle_result(pid: int, r: scoring.LessonResult, owner: str, conn: sqlite3.Connection) -> dict[str, Any]:
        row = own_profile(conn, owner, pid)
        cs: CourseStore = app.state.courses
        found = cs.find_lesson(r.lesson_id, r.pack_id)
        if found:
            lp, les, _ = found
            pack_id, domain, template, hanzi = lp.pack.pack_id, les.domain, les.template or les.kind, les.hanzi
        else:
            dyn = find_dynamic_lesson(conn, owner, r.lesson_id, r.pack_id)
            if dyn:
                pack_id, les, _ = dyn
                domain, template, hanzi = les.domain, les.template or les.kind, les.hanzi
            else:  # 现场改题等不在目录里的课：必须自带合法领域
                if r.pack_id:
                    raise HTTPException(404, "课程不存在")
                if r.domain not in cs.domain_ids():
                    raise HTTPException(422, "未知课程需要提供合法的 domain")
                pack_id, domain, template, hanzi = "", r.domain, r.template or "adhoc", []
        day, now = day_now()
        out = scoring.record_result(conn, row, r, pack_id=pack_id, domain=domain, template=template,
                                    lesson_hanzi=hanzi, outfits=cs.outfits(), day=day, now=now)
        out["event_ids"] = signal(pid, "lesson.completed", {
            "nickname": row["nickname"], "lesson_id": r.lesson_id, "domain": domain, "score": r.score,
            "stars": out["stars"], "stars_awarded": out["stars_awarded"], "total_stars": out["total_stars"]})
        app.state.bridge.push_agent_event(pid, "lesson.completed", f"完成 {r.lesson_id}，得分 {r.score}，获 {out['stars']} 颗星", {
            "lesson_id": r.lesson_id, "score": r.score, "stars": out["stars"], "total_stars": out["total_stars"]})
        log.info("lesson.result profile=%s lesson=%s score=%s stars=%s awarded=%s", pid, r.lesson_id, r.score,
                 out["stars"], out["stars_awarded"])
        return out

    @app.post("/api/profiles/{pid}/events", tags=["play"])
    def up_event(pid: int, body: Annotated[UpEvent, Body()], owner: Owner, conn: Db):
        if isinstance(body, scoring.LessonResult):
            return _handle_result(pid, body, owner, conn)
        row = own_profile(conn, owner, pid)
        ctx = {"nickname": row["nickname"], **body.model_dump()}
        app.state.bridge.push_agent_event(pid, body.event, f"前端行为信号 {body.event}", body.model_dump())
        return {"event_ids": signal(pid, body.event, ctx)}

    @app.get("/api/profiles/{pid}/progress", tags=["play"])
    def get_progress(pid: int, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        return scoring.progress(conn, pid)

    @app.get("/api/profiles/{pid}/stats", tags=["play"])
    def get_stats(pid: int, owner: Owner, conn: Db, days: int = Query(7, ge=1, le=90)):
        row = own_profile(conn, owner, pid)
        return scoring.stats(conn, row, sorted(app.state.courses.domain_ids()), day_now()[0], days)

    @app.get("/api/profiles/{pid}/wrong-book", tags=["play"])
    def get_wrong_book(pid: int, owner: Owner, conn: Db, include_resolved: bool = False):
        own_profile(conn, owner, pid)
        return scoring.wrong_book(conn, pid, include_resolved)

    @app.get("/api/profiles/{pid}/hanzi", tags=["play"])
    def get_hanzi(pid: int, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        return scoring.known_hanzi(conn, pid)

    @app.get("/api/profiles/{pid}/playtime", tags=["play"])
    def get_playtime(pid: int, owner: Owner, conn: Db):
        return scoring.playtime_status(conn, own_profile(conn, owner, pid), day_now()[0])

    @app.post("/api/profiles/{pid}/playtime", tags=["play"])
    def add_playtime(pid: int, body: Playtime, owner: Owner, conn: Db):
        """前端心跳：每次上报实际游玩秒数。首次越过每日上限时触发一次护眼信号。"""
        row = own_profile(conn, owner, pid)
        day = day_now()[0]
        before = scoring.playtime_status(conn, row, day)
        scoring.add_playtime(conn, pid, day, body.seconds)
        after = scoring.playtime_status(conn, row, day)
        ids: list[int] = []
        if after["reached"] and not before["reached"]:
            log.info("eyecare reached profile=%s used=%s limit=%s", pid, after["used_seconds"], after["limit_seconds"])
            ids = signal(pid, "eyecare.reached", {"nickname": row["nickname"], **after})
        return {**after, "just_reached": bool(after["reached"] and not before["reached"]), "event_ids": ids}

    # ---- 舞台指令通道 ----
    @app.post("/api/stage/navigate", tags=["stage"])
    def navigate(body: Navigate, owner: Owner, conn: Db):
        """人工点播与 AI 导航共用：把一节课（或伙伴态）变成 stage.show 推给该档案的舞台。"""
        own_profile(conn, owner, body.profile_id)
        warnings: list[str] = []
        cmds: list[dict[str, Any]]
        if body.lesson_id:
            found = app.state.courses.find_lesson(body.lesson_id, body.pack_id)
            if found:
                lp, les, _ = found
                pk = lp.pack.pack_id
            else:
                dyn = find_dynamic_lesson(conn, owner, body.lesson_id, body.pack_id)
                if not dyn:
                    raise HTTPException(404, "课程不存在")
                pk, les, _ = dyn
            cmds = [lesson_command(pk, les)]
            if les.subtitle:
                audio_url = resolve_url(pk, les.audio_url)
                cmds.append({"op": "subtitle.speak", "text": les.subtitle, **({"audio_url": audio_url} if audio_url else {})})
            if les.kind == "template" and les.template not in list_templates()["templates"]:
                warnings.append(f"模板 {les.template} 尚未提供")
        else:
            cmds = [{"op": "stage.show", "kind": "companion", "scene": body.scene or "default"}]
        ids = emit(body.profile_id, cmds)
        ids += signal(body.profile_id, "stage.changed", {"lesson_id": body.lesson_id})
        app.state.bridge.push_agent_event(body.profile_id, "stage.navigate", f"切换舞台到 {body.lesson_id or (body.scene or 'companion')}", {"lesson_id": body.lesson_id})
        return {"event_ids": ids, "command": cmds[0], "warnings": warnings}

    @app.post("/api/stage/command", tags=["stage"])
    def push_command(body: PushCommand, owner: Owner, conn: Db):
        """AI 导演 / 调试用：直接推一条标准指令（经协议校验与大小限制）。"""
        own_profile(conn, owner, body.profile_id)
        try:
            cmd = parse_command(body.command, settings.max_html_bytes)
        except (ValidationError, ValueError) as e:
            raise HTTPException(422, f"指令不合法: {str(e)[:300]}")
        return {"event_id": app.state.hub.publish(body.profile_id, cmd)["id"], "command": cmd}

    @app.get("/api/profiles/{pid}/stage/state", tags=["stage"])
    def stage_state(pid: int, owner: Owner, conn: Db):
        own_profile(conn, owner, pid)
        return app.state.hub.state(pid)

    @app.get("/api/profiles/{pid}/stage/events", tags=["stage"])
    def stage_events(pid: int, owner: Owner, conn: Db, after: int = Query(0, ge=0)):
        own_profile(conn, owner, pid)
        return {"events": app.state.hub.since(pid, after)}

    # ---- Agent 前端状态感知、按需截图、沙箱 JS 注入与常开通话配置 ----
    @app.get("/api/voice-call/config", tags=["voice-call"])
    def voice_call_config():
        """站点默认常开通话配置：对齐同路 /web/vcall/ws 协议，由平台 #699 开放同源代理后自动直连。"""
        return {
            "default_enabled": True,
            "allow_explicit_disable": True,
            "task_scope": "per_user",
            "audio": {"uplink_format": "pcm_s16le", "uplink_rate": 16000, "downlink_rate": 24000, "channels": 1},
            "endpoints": {
                "info": "/_supai/voice-call/info",
                "ticket": "/_supai/voice-call/ticket",
                "ws": "/_supai/voice-call/ws",
            },
            "platform_prereq_goal": 699,
        }

    @app.post("/api/profiles/{pid}/frontend/state", tags=["agent-bridge"])
    def report_frontend_state(pid: int, body: FrontendStateReport, owner: Owner, conn: Db):
        """前端节流上报当前浏览器状态与 HTML 摘要（<24KB JSON，不含截图）。"""
        own_profile(conn, owner, pid)
        try:
            return app.state.bridge.report_state(pid, body.client_id, body.model_dump(exclude_none=True))
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/profiles/{pid}/frontend/state", tags=["agent-bridge"])
    def get_frontend_state(pid: int, owner: Owner, conn: Db, client_id: str | None = None):
        """Agent 主感知接口：随时查询当前活跃浏览器端的游戏进度、题目与 HTML 结构化状态（零截图流量）。"""
        row = own_profile(conn, owner, pid)
        snap = app.state.bridge.get_state(pid, client_id)
        snap["profile"] = {"id": row["id"], "nickname": row["nickname"], "stars": row["stars"], "difficulty": row["difficulty"]}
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
    def request_stage_eval(pid: int, body: StageEvalRequestBody, owner: Owner, conn: Db):
        """Agent 向模板沙箱（sandbox='allow-scripts' iframe）注入短 JS，绝不在父窗口执行。"""
        own_profile(conn, owner, pid)
        req_id = app.state.bridge.new_request_id("eval")
        target = body.client_id or app.state.bridge.get_state(pid).get("active_client_id")
        cmd: dict[str, Any] = {"op": "stage.eval", "request_id": req_id, "code": body.code}
        if target:
            cmd["target_client_id"] = target
        ev = app.state.hub.publish(pid, parse_command(cmd, settings.max_html_bytes))
        rec = app.state.bridge.register_eval(pid, req_id, len(body.code), target)
        log.info("frontend.eval.request profile=%s req=%s code_len=%s target=%s", pid, req_id, len(body.code), target)
        return {**rec, "event_id": ev["id"]}

    @app.post("/api/profiles/{pid}/frontend/eval/result", tags=["agent-bridge"])
    def submit_stage_eval_result(pid: int, body: StageEvalResultBody, owner: Owner, conn: Db):
        """前端回传沙箱内 JS 执行结果。"""
        own_profile(conn, owner, pid)
        return app.state.bridge.save_eval_result(pid, body.request_id, body.client_id, body.ok, body.result, body.error)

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
                           max_events: int | None = Query(None, ge=1), heartbeat: float = Query(15.0, gt=0, le=60),
                           last_event_id: Annotated[str | None, Header()] = None):
        """SSE：每条 data 是一条标准指令，id 为通道内单调序号；支持 Last-Event-ID/after 断线重放。
        max_events 仅供测试与脚本：推满 N 条后正常结束。"""
        owner = auth.resolve_owner(request, settings)[0]
        conn = connect(settings.db_path)
        try:
            own_profile(conn, owner, pid)
        finally:
            conn.close()
        if last_event_id and last_event_id.isdigit():
            after = max(after, int(last_event_id))
        hub: StageHub = app.state.hub

        def fmt(ev: dict[str, Any]) -> str:
            return f"id: {ev['id']}\ndata: {json.dumps(ev['command'], ensure_ascii=False)}\n\n"

        async def gen():
            sub = hub.subscribe(pid)
            sent, last = 0, after
            try:
                yield "retry: 3000\n: connected\n\n"
                for ev in hub.since(pid, after):
                    last = ev["id"]
                    yield fmt(ev)
                    sent += 1
                    if max_events and sent >= max_events:
                        return
                while True:
                    try:
                        ev = await asyncio.wait_for(sub.queue.get(), timeout=heartbeat)
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
                        continue
                    if ev["id"] <= last:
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
    for url, path, cls in (("/templates", settings.templates_dir, StaticFiles),
                           ("/media", settings.media_dir, StaticFiles),
                           ("/courses", settings.courses_dir, _NoCacheDirs)):
        app.mount(url, cls(directory=path, check_dir=False), name=url.strip("/"))
    # 根路径最后挂载：/api、/_supai、/templates、/media、/courses 均先匹配；其余路径交给前端 PWA
    app.mount("/", _FrontendStatic(directory=settings.frontend_dir, html=True, check_dir=False), name="frontend")
    return app


def app_factory() -> FastAPI:  # uvicorn backend.app.main:app_factory --factory
    return create_app()
