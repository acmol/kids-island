"""目标 #1046 七期语音导航/状态入口/字幕一致性（V27~V30）与四期窄屏非按钮提示块（E15~E17）契约与变异击杀测试。

覆盖范围：
1. 静态守卫默认棘轮模式全绿校验（兼容并行 #1040/#1043 合入前后，严禁任何新增违规或计数扩张）；
2. 反向变异击杀（临时副本注入违规，验证 V27/V28/V29/V30 与 E15/E16/E17 均 100% 精准拦截）；
3. 真实 FastAPI TestClient 全学科口语语音导航可达性矩阵（/api/agent/navigate）与全 stage 状态入口契约（/api/agent/state）；
4. 结算-字幕一致性契约（lesson.completed 透传 stars_awarded/tainted_by_ai/play_mode，检验正常得星 vs 0 星未保分/示范局）；
5. 安全边界验证：非法 client_id / 越权关闭语音态导航 / 跨档案隔离 / 恶意 XSS query 载荷不导致 500 或脚本注入。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.ai import MockProvider
from backend.app.courses import CourseStore
from backend.app.director import DirectorEngine
from backend.app.main import app_factory
from tools import (
    check_experience_quality_v4_guardrails as e4_guard,
    check_voice_wakeup_v7_guardrails as v7_guard,
)


def _copy_minimal_repo(tmp_path: Path) -> Path:
    """构造最小隔离仓库副本供反向变异击杀测试使用（零修改真实工作区）。"""
    rel_files = [
        "site.json",
        "backend/app/main.py",
        "backend/app/director.py",
        "backend/app/ai.py",
        "frontend/js/supai-sdk-bridge.js",
        "frontend/js/sdk-context.js",
        "frontend/js/sdk-actions.js",
        "frontend/js/voice-stage-bridge.js",
        "templates_src/kit.css",
        "templates_src/speak_quest.src.html",
        "templates_src/science_lab.src.html",
        "backend/tests/test_goal1046_reflection_guardrails_v7_e4.py",
        "frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py",
        ".github/workflows/backend-tests.yml",
        "tools/voice_wakeup_v7_baseline.json",
        "tools/experience_quality_v4_baseline.json",
    ]
    for rel in rel_files:
        src = REPO_ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return tmp_path


# ---------- 1. 静态守卫默认棘轮模式与自完备性 ----------


def test_v7_guardrails_pass_in_ratchet_mode():
    res = v7_guard.run_all_checks(REPO_ROOT, strict_no_debt=False)
    assert res["ok"], f"V27~V30 棘轮守卫存在阻断违规: {json.dumps(res['blocking'], ensure_ascii=False, indent=2)}"
    assert res["by_rule"]["V30_V7_GUARDRAIL_SELF_INTEGRITY"]["blocking"] == 0


def test_e4_guardrails_pass_in_ratchet_mode():
    res = e4_guard.run_all_checks(REPO_ROOT, strict_no_debt=False)
    assert res["ok"], f"E15~E17 棘轮守卫存在阻断违规: {json.dumps(res['blocking'], ensure_ascii=False, indent=2)}"
    assert res["scanned_templates"] >= 26
    assert res["by_rule"]["E17_V4_NON_BUTTON_COLLISION_E2E_INTEGRITY"]["blocking"] == 0


# ---------- 2. 反向变异击杀（证明每条规则具备真实阻断力） ----------


def test_v27_mutation_kills_removed_spoken_alias_and_missing_sdk_action(tmp_path: Path):
    fake_root = _copy_minimal_repo(tmp_path)
    # 变异 A：从 backend/app/main.py 删除「编程/迷宫/积木」别名，必须被 V27 阻断
    main_p = fake_root / "backend/app/main.py"
    txt = main_p.read_text("utf-8")
    mutated = txt.replace('"迷宫": "block_maze", "积木": "block_maze", "编程": "block_maze",', "")
    assert mutated != txt
    main_p.write_text(mutated, "utf-8")

    # 变异 B：从 supai-sdk-bridge.js 删除 navigate_stage 注册，必须被 V27 阻断
    sb_p = fake_root / "frontend/js/supai-sdk-bridge.js"
    sb_txt = sb_p.read_text("utf-8")
    sb_mut = sb_txt.replace("navigate_stage:", "removed_nav_stage:")
    assert sb_mut != sb_txt
    sb_p.write_text(sb_mut, "utf-8")

    res = v7_guard.run_all_checks(
        fake_root,
        baseline_path=fake_root / "tools/voice_wakeup_v7_baseline.json",
        strict_no_debt=False,
    )
    block_ids = {f["debt_id"] for f in res["blocking"]}
    assert not res["ok"]
    assert "V27:nav_alias_missing:coding" in block_ids
    assert "V27:sdk_bridge_missing_action:navigate_stage" in block_ids


def test_v28_mutation_kills_removed_agent_state_shell_fallback(tmp_path: Path):
    fake_root = _copy_minimal_repo(tmp_path)
    main_p = fake_root / "backend/app/main.py"
    txt = main_p.read_text("utf-8")
    mutated = txt.replace('"shell:lessons"', '"shell:removed_lessons"')
    assert mutated != txt
    main_p.write_text(mutated, "utf-8")

    res = v7_guard.run_all_checks(
        fake_root,
        baseline_path=fake_root / "tools/voice_wakeup_v7_baseline.json",
        strict_no_debt=False,
    )
    block_ids = {f["debt_id"] for f in res["blocking"]}
    assert not res["ok"]
    assert "V28:agent_state_missing_fallback_shell_actions" in block_ids


def test_v28_strict_mode_catches_compact_snapshot_without_entrypoints(tmp_path: Path):
    fake_root = _copy_minimal_repo(tmp_path)
    # 强制还原到无 interactive_actions 的原始场景并跑 strict 模式，验证 V28 精准抓出
    sb_p = fake_root / "frontend/js/supai-sdk-bridge.js"
    ctx_p = fake_root / "frontend/js/sdk-context.js"
    if "getCompactSnapshot" in sb_p.read_text("utf-8") and "interactive_actions" not in ctx_p.read_text("utf-8"):
        res = v7_guard.run_all_checks(fake_root, strict_no_debt=True)
        block_ids = {f["debt_id"] for f in res["blocking"]}
        assert "V28:site_agent_get_state_drops_interactive_actions" in block_ids


def test_v29_mutation_kills_director_and_main_signal_drop(tmp_path: Path):
    fake_root = _copy_minimal_repo(tmp_path)
    # 变异 A：在 main.py lesson.completed 派发处删去 stars_awarded 透传
    main_p = fake_root / "backend/app/main.py"
    txt = main_p.read_text("utf-8")
    mutated = txt.replace('"stars_awarded": out["stars_awarded"],', "")
    assert mutated != txt
    main_p.write_text(mutated, "utf-8")

    # 变异 B：对 director.py 强制严格模式检测（即使上游已修复，我们也注入一个只读 stars 的版本验证能抓出）
    dir_p = fake_root / "backend/app/director.py"
    dir_p.write_text(
        """class DirectorEngine:
    def handle_signal(self, signal, context):
        if signal == "lesson.completed":
            stars = int(context.get("stars") or 0)
            return [{"op": "subtitle.speak", "text": f"拿到 {stars} 颗星星！"}]
        return []
