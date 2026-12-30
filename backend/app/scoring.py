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
    quest_slot: int | None = Field(default=None, ge=0, le=2)
    is_wrong_review: bool = False
    client_id: str | None = None
    voice_active: bool | None = None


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
    auto_resolve_wrong_items: bool = True,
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

    # 一次干净的过关会把该课以前的错题标为已攻克（错题变式巩固关走 Leitner 间隔复习箱，由 daily_quest 在连续 2 次独立过关后统一标记）
    if auto_resolve_wrong_items and r.wrong_count == 0 and r.score >= 70:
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


def today_extra_limit_seconds(conn: sqlite3.Connection, pid: int, day: str) -> int:
    row = conn.execute("SELECT extra_limit_seconds FROM daily_usage WHERE profile_id=? AND day=?", (pid, day)).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def extend_playtime_limit(
    conn: sqlite3.Connection,
    pid: int,
    day: str,
    extra_seconds: int,
    base_limit_seconds: int,
    max_extra_seconds: int = 12 * 3600,
) -> int:
    """为当日临时续时：若已超额先补齐至当前已用时长再追加 extra_seconds，跨日自然归零。"""
    row = conn.execute(
        "SELECT seconds, extra_limit_seconds FROM daily_usage WHERE profile_id=? AND day=?",
        (pid, day),
    ).fetchone()
    used = int(row["seconds"]) if row and row["seconds"] is not None else 0
    cur_extra = int(row["extra_limit_seconds"]) if row and row["extra_limit_seconds"] is not None else 0
    base = max(60, int(base_limit_seconds))
    target_extra = max(cur_extra + extra_seconds, max(0, used - base) + extra_seconds)
    new_extra = min(max_extra_seconds, max(cur_extra, target_extra))
    conn.execute(
        "INSERT INTO daily_usage(profile_id,day,seconds,extra_limit_seconds) VALUES (?,?,0,?) "
        "ON CONFLICT(profile_id,day) DO UPDATE SET extra_limit_seconds=excluded.extra_limit_seconds",
        (pid, day, new_extra),
    )
    conn.commit()
    return new_extra


def playtime_status(conn: sqlite3.Connection, profile: sqlite3.Row, day: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT seconds, extra_limit_seconds FROM daily_usage WHERE profile_id=? AND day=?",
        (profile["id"], day),
    ).fetchone()
    used = int(row["seconds"]) if row and row["seconds"] is not None else 0
    extra = int(row["extra_limit_seconds"]) if row and row["extra_limit_seconds"] is not None else 0
    keys = profile.keys() if hasattr(profile, "keys") else ()
    eyecare_enabled = bool(profile["eyecare_enabled"]) if "eyecare_enabled" in keys else True
    limit = profile["daily_limit_minutes"] * 60 + max(0, extra)
    return {"day": day, "used_seconds": used, "limit_seconds": limit,
            "remaining_seconds": max(0, limit - used), "reached": bool(eyecare_enabled and used >= limit)}


def _resolve_lesson_meta(
    conn: sqlite3.Connection,
    courses: Any | None,
    lesson_id: str,
    pack_id: str | None = None,
) -> tuple[str, str]:
    """跨全量课程包与动态课程表解析可读中文课程标题，杜绝家长看板错题本裸露英文 lesson_id。"""
    lid = str(lesson_id or "").strip()
    pid_str = str(pack_id or "").strip()
    if not lid:
        return "", ""
    if courses is not None:
        found = courses.find_lesson(lid, pid_str or None)
        if found is None and pid_str:
            found = courses.find_lesson(lid, None)
        if found is not None:
            lp, les, _wk = found
            return str(les.title or ""), str(lp.pack.title or "")
    try:
        row = conn.execute(
            "SELECT title FROM dynamic_lessons WHERE lesson_id=? ORDER BY id DESC LIMIT 1",
            (lid,),
        ).fetchone()
        if row and row["title"]:
            return str(row["title"]), "AI 定制练习"
    except Exception:
        pass
    return "", ""


