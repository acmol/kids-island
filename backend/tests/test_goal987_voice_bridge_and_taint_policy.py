"""目标 #987 后端与协议回归测试：
1. eval_safety 只读/写操作严格保守静态判定与 readonly=True 绕过拦截（安全验证）；
2. POST /api/agent/frontend/eval 与 /api/profiles/{pid}/frontend/eval：只读探查零污染 vs 写操作安全阀与温和文案 vs 运行期 dom_mutated 二次兜底；
3. POST /api/agent/stage/interact（click_stage_action）：同步等待直返 ack、零污染（tainted_by_ai=False）、入参校验 422 与跨 owner 越权 404 安全隔离；
4. GET /api/agent/state：天然返回 interactive_actions + stage_context + voice_interaction_ready，且家长私密层严格脱敏；
5. FrontendBridgeHub 活跃端仲裁：150s 前已关闭旧通话标签页不再劫持最新活跃标签页；
6. 跨局 taint 防残留：旧关污染 game_session_id 绝不误伤新关（w10-coding-stairs）正常计星；
7. site.json / tonglu.py / build_site_zip / verify_site_release 三层分工契约与发布包防丢权守卫。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from backend.app.agent_bridge import FrontendBridgeHub
from backend.app.eval_safety import classify_eval_code
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
OWNER_A = {"x-supai-user-id": "owner-987-a"}
OWNER_B = {"x-supai-user-id": "owner-987-b"}
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:goal987test"


def _mk_profile(client, headers, name="小语宝"):
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_eval_safety_classifier_readonly_vs_mutation_and_bypass_guard():
    """核心安全验证：纯只读 DOM 探查判定为 readonly=True；任意写操作/点击/赋值/绕过均被识别并在 readonly=True 时抛 ValueError 拦截。"""
    readonly_samples = [
        "return {t: document.title, count: document.querySelectorAll('button').length};",
        "const btns = [...document.querySelectorAll('button')].map(b => ({id: b.dataset.testid, text: b.textContent.trim(), disabled: !!b.disabled})); return btns;",
        "const st = window.TheaterStage ? window.TheaterStage.getState() : null; return { world: st && st.world, ok: st !== null && st.beats === 1 };",
        "// 注释里写 click() innerHTML = 1 不误判\nconst msg = 'click() appendChild = true'; return { msg, len: msg.length };",
        "return { a: 1 <= 2, b: 3 >= 2, c: 1 != 2, d: 1 === 1 };",
    ]
    for sample in readonly_samples:
        v_auto = classify_eval_code(sample)
        assert v_auto.is_readonly is True, f"误将只读代码判为写操作: {sample} -> {v_auto}"
        v_explicit = classify_eval_code(sample, requested_readonly=True)
        assert v_explicit.is_readonly is True

    mutating_samples = [
        "document.querySelector('.cat').click(); return true;",
        "document.body.innerHTML = '<h1>hacked</h1>';",
        "const el = document.createElement('div'); document.body.appendChild(el);",
        "const el = document.querySelector('button'); el.setAttribute('disabled', 'true');",
        "document.querySelector('#a').classList.add('pulse');",
        "window.KidsGame.finish({ cleared: true, score: 100 });",
        "window.parent.postMessage({ type: 'kids-island:game_finished' }, '*');",
        "let x = 0; x = 1; return x;",
        "let x = 0; x += 1; return x;",
        "let x = 0; x++; return x;",
        "window['ev' + 'al']('1+1');",
        "fetch('/api/profiles');",
        "localStorage.setItem('a', 'b');",
    ]
    for sample in mutating_samples:
        v_auto = classify_eval_code(sample)
        assert v_auto.is_readonly is False and v_auto.has_mutation is True, f"漏检写操作: {sample} -> {v_auto}"
        with pytest.raises(ValueError, match="readonly_violation"):
            classify_eval_code(sample, requested_readonly=True)

    # 显式 readonly=False 时即使代码只读也强制按写操作处理
    v_force_write = classify_eval_code("return 1;", requested_readonly=False)
    assert v_force_write.is_readonly is False


def test_frontend_eval_readonly_clean_vs_mutation_taints_and_422_bypass(client):
    """只读 frontend_eval 绝不标污点、不广播不计星横幅；readonly=True 夹带写操作 422 拦截；写操作正常标污点并展示儿童友好温和文案；dom_mutated=True 兜底补标。"""
    pid = _mk_profile(client, OWNER_A, "只读测试宝")
    nav = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"}, headers=OWNER_A)
    assert nav.status_code == 200, nav.text
    sid = nav.json()["game_session"]["session_id"]
    assert sid
    # 注册一个活跃前端客户端（配合 #989 活跃端路由与离线快退机制）
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-987", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "classify_lab"}},
        headers=OWNER_A,
    )

    # 1. 纯只读查按钮（自动判定 + 显式 readonly=True）-> 绝不污染
    r_ro1 = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "return [...document.querySelectorAll('button')].map(b=>b.textContent);", "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_ro1.status_code == 200, r_ro1.text
    d1 = r_ro1.json()
    assert d1["readonly"] is True
    assert d1["game_session"]["tainted_by_ai"] is False
    assert d1["game_session"]["js_injected"] is False

    r_ro2 = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "return document.title;", "readonly": True, "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_ro2.status_code == 200
    assert r_ro2.json()["readonly"] is True
    assert r_ro2.json()["game_session"]["tainted_by_ai"] is False

    # 2. 安全绕过测试：readonly=True 但夹带 .click() -> HTTP 422 拒绝
    r_bypass = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "document.querySelector('button').click(); return true;", "readonly": True, "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_bypass.status_code == 422
    assert r_bypass.json()["detail"]["error"] == "readonly_violation"

    # 3. 运行期二次核验：即使只读请求，若前端回报 dom_mutated=True 立即兜底补标污点
    req_ro = r_ro2.json()["request_id"]
    cb_mut = client.post(
        f"/api/profiles/{pid}/frontend/eval/result",
        json={"request_id": req_ro, "client_id": "tab-987", "ok": True, "result": "ok", "dom_mutated": True},
        headers=OWNER_A,
    )
    assert cb_mut.status_code == 200
    st_after_mut = client.get("/api/agent/state", params={"profile_id": pid}, headers=OWNER_A).json()
    assert st_after_mut["active_game_session"]["tainted_by_ai"] is True
    assert st_after_mut["active_game_session"]["taint_reason"] == "sandbox_js_injected"

    # 4. 新开干净局再发真正写操作 -> 标污点且广播儿童友好温和文案（绝无旧黑话「波波协助/注入中」）
    nav2 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"}, headers=OWNER_A)
    assert nav2.status_code == 200
    r_wr = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "document.body.dataset.magic = '1'; return { ok: true };", "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_wr.status_code == 200
    assert r_wr.json()["readonly"] is False
    assert r_wr.json()["game_session"]["tainted_by_ai"] is True
    evs = client.get(f"/api/profiles/{pid}/stage/events", headers=OWNER_A).json()["events"]
    demo_cmds = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.demo_mode"]
    assert demo_cmds, "写操作应广播 stage.demo_mode 温和提示"
    assert "波波魔法改题中" in demo_cmds[-1]["label"]
    assert "协助/注入中" not in demo_cmds[-1]["label"]


def test_click_stage_action_api_sync_wait_zero_taint_and_cross_owner_security(client):
    """一等公民语音点击接口 POST /api/agent/stage/interact：同步等待直返 ack、绝不污染计分、校验 422 与跨 owner 越权 404。"""
    pid_a = _mk_profile(client, OWNER_A, "甲宝")
    pid_b = _mk_profile(client, OWNER_B, "乙宝")
    assert pid_a != pid_b

    nav = client.post("/api/stage/navigate", json={"profile_id": pid_a, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"}, headers=OWNER_A)
    assert nav.status_code == 200
    client.post(
        f"/api/profiles/{pid_a}/frontend/state",
        json={"client_id": "tab-987-a", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "classify_lab"}},
        headers=OWNER_A,
    )

    # 1. 空目标参数 -> HTTP 422
    r_empty = client.post("/api/agent/stage/interact", json={"profile_id": pid_a, "wait_ms": 0}, headers=OWNER_A)
    assert r_empty.status_code == 422
    assert r_empty.json()["detail"]["error"] == "missing_interact_target"

    # 2. 同步等待模式：后台模拟前端收到 stage.interact 并回传点击结果 -> 直返 ack=True 且 tainted_by_ai=False
    def _simulate_frontend_click():
        time.sleep(0.12)
        evs = client.get(f"/api/profiles/{pid_a}/stage/events", headers=OWNER_A).json()["events"]
        interacts = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.interact"]
        assert interacts
        rid = interacts[-1]["request_id"]
        client.post(
            f"/api/profiles/{pid_a}/frontend/interact/result",
            json={
                "request_id": rid,
                "client_id": "tab-987-a",
                "ok": True,
                "matched": True,
                "scope": "stage",
                "matched_action": {"action_id": "label-flyer", "label": "会飞的", "role": "option", "scope": "stage"},
                "clicked_label": "会飞的",
                "next_actions": [{"action_id": "label-walker", "label": "地上走的", "role": "option", "scope": "stage"}],
                "stage_context": {"template": "classify-lab", "sample_name": "小蝴蝶"},
            },
            headers=OWNER_A,
        )

    th = threading.Thread(target=_simulate_frontend_click, daemon=True)
    th.start()
    r_ok = client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid_a, "label": "会飞的", "wait_ms": 2000},
        headers=OWNER_A,
    )
    th.join(timeout=3)
    assert r_ok.status_code == 200, r_ok.text
    d = r_ok.json()
    assert d["status"] == "done"
    assert d["ok"] is True and d["matched"] is True and d["ack"] is True
    assert d["clicked_label"] == "会飞的"
    assert d["tainted_by_ai"] is False
    assert d["game_session"]["tainted_by_ai"] is False
    assert d["game_session"]["js_injected"] is False
    req_id = d["request_id"]

    # GET 补查
    r_get = client.get("/api/agent/stage/interact", params={"request_id": req_id, "profile_id": pid_a}, headers=OWNER_A)
    assert r_get.status_code == 200 and r_get.json()["ack"] is True

    # 3. 安全验证：Owner B 跨用户越权触发点击、回传结果、查询记录全部 404
    assert client.post("/api/agent/stage/interact", json={"profile_id": pid_a, "label": "会飞的", "wait_ms": 0}, headers=OWNER_B).status_code == 404
    assert client.post(
        f"/api/profiles/{pid_a}/frontend/interact/result",
        json={"request_id": req_id, "client_id": "evil", "ok": True, "matched": True},
        headers=OWNER_B,
    ).status_code == 404
    assert client.get("/api/agent/stage/interact", params={"request_id": req_id, "profile_id": pid_a}, headers=OWNER_B).status_code == 404


def test_get_stage_state_exposes_interactive_actions_and_masks_parent_private(client):
    """GET /api/agent/state 天然返回 interactive_actions 与 stage_context，进入家长私密层严格脱敏为空。"""
    pid = _mk_profile(client, OWNER_A, "感知宝")
    r_rep = client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-ctx-1",
            "visibility": "visible",
            "call_active": True,
            "open_layer": None,
            "interactive_actions": [
                {"action_id": "label-flyer", "label": "会飞的", "role": "option", "scope": "stage", "disabled": False},
                {"action_id": "label-walker", "label": "地上走的", "role": "option", "scope": "stage", "disabled": False},
            ],
            "stage_context": {"template": "classify-lab", "sample_name": "小燕子", "phase": "train"},
        },
        headers=OWNER_A,
    )
    assert r_rep.status_code == 200
    st = client.get("/api/agent/state", params={"profile_id": pid}, headers=OWNER_A).json()
    assert st["voice_interaction_ready"] is True
    assert {"会飞的", "地上走的", "回首页", "选课"} <= {a["label"] for a in st["interactive_actions"]}
    assert st["stage_context"]["sample_name"] == "小燕子"

    # 切入家长锁私密层 -> 绝不泄露任何按钮或题目
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-ctx-1",
            "visibility": "visible",
            "open_layer": "parent-lock-layer",
            "interactive_actions": [{"action_id": "secret", "label": "家长锁按钮"}],
            "stage_context": {"prompt": "7+8=?"},
        },
        headers=OWNER_A,
    )
    st_priv = client.get("/api/agent/state", params={"profile_id": pid}, headers=OWNER_A).json()
    assert st_priv["interactive_actions"] == []
    assert st_priv["stage_context"] == {"open_layer": "parent_private"}


def test_active_client_arbitration_stale_call_tab_does_not_hijack_fresh_tab():
    """超过 90 秒失活的旧通话标签页不得劫持最新活跃标签页的 target_client_id。"""
    hub = FrontendBridgeHub()
    now = time.time()
    hub.report_state(1, "old-call-tab", {"visibility": "visible", "call_active": True}, now=now - 150)
    hub.report_state(1, "fresh-play-tab", {"visibility": "visible", "call_active": False}, now=now - 2)
    st = hub.get_state(1)
    assert st["active_client_id"] == "fresh-play-tab"


def test_stale_cross_lesson_session_id_does_not_taint_clean_new_lesson(client):
    """防跨局残留（用户原话 U7）：第 1 局被写注入污染后切到第 2 局 w10-coding-stairs，即使提交旧 session_id 也不误清第 2 局星星。"""
    pid = _mk_profile(client, OWNER_A, "跨局宝")
    nav1 = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"}, headers=OWNER_A)
    assert nav1.status_code == 200
    sid1 = nav1.json()["game_session"]["session_id"]
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-987-cross", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "classify_lab"}},
        headers=OWNER_A,
    )

    # 第 1 局触发真正写注入
    ev = client.post(
        "/api/agent/frontend/eval",
        json={"profile_id": pid, "code": "document.body.dataset.mod='1'; return true;", "wait_ms": 0},
        headers=OWNER_A,
    )
    assert ev.status_code == 200 and ev.json()["game_session"]["tainted_by_ai"] is True

    # 切到第 2 局 w10-coding-stairs（后端新建干净 game_session）
    nav2 = client.post("/api/agent/navigate", json={"profile_id": pid, "lesson_id": "w10-coding-stairs", "pack_id": "age-4-5"}, headers=OWNER_A)
    assert nav2.status_code == 200, nav2.text
    sid2 = nav2.json()["game_session"]["session_id"]
    assert sid2 != sid1
    assert nav2.json()["game_session"]["tainted_by_ai"] is False

    # 即使旧客户端误传旧 sid1 + tainted_by_ai=True，后端应识别跨关旧会话并按新局 sid2 正常计星
    res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w10-coding-stairs",
            "pack_id": "age-4-5",
            "domain": "coding",
            "template": "block_maze",
            "score": 100,
            "attempts": 4,
            "wrong_count": 0,
            "duration_sec": 25,
            "game_session_id": sid1,
            "tainted_by_ai": True,
            "taint_reason": "sandbox_js_injected",
        },
        headers=OWNER_A,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tainted_by_ai"] is False
    assert body["stars_awarded"] >= 1


def test_site_json_three_layer_contract_and_release_bundle(tmp_path: Path):
    """site.json 与 tonglu.py 三层工具分工契约校验 + 打包守卫。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    api_map = {a["name"]: a for a in site["api"]}
    assert "click_stage_action" in api_map
    ca = api_map["click_stage_action"]
    assert ca["method"] == "POST"
    assert ca["path"] == "/api/agent/stage/interact"
    assert ca["needs_approval"] is False
    assert 1 <= len(ca["summary"]) <= 300
    assert "interactive_actions" in api_map["get_stage_state"]["summary"]
    # 与 #989 协同：site.json 不再暴露重叠慢速队列接口 frontend_eval / get_frontend_eval
    assert "frontend_eval" not in api_map
    assert "get_frontend_eval" not in api_map

    p1 = site["agent"]["system_prompt"]
    p2 = site["site_agent"]["system_prompt"]
    assert p1 == p2 == SITE_AGENT_SYSTEM_PROMPT
    assert len(p1) <= 4000
    for tok in (
        "纯语音游玩与三层工具分工",
        "click_stage_action",
        "get_stage_state",
        "interactive_actions",
        "stage_context",
        "get_stage_actions",
        "ambiguous:true",
        "tainted_by_ai=false",
        "readonly",
        "site_agent_control(kind='action',action='stage_eval'",
        "已摘除慢速后端队列",
    ):
        assert tok in p1, f"system_prompt 缺失三层分工关键指引: {tok}"

    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    built_map = {a["name"]: a for a in manifest["api"]}
    assert "click_stage_action" in built_map and built_map["click_stage_action"]["needs_approval"] is False
    zpath = write_zip(manifest, tmp_path / "site-987.zip")
    rep = verify_zip_bundle(zpath)
    assert rep["ok"] is True, rep
    assert 14 <= rep["api_count"] <= 17
