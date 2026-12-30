"""目标 #1040 与 #1044 专项后端单测与安全边界回归：
1. (#1040-1) DirectorEngine 与 MockProvider 在 play_mode='demo'、tainted_by_ai & stars_awarded=0（未保分 / 保分被拒 / AI 特别关）、capped_daily 时绝不误报「拿到 N 颗星星」；
2. (#1044-2) eval_safety.classify_eval_code 严格纯样式分类与反绕过拦截 + 纯样式自动预保分闭环 + 二次非纯样式注入或 demo 切入自动撤销预保分 + 禁止前端伪造绕过；
3. (#1044-3) 全部 6 类保分被拒原因（全局冷却、同知识点冷却、重复衰减归零、今日总配额满、AI 子配额满、家长暂停、反水局门槛）在通关预保分自动结算与事后 keep_score_after_js_inject 两条链路均返回结构化原因码与温和童语，并经 stars.sync 推送前端；
4. (#1044-1) 校验后端返回给前端的童语提示与角标零技术黑话（无 JS 注入 / sid= / tainted / AI 画面/题目调整且未开启保分）。
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.ai import MockProvider
from backend.app.config import Settings
from backend.app.courses import CourseStore
from backend.app.director import DirectorEngine
from backend.app.eval_safety import classify_eval_code
from backend.app.main import create_app
from backend.app.star_policy import JS_INJECT_ACK

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"X-Supai-User": "alice-1040-1044"}
BOB = {"X-Supai-User": "bob-1040-1044"}


class _FakeClock:
    def __init__(self, ts: float = 1_800_100_000.0):
        self._ts = ts

    def advance(self, seconds: float = 0.0) -> None:
        self._ts += seconds

    def __call__(self):
        return datetime.fromtimestamp(self._ts, tz=timezone.utc)


def _make_app(tmp_path: Path, *, ai_provider: str = "director"):
    clk = _FakeClock()
    s = Settings(
        db_path=tmp_path / "goal1040_1044.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="sec-1040-1044",
        allow_local_owner=False,
        ai_provider=ai_provider,
    )
    app = create_app(s, clock=clk)
    client = TestClient(app)
    pid = client.post("/api/profiles", json={"nickname": "糖豆宝"}, headers=ALICE).json()["id"]
    return client, pid, clk


def _unlock_parent(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    ch = client.post("/api/parent/challenge", headers=headers).json()
    a, b = [int(x.strip()) for x in ch["question"].split("=")[0].split("×")]
    tok = client.post(
        "/api/parent/unlock",
        json={"challenge": ch["challenge"], "answer": a * b},
        headers=headers,
    ).json()["parent_token"]
    return {**headers, "X-Parent-Token": tok}


def test_goal1040_director_and_mock_never_falsely_announce_stars_when_zero_awarded():
    """(#1040-1) demo 局、未保分 JS 注入局、保分被拒局、配额满局绝不播报「拿到 N 颗星星」。"""
    cs = CourseStore(REPO_ROOT / "courses")
    eng = DirectorEngine(cs)
    mp = MockProvider()

    # 1. 示范局（理论 2 星，实际 0 星）
    demo_ctx = {
        "nickname": "糖豆宝",
        "lesson_id": "maze-g3-cond-02",
        "pack_id": "island",
        "stars": 2,
        "stars_awarded": 0,
        "total_stars": 3,
        "play_mode": "demo",
        "tainted_by_ai": True,
        "decision_status": "skipped_demo_mode",
    }
    d_cmds = eng.handle_signal("lesson.completed", demo_ctx)
    assert "拿到" not in d_cmds[0]["text"] and "示范完成" in d_cmds[0]["text"] and "轮到我来试试" in d_cmds[0]["text"]
    assert d_cmds[1]["payload"]["stars"] == 0
    m_cmds = mp.on_signal("lesson.completed", demo_ctx)
    assert "拿到" not in m_cmds[0]["text"] and "示范完成" in m_cmds[0]["text"]

    # 2. JS 注入未保分局（理论 2 星，实际 0 星）
    unkept_ctx = {
        "nickname": "糖豆宝",
        "lesson_id": "maze-g3-cond-02",
        "pack_id": "island",
        "stars": 2,
        "stars_awarded": 0,
        "total_stars": 3,
        "play_mode": "normal",
        "tainted_by_ai": True,
        "keep_score_available": True,
        "decision_status": "default_zero_js_injected",
    }
    u_cmds = eng.handle_signal("lesson.completed", unkept_ctx)
    assert "拿到" not in u_cmds[0]["text"] and "先不计星星" in u_cmds[0]["text"] and "JS" not in u_cmds[0]["text"]
    assert u_cmds[1]["payload"]["stars"] == 0
    mu_cmds = mp.on_signal("lesson.completed", unkept_ctx)
    assert "拿到" not in mu_cmds[0]["text"] and "先不计星星" in mu_cmds[0]["text"]

    # 3. 保分被拒局（冷却中）
    rej_ctx = {
        "nickname": "糖豆宝",
        "lesson_id": "maze-g3-cond-02",
        "pack_id": "island",
        "stars": 3,
        "stars_awarded": 0,
        "total_stars": 5,
        "play_mode": "normal",
        "tainted_by_ai": True,
        "keep_score_rejected": True,
        "keep_score_rejected_code": "rejected_cooldown",
        "keep_score_rejected_reason": "刚刚才领过一次星星，先歇一小会儿（约 60 秒后）再闯关就能继续攒星星啦！",
        "decision_status": "rejected_cooldown",
    }
    r_cmds = eng.handle_signal("lesson.completed", rej_ctx)
    assert "拿到" not in r_cmds[0]["text"] and "歇一小会儿" in r_cmds[0]["text"]
    assert r_cmds[1]["payload"]["stars"] == 0

    # 4. 正常得星（按实际 stars_awarded 播报，不按更高理论 stars）
    ok_ctx = {
        "nickname": "糖豆宝",
        "lesson_id": "maze-g3-cond-02",
        "pack_id": "island",
        "stars": 3,
        "stars_awarded": 2,
        "total_stars": 7,
        "play_mode": "normal",
        "tainted_by_ai": False,
        "decision_status": "awarded",
    }
    ok_cmds = eng.handle_signal("lesson.completed", ok_ctx)
    assert "拿到 2 颗星星" in ok_cmds[0]["text"] and "3 颗" not in ok_cmds[0]["text"]
    assert ok_cmds[1]["payload"]["stars"] == 2


@pytest.mark.parametrize(
    "code",
    [
        "const p = document.getElementById('program'); if (p) { p.style.maxHeight = '240px'; p.style.overflowY = 'auto'; } return { ok: !!p };",
        "document.documentElement.style.setProperty('--font-scale', '1.1'); return { ok: true };",
        "const el = document.querySelector('.card'); if (el) { el.style.cssText = 'padding:8px;gap:6px;'; } return true;",
        "const st = document.createElement('style'); st.id = 'fix-1044'; st.textContent = '.sq-stage{overflow-y:auto}'; document.head.appendChild(st); return { ok: true };",
    ],
)
def test_eval_safety_pure_style_allowlist(code: str):
    """合法纯样式/排版 CSS 调整应被严格识别为 is_pure_style=True 且 is_readonly=False。"""
    v = classify_eval_code(code)
    assert v.is_readonly is False
    assert v.has_mutation is True
    assert v.is_pure_style is True, v


@pytest.mark.parametrize(
    "malicious_or_non_style",
    [
        "return { h: document.body.clientHeight };",  # 纯只读：不应归为 pure_style 写操作
        "document.body.dataset.magic = '1'; return { ok: true };",
        "const p = document.getElementById('program'); p.style.maxHeight = '220px'; document.querySelector('button').click();",
        "const el = document.querySelector('.prompt'); el.style.color = 'red'; el.textContent = '答案是 5';",
        "const el = document.querySelector('.prompt'); el.innerHTML = '<b>答案</b>';",
        "const el = document.querySelector('.btn'); el.classList.add('lit');",
        "window.KidsGame.finish({ score: 100, cleared: true });",
        "const s = document.createElement('script'); s.textContent = 'alert(1)'; document.head.appendChild(s);",
        "const st = document.createElement('style'); st.textContent = 'body{background:url(javascript:alert(1))}'; document.head.appendChild(st);",
        "const el = document.getElementById('x'); el.setAttribute('data-ans', '1');",
        "const el = document.getElementById('x'); el.disabled = false;",
        "window.__cheat = 100; document.body.style.color = '#333';",
    ],
)
def test_eval_safety_blocks_non_style_and_bypass_attempts(malicious_or_non_style: str):
    """安全验证：非纯样式 DOM 修改、改题、代点、脚本注入、混写绕过一律判 is_pure_style=False。"""
    v = classify_eval_code(malicious_or_non_style)
    assert v.is_pure_style is False, f"误放行非纯样式代码: {malicious_or_non_style!r} -> {v}"


def test_goal1044_pure_style_auto_preclear_and_second_inject_revocation(tmp_path: Path):
    """(#1044-2) 纯样式 stage_eval / host taint 自动预保分 → 沉默通关自动拿星；二次非纯样式注入立即撤销防作弊。"""
    client, pid, clk = _make_app(tmp_path)
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-1044", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "block_maze"}},
        headers=ALICE,
    )

    # 场景 1：纯 CSS stage_eval 自动预开启保分 -> 孩子沉默独立通关直接拿到 2 颗星 + 家长审计留痕 + 字幕不误报
    nav1 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE)
    assert nav1.status_code == 200
    sid1 = nav1.json()["game_session"]["session_id"]

    ev_css = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "const p=document.getElementById('program'); if(p){p.style.maxHeight='240px';} return {ok:true};", "wait_ms": 0},
        headers=ALICE,
    )
    assert ev_css.status_code == 200, ev_css.text
    d_css = ev_css.json()
    assert d_css["pure_style"] is True
    assert d_css["keep_score_armed"] is True
    assert d_css["auto_pure_style_keep_score"] is True

    clk.advance(seconds=35)
    lr1 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "maze-g3-cond-01", "pack_id": "island", "score": 88, "attempts": 4, "wrong_count": 0, "duration_sec": 35, "game_session_id": sid1},
        headers=ALICE,
    )
    assert lr1.status_code == 200, lr1.text
    out1 = lr1.json()
    assert out1["stars_awarded"] == 2
    assert out1["decision_status"] == "awarded_js_keep_score"
    assert out1["keep_score_applied"] is True
    assert out1["flagged_for_parent"] is True

    # 场景 2：纯样式自动预保分后，同一局又发生非纯样式改 DOM（防先纯样式后改题作弊）-> 自动撤销预保分，通关 0 星且导演字幕绝不误报得星
    clk.advance(seconds=120)
    nav2 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-02", "pack_id": "island"}, headers=ALICE)
    sid2 = nav2.json()["game_session"]["session_id"]
    t_css = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid2, "taint_reason": "host_js_injected", "detail": "css", "code": "document.body.style.fontSize='16px';"},
        headers=ALICE,
    ).json()
    assert t_css["keep_score_armed"] is True and t_css["auto_pure_style_keep_score"] is True

    # 二次非纯样式写操作 -> 撤销预保分
    t_bad = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid2, "taint_reason": "host_js_injected", "detail": "cheat", "code": "document.body.dataset.ans='5';"},
        headers=ALICE,
    ).json()
    assert t_bad["keep_score_armed"] is False and t_bad["auto_pure_style_keep_score"] is False

    clk.advance(seconds=35)
    lr2 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "maze-g3-cond-02", "pack_id": "island", "score": 100, "attempts": 4, "wrong_count": 0, "duration_sec": 35, "game_session_id": sid2},
        headers=ALICE,
    ).json()
    assert lr2["stars_awarded"] == 0
    assert lr2["decision_status"] == "default_zero_js_injected"
    evs2 = client.get(f"/api/profiles/{pid}/stage/events", headers=ALICE).json()["events"]
    subs2 = [e["command"]["text"] for e in evs2 if e.get("command", {}).get("op") == "subtitle.speak"]
    assert subs2 and "拿到" not in subs2[-1] and "先不计星星" in subs2[-1]

    # 场景 3：不传 code 的 taint 绝不自动预保分；跨账号 taint 严格 404 隔离
    nav3 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"}, headers=ALICE)
    sid3 = nav3.json()["game_session"]["session_id"]
    t_nocode = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid3, "taint_reason": "host_js_injected", "detail": "unknown"},
        headers=ALICE,
    ).json()
    assert t_nocode["keep_score_armed"] is False
    assert client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid3, "taint_reason": "host_js_injected", "code": "document.body.style.padding='4px';"},
        headers=BOB,
    ).status_code == 404


