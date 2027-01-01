"""每日 5 分钟探险主线 + 错题智能变式巩固闭环调度引擎（目标 #925，零新增费用）。

核心职责：
1. 盘活既有与新增 wrong_items(resolved=0) -> 幂等同步进 wrong_review_queue（Leitner 1→3→7 天间隔复习箱）；
2. 确定性生成并持久化当日 3 关探险（daily_quests）：
   - 槽 0：错题变身小怪兽（优先 6 大变式模板到期未攻克错题）或无错题时的轻松热身关；
   - 槽 1：今日新发现（S/A 级王牌未通关课，结合家长本周叮嘱关键词温和加权）；
   - 槽 2：惊喜彩蛋关（趣味互动/共创/开口/规律 S/A 级课）；
   绝不推荐 C 级老模板或已下线课程，全部 3 槽严格保证 kind='template'。
3. 单槽换一换（reroll_slot）、3/3 每日小岛宝箱（open_chest，纯视觉印章/装饰奖励不通胀星星）；
4. 通关联动（record_quest_completion）：点亮今日槽位进度，并在错题变式关零错独立通关时推进 Leitner 箱级，
   连续 2 次独立过关自动标记 status='mastered' 且同步置 wrong_items.resolved=1；
5. 为 /api/agent/state 提供 <300 字节精简 Pull 摘要（严格遵循 #917 准则）。
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from datetime import date, timedelta
from typing import Any

from .courses import (
    CourseStore,
    Lesson,
    LoadedPack,
    is_retired_lesson_spec,
    is_subtraction_or_reverse_bond_lesson,
)
from . import learning_prefs, scoring
from .variant_gen import SUPPORTED_VARIANT_TEMPLATES, generate_variant_args

log = logging.getLogger("kids.daily_quest")

# C 级老旧/测试模板严禁进入今日 3 关探险推荐
BLOCKED_TEMPLATES: frozenset[str] = frozenset({
    "stage_count",
    "story_theater",
    "sample_tap",
    "flash_card",
})

# S/A 级王牌模板分层池（对齐 docs/product/v2-evolution-roadmap.md）
WARMUP_TEMPLATES: tuple[str, ...] = ("count_bond", "pattern_strip", "life_math_studio", "hanzi_magic")
EXPLORE_TEMPLATES: tuple[str, ...] = (
    "science_lab",
    "block_maze",
    "count_bond",
    "hanzi_magic",
    "life_math_studio",
    "sentence_builder",
    "word_problem_atelier",
    "geometry_sandbox",
)
BONUS_TEMPLATES: tuple[str, ...] = (
    "ai_brain_teaser",
    "ai_magic_studio",
    "ai_roleplay_world",
    "ai_detective",
    "ai_theater",
    "ai_tutor_bot",
    "speak_quest",
    "pattern_strip",
    "classify_lab",
    "poetry_garden",
    "science_lab",
    "hanzi_magic",
)

# Leitner 间隔天数：箱 1 -> +1 天，箱 2 -> +3 天，箱 3 -> +7 天
LEITNER_INTERVALS_DAYS: dict[int, int] = {1: 1, 2: 3, 3: 7}

# 每日小岛宝箱视觉印章/装饰奖励池（不突破每日星星配额上限）
CHEST_REWARDS: tuple[dict[str, str], ...] = (
    {"stamp_id": "compass_gold", "title": "金色探险罗盘", "icon": "compass", "desc": "小岛探险家专属印章，照亮下一段冒险小路！"},
    {"stamp_id": "dino_badge", "title": "小恐龙勇敢徽章", "icon": "dino", "desc": "送给坚持走完 3 关的勇敢小探险家！"},
    {"stamp_id": "rainbow_balloon", "title": "彩虹云朵热气球", "icon": "balloon", "desc": "小岛天空飘起一只五彩热气球！"},
    {"stamp_id": "star_shell", "title": "星光海螺贝壳", "icon": "shell", "desc": "听一听，海螺里藏着波波的鼓掌声！"},
    {"stamp_id": "owl_lantern", "title": "猫头鹰智慧灯笼", "icon": "lantern", "desc": "点亮森林里的智慧小灯笼！"},
    {"stamp_id": "rocket_flag", "title": "星空火箭小旗帜", "icon": "rocket", "desc": "插在启蒙岛山顶的探险纪念旗！"},
    {"stamp_id": "butterfly_crown", "title": "花朵蝴蝶小花环", "icon": "flower", "desc": "草地上飞来一群为你庆祝的小蝴蝶！"},
    {"stamp_id": "crystal_prism", "title": "阳光彩虹三棱镜", "icon": "prism", "desc": "把今天的坚持变成一道七彩虹！"},
)

_PARENT_NOTE_DOMAIN_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("math", ("数数", "数学", "加减", "算术", "钟表", "图形", "排队", "乘法", "分数", "规律")),
    ("literacy", ("识字", "汉字", "拼音", "古诗", "造句", "阅读", "成语", "说话", "英语", "单词")),
    ("coding", ("编程", "迷宫", "积木", "逻辑", "代码", "ai", "人工智能")),
    ("science", ("科学", "实验", "自然", "动物", "恐龙", "物理", "地球", "植物", "习惯")),
)


def _det_int(key: str) -> int:
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:12], 16)


def _add_days(day_str: str, delta: int) -> str:
    return (date.fromisoformat(day_str) + timedelta(days=delta)).isoformat()


# 底座测试样例包严禁进入日常 3 关探险推荐
EXCLUDED_QUEST_PACKS: frozenset[str] = frozenset({"sample"})

# 学段适龄分层集合（对齐 curriculum/master-syllabus.json stage_codes）
PRESCHOOL_STAGE_CODES: frozenset[str] = frozenset({"preschool_3_4", "preschool_4_5"})
GRADE1_2_STAGE_CODES: frozenset[str] = frozenset({
    "preschool_5_6",
    "grade1_up",
    "grade1_down",
    "grade2_up",
    "grade2_down",
})
GRADE3_5_STAGE_CODES: frozenset[str] = frozenset({
    "grade3_up",
    "grade3_down",
    "grade4_up",
    "grade4_down",
    "grade5_up",
    "grade5_down",
})
PRIMARY_ABOVE_PRESCHOOL_STAGES: frozenset[str] = frozenset({
    "grade1_down",
    "grade2_up",
    "grade2_down",
    "grade3_up",
    "grade3_down",
    "grade4_up",
    "grade4_down",
    "grade5_up",
    "grade5_down",
})
_PARENT_NOTE_GRADE3_5_HINTS: tuple[str, ...] = ("三年级", "四年级", "五年级", "小数", "分数", "电路", "几何展开", "概率")
_PARENT_NOTE_GRADE1_2_HINTS: tuple[str, ...] = ("一年级", "二年级", "竖式", "乘法", "除法", "百以内")
_AGE_RANGE_RE = re.compile(r"(\d+)")


def _parse_min_age(age_range: str | None) -> int | None:
    if not age_range:
        return None
    m = _AGE_RANGE_RE.search(str(age_range))
    return int(m.group(1)) if m else None


def _is_lesson_age_4_5(pack_id: str, les: Lesson) -> bool:
    """判定课程是否适合 4~5 岁学龄前启蒙档：严禁混入小学一年级下及以上高龄课程与 sample 包。"""
    if pack_id in EXCLUDED_QUEST_PACKS:
        return False
    meta = les.meta
    if meta is None:
        return pack_id == "age-4-5"
    sc = set(meta.stage_codes or [])
    if sc & PRIMARY_ABOVE_PRESCHOOL_STAGES:
        return False
    min_age = _parse_min_age(meta.age_range)
    if min_age is not None and min_age > 5:
        return False
    return bool(sc & PRESCHOOL_STAGE_CODES)


def _resolve_age_tier(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    *,
    pack_id: str | None = None,
) -> str:
    """按显式 pack_id、档案难度、家长叮嘱与历史作答学段推断每日探险适龄档位。"""
    if pack_id == "age-4-5":
        return "age_4_5"

    diff = str(profile["difficulty"] or "normal").strip().lower()
    if diff == "easy":
        return "age_4_5"

    note = str(profile["parent_note"] or "").strip()
    if note:
        if any(kw in note for kw in _PARENT_NOTE_GRADE3_5_HINTS):
            return "grade_3_5"
        if any(kw in note for kw in _PARENT_NOTE_GRADE1_2_HINTS):
            return "grade_1_2"

    # 若档案已有小学中高年级真实作答历史，按其最高参与学段平滑升级
    pid = int(profile["id"])
    hist_rows = conn.execute(
        "SELECT DISTINCT lesson_id, pack_id FROM results "
        "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0",
        (pid,),
    ).fetchall()
    has_g35 = False
    has_g12 = False
    for hr in hist_rows:
        found = courses.find_lesson(str(hr["lesson_id"]), str(hr["pack_id"] or "") or None) or courses.find_lesson(str(hr["lesson_id"]))
        if not found:
            continue
        meta = found[1].meta
        sc = set(meta.stage_codes or []) if meta else set()
        if sc & GRADE3_5_STAGE_CODES:
            has_g35 = True
            break
        if sc & {"grade1_down", "grade2_up", "grade2_down"}:
            has_g12 = True
    if has_g35:
        return "grade_3_5"
    if has_g12 or diff == "hard":
        return "grade_1_2"
    return "age_4_5"


def _filter_playable_by_age_tier(
    playable: list[tuple[str, Lesson, int]],
    age_tier: str,
    *,
    pack_id: str | None = None,
) -> list[tuple[str, Lesson, int]]:
    """按适龄档位（及可选显式 pack_id）过滤候选课池，防止低龄新档跨龄抽到小学题。"""
    non_sample = [item for item in playable if item[0] not in EXCLUDED_QUEST_PACKS]
    base = non_sample or playable

    if pack_id == "age-4-5":
        strict_pack = [item for item in base if item[0] == "age-4-5" and _is_lesson_age_4_5(item[0], item[1])]
        if strict_pack:
            return strict_pack
        pack_only = [item for item in base if item[0] == "age-4-5"]
        if pack_only:
            return pack_only

    if pack_id and pack_id not in EXCLUDED_QUEST_PACKS:
        explicit = [item for item in base if item[0] == pack_id]
        if explicit:
            if age_tier == "age_4_5":
                explicit_45 = [item for item in explicit if _is_lesson_age_4_5(item[0], item[1])]
                if explicit_45:
                    return explicit_45
            return explicit

    if age_tier == "age_4_5":
        age45 = [item for item in base if _is_lesson_age_4_5(item[0], item[1])]
        if age45:
            return age45
    elif age_tier == "grade_1_2":
        g12 = [
            item for item in base
            if not (item[1].meta and set(item[1].meta.stage_codes or []) & GRADE3_5_STAGE_CODES)
        ]
        if g12:
            return g12
    elif age_tier == "grade_3_5":
        g35 = [
            item for item in base
            if item[1].meta and (set(item[1].meta.stage_codes or []) & GRADE3_5_STAGE_CODES)
        ]
        if g35:
            return g35

    return base


def _iter_playable_lessons(courses: CourseStore, *, exclude_subtraction: bool = True) -> list[tuple[str, Lesson, int]]:
    out: list[tuple[str, Lesson, int]] = []
    for lp in courses.packs():
        if lp.pack.pack_id in EXCLUDED_QUEST_PACKS:
            continue
        for w in sorted(lp.pack.weeks, key=lambda x: x.week):
            for les in w.lessons:
                if les.kind != "template" or not les.template:
                    continue
                if les.template in BLOCKED_TEMPLATES:
                    continue
                retired, _ = is_retired_lesson_spec(
                    lesson_id=les.id,
                    title=les.title,
                    template=les.template,
                    args=les.args,
                    html=les.html,
                )
                if retired:
                    continue
                if exclude_subtraction and is_subtraction_or_reverse_bond_lesson(les)[0]:
                    continue
                out.append((lp.pack.pack_id, les, w.week))
    return out


def _detect_note_domains(parent_note: str) -> set[str]:
    text = str(parent_note or "").strip().lower()
    if not text:
        return set()
    hits: set[str] = set()
    for dom, kws in _PARENT_NOTE_DOMAIN_HINTS:
        if any(kw in text for kw in kws):
            hits.add(dom)
    return hits


def sync_wrong_review_queue(
    conn: sqlite3.Connection,
    pid: int,
    courses: CourseStore,
    today: str,
    now: str,
) -> dict[str, int]:
    """幂等把 wrong_items(resolved=0) 同步进 wrong_review_queue，盘活老库历史错题与新产生错题。"""
    unresolved_rows = conn.execute(
        "SELECT w.lesson_id, MAX(w.id) AS latest_wid, MAX(w.domain) AS domain, "
        "MAX(COALESCE(r.pack_id, '')) AS pack_id, MAX(COALESCE(r.template, '')) AS template, "
        "COUNT(*) AS item_count "
        "FROM wrong_items w LEFT JOIN results r ON r.id = w.result_id "
        "WHERE w.profile_id=? AND w.resolved=0 "
        "GROUP BY w.lesson_id "
        "ORDER BY MAX(w.id) DESC",
        (pid,),
    ).fetchall()

    existing = {
        r["lesson_id"]: r
        for r in conn.execute(
            "SELECT * FROM wrong_review_queue WHERE profile_id=?",
            (pid,),
        ).fetchall()
    }

    active_lessons: set[str] = set()
    inserted_or_reactivated = 0
    for r in unresolved_rows:
        lid = str(r["lesson_id"])
        active_lessons.add(lid)
        pack_id = str(r["pack_id"] or "")
        tpl = str(r["template"] or "")
        domain = str(r["domain"] or "math")
        found = courses.find_lesson(lid, pack_id or None) or courses.find_lesson(lid)
        if found:
            lp, les, _ = found
            pack_id = lp.pack.pack_id
            tpl = les.template or tpl
            domain = les.domain or domain

        prev = existing.get(lid)
        if prev is None:
            conn.execute(
                "INSERT INTO wrong_review_queue("
                "profile_id, wrong_item_id, pack_id, lesson_id, domain, template, skill_tag, "
                "box_level, clean_streak, next_review_day, variant_seed, status, last_reviewed_at, created_at, updated_at"
                ") VALUES (?,?,?,?,?,?,?,1,0,?,1,'pending','',?,?)",
                (pid, int(r["latest_wid"]), pack_id, lid, domain, tpl, lid, today, now, now),
            )
            inserted_or_reactivated += 1
        else:
            # 若原先已 mastered 或新产生更晚的 wrong_item_id，则重新激活为待复习
            prev_wid = int(prev["wrong_item_id"] or 0)
            latest_wid = int(r["latest_wid"])
            if prev["status"] != "pending" or latest_wid > prev_wid:
                next_seed = int(prev["variant_seed"] or 1) + (1 if latest_wid > prev_wid else 0)
                conn.execute(
                    "UPDATE wrong_review_queue SET wrong_item_id=?, pack_id=?, domain=?, template=?, "
                    "box_level=1, clean_streak=0, next_review_day=?, variant_seed=?, status='pending', updated_at=? "
                    "WHERE id=?",
                    (latest_wid, pack_id or prev["pack_id"], domain, tpl or prev["template"], today, next_seed, now, prev["id"]),
                )
                inserted_or_reactivated += 1

    # 若外部常规游玩已把某些课全部 wrong_items 标为 resolved=1，同步把对应 queue 行收口为 mastered
    for lid, prev in existing.items():
        if prev["status"] == "pending" and lid not in active_lessons:
            conn.execute(
                "UPDATE wrong_review_queue SET status='mastered', updated_at=? WHERE id=?",
                (now, prev["id"]),
            )

    if inserted_or_reactivated or any(prev["status"] == "pending" and lid not in active_lessons for lid, prev in existing.items()):
        conn.commit()

    pending_wrong_items = int(
        conn.execute(
            "SELECT COUNT(*) FROM wrong_items WHERE profile_id=? AND resolved=0",
            (pid,),
        ).fetchone()[0]
    )
    due_lessons = int(
        conn.execute(
            "SELECT COUNT(*) FROM wrong_review_queue WHERE profile_id=? AND status='pending' AND next_review_day<=?",
            (pid, today),
        ).fetchone()[0]
    )
    pending_lessons = int(
        conn.execute(
            "SELECT COUNT(*) FROM wrong_review_queue WHERE profile_id=? AND status='pending'",
            (pid,),
        ).fetchone()[0]
    )
    mastered_lessons = int(
        conn.execute(
            "SELECT COUNT(*) FROM wrong_review_queue WHERE profile_id=? AND status='mastered'",
            (pid,),
        ).fetchone()[0]
    )
    return {
        "pending_wrong_count": pending_wrong_items,
        "due_wrong_count": due_lessons,
        "pending_wrong_lessons": pending_lessons,
        "mastered_wrong_count": mastered_lessons,
    }


def _filter_playable_by_prefs_and_age(
    all_playable: list[tuple[str, Lesson, int]],
    age_tier: str,
    prefs: dict[str, Any] | None,
    *,
    pack_id: str | None = None,
) -> list[tuple[str, Lesson, int]]:
    """先严格排除家长完全屏蔽类别，再按适龄档位筛选；若适龄池不足 3 课则仅从非屏蔽全池补足，绝不泄露已屏蔽类别。"""
    non_blocked = learning_prefs.filter_lessons_by_prefs(
        all_playable,
        prefs,
        lesson_getter=lambda x: x[1],
        pack_getter=lambda x: x[0],
    )
    if not non_blocked:
        return []
    tier_pool = _filter_playable_by_age_tier(non_blocked, age_tier, pack_id=pack_id)
    # 若存在重点多推类别，确保该重点类别下的非屏蔽课也进入候选池（例如英语/拼音等低龄课较少但家长明确要求重点多推时）
    prioritized = set((prefs or {}).get("prioritized") or ())
    if prioritized:
        tier_ids = {(pk, les.id) for pk, les, _ in tier_pool}
        has_prio_in_tier = any(
            learning_prefs.resolve_lesson_category(les, pack_id=pk) in prioritized
            for pk, les, _ in tier_pool
        )
        if not has_prio_in_tier:
            extra_prio = [
                item for item in non_blocked
                if (item[0], item[1].id) not in tier_ids
                and learning_prefs.resolve_lesson_category(item[1], pack_id=item[0]) in prioritized
            ]
            if extra_prio:
                tier_pool = list(tier_pool) + extra_prio
    if len(tier_pool) >= 3 or len(tier_pool) >= len(non_blocked):
        return tier_pool
    seen = {(pk, les.id) for pk, les, _ in tier_pool}
    padded = list(tier_pool)
    for item in non_blocked:
        if (item[0], item[1].id) not in seen:
            padded.append(item)
            seen.add((item[0], item[1].id))
    return padded


def _pick_wrong_review_candidate(
    conn: sqlite3.Connection,
    pid: int,
    courses: CourseStore,
    today: str,
    *,
    exclude_lesson_ids: set[str] | None = None,
    prefs: dict[str, Any] | None = None,
) -> tuple[sqlite3.Row, LoadedPack, Lesson] | None:
    excluded = exclude_lesson_ids or set()
    rows = conn.execute(
        "SELECT * FROM wrong_review_queue WHERE profile_id=? AND status='pending' "
        "ORDER BY CASE WHEN next_review_day <= ? THEN 0 ELSE 1 END ASC, "
        "box_level ASC, next_review_day ASC, id ASC",
        (pid, today),
    ).fetchall()

    # 优先挑选支持 6 大变式引擎且可玩的模板课（严格跳过已屏蔽类别，优先重点多推类别）
    best_variant: tuple[int, sqlite3.Row, LoadedPack, Lesson] | None = None
    best_fallback: tuple[int, sqlite3.Row, LoadedPack, Lesson] | None = None
    for row in rows:
        lid = str(row["lesson_id"])
        if lid in excluded:
            continue
        found = courses.find_lesson(lid, row["pack_id"] or None) or courses.find_lesson(lid)
        if not found:
            continue
        lp, les, _ = found
        if les.kind != "template" or not les.template or les.template in BLOCKED_TEMPLATES:
            continue
        retired, _ = is_retired_lesson_spec(
            lesson_id=les.id, title=les.title, template=les.template, args=les.args, html=les.html
        )
        if retired:
            continue
        if is_subtraction_or_reverse_bond_lesson(les)[0]:
            continue
        blocked, _, _ = learning_prefs.is_lesson_blocked(les, prefs, pack_id=lp.pack.pack_id)
        if blocked:
            continue
        prank = learning_prefs.preference_priority_rank(les, prefs, pack_id=lp.pack.pack_id)
        if les.template in SUPPORTED_VARIANT_TEMPLATES:
            if best_variant is None or prank < best_variant[0]:
                best_variant = (prank, row, lp, les)
                if prank == 0:
                    return row, lp, les
        elif best_fallback is None or prank < best_fallback[0]:
            best_fallback = (prank, row, lp, les)
    if best_variant is not None:
        return best_variant[1], best_variant[2], best_variant[3]
    if best_fallback is not None:
        return best_fallback[1], best_fallback[2], best_fallback[3]
    return None


def _pick_from_pool(
    playable: list[tuple[str, Lesson, int]],
    *,
    preferred_templates: tuple[str, ...],
    cleared_ids: set[str],
    exclude_ids: set[str],
    preferred_domains: set[str],
    avoid_domains: set[str],
    seed_key: str,
    prefer_l1_warmup: bool = False,
    prefs: dict[str, Any] | None = None,
    avoid_categories: set[str] | None = None,
) -> tuple[str, Lesson, int]:
    pool = [item for item in playable if item[1].id not in exclude_ids]
    if not pool:
        pool = list(playable)

    tpl_rank = {t: i for i, t in enumerate(preferred_templates)}
    has_prioritized = bool(prefs and prefs.get("prioritized"))
    avoid_cats = avoid_categories or set()

    def _score(item: tuple[str, Lesson, int]) -> tuple[int, ...]:
        pk, les, wk = item
        in_pref_tpl = 0 if les.template in tpl_rank else 1
        t_pos = tpl_rank.get(les.template or "", 99)
        unplayed = 0 if les.id not in cleared_ids else 1
        dom_pref = 0 if (preferred_domains and les.domain in preferred_domains) else 1
        dom_div = 0 if (les.domain not in avoid_domains) else 1
        # 热身关优先 L1 入门级且优先 age-4-5 主启蒙包，确保低龄上手友好
        diff_code = (les.meta.difficulty if les.meta else None) or ""
        warmup_pref = 0
        if prefer_l1_warmup:
            warmup_pref = (0 if diff_code == "L1" else 1) * 2 + (0 if pk == "age-4-5" else 1)
        tie = _det_int(f"{seed_key}:{pk}:{les.id}") % 10000
        if has_prioritized:
            pref_rank = learning_prefs.preference_priority_rank(les, prefs, pack_id=pk)
            cat_id = learning_prefs.resolve_lesson_category(les, pack_id=pk)
            cat_div = 0 if (cat_id not in avoid_cats) else 1
            return (pref_rank, cat_div, in_pref_tpl, warmup_pref, unplayed, dom_pref, dom_div, t_pos * 10000 + tie)
        return (in_pref_tpl, warmup_pref, unplayed, dom_pref, dom_div, t_pos * 10000 + tie)

    pool.sort(key=_score)
    return pool[0]


def _make_review_slot(
    row: sqlite3.Row,
    lp: LoadedPack,
    les: Lesson,
    *,
    reroll_count: int = 0,
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    seed = max(1, int(row["variant_seed"] or 1))
    _, vmeta = generate_variant_args(les.template, les.args, seed=seed, lesson_title=les.title)
    cat_id = learning_prefs.resolve_lesson_category(les, pack_id=lp.pack.pack_id)
    return {
        "slot_index": 0,
        "role": "review",
        "badge": "错题小怪兽",
        "subtitle": vmeta["summary"],
        "pack_id": lp.pack.pack_id,
        "lesson_id": les.id,
        "title": les.title or les.id,
        "domain": les.domain,
        "category": cat_id,
        "prioritized": learning_prefs.is_category_prioritized(cat_id, prefs),
        "template": les.template or "",
        "kind": "template",
        "est_minutes": 2,
        "is_wrong_review": True,
        "wrong_review_id": int(row["id"]),
        "box_level": int(row["box_level"] or 1),
        "clean_streak": int(row["clean_streak"] or 0),
        "variant_seed": seed,
        "variant_applied": bool(vmeta["applied"]),
        "variant_summary": vmeta["summary"],
        "reroll_count": reroll_count,
    }


def _make_regular_slot(
    slot_index: int,
    role: str,
    pack_id: str,
    les: Lesson,
    *,
    reroll_count: int = 0,
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if role == "warmup":
        badge = "热身出发"
        subtitle = "轻松热热身，唤醒冒险小脑袋！"
        est = 1
    elif role == "explore":
        badge = "今日新发现"
        subtitle = "解锁一个新本领，看看今天有什么好玩！"
        est = 2
    else:
        badge = "惊喜彩蛋"
        subtitle = "好玩彩蛋关，通关就能开小岛宝箱！"
        est = 2
    cat_id = learning_prefs.resolve_lesson_category(les, pack_id=pack_id)
    return {
        "slot_index": slot_index,
        "role": role,
        "badge": badge,
        "subtitle": subtitle,
        "pack_id": pack_id,
        "lesson_id": les.id,
        "title": les.title or les.id,
        "domain": les.domain,
        "category": cat_id,
        "prioritized": learning_prefs.is_category_prioritized(cat_id, prefs),
        "template": les.template or "",
        "kind": "template",
        "est_minutes": est,
        "is_wrong_review": False,
        "wrong_review_id": None,
        "box_level": None,
        "clean_streak": None,
        "variant_seed": 0,
        "variant_applied": False,
        "variant_summary": "",
        "reroll_count": reroll_count,
    }


def _slot_is_blocked(slot: dict[str, Any], courses: CourseStore, prefs: dict[str, Any] | None) -> bool:
    lid = str(slot.get("lesson_id") or "")
    pk = str(slot.get("pack_id") or "") or None
    found = courses.find_lesson(lid, pk) or courses.find_lesson(lid)
    if found and is_subtraction_or_reverse_bond_lesson(found[1])[0]:
        return True
    if not found and is_subtraction_or_reverse_bond_lesson(slot)[0]:
        return True
    if not prefs or not prefs.get("blocked"):
        return False
    if found:
        blocked, _, _ = learning_prefs.is_lesson_blocked(found[1], prefs, pack_id=found[0].pack.pack_id)
        return blocked
    blocked, _, _ = learning_prefs.is_lesson_blocked(slot, prefs, pack_id=pk)
    return blocked


def _build_initial_slots(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    *,
    pack_id: str | None = None,
    prefs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    pid = int(profile["id"])
    active_prefs = prefs if prefs is not None else learning_prefs.get_profile_preferences(conn, pid)
    all_playable = _iter_playable_lessons(courses)
    if not all_playable:
        return []
    age_tier = _resolve_age_tier(conn, profile, courses, pack_id=pack_id)
    playable = _filter_playable_by_prefs_and_age(all_playable, age_tier, active_prefs, pack_id=pack_id)
    if not playable:
        return []

    cleared_ids = {
        str(r["lesson_id"])
        for r in conn.execute(
            "SELECT DISTINCT lesson_id FROM results "
            "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 AND stars>=1",
            (pid,),
        ).fetchall()
    }
    note_domains = _detect_note_domains(profile["parent_note"])
    used_ids: set[str] = set()
    used_domains: set[str] = set()
    used_cats: set[str] = set()
    slots: list[dict[str, Any]] = []

    # 槽 0：错题变式巩固关（有未攻克且未屏蔽错题）或轻松热身关（无错题新档）
    wr = _pick_wrong_review_candidate(conn, pid, courses, today, prefs=active_prefs)
    if wr is not None:
        wrow, wlp, wles = wr
        sl0 = _make_review_slot(wrow, wlp, wles, prefs=active_prefs)
        slots.append(sl0)
        used_ids.add(wles.id)
        used_domains.add(wles.domain)
        used_cats.add(sl0["category"])
    else:
        pk0, les0, _ = _pick_from_pool(
            playable,
            preferred_templates=WARMUP_TEMPLATES,
            cleared_ids=cleared_ids,
            exclude_ids=used_ids,
            preferred_domains=set(),
            avoid_domains=set(),
            seed_key=f"dq:{pid}:{today}:slot0",
            prefer_l1_warmup=(age_tier == "age_4_5"),
            prefs=active_prefs,
            avoid_categories=used_cats,
        )
        sl0 = _make_regular_slot(0, "warmup", pk0, les0, prefs=active_prefs)
        slots.append(sl0)
        used_ids.add(les0.id)
        used_domains.add(les0.domain)
        used_cats.add(sl0["category"])

    # 槽 1：今日新发现（优先重点多推方向 + S/A 王牌课 + 家长关注领域）
    pk1, les1, _ = _pick_from_pool(
        playable,
        preferred_templates=EXPLORE_TEMPLATES,
        cleared_ids=cleared_ids,
        exclude_ids=used_ids,
        preferred_domains=note_domains,
        avoid_domains=used_domains,
        seed_key=f"dq:{pid}:{today}:slot1",
        prefs=active_prefs,
        avoid_categories=used_cats,
    )
    sl1 = _make_regular_slot(1, "explore", pk1, les1, prefs=active_prefs)
    slots.append(sl1)
    used_ids.add(les1.id)
    used_domains.add(les1.domain)
    used_cats.add(sl1["category"])

    # 槽 2：惊喜彩蛋关（优先重点多推/互动趣味关）
    pk2, les2, _ = _pick_from_pool(
        playable,
        preferred_templates=BONUS_TEMPLATES,
        cleared_ids=cleared_ids,
        exclude_ids=used_ids,
        preferred_domains=set(),
        avoid_domains=used_domains,
        seed_key=f"dq:{pid}:{today}:slot2",
        prefs=active_prefs,
        avoid_categories=used_cats,
    )
    sl2 = _make_regular_slot(2, "bonus", pk2, les2, prefs=active_prefs)
    slots.append(sl2)
    return slots


def reconcile_daily_quest_with_prefs(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    now: str,
    *,
    pack_id: str | None = None,
    force_refresh_uncompleted: bool = False,
) -> bool:
    """按最新家长学习方向偏好刷新当日未完成探险槽位（绝不改动已完成槽位）。返回是否发生变更。"""
    pid = int(profile["id"])
    row = conn.execute(
        "SELECT * FROM daily_quests WHERE profile_id=? AND day=?",
        (pid, today),
    ).fetchone()
    if row is None:
        return False
    slots = json.loads(row["slots_json"] or "[]")
    completed = set(int(i) for i in json.loads(row["completed_slots"] or "[]") if isinstance(i, int))
    prefs = learning_prefs.get_profile_preferences(conn, pid)
    if not slots:
        rebuilt = _build_initial_slots(conn, profile, courses, today, pack_id=pack_id, prefs=prefs)
        if not rebuilt:
            return False
        conn.execute(
            "UPDATE daily_quests SET slots_json=?, updated_at=? WHERE profile_id=? AND day=?",
            (json.dumps(rebuilt, ensure_ascii=False), now, pid, today),
        )
        conn.commit()
        return True

    dirty_indices = [
        idx for idx, sl in enumerate(slots)
        if idx not in completed and (force_refresh_uncompleted or _slot_is_blocked(sl, courses, prefs))
    ]
    if not dirty_indices:
        return False

    fresh_slots = _build_initial_slots(conn, profile, courses, today, pack_id=pack_id, prefs=prefs)
    if not fresh_slots:
        return False

    completed_ids = {str(slots[i].get("lesson_id") or "") for i in completed if 0 <= i < len(slots)}
    used_ids = set(completed_ids)
    used_domains = {str(slots[i].get("domain") or "") for i in completed if 0 <= i < len(slots)}
    used_cats = {
        str(slots[i].get("category") or learning_prefs.resolve_lesson_category(slots[i]))
        for i in completed if 0 <= i < len(slots)
    }

    all_playable = _iter_playable_lessons(courses)
    age_tier = _resolve_age_tier(conn, profile, courses, pack_id=pack_id)
    playable = _filter_playable_by_prefs_and_age(all_playable, age_tier, prefs, pack_id=pack_id)
    cleared_ids = {
        str(r["lesson_id"])
        for r in conn.execute(
            "SELECT DISTINCT lesson_id FROM results "
            "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 AND stars>=1",
            (pid,),
        ).fetchall()
    }
    note_domains = _detect_note_domains(profile["parent_note"])

    new_slots = [dict(s) for s in slots]
    for idx in dirty_indices:
        cand = fresh_slots[idx] if idx < len(fresh_slots) else None
        if cand is not None and str(cand.get("lesson_id") or "") not in used_ids:
            chosen = dict(cand)
            chosen["slot_index"] = idx
            new_slots[idx] = chosen
            used_ids.add(str(chosen.get("lesson_id") or ""))
            used_domains.add(str(chosen.get("domain") or ""))
            used_cats.add(str(chosen.get("category") or ""))
        elif playable:
            pref_tpls = WARMUP_TEMPLATES if idx == 0 else (EXPLORE_TEMPLATES if idx == 1 else BONUS_TEMPLATES)
            role = "warmup" if idx == 0 else ("explore" if idx == 1 else "bonus")
            pk, les, _ = _pick_from_pool(
                playable,
                preferred_templates=pref_tpls,
                cleared_ids=cleared_ids,
                exclude_ids=used_ids,
                preferred_domains=note_domains if idx == 1 else set(),
                avoid_domains=used_domains,
                seed_key=f"dq:{pid}:{today}:reconcile:{idx}",
                prefer_l1_warmup=(idx == 0 and age_tier == "age_4_5"),
                prefs=prefs,
                avoid_categories=used_cats,
            )
            chosen = _make_regular_slot(idx, role, pk, les, prefs=prefs)
            new_slots[idx] = chosen
            used_ids.add(les.id)
            used_domains.add(les.domain)
            used_cats.add(chosen["category"])

    stored_slots = [{k: v for k, v in s.items() if k != "completed"} for s in new_slots]
    conn.execute(
        "UPDATE daily_quests SET slots_json=?, updated_at=? WHERE profile_id=? AND day=?",
        (json.dumps(stored_slots, ensure_ascii=False), now, pid, today),
    )
    conn.commit()
    return True


def _format_quest_response(
    pid: int,
    day: str,
    slots: list[dict[str, Any]],
    completed_indices: list[int],
    chest_opened: bool,
    chest_reward: dict[str, Any] | None,
    wrong_counts: dict[str, int],
    prefs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    done_set = {int(i) for i in completed_indices if isinstance(i, int) and 0 <= i < len(slots)}
    enriched: list[dict[str, Any]] = []
    next_idx: int | None = None
    for idx, sl in enumerate(slots):
        item = dict(sl)
        item["slot_index"] = idx
        item["completed"] = idx in done_set
        if not item["completed"] and next_idx is None:
            next_idx = idx
        enriched.append(item)

    completed_count = len(done_set)
    total_slots = len(enriched)
    all_completed = total_slots > 0 and completed_count >= total_slots
    out = {
        "day": day,
        "profile_id": pid,
        "completed_count": completed_count,
        "total_slots": total_slots,
        "all_completed": all_completed,
        "chest_opened": bool(chest_opened),
        "chest_reward": chest_reward if chest_opened and chest_reward else None,
        "pending_wrong_count": int(wrong_counts.get("pending_wrong_count", 0)),
        "due_wrong_count": int(wrong_counts.get("due_wrong_count", 0)),
        "mastered_wrong_count": int(wrong_counts.get("mastered_wrong_count", 0)),
        "next_slot_index": next_idx,
        "slots": enriched,
    }
    if prefs is not None and prefs.get("has_custom"):
        out["learning_preferences"] = {
            "prioritized": list(prefs.get("prioritized") or ()),
            "blocked": list(prefs.get("blocked") or ()),
            "hanzi_curriculum_blocked": learning_prefs.is_category_blocked("literacy", prefs),
        }
    return out


def get_or_create_daily_quest(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    now: str,
    *,
    pack_id: str | None = None,
) -> dict[str, Any]:
    """获取或确定性生成当日 3 关探险主线，自动盘活老库 wrong_items。"""
    pid = int(profile["id"])
    wrong_counts = sync_wrong_review_queue(conn, pid, courses, today, now)
    row = conn.execute(
        "SELECT * FROM daily_quests WHERE profile_id=? AND day=?",
        (pid, today),
    ).fetchone()
    prefs = learning_prefs.get_profile_preferences(conn, pid)
    if row is None:
        slots = _build_initial_slots(conn, profile, courses, today, pack_id=pack_id, prefs=prefs)
        conn.execute(
            "INSERT INTO daily_quests(profile_id, day, slots_json, completed_slots, chest_opened, chest_reward_json, generated_at, updated_at) "
            "VALUES (?,?,?,?,0,'{}',?,?)",
            (pid, today, json.dumps(slots, ensure_ascii=False), "[]", now, now),
        )
        conn.commit()
        return _format_quest_response(pid, today, slots, [], False, None, wrong_counts, prefs)

    # 若家长已屏蔽某些类别，自动替换未完成槽位中的已屏蔽课程，绝不向孩子展示被屏蔽课程
    if reconcile_daily_quest_with_prefs(conn, profile, courses, today, now, pack_id=pack_id, force_refresh_uncompleted=False):
        row = conn.execute(
            "SELECT * FROM daily_quests WHERE profile_id=? AND day=?",
            (pid, today),
        ).fetchone()

    slots = json.loads(row["slots_json"] or "[]")
    completed = json.loads(row["completed_slots"] or "[]")
    chest_opened = bool(row["chest_opened"])
    chest_reward = json.loads(row["chest_reward_json"] or "{}") or None

    # 补齐旧持久化槽位的 category / prioritized 元数据，便于前端和验收读取
    for sl in slots:
        if "category" not in sl:
            found_sl = courses.find_lesson(str(sl.get("lesson_id") or ""), str(sl.get("pack_id") or "") or None)
            sl["category"] = (
                learning_prefs.resolve_lesson_category(found_sl[1], pack_id=found_sl[0].pack.pack_id)
                if found_sl
                else learning_prefs.resolve_lesson_category(sl)
            )
        sl["prioritized"] = learning_prefs.is_category_prioritized(str(sl["category"]), prefs)

    # 若今日原本生成时无错题（slot0=warmup 且未完成），而当前新增了未攻克且未屏蔽错题，则平滑把 slot0 升级为错题变式关
    if (
        slots
        and 0 not in completed
        and slots[0].get("role") == "warmup"
        and wrong_counts["pending_wrong_count"] > 0
    ):
        other_ids = {str(s.get("lesson_id") or "") for s in slots[1:]}
        wr = _pick_wrong_review_candidate(conn, pid, courses, today, exclude_lesson_ids=other_ids, prefs=prefs)
        if wr is not None:
            wrow, wlp, wles = wr
            slots[0] = _make_review_slot(wrow, wlp, wles, reroll_count=int(slots[0].get("reroll_count") or 0), prefs=prefs)
            conn.execute(
                "UPDATE daily_quests SET slots_json=?, updated_at=? WHERE profile_id=? AND day=?",
                (json.dumps(slots, ensure_ascii=False), now, pid, today),
            )
            conn.commit()

    return _format_quest_response(pid, today, slots, completed, chest_opened, chest_reward, wrong_counts, prefs)


def reroll_slot(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    now: str,
    slot_index: int,
    *,
    pack_id: str | None = None,
) -> dict[str, Any]:
    """单槽换一关：已完成槽位抛 ValueError('slot_already_completed')。"""
    pid = int(profile["id"])
    quest = get_or_create_daily_quest(conn, profile, courses, today, now, pack_id=pack_id)
    slots = [dict(s) for s in quest["slots"]]
    if slot_index < 0 or slot_index >= len(slots):
        raise ValueError("invalid_slot_index")
    if slots[slot_index].get("completed"):
        raise ValueError("slot_already_completed")

    cur = slots[slot_index]
    cur_lid = str(cur.get("lesson_id") or "")
    reroll_n = int(cur.get("reroll_count") or 0) + 1
    exclude_ids = {str(s.get("lesson_id") or "") for s in slots}
    avoid_domains = {str(s.get("domain") or "") for i, s in enumerate(slots) if i != slot_index}
    avoid_cats = {str(s.get("category") or "") for i, s in enumerate(slots) if i != slot_index and s.get("category")}
    prefs = learning_prefs.get_profile_preferences(conn, pid)

    if slot_index == 0 and cur.get("role") == "review":
        # 优先切下一条待复习且未屏蔽错题；若仅剩这一条，则递增 variant_seed 换一套新变式
        alt = _pick_wrong_review_candidate(conn, pid, courses, today, exclude_lesson_ids=exclude_ids, prefs=prefs)
        if alt is not None:
            wrow, wlp, wles = alt
            slots[0] = _make_review_slot(wrow, wlp, wles, reroll_count=reroll_n, prefs=prefs)
        else:
            wid = cur.get("wrong_review_id")
            if wid is not None:
                new_seed = max(1, int(cur.get("variant_seed") or 1)) + 1
                conn.execute(
                    "UPDATE wrong_review_queue SET variant_seed=?, updated_at=? WHERE id=? AND profile_id=?",
                    (new_seed, now, int(wid), pid),
                )
                row = conn.execute("SELECT * FROM wrong_review_queue WHERE id=?", (int(wid),)).fetchone()
                found = courses.find_lesson(cur_lid, cur.get("pack_id")) or courses.find_lesson(cur_lid)
                if row and found and not learning_prefs.is_lesson_blocked(found[1], prefs, pack_id=found[0].pack.pack_id)[0]:
                    slots[0] = _make_review_slot(row, found[0], found[1], reroll_count=reroll_n, prefs=prefs)
    else:
        all_playable = _iter_playable_lessons(courses)
        age_tier = _resolve_age_tier(conn, profile, courses, pack_id=pack_id)
        playable = _filter_playable_by_prefs_and_age(all_playable, age_tier, prefs, pack_id=pack_id)
        cleared_ids = {
            str(r["lesson_id"])
            for r in conn.execute(
                "SELECT DISTINCT lesson_id FROM results WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 AND stars>=1",
                (pid,),
            ).fetchall()
        }
        pref_tpls = WARMUP_TEMPLATES if slot_index == 0 else (EXPLORE_TEMPLATES if slot_index == 1 else BONUS_TEMPLATES)
        pk, les, _ = _pick_from_pool(
            playable,
            preferred_templates=pref_tpls,
            cleared_ids=cleared_ids,
            exclude_ids=exclude_ids,
            preferred_domains=_detect_note_domains(profile["parent_note"]) if slot_index == 1 else set(),
            avoid_domains=avoid_domains,
            seed_key=f"dq:{pid}:{today}:slot{slot_index}:rr{reroll_n}",
            prefer_l1_warmup=(slot_index == 0 and age_tier == "age_4_5"),
            prefs=prefs,
            avoid_categories=avoid_cats,
        )
        role = str(cur.get("role") or ("warmup" if slot_index == 0 else ("explore" if slot_index == 1 else "bonus")))
        slots[slot_index] = _make_regular_slot(slot_index, role, pk, les, reroll_count=reroll_n, prefs=prefs)

    # 持久化写回（剥离临时计算字段 completed）
    stored_slots = [{k: v for k, v in s.items() if k != "completed"} for s in slots]
    conn.execute(
        "UPDATE daily_quests SET slots_json=?, updated_at=? WHERE profile_id=? AND day=?",
        (json.dumps(stored_slots, ensure_ascii=False), now, pid, today),
    )
    conn.commit()
    return get_or_create_daily_quest(conn, profile, courses, today, now, pack_id=pack_id)


def open_chest(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    now: str,
) -> dict[str, Any]:
    """3/3 完成后开启今日小岛宝箱（幂等、不通胀星星）。"""
    pid = int(profile["id"])
    quest = get_or_create_daily_quest(conn, profile, courses, today, now)
    if not quest["all_completed"]:
        raise ValueError("quest_not_completed")

    if quest["chest_opened"] and quest["chest_reward"]:
        return {
            "chest_opened": True,
            "already_opened": True,
            "reward": quest["chest_reward"],
            "quest": quest,
        }

    reward_idx = _det_int(f"chest:{pid}:{today}") % len(CHEST_REWARDS)
    reward = {**CHEST_REWARDS[reward_idx], "day": today}
    conn.execute(
        "UPDATE daily_quests SET chest_opened=1, chest_reward_json=?, updated_at=? WHERE profile_id=? AND day=?",
        (json.dumps(reward, ensure_ascii=False), now, pid, today),
    )
    conn.commit()
    updated = get_or_create_daily_quest(conn, profile, courses, today, now)
    return {
        "chest_opened": True,
        "already_opened": False,
        "reward": reward,
        "quest": updated,
    }


def resolve_slot_command(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    now: str,
    slot_index: int,
    base_cmd: dict[str, Any],
    les: Lesson,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """导航进入今日探险槽位时，若为错题变式关，确定性注入变式 args 并返回 (cmd, quest_meta)。"""
    quest = get_or_create_daily_quest(conn, profile, courses, today, now)
    slots = quest["slots"]
    if slot_index < 0 or slot_index >= len(slots):
        return base_cmd, {"slot_index": slot_index, "matched": False, "is_wrong_review": False}
    sl = slots[slot_index]
    cmd = dict(base_cmd)
    cmd["quest_slot"] = slot_index
    if sl.get("lesson_id") == les.id and sl.get("is_wrong_review"):
        seed = max(1, int(sl.get("variant_seed") or 1))
        v_args, v_meta = generate_variant_args(les.template, les.args, seed=seed, lesson_title=les.title)
        cmd["args"] = v_args
        cmd["is_wrong_review"] = True
        cmd["variant_seed"] = seed
        cmd["variant_summary"] = v_meta["summary"]
        return cmd, {
            "slot_index": slot_index,
            "matched": True,
            "role": sl["role"],
            "badge": sl["badge"],
            "is_wrong_review": True,
            "variant_seed": seed,
            "variant_applied": bool(v_meta["applied"]),
            "variant_summary": v_meta["summary"],
            "box_level": sl.get("box_level"),
        }
    return cmd, {
        "slot_index": slot_index,
        "matched": sl.get("lesson_id") == les.id,
        "role": sl.get("role"),
        "badge": sl.get("badge"),
        "is_wrong_review": False,
        "variant_seed": 0,
        "variant_applied": False,
        "variant_summary": "",
    }


def record_quest_completion(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    *,
    lesson_id: str,
    score: int,
    wrong_count: int,
    today: str,
    now: str,
    quest_slot: int | None = None,
    is_wrong_review: bool = False,
) -> dict[str, Any]:
    """在孩子独立完成一关后，联动推进今日探险进度与 Leitner 错题复习箱。"""
    pid = int(profile["id"])
    # 普通答题（非变式巩固关）且本次产生错题：刚写入的错题只负责入队/排入槽 0 待巩固，
    # 严禁被同一笔普通答题误结算为“复习失败推迟次日”或误标槽 0 已完成（目标 #940 P1-2）。
    is_plain_wrong_submission = (not is_wrong_review) and (int(wrong_count) > 0)

    quest = get_or_create_daily_quest(conn, profile, courses, today, now)
    slots = quest["slots"]
    completed_set = {s["slot_index"] for s in slots if s["completed"]}

    # 1. 推进错题复习箱（Leitner 1 -> 3 -> 7 天，连续 2 次零错独立过关即 mastered 并置 wrong_items.resolved=1）
    wrong_review_info: dict[str, Any] | None = None
    wrow = conn.execute(
        "SELECT * FROM wrong_review_queue WHERE profile_id=? AND lesson_id=? AND status='pending'",
        (pid, lesson_id),
    ).fetchone()
    if wrow is not None and not is_plain_wrong_submission:
        if wrong_count == 0 and score >= 70:
            next_streak = int(wrow["clean_streak"] or 0) + 1
            next_box = min(3, int(wrow["box_level"] or 1) + 1)
            next_seed = int(wrow["variant_seed"] or 1) + 1
            if next_streak >= 2 or not is_wrong_review:
                # 变式巩固连续 2 次独立零错通关（或普通模式干净过关原题）：正式攻克并同步解决历史 wrong_items
                conn.execute(
                    "UPDATE wrong_review_queue SET box_level=?, clean_streak=?, variant_seed=?, "
                    "status='mastered', last_reviewed_at=?, updated_at=? WHERE id=?",
                    (next_box, next_streak, next_seed, now, now, wrow["id"]),
                )
                conn.execute(
                    "UPDATE wrong_items SET resolved=1 WHERE profile_id=? AND lesson_id=? AND resolved=0",
                    (pid, lesson_id),
                )
                wrong_review_info = {
                    "lesson_id": lesson_id,
                    "box_level": next_box,
                    "clean_streak": next_streak,
                    "mastered": True,
                    "next_review_day": None,
                    "message": "太棒啦！这只错题小怪兽被彻底赶跑啦！",
                }
            else:
                interval = LEITNER_INTERVALS_DAYS.get(next_box, 3)
                next_day = _add_days(today, interval)
                conn.execute(
                    "UPDATE wrong_review_queue SET box_level=?, clean_streak=?, next_review_day=?, "
                    "variant_seed=?, last_reviewed_at=?, updated_at=? WHERE id=?",
                    (next_box, next_streak, next_day, next_seed, now, now, wrow["id"]),
                )
                wrong_review_info = {
                    "lesson_id": lesson_id,
                    "box_level": next_box,
                    "clean_streak": next_streak,
                    "mastered": False,
                    "next_review_day": next_day,
                    "message": f"小怪兽逃跑啦！{interval} 天后我们再来变身巩固一次就能彻底打败它！",
                }
        elif is_wrong_review:
            # 仅真实进入变式巩固关后仍有错，才温和回落箱 1 并安排次日换新变式再练
            next_seed = int(wrow["variant_seed"] or 1) + 1
            next_day = _add_days(today, 1)
            conn.execute(
                "UPDATE wrong_review_queue SET box_level=1, clean_streak=0, next_review_day=?, "
                "variant_seed=?, last_reviewed_at=?, updated_at=? WHERE id=?",
                (next_day, next_seed, now, now, wrow["id"]),
            )
            wrong_review_info = {
                "lesson_id": lesson_id,
                "box_level": 1,
                "clean_streak": 0,
                "mastered": False,
                "next_review_day": next_day,
                "message": "坚持玩完真勇敢！明天波波帮你换个更有趣的新样子再试一次！",
            }
        if wrong_review_info is not None:
            conn.commit()

    # 2. 匹配并点亮今日 3 关探险槽位
    # - 普通槽位：得分 >= 40 即可点亮（零挫败）；
    # - 错题变式巩固槽（is_wrong_review=True）：仅允许玩家真正进入并完成该变式巩固关（is_wrong_review=True 且 score>=40），
    #   或普通模式零错高分彻底攻克该既有错题（wrong_count==0 且 score>=70）；
    #   严禁带错题的普通答题反过来把刚排进槽 0 的「错题小怪兽」当场标为已完成。
    skip_reason = ""

    def _can_complete_slot(sl: dict[str, Any]) -> bool:
        nonlocal skip_reason
        if sl.get("lesson_id") != lesson_id:
            return False
        if sl.get("is_wrong_review"):
            if is_wrong_review and score >= 40:
                return True
            if (not is_wrong_review) and int(wrong_count) == 0 and score >= 70:
                return True
            skip_reason = (
                "plain_wrong_submission_blocked"
                if is_plain_wrong_submission
                else "wrong_review_slot_requires_review_or_clean_mastery"
            )
            return False
        return score >= 40

    matched_slot: int | None = None
    if score >= 40:
        if quest_slot is not None:
            if 0 <= quest_slot < len(slots) and _can_complete_slot(slots[quest_slot]):
                matched_slot = quest_slot
        else:
            for s in slots:
                if s["slot_index"] not in completed_set and _can_complete_slot(s):
                    matched_slot = s["slot_index"]
                    break
            if matched_slot is None:
                for s in slots:
                    if _can_complete_slot(s):
                        matched_slot = s["slot_index"]
                        break

    newly_completed = False
    if matched_slot is not None and matched_slot not in completed_set:
        completed_set.add(matched_slot)
        newly_completed = True
        conn.execute(
            "UPDATE daily_quests SET completed_slots=?, updated_at=? WHERE profile_id=? AND day=?",
            (json.dumps(sorted(completed_set)), now, pid, today),
        )
        conn.commit()

    log.info(
        "daily_quest.completion profile=%s lesson=%s score=%s wrong=%s quest_slot=%s is_wrong_review=%s matched_slot=%s newly_completed=%s skip_reason=%s",
        pid,
        lesson_id,
        score,
        wrong_count,
        quest_slot,
        is_wrong_review,
        matched_slot,
        newly_completed,
        skip_reason or "-",
    )

    updated = get_or_create_daily_quest(conn, profile, courses, today, now)
    next_slot = updated["slots"][updated["next_slot_index"]] if updated["next_slot_index"] is not None else None
    return {
        "slot_index": matched_slot,
        "slot_completed": newly_completed or (matched_slot is not None and matched_slot in completed_set),
        "newly_completed": newly_completed,
        "completed_count": updated["completed_count"],
        "total_slots": updated["total_slots"],
        "all_completed": updated["all_completed"],
        "chest_opened": updated["chest_opened"],
        "pending_wrong_count": updated["pending_wrong_count"],
        "next_slot": (
            {
                "slot_index": next_slot["slot_index"],
                "role": next_slot["role"],
                "badge": next_slot["badge"],
                "pack_id": next_slot["pack_id"],
                "lesson_id": next_slot["lesson_id"],
                "title": next_slot["title"],
                "domain": next_slot["domain"],
                "is_wrong_review": next_slot["is_wrong_review"],
            }
            if next_slot
            else None
        ),
        "wrong_review": wrong_review_info,
    }


def compact_agent_summary(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    now: str,
) -> dict[str, Any]:
    """供 /api/agent/state Pull 返回的极简今日探险摘要（<300 字节，遵循 #917 准则）。"""
    q = get_or_create_daily_quest(conn, profile, courses, today, now)
    nxt = q["slots"][q["next_slot_index"]] if q["next_slot_index"] is not None else None
    return {
        "day": q["day"],
        "completed_count": q["completed_count"],
        "total_slots": q["total_slots"],
        "all_completed": q["all_completed"],
        "chest_opened": q["chest_opened"],
        "pending_wrong_count": q["pending_wrong_count"],
        "next_slot": (
            {
                "slot_index": nxt["slot_index"],
                "badge": nxt["badge"],
                "lesson_id": nxt["lesson_id"],
                "title": nxt["title"][:24],
                "is_wrong_review": nxt["is_wrong_review"],
            }
            if nxt
            else None
        ),
    }