def wrong_book(
    conn: sqlite3.Connection,
    pid: int,
    include_resolved: bool = False,
    limit: int = 100,
    courses: Any | None = None,
) -> list[dict[str, Any]]:
    q = (
        "SELECT w.*, COALESCE(r.pack_id, '') AS pack_id "
        "FROM wrong_items w LEFT JOIN results r ON r.id = w.result_id "
        "WHERE w.profile_id=?" + ("" if include_resolved else " AND w.resolved=0") + " ORDER BY w.id DESC LIMIT ?"
    )
    out: list[dict[str, Any]] = []
    for r in conn.execute(q, (pid, limit)):
        lesson_title, pack_title = _resolve_lesson_meta(conn, courses, r["lesson_id"], r["pack_id"])
        item: dict[str, Any] = {
            "id": r["id"],
            "lesson_id": r["lesson_id"],
            "pack_id": r["pack_id"],
            "domain": r["domain"],
            "detail": json.loads(r["detail"]),
            "resolved": bool(r["resolved"]),
            "created_at": r["created_at"],
        }
        if lesson_title:
            item["lesson_title"] = lesson_title
        if pack_title:
            item["pack_title"] = pack_title
        out.append(item)
    return out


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


def stats(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    domain_ids: list[str],
    today: str,
    days: int = 7,
    courses: Any | None = None,
) -> dict[str, Any]:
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
    weak = []
    for r in conn.execute(
        "SELECT lesson_id, pack_id, domain, MAX(template) template, COUNT(*) n, AVG(score) avg, "
        "SUM(wrong_count) wrong, SUM(hints_used) hints FROM results "
        "WHERE profile_id=? AND play_mode='normal' AND tainted_by_ai=0 "
        "GROUP BY pack_id, lesson_id HAVING AVG(score) < 70 OR SUM(wrong_count) >= 2 "
        "ORDER BY AVG(score) ASC, SUM(wrong_count) DESC LIMIT 5",
        (pid,),
    ):
        lesson_title, pack_title = _resolve_lesson_meta(conn, courses, r["lesson_id"], r["pack_id"])
        w_item: dict[str, Any] = {
            "lesson_id": r["lesson_id"],
            "pack_id": r["pack_id"],
            "domain": r["domain"],
            "template": r["template"],
            "plays": r["n"],
            "avg_score": round(r["avg"], 1),
            "wrong_total": r["wrong"],
            "hints_total": r["hints"],
        }
        if lesson_title:
            w_item["lesson_title"] = lesson_title
        if pack_title:
            w_item["pack_title"] = pack_title
        weak.append(w_item)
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


def weekly_trend(conn: sqlite3.Connection, pid: int, today: str, weeks: int = 4) -> list[dict[str, Any]]:
    """按自然周（周一～周日）聚合最近 N 周真实游玩与学习趋势，100% 源自数据库。"""
    end_day = date.fromisoformat(today)
    cur_monday = end_day - timedelta(days=end_day.weekday())
    first_monday = cur_monday - timedelta(days=7 * (max(1, weeks) - 1))
    first_iso = first_monday.isoformat()
    play_rows = dict(conn.execute(
        "SELECT day, seconds FROM daily_usage WHERE profile_id=? AND day>=?",
        (pid, first_iso),
    ).fetchall())
    res_rows = conn.execute(
        "SELECT day, COUNT(*) n, COALESCE(SUM(stars_awarded),0) st, COALESCE(SUM(score),0) score_sum, "
        "COALESCE(SUM(duration_sec),0) dur FROM results WHERE profile_id=? AND day>=? GROUP BY day",
        (pid, first_iso),
    ).fetchall()
    res_by_day = {r["day"]: r for r in res_rows}

    out: list[dict[str, Any]] = []
    for idx in range(max(1, weeks)):
        ws = first_monday + timedelta(days=idx * 7)
        we = ws + timedelta(days=6)
        iso_y, iso_w, _ = ws.isocalendar()
        play_sec = 0
        lesson_sec = 0
        results_n = 0
        stars_sum = 0
        score_sum = 0
        active_days = 0
        for d_off in range(7):
            d_str = (ws + timedelta(days=d_off)).isoformat()
            ps = int(play_rows.get(d_str, 0) or 0)
            rr = res_by_day.get(d_str)
            play_sec += ps
            if rr:
                results_n += int(rr["n"] or 0)
                stars_sum += int(rr["st"] or 0)
                score_sum += int(rr["score_sum"] or 0)
                lesson_sec += int(rr["dur"] or 0)
            if ps > 0 or (rr and int(rr["n"] or 0) > 0):
                active_days += 1
        out.append({
            "iso_week": f"{iso_y}-W{iso_w:02d}",
            "week_start": ws.isoformat(),
            "week_end": we.isoformat(),
            "week_label": f"{ws.month}/{ws.day}~{we.month}/{we.day}",
            "play_seconds": play_sec,
            "play_minutes": round(play_sec / 60, 1),
            "lesson_seconds": lesson_sec,
            "results": results_n,
            "stars_awarded": stars_sum,
            "avg_score": round(score_sum / results_n, 1) if results_n > 0 else None,
            "active_days": active_days,
            "is_current": idx == max(1, weeks) - 1,
        })
    return out


