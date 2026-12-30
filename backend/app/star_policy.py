"""启蒙岛星星激励、统一 tainted_by_ai 默认清零安全阀、双专属 ack 契约与后端硬约束引擎（目标 #714 · 方案 A 平衡教育版）。"""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import learning_memory

log = logging.getLogger("kids.star_policy")

# ---------- 【用户已定】双场景专属固定文本 ack 契约 ----------
CUSTOM_GAME_ACK = (
    "我知道积分是用来奖励学习到新知识的，必须严防孩子诱导、把控难度匹配、遵守重复游玩递减与每日上限"
)
JS_INJECT_ACK = (
    "我知道如果演示有可能让用户无法获得学习提升，积分会默认清0，如果想使用keep_score保留积分，必须确保用户还能获得学习成长"
)

# ---------- 方案 A（平衡教育版）默认常量 ----------
DEFAULT_DAILY_TOTAL_LIMIT = 15
DEFAULT_DAILY_AI_LIMIT = 8
MIN_DAILY_TOTAL_LIMIT = 5
MAX_DAILY_TOTAL_LIMIT = 30
MIN_DAILY_AI_LIMIT = 0
MAX_DAILY_AI_LIMIT = 15

AI_GLOBAL_COOLDOWN_SEC = 90
SAME_SKILL_COOLDOWN_SEC = 600
VOICE_COOLDOWN_SEC = 180
REPEAT_DECAY_WINDOW_DAYS = 7

AI_SOURCE_TYPES = ("ai_custom_game", "voice_interaction", "js_inject_keep_score")

# 难度档 -> (单局硬上限星数, 最短客观耗时秒, 最少有效题数, 最低正确率)
TIER_RULES: dict[str, dict[str, Any]] = {
    "L1_intro": {"max_stars": 1, "min_duration_sec": 15, "min_questions": 3, "min_accuracy": 0.0},
    "L2_practice": {"max_stars": 2, "min_duration_sec": 25, "min_questions": 4, "min_accuracy": 0.70},
    "L3_challenge": {"max_stars": 3, "min_duration_sec": 40, "min_questions": 5, "min_accuracy": 0.80},
    "voice_breakthrough": {"max_stars": 1, "min_duration_sec": 0, "min_questions": 0, "min_accuracy": 0.0},
}


# ---------- Pydantic 请求模型 ----------
class DemoModeBody(BaseModel):
    profile_id: int | None = None
    enabled: bool = True
    session_id: str | None = Field(default=None, max_length=80)
    reason: str = Field(default="AI 演示/代玩示范", max_length=160)


class GameSessionStartBody(BaseModel):
    source_type: Literal["builtin", "ai_custom_game", "remix", "dynamic_lesson"] = "builtin"
    lesson_id: str = Field(default="", max_length=128)
    title: str = Field(default="", max_length=120)
    domain: str = Field(default="", max_length=32)
    template: str = Field(default="", max_length=64)
    play_mode: Literal["normal", "demo"] = "normal"


class GameSessionTaintBody(BaseModel):
    session_id: str | None = Field(default=None, max_length=80)
    taint_reason: Literal["host_js_injected", "sandbox_js_injected", "ai_custom_game", "ai_demo"] = "host_js_injected"
    detail: str = Field(default="", max_length=200)
    code: str | None = Field(default=None, max_length=16000)


class GameSessionFinishBody(BaseModel):
    session_id: str | None = Field(default=None, max_length=80)
    game_name: str = Field(default="", max_length=120)
    lesson_id: str = Field(default="", max_length=128)
    domain: str = Field(default="", max_length=32)
    cleared: bool = True
    score: int | None = Field(default=None, ge=0, le=100)
    valid_questions: int = Field(default=0, ge=0, le=500)
    correct_count: int = Field(default=0, ge=0, le=500)
    wrong_count: int = Field(default=0, ge=0, le=500)
    host_duration_sec: int | None = Field(default=None, ge=0, le=10800)
    evidence: dict[str, Any] = Field(default_factory=dict)


class AwardStarsBody(BaseModel):
    profile_id: int | None = None
    source_type: Literal["ai_custom_game", "voice_interaction"] = "ai_custom_game"
    reward_stars: int | None = None
    ack: str | None = None
    difficulty_tier: Literal["L1_intro", "L2_practice", "L3_challenge", "voice_breakthrough"] = "L1_intro"
    domain: str = Field(default="math", max_length=32)
    skill_tag: str = Field(default="general_practice", min_length=2, max_length=64)
    knowledge_points: list[str] | None = Field(default=None, max_length=16)
    meta: dict[str, Any] | None = None
    title: str = Field(default="", max_length=120)
    game_session_id: str | None = Field(default=None, max_length=80)
    reason: str = Field(default="", max_length=240)
    idempotency_key: str | None = Field(default=None, max_length=120)
    # 可选客观补充（后端以 session 宿主记录为准，不轻信沙箱夸大值）
    valid_questions: int | None = Field(default=None, ge=0, le=500)
    correct_count: int | None = Field(default=None, ge=0, le=500)
    duration_sec: int | None = Field(default=None, ge=0, le=10800)


class KeepScoreAfterJsInjectBody(BaseModel):
    profile_id: int | None = None
    game_session_id: str | None = Field(default=None, max_length=80)
    keep_score: int | None = None
    ack: str | None = None
    difficulty_tier: Literal["L1_intro", "L2_practice", "L3_challenge"] = "L1_intro"
    domain: str = Field(default="math", max_length=32)
    skill_tag: str = Field(default="general_practice", min_length=2, max_length=64)
    knowledge_points: list[str] | None = Field(default=None, max_length=16)
    meta: dict[str, Any] | None = None
    title: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=240)
    idempotency_key: str | None = Field(default=None, max_length=120)
    valid_questions: int | None = Field(default=None, ge=0, le=500)
    correct_count: int | None = Field(default=None, ge=0, le=500)
    duration_sec: int | None = Field(default=None, ge=0, le=10800)


def extract_meta_knowledge(
    meta: Any,
    *,
    fallback_domain: str = "math",
    fallback_skill_tag: str = "general_practice",
    explicit_knowledge_points: list[str] | None = None,
) -> dict[str, Any]:
    """兼容 #735 关卡 meta（dict 或 Pydantic LessonMeta，含 category 与多知识点数组 knowledge_points）；未挂 meta 时平稳回退现有字段。"""
    if hasattr(meta, "model_dump"):
        m = meta.model_dump()
    elif isinstance(meta, dict):
        m = meta
    else:
        m = {}
    raw_cat = str(m.get("category") or "").strip().lower()
    category = raw_cat or (fallback_domain or "math").strip().lower()
    raw_kps: list[Any] = []
    if isinstance(explicit_knowledge_points, list) and explicit_knowledge_points:
        raw_kps.extend(explicit_knowledge_points)
    if isinstance(m.get("knowledge_points"), list):
        raw_kps.extend(m["knowledge_points"])
    kps: list[str] = []
    for item in raw_kps:
        if isinstance(item, str) and item.strip():
            val = item.strip().lower()[:64]
        elif isinstance(item, dict):
            val = str(item.get("id") or item.get("skill_tag") or item.get("code") or "").strip().lower()[:64]
        else:
            val = ""
        if val and val not in kps:
            kps.append(val)
    if not kps:
        fb = (fallback_skill_tag or "general_practice").strip().lower()[:64]
        if fb:
            kps = [fb]
    return {
        "category": category,
        "knowledge_points": kps,
        "primary_skill_tag": kps[0] if kps else "general_practice",
        "from_meta": bool(raw_cat or m.get("knowledge_points")),
    }


class StarSettingsPatchBody(BaseModel):
    daily_total_limit: int | None = Field(default=None, ge=MIN_DAILY_TOTAL_LIMIT, le=MAX_DAILY_TOTAL_LIMIT)
    daily_ai_limit: int | None = Field(default=None, ge=MIN_DAILY_AI_LIMIT, le=MAX_DAILY_AI_LIMIT)
    repeat_decay_enabled: bool | None = None
    ai_award_paused: bool | None = None


class ParentStarAdjustBody(BaseModel):
    delta: int = Field(ge=-30, le=30)
    reason: str = Field(min_length=2, max_length=200)