# ---------- 通关后通用「3 选 1」选关推荐引擎（目标 #962） ----------

DIFFICULTY_RANK: dict[str, int] = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
DIFFICULTY_LABELS: dict[str, str] = {
    "L1": "启蒙 L1",
    "L2": "进阶 L2",
    "L3": "挑战 L3",
    "L4": "高阶 L4",
    "L5": "大师 L5",
}
DOMAIN_LABELS: dict[str, str] = {
    "math": "数感与逻辑",
    "literacy": "识字与表达",
    "coding": "编程与AI启蒙",
    "science": "科普与习惯",
    "english": "英语启蒙",
}
TEMPLATE_GAME_LABELS: dict[str, str] = {
    "block_maze": "积木迷宫",
    "count_bond": "数感闯关",
    "pattern_strip": "规律小火车",
    "hanzi_magic": "汉字魔法",
    "pinyin_magic": "拼音魔法",
    "science_lab": "科学实验室",
    "ai_theater": "AI 小剧场",
    "ai_detective": "奇幻探案局",
    "ai_roleplay_world": "情境对话屋",
    "ai_magic_studio": "魔法神笔",
    "ai_brain_teaser": "脑洞急转弯",
    "ai_tutor_bot": "我是小老师",
    "speak_quest": "开口冒险",
    "classify_lab": "分类实验室",
    "life_math_studio": "生活数学",
    "word_problem_atelier": "应用题工坊",
    "geometry_sandbox": "几何沙盒",
    "math_lab_g35": "数学实验室",
    "data_chart_lab": "图表实验室",
    "sentence_builder": "造句积木",
    "poetry_garden": "诗词花园",
    "reading_detective": "阅读小侦探",
    "idiom_vocab_arena": "成语擂台",
    "english_phonics_lab": "自然拼读",
    "english_reader": "英语绘本",
    "physics_circuit_lab": "物理电路",
    "life_earth_eng_lab": "地球与工程",
    "place_value_100": "竖式与位值",
    "flash_card": "趣味闪卡",
    "stage_count": "点数乐园",
}


