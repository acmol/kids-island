"""确定性记分与统计引擎：同样的输入永远得到同样的星星与统计，不依赖任何 AI。"""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from . import star_policy


class LessonResult(BaseModel):
    event: Literal["lesson.result"] = "lesson.result"
    lesson_id: str = Field(min_length=1, max_length=128)
    pack_id: str | None = None
    domain: str | None = None
    template: str | None = None
    score: int = Field(ge=0, le=100)
    stars: int | None = Field(default=None, ge=0, le=3)  # 客户端自报，仅记录对照，服务端自己算
    attempts: int = Field(default=1, ge=0, le=1000)
    wrong_count: int = Field(default=0, ge=0, le=1000)
    hints_used: int = Field(default=0, ge=0, le=1000)
    duration_sec: int = Field(default=0, ge=0, le=3 * 3600)
    wrong_details: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    learned_chars: list[str] | None = Field(default=None, max_length=64)
    game_session_id: str | None = Field(default=None, max_length=80)
    play_mode: Literal["normal", "demo"] | None = None
    tainted_by_ai: bool | None = None
    taint_reason: str | None = Field(default=None, max_length=40)


def compute_stars(score: int, wrong_count: int) -> int:
    """3 星：≥90 分且零错误；2 星：≥70；1 星：≥40；否则 0。"""
    if score >= 90 and wrong_count == 0:
        return 3
    if score >= 70:
        return 2
    if score >= 40:
        return 1
    return 0


def unlocked_for(total_stars: int, outfits) -> list[str]:
    return [o.id for o in outfits if o.stars_required <= total_stars]