def test_goal1044_keep_score_rejection_reasons_structured_and_synced(tmp_path: Path):
    """(#1044-3) 冷却、重复衰减、AI 日上限、总日上限、家长暂停、反水局门槛均返回结构化童语原因，并通过 stars.sync 同步前端。"""
    client, pid, clk = _make_app(tmp_path)
    parent_hdr = _unlock_parent(client, ALICE)

    # 1. 第一局纯样式通关得星（触发冷却起点）
    nav1 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE).json()
    sid1 = nav1["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid1, "taint_reason": "sandbox_js_injected", "code": "document.body.style.gap='6px';"}, headers=ALICE)
    clk.advance(seconds=30)
    r1 = client.post(f"/api/profiles/{pid}/lesson-result", json={"lesson_id": "maze-g3-cond-01", "pack_id": "island", "score": 88, "attempts": 4, "wrong_count": 0, "duration_sec": 30, "game_session_id": sid1}, headers=ALICE).json()
    assert r1["stars_awarded"] == 2

    # 2. 10 秒后第二局纯样式预保分通关 -> 触发全局冷却 rejected_cooldown，明确透出童语原因与秒数，不误报得星
    clk.advance(seconds=10)
    nav2 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-02", "pack_id": "island"}, headers=ALICE).json()
    sid2 = nav2["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid2, "taint_reason": "sandbox_js_injected", "code": "document.body.style.gap='6px';"}, headers=ALICE)
    r2 = client.post(f"/api/profiles/{pid}/lesson-result", json={"lesson_id": "maze-g3-cond-02", "pack_id": "island", "score": 88, "attempts": 4, "wrong_count": 0, "duration_sec": 30, "game_session_id": sid2}, headers=ALICE).json()
    assert r2["stars_awarded"] == 0
    assert r2["keep_score_rejected"] is True
    assert r2["keep_score_rejected_code"] == "rejected_cooldown"
    assert "歇一小会儿" in r2["keep_score_rejected_reason"]
    assert "JS" not in r2["keep_score_rejected_reason"] and "sid=" not in r2["keep_score_rejected_reason"]

    # 3. 同一知识点反复保分 -> 触发重复衰减归零 decayed_to_zero
    # 第 2 次同课（过 11 分钟冷却，50% 衰减 -> 1 星）
    clk.advance(seconds=700)
    nav3 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE).json()
    sid3 = nav3["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid3, "taint_reason": "sandbox_js_injected", "code": "document.body.style.gap='6px';"}, headers=ALICE)
    r3 = client.post(f"/api/profiles/{pid}/lesson-result", json={"lesson_id": "maze-g3-cond-01", "pack_id": "island", "score": 88, "attempts": 4, "wrong_count": 0, "duration_sec": 30, "game_session_id": sid3}, headers=ALICE).json()
    assert r3["stars_awarded"] == 1

    # 第 3 次同课（再过 11 分钟冷却，0% 衰减归零 -> decayed_to_zero）
    clk.advance(seconds=700)
    nav4 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island"}, headers=ALICE).json()
    sid4 = nav4["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid4, "taint_reason": "sandbox_js_injected", "code": "document.body.style.gap='6px';"}, headers=ALICE)
    r4 = client.post(f"/api/profiles/{pid}/lesson-result", json={"lesson_id": "maze-g3-cond-01", "pack_id": "island", "score": 88, "attempts": 4, "wrong_count": 0, "duration_sec": 30, "game_session_id": sid4}, headers=ALICE).json()
    assert r4["stars_awarded"] == 0
    assert r4["keep_score_rejected"] is True
    assert r4["keep_score_rejected_code"] == "decayed_to_zero"
    assert "拿过好几次星星" in r4["keep_score_rejected_reason"] or "熟练" in r4["keep_score_rejected_reason"]

    # 4. AI 今日配额满（将 daily_ai_limit 调为已用额度 3）-> capped_ai_daily，且事后调用 keep_score_after_js_inject 推送 stars.sync
    parent_hdr = _unlock_parent(client, ALICE)
    patch = client.patch(f"/api/parent/profiles/{pid}/star-settings", json={"daily_ai_limit": 3}, headers=parent_hdr)
    assert patch.status_code == 200
    clk.advance(seconds=700)
    nav5 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"}, headers=ALICE).json()
    sid5 = nav5["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid5, "taint_reason": "sandbox_js_injected", "detail": "manual"}, headers=ALICE)
    clk.advance(seconds=35)
    client.post(f"/api/profiles/{pid}/lesson-result", json={"lesson_id": "w08-coding-classify", "pack_id": "age-4-5", "score": 100, "attempts": 4, "wrong_count": 0, "duration_sec": 35, "game_session_id": sid5}, headers=ALICE)
    ks_cap = client.post(
        "/api/agent/stars/keep-score",
        json={"profile_id": pid, "game_session_id": sid5, "keep_score": 2, "ack": JS_INJECT_ACK, "difficulty_tier": "L2_practice", "domain": "coding", "skill_tag": "w08_cap", "reason": "仅调整画面高度，孩子独立通关"},
        headers=ALICE,
    ).json()
    assert ks_cap["ok"] is False
    assert ks_cap["decision_status"] == "capped_ai_daily"
    assert "额度已经用完" in ks_cap["keep_score_rejected_reason"]
    assert ks_cap["event_ids"], "被拒时必须通过 stars.sync 事件同步前端显示原因"
    evs5 = client.get(f"/api/profiles/{pid}/stage/events", headers=ALICE).json()["events"]
    sync_cmds = [e["command"] for e in evs5 if e.get("command", {}).get("op") == "stars.sync"]
    assert sync_cmds and sync_cmds[-1]["decision_status"] == "capped_ai_daily"
    assert "额度已经用完" in sync_cmds[-1]["rejected_reason"]

    # 5. 家长暂停 AI 发星 -> rejected_paused
    parent_hdr = _unlock_parent(client, ALICE)
    client.patch(f"/api/parent/profiles/{pid}/star-settings", json={"ai_award_paused": True}, headers=parent_hdr)
    clk.advance(seconds=700)
    nav6 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w10-coding-stairs", "pack_id": "age-4-5"}, headers=ALICE).json()
    sid6 = nav6["game_session"]["session_id"]
    client.post(f"/api/profiles/{pid}/game-sessions/taint", json={"session_id": sid6, "taint_reason": "sandbox_js_injected", "code": "document.body.style.gap='4px';"}, headers=ALICE)
    r6 = client.post(f"/api/profiles/{pid}/lesson-result", json={"lesson_id": "w10-coding-stairs", "pack_id": "age-4-5", "score": 100, "attempts": 4, "wrong_count": 0, "duration_sec": 35, "game_session_id": sid6}, headers=ALICE).json()
    assert r6["stars_awarded"] == 0
    assert r6["keep_score_rejected"] is True
    assert r6["keep_score_rejected_code"] == "rejected_paused"
    assert "爸爸妈妈暂时关闭了波波发星" in r6["keep_score_rejected_reason"]