def _difficulty_code(les: Lesson | None) -> str:
    if les is not None and les.meta is not None and les.meta.difficulty:
        code = str(les.meta.difficulty).upper()
        if code in DIFFICULTY_RANK:
            return code
    return "L1"


def _difficulty_rank(les: Lesson | None) -> int:
    return DIFFICULTY_RANK.get(_difficulty_code(les), 1)


def _iter_ordered_template_lessons(
    courses: CourseStore,
    *,
    include_blocked_template: str | None = None,
    exclude_subtraction: bool = True,
) -> list[tuple[str, Lesson, int, int]]:
    """遍历非 sample 课程包内所有未下线的模板关，附带 (pack_id, lesson, week, order_in_week)。"""
    out: list[tuple[str, Lesson, int, int]] = []
    for lp in courses.packs():
        if lp.pack.pack_id in EXCLUDED_QUEST_PACKS:
            continue
        for w in sorted(lp.pack.weeks, key=lambda x: x.week):
            for order_idx, les in enumerate(w.lessons):
                if les.kind != "template" or not les.template:
                    continue
                if les.template in BLOCKED_TEMPLATES and les.template != include_blocked_template:
                    continue
                retired, _ = is_retired_lesson_spec(
                    lesson_id=les.id,
                    title=les.title,
                    template=les.template,
                    args=les.args,
                    html=les.html,
                )
                if retired:
                    continue
                if exclude_subtraction and is_subtraction_or_reverse_bond_lesson(les)[0]:
                    continue
                out.append((lp.pack.pack_id, les, w.week, order_idx))
    return out