def hanzi_heatmap(conn: sqlite3.Connection, pid: int, courses) -> dict[str, Any]:
    """构建 64 个高频启蒙汉字掌握热力图（与 known_hanzi / results 真实数据 100% 一致）。

    掌握等级 level:
      0 = 未接触
      1 = 学习中（练过对应识字关，尚未点亮或未达标）
      2 = 已认识（已记入 known_hanzi）
      3 = 熟练掌握（已记入 known_hanzi 且对应课拿过 3 星或练习 ≥2 次）
    """
    known_map = {
        r["hanzi"]: {"lesson_id": r["lesson_id"], "first_seen": r["first_seen"]}
        for r in conn.execute(
            "SELECT hanzi, lesson_id, first_seen FROM known_hanzi WHERE profile_id=?",
            (pid,),
        ).fetchall()
    }
    res_map = {
        r["lesson_id"]: {
            "plays": int(r["n"] or 0),
            "best_stars": int(r["s"] or 0),
            "best_score": int(r["sc"] or 0),
            "last_played": r["last_at"],
        }
        for r in conn.execute(
            "SELECT lesson_id, COUNT(*) n, MAX(stars) s, MAX(score) sc, MAX(created_at) last_at "
            "FROM results WHERE profile_id=? GROUP BY lesson_id",
            (pid,),
        ).fetchall()
    }

    entries: dict[str, dict[str, Any]] = {}
    lp = courses.get("age-4-5") if courses is not None else None
    if lp is not None:
        for w in sorted(lp.pack.weeks, key=lambda x: x.week):
            stage = str(getattr(w, "stage", None) or ("L1" if w.week <= 4 else ("L2" if w.week <= 8 else "L3")))
            flash_lesson = next((l for l in w.lessons if l.template == "flash_card"), None)
            literacy_lesson_ids = [
                l.id for l in w.lessons if l.template in ("flash_card", "hanzi_magic")
            ]
            card_meta: dict[str, dict[str, str]] = {}
            if flash_lesson and isinstance(flash_lesson.args, dict):
                for c in flash_lesson.args.get("cards") or []:
                    if isinstance(c, dict) and c.get("glyph"):
                        card_meta[str(c["glyph"])] = {
                            "pinyin": str(c.get("pinyin") or ""),
                            "meaning": str(c.get("meaning") or ""),
                        }
            week_hanzi = list(getattr(w, "hanzi", None) or (flash_lesson.hanzi if flash_lesson else []))
            for ch in week_hanzi:
                if ch in entries:
                    for lid in literacy_lesson_ids:
                        if lid not in entries[ch]["lesson_ids"]:
                            entries[ch]["lesson_ids"].append(lid)
                    continue
                cm = card_meta.get(ch) or {}
                entries[ch] = {
                    "glyph": ch,
                    "week": w.week,
                    "stage": stage,
                    "pinyin": cm.get("pinyin", ""),
                    "meaning": cm.get("meaning", ""),
                    "pack_id": lp.pack.pack_id,
                    "lesson_id": flash_lesson.id if flash_lesson else (literacy_lesson_ids[0] if literacy_lesson_ids else None),
                    "lesson_ids": list(literacy_lesson_ids),
                }

    # 若孩子认识了 64 字表之外的汉字（如动态关卡），不遗漏统计
    items: list[dict[str, Any]] = []
    stage_summary: dict[str, dict[str, int]] = {
        "L1": {"total": 0, "known": 0, "mastered": 0, "learning": 0},
        "L2": {"total": 0, "known": 0, "mastered": 0, "learning": 0},
        "L3": {"total": 0, "known": 0, "mastered": 0, "learning": 0},
    }
    known_in_bank = 0
    mastered_count = 0
    learning_count = 0
    for ch, meta in entries.items():
        kinfo = known_map.get(ch)
        lids = list(dict.fromkeys(meta["lesson_ids"] + ([kinfo["lesson_id"]] if kinfo and kinfo.get("lesson_id") else [])))
        plays = sum(res_map[lid]["plays"] for lid in lids if lid in res_map)
        best_stars = max((res_map[lid]["best_stars"] for lid in lids if lid in res_map), default=0)
        best_score = max((res_map[lid]["best_score"] for lid in lids if lid in res_map), default=0)
        if kinfo:
            level = 3 if (best_stars >= 3 or plays >= 2) else 2
            known_in_bank += 1
            if level == 3:
                mastered_count += 1
        elif plays > 0:
            level = 1
            learning_count += 1
        else:
            level = 0
        st = meta["stage"] if meta["stage"] in stage_summary else "L1"
        stage_summary[st]["total"] += 1
        if level >= 2:
            stage_summary[st]["known"] += 1
        if level == 3:
            stage_summary[st]["mastered"] += 1
        elif level == 1:
            stage_summary[st]["learning"] += 1
        items.append({
            "glyph": ch,
            "week": meta["week"],
            "stage": st,
            "pinyin": meta["pinyin"],
            "meaning": meta["meaning"],
            "pack_id": meta["pack_id"],
            "lesson_id": meta["lesson_id"],
            "level": level,
            "known": bool(kinfo),
            "plays": plays,
            "best_stars": best_stars,
            "best_score": best_score,
            "first_seen": kinfo["first_seen"] if kinfo else None,
        })

    extra_known = [ch for ch in known_map if ch not in entries]
    return {
        "total": len(items),
        "known": known_in_bank,
        "known_total_all": len(known_map),
        "extra_known": extra_known,
        "mastered": mastered_count,
        "learning": learning_count,
        "unseen": max(0, len(items) - known_in_bank - learning_count),
        "by_stage": stage_summary,
        "items": items,
    }


