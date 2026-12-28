"""目标 #988 后端回归测试与全站模板/课程防复发 CI 护栏：

覆盖要点：
1. 案例一（w08-coding-classify）与案例二（w09-coding-loop）在触发 frontend_eval（sandbox_js_injected）或
   host_js_injected 后正常通关，仍稳定返回 3 项 next_choices（① 原游戏升级版 + ②③ 两个不同游戏），
   同时严格维持 #714 防刷星安全阀（stars_awarded=0、decision_status=default_zero_js_injected）。
2. 跨关会话隔离：w08-coding-classify 被标污后经 /api/agent/navigate 切入 w09-coding-loop，
   stage.show 携带新 session_id；即使旧客户端误传已 superseded 的上一关 session_id，
   后端也自动切回新关干净会话，绝不跨关串污吞星或吞掉推荐三关；同关内污点防作弊仍 100% 生效。
3. 语音助手可见性：GET /api/agent/state（get_stage_state）与 lesson.completed 事件暴露 post_clear_choices
   （3 个推荐槽位含 slot 1/2/3、lesson_id、title、kind 等），切关或用户手动收起面板后自动清空。
4. HTML 沙箱小游戏（POST /api/profiles/{pid}/game-sessions/finish）通关同样返回 next_choices 并同步至 get_stage_state。
5. #982 已玩/未玩三态防重（unplayed < played_not_passed < passed）与 #971 家长学习方向偏好（重点多推/屏蔽不泄露）联动生效。
6. 全站 25 个游戏模板通关钩子静态护栏 + 全课程目录 build_post_clear_choices 全量覆盖护栏 + 防回退源码静态护栏。
7. 安全边界：跨 owner 越权拒绝、play_mode=demo 仍不弹出推荐、家长屏蔽类别绝不泄露至推荐与 get_stage_state。
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app import daily_quest  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.courses import CourseStore  # noqa: E402
from backend.app.main import create_app  # noqa: E402

OWNER_A = "owner_goal988_a"
OWNER_B = "owner_goal988_b"
HDR_A = {"X-Supai-User": OWNER_A}
HDR_B = {"X-Supai-User": OWNER_B}


def _mk_app(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "kids988.db"
    settings = Settings(
        db_path=db_path,
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal988-test-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    app = create_app(settings, clock=lambda: datetime(2026, 12, 28, 23, 25, 0))
    return TestClient(app)


def _mk_profile(client: TestClient, headers: dict[str, str], name: str = "小探险家") -> int:
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_w08_and_w09_js_injected_still_return_3_choices_while_preserving_zero_stars(tmp_path: Path):
    """复现并验证案例一 w08-coding-classify 与案例二 w09-coding-loop：含 frontend_eval / host_js_injected 仍出 3 选 1 且守住 0 星安全阀。"""
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    # 1. w08-coding-classify + frontend_eval (sandbox_js_injected)
    nav1 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=HDR_A,
    )
    assert nav1.status_code == 200, nav1.text
    sid1 = nav1.json()["game_session"]["session_id"]

    ev = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "window.__g988_taint = 1; return 1;", "wait_ms": 0},
        headers=HDR_A,
    )
    assert ev.status_code == 200, ev.text
    assert ev.json()["game_session"]["tainted_by_ai"] is True

    res1 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w08-coding-classify",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 6,
            "wrong_count": 0,
            "duration_sec": 38,
            "game_session_id": sid1,
            "tainted_by_ai": True,
            "taint_reason": "sandbox_js_injected",
        },
        headers=HDR_A,
    )
    assert res1.status_code == 200, res1.text
    d1 = res1.json()
    # 安全阀完好：JS 注入局默认 0 颗星
    assert d1["tainted_by_ai"] is True
    assert d1["stars_awarded"] == 0
    assert d1["decision_status"] == "default_zero_js_injected"
    # 核心修复：依然必须返回完整 3 选 1 推荐
    nc1 = d1.get("next_choices")
    assert nc1 is not None and len(nc1["items"]) == 3, d1
    assert nc1["items"][0]["kind"] == "next_level"
    assert nc1["items"][0]["lesson_id"] == "w12-coding-eco"
    assert nc1["items"][0]["template"] == "classify_lab"
    assert nc1["items"][1]["kind"] == "recommend" and nc1["items"][2]["kind"] == "recommend"
    assert nc1["items"][1]["template"] != "classify_lab"
    assert nc1["items"][2]["template"] != "classify_lab"
    assert nc1["items"][1]["template"] != nc1["items"][2]["template"]
    assert len({it["lesson_id"] for it in nc1["items"]}) == 3

    # 2. w09-coding-loop + host_js_injected (supai:agent-js-injected)
    nav2 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w09-coding-loop", "pack_id": "age-4-5"},
        headers=HDR_A,
    )
    assert nav2.status_code == 200, nav2.text
    sid2 = nav2.json()["game_session"]["session_id"]
    taint2 = client.post(
        f"/api/profiles/{pid}/game-sessions/taint",
        json={"session_id": sid2, "taint_reason": "host_js_injected", "detail": "site_agent_inject_js"},
        headers=HDR_A,
    )
    assert taint2.status_code == 200, taint2.text

    res2 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w09-coding-loop",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 2,
            "wrong_count": 0,
            "duration_sec": 30,
            "game_session_id": sid2,
            "tainted_by_ai": True,
            "taint_reason": "host_js_injected",
        },
        headers=HDR_A,
    )
    assert res2.status_code == 200, res2.text
    d2 = res2.json()
    assert d2["tainted_by_ai"] is True
    assert d2["stars_awarded"] == 0
    assert d2["decision_status"] == "default_zero_js_injected"
    nc2 = d2.get("next_choices")
    assert nc2 is not None and len(nc2["items"]) == 3, d2
    assert nc2["items"][0]["kind"] == "next_level"
    assert nc2["items"][0]["lesson_id"] == "w10-coding-stairs"
    assert nc2["items"][0]["template"] == "block_maze"
    assert nc2["items"][1]["template"] != "block_maze" and nc2["items"][2]["template"] != "block_maze"
    assert nc2["items"][1]["template"] != nc2["items"][2]["template"]


def test_cross_lesson_taint_isolation_on_agent_navigate(tmp_path: Path):
    """复现 23:24 跨关串污场景：w08 被标污后经 /api/agent/navigate 切入 w09，新关干净计星且返回 3 选 1。"""
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    nav_w08 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=HDR_A,
    ).json()
    sid_w08 = nav_w08["game_session"]["session_id"]
    client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "window.__g988_taint = 1; return 1;", "wait_ms": 0},
        headers=HDR_A,
    )

    # 助手切入 w09-coding-loop：后端必须产生干净新 session 且注入 stage.show.session_id
    nav_w09 = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "lesson_id": "w09-coding-loop", "pack_id": "age-4-5"},
        headers=HDR_A,
    )
    assert nav_w09.status_code == 200, nav_w09.text
    nav_w09_d = nav_w09.json()
    sid_w09 = nav_w09_d["game_session"]["session_id"]
    assert sid_w09 != sid_w08
    assert nav_w09_d["game_session"]["tainted_by_ai"] is False

    # 即使旧客户端误传已 superseded 的 w08 session_id 与 tainted_by_ai=True，后端应识别并切回 w09 干净会话
    res_w09 = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w09-coding-loop",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 2,
            "wrong_count": 0,
            "duration_sec": 32,
            "game_session_id": sid_w08,
            "tainted_by_ai": True,
            "taint_reason": "sandbox_js_injected",
        },
        headers=HDR_A,
    )
    assert res_w09.status_code == 200, res_w09.text
    d = res_w09.json()
    assert d["tainted_by_ai"] is False, f"旧关 superseded 会话不应串污新关 w09: {d}"
    assert d["stars_awarded"] == 3, d
    assert d.get("next_choices") and len(d["next_choices"]["items"]) == 3


def test_get_stage_state_and_agent_events_expose_post_clear_choices_and_clear_on_nav_or_dismiss(tmp_path: Path):
    """通关后 GET /api/agent/state 与 lesson.completed 事件同步暴露 3 个推荐槽位，切关或收起后清空。"""
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=HDR_A,
    ).json()
    res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w08-coding-classify",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 6,
            "wrong_count": 0,
            "duration_sec": 30,
            "game_session_id": nav["game_session"]["session_id"],
        },
        headers=HDR_A,
    )
    assert res.status_code == 200, res.text

    # 1. GET /api/agent/state 立即包含 post_clear_choices 3 个槽位
    st = client.get("/api/agent/state", params={"profile_id": pid}, headers=HDR_A)
    assert st.status_code == 200, st.text
    pcc = st.json().get("post_clear_choices")
    assert pcc is not None, st.json()
    assert pcc["current_lesson_id"] == "w08-coding-classify"
    assert len(pcc["items"]) == 3
    assert [it["slot"] for it in pcc["items"]] == [1, 2, 3]
    assert pcc["items"][0]["kind"] == "next_level"
    assert pcc["items"][0]["lesson_id"] == "w12-coding-eco"

    # 2. Agent 事件队列中的 lesson.completed 包含推荐 3 关摘要与结构化槽位
    evs = client.get(f"/api/profiles/{pid}/agent/events", params={"after": 0}, headers=HDR_A)
    assert evs.status_code == 200, evs.text
    comp_evs = [e for e in evs.json().get("events", []) if e.get("kind") == "lesson.completed"]
    assert comp_evs, evs.json()
    last_ev = comp_evs[-1]
    assert "推荐3关" in last_ev["summary"]
    assert last_ev["payload"]["post_clear_choices"]["items"][0]["lesson_id"] == "w12-coding-eco"

    # 3. 手动收起面板静默同步（post_clear_dismissed）后清空 post_clear_choices
    sync = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={"client_id": "cli-test-988", "reason": "post_clear_dismissed", "snapshot": {"stage_kind": "template"}},
        headers=HDR_A,
    )
    assert sync.status_code == 200, sync.text
    st_dismissed = client.get("/api/agent/state", params={"profile_id": pid}, headers=HDR_A).json()
    assert st_dismissed["post_clear_choices"] is None

    # 4. 再次通关后切关，也自动清空 post_clear_choices
    client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "w09-coding-loop", "pack_id": "age-4-5", "score": 100, "attempts": 2, "wrong_count": 0},
        headers=HDR_A,
    )
    assert client.get("/api/agent/state", params={"profile_id": pid}, headers=HDR_A).json()["post_clear_choices"] is not None
    client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w10-coding-stairs", "pack_id": "age-4-5"}, headers=HDR_A)
    assert client.get("/api/agent/state", params={"profile_id": pid}, headers=HDR_A).json()["post_clear_choices"] is None


def test_html_sandbox_game_sessions_finish_emits_next_choices_and_syncs_state(tmp_path: Path):
    """HTML 沙箱小游戏经 game-sessions/finish 正常通关后同样返回 3 选 1 推荐并写入 get_stage_state。"""
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    r_start = client.post(
        f"/api/profiles/{pid}/game-sessions/start",
        json={"source_type": "ai_custom_game", "lesson_id": "ai-dino-count", "title": "恐龙数数", "domain": "math", "template": "html"},
        headers=HDR_A,
    )
    assert r_start.status_code == 200, r_start.text
    sid = r_start.json()["session_id"]

    r_fin = client.post(
        f"/api/profiles/{pid}/game-sessions/finish",
        json={
            "session_id": sid,
            "game_name": "恐龙数数",
            "lesson_id": "ai-dino-count",
            "domain": "math",
            "cleared": True,
            "score": 100,
            "valid_questions": 5,
            "correct_count": 5,
            "wrong_count": 0,
            "host_duration_sec": 24,
        },
        headers=HDR_A,
    )
    assert r_fin.status_code == 200, r_fin.text
    fin_d = r_fin.json()
    assert fin_d.get("next_choices") and len(fin_d["next_choices"]["items"]) == 3
    st = client.get("/api/agent/state", params={"profile_id": pid}, headers=HDR_A).json()
    assert st["post_clear_choices"] and len(st["post_clear_choices"]["items"]) == 3


def test_post_clear_choices_honors_goal982_unplayed_filter_and_goal971_parent_prefs(tmp_path: Path):
    """推荐 3 关遵守 #982 未玩优先过滤与 #971 家长学习方向偏好（屏蔽类别绝不泄露）。"""
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    # 先拉取默认通关推荐，把第 2 项标为「仅进入游玩但未通关（played_not_passed）」、第 3 项标为「已通关（passed）」
    r_init = client.get(
        f"/api/profiles/{pid}/next-choices",
        params={"lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=HDR_A,
    ).json()
    rec1 = r_init["items"][1]
    rec2 = r_init["items"][2]

    # 把 rec2 通关（passed），把 rec1 仅开局（played_not_passed）
    client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": rec2["lesson_id"], "pack_id": rec2["pack_id"], "score": 100, "attempts": 3, "wrong_count": 0},
        headers=HDR_A,
    )
    client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": rec1["lesson_id"], "pack_id": rec1["pack_id"]},
        headers=HDR_A,
    )

    r_after = client.get(
        f"/api/profiles/{pid}/next-choices",
        params={"lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=HDR_A,
    ).json()
    # 已通关的 rec2 不应继续占据推荐槽（仍有大量 unplayed 课）
    rec_after_ids = [it["lesson_id"] for it in r_after["items"][1:]]
    assert rec2["lesson_id"] not in rec_after_ids, f"仍有大量未玩课时不应再推已通关课 {rec2['lesson_id']}: {r_after}"
    for it in r_after["items"][1:]:
        assert it["play_status"] in ("unplayed", "played_not_passed")

    # 设置家长偏好：屏蔽 science，重点多推 math
    chal = client.post("/api/parent/challenge", headers=HDR_A).json()
    a_val, b_val = [int(x.strip()) for x in chal["question"].split("=")[0].split("×")]
    tok = client.post(
        "/api/parent/unlock",
        json={"challenge": chal["challenge"], "answer": a_val * b_val},
        headers=HDR_A,
    ).json()["parent_token"]
    pr = client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={"modes": {"science": "blocked", "math": "prioritized"}},
        headers={**HDR_A, "X-Parent-Token": tok},
    )
    assert pr.status_code == 200, pr.text

    r_pref = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "w08-coding-classify", "pack_id": "age-4-5", "score": 100, "attempts": 6, "wrong_count": 0},
        headers=HDR_A,
    ).json()
    assert all(it["category"] != "science" for it in r_pref["next_choices"]["items"])
    st = client.get("/api/agent/state", params={"profile_id": pid}, headers=HDR_A).json()
    assert all(it["domain"] != "science" for it in st["post_clear_choices"]["items"])


