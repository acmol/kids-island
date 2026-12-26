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

from .courses import CourseStore, Lesson, LoadedPack, is_retired_lesson_spec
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
    "ai_theater",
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


def _iter_playable_lessons(courses: CourseStore) -> list[tuple[str, Lesson, int]]:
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


def _pick_wrong_review_candidate(
    conn: sqlite3.Connection,
    pid: int,
    courses: CourseStore,
    today: str,
    *,
    exclude_lesson_ids: set[str] | None = None,
) -> tuple[sqlite3.Row, LoadedPack, Lesson] | None:
    excluded = exclude_lesson_ids or set()
    rows = conn.execute(
        "SELECT * FROM wrong_review_queue WHERE profile_id=? AND status='pending' "
        "ORDER BY CASE WHEN next_review_day <= ? THEN 0 ELSE 1 END ASC, "
        "box_level ASC, next_review_day ASC, id ASC",
        (pid, today),
    ).fetchall()

    # 优先挑选支持 6 大变式引擎且可玩的模板课
    best_fallback: tuple[sqlite3.Row, LoadedPack, Lesson] | None = None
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
        if les.template in SUPPORTED_VARIANT_TEMPLATES:
            return row, lp, les
        if best_fallback is None:
            best_fallback = (row, lp, les)
    return best_fallback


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
) -> tuple[str, Lesson, int]:
    pool = [item for item in playable if item[1].id not in exclude_ids]
    if not pool:
        pool = list(playable)

    tpl_rank = {t: i for i, t in enumerate(preferred_templates)}

    def _score(item: tuple[str, Lesson, int]) -> tuple[int, int, int, int, int, int]:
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
        return (in_pref_tpl, warmup_pref, unplayed, dom_pref, dom_div, t_pos * 10000 + tie)

    pool.sort(key=_score)
    return pool[0]