SUNDAY_TASK_GUIDES: dict[int, dict[str, Any]] = {
    1: {"materials": ["户外落叶/小石头", "小布袋"], "duration_min": 15, "steps": ["和孩子走出家门，寻找 1 片树叶、1 颗小石头和天上的云", "让孩子边指边数 1~5，说出对应的自然字「日/山/水/木」", "回家把小宝贝排成一排，请孩子介绍今天的发现"]},
    2: {"materials": ["积木或常见玩具", "2 个收纳篮"], "duration_min": 15, "steps": ["全家一起用积木搭一座小城堡", "按颜色或形状约定 2 个收纳篮的规则", "倒数 3 分钟，一起把玩具送回对应的家"]},
    3: {"materials": ["手电筒", "小皮球或橘子"], "duration_min": 15, "steps": ["傍晚出门看天色从亮变暗，数一数第一批亮起来的星星", "回家关灯用手电筒照小皮球，演示地球转动产生白天和黑夜", "请孩子说说晚上为什么要早睡"]},
    4: {"materials": ["家里的红黄绿卡纸或玩具"], "duration_min": 15, "steps": ["布置客厅“马路”，爸妈举红黄绿牌当红绿灯，孩子按规则过马路", "演练走散安全小剧场：停在原地、找穿制服的叔叔阿姨求助", "复习爸爸妈妈的称呼与安全口诀"]},
    5: {"materials": ["七色彩笔", "白纸"], "duration_min": 15, "steps": ["和孩子一起按红橙黄绿青蓝紫画出七色彩虹", "在彩虹下的草地上画 3~6 种喜欢的小动物并数一数总数", "请孩子把画讲成一个 3 句话的小故事"]},
    6: {"materials": ["公园落叶与花瓣", "胶棒与卡纸"], "duration_min": 20, "steps": ["户外捡拾不同形状和颜色的落叶与花瓣", "按形状大小分类后拼成一只小蝴蝶或一棵树", "一起深呼吸三次，感受户外微风和大自然气息"]},
    7: {"materials": ["3~5 支不同长短的铅笔或吸管"], "duration_min": 15, "steps": ["把家里长短不一的铅笔或小玩具混在一起", "请孩子按“从短到长”排成一队，再试着按“ABAB/AABB”排队", "用身体当小机器人，按爸妈口令前进、左转、右转找宝藏"]},
    8: {"materials": ["家庭拼图或飞行棋/桌游"], "duration_min": 20, "steps": ["选一款简单拼图或掷骰子桌游，约定每人轮流一次", "掷出点数后让孩子自己点数前进，感受加减变化", "结束时互相拥抱，夸夸彼此轮流等待的好习惯"]},
    9: {"materials": ["放大镜（可选）", "画本与彩笔"], "duration_min": 15, "steps": ["去花园或小区草坪观察一只小蚂蚁或蝴蝶，不打扰小动物", "说出它身上的颜色（红/黄/蓝/绿）和身体特点", "回家把观察到的小生命画进自然笔记"]},
    10: {"materials": ["橡皮泥/黏土", "树叶或恐龙模型"], "duration_min": 15, "steps": ["把橡皮泥压成小饼，用树叶或小恐龙脚印压出清晰纹路", "对比“高矮/长短/快慢”，聊聊恐龙时代的故事", "晾干当成孩子的专属“小小自然化石”收藏"]},
    11: {"materials": ["A4 纸折成 3 格", "彩笔"], "duration_min": 15, "steps": ["把白纸分成 3 格：开头、遇到了什么、开心结局", "由孩子口述剧情并涂鸦，爸妈帮忙写上关键词", "晚饭后请孩子当绘本小主播讲给全家听"]},
    12: {"materials": ["本周星星记录", "小贴纸或自制奖状"], "duration_min": 20, "steps": ["举办“小小AI启蒙岛毕业派对”，回顾 12 周学会的本领", "一起完成一轮客厅寻宝或合作桌游", "由孩子给自己颁一颗“护眼与探索小勋章”，约定继续保持好习惯"]},
}


