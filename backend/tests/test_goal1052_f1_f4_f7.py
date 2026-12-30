"""目标 #1052 后端与前端静态契约单测（覆盖 F1/F4/F7 + 纯样式 stage.eval 命令透传 + 反向变异防线）。"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.stage import parse_command

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_stage_eval_command_carries_keep_score_armed_flags():
    """F7-B：StageEval 命令必须允许并透传 keep_score_armed / auto_pure_style，避免前端异步覆写红框。"""
    cmd = parse_command(
        {
            "op": "stage.eval",
            "request_id": "eval-pure-1052",
            "code": "document.body.style.fontSize = '18px';",
            "readonly": False,
            "keep_score_armed": True,
            "auto_pure_style": True,
        },
        65536,
    )
    assert cmd["op"] == "stage.eval"
    assert cmd["keep_score_armed"] is True
    assert cmd["auto_pure_style"] is True


def test_agent_frontend_eval_pure_style_emits_keep_score_armed_on_stage_eval_event(tmp_path: Path):
    """F7-B：真实调用 /api/agent/frontend/eval 派发纯样式修改时，下发的 stage.eval 与 stage.demo_mode 均带 keep_score_armed=True。"""
    settings = Settings(
        db_path=tmp_path / "g1052_eval.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="test-1052-secret",
        allow_local_owner=True,
        ai_provider="director",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        profs_raw = client.get("/api/profiles").json()
        profs = profs_raw if isinstance(profs_raw, list) else profs_raw.get("profiles", [])
        if not profs:
            created = client.post("/api/profiles", json={"nickname": "测试小探险家", "age": 5})
            assert created.status_code in (200, 201), created.text
            pid = created.json()["id"]
        else:
            pid = profs[0]["id"]
        cid = "probe-g1052-unit"
        # 注册活跃客户端并进入关卡，避免 fast_fail
        nav = client.post(
            "/api/stage/navigate",
            json={"profile_id": pid, "lesson_id": "maze-g3-cond-01", "pack_id": "island", "client_id": cid},
        )
        assert nav.status_code == 200, nav.text
        client.post(
            f"/api/profiles/{pid}/bridge/sync",
            json={
                "client_id": cid,
                "visibility": "visible",
                "voice_active": True,
                "voice_explicit_off": False,
                "reason": "unit_1052",
                "snapshot": {"stage_kind": "template", "template": "block_maze"},
            },
        )
        # 订阅事件池后再发纯样式 eval（wait_ms=0 立即返回并落入 hub）
        before_events = client.get(f"/api/profiles/{pid}/stage/events?after=0&client_id={cid}").json()["events"]
        last_id = before_events[-1]["id"] if before_events else 0
        resp = client.post(
            "/api/agent/frontend/eval",
            json={
                "profile_id": pid,
                "client_id": cid,
                "code": "const p=document.getElementById('program'); if(p){p.style.borderRadius='14px';}",
                "wait_ms": 0,
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["auto_pure_style_keep_score"] is True
        assert body["keep_score_armed"] is True

        events = client.get(f"/api/profiles/{pid}/stage/events?after={last_id}&client_id={cid}").json()["events"]
        eval_cmds = [e["command"] for e in events if (e.get("command") or {}).get("op") == "stage.eval"]
        demo_cmds = [e["command"] for e in events if (e.get("command") or {}).get("op") == "stage.demo_mode"]
        assert len(eval_cmds) == 1 and eval_cmds[0].get("keep_score_armed") is True and eval_cmds[0].get("auto_pure_style") is True, eval_cmds
        assert len(demo_cmds) == 1 and demo_cmds[0].get("keep_score_armed") is True, demo_cmds


def test_f1_f4_f7_static_contracts_in_source():
    """静态源码契约核验：F1 必等 overlay-styles 就绪、F4 提示位于辅助按钮前且隐藏重复气泡、F7 角标流式置于 stage-view 前。"""
    app_js = (REPO_ROOT / "frontend/app.js").read_text("utf-8")
    assert "function ensureOverlayStylesLoaded()" in app_js
    assert "if (isOverlayStylesReady())" in app_js
    assert "function syncSubtitleMetaVisibility()" in app_js
    # 不得将 overlay-styles.js 静态导入首屏
    assert 'import "./js/overlay-styles.js"' not in app_js and "from './js/overlay-styles.js'" not in app_js

    sq_src = (REPO_ROOT / "templates_src/speak_quest.src.html").read_text("utf-8")
    assert "panel.append(micOrb, waveBars, bubble, note, Kit.h(\"div\", { class: \"sq-aux\" }" in sq_src
    assert "bubble.hidden = true;" in sq_src

    idx_html = (REPO_ROOT / "frontend/index.html").read_text("utf-8")
    assert idx_html.index('id="stage-taint-badge"') < idx_html.index('id="stage-view"')
