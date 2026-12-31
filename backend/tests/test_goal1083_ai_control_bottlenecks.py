"""目标 #1083 后端专项回归、安全与反向变异测试：
1. P0-1：click_stage_action 支持 actions[] 批量顺序点击（步间间隔/遇错与通关早停）+ compact=true 严格 <900B UTF-8 裁剪，100% 向后兼容旧单步入参；
2. P0-2：frontend/state 透传 voice_explicit_off 与后端 strict_explicit 门禁对齐，显式关麦 409、未显式关麦允许点击、前端拦截即时回执防超时黑洞；
3. P1-6：GET /api/agent/lessons 同时支持 query（等价 q）与 template 筛选，site.json Schema 完整；
4. P2-7：三处 system_prompt 字节一致、<= 3250 零告警预算、站内陪玩/测试不误拒且保留防冒充/防误发布安全红线；
5. 安全验证：跨 owner 越权调用批量 interact / 回执提交 / 补查全部 404，actions 超长/空项 422，发布包权限守卫通过。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools import check_voice_wakeup_v5_guardrails as v5
from tools.build_site_zip import build_manifest, validate_release_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
OWNER_A = {"X-Supai-User": "owner_1083_a"}
OWNER_B = {"X-Supai-User": "owner_1083_b"}


def _mk_client(tmp_path: Path) -> TestClient:
    app = create_app(
        Settings(
            db_path=tmp_path / "goal1083.db",
            courses_dir=REPO_ROOT / "courses",
            templates_dir=REPO_ROOT / "templates",
            media_dir=REPO_ROOT / "media",
            frontend_dir=REPO_ROOT / "frontend",
            secret="sec-1083",
            allow_local_owner=False,
            ai_provider="none",
        )
    )
    return TestClient(app)


def _mk_profile(client: TestClient, headers: dict[str, str], nickname: str) -> int:
    r = client.post("/api/profiles", json={"nickname": nickname}, headers=headers)
    assert r.status_code in (200, 201), r.text
    return int(r.json()["id"])


def test_p0_1_batch_click_and_compact_under_900_bytes_and_backward_compat(tmp_path: Path):
    """P0-1：验证批量点击、极端载荷 compact<900B 硬裁剪、单步向后兼容、空/超限 422 与跨 owner 越权 404。"""
    client = _mk_client(tmp_path)
    pid_a = _mk_profile(client, OWNER_A, "甲宝")
    pid_b = _mk_profile(client, OWNER_B, "乙宝")
    assert pid_a != pid_b

    client.post(
        "/api/stage/navigate",
        json={"profile_id": pid_a, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=OWNER_A,
    )
    client.post(
        f"/api/profiles/{pid_a}/frontend/state",
        json={
            "client_id": "tab-1083-a",
            "visibility": "visible",
            "call_active": False,
            "call_enabled": True,
            "voice_explicit_off": False,
            "stage": {"kind": "template", "template": "classify_lab"},
        },
        headers=OWNER_A,
    )

    # 1. 空 actions / 无目标 / 空字符串项 / 超 20 步 -> 422
    assert client.post("/api/agent/stage/interact", json={"profile_id": pid_a, "actions": []}, headers=OWNER_A).status_code == 422
    assert client.post("/api/agent/stage/interact", json={"profile_id": pid_a, "actions": [""]}, headers=OWNER_A).status_code == 422
    assert client.post("/api/agent/stage/interact", json={"profile_id": pid_a, "actions": [{}]}, headers=OWNER_A).status_code == 422
    assert client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid_a, "actions": [{"index": 1}] * 21},
        headers=OWNER_A,
    ).status_code == 422

    # 2. 批量点击 + compact=true（模拟超大 next_actions + 长 stage_context + 12 步，仍严格 < 900 字节 UTF-8）
    def _sim_heavy_batch():
        time.sleep(0.08)
        evs = client.get(f"/api/profiles/{pid_a}/stage/events", headers=OWNER_A).json()["events"]
        interacts = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.interact"]
        assert interacts and isinstance(interacts[-1].get("actions"), list)
        rid = interacts[-1]["request_id"]
        client.post(
            f"/api/profiles/{pid_a}/frontend/interact/result",
            json={
                "request_id": rid,
                "client_id": "tab-1083-a",
                "ok": True,
                "matched": True,
                "scope": "stage",
                "clicked_label": "最终确认提交按钮非常长文案",
                "cleared": True,
                "stopped_reason": "lesson_cleared",
                "steps": [
                    {"step": i, "ok": True, "matched": True, "clicked_label": f"第{i}步超长选项按钮文案测试"}
                    for i in range(1, 13)
                ],
                "next_actions": [
                    {
                        "action_id": f"very-long-action-id-number-{i:02d}",
                        "label": f"非常非常长的选项按钮文字内容第{i}项",
                        "role": "option",
                        "scope": "stage",
                        "disabled": False,
                        "keywords": [f"关键词{i}", f"同义词{i}", f"语音词{i}"],
                    }
                    for i in range(1, 20)
                ],
                "stage_context": {
                    "template": "idiom_vocab_arena",
                    "prompt": "这是一段非常非常长的题目描述提示语用来测试极简回包字节预算硬裁剪是否能够确保严格小于900字节" * 3,
                    "phase": "step_3_meaning",
                    "round": "3/4",
                },
            },
            headers=OWNER_A,
        )

    th = threading.Thread(target=_sim_heavy_batch, daemon=True)
    th.start()
    r_compact = client.post(
        "/api/agent/stage/interact",
        json={
            "profile_id": pid_a,
            "actions": ["choice-1", {"label": "会飞的"}, {"index": 2}],
            "step_delay_ms": 80,
            "compact": True,
            "wait_ms": 3000,
        },
        headers=OWNER_A,
    )
    th.join(timeout=3)
    assert r_compact.status_code == 200, r_compact.text
    d_c = r_compact.json()
    raw_bytes = len(json.dumps(d_c, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert raw_bytes < 900, f"compact 回包超出 900 字节硬上限: {raw_bytes}B -> {d_c}"
    assert d_c["ok"] is True and d_c["ack"] is True and d_c["matched"] is True
    assert d_c["cleared"] is True and d_c["tainted"] is False
    assert d_c["stop"] == "lesson_cleared"

    # 3. 向后兼容：单步且 compact=False 返回完整旧字段（request_id/status/game_session/tainted_by_ai/next_actions）
    def _sim_legacy_single():
        time.sleep(0.08)
        evs = client.get(f"/api/profiles/{pid_a}/stage/events", headers=OWNER_A).json()["events"]
        rid = [e["command"] for e in evs if e.get("command", {}).get("op") == "stage.interact"][-1]["request_id"]
        client.post(
            f"/api/profiles/{pid_a}/frontend/interact/result",
            json={
                "request_id": rid,
                "client_id": "tab-1083-a",
                "ok": True,
                "matched": True,
                "scope": "stage",
                "clicked_label": "会飞的",
                "next_actions": [{"action_id": "label-walker", "label": "地上走的", "role": "option", "scope": "stage"}],
            },
            headers=OWNER_A,
        )

    th2 = threading.Thread(target=_sim_legacy_single, daemon=True)
    th2.start()
    r_leg = client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid_a, "label": "会飞的", "wait_ms": 2000},
        headers=OWNER_A,
    )
    th2.join(timeout=3)
    assert r_leg.status_code == 200
    d_l = r_leg.json()
    assert d_l["status"] == "done" and d_l["ack"] is True and d_l["clicked_label"] == "会飞的"
    assert d_l["tainted_by_ai"] is False and "game_session" in d_l and isinstance(d_l["next_actions"], list)

    # 4. 安全验证：Owner B 跨用户越权触发批量点击与回传结果一律 404
    assert client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid_a, "actions": [{"label": "会飞的"}], "compact": True, "wait_ms": 0},
        headers=OWNER_B,
    ).status_code == 404
    assert client.post(
        f"/api/profiles/{pid_a}/frontend/interact/result",
        json={"request_id": d_l["request_id"], "client_id": "evil", "ok": True, "matched": True, "steps": [{"step": 1, "ok": True}]},
        headers=OWNER_B,
    ).status_code == 404


def test_p0_2_non_voice_text_interact_vs_explicit_voice_off(tmp_path: Path):
    """P0-2：未显式关麦（voice_explicit_off=False, call_active=False）允许 interact；显式关麦（voice_explicit_off=True）返回 409。"""
    client = _mk_client(tmp_path)
    pid = _mk_profile(client, OWNER_A, "纯文字宝")
    # 未连麦但未显式关麦 -> 允许下发 stage.interact
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-text-1",
            "visibility": "visible",
            "call_active": False,
            "call_enabled": True,
            "voice_explicit_off": False,
            "stage": {"kind": "template", "template": "count_bond"},
        },
        headers=OWNER_A,
    )
    r_ok = client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid, "client_id": "tab-text-1", "index": 1, "compact": True, "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_ok.status_code == 200, r_ok.text

    # 切换为显式关麦 -> 严格 409 target_voice_call_off
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={
            "client_id": "tab-text-1",
            "visibility": "visible",
            "call_active": False,
            "call_enabled": False,
            "voice_explicit_off": True,
            "stage": {"kind": "template", "template": "count_bond"},
        },
        headers=OWNER_A,
    )
    r_409 = client.post(
        "/api/agent/stage/interact",
        json={"profile_id": pid, "client_id": "tab-text-1", "index": 1, "compact": True, "wait_ms": 0},
        headers=OWNER_A,
    )
    assert r_409.status_code == 409
    assert r_409.json()["detail"]["error"] == "target_voice_call_off"


def test_p1_6_list_lessons_query_template_and_schema_and_p2_7_prompt(tmp_path: Path):
    """P1-6 & P2-7：list_lessons 支持 query/q/template 且 Schema 完整；三处 system_prompt 一致、<=3250 零告警且明确放行站内游玩/测试。"""
    client = _mk_client(tmp_path)
    pid = _mk_profile(client, OWNER_A, "检索宝")

    r_q = client.get("/api/agent/lessons", params={"profile_id": pid, "q": "彩虹"}, headers=OWNER_A)
    r_query = client.get("/api/agent/lessons", params={"profile_id": pid, "query": "彩虹"}, headers=OWNER_A)
    assert r_q.status_code == 200 and r_query.status_code == 200
    assert [x["id"] for x in r_q.json()["lessons"]] == [x["id"] for x in r_query.json()["lessons"]]
    assert len(r_query.json()["lessons"]) >= 1

    r_tpl = client.get("/api/agent/lessons", params={"profile_id": pid, "template": "idiom_vocab_arena", "limit": 10}, headers=OWNER_A)
    assert r_tpl.status_code == 200
    tpl_items = r_tpl.json()["lessons"]
    assert len(tpl_items) >= 5
    assert all(it["template"] == "idiom_vocab_arena" for it in tpl_items)

    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    api_map = {a["name"]: a for a in site["api"]}
    ll_props = api_map["list_lessons"]["input_schema"]["properties"]
    assert "query" in ll_props and "q" in ll_props and "template" in ll_props

    # 目标 #1086 已将 click_stage_action 迁移为前端 SDK 直连动作（零慢队列），此处核验前端 SDK 通道完整承接批量 actions[] 与 <900B compact
    assert "click_stage_action" not in api_map
    sdk_actions_src = (REPO_ROOT / "frontend/js/sdk-actions.js").read_text("utf-8")
    vsb_src = (REPO_ROOT / "frontend/js/voice-stage-bridge.js").read_text("utf-8")
    assert "formatCompactInteractResult" in sdk_actions_src and "runStageInteract" in sdk_actions_src
    assert "p.actions" in vsb_src and "stop_on_clear" in vsb_src and "TextEncoder" in vsb_src

    # P2-7：三处一致、零预算告警、明确站内陪玩/测试不误拒且保留防冒充/防发布安全红线
    p1 = site["agent"]["system_prompt"]
    p2 = site["site_agent"]["system_prompt"]
    assert p1 == p2 == SITE_AGENT_SYSTEM_PROMPT
    assert len(p1) <= 3250, f"超出 3250 零告警预算: {len(p1)}"
    assert "测试/试试这关" in p1 and "勿误拒" in p1
    assert "'actions'" in p1 and "'compact':true" in p1
    assert "publish_site" in p1 and "viewer_is_site_owner_or_admin === true" in p1

    rep = v5.evaluate_v5(REPO_ROOT)
    assert rep["ok"] is True and rep["warnings"] == [], rep
    manifest = build_manifest(image="ghcr.io/acmol/kids-island-backend:test-1083", mode="full")
    assert validate_release_manifest(manifest) == []
    zpath = write_zip(manifest, tmp_path / "goal1083.zip")
    zrep = verify_zip_bundle(zpath)
    assert zrep["ok"] is True, zrep