def sunday_tasks(conn: sqlite3.Connection, pid: int, courses) -> dict[str, Any]:
    """返回 12 周「每周日无屏幕亲子实操任务卡」与真实打卡记录。"""
    logs = {
        int(r["week"]): {"completed": bool(r["completed"]), "note": r["note"], "completed_at": r["completed_at"]}
        for r in conn.execute(
            "SELECT week, completed, note, completed_at FROM sunday_task_logs WHERE profile_id=?",
            (pid,),
        ).fetchall()
    }
    items: list[dict[str, Any]] = []
    lp = courses.get("age-4-5") if courses is not None else None
    weeks_src = sorted(lp.pack.weeks, key=lambda x: x.week) if lp is not None else []
    for w in weeks_src:
        wk = int(w.week)
        stage = str(getattr(w, "stage", None) or ("L1" if wk <= 4 else ("L2" if wk <= 8 else "L3")))
        tips = getattr(w, "parent_tips", None) or []
        sun = next((t for t in tips if isinstance(t, dict) and "周日" in str(t.get("day") or "")), None)
        tip_text = str(sun.get("tip") or "") if sun else ""
        guide = SUNDAY_TASK_GUIDES.get(wk) or {
            "materials": ["家中常见物品"],
            "duration_min": 15,
            "steps": [tip_text or "和孩子一起开展 15 分钟无屏幕亲子互动"],
        }
        lg = logs.get(wk)
        items.append({
            "week": wk,
            "stage": stage,
            "week_title": w.title,
            "activity": (sun.get("activity") if sun else None) or "无屏幕亲子实操日",
            "tip": tip_text or guide["steps"][0],
            "materials": guide["materials"],
            "duration_min": guide["duration_min"],
            "steps": guide["steps"],
            "completed": bool(lg and lg["completed"]),
            "note": lg["note"] if lg else "",
            "completed_at": lg["completed_at"] if (lg and lg["completed"]) else None,
        })
    completed_count = sum(1 for it in items if it["completed"])
    next_uncompleted = next((it["week"] for it in items if not it["completed"]), items[-1]["week"] if items else 1)
    return {
        "total": len(items),
        "completed_count": completed_count,
        "recommended_week": next_uncompleted,
        "items": items,
    }


def set_sunday_task(
    conn: sqlite3.Connection,
    pid: int,
    week: int,
    completed: bool,
    note: str,
    now: str,
) -> dict[str, Any]:
    conn.execute(
        "INSERT INTO sunday_task_logs(profile_id, week, completed, note, completed_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(profile_id, week) DO UPDATE SET completed=excluded.completed, note=excluded.note, completed_at=excluded.completed_at",
        (pid, int(week), 1 if completed else 0, (note or "").strip()[:200], now),
    )
    conn.commit()
    return {"week": int(week), "completed": bool(completed), "note": (note or "").strip()[:200], "completed_at": now if completed else None}