def _next_hanzi_curriculum_unit(lesson_id: str) -> tuple[str, Lesson] | None:
    """虚拟分年级识字大纲（hanzi-curriculum）的顺序下一单元。"""
    from . import hanzi_bank

    m = hanzi_bank.UNIT_ID_RE.match(lesson_id or "")
    if not m:
        return None
    stage_id, unit_num = m.group(1), int(m.group(2))
    next_same = f"hanzi-{stage_id}-u{unit_num + 1:02d}"
    built = hanzi_bank.build_unit_lesson(next_same)
    if built is not None:
        return str(built[0]), built[1]

    # 当前学段末单元 -> 尝试顺延到下一学段 u01
    idx = hanzi_bank.load_hanzi_index()
    stage_ids: list[str] = []
    for g in idx.get("grades", []):
        for st in g.get("stages", []):
            sid = str(st.get("stage_id") or "")
            if sid:
                stage_ids.append(sid)
    if stage_id in stage_ids:
        pos = stage_ids.index(stage_id)
        for next_sid in stage_ids[pos + 1 :]:
            cand = hanzi_bank.build_unit_lesson(f"hanzi-{next_sid}-u01")
            if cand is not None:
                return str(cand[0]), cand[1]
    return None


def _format_choice_item(
    *,
    choice_index: int,
    kind: str,
    pack_id: str,
    les: Lesson,
    badge: str,
    reason: str,
    is_series_fallback: bool = False,
    quest_slot: int | None = None,
    is_wrong_review: bool = False,
    prefs: dict[str, Any] | None = None,
    play_status: str = "unplayed",
) -> dict[str, Any]:
    diff_code = _difficulty_code(les)
    tpl = str(les.template or les.kind or "")
    dom = str(les.domain or "math")
    cat_id = learning_prefs.resolve_lesson_category(les, pack_id=pack_id)
    theme = "next" if choice_index == 0 else ("rec_a" if choice_index == 1 else "rec_b")
    return {
        "choice_index": choice_index,
        "slot": choice_index + 1,
        "kind": kind,
        "badge": badge,
        "reason": reason,
        "pack_id": pack_id,
        "lesson_id": les.id,
        "title": les.title or les.id,
        "domain": dom,
        "domain_name": DOMAIN_LABELS.get(dom, dom),
        "category": cat_id,
        "prioritized": learning_prefs.is_category_prioritized(cat_id, prefs),
        "template": tpl,
        "game_label": TEMPLATE_GAME_LABELS.get(tpl, "趣味闯关"),
        "kind_type": les.kind or "template",
        "difficulty": diff_code,
        "difficulty_label": DIFFICULTY_LABELS.get(diff_code, diff_code),
        "is_series_fallback": bool(is_series_fallback),
        "quest_slot": quest_slot,
        "is_wrong_review": bool(is_wrong_review),
        "play_status": play_status,
        "theme": theme,
    }


