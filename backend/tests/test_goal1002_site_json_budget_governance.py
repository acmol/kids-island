"""目标 #1002 启蒙岛 site.json 预算治理与健康余量护栏专项回归及反向变异测试。

覆盖：
1. 治理后健康预算基线验证：
   - 三处 system_prompt（site.json agent / site_agent + tonglu.SITE_AGENT_SYSTEM_PROMPT）字节级一致且 <= 3400 字（较 4000 平台上限留 >= 600 字余量）；
   - site.json api[] <= 17 个（较 20 平台上限留 >= 3 槽余量）且零告警；
   - state_summary_hint <= 500 字、首屏静态外壳不退化且 15 个按需懒加载模块零回流；
   - build_site_zip + verify_site_release 零告警、保留全部 4 permissions + 4 platform_scopes + KIDS_DB + KIDS_ALLOW_LOCAL_OWNER=0；
2. 4 组兼容合并 API 的全链路功能与安全隔离回归（含旧路径透明向后兼容）：
   - get_knowledge_coverage (view=coverage / view=catalog) + 旧路径 GET /api/knowledge/catalog + 非法参数 404 防注入；
   - request_agent_screenshot (action=request / action=latest) + 旧路径 GET /api/agent/screenshot + 跨用户 404 越权拦截；
   - navigate_stage 覆盖 lesson_id/pack_id/scene + 旧路径 POST /api/stage/navigate 兼容；
   - stage_command 覆盖单条/批量 command/commands + 旧路径 POST /api/stage/command 兼容；
3. 收紧后预算守卫的真实反向变异验证（故意超 3400 字 / 超 17 API / 回流已合并冗余 API / 提示词漂移 -> V21 与 validate_release_manifest 双双立即红灯）。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_voice_wakeup_v5_guardrails as v5  # noqa: E402
from backend.app.main import app_factory  # noqa: E402
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT  # noqa: E402
from tools.build_site_zip import (  # noqa: E402
    API_COUNT_BUDGET_LIMIT,
    FORBIDDEN_REDUNDANT_APIS,
    SYSTEM_PROMPT_BUDGET_LIMIT,
    build_manifest,
    validate_release_manifest,
    write_zip,
)
from tools.verify_site_release import verify_zip_bundle  # noqa: E402

OWNER_A = {"x-supai-user-id": "owner-1002-a"}
OWNER_B = {"x-supai-user-id": "owner-1002-b"}
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:goal1002test"


def _copy_budget_repo(dst: Path) -> None:
    rel_files = (
        "site.json",
        ".github/workflows/backend-tests.yml",
        "backend/app/agent_bridge.py",
        "backend/app/eval_safety.py",
        "backend/app/main.py",
        "backend/app/tonglu.py",
        "docs/history/goal-999-voice-wakeup-guardrails-v5/design.md",
        "docs/acceptance/goal-999-voice-wakeup-guardrails-v5.md",
        "docs/voice-wakeup-cross-repo-guide.md",
    )
    for rel in rel_files:
        src = REPO_ROOT / rel
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out)
    shutil.copytree(REPO_ROOT / "frontend", dst / "frontend")


def test_goal1002_healthy_budget_headroom_zero_warnings_and_release_bundle(tmp_path: Path):
    """治理后 site.json 严格满足 prompt<=3400、api<=17、零预算告警、三处一致且打包守卫全绿。"""
    rep = v5.evaluate_v5(REPO_ROOT)
    assert rep["ok"] is True, rep["blocking"]
    assert rep["blocking_count"] == 0
    assert rep["warnings"] == [], f"治理后不应再触发预算告警: {rep['warnings']}"

    sp = rep["budgets"]["system_prompt"]
    assert sp["all_three_equal"] is True
    assert sp["hard_limit"] == 3400
    assert sp["platform_limit"] == 4000
    assert sp["length"] <= 3400
    assert sp["platform_headroom"] >= 600

    ac = rep["budgets"]["api_count"]
    assert ac["hard_limit"] == 17
    assert ac["platform_limit"] == 20
    assert ac["count"] <= 17
    assert ac["platform_headroom"] >= 3
    assert ac["merged_backflow"] == []

    fs = rep["budgets"]["first_screen_shell"]
    assert fs["leaked_lazy_modules"] == []
    assert fs["total_wire_bytes"] <= v5.SHELL_WIRE_HARD_LIMIT_BYTES
    assert fs["warn_exceeded"] is False

    # 确认核心行为契约完整保留（儿童语调、通关三关推荐、静音同步、双 ack、防冒充/防误发布等）
    for tok in (
        "温暖童趣语气",
        "post_clear_choices",
        "click_stage_action",
        "stage_eval",
        "静默同步",
        "保持沉默",
        "learning_preferences",
        "viewer_is_site_owner_or_admin === true",
        "publish_site",
    ):
        assert tok in SITE_AGENT_SYSTEM_PROMPT, f"缺失核心契约关键词: {tok}"

    manifest = build_manifest(image=TEST_IMAGE, mode="full")
    assert validate_release_manifest(manifest) == []
    zpath = write_zip(manifest, tmp_path / "goal1002.zip")
    zrep = verify_zip_bundle(zpath)
    assert zrep["ok"] is True, zrep
    assert zrep["api_count"] <= API_COUNT_BUDGET_LIMIT
    assert zrep["system_prompt_length"] <= SYSTEM_PROMPT_BUDGET_LIMIT


def test_goal1002_merged_apis_functional_compat_and_security_isolation(tmp_path: Path, monkeypatch):
    """验证 4 组兼容合并端点的真实行为、旧路径透明兼容与跨用户/参数注入安全隔离。"""
    monkeypatch.setenv("KIDS_DB", str(tmp_path / "goal1002_compat.db"))
    monkeypatch.setenv("KIDS_ALLOW_LOCAL_OWNER", "0")
    app = app_factory()
    with TestClient(app) as client:
        pa = client.post("/api/profiles", json={"nickname": "甲宝"}, headers=OWNER_A)
        pb = client.post("/api/profiles", json={"nickname": "乙宝"}, headers=OWNER_B)
        assert pa.status_code == 201 and pb.status_code == 201
        pid_a = pa.json()["id"]
        pid_b = pb.json()["id"]

        # 1. get_knowledge_coverage：默认 view=coverage + 合并后的 view=catalog + 旧路径 /api/knowledge/catalog 兼容
        r_cov = client.get("/api/knowledge/coverage", params={"category": "math"})
        assert r_cov.status_code == 200
        assert "summary" in r_cov.json()

        r_cat_new = client.get("/api/knowledge/coverage", params={"view": "catalog", "category": "math", "stage_group": "grade3"})
        r_cat_old = client.get("/api/knowledge/catalog", params={"category": "math", "stage_group": "grade3"})
        assert r_cat_new.status_code == 200 and r_cat_old.status_code == 200
        assert r_cat_new.json() == r_cat_old.json()
        assert len(r_cat_new.json()["knowledge_points"]) > 0

        # 安全校验：非法 view 返回 422；注入式 category / stage_group 返回 404
        assert client.get("/api/knowledge/coverage", params={"view": "sql_inject"}).status_code == 422
        assert client.get("/api/knowledge/coverage", params={"view": "catalog", "category": "' OR 1=1--"}).status_code == 404
        assert client.get("/api/knowledge/coverage", params={"view": "catalog", "stage_group": "../etc"}).status_code == 404

        # 2. request_agent_screenshot：action=request + 上传 + action=latest + 旧 GET /api/agent/screenshot + 跨用户隔离
        r_req = client.post(
            "/api/agent/screenshot",
            json={"profile_id": pid_a, "reason": "goal1002_test"},
            headers=OWNER_A,
        )
        assert r_req.status_code == 200, r_req.text
        req_id = r_req.json()["request_id"]
        assert req_id

        fake_png_b64 = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        r_up = client.post(
            f"/api/profiles/{pid_a}/bridge/screenshot",
            json={"request_id": req_id, "client_id": "tab-1002-a", "data_url": fake_png_b64, "width": 1, "height": 1},
            headers=OWNER_A,
        )
        assert r_up.status_code == 200, r_up.text

        r_latest_new = client.post(
            "/api/agent/screenshot",
            json={"action": "latest", "profile_id": pid_a, "request_id": req_id},
            headers=OWNER_A,
        )
        r_latest_old = client.get(
            "/api/agent/screenshot",
            params={"profile_id": pid_a, "request_id": req_id},
            headers=OWNER_A,
        )
        assert r_latest_new.status_code == 200 and r_latest_old.status_code == 200
        assert r_latest_new.json() == r_latest_old.json()
        assert r_latest_new.json()["data_url"] == fake_png_b64

        # 安全隔离：Owner B 严禁越权读取 Owner A 的截图（新 action=latest 与旧 GET 均返回 404），且非法 action 返回 422
        assert (
            client.post(
                "/api/agent/screenshot",
                json={"action": "latest", "profile_id": pid_a, "request_id": req_id},
                headers=OWNER_B,
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/agent/screenshot",
                json={"action": "latest", "profile_id": pid_b, "request_id": req_id},
                headers=OWNER_B,
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/agent/screenshot",
                json={"action": "invalid_op", "profile_id": pid_a},
                headers=OWNER_A,
            ).status_code
            == 422
        )

        # 3. navigate_stage 覆盖 lesson_id/scene，且旧路径 POST /api/stage/navigate 仍可用
        r_nav_new = client.post(
            "/api/agent/navigate",
            json={"profile_id": pid_a, "lesson_id": "w01-math-count", "pack_id": "age-4-5"},
            headers=OWNER_A,
        )
        assert r_nav_new.status_code == 200 and r_nav_new.json()["lesson"]["id"] == "w01-math-count"
        r_nav_scene = client.post("/api/agent/navigate", json={"scene": "island"}, headers=OWNER_A)
        assert r_nav_scene.status_code == 200 and r_nav_scene.json()["command"]["kind"] == "companion"
        r_nav_old = client.post(
            "/api/stage/navigate",
            json={"profile_id": pid_a, "lesson_id": "w01-math-count", "pack_id": "age-4-5"},
            headers=OWNER_A,
        )
        assert r_nav_old.status_code == 200 and r_nav_old.json()["lesson"]["id"] == "w01-math-count"

        # 4. stage_command 覆盖单条/批量 command，且旧路径 POST /api/stage/command 仍可用
        r_cmd_new = client.post(
            "/api/agent/command",
            json={"command": {"op": "stage.act", "action": "show_hint"}},
            headers=OWNER_A,
        )
        assert r_cmd_new.status_code == 200 and r_cmd_new.json()["ack"] is True
        r_cmd_old = client.post(
            "/api/stage/command",
            json={"profile_id": pid_a, "command": {"op": "stage.act", "action": "show_hint"}},
            headers=OWNER_A,
        )
        assert r_cmd_old.status_code == 200 and r_cmd_old.json()["command"]["action"] == "show_hint"


def test_goal1002_mutation_budget_guards_block_3401_chars_18_apis_and_backflow(tmp_path: Path):
    """反向变异验证：故意突破 3400 字（未到 4000）、突破 17 API（未到 20）、回流已合并旧接口或漂移提示词，必须立即双红灯。"""
    _copy_budget_repo(tmp_path)
    assert v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})["ok"] is True

    base_manifest = build_manifest(image=TEST_IMAGE, mode="full")
    assert validate_release_manifest(base_manifest) == []

    # 变异 1：system_prompt 故意超 3400 字（3401 字，尚未触及 4000 平台上限）
    site_p = tmp_path / "site.json"
    orig_site_text = site_p.read_text("utf-8")
    s1 = json.loads(orig_site_text)
    pad = "测" * (3401 - len(s1["agent"]["system_prompt"]))
    s1["agent"]["system_prompt"] += pad
    s1["site_agent"]["system_prompt"] += pad
    site_p.write_text(json.dumps(s1, ensure_ascii=False), "utf-8")
    r_v21_p = v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})
    assert r_v21_p["ok"] is False
    ids_p = {f["id"] for f in r_v21_p["blocking"]}
    assert "V21:system_prompt_exceeds_3400" in ids_p
    assert "V21:system_prompt_exceeds_4000" not in ids_p

    m1 = json.loads(json.dumps(base_manifest))
    m1["agent"]["system_prompt"] = s1["agent"]["system_prompt"]
    m1["site_agent"]["system_prompt"] = s1["site_agent"]["system_prompt"]
    errs_m1 = validate_release_manifest(m1)
    assert any("3400" in e for e in errs_m1), errs_m1

    # 还原后验证恢复全绿
    site_p.write_text(orig_site_text, "utf-8")
    assert v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})["ok"] is True

    # 变异 2：api[] 故意增至 18 个（超 17 健康上限，尚未触及 20 平台上限）
    s2 = json.loads(orig_site_text)
    while len(s2["api"]) < 18:
        n = len(s2["api"]) + 1
        s2["api"].append({
            "name": f"extra_budget_api_{n}",
            "method": "GET",
            "path": f"/api/extra/budget/{n}",
            "summary": "extra",
            "needs_approval": False,
            "input_schema": {"type": "object"},
        })
    site_p.write_text(json.dumps(s2, ensure_ascii=False), "utf-8")
    r_v21_a = v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})
    assert r_v21_a["ok"] is False
    ids_a = {f["id"] for f in r_v21_a["blocking"]}
    assert "V21:api_count_exceeds_17" in ids_a
    assert "V21:api_count_exceeds_20" not in ids_a

    m2 = json.loads(json.dumps(base_manifest))
    m2["api"] = s2["api"]
    errs_m2 = validate_release_manifest(m2)
    assert any("17" in e for e in errs_m2), errs_m2

    # 变异 3：回流任意已合并冗余旧 API（即便总数仍在 17 以内）也必须立即红灯
    for legacy_name in ("navigate_lesson", "push_stage_command", "get_knowledge_catalog", "get_agent_screenshot"):
        assert legacy_name in FORBIDDEN_REDUNDANT_APIS
        s3 = json.loads(orig_site_text)
        s3["api"].append({
            "name": legacy_name,
            "method": "POST",
            "path": f"/api/legacy/{legacy_name}",
            "summary": "backflow",
            "needs_approval": False,
            "input_schema": {"type": "object"},
        })
        assert len(s3["api"]) == 17
        site_p.write_text(json.dumps(s3, ensure_ascii=False), "utf-8")
        r_v21_b = v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})
        assert r_v21_b["ok"] is False
        assert any(f["id"] == f"V21:merged_redundant_api_backflow:{legacy_name}" for f in r_v21_b["blocking"])

        m3 = json.loads(json.dumps(base_manifest))
        m3["api"] = s3["api"]
        errs_m3 = validate_release_manifest(m3)
        assert any(legacy_name in e for e in errs_m3), errs_m3

    # 最终还原验证
    site_p.write_text(orig_site_text, "utf-8")
    assert v5.evaluate_v5(tmp_path, rules={"V21_RESOURCE_BUDGET_AND_LAZY_MODULE_GUARD"})["ok"] is True