# ---- 逐关学习记录统一聚合引擎（目标 #982：list_lessons 与课程目录天然自带逐关记录） ----

LESSON_STATUS_UNPLAYED = "unplayed"
LESSON_STATUS_PLAYED_NOT_PASSED = "played_not_passed"
LESSON_STATUS_PASSED = "passed"

LESSON_STATUS_RANK: dict[str, int] = {
    LESSON_STATUS_UNPLAYED: 0,
    LESSON_STATUS_PLAYED_NOT_PASSED: 1,
    LESSON_STATUS_PASSED: 2,
}

LESSON_STATUS_LEGEND: dict[str, str] = {
    LESSON_STATUS_UNPLAYED: "未玩过：当前孩子尚无该关游玩或结算记录，优先推荐",
    LESSON_STATUS_PLAYED_NOT_PASSED: "已玩未通关：进入游玩过或曾结算但尚未独立达标（独立通关线：stars>=1 即 score>=40），可引导攻克",
    LESSON_STATUS_PASSED: "已通关：已独立达标通关（stars>=1），有未玩关卡时禁止重复推荐",
}


def default_learning_record() -> dict[str, Any]:
    """未玩过关卡的标准学习记录结构。"""
    return {
        "status": LESSON_STATUS_UNPLAYED,
        "played": False,
        "passed": False,
        "completed": False,
        "play_count": 0,
        "result_count": 0,
        "best_score": None,
        "best_stars": 0,
        "last_score": None,
        "last_stars": None,
        "last_played_at": None,
    }


def _empty_bucket() -> dict[str, Any]:
    return {
        "result_count": 0,
        "independent_passed": False,
        "ind_best_score": None,
        "ind_best_stars": 0,
        "any_best_score": None,
        "last_result_id": -1,
        "last_score": None,
        "last_stars": None,
        "last_result_at": None,
        "linked_sids": set(),
    }


def _accumulate_result_row(bucket: dict[str, Any], row: sqlite3.Row) -> None:
    rid = int(row["id"])
    score = int(row["score"])
    stars = int(row["stars"])
    tainted = bool(row["tainted_by_ai"])
    created_at = str(row["created_at"] or "")
    gsid = str(row["game_session_id"] or "").strip()

    bucket["result_count"] += 1
    if gsid:
        bucket["linked_sids"].add(gsid)
    if bucket["any_best_score"] is None or score > bucket["any_best_score"]:
        bucket["any_best_score"] = score
    if not tainted:
        if stars >= 1 or score >= 40:
            bucket["independent_passed"] = True
        if bucket["ind_best_score"] is None or score > bucket["ind_best_score"]:
            bucket["ind_best_score"] = score
        if stars > bucket["ind_best_stars"]:
            bucket["ind_best_stars"] = stars
    if rid >= bucket["last_result_id"]:
        bucket["last_result_id"] = rid
        bucket["last_score"] = score
        bucket["last_stars"] = 0 if tainted else stars
        bucket["last_result_at"] = created_at or bucket["last_result_at"]


def _merge_buckets(*buckets: dict[str, Any] | None) -> dict[str, Any]:
    merged = _empty_bucket()
    for b in buckets:
        if not b:
            continue
        merged["result_count"] += b["result_count"]
        merged["independent_passed"] = merged["independent_passed"] or b["independent_passed"]
        if b["ind_best_score"] is not None and (
            merged["ind_best_score"] is None or b["ind_best_score"] > merged["ind_best_score"]
        ):
            merged["ind_best_score"] = b["ind_best_score"]
        if b["ind_best_stars"] > merged["ind_best_stars"]:
            merged["ind_best_stars"] = b["ind_best_stars"]
        if b["any_best_score"] is not None and (
            merged["any_best_score"] is None or b["any_best_score"] > merged["any_best_score"]
        ):
            merged["any_best_score"] = b["any_best_score"]
        if b["last_result_id"] > merged["last_result_id"]:
            merged["last_result_id"] = b["last_result_id"]
            merged["last_score"] = b["last_score"]
            merged["last_stars"] = b["last_stars"]
            merged["last_result_at"] = b["last_result_at"]
        merged["linked_sids"].update(b["linked_sids"])
    return merged