def compact_post_clear_choices(next_choices: dict[str, Any] | None) -> dict[str, Any] | None:
    """构造供 /api/agent/state 与 lesson.completed 事件使用的精简 3 选 1 推荐槽位摘要。"""
    if not isinstance(next_choices, dict):
        return None
    raw_items = next_choices.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return None
    compact_items: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_items[:3]):
        if not isinstance(it, dict):
            continue
        lid = str(it.get("lesson_id") or "").strip()[:64]
        if not lid:
            continue
        compact_items.append({
            "slot": idx + 1,
            "choice_index": int(it.get("choice_index", idx)),
            "kind": str(it.get("kind") or ("next_level" if idx == 0 else "recommend"))[:24],
            "lesson_id": lid,
            "pack_id": str(it.get("pack_id") or "")[:32],
            "title": str(it.get("title") or lid)[:36],
            "template": str(it.get("template") or "")[:32],
            "domain": str(it.get("domain") or "")[:24],
            "difficulty": str(it.get("difficulty") or "")[:8],
            "badge": str(it.get("badge") or "")[:24],
            "is_series_fallback": bool(it.get("is_series_fallback")),
        })
    if not compact_items:
        return None
    return {
        "current_lesson_id": str(next_choices.get("current_lesson_id") or "")[:64],
        "current_title": str(next_choices.get("current_title") or "")[:40],
        "items": compact_items,
    }