# ---------- 配置与配额辅助 ----------
def get_star_settings(conn: sqlite3.Connection, pid: int, now: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM profile_star_settings WHERE profile_id=?", (pid,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT OR IGNORE INTO profile_star_settings(profile_id,daily_total_limit,daily_ai_limit,"
            "repeat_decay_enabled,ai_award_paused,updated_at) VALUES (?,?,?,?,?,?)",
            (pid, DEFAULT_DAILY_TOTAL_LIMIT, DEFAULT_DAILY_AI_LIMIT, 1, 0, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM profile_star_settings WHERE profile_id=?", (pid,)).fetchone()
    return {
        "profile_id": pid,
        "daily_total_limit": int(row["daily_total_limit"]),
        "daily_ai_limit": int(row["daily_ai_limit"]),
        "repeat_decay_enabled": bool(row["repeat_decay_enabled"]),
        "ai_award_paused": bool(row["ai_award_paused"]),
        "updated_at": row["updated_at"],
    }


def update_star_settings(conn: sqlite3.Connection, pid: int, patch: StarSettingsPatchBody, now: str) -> dict[str, Any]:
    cur = get_star_settings(conn, pid, now)
    daily_total = patch.daily_total_limit if patch.daily_total_limit is not None else cur["daily_total_limit"]
    daily_ai = patch.daily_ai_limit if patch.daily_ai_limit is not None else cur["daily_ai_limit"]
    decay_en = patch.repeat_decay_enabled if patch.repeat_decay_enabled is not None else cur["repeat_decay_enabled"]
    paused = patch.ai_award_paused if patch.ai_award_paused is not None else cur["ai_award_paused"]
    # AI 子上限自动不大于总上限
    if daily_ai > daily_total:
        daily_ai = daily_total
    conn.execute(
        "UPDATE profile_star_settings SET daily_total_limit=?, daily_ai_limit=?, repeat_decay_enabled=?, "
        "ai_award_paused=?, updated_at=? WHERE profile_id=?",
        (daily_total, daily_ai, 1 if decay_en else 0, 1 if paused else 0, now, pid),
    )
    conn.commit()
    return get_star_settings(conn, pid, now)


def canonical_skill_key_for(domain: str, skill_tag: str, difficulty_tier: str) -> str:
    dom = (domain or "general").strip().lower()
    tag = (skill_tag or "general_practice").strip().lower()
    tier = (difficulty_tier or "L1_intro").strip()
    return f"skill:{dom}:{tag}:{tier}"


def _today_usage_counts(conn: sqlite3.Connection, pid: int, day: str) -> tuple[int, int, int]:
    tot = int(
        conn.execute(
            "SELECT COALESCE(SUM(awarded_stars),0) FROM star_ledger "
            "WHERE profile_id=? AND day=? AND awarded_stars>0 AND source_type!='parent_adjust'",
            (pid, day),
        ).fetchone()[0]
    )
    ai_tot = int(
        conn.execute(
            "SELECT COALESCE(SUM(awarded_stars),0) FROM star_ledger "
            "WHERE profile_id=? AND day=? AND awarded_stars>0 AND source_type IN ('ai_custom_game','voice_interaction','js_inject_keep_score')",
            (pid, day),
        ).fetchone()[0]
    )
    blocked = int(
        conn.execute(
            "SELECT COUNT(*) FROM star_ledger WHERE profile_id=? AND day=? AND decision_status NOT IN ('awarded','already_best')",
            (pid, day),
        ).fetchone()[0]
    )
    return tot, ai_tot, blocked


def _cooldowns(conn: sqlite3.Connection, pid: int, now_ts: float, skill_key: str | None = None) -> dict[str, int]:
    last_ai = conn.execute(
        "SELECT MAX(created_ts) FROM star_ledger WHERE profile_id=? AND awarded_stars>0 "
        "AND source_type IN ('ai_custom_game','voice_interaction','js_inject_keep_score')",
        (pid,),
    ).fetchone()[0]
    last_voice = conn.execute(
        "SELECT MAX(created_ts) FROM star_ledger WHERE profile_id=? AND awarded_stars>0 AND source_type='voice_interaction'",
        (pid,),
    ).fetchone()[0]
    global_rem = max(0, int(round(AI_GLOBAL_COOLDOWN_SEC - (now_ts - float(last_ai))))) if last_ai is not None else 0
    voice_rem = max(0, int(round(VOICE_COOLDOWN_SEC - (now_ts - float(last_voice))))) if last_voice is not None else 0
    skill_rem = 0
    if skill_key:
        last_sk = conn.execute(
            "SELECT MAX(created_ts) FROM star_ledger WHERE profile_id=? AND awarded_stars>0 AND canonical_skill_key=?",
            (pid, skill_key),
        ).fetchone()[0]
        if last_sk is not None:
            skill_rem = max(0, int(round(SAME_SKILL_COOLDOWN_SEC - (now_ts - float(last_sk)))))
    return {
        "global_cooldown_remaining_sec": global_rem,
        "voice_cooldown_remaining_sec": voice_rem,
        "skill_cooldown_remaining_sec": skill_rem,
    }


def _recent_skill_awards(conn: sqlite3.Connection, pid: int, skill_key: str, today: str) -> int:
    start_day = (date.fromisoformat(today) - timedelta(days=REPEAT_DECAY_WINDOW_DAYS - 1)).isoformat()
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM star_ledger WHERE profile_id=? AND canonical_skill_key=? "
            "AND day>=? AND awarded_stars>0 AND play_mode!='demo' AND source_type!='parent_adjust'",
            (pid, skill_key, start_day),
        ).fetchone()[0]
    )


def compute_decay(
    conn: sqlite3.Connection,
    pid: int,
    *,
    domain: str,
    skill_tag: str,
    difficulty_tier: str,
    base_stars: int,
    today: str,
    repeat_decay_enabled: bool,
    knowledge_points: list[str] | None = None,
) -> tuple[float, int, int, bool]:
    """返回 (decay_factor, decayed_stars, recent_7d_awards, mastered)。
    兼容 #735 多知识点数组：若包含任一未熟练的新知识点，不会因旧知识点已熟练而误归零；全部均已熟练才按 mastered 归零。
    """
    kps = [k.strip().lower() for k in (knowledge_points or []) if isinstance(k, str) and k.strip()]
    if not kps:
        kps = [skill_tag.strip().lower()]
    primary_key = canonical_skill_key_for(domain, kps[0], difficulty_tier)
    recent = _recent_skill_awards(conn, pid, primary_key, today)
    mastered = all(learning_memory.is_skill_mastered(conn, pid, domain, kp) for kp in kps)
    if not repeat_decay_enabled:
        return 1.0, base_stars, recent, mastered
    if mastered:
        return 0.0, 0, recent, True
    if recent == 0:
        return 1.0, base_stars, recent, False
    if recent == 1:
        return 0.5, base_stars // 2, recent, False
    return 0.0, 0, recent, False


# ---------- 游戏会话与污点安全阀管理 ----------
JS_INJECT_KEEP_SCORE_HINT = (
    "【计星安全阀提醒】本次写操作注入已默认暂停本局计星（tainted_by_ai=true）。"
    "①若本次仅为纯样式/排版/可读性修复或未降难、未替答的无损辅助且由孩子独立答题，"
    "无需等孩子开口请求，请立即在当前关通关或切关前主动调用 keep_score_after_js_inject（传 keep_score=1..3、reason 与 JS 注入专属 ack）"
    "恢复孩子获得星星的资格并温和告知用户（通关前调用可预开启保分资格，通关时自动结算；通关后切关前调用可立即补发；若通关时尚未保分也请主动提醒一次）；"
    "②若本次属于改题/降难/替答，严禁保分，请提前告知孩子和家长本局不计星。"
)
AUTO_PURE_STYLE_KEEP_SCORE_HINT = (
    "本次仅为纯样式/排版调整，系统已自动预开启本局保分资格（无需孩子开口请求，也可在通关或切关前调 keep_score_after_js_inject 调整），"
    "待孩子独立通关时将按真实成绩与防刷星规则自动发放星星（家长看板会留痕）。"
    "若后续发生非纯样式改题/替答注入或进入示范模式，预保分将自动撤销。"
)
DEMO_MODE_NO_KEEP_HINT = (
    "当前局处于 AI 演示/代玩模式（play_mode=demo），单向锁定不计星，严禁保分；"
    "示范后请引导小朋友点「轮到我来试试！」重新独立挑战赢星星。"
)