def test_ci_guardrail_all_templates_finish_hooks_and_all_lessons_yield_3_choices(tmp_path: Path):
    """全站防复发 CI 护栏：
    1) 扫描全部 25 个游戏模板，确保每个模板均有有效通关结算出口且不会把通关分覆盖到 <40；
    2) 遍历全站所有非 sample 课程包内的全部课程（及虚拟识字大纲），断言每课均生成 3 个不重复推荐项；
    3) 源码静态守卫：防止未来 PR 误删 renderPostClearChoices、误把 js_injected 重新绑回 next_choices 或遗漏 stage.show 会话重置。
    """
    # 1. 全站模板通关出口护栏
    src_templates = sorted((REPO_ROOT / "templates_src").glob("*.src.html"))
    assert len(src_templates) >= 23, f"templates_src 模板数异常: {len(src_templates)}"
    for p in src_templates:
        text = p.read_text("utf-8")
        assert re.search(r"run\.finish\s*\(", text), f"模板 {p.name} 缺少 run.finish(...) 通关结算出口"
        for m in re.finditer(r"run\.finish\s*\(([^)]*)\)", text, re.S):
            score_m = re.search(r"\bscore\s*:\s*(\d+)", m.group(1))
            if score_m:
                assert int(score_m.group(1)) >= 40, f"模板 {p.name} 覆盖了低于 40 的通关分数"

    for extra_tpl in ("sample_tap.html", "stage_count.html"):
        text = (REPO_ROOT / "templates" / extra_tpl).read_text("utf-8")
        assert "lesson.result" in text, f"模板 {extra_tpl} 缺少 lesson.result 通关出口"

    # 2. 全站非 sample 课程包全量 build_post_clear_choices 验证
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)
    app = client.app
    cs: CourseStore = app.state.courses
    from backend.app import db as kids_db

    with kids_db.connect(app.state.settings.db_path) as conn:
        prof = conn.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
        checked = 0
        for lp in cs.packs():
            if lp.pack.pack_id == "sample":
                continue
            for w in lp.pack.weeks:
                for les in w.lessons:
                    res = daily_quest.build_post_clear_choices(
                        conn,
                        prof,
                        cs,
                        lesson_id=les.id,
                        today="2026-12-28",
                        now="2026-12-28T23:25:00",
                        pack_id=lp.pack.pack_id,
                        domain=les.domain,
                        template=les.template or les.kind,
                    )
                    items = res["items"]
                    assert len(items) == 3, f"{lp.pack.pack_id}/{les.id} 返回项不足 3: {items}"
                    lids = [it["lesson_id"] for it in items]
                    assert len(set(lids)) == 3 and les.id not in lids, f"{les.id} 存在重复或自身: {lids}"
                    assert items[0]["kind"] == "next_level"
                    assert items[1]["kind"] == "recommend" and items[2]["kind"] == "recommend"
                    assert items[1]["template"] != items[2]["template"], f"{les.id} 后两推荐玩法重复: {items}"
                    checked += 1
        assert checked >= 150, f"全站受检课程数异常偏低: {checked}"

    # 3. 防回退静态护栏
    main_py = (REPO_ROOT / "backend/app/main.py").read_text("utf-8")
    assert "not js_injected" not in main_py, "严禁重新将 not js_injected 绑回 next_choices 门禁"
    assert "build_post_clear_choices(" in main_py
    assert '"post_clear_choices": bridge_st["post_clear_choices"]' in main_py

    app_js = (REPO_ROOT / "frontend/app.js").read_text("utf-8")
    lesson_result_js = (REPO_ROOT / "frontend/js/lesson-result.js").read_text("utf-8")
    assert "./js/lesson-result.js" in app_js, "frontend/app.js 必须挂载懒加载 lesson-result.js"
    assert "renderPostClearChoices(" in lesson_result_js, "frontend/js/lesson-result.js 必须保留 renderPostClearChoices 调用"
    assert "showPostClearPanel(" in lesson_result_js
    assert "else if (!metaOverride)" in app_js, "stage.show 必须对 SSE 切入的新 template 会话重置 gameSession"
    assert "renderDailyQuestPanel" in app_js, "frontend/app.js 必须保留首页每日三关推荐 renderDailyQuestPanel"
    assert 'st.stage.scene === "sleepy"' in app_js, "restoreStageState 必须拦截冷启动残留 sleepy 覆写首页推荐"
    stage_js = (REPO_ROOT / "frontend/js/stage.js").read_text("utf-8")
    assert "this.options.renderDailyQuest(" in stage_js, "stage.js 伴读首页必须保留 renderDailyQuest 挂载出口"


