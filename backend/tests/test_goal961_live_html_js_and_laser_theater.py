"""目标 #961 后端与协议回归测试：site.json 改画接口免审批开放、提示词现场看/改 HTML & JS 指引与防误发布红线、
免路径参数 /api/agent/frontend/eval 沙箱执行链路与安全隔离、ai_theater 激光炮击碎宝箱模板校验。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import jsonschema
import pytest

from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest, validate_release_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
OWNER_A = {"x-supai-user-id": "owner-961-a"}
OWNER_B = {"x-supai-user-id": "owner-961-b"}
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:goal961test"

API_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
API_PATH_RE = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]{0,200}$")


def _mk_profile(client, headers, name="小探险家"):
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_site_json_live_edit_apis_open_and_platform_contract_valid(tmp_path: Path):
    """阻塞 1 & 2 回归：site.json 与默认打包 zip 完整开放现场看/改接口，带合规 summary 与 input_schema，无路径参数。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    api_map = {a["name"]: a for a in site["api"]}

    required_open = (
        "stage_command",
        "remix_lesson",
        "push_stage_command",
        "create_dynamic_lesson",
        "request_agent_screenshot",
        "get_agent_screenshot",
    )
    for name in required_open:
        assert name in api_map, f"site.json 缺失接口 {name}"
        entry = api_map[name]
        assert entry["needs_approval"] is False, f"{name} 不应被 needs_approval=true 阻塞"
        assert API_NAME_RE.fullmatch(entry["name"]), f"非法 API 名称: {entry['name']}"
        assert API_PATH_RE.fullmatch(entry["path"]), f"非法 API 路径（禁含花括号参数）: {entry['path']}"
        assert isinstance(entry.get("summary"), str) and 1 <= len(entry["summary"]) <= 300
        assert isinstance(entry.get("input_schema"), dict)
        assert len(json.dumps(entry["input_schema"], ensure_ascii=False)) <= 4096

    # 目标 #989：已摘除与平台直连通道重叠的慢速后端队列接口 frontend_eval / get_frontend_eval
    assert "frontend_eval" not in api_map
    assert "get_frontend_eval" not in api_map

    # 默认 full 打包（safe_api_only=True）必须保留上述所有免审批接口
    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    built_map = {a["name"]: a for a in manifest["api"]}
    for name in required_open:
        assert name in built_map, f"build_manifest 默认打包丢失接口 {name}"
        assert built_map[name]["needs_approval"] is False
        assert built_map[name]["summary"]
        assert "input_schema" in built_map[name]
    assert "frontend_eval" not in built_map
    assert "get_frontend_eval" not in built_map

    zpath = write_zip(manifest, tmp_path / "site-961.zip")
    rep = verify_zip_bundle(zpath)
    assert rep["ok"] is True, rep
    assert rep["api_count"] >= 19