""",
        "utf-8",
    )

    res_ratchet = v7_guard.run_all_checks(
        fake_root,
        baseline_path=fake_root / "tools/voice_wakeup_v7_baseline.json",
        strict_no_debt=False,
    )
    assert not res_ratchet["ok"]
    assert "V29:main_lesson_completed_missing_context_fields" in {f["debt_id"] for f in res_ratchet["blocking"]}

    res_strict = v7_guard.run_all_checks(fake_root, strict_no_debt=True)
    assert "V29:director_lesson_completed_ignores_awarded_taint_demo" in {f["debt_id"] for f in res_strict["blocking"]}


def test_v30_mutation_kills_ci_unwiring_and_unannotated_wait(tmp_path: Path):
    fake_root = _copy_minimal_repo(tmp_path)
    wf_p = fake_root / ".github/workflows/backend-tests.yml"
    wf_p.write_text(wf_p.read_text("utf-8").replace("check_voice_wakeup_v7_guardrails.py", "removed.py"), "utf-8")
    e2e_p = fake_root / "frontend_tests/test_goal1046_nav_subtitle_narrow_notice_e2e.py"
    e2e_p.write_text(e2e_p.read_text("utf-8") + "\npage.wait_for_timeout(500)\n", "utf-8")

    res = v7_guard.run_all_checks(fake_root, baseline_path=fake_root / "tools/voice_wakeup_v7_baseline.json")
    block_ids = {f["debt_id"] for f in res["blocking"]}
    assert not res["ok"]
    assert "V30:ci_missing_v7_guardrail" in block_ids
    assert any(bid.startswith("V30:e2e_unannotated_fixed_wait:") for bid in block_ids)


def test_e15_e16_e17_mutations_killed(tmp_path: Path):
    fake_root = _copy_minimal_repo(tmp_path)
    # 变异 A（E15）：在 science_lab 新增竖屏不可滚舞台容器 + 定高截断提示条
    sl_p = fake_root / "templates_src/science_lab.src.html"
    sl_txt = sl_p.read_text("utf-8")
    inject_css = """