def build_post_clear_choices(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    *,
    lesson_id: str,
    today: str,
    now: str,
    pack_id: str | None = None,
    domain: str | None = None,
    template: str | None = None,
) -> dict[str, Any]:
    """任意关卡通过后构造固定 3 选 1 选关推荐：

    - 选项 1（kind='next_level'）：当前游戏/同系列的下一更高难度关卡；若已是系列最高关，则优雅兜底同领域进阶关；
    - 选项 2 & 3（kind='recommend'）：另外 2 个不同游戏/玩法的推荐关卡（优先未完成今日三关、适龄、薄弱域与未通关课），
      3 项之间及与当前关严格去重。
    """
    pid = int(profile["id"])
    found = courses.find_lesson(lesson_id, pack_id or None) or courses.find_lesson(lesson_id)
    cur_pack_id = ""
    cur_les: Lesson | None = None
    cur_week = 0
    cur_order = 0

    if found is not None:
        lp, cur_les, cur_week = found
        cur_pack_id = lp.pack.pack_id
        for w in lp.pack.weeks:
            if w.week == cur_week:
                for oi, candidate in enumerate(w.lessons):
                    if candidate.id == cur_les.id:
                        cur_order = oi
                        break
                break
    else:
        from . import hanzi_bank

        if pack_id in (None, "", hanzi_bank.VIRTUAL_PACK_ID):
            hz_unit = hanzi_bank.build_unit_lesson(lesson_id)
            if hz_unit is not None:
                cur_pack_id = str(hz_unit[0])
                cur_les = hz_unit[1]
                cur_week = hz_unit[2]

    cur_template = str((cur_les.template if cur_les else None) or template or "").strip()
    cur_domain = str((cur_les.domain if cur_les else None) or domain or "math").strip() or "math"
    cur_diff_code = _difficulty_code(cur_les)
    cur_diff_rank = _difficulty_rank(cur_les)
    cur_title = (cur_les.title if cur_les else "") or lesson_id

    # 适龄档、家长学习方向偏好（#971）与候选池
    prefs = learning_prefs.get_profile_preferences(conn, pid)
    has_prioritized = bool(prefs.get("prioritized"))
    effective_pack = cur_pack_id if cur_pack_id and cur_pack_id not in EXCLUDED_QUEST_PACKS and cur_pack_id != "hanzi-curriculum" else None
    age_tier = _resolve_age_tier(conn, profile, courses, pack_id=effective_pack)
    all_ordered = learning_prefs.filter_lessons_by_prefs(
        _iter_ordered_template_lessons(courses, include_blocked_template=cur_template or None),
        prefs,
        lesson_getter=lambda x: x[1],
        pack_getter=lambda x: x[0],
    )
    all_playable = learning_prefs.filter_lessons_by_prefs(
        _iter_playable_lessons(courses),
        prefs,
        lesson_getter=lambda x: x[1],
        pack_getter=lambda x: x[0],
    )
    age_pool = _filter_playable_by_prefs_and_age(all_playable, age_tier, prefs, pack_id=effective_pack)

    records_index = scoring.lesson_learning_records(conn, pid)

    def _play_status_of(pk: str, lid: str) -> str:
        return str(scoring.resolve_lesson_record(records_index, pk, lid).get("status") or "unplayed")

    def _play_status_rank(pk: str, lid: str) -> int:
        st = _play_status_of(pk, lid)
        if st == "unplayed":
            return 0
        if st == "played_not_passed":
            return 1
        return 2

    weak_domains = {
        str(r["domain"])
        for r in conn.execute(
            "SELECT domain FROM wrong_items WHERE profile_id=? AND resolved=0 GROUP BY domain ORDER BY COUNT(*) DESC",
            (pid,),
        ).fetchall()
        if r["domain"]
    }
    note_domains = _detect_note_domains(profile["parent_note"])

    # 读取当前今日三关未完成槽位，供命中透传 quest_slot 与智能优先推荐
    quest = get_or_create_daily_quest(conn, profile, courses, today, now, pack_id=effective_pack)
    pending_quest_slots: list[dict[str, Any]] = [s for s in quest.get("slots", []) if not s.get("completed")]
    pending_slot_by_lid: dict[str, dict[str, Any]] = {
        str(s.get("lesson_id") or ""): s for s in pending_quest_slots if s.get("lesson_id")
    }

    items: list[dict[str, Any]] = []
    used_ids: set[str] = {lesson_id}
    avoid_templates: set[str] = {cur_template} if cur_template else set()
    used_domains: set[str] = set()

    # ---------- 1) 选项 1：本游戏/同系列的下一关或更高难度关 ----------
    opt1_tuple: tuple[str, Lesson] | None = None
    opt1_fallback = False

    if cur_pack_id == "hanzi-curriculum" and not learning_prefs.is_category_blocked("literacy", prefs):
        hz_next = _next_hanzi_curriculum_unit(lesson_id)
        if hz_next is not None and hz_next[1].id not in used_ids:
            opt1_tuple = hz_next

    if opt1_tuple is None and cur_template:
        # 1a. 优先同包同模板紧邻下一关（按难度升序、周次、课序严格后继）
        same_pack_cands: list[tuple[tuple[int, int, int, str], str, Lesson]] = []
        cur_prog_key = (cur_diff_rank, cur_week, cur_order, lesson_id)
        for pk, les, wk, oi in all_ordered:
            if pk != cur_pack_id or les.template != cur_template or les.id in used_ids:
                continue
            cand_key = (_difficulty_rank(les), wk, oi, les.id)
            if cand_key > cur_prog_key:
                same_pack_cands.append((cand_key, pk, les))
        if same_pack_cands:
            same_pack_cands.sort(key=lambda x: x[0])
            _, pk1, les1 = same_pack_cands[0]
            opt1_tuple = (pk1, les1)

    if opt1_tuple is None and cur_template:
        # 1b. 同包已达该系列末尾 -> 跨非 sample 包寻找同模板更高/同阶未通关进阶关
        cross_pack_cands: list[tuple[tuple[int, int, int, int, int, str], str, Lesson]] = []
        for pk, les, wk, oi in all_ordered:
            if pk == cur_pack_id or les.template != cur_template or les.id in used_ids:
                continue
            dr = _difficulty_rank(les)
            if dr < cur_diff_rank:
                continue
            strictly_higher = 0 if dr > cur_diff_rank else 1
            unplayed = _play_status_rank(pk, les.id)
            cross_pack_cands.append(((strictly_higher, dr, unplayed, wk, oi, les.id), pk, les))
        if cross_pack_cands:
            cross_pack_cands.sort(key=lambda x: x[0])
            _, pk1, les1 = cross_pack_cands[0]
            opt1_tuple = (pk1, les1)

    if opt1_tuple is None:
        # 1c. 已是该系列全局最高关 / 单关模板 -> 优雅兜底同领域进阶关（再退化至适龄/全池任一不重复关）
        opt1_fallback = True
        fallback_pools = [
            [(pk, les, wk) for pk, les, wk in age_pool if les.domain == cur_domain and les.id not in used_ids],
            [(pk, les, wk) for pk, les, wk in all_playable if les.domain == cur_domain and les.id not in used_ids],
            [(pk, les, wk) for pk, les, wk in age_pool if les.id not in used_ids],
            [(pk, les, wk) for pk, les, wk in all_playable if les.id not in used_ids],
        ]
        for pool in fallback_pools:
            if not pool:
                continue
            pool.sort(
                key=lambda item: (
                    learning_prefs.preference_priority_rank(item[1], prefs, pack_id=item[0]) if has_prioritized else 0,
                    0 if item[1].template != cur_template else 1,
                    0 if _difficulty_rank(item[1]) >= cur_diff_rank else 1,
                    -_difficulty_rank(item[1]),
                    _play_status_rank(item[0], item[1].id),
                    item[2],
                    _det_int(f"nc1:{pid}:{today}:{lesson_id}:{item[0]}:{item[1].id}") % 10000,
                )
            )
            opt1_tuple = (pool[0][0], pool[0][1])
            break

    if opt1_tuple is not None:
        pk1, les1 = opt1_tuple
        qslot1 = pending_slot_by_lid.get(les1.id)
        game_name = TEMPLATE_GAME_LABELS.get(str(les1.template or ""), "同系列")
        if opt1_fallback:
            dom_name = DOMAIN_LABELS.get(cur_domain, "同领域")
            badge1 = "本系列已通关 · 同领域进阶"
            reason1 = f"{dom_name}进阶挑战"
        else:
            step_up = _difficulty_rank(les1) > cur_diff_rank
            badge1 = "下一关 · 更难一点"
            reason1 = f"{game_name}升级挑战（{_difficulty_code(les1)}）" if step_up else f"{game_name}下一关"
        items.append(
            _format_choice_item(
                choice_index=0,
                kind="next_level",
                pack_id=pk1,
                les=les1,
                badge=badge1,
                reason=reason1,
                is_series_fallback=opt1_fallback,
                quest_slot=int(qslot1["slot_index"]) if qslot1 is not None else None,
                is_wrong_review=bool(qslot1.get("is_wrong_review")) if qslot1 is not None else False,
                prefs=prefs,
                play_status=_play_status_of(pk1, les1.id),
            )
        )
        used_ids.add(les1.id)
        if les1.template:
            avoid_templates.add(les1.template)

    # ---------- 2) 选项 2 & 3：另外 2 个不同游戏的智能推荐 ----------
    used_rec_cats: set[str] = set()

    def _append_rec(pk: str, les: Lesson, *, qslot: dict[str, Any] | None = None, reason_override: str | None = None) -> None:
        idx = len(items)
        is_prio = learning_prefs.preference_priority_rank(les, prefs, pack_id=pk) == 0
        if qslot is not None:
            if qslot.get("is_wrong_review"):
                badge = "换个游戏玩 · 错题变身"
                reason = "今日错题小怪兽"
            else:
                badge = "换个游戏玩 · 今日探险"
                reason = f"今日探险第 {int(qslot['slot_index']) + 1} 关"
        else:
            badge = "换个游戏玩 · 重点推荐" if is_prio else "换个游戏玩"
            reason = reason_override or (
                "家长重点推荐方向" if is_prio else (
                    "巩固薄弱小本领" if les.domain in weak_domains else (
                        "爸爸妈妈推荐领域" if les.domain in note_domains else "换种玩法更有趣"
                    )
                )
            )
        items.append(
            _format_choice_item(
                choice_index=idx,
                kind="recommend",
                pack_id=pk,
                les=les,
                badge=badge,
                reason=reason,
                is_series_fallback=False,
                quest_slot=int(qslot["slot_index"]) if qslot is not None else None,
                is_wrong_review=bool(qslot.get("is_wrong_review")) if qslot is not None else False,
                prefs=prefs,
                play_status=_play_status_of(pk, les.id),
            )
        )
        used_ids.add(les.id)
        if les.template:
            avoid_templates.add(les.template)
        if les.domain:
            used_domains.add(les.domain)
        used_rec_cats.add(learning_prefs.resolve_lesson_category(les, pack_id=pk))

    # 2a. 优先纳入未完成的今日三关槽位（须与当前游戏和已选项玩法不同、未屏蔽且不重复）
    for sl in pending_quest_slots:
        if len(items) >= 3:
            break
        sl_lid = str(sl.get("lesson_id") or "")
        sl_tpl = str(sl.get("template") or "")
        if not sl_lid or sl_lid in used_ids:
            continue
        if sl_tpl and sl_tpl in avoid_templates:
            continue
        found_sl = courses.find_lesson(sl_lid, sl.get("pack_id") or None) or courses.find_lesson(sl_lid)
        if found_sl is None:
            continue
        sl_lp, sl_les, _ = found_sl
        if learning_prefs.is_lesson_blocked(sl_les, prefs, pack_id=sl_lp.pack.pack_id)[0]:
            continue
        if sl_les.kind != "template" or not sl_les.template or sl_les.template in BLOCKED_TEMPLATES:
            continue
        if sl_les.template in avoid_templates:
            continue
        _append_rec(sl_lp.pack.pack_id, sl_les, qslot=sl)

    # 2b. 从适龄池（不足再回落非屏蔽全池）补足到 3 项，强保证玩法多样、去重与重点多推加权
    preferred_sa_templates = set(WARMUP_TEMPLATES) | set(EXPLORE_TEMPLATES) | set(BONUS_TEMPLATES)
    while len(items) < 3:
        slot_no = len(items)
        cand_pool = [it for it in age_pool if it[1].id not in used_ids]
        if not cand_pool:
            cand_pool = [it for it in all_playable if it[1].id not in used_ids]
        if not cand_pool:
            break

        def _rec_score(item: tuple[str, Lesson, int]) -> tuple[int, ...]:
            pk, les, _wk = item
            same_tpl = 0 if (les.template and les.template not in avoid_templates) else 1
            unplayed = _play_status_rank(pk, les.id)
            weak_or_note = 0 if (les.domain in weak_domains or les.domain in note_domains) else 1
            if les.domain not in used_domains and les.domain != cur_domain:
                dom_div = 0
            elif les.domain not in used_domains:
                dom_div = 1
            else:
                dom_div = 2
            sa_pref = 0 if les.template in preferred_sa_templates else 1
            same_pack = 0 if (effective_pack and pk == effective_pack) else 1
            tie = _det_int(f"nc:{pid}:{today}:{lesson_id}:{slot_no}:{pk}:{les.id}") % 10000
            if has_prioritized:
                pref_rank = learning_prefs.preference_priority_rank(les, prefs, pack_id=pk)
                cat_id = learning_prefs.resolve_lesson_category(les, pack_id=pk)
                cat_div = 0 if cat_id not in used_rec_cats else 1
                return (same_tpl, pref_rank, cat_div, unplayed, dom_div, weak_or_note, sa_pref, same_pack, tie)
            return (same_tpl, unplayed, dom_div, weak_or_note, sa_pref, same_pack, tie)

        cand_pool.sort(key=_rec_score)
        best_pk, best_les, _ = cand_pool[0]
        _append_rec(best_pk, best_les, qslot=pending_slot_by_lid.get(best_les.id))

    return {
        "current_lesson_id": lesson_id,
        "current_title": cur_title,
        "current_template": cur_template,
        "current_difficulty": cur_diff_code,
        "age_tier": age_tier,
        "items": items,
    }
