"""目标 #1157：启蒙岛 AI 获取状态 / 注入 JS / 代操作站点侧桥接回归测试与安全边界测试。

覆盖生产真实故障（Task #3194，2027-01-01 12:43–13:25 UTC）与 #1067 交接缺陷：
1. GET /api/agent/state 常规态严格 <4096B（不触发 MCP 4KB 落盘），剥离大段 args/html 与重复快照，
   仍完整保留 stage、stage_context、interactive_actions、recent_actions 与 current_lesson_meta；
2. 服务端 StageHub 残存旧 companion 舞台时，以更新鲜的活跃前端快照校准 stage 与 current_lesson_meta；
3. 自动淘汰 probe-* 死探针客户端，不让死客户端污染 clients 或抢占 active_client_id；
4. 家长私密层（active_layer=parent）零泄露脱敏与跨属主 profile 隔离（404）；
5. 静态/构建产物契约：kit.js 与 voice-stage-bridge.js 优先级裁剪、fnStack 块级 await 支持、
   循环引用安全序列化、非按钮容器点击过滤与 reportUserAction 防 [object Object]。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path) -> tuple[TestClient, object]:
    app = create_app(
        Settings(
            db_path=tmp_path / "kids1157.db",
            courses_dir=REPO_ROOT / "courses",
            templates_dir=REPO_ROOT / "templates",
            media_dir=REPO_ROOT / "media",
            frontend_dir=REPO_ROOT / "frontend",
            secret="test-secret-1157",
            allow_local_owner=True,
            ai_provider="none",
        )
    )
    return TestClient(app), app


def _create_profile(client: TestClient, owner: str, name: str = "测试娃") -> int:
    resp = client.post(
        "/api/profiles",
        json={"nickname": name, "age": 5},
        headers={"X-Supai-User": owner},
    )
    assert resp.status_code in (200, 201), resp.text
    return int(resp.json()["id"])


def test_agent_state_compact_under_4096_even_with_large_stage_and_many_actions(tmp_path):
    """即使舞台带有大段 args/html 与 25 个交互控件，/api/agent/state 也必须 <4096B 且不丢核心状态。"""
    client, app = _make_client(tmp_path)
    owner = "u1157_compact"
    pid = _create_profile(client, owner)
    cid = "tab-real-compact"

    # 模拟服务端舞台带有超大 args 与大段 html
    big_rounds = [
        {"prompt": f"第 {i} 题：请算出 {i} + {i+1} 等于多少，说明理由" * 4, "choices": [1, 2, 3, 4]}
        for i in range(25)
    ]
    app.state.hub.publish(
        pid,
        {
            "op": "stage.show",
            "kind": "template",
            "lesson_id": "arith-add-01",
            "pack_id": "island",
            "template": "count_bond",
            "lesson_title": "加法启蒙：5 以内合起来",
            "args": {"rounds": big_rounds, "intro": "很长的课程说明" * 80},
            "html": "<div>" + ("超长HTML载荷" * 500) + "</div>",
        },
        target_client_id=cid,
    )

    # 前端上报 24 个动作（含 testid==action_id 冗余字段、disabled=False、长 prompt 与 10 条历史操作）
    actions = [
        {
            "action_id": f"opt-{i}",
            "testid": f"opt-{i}",
            "label": f"选项按钮{i}",
            "role": "option",
            "scope": "stage",
            "disabled": False,
        }
        for i in range(24)
    ]
    recent = [
        {"action": "stage_click", "target": f"选项{i}", "detail": f"小朋友点击了选项 {i} 并观察到动画变化", "ts": 1700000000 + i}
        for i in range(10)
    ]
    r_ctx = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "reason": "stage_ready",
            "snapshot": {
                "stage_kind": "template",
                "lesson_id": "arith-add-01",
                "pack_id": "island",
                "template": "count_bond",
                "lesson_title": "加法启蒙：5 以内合起来",
                "interactive_actions": actions,
                "stage_context": {
                    "prompt": "把 2 个苹果和 3 个苹果合起来一共有几个？" * 5,
                    "round": 1,
                    "total": 5,
                    "extra_blob": "冗余细节" * 120,
                },
            },
            "recent_actions": recent,
        },
        headers={"X-Supai-User": owner},
    )
    assert r_ctx.status_code == 200, r_ctx.text

    resp = client.get(f"/api/agent/state?profile_id={pid}", headers={"X-Supai-User": owner})
    assert resp.status_code in (200, 201), resp.text
    raw_bytes = resp.content
    assert len(raw_bytes) < 4096, f"/api/agent/state 体积超 4KB：{len(raw_bytes)}B"

    body = resp.json()
    assert body["stage"]["kind"] == "template"
    assert body["stage"]["lesson_id"] == "arith-add-01"
    assert "args" not in body["stage"], "stage.args 大载荷必须剥离"
    assert "html" not in body["stage"], "stage.html 大载荷必须剥离"
    assert body["interactive_actions"], "必须保留当前可交互控件列表"
    assert body["stage_context"].get("prompt"), "必须保留当前题干 stage_context.prompt"
    # 冗余字段剥离校验
    for a in body["interactive_actions"]:
        assert a.get("disabled") is not False, f"应省略冗余 disabled=False: {a}"
        if "testid" in a:
            assert a["testid"] != a["action_id"], f"应省略冗余 testid==action_id: {a}"
    # 不再把 interactive_actions 重复塞进 frontend_snapshot
    snap = body.get("frontend_snapshot") or {}
    assert "interactive_actions" not in snap, "frontend_snapshot 不应重复携带 interactive_actions"


def test_agent_state_reconciles_stale_companion_stage_and_filters_dead_probe_client(tmp_path):
    """复现 2027-01-01 生产故障：StageHub 滞留 companion 且存在 probe-* 死客户端时，state 必须返回真实活跃关卡。"""
    client, app = _make_client(tmp_path)
    owner = "u1157_reconcile"
    pid = _create_profile(client, owner)

    # 1. 先向服务端 StageHub 写入旧的 companion 舞台（模拟首屏残留）
    app.state.hub.publish(
        pid,
        {"op": "stage.show", "kind": "companion", "caption": "小向导波波"},
        target_client_id="tab-old",
    )
    # 强制把服务端 stage_ts 往回拨 10 秒，确保前端活跃快照明显更新鲜
    ch = app.state.hub._chan(pid)
    ch.stage_ts = time.time() - 10.0

    # 2. 注册一个无活跃 SSE 的 probe-* 死客户端（历史探针残留）
    r_probe = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": "probe-stale-999",
            "reason": "boot",
            "snapshot": {
                "stage_kind": "companion",
                "lesson_title": "探针旧页",
            },
        },
        headers={"X-Supai-User": owner},
    )
    assert r_probe.status_code == 200

    # 3. 真实前端用户已切到 block_maze 关卡并上报快照
    real_cid = "tab-user-active"
    r_real = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": real_cid,
            "reason": "stage_ready",
            "snapshot": {
                "stage_kind": "template",
                "lesson_id": "maze-stage-2",
                "pack_id": "island",
                "template": "block_maze",
                "lesson_title": "第 2 阶：绕障寻宝家（6 关）",
                "stage_context": {"prompt": "用积木绕过障碍拿到星星"},
                "interactive_actions": [
                    {"action_id": "pal-forward", "label": "前进", "role": "button", "scope": "stage"},
                    {"action_id": "run", "label": "开始运行", "role": "primary", "scope": "stage"},
                ],
            },
        },
        headers={"X-Supai-User": owner},
    )
    assert r_real.status_code == 200

    resp = client.get(f"/api/agent/state?profile_id={pid}", headers={"X-Supai-User": owner})
    assert resp.status_code == 200
    assert len(resp.content) < 4096
    body = resp.json()

    assert body["active_client_id"] == real_cid, body
    assert all(not str(c.get("client_id", "")).startswith("probe-") for c in body.get("clients", [])), body["clients"]
    assert body["stage"]["kind"] == "template", f"未校准陈旧 companion stage: {body['stage']}"
    assert body["stage"]["lesson_id"] == "maze-stage-2", body["stage"]
    assert body["stage"].get("template") == "block_maze", body["stage"]
    assert body.get("current_lesson_meta") is not None, body.get("current_lesson_meta")
    action_ids = [a["action_id"] for a in body["interactive_actions"]]
    assert "run" in action_ids and "pal-forward" in action_ids, action_ids


def test_agent_state_security_parent_redaction_and_cross_owner_isolation(tmp_path):
    """安全边界：家长私密层脱敏 stage actions / context；跨属主访问 profile_id 必须 404。"""
    client, _ = _make_client(tmp_path)
    owner_a = "u1157_owner_a"
    owner_b = "u1157_owner_b"
    pid_a = _create_profile(client, owner_a, "宝宝A")

    r_sync = client.post(
        f"/api/profiles/{pid_a}/bridge/sync",
        json={
            "client_id": "tab-a",
            "reason": "layer_change",
            "snapshot": {
                "open_layer": "parent_private",
                "stage_kind": "template",
                "lesson_id": "arith-add-01",
                "stage_context": {"prompt": "不应该在家长层暴露的敏感题目", "pin_hint": "1234"},
                "interactive_actions": [
                    {"action_id": "opt-1", "label": "秘密按钮", "scope": "stage"},
                ],
            },
        },
        headers={"X-Supai-User": owner_a},
    )
    assert r_sync.status_code == 200, r_sync.text

    # 1. 家长私密层：state 不得暴露 stage 交互控件与敏感 context
    resp_parent = client.get(f"/api/agent/state?profile_id={pid_a}", headers={"X-Supai-User": owner_a})
    assert resp_parent.status_code == 200
    body_parent = resp_parent.json()
    assert (body_parent.get("stage_context") or {}).get("open_layer") == "parent_private", body_parent.get("stage_context")
    assert body_parent.get("interactive_actions") == [], body_parent.get("interactive_actions")
    assert "pin_hint" not in json.dumps(body_parent, ensure_ascii=False)

    # 2. 跨属主越权隔离：owner_b 访问 owner_a 的 profile_id 必须被拒（404）
    resp_cross = client.get(f"/api/agent/state?profile_id={pid_a}", headers={"X-Supai-User": owner_b})
    assert resp_cross.status_code == 404, f"跨属主访问应返回 404，实际 {resp_cross.status_code}: {resp_cross.text}"


def test_source_contracts_priority_eval_fnstack_and_no_object_string():
    """静态契约守卫：防止后续修改回退关键修复（优先级排序、fnStack 块级 await、安全序列化、容器点击过滤、防 [object Object]）。"""
    kit_src = (REPO_ROOT / "templates_src" / "kit.js").read_text("utf-8")
    maze_built = (REPO_ROOT / "templates" / "block_maze.html").read_text("utf-8")
    bridge_src = (REPO_ROOT / "frontend" / "js" / "voice-stage-bridge.js").read_text("utf-8")
    sdk_ctx_src = (REPO_ROOT / "frontend" / "js" / "sdk-context.js").read_text("utf-8")
    stage_src = (REPO_ROOT / "frontend" / "js" / "stage.js").read_text("utf-8")

    # 1. kit.js 与构建产物保留优先级排序（run/pal- 优先于 blk-/level-dot-）
    assert "pal-" in kit_src and "level-dot-" in kit_src
    assert "pal-" in maze_built and "level-dot-" in maze_built

    # 2. voice-stage-bridge.js 具备 fnStack 块级 await 检测、safeVal 循环引用安全序列化、窄化点击委托
    assert "fnStack" in bridge_src, "buildStageEvalBody 必须通过 fnStack 支持 try/if/for 块内 await"
    assert "[Circular]" in bridge_src, "eval_result 必须使用防循环引用安全序列化"
    assert "button,[role=button],[data-voice-action],a" in bridge_src, "iframe 点击委托必须排除普通 [data-testid] 容器"
    assert "new Function" not in bridge_src and "eval(" not in bridge_src, "仍必须保持零 new Function/eval（CSP 合规）"

    # 3. sdk-context.js 的 reportUserAction 必须挂 toString/valueOf 防 [object Object]
    assert "Object.defineProperty(payload, \"toString\"" in sdk_ctx_src or "Object.defineProperty(payload, 'toString'" in sdk_ctx_src
    assert "stage_context" in sdk_ctx_src and "_extractStageBtns" in sdk_ctx_src

    # 4. stage.js 的 interactInSandbox 必须走 _postOrQueue 等待 iframeReady
    assert "interactInSandbox" in stage_src and "_postOrQueue" in stage_src


def test_agent_state_production_site_owner_under_3800_bytes(tmp_path):
    """模拟线上生产态（site_owner 身份头 + 12 个含长标签控件 + 8 条操作轨迹 + 完整活跃对局）仍严格 <3800B（留足 >300B 离 4096B 红线余量）。"""
    client, app = _make_client(tmp_path)
    owner = "u1157_prod_owner"
    pid = _create_profile(client, owner, "__verify_1157_tmp")
    cid = "tab-prod-e2e-long-client-id"
    prod_headers = {
        "X-Supai-User": owner,
        "X-Supai-Site-Owner": "1",
        "X-Supai-Viewer-Role": "site_owner",
    }

    # 开启真实对局并推送科学/英语重型关卡舞台
    r_nav = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "client_id": cid, "pack_id": "island", "lesson_id": "life-g2-plant-01"},
        headers=prod_headers,
    )
    assert r_nav.status_code == 200, r_nav.text

    actions = [
        {
            "action_id": f"plant-action-control-{i}",
            "testid": f"plant-action-control-{i}",
            "label": f"科学实验控制按钮非常长标签名称_{i}",
            "role": "control",
            "scope": "stage",
            "disabled": False,
        }
        for i in range(14)
    ]
    recent = [
        {"action": "tap_option", "ts": 1798830000 + i, "lesson_id": "life-g2-plant-01", "target": f"实验操作按钮{i}", "detail": f"小朋友点击了第 {i} 个控制变量按钮并观察发芽对比变化"}
        for i in range(8)
    ]
    r_sync = client.post(
        f"/api/profiles/{pid}/bridge/sync",
        json={
            "client_id": cid,
            "reason": "stage_ready",
            "visibility": "visible",
            "voice_active": True,
            "snapshot": {
                "stage_kind": "template",
                "lesson_id": "life-g2-plant-01",
                "pack_id": "island",
                "template": "science_lab",
                "lesson_title": "种子发芽控制变量实验室",
                "interactive_actions": actions,
                "stage_context": {
                    "prompt": "观察对照组与实验组的种子发芽差异，选择控制变量并点击开始实验观察结果！",
                    "lab": "plant_germination",
                    "round": 1,
                    "total": 4,
                },
            },
            "recent_actions": recent,
        },
        headers=prod_headers,
    )
    assert r_sync.status_code == 200, r_sync.text

    resp = client.get(f"/api/agent/state?profile_id={pid}", headers=prod_headers)
    assert resp.status_code == 200, resp.text
    assert len(resp.content) < 3800, f"生产态模拟 /api/agent/state 超过 3800B 预算: {len(resp.content)}B"
    body = resp.json()
    assert body["stage"]["lesson_id"] == "life-g2-plant-01"
    assert len(body["interactive_actions"]) >= 9
    assert body["playtime"]["used_seconds"] >= 0
    assert body["clients"][0]["voice_active"] is True