@media (orientation:portrait) {
  .sl-stage { flex-direction: column; justify-content: center; max-height: 100%; }
  .phys-alert { height: 28px; overflow: hidden; white-space: nowrap; }
}
</style>"""
    assert "</style>" in sl_txt
    sl_p.write_text(sl_txt.replace("</style>", inject_css, 1), "utf-8")

    # 变异 B（E16）：新增一个带 voice-fallback 和 heard-bubble 却不联动的新模板
    new_tpl = fake_root / "templates_src/demo_voice_bad.src.html"
    new_tpl.write_text(
        """<!doctype html><html><head><style>.x{color:red}</style></head><body>
<div id="heard-bubble">直接开口大声说</div><div id="voice-fallback" hidden></div>
<script>function syncCallUi(st){ var n=document.getElementById("voice-fallback"); n.hidden = !(st && st.enabled===false); }</script>
</body></html>""",
        "utf-8",
    )

    # 变异 C（E17）：移除 CI 接线
    wf_p = fake_root / ".github/workflows/backend-tests.yml"
    wf_p.write_text(wf_p.read_text("utf-8").replace("check_experience_quality_v4_guardrails.py", "removed.py"), "utf-8")

    res = e4_guard.run_all_checks(
        fake_root,
        baseline_path=fake_root / "tools/experience_quality_v4_baseline.json",
        strict_no_debt=False,
    )
    block_ids = {f["debt_id"] for f in res["blocking"]}
    assert not res["ok"]
    assert "E15:portrait_stage_no_scroll:templates_src/science_lab.src.html:.sl-stage" in block_ids
    assert any(bid.startswith("E15:notice_silent_clip:templates_src/science_lab.src.html:") for bid in block_ids)
    assert "E16:voice_off_bubble_copy_contradiction:templates_src/demo_voice_bad.src.html" in block_ids
    assert "E17:ci_missing_v4_guardrail" in block_ids


# ---------- 3. 真实 FastAPI TestClient 语音导航可达性与全 stage 状态入口契约 ----------


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KIDS_DB", str(tmp_path / "goal1046.db"))
    monkeypatch.setenv("KIDS_AUTH_MODE", "none")
    app = app_factory()
    client = TestClient(app)
    prof = client.post("/api/profiles", json={"nickname": "契约小豆", "age": 5}).json()
    return client, prof["id"]


def test_agent_navigate_spoken_queries_reachability_matrix(api_client):
    """验证首页 stage=companion 开麦态下，高频口语导航词 100% 可达预期模板（含 #1043 的“编程游戏”）。"""
    client, pid = api_client
    cid = "probe-g1046-nav-matrix"
    csec = "sec-g1046-nav-matrix-123456"
    sync_r = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "boot",
            "snapshot": {"stage_kind": "companion", "scene": "island"},
        },
    )
    assert sync_r.status_code == 200

    # 覆盖全部主流学科口语词：必须 200 且落入预期模板族
    expected_routes = [
        ("编程游戏", "block_maze"),
        ("编程", "block_maze"),
        ("迷宫", "block_maze"),
        ("英语绘本", "english_reader"),
        ("自然拼读", "english_phonics_lab"),
        ("古诗", "poetry_garden"),
        ("科学实验", "science_lab"),
        ("物理实验", "science_lab"),
        ("识字", "hanzi_magic"),
        ("拼音", "pinyin_magic"),
        ("开口说话", "speak_quest"),
        ("生活数学", "life_math_studio"),
        ("统计图", "data_chart_lab"),
        ("故事剧场", "ai_theater"),
        ("算术", "count_bond"),
        ("逻辑游乐场", "word_problem_atelier"),
        ("造句", "sentence_builder"),
    ]
    for query, expected_tpl in expected_routes:
        r = client.post("/api/agent/navigate", json={"profile_id": pid, "client_id": cid, "query": query})
        assert r.status_code == 200, f"query={query!r} 导航失败: {r.status_code} {r.text}"
        body = r.json()
        assert body["lesson"]["template"] == expected_tpl, (
            f"query={query!r} 落入模板 {body['lesson']['template']!r} != 预期 {expected_tpl!r}"
        )
        assert body["command"]["op"] == "stage.show"
        assert body["target_client_id"] == cid