def record_result(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    r: LessonResult,
    *,
    pack_id: str,
    domain: str,
    template: str,
    lesson_hanzi: list[str],
    outfits,
    day: str,
    now: str,
    now_ts: float | None = None,
    play_mode: str = "normal",
    tainted_by_ai: bool = False,
    taint_reason: str = "",
    js_injected: bool = False,
    game_session_id: str = "",
    lesson_title: str = "",
) -> dict[str, Any]:
    pid = int(profile["id"])
    ts = now_ts if now_ts is not None else time.time()
    stars = compute_stars(r.score, r.wrong_count)
    is_demo = play_mode == "demo" or taint_reason == "ai_demo"
    is_shielded = bool(is_demo or tainted_by_ai or js_injected)

    cfg = star_policy.get_star_settings(conn, pid, now)
    tot_earned, ai_earned, _ = star_policy._today_usage_counts(conn, pid, day)
    daily_remaining = max(0, cfg["daily_total_limit"] - tot_earned)

    best_prev = int(
        conn.execute(
            "SELECT COALESCE(MAX(stars),0) FROM results "
            "WHERE profile_id=? AND lesson_id=? AND pack_id=? AND play_mode='normal' AND tainted_by_ai=0",
            (pid, r.lesson_id, pack_id),
        ).fetchone()[0]
    )

    if is_shielded:
        # 统一默认清零（Default-Zero）四重屏蔽：
        # ① 0 颗星（不耗每日额度）；② 不覆盖 best_prev；③ 不写入 known_hanzi 与错题本；④ 审计流水留痕
        awarded = 0
        if is_demo:
            decision_status = "skipped_demo_mode"
            ledger_reason = "AI 演示/代玩模式，本局自动不计星且不污染档案"
        elif js_injected:
            decision_status = "default_zero_js_injected"
            ledger_reason = "本局发生 JS 注入，积分默认清 0（仅显式 keep_score + 专属 ack 可受控保留）"
        else:
            decision_status = "default_zero_custom_game"
            ledger_reason = "自定义/AI 改写游戏默认积分 0（需助手审定后显式调用 award_stars + 专属 ack）"

        cur = conn.execute(
            "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,attempts,"
            "wrong_count,hints_used,duration_sec,day,created_at,play_mode,tainted_by_ai,taint_reason,js_injected,game_session_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                pid, pack_id, r.lesson_id, domain, template, r.score, stars, 0, r.attempts, r.wrong_count,
                r.hints_used, r.duration_sec, day, now, "demo" if is_demo else "normal",
                1, taint_reason or ("ai_demo" if is_demo else ("host_js_injected" if js_injected else "ai_custom_game")),
                1 if js_injected else 0, game_session_id,
            ),
        )
        rid = cur.lastrowid
        total = int(profile["stars"])
        star_policy._insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=ts,
            source_type="builtin_lesson" if pack_id else "ai_custom_game",
            play_mode="demo" if is_demo else "normal",
            tainted_by_ai=True,
            taint_reason=taint_reason or ("ai_demo" if is_demo else ("host_js_injected" if js_injected else "ai_custom_game")),
            js_injected=js_injected,
            game_or_lesson_id=r.lesson_id,
            game_session_id=game_session_id,
            title=lesson_title or r.lesson_id,
            domain=domain,
            skill_tag=r.lesson_id,
            difficulty_tier="",
            canonical_skill_key=f"builtin:{pack_id}:{r.lesson_id}" if pack_id else f"custom:{r.lesson_id}",
            requested_stars=stars,
            decay_factor=0.0,
            awarded_stars=0,
            balance_after=total,
            ack_verified=False,
            decision_status=decision_status,
            reason=ledger_reason,
            evidence={"score": r.score, "wrong_count": r.wrong_count, "duration_sec": r.duration_sec},
        )
        conn.commit()
        return {
            "result_id": rid,
            "stars": stars,
            "stars_awarded": 0,
            "total_stars": total,
            "first_clear": False,
            "new_outfits": [],
            "new_hanzi": [],
            "client_stars": r.stars,
            "play_mode": "demo" if is_demo else "normal",
            "tainted_by_ai": True,
            "taint_reason": taint_reason or ("ai_demo" if is_demo else ("host_js_injected" if js_injected else "ai_custom_game")),
            "js_injected": bool(js_injected),
            "decision_status": decision_status,
            "daily_earned": tot_earned,
            "daily_limit": cfg["daily_total_limit"],
            "ai_daily_earned": ai_earned,
            "ai_daily_limit": cfg["daily_ai_limit"],
            "game_session_id": game_session_id,
        }

    raw_awarded = max(0, stars - best_prev)
    awarded = min(raw_awarded, daily_remaining)
    if awarded > 0:
        decision_status = "awarded"
        ledger_reason = f"完成内置课程 {lesson_title or r.lesson_id}（{stars} 星）"
    elif raw_awarded > 0 and daily_remaining <= 0:
        decision_status = "capped_daily"
        ledger_reason = f"今日总星星罐子已满（{tot_earned}/{cfg['daily_total_limit']}），本次完成不再加星"
    else:
        decision_status = "already_best"
        ledger_reason = f"重复完成内置课程 {lesson_title or r.lesson_id}（未超过历史最高 {best_prev} 星）"

    # 一次干净的过关会把该课以前的错题标为已攻克
    if r.wrong_count == 0 and r.score >= 70:
        conn.execute("UPDATE wrong_items SET resolved=1 WHERE profile_id=? AND lesson_id=? AND resolved=0",
                     (pid, r.lesson_id))
    cur = conn.execute(
        "INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,attempts,"
        "wrong_count,hints_used,duration_sec,day,created_at,play_mode,tainted_by_ai,taint_reason,js_injected,game_session_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'normal',0,'',0,?)",
        (pid, pack_id, r.lesson_id, domain, template, r.score, stars, awarded, r.attempts, r.wrong_count,
         r.hints_used, r.duration_sec, day, now, game_session_id))
    rid = cur.lastrowid
    for d in r.wrong_details:
        conn.execute("INSERT INTO wrong_items(profile_id,result_id,lesson_id,domain,detail,created_at) VALUES (?,?,?,?,?,?)",
                     (pid, rid, r.lesson_id, domain, json.dumps(d, ensure_ascii=False), now))
    new_hanzi: list[str] = []
    if stars >= 1:
        chars = r.learned_chars if r.learned_chars is not None else lesson_hanzi
        for ch in dict.fromkeys(c for c in chars if len(c) == 1):
            c = conn.execute("INSERT OR IGNORE INTO known_hanzi(profile_id,hanzi,lesson_id,first_seen) VALUES (?,?,?,?)",
                             (pid, ch, r.lesson_id, now))
            if c.rowcount:
                new_hanzi.append(ch)
    total = int(profile["stars"]) + awarded
    owned = set(json.loads(profile["unlocked_outfits"]))
    new_outfits = [o for o in unlocked_for(total, outfits) if o not in owned]
    conn.execute("UPDATE profiles SET stars=?, unlocked_outfits=? WHERE id=?",
                 (total, json.dumps(sorted(owned | set(new_outfits))), pid))
    if awarded > 0 or decision_status == "capped_daily":
        star_policy._insert_ledger(
            conn,
            pid=pid,
            day=day,
            now=now,
            now_ts=ts,
            source_type="builtin_lesson",
            play_mode="normal",
            tainted_by_ai=False,
            taint_reason="",
            js_injected=False,
            game_or_lesson_id=r.lesson_id,
            game_session_id=game_session_id,
            title=lesson_title or r.lesson_id,
            domain=domain,
            skill_tag=r.lesson_id,
            difficulty_tier="",
            canonical_skill_key=f"builtin:{pack_id}:{r.lesson_id}",
            requested_stars=raw_awarded,
            decay_factor=1.0,
            awarded_stars=awarded,
            balance_after=total,
            ack_verified=True,
            decision_status=decision_status,
            reason=ledger_reason,
            evidence={"score": r.score, "wrong_count": r.wrong_count, "duration_sec": r.duration_sec, "best_prev": best_prev},
        )
    conn.commit()
    return {
        "result_id": rid,
        "stars": stars,
        "stars_awarded": awarded,
        "total_stars": total,
        "first_clear": best_prev == 0 and stars >= 1,
        "new_outfits": new_outfits,
        "new_hanzi": new_hanzi,
        "client_stars": r.stars,
        "play_mode": "normal",
        "tainted_by_ai": False,
        "taint_reason": "",
        "js_injected": False,
        "decision_status": decision_status,
        "daily_earned": tot_earned + awarded,
        "daily_limit": cfg["daily_total_limit"],
        "ai_daily_earned": ai_earned,
        "ai_daily_limit": cfg["daily_ai_limit"],
        "game_session_id": game_session_id,
    }