def test_homepage_daily_quest_recovers_empty_slots_after_unblocking_categories(tmp_path: Path):
    """首页每日 3 关推荐兜底：即使库中当日 slots_json 曾落空（如短暂全屏蔽后恢复开放），也自动重建 3 关推荐。"""
    client = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)
    q0 = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A)
    assert q0.status_code == 200 and len(q0.json()["slots"]) == 3

    # 模拟库中当日 slots_json 被落空为 []
    from backend.app import db as kids_db

    with kids_db.connect(client.app.state.settings.db_path) as conn:
        conn.execute("UPDATE daily_quests SET slots_json='[]' WHERE profile_id=?", (pid,))
        conn.commit()

    q_rec = client.get(f"/api/profiles/{pid}/daily-quest", headers=HDR_A)
    assert q_rec.status_code == 200, q_rec.text
    slots = q_rec.json()["slots"]
    assert len(slots) == 3, f"空 slots_json 应自动重建 3 关推荐: {q_rec.json()}"
    assert len({s["lesson_id"] for s in slots}) == 3


def test_security_cross_owner_isolation_and_demo_mode_never_emits_choices(tmp_path: Path):
    """安全验证：跨 owner 越权访问拒绝，play_mode=demo 仍严禁弹出通关推荐。"""
    client = _mk_app(tmp_path)
    pid_a = _mk_profile(client, HDR_A)

    # 先让 A 通关并写入 post_clear_choices
    client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={"lesson_id": "w08-coding-classify", "pack_id": "age-4-5", "score": 100, "attempts": 6, "wrong_count": 0},
        headers=HDR_A,
    )
    # B 越权查 A 的 /api/agent/state 与 /next-choices 必须被拒
    r_ag = client.get("/api/agent/state", params={"profile_id": pid_a}, headers=HDR_B)
    assert r_ag.status_code in (403, 404), r_ag.text
    r_nc = client.get(f"/api/profiles/{pid_a}/next-choices", params={"lesson_id": "w08-coding-classify"}, headers=HDR_B)
    assert r_nc.status_code in (403, 404), r_nc.text

    # AI 示范模式（play_mode=demo）绝不触发通关推荐
    r_demo = client.post(
        f"/api/profiles/{pid_a}/lesson-result",
        json={"lesson_id": "w09-coding-loop", "pack_id": "age-4-5", "score": 100, "attempts": 2, "wrong_count": 0, "play_mode": "demo"},
        headers=HDR_A,
    )
    assert r_demo.status_code == 200
    assert "next_choices" not in r_demo.json()