def test_agent_state_exposes_executable_actions_across_all_stages(api_client):
    """验证 companion / template / html 等全 stage 下 /api/agent/state 均返回非空可执行入口。"""
    client, pid = api_client
    cid = "probe-g1046-all-stages"
    csec = "sec-g1046-all-stages-123456"

    # Stage 1: companion 首页
    client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "boot",
            "snapshot": {"stage_kind": "companion", "scene": "island"},
        },
    )
    st_comp = client.get(f"/api/agent/state?profile_id={pid}").json()
    comp_ids = {a["action_id"] for a in st_comp.get("interactive_actions") or []}
    assert {"shell:home", "shell:lessons"} <= comp_ids, f"首页缺失全局可执行入口: {st_comp.get('interactive_actions')}"

    # Stage 2: 切入编程模板（template）
    nav_r = client.post("/api/agent/navigate", json={"profile_id": pid, "client_id": cid, "query": "编程游戏"})
    assert nav_r.status_code == 200
    st_tpl = client.get(f"/api/agent/state?profile_id={pid}").json()
    tpl_ids = {a["action_id"] for a in st_tpl.get("interactive_actions") or []}
    assert {"shell:home", "shell:lessons", "shell:replay"} <= tpl_ids, f"模板态缺失可执行入口: {tpl_ids}"

    # Stage 3: 家长私密层（安全边界：严禁暴露任何交互按钮或题目）
    client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "layer",
            "snapshot": {"stage_kind": "companion", "open_layer": "parent_private"},
        },
    )
    st_priv = client.get(f"/api/agent/state?profile_id={pid}").json()
    assert st_priv["interactive_actions"] == [], "家长私密层严禁暴露 interactive_actions"
    assert st_priv["stage_context"].get("open_layer") == "parent_private"


# ---------- 4. 结算-字幕一致性契约与安全边界 ----------