def add_playtime(conn: sqlite3.Connection, pid: int, day: str, seconds: int) -> int:
    conn.execute("INSERT INTO daily_usage(profile_id,day,seconds) VALUES (?,?,?) "
                 "ON CONFLICT(profile_id,day) DO UPDATE SET seconds=seconds+excluded.seconds", (pid, day, seconds))
    conn.commit()
    return today_seconds(conn, pid, day)


def today_seconds(conn: sqlite3.Connection, pid: int, day: str) -> int:
    row = conn.execute("SELECT seconds FROM daily_usage WHERE profile_id=? AND day=?", (pid, day)).fetchone()
    return row[0] if row else 0


def playtime_status(conn: sqlite3.Connection, profile: sqlite3.Row, day: str) -> dict[str, Any]:
    used = today_seconds(conn, profile["id"], day)
    limit = profile["daily_limit_minutes"] * 60
    return {"day": day, "used_seconds": used, "limit_seconds": limit,
            "remaining_seconds": max(0, limit - used), "reached": used >= limit}


def wrong_book(conn: sqlite3.Connection, pid: int, include_resolved: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    q = "SELECT * FROM wrong_items WHERE profile_id=?" + ("" if include_resolved else " AND resolved=0") + " ORDER BY id DESC LIMIT ?"
    return [{"id": r["id"], "lesson_id": r["lesson_id"], "domain": r["domain"], "detail": json.loads(r["detail"]),
             "resolved": bool(r["resolved"]), "created_at": r["created_at"]} for r in conn.execute(q, (pid, limit))]


def known_hanzi(conn: sqlite3.Connection, pid: int) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT hanzi, lesson_id, first_seen FROM known_hanzi WHERE profile_id=? ORDER BY first_seen, hanzi", (pid,))]


def progress(conn: sqlite3.Connection, pid: int) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in conn.execute("SELECT pack_id, lesson_id, MAX(stars) s, MAX(score) sc, COUNT(*) n FROM results "
                          "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 GROUP BY pack_id, lesson_id", (pid,)):
        out[f"{r['pack_id']}/{r['lesson_id']}"] = {"pack_id": r["pack_id"], "lesson_id": r["lesson_id"],
                                                 "best_stars": r["s"], "best_score": r["sc"], "plays": r["n"]}
    return out


def stats(conn: sqlite3.Connection, profile: sqlite3.Row, domain_ids: list[str], today: str, days: int = 7) -> dict[str, Any]:
    pid = profile["id"]
    tot = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(duration_sec),0) dur, COALESCE(SUM(hints_used),0) hints, "
        "COALESCE(SUM(wrong_count),0) wrong, COUNT(DISTINCT CASE WHEN stars>=1 THEN pack_id||'/'||lesson_id END) cleared "
        "FROM results WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0", (pid,)).fetchone()
    summary = {
        "total_stars": profile["stars"], "results": tot["n"], "lessons_cleared": tot["cleared"],
        "lesson_seconds": tot["dur"], "hints_used": tot["hints"], "wrong_count": tot["wrong"],
        "known_hanzi": conn.execute("SELECT COUNT(*) FROM known_hanzi WHERE profile_id=?", (pid,)).fetchone()[0],
        "wrong_book_open": conn.execute("SELECT COUNT(*) FROM wrong_items WHERE profile_id=? AND resolved=0", (pid,)).fetchone()[0],
        "play_seconds_total": conn.execute("SELECT COALESCE(SUM(seconds),0) FROM daily_usage WHERE profile_id=?", (pid,)).fetchone()[0],
    }
    rows = {r["domain"]: r for r in conn.execute(
        "SELECT domain, COUNT(*) n, AVG(score) avg, SUM(CASE WHEN wrong_count=0 THEN 1 ELSE 0 END) clean, "
        "SUM(stars_awarded) stars, SUM(duration_sec) dur FROM results "
        "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 GROUP BY domain", (pid,))}
    domains = []
    for d in list(dict.fromkeys(domain_ids + [k for k in rows if k not in domain_ids])):
        r = rows.get(d)
        domains.append({
            "domain": d, "results": r["n"] if r else 0,
            "avg_score": round(r["avg"], 1) if r else None,
            "accuracy": round(r["avg"] / 100, 3) if r else None,
            "clean_rate": round(r["clean"] / r["n"], 3) if r else None,
            "stars_awarded": r["stars"] if r else 0, "duration_sec": r["dur"] if r else 0})
    weak = [{"lesson_id": r["lesson_id"], "pack_id": r["pack_id"], "domain": r["domain"], "template": r["template"],
             "plays": r["n"], "avg_score": round(r["avg"], 1), "wrong_total": r["wrong"], "hints_total": r["hints"]}
            for r in conn.execute(
                "SELECT lesson_id, pack_id, domain, MAX(template) template, COUNT(*) n, AVG(score) avg, "
                "SUM(wrong_count) wrong, SUM(hints_used) hints FROM results "
                "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 "
                "GROUP BY pack_id, lesson_id HAVING AVG(score) < 70 OR SUM(wrong_count) >= 2 "
                "ORDER BY AVG(score) ASC, SUM(wrong_count) DESC LIMIT 5", (pid,))]
    end = date.fromisoformat(today)
    span = [(end - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    play = dict(conn.execute("SELECT day, seconds FROM daily_usage WHERE profile_id=? AND day>=?", (pid, span[0])).fetchall())
    res = {r["day"]: r for r in conn.execute(
        "SELECT day, COUNT(*) n, SUM(duration_sec) dur, SUM(stars_awarded) st FROM results "
        "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 AND day>=? GROUP BY day",
        (pid, span[0]))}
    daily = [{"day": d, "play_seconds": play.get(d, 0), "lesson_seconds": res[d]["dur"] if d in res else 0,
              "results": res[d]["n"] if d in res else 0, "stars_awarded": res[d]["st"] if d in res else 0} for d in span]
    return {"summary": summary, "domains": domains, "weak_points": weak, "daily": daily}
