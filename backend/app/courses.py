"""课程包加载器：通用读取 courses/<pack_id>/course-pack.json，不写死年龄段或题目。"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .knowledge import LessonMeta, compact_meta, micro_meta

log = logging.getLogger("kids.courses")

PACK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
DEFAULT_DOMAINS = [
    {"id": "math", "name": "数感与逻辑"},
    {"id": "literacy", "name": "识字与表达"},
    {"id": "coding", "name": "编程与AI启蒙"},
    {"id": "science", "name": "科普与习惯"},
]


class Domain(BaseModel):
    id: str
    name: str = ""


class Outfit(BaseModel):
    id: str
    name: str = ""
    stars_required: int = Field(ge=0)


class Lesson(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    title: str = ""
    domain: str
    kind: str  # template | html | image | video | companion
    template: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    html: str | None = None
    src: str | None = None
    caption: str | None = None
    scene: str | None = None
    subtitle: str | None = None
    audio_url: str | None = None
    hanzi: list[str] = Field(default_factory=list)
    placeholder: bool = False
    meta: LessonMeta | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> "Lesson":
        need = {"template": "template", "html": "html", "image": "src", "video": "src", "companion": None}
        if self.kind not in need:
            raise ValueError(f"lesson {self.id}: unknown kind {self.kind!r}")
        field_name = need[self.kind]
        if field_name and not getattr(self, field_name):
            raise ValueError(f"lesson {self.id}: kind={self.kind} requires {field_name}")
        return self


class Week(BaseModel):
    model_config = ConfigDict(extra="allow")
    week: int
    title: str = ""
    lessons: list[Lesson]


class Pack(BaseModel):
    model_config = ConfigDict(extra="allow")
    pack_id: str
    title: str = ""
    description: str = ""
    domains: list[Domain] = Field(default_factory=lambda: [Domain(**d) for d in DEFAULT_DOMAINS])
    outfits: list[Outfit] = Field(default_factory=list)
    weeks: list[Week]

    @model_validator(mode="after")
    def _check(self) -> "Pack":
        domains = {d.id for d in self.domains}
        seen: set[str] = set()
        for w in self.weeks:
            for les in w.lessons:
                if les.id in seen:
                    raise ValueError(f"duplicate lesson id {les.id}")
                seen.add(les.id)
                if les.domain not in domains:
                    raise ValueError(f"lesson {les.id}: domain {les.domain!r} not declared")
        return self


def resolve_url(pack_id: str, value: str | None) -> str | None:
    """课程包内相对路径 -> /courses/<pack>/...；绝对路径与 URL 原样返回。"""
    if not value:
        return value
    if value.startswith(("/", "http://", "https://", "data:")):
        return value
    return f"/courses/{pack_id}/{value}"


@dataclass
class LoadedPack:
    pack: Pack
    root: Path
    mtime: float
    sig: tuple[Any, ...] = ()
    lessons: dict[str, tuple[Lesson, int]] = field(default_factory=dict)  # id -> (lesson, week)


def _merge_week_modules(child: Path, base_data: dict[str, Any], week_files: list[Path]) -> dict[str, Any]:
    """合并 courses/<pack>/weeks/*.json 模块化章节文件，便于多主题关卡独立演进、避免单文件冲突。"""
    if not week_files:
        return base_data
    merged = dict(base_data)
    weeks = list(merged.get("weeks") or [])
    for wf in week_files:
        extra = json.loads(wf.read_text("utf-8"))
        if isinstance(extra, dict) and isinstance(extra.get("weeks"), list):
            weeks.extend(extra["weeks"])
        elif isinstance(extra, list):
            weeks.extend(extra)
        elif isinstance(extra, dict) and "lessons" in extra:
            weeks.append(extra)
        else:
            raise ValueError(f"invalid weeks module {wf.name}")
    merged["weeks"] = weeks
    return merged


class CourseStore:
    def __init__(self, courses_dir: Path):
        self.dir = courses_dir
        self._cache: dict[str, LoadedPack] = {}
        self.invalid: dict[str, str] = {}

    def refresh(self) -> None:
        found: set[str] = set()
        if self.dir.is_dir():
            for child in sorted(self.dir.iterdir()):
                f = child / "course-pack.json"
                if not (child.is_dir() and f.is_file()):
                    continue
                found.add(child.name)
                weeks_dir = child / "weeks"
                week_files = sorted(weeks_dir.glob("*.json")) if weeks_dir.is_dir() else []
                mtime = f.stat().st_mtime
                sig = (mtime, tuple((wf.name, wf.stat().st_mtime) for wf in week_files))
                cached = self._cache.get(child.name)
                if cached and cached.sig == sig:
                    continue
                try:
                    if not PACK_ID_RE.match(child.name):
                        raise ValueError("illegal pack directory name")
                    raw = _merge_week_modules(child, json.loads(f.read_text("utf-8")), week_files)
                    pack = Pack.model_validate(raw)
                    if pack.pack_id != child.name:
                        raise ValueError(f"pack_id {pack.pack_id!r} != directory {child.name!r}")
                    lp = LoadedPack(pack, child, mtime, sig)
                    for w in pack.weeks:
                        for les in w.lessons:
                            lp.lessons[les.id] = (les, w.week)
                    self._cache[child.name] = lp
                    self.invalid.pop(child.name, None)
                except (ValueError, ValidationError, OSError) as e:
                    self._cache.pop(child.name, None)
                    self.invalid[child.name] = str(e)[:500]
                    log.warning("course pack %s invalid: %s", child.name, str(e)[:500])
        for gone in set(self._cache) - found:
            self._cache.pop(gone)
        for gone in set(self.invalid) - found:
            self.invalid.pop(gone)

    def packs(self) -> list[LoadedPack]:
        self.refresh()
        return [self._cache[k] for k in sorted(self._cache)]

    def get(self, pack_id: str) -> LoadedPack | None:
        if not PACK_ID_RE.match(pack_id):
            return None
        self.refresh()
        return self._cache.get(pack_id)

    def find_lesson(self, lesson_id: str, pack_id: str | None = None) -> tuple[LoadedPack, Lesson, int] | None:
        for lp in ([self.get(pack_id)] if pack_id else self.packs()):
            if lp and lesson_id in lp.lessons:
                les, week = lp.lessons[lesson_id]
                return lp, les, week
        return None

    def domain_ids(self) -> set[str]:
        ids: set[str] = set()
        for lp in self.packs():
            ids |= {d.id for d in lp.pack.domains}
        return ids or {d["id"] for d in DEFAULT_DOMAINS}

    def outfits(self) -> list[Outfit]:
        seen: dict[str, Outfit] = {}
        for lp in self.packs():
            for o in lp.pack.outfits:
                seen.setdefault(o.id, o)
        return sorted(seen.values(), key=lambda o: o.stars_required)


def lesson_summary(lp: LoadedPack, les: Lesson, week: int, order: int) -> dict[str, Any]:
    asset = les.src if les.kind in ("image", "video") else None
    exists = True
    if asset and not asset.startswith(("/", "http")):
        exists = (lp.root / asset).is_file()
    out: dict[str, Any] = {
        "id": les.id, "pack_id": lp.pack.pack_id, "title": les.title, "domain": les.domain,
        "kind": les.kind, "template": les.template, "week": week, "order": order,
        "placeholder": les.placeholder, "asset_exists": exists or les.placeholder,
    }
    if les.meta is not None:
        out["meta"] = compact_meta(les.meta)
    return out


RETIRED_LESSON_PREFIXES = ("island-hanzi", "speak-energy")
# 目标 #1151：全面移除启蒙岛早期体验关 / 试玩关（原 island 第 1 周「欢迎来到启蒙岛」5 节 + 第 2 周「通用模板试玩周」9 节，共 14 节）。
# 任何历史学习记录、旧链接、刷新状态恢复或外部 API 调用若仍引用这 14 个体验关 ID，
# 均自动平滑重定向至对应模块的友好正式第 1 关（绝不 404/白屏/报错，也不删改既有 KIDS_DB 历史记录）。
RETIRED_TRIAL_LESSON_REDIRECTS: dict[str, tuple[str, str]] = {
    # 原 Week 1「欢迎来到启蒙岛」（5 节演示体验关）
    "island-count": ("age-4-5", "w01-math-count"),
    "island-count-2": ("age-4-5", "w01-math-count"),
    "island-rainbow": ("age-4-5", "w05-science-lab"),
    "island-flower": ("age-4-5", "w01-science-rain"),
    "island-bobo": ("island", "speak-word-01"),
    # 原 Week 2「通用模板试玩周」（9 节模板试玩/体验关）
    "island-tpl-count-bond": ("age-4-5", "w01-math-count"),
    "island-tpl-pattern": ("age-4-5", "w04-math-pattern"),
    "island-tpl-flash": ("age-4-5", "w01-literacy-magic"),
    "island-ai-theater": ("age-4-5", "w03-story-ai"),
    "island-lab-rain": ("age-4-5", "w01-science-rain"),
    "island-lab-float": ("age-4-5", "w02-science-float"),
    "island-lab-color": ("age-4-5", "w05-science-color"),
    "island-tpl-maze": ("age-4-5", "w01-coding-maze"),
    "island-tpl-classify": ("age-4-5", "w04-coding-classify"),
}
RETIRED_ENERGY_KEYWORDS = (
    "对着麦克风吹气",
    "吹大彩虹泡泡",
    "吹转七彩小风车",
    "吹转小风车",
    "大声叫醒瞌睡小熊",
    "叫醒瞌睡小熊",
    "吹跑调皮小乌云",
    "吹跑小乌云",
    "魔法能量",
    "能量条",
)


def resolve_retired_trial_redirect(lesson_id: str | None) -> tuple[str, str] | None:
    """若 lesson_id 为已移除的旧体验关 ID，返回平滑重定向目标 (pack_id, lesson_id)；否则返回 None。"""
    key = str(lesson_id or "").strip()
    if not key:
        return None
    return RETIRED_TRIAL_LESSON_REDIRECTS.get(key) or RETIRED_TRIAL_LESSON_REDIRECTS.get(key.lower())


def is_retired_lesson_spec(
    *,
    lesson_id: str = "",
    title: str = "",
    template: str | None = None,
    args: dict[str, Any] | None = None,
    html: str | None = None,
) -> tuple[bool, str]:
    """判定已下线课程（旧版汉字找朋友、全部声控能量/吹气/大声喊能量条关卡与回合、目标 #1151 已移除的 14 节早期体验关）。"""
    lid = str(lesson_id or "").strip().lower()
    if lid in RETIRED_TRIAL_LESSON_REDIRECTS:
        return True, f"早期体验关 {lid} 已下线，请直接进入对应正式第 1 关"
    for prefix in RETIRED_LESSON_PREFIXES:
        if lid == prefix or lid.startswith(prefix + "-") or lid.startswith(prefix + "_"):
            return True, f"已下线旧关卡前缀 {prefix}"
    t_str = str(title or "")
    if "汉字找朋友" in t_str or (html and "汉字找朋友" in html):
        return True, "旧版「汉字找朋友」关卡已彻底下线"
    if isinstance(args, dict):
        rounds = args.get("rounds")
        if isinstance(rounds, list):
            for r in rounds:
                if not isinstance(r, dict):
                    continue
                if str(r.get("type") or "").strip().lower() == "energy":
                    return True, "声控能量/吹气/大声喊能量条回合已彻底下线"
                prompt = str(r.get("prompt") or "")
                if any(kw in prompt for kw in ("对着麦克风吹气", "把泡泡吹", "让小风车转", "让风车加速", "魔法能量", "能量条")):
                    return True, "声控吹气/能量回合已彻底下线"
    if template == "speak_quest" and any(kw in t_str for kw in RETIRED_ENERGY_KEYWORDS):
        return True, "声控能量/吹气关卡已彻底下线"
    return False, ""


def lesson_command(pack_id: str, les: Lesson) -> dict[str, Any]:
    """课程 -> 统一舞台指令（architecture §3.1 stage.show，附带课程元信息供前端同步防错记账）。"""
    cmd: dict[str, Any] = {
        "op": "stage.show",
        "kind": les.kind,
        "lesson_id": les.id,
        "lesson_title": les.title or les.id,
        "domain": les.domain,
        "pack_id": pack_id,
    }
    if les.kind == "template":
        cmd.update(template=les.template, args=les.args)
    elif les.kind == "html":
        cmd["html"] = les.html
    elif les.kind == "image":
        cmd.update(src=resolve_url(pack_id, les.src), caption=les.caption or "")
    elif les.kind == "video":
        cmd.update(src=resolve_url(pack_id, les.src), autoplay=True)
    else:
        cmd["scene"] = les.scene or "default"
    return cmd


def catalog(lp: LoadedPack) -> dict[str, Any]:
    weeks, by_domain = [], {d.id: [] for d in lp.pack.domains}
    for display_week, w in enumerate(sorted(lp.pack.weeks, key=lambda x: x.week), start=1):
        items = []
        for i, les in enumerate(w.lessons):
            s = lesson_summary(lp, les, w.week, i)
            if les.hanzi:
                s["hanzi"] = list(les.hanzi)
            items.append(s)
            by_domain[les.domain].append(les.id)
        w_out: dict[str, Any] = {"week": w.week, "display_week": display_week, "title": w.title, "lessons": items}
        w_extra = w.model_extra or {}
        for key in ("stage", "summary", "theme", "focus", "hanzi", "parent_tips"):
            if key in w_extra and w_extra[key] is not None:
                w_out[key] = w_extra[key]
        weeks.append(w_out)
    out: dict[str, Any] = {
        "pack_id": lp.pack.pack_id, "title": lp.pack.title, "description": lp.pack.description,
        "domains": [d.model_dump() for d in lp.pack.domains],
        "weeks": weeks, "by_domain": by_domain,
        "outfits": [o.model_dump() for o in lp.pack.outfits],
    }
    p_extra = lp.pack.model_extra or {}
    for key in ("age_range", "stages", "weekly_rhythm", "video_manifest"):
        if key in p_extra and p_extra[key] is not None:
            out[key] = p_extra[key]
    return out


def catalog_summary(lp: LoadedPack) -> dict[str, Any]:
    """极简课程目录摘要（目标 #737 弱网分层）：仅返回选课卡片必需的元数据，绝不携带大体积扩展/课件详情字段。"""
    weeks = []
    for display_week, w in enumerate(sorted(lp.pack.weeks, key=lambda x: x.week), start=1):
        items = [lesson_summary(lp, les, w.week, i) for i, les in enumerate(w.lessons)]
        w_out: dict[str, Any] = {"week": w.week, "display_week": display_week, "title": w.title, "lessons": items}
        w_extra = w.model_extra or {}
        if w_extra.get("stage") is not None:
            w_out["stage"] = w_extra["stage"]
        weeks.append(w_out)
    return {
        "pack_id": lp.pack.pack_id,
        "title": lp.pack.title,
        "description": lp.pack.description,
        "domains": [d.model_dump() for d in lp.pack.domains],
        "weeks": weeks,
        "outfits": [o.model_dump() for o in lp.pack.outfits],
    }
