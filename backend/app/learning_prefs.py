"""家长学习方向偏好与课程类别屏蔽引擎（目标 #971，数据驱动、全链路统一真相源）。

核心职责：
1. 100% 数据驱动读取 `knowledge_catalog.json` 权威课程类别清单（不写死孤立列表）；
2. 按孩子档案持久化三态偏好至 SQLite `profile_category_prefs`：
   - `prioritized`：重点多推（推荐显著加权优先）
   - `normal`：正常开放（默认，存量档案 0 迁移破坏）
   - `blocked`：完全屏蔽（选课目录隐藏、每日三关/通关推荐排除、直链/AI 导航温和拦截）
3. 强防呆校验：至少保留 1 个非屏蔽类别（全屏蔽拒绝），未知类别/非法模式明确报错；
4. 提供统一的课程类别解析、屏蔽过滤、重点多推排序与权重乘子工具函数，
   供选课目录、每日三关（daily_quest）、AI 助手（agent_lessons / agent_navigate / agent_state）
   以及通关后「3 选 1 选关」（兼容 #962）共同复用。
"""
from __future__ import annotations

import sqlite3
from typing import Any, Callable, Literal, TypeVar

from pydantic import BaseModel, Field

from .courses import CourseStore, Lesson, is_retired_lesson_spec
from .knowledge import KnowledgeCatalog, load_knowledge_catalog

PrefMode = Literal["prioritized", "normal", "blocked"]
VALID_MODES: tuple[str, ...] = ("prioritized", "normal", "blocked")

# 模板 -> 默认类别回退映射（仅用于缺少 meta.category 的旧动态课或 AI 裸模板导航）
TEMPLATE_CATEGORY_FALLBACK: dict[str, str] = {
    "count_bond": "math",
    "pattern_strip": "math",
    "stage_count": "math",
    "life_math_studio": "math",
    "word_problem_atelier": "math",
    "math_lab_g35": "math",
    "geometry_sandbox": "math",
    "data_chart_lab": "math",
    "place_value_100": "math",
    "hanzi_magic": "literacy",
    "hanzi_grade": "literacy",
    "flash_card": "literacy",
    "poetry_garden": "literacy",
    "sentence_builder": "literacy",
    "idiom_vocab_arena": "literacy",
    "reading_detective": "literacy",
    "pinyin_magic": "pinyin",
    "speak_quest": "language",
    "block_maze": "coding",
    "classify_lab": "ai_literacy",
    "ai_theater": "ai_literacy",
    "ai_detective": "ai_literacy",
    "ai_roleplay_world": "ai_literacy",
    "ai_magic_studio": "ai_literacy",
    "ai_brain_teaser": "ai_literacy",
    "ai_tutor_bot": "ai_literacy",
    "science_lab": "science",
    "english_phonics_lab": "english",
    "english_reader": "english",
}

DOMAIN_CATEGORY_FALLBACK: dict[str, str] = {
    "math": "math",
    "literacy": "literacy",
    "coding": "coding",
    "science": "science",
    "english": "english",
}

T = TypeVar("T")


class LearningPreferencesUpdateBody(BaseModel):
    modes: dict[str, PrefMode] = Field(default_factory=dict)
    reset_default: bool = False


def resolve_template_category(template: str | None, *, catalog: KnowledgeCatalog | None = None) -> str | None:
    """根据模板名称推导所属权威课程类别 ID（用于 AI 裸模板导航拦截）。"""
    tpl = str(template or "").strip()
    if not tpl:
        return None
    cat = catalog or load_knowledge_catalog()
    cid = TEMPLATE_CATEGORY_FALLBACK.get(tpl)
    if cid and cid in cat.category_map:
        return cid
    return None