def format_keep_score_reject_user_message(
    status_code: str,
    detail: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """将保分/加星被拒原因转为孩子与家长一眼懂的温和童语：(短角标文案, 完整结算提示)。"""
    info = detail if isinstance(detail, dict) else {}
    if status_code == "rejected_cooldown":
        skill_rem = int(info.get("skill_cooldown_remaining_sec") or 0)
        global_rem = int(info.get("global_cooldown_remaining_sec") or 0)
        rem = max(skill_rem, global_rem, int(info.get("cooldown_remaining_sec") or 0))
        if skill_rem > 0 and skill_rem >= global_rem:
            mins = max(1, (skill_rem + 59) // 60)
            return (
                f"这关刚领过星星 · 约 {mins} 分钟后再来",
                f"这个小本领刚刚才领过星星（还需等约 {mins} 分钟），换个新关卡玩马上就能继续攒星星哦！",
            )
        if rem > 0:
            return (
                f"刚领过星星 · 约 {rem} 秒后再攒",
                f"刚刚才领过一次星星，先歇一小会儿（约 {rem} 秒后）再闯关就能继续攒星星啦！",
            )
        return (
            "刚领过星星 · 稍等一会儿再攒",
            "刚刚才领过一次星星，先歇一小会儿再闯关就能继续攒星星啦！",
        )
    if status_code == "decayed_to_zero":
        if info.get("is_mastered"):
            return (
                "这关已经很熟练啦 · 换新关赢星星",
                "这个小本领你已经非常熟练啦，重复玩同一关不再加星，去挑战新关卡或更难的题就能赢新星星哦！",
            )
        return (
            "最近这关玩过好几次啦 · 换新关赢星星",
            "这一关最近已经拿过好几次星星啦，重复玩同一关不再额外加星，换个新关卡就能继续赢星星哦！",
        )
    if status_code == "capped_daily":
        earned = info.get("daily_earned")
        limit = info.get("daily_limit")
        quota_tail = f"（今日已攒 {earned}/{limit} 颗）" if earned is not None and limit is not None else ""
        return (
            "今天的星星罐子装满啦 · 明天继续攒",
            f"今天的星星罐子已经装满啦{quota_tail}，你真努力！现在可以继续开心玩，明天再来攒新星星哦！",
        )
    if status_code == "capped_ai_daily":
        earned = info.get("ai_daily_earned")
        limit = info.get("ai_daily_limit")
        quota_tail = f"（今日已用 {earned}/{limit} 颗）" if earned is not None and limit is not None else ""
        return (
            "今天波波留星次数用完啦 · 自己闯关照样赢",
            f"今天波波帮忙保留星星的额度已经用完啦{quota_tail}，点「轮到我来试试！」自己独立闯关照样可以攒普通星星哦！",
        )
    if status_code == "rejected_paused":
        return (
            "爸爸妈妈暂停了波波留星 · 自己闯关可赢星",
            "爸爸妈妈暂时关闭了波波发星功能，点「轮到我来试试！」自己独立闯关就能正常赢星星哦！",
        )
    if status_code == "rejected_trivial":
        return (
            "这局玩得太快啦 · 再认真玩一局赢星星",
            "这局答题时间或题数还不够，慢慢认真再来一局就能拿到星星啦！",
        )
    return (
        "这局暂未获得星星 · 点「轮到我来试试！」赢星星",
        "这局暂时没能领到星星，点「轮到我来试试！」自己独立闯关就能赢星星哦！",
    )


def build_js_inject_keep_score_hint(sess: dict[str, Any] | None) -> dict[str, Any]:
    """为 stage_eval / taint / lesson.completed 等响应生成统一的计星污点与保分引导字段（目标 #1035 / #1044）。"""
    if not sess:
        return {
            "score_tainted": False,
            "tainted_by_ai": False,
            "game_session_id": None,
            "keep_score_available": False,
            "keep_score_armed": False,
            "auto_pure_style_keep_score": False,
            "keep_score_tool": "keep_score_after_js_inject",
            "keep_score_hint": None,
        }
    tainted = bool(sess.get("tainted_by_ai"))
    js_inj = bool(sess.get("js_injected"))
    is_demo = sess.get("play_mode") == "demo" or sess.get("taint_reason") == "ai_demo"
    kept = bool(sess.get("keep_score_applied"))
    armed = bool(sess.get("keep_score_armed"))
    auto_pure = bool(sess.get("auto_pure_style_keep_score"))
    sid = sess.get("session_id")
    if is_demo:
        return {
            "score_tainted": True,
            "tainted_by_ai": True,
            "game_session_id": sid,
            "keep_score_available": False,
            "keep_score_armed": False,
            "auto_pure_style_keep_score": False,
            "keep_score_tool": "keep_score_after_js_inject",
            "keep_score_hint": DEMO_MODE_NO_KEEP_HINT,
        }
    if js_inj and not kept:
        return {
            "score_tainted": True,
            "tainted_by_ai": True,
            "game_session_id": sid,
            "keep_score_available": True,
            "keep_score_armed": armed,
            "auto_pure_style_keep_score": auto_pure,
            "keep_score_tool": "keep_score_after_js_inject",
            "keep_score_hint": (
                AUTO_PURE_STYLE_KEEP_SCORE_HINT
                if auto_pure
                else (
                    "本局已预开启保分资格，待孩子独立通关将自动结算星星。"
                    if armed
                    else JS_INJECT_KEEP_SCORE_HINT
                )
            ),
        }
    return {
        "score_tainted": tainted and not kept,
        "tainted_by_ai": tainted,
        "game_session_id": sid,
        "keep_score_available": False,
        "keep_score_armed": False,
        "auto_pure_style_keep_score": False,
        "keep_score_tool": "keep_score_after_js_inject",
        "keep_score_hint": None,
    }


def _session_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    try:
        ev = json.loads(row["evidence_json"] or "{}")
    except Exception:
        ev = {}
    preauth = ev.get("preauth_keep_score") if isinstance(ev, dict) else None
    keep_score_armed = bool(
        isinstance(preauth, dict)
        and preauth.get("ack_verified") is True
        and int(preauth.get("armed_js_inject_count") or -1) == int(row["js_inject_count"])
        and not bool(row["keep_score_applied"])
        and row["play_mode"] != "demo"
        and row["taint_reason"] != "ai_demo"
    )
    auto_pure_style = bool(keep_score_armed and isinstance(preauth, dict) and preauth.get("auto_pure_style") is True)
    return {
        "session_id": row["session_id"],
        "profile_id": int(row["profile_id"]),
        "source_type": row["source_type"],
        "lesson_id": row["lesson_id"],
        "title": row["title"],
        "domain": row["domain"],
        "template": row["template"],
        "play_mode": row["play_mode"],
        "tainted_by_ai": bool(row["tainted_by_ai"]),
        "taint_reason": row["taint_reason"],
        "js_injected": bool(row["js_injected"]),
        "js_inject_count": int(row["js_inject_count"]),
        "keep_score_applied": bool(row["keep_score_applied"]),
        "keep_score_armed": keep_score_armed,
        "auto_pure_style_keep_score": auto_pure_style,
        "keep_score_stars": int(row["keep_score_stars"]),
        "started_at": row["started_at"],
        "started_ts": float(row["started_ts"]),
        "ended_at": row["ended_at"],
        "host_duration_sec": int(row["host_duration_sec"]),
        "valid_questions": int(row["valid_questions"]),
        "correct_count": int(row["correct_count"]),
        "wrong_count": int(row["wrong_count"]),
        "score": row["score"],
        "cleared": bool(row["cleared"]),
        "status": row["status"],
    }


def get_active_session(conn: sqlite3.Connection, pid: int, session_id: str | None = None) -> sqlite3.Row | None:
    if session_id:
        return conn.execute(
            "SELECT * FROM game_sessions WHERE session_id=? AND profile_id=?",
            (session_id, pid),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM game_sessions WHERE profile_id=? AND status IN ('active','finished') "
        "ORDER BY started_ts DESC, rowid DESC LIMIT 1",
        (pid,),
    ).fetchone()


def start_game_session(
    conn: sqlite3.Connection,
    pid: int,
    *,
    source_type: str = "builtin",
    lesson_id: str = "",
    title: str = "",
    domain: str = "",
    template: str = "",
    play_mode: str = "normal",
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    sid = f"gs-{secrets.token_hex(8)}"
    is_custom = source_type in ("ai_custom_game", "remix", "dynamic_lesson") or template in ("ai_remix_html", "html") or lesson_id.startswith("remix-")
    tainted = 1 if (play_mode == "demo" or is_custom) else 0
    taint_reason = "ai_demo" if play_mode == "demo" else ("ai_custom_game" if is_custom else "")
    # 将同档案此前未关闭的旧 active 会话标记为 superseded，避免旧局污点误串到新局
    conn.execute(
        "UPDATE game_sessions SET status='superseded' WHERE profile_id=? AND status='active'",
        (pid,),
    )
    conn.execute(
        """INSERT INTO game_sessions(session_id,profile_id,source_type,lesson_id,title,domain,template,
           play_mode,tainted_by_ai,taint_reason,js_injected,js_inject_count,keep_score_applied,keep_score_stars,
           started_at,started_ts,status)
           VALUES (?,?,?,?,?,?,?,?,?,?,0,0,0,0,?,?,'active')""",
        (sid, pid, source_type, lesson_id, title[:120], domain, template, play_mode, tainted, taint_reason, now, now_ts),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (sid,)).fetchone()
    log.info("game_session.start profile=%s sid=%s source=%s tainted=%s reason=%s", pid, sid, source_type, bool(tainted), taint_reason)
    return _session_dict(row)  # type: ignore[return-value]


def set_session_demo_mode(
    conn: sqlite3.Connection,
    pid: int,
    *,
    enabled: bool,
    session_id: str | None,
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    row = get_active_session(conn, pid, session_id)
    if not enabled:
        if row is not None and row["play_mode"] == "demo":
            raise HTTPException(
                409,
                detail={
                    "error": "demo_mode_locked",
                    "message": "AI 演示/代玩模式单向锁定，禁止中途切回 normal 计星；请点击「轮到我来试试！」重开一局干净的新挑战。",
                    "session_id": row["session_id"],
                },
            )
        return {"ok": True, "play_mode": "normal", "tainted_by_ai": False, "session": _session_dict(row)}

    if row is None or row["status"] == "settled":
        sess = start_game_session(conn, pid, source_type="builtin", play_mode="demo", now=now, now_ts=now_ts)
        return {"ok": True, "play_mode": "demo", "tainted_by_ai": True, "taint_reason": "ai_demo", "session": sess}

    conn.execute(
        "UPDATE game_sessions SET play_mode='demo', tainted_by_ai=1, taint_reason='ai_demo' WHERE session_id=?",
        (row["session_id"],),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (row["session_id"],)).fetchone()
    log.info("game_session.demo_mode profile=%s sid=%s locked=True", pid, row["session_id"])
    return {
        "ok": True,
        "play_mode": "demo",
        "tainted_by_ai": True,
        "taint_reason": "ai_demo",
        "session": _session_dict(updated),
    }


def mark_session_taint(
    conn: sqlite3.Connection,
    pid: int,
    *,
    taint_reason: str,
    session_id: str | None = None,
    detail: str = "",
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    row = get_active_session(conn, pid, session_id)
    if row is None or row["status"] == "settled":
        created = start_game_session(conn, pid, source_type="builtin", now=now, now_ts=now_ts)
        row = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (created["session_id"],)).fetchone()
    assert row is not None
    sid = row["session_id"]
    is_js = taint_reason in ("host_js_injected", "sandbox_js_injected")
    # 若已是 ai_demo 单向锁定，则保留 ai_demo 原因（不降级为可 keep_score）
    next_reason = "ai_demo" if row["play_mode"] == "demo" or row["taint_reason"] == "ai_demo" else taint_reason
    next_play_mode = "demo" if next_reason == "ai_demo" else row["play_mode"]
    ev = json.loads(row["evidence_json"] or "{}")
    taints = list(ev.get("taints") or [])
    taints.append({"reason": taint_reason, "detail": detail[:120], "at": now})
    ev["taints"] = taints[-10:]
    # 安全红线：一旦发生新的写操作 JS 注入或切入 demo，立即撤销此前预开启的保分授权，防止先保后作弊
    if is_js or next_reason == "ai_demo":
        ev.pop("preauth_keep_score", None)
    conn.execute(
        "UPDATE game_sessions SET play_mode=?, tainted_by_ai=1, taint_reason=?, "
        "js_injected=CASE WHEN ? THEN 1 ELSE js_injected END, "
        "js_inject_count=js_inject_count + CASE WHEN ? THEN 1 ELSE 0 END, "
        "evidence_json=? WHERE session_id=?",
        (next_play_mode, next_reason, 1 if is_js else 0, 1 if is_js else 0, json.dumps(ev, ensure_ascii=False), sid),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (sid,)).fetchone()
    log.info("game_session.taint profile=%s sid=%s reason=%s js_injected=%s", pid, sid, next_reason, bool(updated["js_injected"]))
    return _session_dict(updated)  # type: ignore[return-value]


def arm_auto_pure_style_keep_score(
    conn: sqlite3.Connection,
    pid: int,
    session_id: str,
    *,
    now: str,
    detail: str = "pure_style_css",
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """后端经 eval_safety 严格验证为纯样式/排版调整后，自动为当前非 demo 活跃局预开启保分资格（目标 #1044）。

    安全红线：
    - 仅由后端在独立通过 eval_safety.classify_eval_code().is_pure_style == True 后调用，绝不接受前端自报布尔标志；
    - demo 局或已结算局绝不预开启；
    - 若同一局后续发生任何非纯样式写操作注入或切入 demo，mark_session_taint 将立即撤销该预保分；
    - 仍保留 js_injected=1 留痕，并在通关结算时严守冷却、重复衰减、每日限额与家长暂停开关。
    """
    row = conn.execute(
        "SELECT * FROM game_sessions WHERE session_id=? AND profile_id=?",
        (session_id, pid),
    ).fetchone()
    if row is None or bool(row["keep_score_applied"]):
        return _session_dict(row), None
    if row["play_mode"] == "demo" or row["taint_reason"] == "ai_demo":
        return _session_dict(row), None
    if row["status"] != "active" or not bool(row["js_injected"]):
        return _session_dict(row), None
    try:
        ev = json.loads(row["evidence_json"] or "{}")
    except Exception:
        ev = {}
    if not isinstance(ev, dict):
        ev = {}
    skill_tag = (row["lesson_id"] or row["session_id"] or "general_practice")[:64]
    ev["preauth_keep_score"] = {
        "keep_score": 3,
        "difficulty_tier": "L3_challenge",
        "domain": (row["domain"] or "math")[:32],
        "skill_tag": skill_tag,
        "knowledge_points": [skill_tag.lower()],
        "meta": None,
        "title": row["title"] or row["lesson_id"] or "",
        "reason": f"纯画面样式调整（系统自动预保分：{detail[:40]}），孩子独立答题通关",
        "ack_verified": True,
        "auto_pure_style": True,
        "armed_at": now,
        "armed_js_inject_count": int(row["js_inject_count"]),
        "idempotency_key": f"keep:{pid}:{row['session_id']}",
    }
    conn.execute(
        "UPDATE game_sessions SET evidence_json=? WHERE session_id=?",
        (json.dumps(ev, ensure_ascii=False), row["session_id"]),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (row["session_id"],)).fetchone()
    sess_dict = _session_dict(updated)
    arm_cmd = {
        "op": "stage.demo_mode",
        "enabled": False,
        "play_mode": "normal",
        "tainted_by_ai": True,
        "taint_reason": row["taint_reason"] or "sandbox_js_injected",
        "keep_score_armed": True,
        "auto_pure_style": True,
        "session_id": row["session_id"],
        "label": "波波调好画面啦 · 独立通关正常赢星星",
    }
    log.info(
        "stars.keep_score_auto_pure_style profile=%s sid=%s inject_cnt=%s",
        pid, row["session_id"], int(row["js_inject_count"]),
    )
    return sess_dict, arm_cmd


def record_session_finish(
    conn: sqlite3.Connection,
    pid: int,
    body: GameSessionFinishBody,
    *,
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    row = get_active_session(conn, pid, body.session_id)
    if row is None:
        created = start_game_session(
            conn,
            pid,
            source_type="ai_custom_game",
            lesson_id=body.lesson_id,
            title=body.game_name,
            domain=body.domain,
            template="html",
            now=now,
            now_ts=now_ts,
        )
        row = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (created["session_id"],)).fetchone()
    assert row is not None
    elapsed = max(0, int(round(now_ts - float(row["started_ts"]))))
    # 客观耗时始终以服务端时钟 (now_ts - started_ts) 为权威基准，杜绝伪造超长耗时，也避免前端本地时钟差异误清零
    obj_dur = elapsed
    ev = json.loads(row["evidence_json"] or "{}")
    ev["finish"] = {
        "game_name": body.game_name[:120],
        "cleared": body.cleared,
        "score": body.score,
        "valid_questions": body.valid_questions,
        "correct_count": body.correct_count,
        "wrong_count": body.wrong_count,
        "host_duration_sec": obj_dur,
        "elapsed_server_sec": elapsed,
        "extra": body.evidence,
        "at": now,
    }
    conn.execute(
        "UPDATE game_sessions SET title=CASE WHEN ?!='' THEN ? ELSE title END, "
        "domain=CASE WHEN ?!='' THEN ? ELSE domain END, "
        "ended_at=?, ended_ts=?, host_duration_sec=?, valid_questions=?, correct_count=?, wrong_count=?, "
        "score=?, cleared=?, evidence_json=?, status='finished' WHERE session_id=?",
        (
            body.game_name,
            body.game_name[:120],
            body.domain,
            body.domain,
            now,
            now_ts,
            obj_dur,
            body.valid_questions,
            body.correct_count,
            body.wrong_count,
            body.score,
            1 if body.cleared else 0,
            json.dumps(ev, ensure_ascii=False),
            row["session_id"],
        ),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM game_sessions WHERE session_id=?", (row["session_id"],)).fetchone()
    return _session_dict(updated)  # type: ignore[return-value]


# ---------- 配额查询 ----------
def get_quota(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    *,
    day: str,
    now: str,
    now_ts: float,
    domain: str | None = None,
    skill_tag: str | None = None,
    difficulty_tier: str | None = None,
) -> dict[str, Any]:
    pid = int(profile["id"])
    cfg = get_star_settings(conn, pid, now)
    tot_earned, ai_earned, blocked_cnt = _today_usage_counts(conn, pid, day)
    tot_rem = max(0, cfg["daily_total_limit"] - tot_earned)
    ai_rem = 0 if cfg["ai_award_paused"] else max(0, min(tot_rem, cfg["daily_ai_limit"] - ai_earned))
    skill_key = (
        canonical_skill_key_for(domain, skill_tag, difficulty_tier or "L1_intro")
        if domain and skill_tag
        else None
    )
    cd = _cooldowns(conn, pid, now_ts, skill_key=skill_key)
    active_sess = _session_dict(get_active_session(conn, pid))
    out: dict[str, Any] = {
        "profile_id": pid,
        "day": day,
        "total_stars": int(profile["stars"]),
        "today_total_earned": tot_earned,
        "daily_total_limit": cfg["daily_total_limit"],
        "daily_total_remaining": tot_rem,
        "today_ai_earned": ai_earned,
        "daily_ai_limit": cfg["daily_ai_limit"],
        "daily_ai_remaining": ai_rem,
        "ai_award_paused": cfg["ai_award_paused"],
        "repeat_decay_enabled": cfg["repeat_decay_enabled"],
        "today_blocked_or_decayed_count": blocked_cnt,
        **cd,
        "active_session": active_sess,
    }
    if domain and skill_tag:
        tier = difficulty_tier if difficulty_tier in TIER_RULES else "L1_intro"
        tier_max = TIER_RULES[tier]["max_stars"]
        factor, decayed, recent, mastered = compute_decay(
            conn,
            pid,
            domain=domain,
            skill_tag=skill_tag,
            difficulty_tier=tier,
            base_stars=tier_max,
            today=day,
            repeat_decay_enabled=cfg["repeat_decay_enabled"],
        )
        out["skill_preview"] = {
            "canonical_skill_key": skill_key,
            "difficulty_tier": tier,
            "tier_max_stars": tier_max,
            "recent_7d_awards": recent,
            "is_mastered": mastered,
            "next_decay_factor": factor,
            "next_max_awardable_stars": min(decayed, ai_rem, tot_rem),
        }
    return out


# ---------- 写入流水与同步工具 ----------
def _insert_ledger(
    conn: sqlite3.Connection,
    *,
    pid: int,
    day: str,
    now: str,
    now_ts: float,
    source_type: str,
    play_mode: str,
    tainted_by_ai: bool,
    taint_reason: str,
    js_injected: bool,
    game_or_lesson_id: str,
    game_session_id: str,
    title: str,
    domain: str,
    skill_tag: str,
    difficulty_tier: str,
    canonical_skill_key: str,
    requested_stars: int,
    decay_factor: float,
    awarded_stars: int,
    balance_after: int,
    ack_verified: bool,
    decision_status: str,
    reason: str,
    evidence: dict[str, Any],
    idempotency_key: str | None = None,
) -> int:
    cur = conn.execute(
        """INSERT INTO star_ledger(
             profile_id,day,created_at,created_ts,source_type,play_mode,tainted_by_ai,taint_reason,js_injected,
             game_or_lesson_id,game_session_id,title,domain,skill_tag,difficulty_tier,canonical_skill_key,
             requested_stars,decay_factor,awarded_stars,balance_after,ack_verified,decision_status,
             reason,evidence_json,idempotency_key
           ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            pid,
            day,
            now,
            now_ts,
            source_type,
            play_mode,
            1 if tainted_by_ai else 0,
            taint_reason,
            1 if js_injected else 0,
            game_or_lesson_id,
            game_session_id,
            title[:120],
            domain,
            skill_tag,
            difficulty_tier,
            canonical_skill_key,
            requested_stars,
            decay_factor,
            awarded_stars,
            balance_after,
            1 if ack_verified else 0,
            decision_status,
            reason[:240],
            json.dumps(evidence, ensure_ascii=False),
            idempotency_key,
        ),
    )
    return int(cur.lastrowid)


def _apply_stars_to_profile(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    delta: int,
    outfits,
) -> tuple[int, list[str]]:
    pid = int(profile["id"])
    cur_stars = int(profile["stars"])
    new_total = max(0, cur_stars + delta)
    owned = set(json.loads(profile["unlocked_outfits"] or "[]"))
    new_outfits = [o.id for o in outfits if o.stars_required <= new_total and o.id not in owned]
    if delta != 0 or new_outfits:
        conn.execute(
            "UPDATE profiles SET stars=?, unlocked_outfits=? WHERE id=?",
            (new_total, json.dumps(sorted(owned | set(new_outfits))), pid),
        )
    return new_total, new_outfits


def build_stars_sync_command(
    *,
    awarded: int,
    total_stars: int,
    daily_earned: int,
    daily_limit: int,
    ai_daily_earned: int,
    ai_daily_limit: int,
    reason: str,
    source_type: str,
    js_injected: bool,
    new_outfits: list[str],
    decision_status: str | None = None,
    rejected_reason: str | None = None,
    rejected_badge: str | None = None,
) -> dict[str, Any]:
    cmd: dict[str, Any] = {
        "op": "stars.sync",
        "awarded": awarded,
        "total_stars": total_stars,
        "daily_earned": daily_earned,
        "daily_limit": daily_limit,
        "ai_daily_earned": ai_daily_earned,
        "ai_daily_limit": ai_daily_limit,
        "reason": reason[:240],
        "source_type": source_type,
        "js_injected": js_injected,
        "new_outfits": new_outfits,
    }
    if decision_status:
        cmd["decision_status"] = decision_status[:40]
    if rejected_reason:
        cmd["rejected_reason"] = rejected_reason[:240]
    if rejected_badge:
        cmd["rejected_badge"] = rejected_badge[:120]
    return cmd


def list_ledger(conn: sqlite3.Connection, pid: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM star_ledger WHERE profile_id=? ORDER BY id DESC LIMIT ?",
        (pid, limit),
    ).fetchall()
    out = []
    for r in rows:
        out.append(
            {
                "id": int(r["id"]),
                "day": r["day"],
                "created_at": r["created_at"],
                "source_type": r["source_type"],
                "play_mode": r["play_mode"],
                "tainted_by_ai": bool(r["tainted_by_ai"]),
                "taint_reason": r["taint_reason"],
                "js_injected": bool(r["js_injected"]),
                "game_or_lesson_id": r["game_or_lesson_id"],
                "game_session_id": r["game_session_id"],
                "title": r["title"],
                "domain": r["domain"],
                "skill_tag": r["skill_tag"],
                "difficulty_tier": r["difficulty_tier"],
                "canonical_skill_key": r["canonical_skill_key"],
                "requested_stars": int(r["requested_stars"]),
                "decay_factor": float(r["decay_factor"]),
                "awarded_stars": int(r["awarded_stars"]),
                "balance_after": int(r["balance_after"]),
                "ack_verified": bool(r["ack_verified"]),
                "decision_status": r["decision_status"],
                "reason": r["reason"],
            }
        )
    return out


# ---------- 场景一：AI 自定义游戏 / 纯语音突破显式发星 ----------
def award_ai_stars(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    body: AwardStarsBody,
    *,
    outfits,
    day: str,
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    pid = int(profile["id"])
    # 1. 必须显式指定具体星数（拒绝模糊默认给满分）
    if body.reward_stars is None or not isinstance(body.reward_stars, int) or body.reward_stars < 1 or body.reward_stars > 3:
        raise HTTPException(
            400,
            detail={
                "error": "missing_or_invalid_reward_stars",
                "message": "自定义游戏与 AI 自主发星默认积分清零；显式设为非 0 时必须指定具体目标星数 reward_stars（整数 1~3），并逐字填写专属 ack 准则。",
                "expected_ack": CUSTOM_GAME_ACK,
            },
        )
    # 2. 强校验自定义游戏专属固定文本 ack（逐字匹配，否则 HTTP 400 + 回显完整准则）
    if (body.ack or "") != CUSTOM_GAME_ACK:
        _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type=body.source_type,
            play_mode="normal",
            tainted_by_ai=True,
            taint_reason="ai_custom_game",
            js_injected=False,
            game_or_lesson_id=body.game_session_id or "",
            game_session_id=body.game_session_id or "",
            title=body.title or body.skill_tag,
            domain=body.domain,
            skill_tag=body.skill_tag,
            difficulty_tier=body.difficulty_tier,
            canonical_skill_key=canonical_skill_key_for(body.domain, body.skill_tag, body.difficulty_tier),
            requested_stars=body.reward_stars,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=False,
            decision_status="rejected_ack_mismatch",
            reason=body.reason or "ack 缺失或逐字不匹配",
            evidence={"provided_ack_len": len(body.ack or "")},
        )
        conn.commit()
        raise HTTPException(
            400,
            detail={
                "error": "custom_game_ack_mismatch",
                "message": f"自定义/AI 发星必须逐字传入专属 ack 参数以确认奖励准则，本局维持 0 颗星。请传 ack=\"{CUSTOM_GAME_ACK}\"",
                "expected_ack": CUSTOM_GAME_ACK,
            },
        )

    # 3. 幂等键检查
    idem = body.idempotency_key or (f"award:{pid}:{body.game_session_id}" if body.game_session_id else None)
    if idem:
        prev = conn.execute(
            "SELECT * FROM star_ledger WHERE profile_id=? AND idempotency_key=?",
            (pid, idem),
        ).fetchone()
        if prev is not None:
            return {
                "ok": prev["decision_status"] == "awarded",
                "idempotent_replay": True,
                "ledger_id": int(prev["id"]),
                "decision_status": prev["decision_status"],
                "awarded_stars": int(prev["awarded_stars"]),
                "total_stars": int(profile["stars"]),
                "decay_factor": float(prev["decay_factor"]),
                "canonical_skill_key": prev["canonical_skill_key"],
                "sync_command": None,
            }

    # 4. 查找关联会话，校验是否处于 AI 演示/代玩模式
    sess = get_active_session(conn, pid, body.game_session_id) if body.source_type == "ai_custom_game" else None
    if sess is not None and (sess["play_mode"] == "demo" or sess["taint_reason"] == "ai_demo"):
        _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type=body.source_type,
            play_mode="demo",
            tainted_by_ai=True,
            taint_reason="ai_demo",
            js_injected=bool(sess["js_injected"]),
            game_or_lesson_id=sess["lesson_id"] or sess["session_id"],
            game_session_id=sess["session_id"],
            title=body.title or sess["title"],
            domain=body.domain,
            skill_tag=body.skill_tag,
            difficulty_tier=body.difficulty_tier,
            canonical_skill_key=canonical_skill_key_for(body.domain, body.skill_tag, body.difficulty_tier),
            requested_stars=body.reward_stars,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=True,
            decision_status="rejected_demo_mode",
            reason=body.reason or "演示/代玩局严禁加星",
            evidence={"session_id": sess["session_id"]},
        )
        conn.commit()
        raise HTTPException(
            409,
            detail={
                "error": "rejected_demo_mode",
                "message": "当前局处于 AI 演示/代玩模式（play_mode=demo），单向锁定 0 颗星，严禁发星。",
                "session_id": sess["session_id"],
            },
        )

    tier = "voice_breakthrough" if body.source_type == "voice_interaction" else body.difficulty_tier
    if body.source_type == "ai_custom_game" and tier == "voice_breakthrough":
        tier = "L1_intro"
    rule = TIER_RULES[tier]
    meta_kp = extract_meta_knowledge(
        body.meta,
        fallback_domain=body.domain,
        fallback_skill_tag=body.skill_tag,
        explicit_knowledge_points=body.knowledge_points,
    )
    eff_domain = meta_kp["category"]
    eff_skill_tag = meta_kp["primary_skill_tag"]
    eff_kps = meta_kp["knowledge_points"]
    skill_key = canonical_skill_key_for(eff_domain, eff_skill_tag, tier)
    cfg = get_star_settings(conn, pid, now)
    tot_earned, ai_earned, _ = _today_usage_counts(conn, pid, day)

    def _reject(status_code: str, msg: str, ev_extra: dict[str, Any] | None = None) -> dict[str, Any]:
        lid = _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type=body.source_type,
            play_mode="normal",
            tainted_by_ai=True,
            taint_reason="ai_custom_game" if body.source_type == "ai_custom_game" else "voice_interaction",
            js_injected=bool(sess["js_injected"]) if sess else False,
            game_or_lesson_id=(sess["lesson_id"] or sess["session_id"]) if sess else body.skill_tag,
            game_session_id=sess["session_id"] if sess else (body.game_session_id or ""),
            title=body.title or (sess["title"] if sess else body.skill_tag),
            domain=body.domain,
            skill_tag=body.skill_tag,
            difficulty_tier=tier,
            canonical_skill_key=skill_key,
            requested_stars=body.reward_stars or 0,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=True,
            decision_status=status_code,
            reason=body.reason or msg,
            evidence=ev_extra or {},
            idempotency_key=idem if status_code in ("decayed_to_zero", "capped_daily", "capped_ai_daily") else None,
        )
        conn.commit()
        return {
            "ok": False,
            "ledger_id": lid,
            "decision_status": status_code,
            "message": msg,
            "awarded_stars": 0,
            "total_stars": int(profile["stars"]),
            "decay_factor": 0.0,
            "canonical_skill_key": skill_key,
            "sync_command": None,
        }

    # 5. 家长暂停 AI 发星或 AI 子上限为 0
    if cfg["ai_award_paused"] or cfg["daily_ai_limit"] <= 0:
        return _reject("rejected_paused", "家长已暂停 AI 自主发星（每日 AI 子上限为 0 或开关已暂停）")

    # 6. 反水局硬门槛与客观凭证校验
    ev_info: dict[str, Any] = {"tier": tier}
    if body.source_type == "voice_interaction":
        if len((body.reason or "").strip()) < 6:
            return _reject("rejected_trivial", "纯语音突破发星必须在 reason 写明孩子具体学到的新知识（≥6字）")
    else:
        # 优先取宿主记录的 game_session 客观凭证，未传 session 时检查 body 提供的客观字段
        if sess is not None:
            elapsed = max(0, int(round(now_ts - float(sess["started_ts"]))))
            dur = int(sess["host_duration_sec"]) if int(sess["host_duration_sec"]) > 0 else elapsed
            if body.duration_sec is not None:
                dur = min(dur, int(body.duration_sec)) if dur > 0 else 0
            q_cnt = int(sess["valid_questions"]) if int(sess["valid_questions"]) > 0 else int(body.valid_questions or 0)
            c_cnt = int(sess["correct_count"]) if int(sess["valid_questions"]) > 0 else int(body.correct_count or 0)
        else:
            dur = int(body.duration_sec or 0)
            q_cnt = int(body.valid_questions or 0)
            c_cnt = int(body.correct_count or 0)
        acc = (c_cnt / q_cnt) if q_cnt > 0 else 0.0
        ev_info.update({"host_duration_sec": dur, "valid_questions": q_cnt, "correct_count": c_cnt, "accuracy": round(acc, 3)})
        if dur < rule["min_duration_sec"] or q_cnt < rule["min_questions"] or acc < rule["min_accuracy"]:
            return _reject(
                "rejected_trivial",
                f"未达到 {tier} 反水局门槛（需耗时≥{rule['min_duration_sec']}s、有效题数≥{rule['min_questions']}、正确率≥{int(rule['min_accuracy']*100)}%；实测 {dur}s/{q_cnt}题/{int(acc*100)}%）",
                ev_info,
            )

    # 7. 双层冷却校验
    cd = _cooldowns(conn, pid, now_ts, skill_key=skill_key)
    if body.source_type == "voice_interaction" and cd["voice_cooldown_remaining_sec"] > 0:
        return _reject("rejected_cooldown", f"纯语音发星冷却中（还剩 {cd['voice_cooldown_remaining_sec']} 秒）", cd)
    if cd["global_cooldown_remaining_sec"] > 0:
        return _reject("rejected_cooldown", f"AI 发星全局冷却中（还剩 {cd['global_cooldown_remaining_sec']} 秒）", cd)
    if cd["skill_cooldown_remaining_sec"] > 0:
        return _reject("rejected_cooldown", f"同知识点冷却中（还剩 {cd['skill_cooldown_remaining_sec']} 秒）", cd)

    # 8. 难度单局硬上限截断 + 重复游玩阶梯衰减
    tier_capped = min(int(body.reward_stars), int(rule["max_stars"]))
    decay_factor, decayed, recent_cnt, mastered = compute_decay(
        conn,
        pid,
        domain=eff_domain,
        skill_tag=eff_skill_tag,
        difficulty_tier=tier,
        base_stars=tier_capped,
        today=day,
        repeat_decay_enabled=cfg["repeat_decay_enabled"],
        knowledge_points=eff_kps,
    )
    ev_info.update({
        "tier_capped": tier_capped,
        "recent_7d_awards": recent_cnt,
        "is_mastered": mastered,
        "decay_factor": decay_factor,
        "knowledge_points": eff_kps,
        "meta_category": eff_domain,
    })
    if decayed <= 0:
        msg = "该知识点孩子已熟练掌握，同难度重玩不再加星（照样欢迎开心巩固）" if mastered else "近 7 天同知识点重复游玩已衰减归零，鼓励升难度或学新内容赢新星"
        return _reject("decayed_to_zero", msg, ev_info)

    # 9. 双池每日限额裁切
    tot_rem = max(0, cfg["daily_total_limit"] - tot_earned)
    ai_rem = max(0, cfg["daily_ai_limit"] - ai_earned)
    if ai_rem <= 0:
        return _reject("capped_ai_daily", f"今日 AI 自主发星额度已满（{ai_earned}/{cfg['daily_ai_limit']}）", ev_info)
    if tot_rem <= 0:
        return _reject("capped_daily", f"今日总星星罐子已满（{tot_earned}/{cfg['daily_total_limit']}）", ev_info)

    awarded = min(decayed, tot_rem, ai_rem)
    new_total, new_outfits = _apply_stars_to_profile(conn, profile, awarded, outfits)
    lid = _insert_ledger(
        conn,
        pid=pid,
        day=day,
        now=now,
        now_ts=now_ts,
        source_type=body.source_type,
        play_mode="normal",
        tainted_by_ai=True,
        taint_reason="ai_custom_game" if body.source_type == "ai_custom_game" else "voice_interaction",
        js_injected=bool(sess["js_injected"]) if sess else False,
        game_or_lesson_id=(sess["lesson_id"] or sess["session_id"]) if sess else body.skill_tag,
        game_session_id=sess["session_id"] if sess else (body.game_session_id or ""),
        title=body.title or (sess["title"] if sess else body.skill_tag),
        domain=body.domain,
        skill_tag=body.skill_tag,
        difficulty_tier=tier,
        canonical_skill_key=skill_key,
        requested_stars=int(body.reward_stars),
        decay_factor=decay_factor,
        awarded_stars=awarded,
        balance_after=new_total,
        ack_verified=True,
        decision_status="awarded",
        reason=body.reason or "独立掌握新知识点",
        evidence=ev_info,
        idempotency_key=idem,
    )
    if sess is not None:
        conn.execute("UPDATE game_sessions SET status='settled' WHERE session_id=?", (sess["session_id"],))
    conn.commit()
    sync_cmd = build_stars_sync_command(
        awarded=awarded,
        total_stars=new_total,
        daily_earned=tot_earned + awarded,
        daily_limit=cfg["daily_total_limit"],
        ai_daily_earned=ai_earned + awarded,
        ai_daily_limit=cfg["daily_ai_limit"],
        reason=body.reason or "独立掌握新知识点",
        source_type=body.source_type,
        js_injected=bool(sess["js_injected"]) if sess else False,
        new_outfits=new_outfits,
    )
    log.info(
        "stars.awarded profile=%s source=%s tier=%s req=%s decay=%.2f awarded=%s total=%s",
        pid, body.source_type, tier, body.reward_stars, decay_factor, awarded, new_total,
    )
    return {
        "ok": True,
        "ledger_id": lid,
        "decision_status": "awarded",
        "awarded_stars": awarded,
        "requested_stars": int(body.reward_stars),
        "decay_factor": decay_factor,
        "total_stars": new_total,
        "new_outfits": new_outfits,
        "canonical_skill_key": skill_key,
        "daily_earned": tot_earned + awarded,
        "daily_limit": cfg["daily_total_limit"],
        "ai_daily_earned": ai_earned + awarded,
        "ai_daily_limit": cfg["daily_ai_limit"],
        "sync_command": sync_cmd,
    }


# ---------- 场景二：JS 注入默认清 0 后显式保留积分（keep_score=x + 专属 ack） ----------
def keep_score_after_js_inject(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    body: KeepScoreAfterJsInjectBody,
    *,
    outfits,
    day: str,
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    pid = int(profile["id"])
    # 1. 必须显式指定具体星数 keep_score=x (1~3)
    if body.keep_score is None or not isinstance(body.keep_score, int) or body.keep_score < 1 or body.keep_score > 3:
        raise HTTPException(
            400,
            detail={
                "error": "missing_or_invalid_keep_score",
                "message": "注入 JS 后本局默认清 0；显式声明不清零时必须同时传入具体星数 keep_score（整数 1~3）与 JS 注入专属 ack，绝不接受模糊恢复满分。",
                "expected_ack": JS_INJECT_ACK,
            },
        )
    # 2. 强校验 JS 注入专属固定文本 ack
    if (body.ack or "") != JS_INJECT_ACK:
        _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type="js_inject_keep_score",
            play_mode="normal",
            tainted_by_ai=True,
            taint_reason="host_js_injected",
            js_injected=True,
            game_or_lesson_id=body.game_session_id or "",
            game_session_id=body.game_session_id or "",
            title=body.title or body.skill_tag,
            domain=body.domain,
            skill_tag=body.skill_tag,
            difficulty_tier=body.difficulty_tier,
            canonical_skill_key=canonical_skill_key_for(body.domain, body.skill_tag, body.difficulty_tier),
            requested_stars=body.keep_score,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=False,
            decision_status="rejected_ack_mismatch",
            reason=body.reason or "JS 注入专属 ack 缺失或逐字不匹配",
            evidence={"provided_ack_len": len(body.ack or "")},
        )
        conn.commit()
        raise HTTPException(
            400,
            detail={
                "error": "keep_score_ack_mismatch",
                "message": f"注入 JS 后使用 keep_score 保留积分必须逐字传入 JS 注入专属 ack，本局维持 0 颗星。请传 ack=\"{JS_INJECT_ACK}\"",
                "expected_ack": JS_INJECT_ACK,
            },
        )
    # 3. 强制填写理由说明“为何注入 JS 仍确保孩子独立学习成长”
    if len((body.reason or "").strip()) < 6:
        raise HTTPException(
            400,
            detail={
                "error": "missing_reason",
                "message": "使用 keep_score 保留积分必须在 reason 中说明为何注入 JS 未剥夺孩子的独立学习成长（≥6字）。",
            },
        )

    # 4. 查找会话并硬拦显式 play_mode="demo"
    sess = get_active_session(conn, pid, body.game_session_id)
    if sess is None:
        raise HTTPException(
            404,
            detail={"error": "session_not_found", "message": "未找到对应的游戏会话，无法保留积分"},
        )
    if sess["play_mode"] == "demo" or sess["taint_reason"] == "ai_demo":
        _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type="js_inject_keep_score",
            play_mode="demo",
            tainted_by_ai=True,
            taint_reason="ai_demo",
            js_injected=bool(sess["js_injected"]),
            game_or_lesson_id=sess["lesson_id"] or sess["session_id"],
            game_session_id=sess["session_id"],
            title=body.title or sess["title"],
            domain=body.domain,
            skill_tag=body.skill_tag,
            difficulty_tier=body.difficulty_tier,
            canonical_skill_key=canonical_skill_key_for(body.domain, body.skill_tag, body.difficulty_tier),
            requested_stars=body.keep_score,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=True,
            decision_status="rejected_demo_mode",
            reason=body.reason,
            evidence={"session_id": sess["session_id"]},
        )
        conn.commit()
        raise HTTPException(
            409,
            detail={
                "error": "rejected_demo_mode",
                "message": "显式 AI 演示/代玩局（play_mode=demo）单向锁死禁止使用 keep_score 保留积分。",
                "session_id": sess["session_id"],
            },
        )
    if not sess["js_injected"]:
        # 排查是否因为孩子已切入下一关导致当前活跃会话是干净新局，而上一局曾发生 JS 注入且未保分
        recent_js = conn.execute(
            "SELECT session_id, lesson_id, title, score, cleared, status FROM game_sessions "
            "WHERE profile_id=? AND js_injected=1 AND keep_score_applied=0 AND play_mode!='demo' "
            "AND status='finished' AND session_id!=? ORDER BY started_ts DESC, rowid DESC LIMIT 1",
            (pid, sess["session_id"]),
        ).fetchone()
        if recent_js is not None:
            recent_info = {
                "session_id": recent_js["session_id"],
                "lesson_id": recent_js["lesson_id"],
                "title": recent_js["title"],
                "score": recent_js["score"],
                "cleared": bool(recent_js["cleared"]),
                "status": recent_js["status"],
            }
            cur_label = sess["lesson_id"] or sess["session_id"]
            prev_label = recent_js["title"] or recent_js["lesson_id"] or recent_js["session_id"]
            raise HTTPException(
                400,
                detail={
                    "error": "session_not_js_injected",
                    "message": (
                        f"当前活跃会话（{cur_label}）未发生 JS 注入，无法直接保分；"
                        f"检测到上一局「{prev_label}」（session_id={recent_js['session_id']}）曾发生 JS 注入且尚未保分。"
                        "正确时机应在当前关通关后、切到下一关前调用 keep_score_after_js_inject；"
                        "若确需为上一局纯样式/无损辅助补保分，请显式传入 game_session_id 再次调用。"
                    ),
                    "hint": "请在当前关通关/切关前调用 keep_score_after_js_inject；若已切关，请显式传入 recent_js_injected_session.session_id 作为 game_session_id。",
                    "session_id": sess["session_id"],
                    "recent_js_injected_session": recent_info,
                },
            )
        raise HTTPException(
            400,
            detail={
                "error": "session_not_js_injected",
                "message": (
                    "当前活跃会话未发生 JS 注入（可能本局未注入或已切入新关），请勿对干净局调用 keep_score_after_js_inject。"
                    "正确时机：仅在当前关发生写操作 JS 注入后、孩子独立通关或切关前调用（若已切关需显式传原局 game_session_id；AI 自定义游戏请用 award_stars）。"
                ),
                "hint": "仅在当前关发生写操作 JS 注入且孩子独立游玩时，于通关/切关前调用 keep_score_after_js_inject；自定义游戏请用 award_stars。",
                "session_id": sess["session_id"],
            },
        )

    # 5. 幂等校验
    idem = body.idempotency_key or f"keep:{pid}:{sess['session_id']}"
    prev = conn.execute(
        "SELECT * FROM star_ledger WHERE profile_id=? AND idempotency_key=?",
        (pid, idem),
    ).fetchone()
    if prev is not None:
        return {
            "ok": prev["decision_status"] == "awarded",
            "idempotent_replay": True,
            "ledger_id": int(prev["id"]),
            "decision_status": prev["decision_status"],
            "awarded_stars": int(prev["awarded_stars"]),
            "total_stars": int(profile["stars"]),
            "js_injected": True,
            "sync_command": None,
        }

    cfg = get_star_settings(conn, pid, now)
    tot_earned, ai_earned, _ = _today_usage_counts(conn, pid, day)
    rule = TIER_RULES[body.difficulty_tier]
    meta_kp = extract_meta_knowledge(
        body.meta,
        fallback_domain=body.domain,
        fallback_skill_tag=body.skill_tag,
        explicit_knowledge_points=body.knowledge_points,
    )
    eff_domain = meta_kp["category"]
    eff_skill_tag = meta_kp["primary_skill_tag"]
    eff_kps = meta_kp["knowledge_points"]
    skill_key = canonical_skill_key_for(eff_domain, eff_skill_tag, body.difficulty_tier)

    def _reject(status_code: str, msg: str, ev_extra: dict[str, Any] | None = None) -> dict[str, Any]:
        detail_info = {
            **(ev_extra or {}),
            "daily_earned": tot_earned,
            "daily_limit": cfg["daily_total_limit"],
            "ai_daily_earned": ai_earned,
            "ai_daily_limit": cfg["daily_ai_limit"],
        }
        badge_txt, user_msg = format_keep_score_reject_user_message(status_code, detail_info)
        lid = _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type="js_inject_keep_score",
            play_mode="normal",
            tainted_by_ai=True,
            taint_reason=sess["taint_reason"] or "host_js_injected",
            js_injected=True,
            game_or_lesson_id=sess["lesson_id"] or sess["session_id"],
            game_session_id=sess["session_id"],
            title=body.title or sess["title"] or body.skill_tag,
            domain=body.domain,
            skill_tag=body.skill_tag,
            difficulty_tier=body.difficulty_tier,
            canonical_skill_key=skill_key,
            requested_stars=int(body.keep_score or 0),
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=True,
            decision_status=status_code,
            reason=body.reason,
            evidence=ev_extra or {},
            idempotency_key=idem if status_code in ("decayed_to_zero", "capped_daily", "capped_ai_daily") else None,
        )
        conn.commit()
        sync_cmd = build_stars_sync_command(
            awarded=0,
            total_stars=int(profile["stars"]),
            daily_earned=tot_earned,
            daily_limit=cfg["daily_total_limit"],
            ai_daily_earned=ai_earned,
            ai_daily_limit=cfg["daily_ai_limit"],
            reason=user_msg,
            source_type="js_inject_keep_score",
            js_injected=True,
            new_outfits=[],
            decision_status=status_code,
            rejected_reason=user_msg,
            rejected_badge=badge_txt,
        )
        return {
            "ok": False,
            "ledger_id": lid,
            "decision_status": status_code,
            "message": msg,
            "user_message": user_msg,
            "badge_text": badge_txt,
            "keep_score_rejected": True,
            "keep_score_rejected_code": status_code,
            "keep_score_rejected_reason": user_msg,
            "keep_score_rejected_badge": badge_txt,
            "awarded_stars": 0,
            "total_stars": int(profile["stars"]),
            "daily_earned": tot_earned,
            "daily_limit": cfg["daily_total_limit"],
            "ai_daily_earned": ai_earned,
            "ai_daily_limit": cfg["daily_ai_limit"],
            "js_injected": True,
            "sync_command": sync_cmd,
        }

    if cfg["ai_award_paused"] or cfg["daily_ai_limit"] <= 0:
        return _reject("rejected_paused", "家长已暂停 AI 发星与保留积分")

    # 5.5 通关前预开启保分资格（目标 #1035）：当会话仍在 active 且孩子尚未完成通关时，
    # 助手做完纯样式/排版/无损辅助后可立即调用 keep_score_after_js_inject 预开启本局保分资格；
    # 此时不提前发星（0 星），待孩子真实独立通关时按成绩、配额与冷却自动结算并标红审计，
    # 且若中途再次发生写操作注入将自动撤销预授权，严守防刷星红线。
    is_preclear_arm = (
        sess["status"] == "active"
        and not bool(sess["cleared"])
        and int(sess["valid_questions"]) == 0
        and body.valid_questions is None
    )
    if is_preclear_arm:
        ev_raw = json.loads(sess["evidence_json"] or "{}")
        ev_raw["preauth_keep_score"] = {
            "keep_score": int(body.keep_score),
            "difficulty_tier": body.difficulty_tier,
            "domain": body.domain,
            "skill_tag": body.skill_tag,
            "knowledge_points": eff_kps,
            "meta": body.meta,
            "title": body.title or sess["title"] or "",
            "reason": body.reason.strip(),
            "ack_verified": True,
            "armed_at": now,
            "armed_js_inject_count": int(sess["js_inject_count"]),
            "idempotency_key": idem,
        }
        conn.execute(
            "UPDATE game_sessions SET evidence_json=? WHERE session_id=?",
            (json.dumps(ev_raw, ensure_ascii=False), sess["session_id"]),
        )
        conn.commit()
        arm_cmd = {
            "op": "stage.demo_mode",
            "enabled": False,
            "play_mode": "normal",
            "tainted_by_ai": True,
            "taint_reason": sess["taint_reason"] or "sandbox_js_injected",
            "keep_score_armed": True,
            "session_id": sess["session_id"],
            "label": "波波已调好画面 · 独立通关正常赢星星",
        }
        log.info(
            "stars.keep_score_armed profile=%s sid=%s keep=%s inject_cnt=%s",
            pid, sess["session_id"], body.keep_score, int(sess["js_inject_count"]),
        )
        return {
            "ok": True,
            "armed": True,
            "decision_status": "keep_score_armed",
            "awarded_stars": 0,
            "requested_stars": int(body.keep_score),
            "total_stars": int(profile["stars"]),
            "js_injected": True,
            "flagged_for_parent": True,
            "game_session_id": sess["session_id"],
            "canonical_skill_key": skill_key,
            "message": "已为当前局开启纯样式/无损辅助保分资格！待孩子独立通关时将自动按成绩与规则发放星星（家长看板会留痕「含 JS 注入 · keep_score 保留」）。",
            "sync_command": arm_cmd,
        }

    # 客观反水局校验
    elapsed = max(0, int(round(now_ts - float(sess["started_ts"]))))
    dur = int(sess["host_duration_sec"]) if int(sess["host_duration_sec"]) > 0 else elapsed
    if body.duration_sec is not None:
        dur = min(dur, int(body.duration_sec)) if dur > 0 else 0
    q_cnt = int(sess["valid_questions"]) if int(sess["valid_questions"]) > 0 else int(body.valid_questions or 0)
    c_cnt = int(sess["correct_count"]) if int(sess["valid_questions"]) > 0 else int(body.correct_count or 0)
    acc = (c_cnt / q_cnt) if q_cnt > 0 else 0.0
    ev_info = {
        "session_id": sess["session_id"],
        "taint_reason": sess["taint_reason"],
        "js_inject_count": int(sess["js_inject_count"]),
        "host_duration_sec": dur,
        "valid_questions": q_cnt,
        "correct_count": c_cnt,
        "accuracy": round(acc, 3),
    }
    if dur < rule["min_duration_sec"] or q_cnt < rule["min_questions"] or acc < rule["min_accuracy"]:
        return _reject(
            "rejected_trivial",
            f"JS 注入局保留积分未达到 {body.difficulty_tier} 反水局门槛（耗时 {dur}s/{rule['min_duration_sec']}s，题数 {q_cnt}/{rule['min_questions']}）",
            ev_info,
        )

    # 冷却
    cd = _cooldowns(conn, pid, now_ts, skill_key=skill_key)
    if cd["global_cooldown_remaining_sec"] > 0:
        return _reject("rejected_cooldown", f"AI 发星全局冷却中（还剩 {cd['global_cooldown_remaining_sec']} 秒）", cd)
    if cd["skill_cooldown_remaining_sec"] > 0:
        return _reject("rejected_cooldown", f"同知识点冷却中（还剩 {cd['skill_cooldown_remaining_sec']} 秒）", cd)

    # 难度档裁切 + 重复衰减 + 双池每日配额四重裁切
    tier_capped = min(int(body.keep_score), int(rule["max_stars"]))
    decay_factor, decayed, recent_cnt, mastered = compute_decay(
        conn,
        pid,
        domain=eff_domain,
        skill_tag=eff_skill_tag,
        difficulty_tier=body.difficulty_tier,
        base_stars=tier_capped,
        today=day,
        repeat_decay_enabled=cfg["repeat_decay_enabled"],
        knowledge_points=eff_kps,
    )
    ev_info.update({
        "tier_capped": tier_capped,
        "recent_7d_awards": recent_cnt,
        "is_mastered": mastered,
        "decay_factor": decay_factor,
        "knowledge_points": eff_kps,
        "meta_category": eff_domain,
    })
    if decayed <= 0:
        return _reject("decayed_to_zero", "该知识点已熟练或近 7 天重复衰减归零，维持 0 颗星", ev_info)

    tot_rem = max(0, cfg["daily_total_limit"] - tot_earned)
    ai_rem = max(0, cfg["daily_ai_limit"] - ai_earned)
    if ai_rem <= 0:
        return _reject("capped_ai_daily", f"今日 AI 自主发星子上限已满（{ai_earned}/{cfg['daily_ai_limit']}）", ev_info)
    if tot_rem <= 0:
        return _reject("capped_daily", f"今日总星星上限已满（{tot_earned}/{cfg['daily_total_limit']}）", ev_info)

    awarded = min(decayed, tot_rem, ai_rem)
    new_total, new_outfits = _apply_stars_to_profile(conn, profile, awarded, outfits)
    lid = _insert_ledger(
        conn,
        pid=pid,
        day=day,
        now=now,
        now_ts=now_ts,
        source_type="js_inject_keep_score",
        play_mode="normal",
        tainted_by_ai=True,
        taint_reason=sess["taint_reason"] or "host_js_injected",
        js_injected=True,
        game_or_lesson_id=sess["lesson_id"] or sess["session_id"],
        game_session_id=sess["session_id"],
        title=body.title or sess["title"] or body.skill_tag,
        domain=body.domain,
        skill_tag=body.skill_tag,
        difficulty_tier=body.difficulty_tier,
        canonical_skill_key=skill_key,
        requested_stars=int(body.keep_score),
        decay_factor=decay_factor,
        awarded_stars=awarded,
        balance_after=new_total,
        ack_verified=True,
        decision_status="awarded",
        reason=f"【含 JS 注入 · keep_score 保留】{body.reason.strip()}",
        evidence=ev_info,
        idempotency_key=idem,
    )
    conn.execute(
        "UPDATE game_sessions SET keep_score_applied=1, keep_score_stars=?, status='settled' WHERE session_id=?",
        (awarded, sess["session_id"]),
    )
    conn.commit()
    sync_cmd = build_stars_sync_command(
        awarded=awarded,
        total_stars=new_total,
        daily_earned=tot_earned + awarded,
        daily_limit=cfg["daily_total_limit"],
        ai_daily_earned=ai_earned + awarded,
        ai_daily_limit=cfg["daily_ai_limit"],
        reason=f"含 JS 注入保留积分：{body.reason.strip()}",
        source_type="js_inject_keep_score",
        js_injected=True,
        new_outfits=new_outfits,
    )
    log.info(
        "stars.keep_score profile=%s sid=%s keep=%s awarded=%s total=%s",
        pid, sess["session_id"], body.keep_score, awarded, new_total,
    )
    return {
        "ok": True,
        "ledger_id": lid,
        "decision_status": "awarded",
        "awarded_stars": awarded,
        "requested_stars": int(body.keep_score),
        "decay_factor": decay_factor,
        "total_stars": new_total,
        "new_outfits": new_outfits,
        "js_injected": True,
        "flagged_for_parent": True,
        "canonical_skill_key": skill_key,
        "daily_earned": tot_earned + awarded,
        "daily_limit": cfg["daily_total_limit"],
        "ai_daily_earned": ai_earned + awarded,
        "ai_daily_limit": cfg["daily_ai_limit"],
        "sync_command": sync_cmd,
    }


def settle_preauth_keep_score(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    sess: sqlite3.Row,
    *,
    earned_stars: int,
    score: int,
    lesson_id: str,
    lesson_title: str,
    domain: str,
    is_builtin_lesson: bool,
    outfits,
    day: str,
    now: str,
    now_ts: float,
) -> dict[str, Any] | None:
    """孩子独立通关时自动兑现此前通关前预开启的纯样式/无损辅助保分资格（目标 #1035）。

    严守防刷星红线：
    - 仅当 ack_verified=True、非 demo 局、未重复兑现且 armed_js_inject_count == 当前 js_inject_count（期间无新注入）时生效；
    - 仍走家长暂停开关、冷却、重复衰减、每日总限额与 AI 子限额校验，并在 star_ledger 留痕「含 JS 注入 · keep_score 保留」。
    """
    if sess is None or bool(sess["keep_score_applied"]):
        return None
    if sess["play_mode"] == "demo" or sess["taint_reason"] == "ai_demo":
        return None
    if not bool(sess["js_injected"]) or score < 40 or earned_stars <= 0:
        return None
    try:
        ev = json.loads(sess["evidence_json"] or "{}")
    except Exception:
        return None
    pre = ev.get("preauth_keep_score") if isinstance(ev, dict) else None
    if not isinstance(pre, dict) or pre.get("ack_verified") is not True:
        return None
    if int(pre.get("armed_js_inject_count") or -1) != int(sess["js_inject_count"]):
        return None

    pid = int(profile["id"])
    idem = str(pre.get("idempotency_key") or f"keep:{pid}:{sess['session_id']}")
    prev = conn.execute(
        "SELECT * FROM star_ledger WHERE profile_id=? AND idempotency_key=?",
        (pid, idem),
    ).fetchone()
    if prev is not None:
        return None

    cfg = get_star_settings(conn, pid, now)
    tot_earned, ai_earned, _ = _today_usage_counts(conn, pid, day)
    tier = str(pre.get("difficulty_tier") or "L1_intro")
    if tier not in TIER_RULES:
        tier = "L1_intro"
    rule = TIER_RULES[tier]
    eff_domain = str(pre.get("domain") or domain or "math").strip().lower() or "math"
    eff_skill = str(pre.get("skill_tag") or lesson_id or "general_practice").strip().lower() or "general_practice"
    eff_kps = pre.get("knowledge_points") if isinstance(pre.get("knowledge_points"), list) else [eff_skill]
    skill_key = canonical_skill_key_for(eff_domain, eff_kps[0] if eff_kps else eff_skill, tier)
    req_keep = max(1, min(3, int(pre.get("keep_score") or 1)))
    reason_text = str(pre.get("reason") or "纯样式/无损辅助，孩子独立通关").strip()

    def _reject_preauth(status_code: str, detail_info: dict[str, Any] | None = None) -> dict[str, Any]:
        info = {
            **(detail_info or {}),
            "daily_earned": tot_earned,
            "daily_limit": cfg["daily_total_limit"],
            "ai_daily_earned": ai_earned,
            "ai_daily_limit": cfg["daily_ai_limit"],
        }
        badge_txt, user_msg = format_keep_score_reject_user_message(status_code, info)
        lid = _insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=now_ts,
            source_type="js_inject_keep_score",
            play_mode="normal",
            tainted_by_ai=True,
            taint_reason=sess["taint_reason"] or "sandbox_js_injected",
            js_injected=True,
            game_or_lesson_id=lesson_id or sess["lesson_id"] or sess["session_id"],
            game_session_id=sess["session_id"],
            title=str(pre.get("title") or lesson_title or lesson_id),
            domain=eff_domain,
            skill_tag=eff_skill,
            difficulty_tier=tier,
            canonical_skill_key=skill_key,
            requested_stars=req_keep,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=int(profile["stars"]),
            ack_verified=True,
            decision_status=status_code,
            reason=f"{reason_text}（未发放：{badge_txt}）",
            evidence={"session_id": sess["session_id"], "preauth_rejected": True, **info},
            idempotency_key=idem if status_code in ("decayed_to_zero", "capped_daily", "capped_ai_daily") else None,
        )
        conn.commit()
        log.info(
            "stars.preauth_keep_score_rejected profile=%s sid=%s status=%s",
            pid, sess["session_id"], status_code,
        )
        return {
            "ok": False,
            "ledger_id": lid,
            "decision_status": status_code,
            "awarded_stars": 0,
            "total_stars": int(profile["stars"]),
            "daily_earned": tot_earned,
            "daily_limit": cfg["daily_total_limit"],
            "ai_daily_earned": ai_earned,
            "ai_daily_limit": cfg["daily_ai_limit"],
            "keep_score_applied": False,
            "keep_score_rejected": True,
            "keep_score_rejected_code": status_code,
            "keep_score_rejected_badge": badge_txt,
            "keep_score_rejected_reason": user_msg,
            "cooldown_remaining_sec": int(
                max(
                    info.get("global_cooldown_remaining_sec") or 0,
                    info.get("skill_cooldown_remaining_sec") or 0,
                )
            ),
        }

    if cfg["ai_award_paused"] or cfg["daily_ai_limit"] <= 0:
        return _reject_preauth("rejected_paused")

    cd = _cooldowns(conn, pid, now_ts, skill_key=skill_key)
    if cd["global_cooldown_remaining_sec"] > 0 or cd["skill_cooldown_remaining_sec"] > 0:
        return _reject_preauth("rejected_cooldown", cd)

    if is_builtin_lesson:
        # 内置课程按孩子真实通关成绩与助手声明保分上限取较小值，避免 L1 默认值意外截断 2~3 星真实成绩
        base_stars = min(req_keep, max(1, min(3, int(earned_stars))))
    else:
        base_stars = min(req_keep, int(rule["max_stars"]), max(1, min(3, int(earned_stars))))

    decay_factor, decayed, recent_cnt, mastered = compute_decay(
        conn,
        pid,
        domain=eff_domain,
        skill_tag=eff_skill,
        difficulty_tier=tier,
        base_stars=base_stars,
        today=day,
        repeat_decay_enabled=cfg["repeat_decay_enabled"],
        knowledge_points=eff_kps,
    )
    if decayed <= 0:
        return _reject_preauth(
            "decayed_to_zero",
            {"recent_7d_awards": recent_cnt, "is_mastered": mastered, "decay_factor": decay_factor},
        )

    tot_rem = max(0, cfg["daily_total_limit"] - tot_earned)
    ai_rem = max(0, cfg["daily_ai_limit"] - ai_earned)
    if ai_rem <= 0:
        return _reject_preauth("capped_ai_daily")
    if tot_rem <= 0:
        return _reject_preauth("capped_daily")
    awarded = min(decayed, tot_rem, ai_rem)
    if awarded <= 0:
        return _reject_preauth("capped_daily")
    new_total, new_outfits = _apply_stars_to_profile(conn, profile, awarded, outfits)
    ev_info = {
        "session_id": sess["session_id"],
        "taint_reason": sess["taint_reason"],
        "js_inject_count": int(sess["js_inject_count"]),
        "preauth_settled": True,
        "score": score,
        "earned_stars": earned_stars,
        "recent_7d_awards": recent_cnt,
        "is_mastered": mastered,
        "decay_factor": decay_factor,
    }
    lid = _insert_ledger(
        conn,
        pid=pid,
        day=day,
        now=now,
        now_ts=now_ts,
        source_type="js_inject_keep_score",
        play_mode="normal",
        tainted_by_ai=True,
        taint_reason=sess["taint_reason"] or "sandbox_js_injected",
        js_injected=True,
        game_or_lesson_id=lesson_id or sess["lesson_id"] or sess["session_id"],
        game_session_id=sess["session_id"],
        title=str(pre.get("title") or lesson_title or lesson_id),
        domain=eff_domain,
        skill_tag=eff_skill,
        difficulty_tier=tier,
        canonical_skill_key=skill_key,
        requested_stars=req_keep,
        decay_factor=decay_factor,
        awarded_stars=awarded,
        balance_after=new_total,
        ack_verified=True,
        decision_status="awarded",
        reason=f"【含 JS 注入 · keep_score 保留】{reason_text}",
        evidence=ev_info,
        idempotency_key=idem,
    )
    conn.execute(
        "UPDATE game_sessions SET keep_score_applied=1, keep_score_stars=?, status='settled' WHERE session_id=?",
        (awarded, sess["session_id"]),
    )
    conn.commit()
    log.info(
        "stars.preauth_keep_score_settled profile=%s sid=%s score=%s awarded=%s total=%s",
        pid, sess["session_id"], score, awarded, new_total,
    )
    return {
        "ok": True,
        "ledger_id": lid,
        "decision_status": "awarded_js_keep_score",
        "awarded_stars": awarded,
        "total_stars": new_total,
        "new_outfits": new_outfits,
        "daily_earned": tot_earned + awarded,
        "daily_limit": cfg["daily_total_limit"],
        "ai_daily_earned": ai_earned + awarded,
        "ai_daily_limit": cfg["daily_ai_limit"],
        "flagged_for_parent": True,
        "keep_score_applied": True,
        "keep_score_reason": reason_text,
    }


# ---------- 家长手动微调星星 ----------
def parent_adjust_stars(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    body: ParentStarAdjustBody,
    *,
    outfits,
    day: str,
    now: str,
    now_ts: float,
) -> dict[str, Any]:
    if body.delta == 0:
        raise HTTPException(422, "调整星数不能为 0")
    pid = int(profile["id"])
    cfg = get_star_settings(conn, pid, now)
    tot_earned, ai_earned, _ = _today_usage_counts(conn, pid, day)
    before = int(profile["stars"])
    new_total, new_outfits = _apply_stars_to_profile(conn, profile, body.delta, outfits)
    actual_delta = new_total - before
    lid = _insert_ledger(
        conn,
        pid=pid,
        day=day,
        now=now,
        now_ts=now_ts,
        source_type="parent_adjust",
        play_mode="normal",
        tainted_by_ai=False,
        taint_reason="",
        js_injected=False,
        game_or_lesson_id="parent_manual",
        game_session_id="",
        title="家长手动微调",
        domain="",
        skill_tag="",
        difficulty_tier="",
        canonical_skill_key="",
        requested_stars=body.delta,
        decay_factor=1.0,
        awarded_stars=actual_delta,
        balance_after=new_total,
        ack_verified=True,
        decision_status="awarded",
        reason=body.reason.strip(),
        evidence={"before": before, "after": new_total},
    )
    conn.commit()
    sync_cmd = build_stars_sync_command(
        awarded=actual_delta,
        total_stars=new_total,
        daily_earned=tot_earned,
        daily_limit=cfg["daily_total_limit"],
        ai_daily_earned=ai_earned,
        ai_daily_limit=cfg["daily_ai_limit"],
        reason=f"家长微调：{body.reason.strip()}",
        source_type="parent_adjust",
        js_injected=False,
        new_outfits=new_outfits,
    )
    return {
        "ok": True,
        "ledger_id": lid,
        "delta": actual_delta,
        "total_stars": new_total,
        "new_outfits": new_outfits,
        "sync_command": sync_cmd,
    }