def _make_review_slot(row: sqlite3.Row, lp: LoadedPack, les: Lesson, *, reroll_count: int = 0) -> dict[str, Any]:
    seed = max(1, int(row["variant_seed"] or 1))
    _, vmeta = generate_variant_args(les.template, les.args, seed=seed, lesson_title=les.title)
    return {
        "slot_index": 0,
        "role": "review",
        "badge": "错题小怪兽",
        "subtitle": vmeta["summary"],
        "pack_id": lp.pack.pack_id,
        "lesson_id": les.id,
        "title": les.title or les.id,
        "domain": les.domain,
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
    return {
        "slot_index": slot_index,
        "role": role,
        "badge": badge,
        "subtitle": subtitle,
        "pack_id": pack_id,
        "lesson_id": les.id,
        "title": les.title or les.id,
        "domain": les.domain,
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


def _build_initial_slots(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    courses: CourseStore,
    today: str,
    *,
    pack_id: str | None = None,
) -> list[dict[str, Any]]:
    pid = int(profile["id"])
    all_playable = _iter_playable_lessons(courses)
    if not all_playable:
        return []
    age_tier = _resolve_age_tier(conn, profile, courses, pack_id=pack_id)
    playable = _filter_playable_by_age_tier(all_playable, age_tier, pack_id=pack_id)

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
    slots: list[dict[str, Any]] = []

    # 槽 0：错题变式巩固关（有未攻克错题）或轻松热身关（无错题新档）
    wr = _pick_wrong_review_candidate(conn, pid, courses, today)
    if wr is not None:
        wrow, wlp, wles = wr
        slots.append(_make_review_slot(wrow, wlp, wles))
        used_ids.add(wles.id)
        used_domains.add(wles.domain)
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
        )
        slots.append(_make_regular_slot(0, "warmup", pk0, les0))
        used_ids.add(les0.id)
        used_domains.add(les0.domain)

    # 槽 1：今日新发现（优先 S/A 王牌课 + 家长关注领域）
    pk1, les1, _ = _pick_from_pool(
        playable,
        preferred_templates=EXPLORE_TEMPLATES,
        cleared_ids=cleared_ids,
        exclude_ids=used_ids,
        preferred_domains=note_domains,
        avoid_domains=used_domains,
        seed_key=f"dq:{pid}:{today}:slot1",
    )
    slots.append(_make_regular_slot(1, "explore", pk1, les1))
    used_ids.add(les1.id)
    used_domains.add(les1.domain)

    # 槽 2：惊喜彩蛋关（互动/共创/趣味关）
    pk2, les2, _ = _pick_from_pool(
        playable,
        preferred_templates=BONUS_TEMPLATES,
        cleared_ids=cleared_ids,
        exclude_ids=used_ids,
        preferred_domains=set(),
        avoid_domains=used_domains,
        seed_key=f"dq:{pid}:{today}:slot2",
    )
    slots.append(_make_regular_slot(2, "bonus", pk2, les2))
    return slots


def _format_quest_response(
    pid: int,
    day: str,
    slots: list[dict[str, Any]],
    completed_indices: list[int],
    chest_opened: bool,
    chest_reward: dict[str, Any] | None,
    wrong_counts: dict[str, int],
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
    return {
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
    if row is None:
        slots = _build_initial_slots(conn, profile, courses, today, pack_id=pack_id)
        conn.execute(
            "INSERT INTO daily_quests(profile_id, day, slots_json, completed_slots, chest_opened, chest_reward_json, generated_at, updated_at) "
            "VALUES (?,?,?,?,0,'{}',?,?)",
            (pid, today, json.dumps(slots, ensure_ascii=False), "[]", now, now),
        )
        conn.commit()
        return _format_quest_response(pid, today, slots, [], False, None, wrong_counts)

    slots = json.loads(row["slots_json"] or "[]")
    completed = json.loads(row["completed_slots"] or "[]")
    chest_opened = bool(row["chest_opened"])
    chest_reward = json.loads(row["chest_reward_json"] or "{}") or None

    # 若今日原本生成时无错题（slot0=warmup 且未完成），而当前新增了未攻克错题，则平滑把 slot0 升级为错题变式关
    if (
        slots
        and 0 not in completed
        and slots[0].get("role") == "warmup"
        and wrong_counts["pending_wrong_count"] > 0
    ):
        other_ids = {str(s.get("lesson_id") or "") for s in slots[1:]}
        wr = _pick_wrong_review_candidate(conn, pid, courses, today, exclude_lesson_ids=other_ids)
        if wr is not None:
            wrow, wlp, wles = wr
            slots[0] = _make_review_slot(wrow, wlp, wles, reroll_count=int(slots[0].get("reroll_count") or 0))
            conn.execute(
                "UPDATE daily_quests SET slots_json=?, updated_at=? WHERE profile_id=? AND day=?",
                (json.dumps(slots, ensure_ascii=False), now, pid, today),
            )
            conn.commit()

    return _format_quest_response(pid, today, slots, completed, chest_opened, chest_reward, wrong_counts)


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

    if slot_index == 0 and cur.get("role") == "review":
        # 优先切下一条待复习错题；若仅剩这一条，则递增 variant_seed 换一套新变式
        alt = _pick_wrong_review_candidate(conn, pid, courses, today, exclude_lesson_ids=exclude_ids)
        if alt is not None:
            wrow, wlp, wles = alt
            slots[0] = _make_review_slot(wrow, wlp, wles, reroll_count=reroll_n)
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
                if row and found:
                    slots[0] = _make_review_slot(row, found[0], found[1], reroll_count=reroll_n)
    else:
        all_playable = _iter_playable_lessons(courses)
        age_tier = _resolve_age_tier(conn, profile, courses, pack_id=pack_id)
        playable = _filter_playable_by_age_tier(all_playable, age_tier, pack_id=pack_id)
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
        )
        role = str(cur.get("role") or ("warmup" if slot_index == 0 else ("explore" if slot_index == 1 else "bonus")))
        slots[slot_index] = _make_regular_slot(slot_index, role, pk, les, reroll_count=reroll_n)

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