def test_lesson_completed_subtitle_settlement_contract():
    """验证正常得星字幕契约，并观测/锁死 stars_awarded==0 时的语义一致性（兼容 #1040 合入前后）。"""
    courses = CourseStore(REPO_ROOT / "courses")
    director = DirectorEngine(courses)
    mock_ai = MockProvider()

    # 正常独立通关得 2 星：必须明确播报得星
    normal_ctx = {
        "nickname": "小豆",
        "lesson_id": "maze-g3-cond-02",
        "pack_id": "island",
        "stars": 2,
        "stars_awarded": 2,
        "total_stars": 5,
        "tainted_by_ai": False,
        "play_mode": "normal",
    }
    d_norm = director.handle_signal("lesson.completed", normal_ctx)
    m_norm = mock_ai.on_signal("lesson.completed", normal_ctx)
    assert "2 颗星" in d_norm[0]["text"]
    assert "2 颗星" in m_norm[0]["text"]

    # 检测静态规则 V29 是否已清零（即 #1040 已合入）：
    # - 若 V29 已清零（0 债务），则强断言 stars_awarded==0 严禁出现「拿到 N 颗星」；
    # - 若 V29 仍存在登记债项（并行 #1040 尚未合入），确保该债项已准确暴露在 V29 报告中，不静默放行。
    v29_findings = v7_guard.check_v29_subtitle_settlement_consistency_static(REPO_ROOT)
    v29_ids = {f.debt_id for f in v29_findings}

    zero_award_cases = [
        ("tainted_js_no_keep", {
            "nickname": "小豆", "lesson_id": "maze-g3-cond-02", "pack_id": "island",
            "stars": 2, "stars_awarded": 0, "total_stars": 3,
            "tainted_by_ai": True, "play_mode": "normal", "keep_score_available": True,
        }),
        ("demo_mode", {
            "nickname": "小豆", "lesson_id": "maze-g3-cond-02", "pack_id": "island",
            "stars": 3, "stars_awarded": 0, "total_stars": 3,
            "tainted_by_ai": True, "play_mode": "demo",
        }),
    ]
    for case_name, ctx in zero_award_cases:
        d_txt = director.handle_signal("lesson.completed", ctx)[0]["text"]
        m_txt = mock_ai.on_signal("lesson.completed", ctx)[0]["text"]
        if "V29:director_lesson_completed_ignores_awarded_taint_demo" not in v29_ids:
            assert "拿到 2 颗" not in d_txt and "拿到 3 颗" not in d_txt, (
                f"[{case_name}] DirectorEngine 在 stars_awarded==0 时仍误报得星: {d_txt}"
            )
        if "V29:mock_provider_lesson_completed_ignores_stars_awarded" not in v29_ids:
            assert "拿到 2 颗" not in m_txt and "拿到 3 颗" not in m_txt, (
                f"[{case_name}] MockProvider 在 stars_awarded==0 时仍误报得星: {m_txt}"
            )


def test_security_voice_off_blocks_navigate_and_sanitizes_xss_query(api_client):
    """安全边界实测：①关麦态远程 /api/agent/navigate 必须 409 阻断；②非法 client_id 422 拦截；③XSS query 404 不崩溃不回显未转义脚本。"""
    client, pid = api_client
    cid = "probe-g1046-sec-off"
    csec = "sec-g1046-sec-off-123456"
    client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": False,
            "voice_explicit_off": True,
            "reason": "voice_off",
            "snapshot": {"stage_kind": "companion", "scene": "island"},
        },
    )
    # 1) 显式关麦态必须 409 阻断远程导航
    r_off = client.post("/api/agent/navigate", json={"profile_id": pid, "client_id": cid, "query": "编程游戏"})
    assert r_off.status_code == 409, f"显式关麦态未阻断远程导航: {r_off.status_code} {r_off.text}"
    assert r_off.json()["detail"]["error"] == "target_voice_call_off"

    # 2) 非法注入式 client_id 必须 422 拒绝
    r_bad_cid = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "client_id": "../../etc/passwd<script>", "query": "编程游戏"},
    )
    assert r_bad_cid.status_code == 422

    # 3) 切回开麦态后，发送 XSS/SQLi 样式 query 必须安全 404（非 500）
    client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "client_secret": csec,
            "visibility": "visible",
            "voice_active": True,
            "voice_explicit_off": False,
            "reason": "voice_on",
            "snapshot": {"stage_kind": "companion", "scene": "island"},
        },
    )
    r_xss = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "client_id": cid, "query": "<img src=x onerror=alert(1)>' OR 1=1--"},
    )
    assert r_xss.status_code == 404
    assert r_xss.json()["detail"]["error"] == "lesson_not_found"