def lesson_learning_records(conn: sqlite3.Connection, pid: int) -> dict[str, Any]:
    """一次读取并聚合单个孩子档案在 results 与 game_sessions 中的全部逐关学习记录。

    设计口径：
    - 仅统计当前 profile_id 的正常游玩记录（play_mode='normal'），纯波波示范（play_mode='demo'）不误标为孩子已玩；
    - 兼容 /data/kids.db 存量历史数据：results 中 pack_id='' 的老记录按 lesson_id 自动兜底归并；
    - 合并 game_sessions（无 pack_id 列）以准确捕获“进入游玩但中途退出尚未结算”的关卡（如多小关迷宫）。
    """
    by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    by_empty_pack: dict[str, dict[str, Any]] = {}
    by_lesson_fallback: dict[str, dict[str, Any]] = {}

    res_rows = conn.execute(
        "SELECT id, pack_id, lesson_id, score, stars, tainted_by_ai, created_at, game_session_id "
        "FROM results WHERE profile_id=? AND play_mode='normal' ORDER BY id ASC",
        (pid,),
    ).fetchall()
    for row in res_rows:
        lid = str(row["lesson_id"] or "").strip()
        if not lid:
            continue
        pk = str(row["pack_id"] or "").strip()
        if pk:
            bucket = by_pair.setdefault((pk, lid), _empty_bucket())
            _accumulate_result_row(bucket, row)
        else:
            bucket = by_empty_pack.setdefault(lid, _empty_bucket())
            _accumulate_result_row(bucket, row)
        fb = by_lesson_fallback.setdefault(lid, _empty_bucket())
        _accumulate_result_row(fb, row)

    sessions_by_lesson: dict[str, dict[str, Any]] = {}
    sess_rows = conn.execute(
        "SELECT session_id, lesson_id, started_at, ended_at, score, cleared, tainted_by_ai "
        "FROM game_sessions WHERE profile_id=? AND lesson_id!='' AND play_mode='normal' "
        "ORDER BY started_ts ASC, rowid ASC",
        (pid,),
    ).fetchall()
    for row in sess_rows:
        lid = str(row["lesson_id"] or "").strip()
        if not lid:
            continue
        sid = str(row["session_id"] or "").strip()
        ts_str = str(row["ended_at"] or row["started_at"] or "")
        info = sessions_by_lesson.setdefault(lid, {"sids": set(), "last_at": None})
        if sid:
            info["sids"].add(sid)
        if ts_str and (info["last_at"] is None or ts_str > info["last_at"]):
            info["last_at"] = ts_str

    return {
        "profile_id": pid,
        "by_pair": by_pair,
        "by_empty_pack": by_empty_pack,
        "by_lesson_fallback": by_lesson_fallback,
        "sessions_by_lesson": sessions_by_lesson,
    }


def resolve_lesson_record(
    records_index: dict[str, Any] | None,
    pack_id: str | None,
    lesson_id: str,
) -> dict[str, Any]:
    """根据 lesson_learning_records() 返回的索引解析单门课的标准化学习记录。"""
    if not records_index:
        return default_learning_record()
    pk = str(pack_id or "").strip()
    lid = str(lesson_id or "").strip()
    if not lid:
        return default_learning_record()

    by_pair = records_index["by_pair"]
    by_empty_pack = records_index["by_empty_pack"]
    by_lesson_fallback = records_index["by_lesson_fallback"]
    sessions_by_lesson = records_index["sessions_by_lesson"]

    if pk:
        pair_b = by_pair.get((pk, lid))
        empty_b = by_empty_pack.get(lid)
        merged = _merge_buckets(pair_b, empty_b)
    else:
        merged = _merge_buckets(by_lesson_fallback.get(lid))

    sess_info = sessions_by_lesson.get(lid)
    unlinked_sessions = 0
    last_sess_at = None
    if sess_info:
        unlinked_sessions = len(sess_info["sids"] - merged["linked_sids"])
        last_sess_at = sess_info["last_at"]

    result_count = int(merged["result_count"])
    play_count = result_count + unlinked_sessions
    if play_count <= 0:
        return default_learning_record()

    passed = bool(merged["independent_passed"])
    status = LESSON_STATUS_PASSED if passed else LESSON_STATUS_PLAYED_NOT_PASSED
    best_score = merged["ind_best_score"] if merged["ind_best_score"] is not None else merged["any_best_score"]
    best_stars = int(merged["ind_best_stars"])
    last_played_at = merged["last_result_at"]
    if last_sess_at and (last_played_at is None or last_sess_at > last_played_at):
        last_played_at = last_sess_at

    return {
        "status": status,
        "played": True,
        "passed": passed,
        "completed": passed,
        "play_count": play_count,
        "result_count": result_count,
        "best_score": best_score,
        "best_stars": best_stars,
        "last_score": merged["last_score"],
        "last_stars": merged["last_stars"],
        "last_played_at": last_played_at,
    }