def test_system_prompt_has_live_html_js_guide_ack_rule_and_no_publish_redline():
    """阻塞 3 & 4 回归：三处 system_prompt 字节一致、<=4000 字，含现场看/改 HTML & JS SOP、示例、ack 核验与防误发布红线。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    p_agent = site["agent"]["system_prompt"]
    p_site = site["site_agent"]["system_prompt"]
    assert p_agent == p_site == SITE_AGENT_SYSTEM_PROMPT, "三处 system_prompt 必须字节级一致"
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000, f"system_prompt 超长: {len(SITE_AGENT_SYSTEM_PROMPT)}"

    required_tokens = (
        "【核心能力·现场看和改 HTML/JS 与游戏内容】",
        "site_agent_get_state",
        "site_agent_inject_js",
        "site_agent_control(kind='action',action='stage_eval'",
        "stage_eval",
        "stage_command",
        "remix_lesson",
        "keep_score_after_js_inject",
        "ack:true",
        "严禁画面没变却嘴上说变了",
        "防误发布红线",
        "publish_site",
        "save_site",
        "build_site_zip",
        "Task #17",
        "sandbox='allow-scripts'",
        "#th-custom-layer",
        "#th-veh-attachments",
        "mount_laser",
        "fire_laser",
    )
    for tok in required_tokens:
        assert tok in SITE_AGENT_SYSTEM_PROMPT, f"system_prompt 缺失关键指引或红线: {tok}"
    assert "api='frontend_eval'" not in SITE_AGENT_SYSTEM_PROMPT
    assert "get_frontend_eval" not in SITE_AGENT_SYSTEM_PROMPT

    # state_summary_hint 也同步包含核心改画提示且 <= 500 字
    hint = site["agent"]["state_summary_hint"]
    assert hint == site["site_agent"]["state_summary_hint"]
    assert len(hint) <= 500
    for htok in ("stage_eval", "site_agent_inject_js", "stage_command", "remix_lesson", "publish_site"):
        assert htok in hint, f"state_summary_hint 缺失 {htok}"


def test_agent_frontend_eval_sync_wait_taint_and_cross_owner_security(client):
    """免路径参数 /api/agent/frontend/eval：默认短等待直返 ack、自动触发清零安全阀、严格跨用户隔离与入参校验。"""
    pid_a = _mk_profile(client, OWNER_A, "甲宝")
    pid_b = _mk_profile(client, OWNER_B, "乙宝")

    # 1. 上报活跃 client 状态
    r_st = client.post(
        f"/api/profiles/{pid_a}/frontend/state",
        json={"client_id": "tab-961-a", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "ai_theater"}},
        headers=OWNER_A,
    )
    assert r_st.status_code == 200

    # 2. 不等待模式（wait_ms=0）：立即下发 stage.eval、触发默认清零安全阀、返回 pending & ack=False
    r_eval = client.post(
        "/api/agent/frontend/eval",
        json={"code": "document.body.dataset.eval961='1'; return {domOk: true, count: 3};", "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_eval.status_code == 200, r_eval.text
    d = r_eval.json()
    req_id = d["request_id"]
    assert d["profile_id"] == pid_a
    assert d["status"] == "pending"
    assert d["ack"] is False
    assert d["target_client_id"] == "tab-961-a"
    assert d["game_session"]["tainted_by_ai"] is True
    assert d["game_session"]["taint_reason"] == "sandbox_js_injected"

    # 3. 模拟前端回传执行结果后，GET /api/agent/frontend/eval 返回 done & ack=True
    r_cb = client.post(
        f"/api/profiles/{pid_a}/frontend/eval/result",
        json={"request_id": req_id, "client_id": "tab-961-a", "ok": True, "result": {"domOk": True, "count": 3}},
        headers=OWNER_A,
    )
    assert r_cb.status_code == 200

    r_get = client.get("/api/agent/frontend/eval", params={"request_id": req_id}, headers=OWNER_A)
    assert r_get.status_code == 200
    g = r_get.json()
    assert g["status"] == "done"
    assert g["ok"] is True
    assert g["ack"] is True
    assert g["result"] == {"domOk": True, "count": 3}

    # 4. 安全隔离：Owner B 无法越权读取 Owner A 的 eval 结果或向 Owner A 注入代码
    assert client.get("/api/agent/frontend/eval", params={"request_id": req_id}, headers=OWNER_B).status_code == 404
    assert (
        client.get("/api/agent/frontend/eval", params={"request_id": req_id, "profile_id": pid_a}, headers=OWNER_B).status_code
        == 404
    )
    assert (
        client.post(
            "/api/agent/frontend/eval",
            json={"profile_id": pid_a, "code": "return 1;", "wait_ms": 0},
            headers=OWNER_B,
        ).status_code
        == 404
    )
    assert pid_b != pid_a

    # 5. 参数边界校验：空代码 / 超长代码均拒绝 422
    assert client.post("/api/agent/frontend/eval", json={"code": "", "wait_ms": 0}, headers=OWNER_A).status_code == 422
    assert (
        client.post("/api/agent/frontend/eval", json={"code": "x" * 16001, "wait_ms": 0}, headers=OWNER_A).status_code == 422
    )

    # 6. 同步等待模式（wait_ms=1500）：在前端回传前等待并在回传瞬间直返 ack=True
    def _delayed_callback():
        time.sleep(0.15)
        evs = client.get(f"/api/profiles/{pid_a}/stage/events", headers=OWNER_A).json()["events"]
        eval_evs = [
            e.get("command") or e
            for e in evs
            if (e.get("command") or e).get("op") == "stage.eval"
            and (e.get("command") or e).get("request_id") != req_id
        ]
        if eval_evs:
            rid2 = eval_evs[-1]["request_id"]
            client.post(
                f"/api/profiles/{pid_a}/frontend/eval/result",
                json={"request_id": rid2, "client_id": "tab-961-a", "ok": True, "result": {"synced": "yes"}},
                headers=OWNER_A,
            )

    t = threading.Thread(target=_delayed_callback, daemon=True)
    t.start()
    r_sync = client.post(
        "/api/agent/frontend/eval",
        json={"code": "return {synced: 'yes'};", "wait_ms": 1500},
        headers=OWNER_A,
    )
    t.join(3)
    assert r_sync.status_code == 200
    ds = r_sync.json()
    assert ds["status"] == "done"
    assert ds["ok"] is True
    assert ds["ack"] is True
    assert ds["timed_out"] is False
    assert ds["result"] == {"synced": "yes"}


def test_ai_theater_laser_cannon_schema_template_and_w04_course():
    """ai_theater 模板、Schema 与 w04-story-ai 完整支持激光炮击碎宝箱与动态改画锚点。"""
    schema = json.loads((REPO_ROOT / "templates" / "schemas" / "ai_theater.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    assert "laser_cannon" in schema["properties"]["props"]["items"]["enum"]

    pack = json.loads((REPO_ROOT / "courses" / "age-4-5" / "course-pack.json").read_text("utf-8"))
    lessons = [les for w in pack["weeks"] for les in w["lessons"]]
    w04 = next(les for les in lessons if les["id"] == "w04-story-ai")
    jsonschema.validate(w04["args"], schema)
    actions = [p["action"] for p in w04["args"]["prompts"]]
    assert "prop:laser_cannon" in actions
    assert "effect:laser_smash" in actions

    html = (REPO_ROOT / "templates" / "ai_theater.html").read_text("utf-8")
    for anchor in (
        "th-laser-cannon",
        "th-laser-beam",
        "th-chest-smashed",
        "th-veh-attachments",
        "th-fx-layer",
        "th-custom-layer",
        "window.TheaterStage",
        "mount_laser",
        "fire_laser",
    ):
        assert anchor in html, f"编译后的 templates/ai_theater.html 缺少 {anchor}"


def test_validate_release_manifest_blocks_regression_if_live_edit_apis_missing():
    """反向验证：若发布清单重新暴露已废弃的 frontend_eval、或丢失 stage_command / 被 needs_approval=true 阻塞，守卫必须明确拒绝。"""
    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    assert validate_release_manifest(manifest) == []

    # 变异 1：重新塞回已废弃的重叠队列接口 frontend_eval（必须被守卫阻断）
    broken = json.loads(json.dumps(manifest))
    broken["api"].append({
        "name": "frontend_eval",
        "method": "POST",
        "path": "/api/agent/frontend/eval",
        "summary": "deprecated",
        "needs_approval": False,
        "input_schema": {"type": "object"},
    })
    errs = validate_release_manifest(broken)
    assert any("frontend_eval" in e for e in errs), errs

    # 变异 2：把 stage_command 改回 needs_approval=True
    broken2 = json.loads(json.dumps(manifest))
    for a in broken2["api"]:
        if a["name"] == "stage_command":
            a["needs_approval"] = True
    errs2 = validate_release_manifest(broken2)
    assert any("stage_command" in e for e in errs2), errs2