def resolve_lesson_category(
    les: Lesson | dict[str, Any],
    *,
    pack_id: str | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> str:
    """确定性解析任意课程（静态/动态/识字大纲/字典摘要）的权威主类别 ID。"""
    cat = catalog or load_knowledge_catalog()
    cat_map = cat.category_map

    raw_cat: str | None = None
    domain = ""
    template = ""
    pk = pack_id or ""

    if isinstance(les, dict):
        meta = les.get("meta")
        if isinstance(meta, dict):
            raw_cat = meta.get("category")
        if not raw_cat:
            raw_cat = les.get("category")
        domain = str(les.get("domain") or "").strip()
        template = str(les.get("template") or "").strip()
        pk = pk or str(les.get("pack_id") or "").strip()
    else:
        if les.meta is not None and les.meta.category:
            raw_cat = les.meta.category
        domain = str(les.domain or "").strip()
        template = str(les.template or "").strip()

    if raw_cat and raw_cat in cat_map:
        return raw_cat
    if pk == "hanzi-curriculum" and "literacy" in cat_map:
        return "literacy"
    if pk == "pinyin" and "pinyin" in cat_map:
        return "pinyin"
    if pk == "english" and "english" in cat_map:
        return "english"
    tpl_cat = TEMPLATE_CATEGORY_FALLBACK.get(template)
    if tpl_cat and tpl_cat in cat_map:
        return tpl_cat
    dom_cat = DOMAIN_CATEGORY_FALLBACK.get(domain)
    if dom_cat and dom_cat in cat_map:
        return dom_cat
    if domain in cat_map:
        return domain
    return cat.categories[0].id if cat.categories else "math"


def count_lessons_by_category(
    courses: CourseStore | None,
    *,
    catalog: KnowledgeCatalog | None = None,
    include_hanzi_curriculum: bool = True,
) -> dict[str, int]:
    """统计每个权威类别下的实际可用课程数量（排除 sample 包与已下线课程）。"""
    cat = catalog or load_knowledge_catalog()
    counts: dict[str, int] = {c.id: 0 for c in cat.categories}
    if courses is not None:
        for lp in courses.packs():
            if lp.pack.pack_id == "sample":
                continue
            for w in lp.pack.weeks:
                for les in w.lessons:
                    retired, _ = is_retired_lesson_spec(
                        lesson_id=les.id,
                        title=les.title,
                        template=les.template,
                        args=les.args,
                        html=les.html,
                    )
                    if retired:
                        continue
                    cid = resolve_lesson_category(les, pack_id=lp.pack.pack_id, catalog=cat)
                    counts[cid] = counts.get(cid, 0) + 1
    if include_hanzi_curriculum and "literacy" in counts:
        from . import hanzi_bank

        idx = hanzi_bank.index_with_progress()
        counts["literacy"] += int(idx.get("total_units") or 0)
    return counts


def get_profile_preferences(
    conn: sqlite3.Connection,
    pid: int,
    *,
    courses: CourseStore | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> dict[str, Any]:
    """读取孩子档案的完整学习方向偏好设置（存量无记录档案默认全部 normal 正常开放）。"""
    cat = catalog or load_knowledge_catalog()
    rows = conn.execute(
        "SELECT category_id, mode, updated_at FROM profile_category_prefs WHERE profile_id=?",
        (pid,),
    ).fetchall()
    stored: dict[str, str] = {}
    latest_updated = ""
    for r in rows:
        cid = str(r["category_id"] or "")
        mode = str(r["mode"] or "normal")
        if cid in cat.category_map and mode in VALID_MODES:
            stored[cid] = mode
            ts = str(r["updated_at"] or "")
            if ts > latest_updated:
                latest_updated = ts

    lesson_counts = count_lessons_by_category(courses, catalog=cat) if courses is not None else {}

    categories_out: list[dict[str, Any]] = []
    modes: dict[str, str] = {}
    prioritized: list[str] = []
    prioritized_names: list[str] = []
    blocked: list[str] = []
    blocked_names: list[str] = []
    normal: list[str] = []

    for c in cat.categories:
        mode = stored.get(c.id, "normal")
        modes[c.id] = mode
        if mode == "prioritized":
            prioritized.append(c.id)
            prioritized_names.append(c.name)
        elif mode == "blocked":
            blocked.append(c.id)
            blocked_names.append(c.name)
        else:
            normal.append(c.id)
        item: dict[str, Any] = {
            "id": c.id,
            "name": c.name,
            "domain": c.domain,
            "description": c.description,
            "mode": mode,
        }
        if courses is not None:
            item["lesson_count"] = int(lesson_counts.get(c.id, 0))
        categories_out.append(item)

    return {
        "profile_id": pid,
        "categories": categories_out,
        "modes": modes,
        "prioritized": prioritized,
        "prioritized_names": prioritized_names,
        "blocked": blocked,
        "blocked_names": blocked_names,
        "normal": normal,
        "has_custom": bool(prioritized or blocked),
        "open_count": len(prioritized) + len(normal),
        "total_categories": len(cat.categories),
        "updated_at": latest_updated,
    }


def set_profile_preferences(
    conn: sqlite3.Connection,
    pid: int,
    modes_patch: dict[str, str],
    *,
    now: str,
    reset_default: bool = False,
    courses: CourseStore | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> dict[str, Any]:
    """校验并持久化孩子档案的学习方向偏好（防呆：至少保留 1 个非屏蔽类别）。"""
    cat = catalog or load_knowledge_catalog()
    valid_cat_ids = set(cat.category_map.keys())

    if reset_default:
        conn.execute("DELETE FROM profile_category_prefs WHERE profile_id=?", (pid,))
        conn.commit()
        return get_profile_preferences(conn, pid, courses=courses, catalog=cat)

    for raw_cid, raw_mode in (modes_patch or {}).items():
        cid = str(raw_cid or "").strip()
        mode = str(raw_mode or "").strip()
        if cid not in valid_cat_ids:
            raise ValueError(f"unknown_category:{cid}")
        if mode not in VALID_MODES:
            raise ValueError(f"invalid_mode:{mode}")

    cur = get_profile_preferences(conn, pid, courses=None, catalog=cat)
    merged: dict[str, str] = dict(cur["modes"])
    for raw_cid, raw_mode in (modes_patch or {}).items():
        merged[str(raw_cid).strip()] = str(raw_mode).strip()

    open_cats = [cid for cid, m in merged.items() if m != "blocked"]
    if len(open_cats) < 1:
        raise ValueError("at_least_one_open_category")

    # 仅持久化非默认（prioritized / blocked）记录，确保未来新增类别天然默认 normal
    conn.execute("DELETE FROM profile_category_prefs WHERE profile_id=?", (pid,))
    for cid, mode in sorted(merged.items()):
        if mode != "normal":
            conn.execute(
                "INSERT INTO profile_category_prefs(profile_id, category_id, mode, updated_at) VALUES (?,?,?,?)",
                (pid, cid, mode, now),
            )
    conn.commit()
    return get_profile_preferences(conn, pid, courses=courses, catalog=cat)


def is_category_blocked(category_id: str, prefs: dict[str, Any] | None) -> bool:
    if not prefs:
        return False
    return category_id in set(prefs.get("blocked") or ())


def is_category_prioritized(category_id: str, prefs: dict[str, Any] | None) -> bool:
    if not prefs:
        return False
    return category_id in set(prefs.get("prioritized") or ())


def is_lesson_blocked(
    les: Lesson | dict[str, Any],
    prefs: dict[str, Any] | None,
    *,
    pack_id: str | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> tuple[bool, str, str]:
    """判定课程是否被家长屏蔽，返回 (blocked, category_id, category_name)。"""
    cat = catalog or load_knowledge_catalog()
    cid = resolve_lesson_category(les, pack_id=pack_id, catalog=cat)
    c_obj = cat.category_map.get(cid)
    cname = c_obj.name if c_obj else cid
    return is_category_blocked(cid, prefs), cid, cname


def preference_priority_rank(
    les: Lesson | dict[str, Any],
    prefs: dict[str, Any] | None,
    *,
    pack_id: str | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> int:
    """推荐排序优先级：0 = 重点多推（prioritized），1 = 正常开放（normal），2 = 已屏蔽（blocked）。"""
    if not prefs:
        return 1
    cid = resolve_lesson_category(les, pack_id=pack_id, catalog=catalog)
    if cid in set(prefs.get("blocked") or ()):
        return 2
    if cid in set(prefs.get("prioritized") or ()):
        return 0
    return 1


def preference_weight_multiplier(
    les: Lesson | dict[str, Any],
    prefs: dict[str, Any] | None,
    *,
    pack_id: str | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> float:
    """推荐打分乘子（供每日三关、通关 3 选 1 兼容 #962 等推荐引擎统一复用）：
    - prioritized -> 3.0（显著加权优先推荐）
    - normal      -> 1.0
    - blocked     -> 0.0（严格排除）
    """
    rank = preference_priority_rank(les, prefs, pack_id=pack_id, catalog=catalog)
    if rank == 0:
        return 3.0
    if rank == 2:
        return 0.0
    return 1.0


def filter_lessons_by_prefs(
    items: list[T],
    prefs: dict[str, Any] | None,
    *,
    lesson_getter: Callable[[T], Lesson | dict[str, Any]] | None = None,
    pack_getter: Callable[[T], str | None] | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> list[T]:
    """通用课程列表屏蔽过滤器（严格剔除所有 blocked 类别）。"""
    if not prefs or not prefs.get("blocked"):
        return list(items)
    cat = catalog or load_knowledge_catalog()
    blocked_set = set(prefs.get("blocked") or ())
    out: list[T] = []
    for it in items:
        les = lesson_getter(it) if lesson_getter else it  # type: ignore[assignment]
        pk = pack_getter(it) if pack_getter else None
        cid = resolve_lesson_category(les, pack_id=pk, catalog=cat)
        if cid not in blocked_set:
            out.append(it)
    return out


def filter_and_rank_recommendations(
    items: list[T],
    prefs: dict[str, Any] | None,
    *,
    lesson_getter: Callable[[T], Lesson | dict[str, Any]] | None = None,
    pack_getter: Callable[[T], str | None] | None = None,
    catalog: KnowledgeCatalog | None = None,
) -> list[T]:
    """通用推荐过滤 + 重点多推稳定前置排序（供 #962 通关 3 选 1、agent_lessons 等复用）。"""
    cat = catalog or load_knowledge_catalog()
    allowed = filter_lessons_by_prefs(
        items, prefs, lesson_getter=lesson_getter, pack_getter=pack_getter, catalog=cat
    )
    if not prefs or not prefs.get("prioritized"):
        return allowed
    prioritized_set = set(prefs.get("prioritized") or ())
    return sorted(
        allowed,
        key=lambda it: 0
        if resolve_lesson_category(
            lesson_getter(it) if lesson_getter else it,  # type: ignore[arg-type]
            pack_id=pack_getter(it) if pack_getter else None,
            catalog=cat,
        )
        in prioritized_set
        else 1,
    )


def filter_catalog_by_prefs(
    catalog_data: dict[str, Any],
    prefs: dict[str, Any] | None,
    *,
    catalog: KnowledgeCatalog | None = None,
) -> dict[str, Any]:
    """按家长学习方向偏好过滤课程目录响应：彻底移除已屏蔽课程与空周次/空领域，标注重点多推课程。"""
    cat = catalog or load_knowledge_catalog()
    blocked_set = set((prefs or {}).get("blocked") or ())
    prioritized_set = set((prefs or {}).get("prioritized") or ())
    pack_id = str(catalog_data.get("pack_id") or "")

    out = dict(catalog_data)
    new_weeks: list[dict[str, Any]] = []
    used_domains: set[str] = set()
    by_domain: dict[str, list[str]] = {}
    filtered_out_count = 0

    for w in catalog_data.get("weeks") or []:
        kept_lessons: list[dict[str, Any]] = []
        for les in w.get("lessons") or []:
            cid = resolve_lesson_category(les, pack_id=pack_id, catalog=cat)
            if cid in blocked_set:
                filtered_out_count += 1
                continue
            item = dict(les)
            if cid in prioritized_set:
                item["prioritized"] = True
            kept_lessons.append(item)
            dom = str(item.get("domain") or "")
            if dom:
                used_domains.add(dom)
                by_domain.setdefault(dom, []).append(str(item.get("id") or ""))
        if kept_lessons:
            w_copy = dict(w)
            w_copy["lessons"] = kept_lessons
            new_weeks.append(w_copy)

    out["weeks"] = new_weeks
    if "domains" in catalog_data:
        out["domains"] = [d for d in catalog_data.get("domains") or [] if d.get("id") in used_domains]
    if "by_domain" in catalog_data:
        out["by_domain"] = by_domain
    out["learning_preferences"] = {
        "prioritized": list((prefs or {}).get("prioritized") or ()),
        "blocked": list((prefs or {}).get("blocked") or ()),
        "filtered_out_count": filtered_out_count,
    }
    return out


def compact_agent_preferences(
    conn: sqlite3.Connection,
    pid: int,
    *,
    catalog: KnowledgeCatalog | None = None,
) -> dict[str, Any]:
    """供 /api/agent/state Pull 返回的极简家长学习方向偏好摘要（严格精简，避免膨胀状态体）。"""
    p = get_profile_preferences(conn, pid, courses=None, catalog=catalog)
    return {
        "prioritized": p["prioritized"],
        "prioritized_names": p["prioritized_names"],
        "blocked": p["blocked"],
        "blocked_names": p["blocked_names"],
        "has_custom": p["has_custom"],
    }


def blocked_navigation_detail(category_id: str, category_name: str) -> dict[str, Any]:
    """生成直链/AI 导航被家长屏蔽拦截时的统一友好响应体。"""
    return {
        "error": "category_blocked",
        "category": category_id,
        "category_name": category_name,
        "message": f"爸爸妈妈暂时没有开放「{category_name}」哦，我们去玩其他好玩的小游戏吧！",
        "correction_hint": (
            f"课程类别 {category_id!r}（{category_name}）已被家长完全屏蔽，禁止推荐或导航进入；"
            "请先调用 get_stage_state 查看 learning_preferences，优先从 prioritized 或开放类别中调用 list_lessons 选课。"
        ),
    }