def attach_learning_record(item: dict[str, Any], rec: dict[str, Any], *, compact: bool = False) -> dict[str, Any]:
    """将标准化逐关学习记录附加到课程摘要字典上。

    - compact=False（供 list_lessons）：同时写入 learning_record 嵌套对象与顶层直读字段，助手零解析门槛；
    - compact=True（供前端 catalog）：仅附带轻量 learning_record 对象，保持弱网体积精简。
    """
    if compact:
        item["learning_record"] = {
            "status": rec["status"],
            "played": rec["played"],
            "passed": rec["passed"],
            "completed": rec["completed"],
            "play_count": rec["play_count"],
            "best_score": rec["best_score"],
            "best_stars": rec["best_stars"],
            "last_score": rec["last_score"],
            "last_played_at": rec["last_played_at"],
        }
        return item

    item["learning_record"] = dict(rec)
    item["play_status"] = rec["status"]
    item["played"] = rec["played"]
    item["passed"] = rec["passed"]
    item["completed"] = rec["completed"]
    item["play_count"] = rec["play_count"]
    item["best_score"] = rec["best_score"]
    item["best_stars"] = rec["best_stars"]
    item["last_score"] = rec["last_score"]
    item["last_played_at"] = rec["last_played_at"]
    return item


def build_progress_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总当前筛选课程池的游玩/通关统计。"""
    unplayed = 0
    played_not_passed = 0
    passed = 0
    for it in items:
        st = it.get("play_status") or (it.get("learning_record") or {}).get("status") or LESSON_STATUS_UNPLAYED
        if st == LESSON_STATUS_PASSED:
            passed += 1
        elif st == LESSON_STATUS_PLAYED_NOT_PASSED:
            played_not_passed += 1
        else:
            unplayed += 1
    total = len(items)
    played = played_not_passed + passed
    return {
        "total_matched": total,
        "unplayed_count": unplayed,
        "played_not_passed_count": played_not_passed,
        "passed_count": passed,
        "played_count": played,
        "all_played": total > 0 and unplayed == 0,
        "all_passed": total > 0 and passed == total,
    }


def build_recommendation_hint(summary: dict[str, Any]) -> str:
    """生成给站点助手的防重复推荐直白行动指引。"""
    total = int(summary.get("total_matched") or 0)
    unplayed = int(summary.get("unplayed_count") or 0)
    pnp = int(summary.get("played_not_passed_count") or 0)
    passed = int(summary.get("passed_count") or 0)
    if total == 0:
        return "当前筛选条件暂无匹配课程，请放宽筛选条件后重新查询 list_lessons。"
    if unplayed > 0:
        return (
            f"当前匹配共 {total} 课（未玩 {unplayed} / 已玩未通关 {pnp} / 已通关 {passed}）："
            "列表已按未玩优先排序，请优先推荐 play_status='unplayed'（其次 'played_not_passed'）的关卡，"
            "严禁在仍有未玩关卡时重复推荐已玩过或已通关关卡。"
        )
    if pnp > 0:
        return (
            f"当前匹配 {total} 课均已玩过（其中 {pnp} 课待通关、{passed} 课已通关）："
            "请优先引导孩子攻克 play_status='played_not_passed' 的关卡，或询问是否换其他学科/难度。"
        )
    return (
        f"当前匹配 {total} 课已全部通关：列表已将低星或最久未玩关卡排在前面，"
        "可向孩子说明这一类都通关啦，再建议切换其他分类、进阶难度，或重玩冲三星。"
    )
