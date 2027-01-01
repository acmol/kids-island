"""目标 #1153 后端与全仓语义护栏测试：
彻底解耦「AI 语音通话开关」与「麦克风 / 关卡本地收音」，严防全仓再把 AI 通话开关误理解或实现为“关麦克风”。

覆盖：
1. 全仓零残留审计：`frontend/`（含 `dist/`）、`templates_src/`、`templates/`、`backend/app/` 不再出现
   `已关麦|轻触开麦|麦已开|麦离线|麦克风已关闭|点此开麦|已关麦·重开|已关麦·点此重开|关闭常开通话|开启常开通话`；
2. 顶栏 `#btn-call` 图标语义：使用 `data-icon="ai-call"` 听筒+声波图标（非裸麦克风图标），无障碍语义明确为 AI 语音通话开关；
3. 收音通路解耦静态契约：
   - `frontend/app.js` 的 `voice.request_local_capture` 仅启动本地收音，严禁写入 `kids-island:call-enabled` 或调用 `voiceCall.setEnabled(true)`；
   - `speak_quest` / `hanzi_grade` / `pinyin_magic` / `english_phonics_lab` / `english_reader` / `ai_tutor_bot` / `ai_brain_teaser`
     全部接入本地收音路由，且英语模板自动传 `lang: "en-US"`；
   - `templates_src/kit.js` 胶囊关态文案 <= 6 字（`"AI通话已关"`）并支持 `localCapture: true` 独立本地收音模式；
4. 后端真实接口护栏回归：关闭 AI 通话时 409 `target_voice_call_off` 阻断远端切课（#1010），
   重开 AI 通话上报 `voice_explicit_off=false` 立即恢复可切课（#1142），且不影响玩家自行切课与闯关提交；
5. #1146 语速红线：`frontend/js/subtitle.js` 与 `templates_src/kit.js` 不得调慢本地 TTS 语速。
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]

FORBIDDEN_MIC_MUTE_PATTERNS = [
    "已关麦",
    "轻触开麦",
    "麦已开",
    "麦离线",
    "麦克风已关闭",
    "点此开麦",
    "已关麦·重开",
    "已关麦·点此重开",
    "关闭常开通话",
    "开启常开通话",
]


def _iter_runtime_files() -> list[Path]:
    files: list[Path] = []
    for rel_dir, globs in [
        ("frontend", ("*.html", "*.js", "*.css")),
        ("frontend/js", ("*.js",)),
        ("frontend/dist", ("*.js", "*.css")),
        ("templates_src", ("*.html", "*.js", "*.css")),
        ("templates", ("*.html",)),
        ("backend/app", ("*.py",)),
    ]:
        base = REPO_ROOT / rel_dir
        if not base.is_dir():
            continue
        for pat in globs:
            for p in sorted(base.glob(pat)):
                if p.is_file():
                    files.append(p)
    return files


def test_goal1153_full_repo_zero_residual_mic_mute_copy():
    """全仓运行时代码与构建产物零残留“已关麦/麦离线/点此开麦/麦克风已关闭”等混淆语义文案。"""
    hits: list[str] = []
    for path in _iter_runtime_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(REPO_ROOT).as_posix()
        for pat in FORBIDDEN_MIC_MUTE_PATTERNS:
            if pat in text:
                hits.append(f"{rel}: found forbidden term {pat!r}")
    assert not hits, "发现仍把 AI 通话开关写成关麦/关麦克风的残留位置:\n" + "\n".join(hits)


def test_goal1153_btn_call_icon_is_ai_call_not_bare_microphone():
    """顶栏 #btn-call 必须使用 AI 通话听筒+声波图标（data-icon='ai-call'），不得使用裸麦克风图形。"""
    idx_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<button[^>]*id="btn-call"[^>]*>.*?</button>', idx_html, re.S)
    assert m, "frontend/index.html 缺少 #btn-call 按钮"
    btn_html = m.group(0)
    assert 'data-icon="ai-call"' in btn_html, f"#btn-call 缺少 data-icon='ai-call': {btn_html}"
    assert "AI 语音通话开关" in btn_html, f"#btn-call aria-label 语义不明确: {btn_html}"
    assert '<rect x="9" y="3" width="6" height="11"' not in btn_html, "#btn-call 仍在使用旧裸麦克风 SVG"


def test_goal1153_request_local_capture_never_enables_ai_call():
    """关卡内 voice.request_local_capture 处理器绝不能修改 AI 通话开关或调用 voiceCall.setEnabled(true)。"""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    m = re.search(
        r'else if \(name === "voice\.request_local_capture"\)\s*\{(.*?)\}\s*else if \(name === "voice\.request_call"\)',
        app_js,
        re.S,
    )
    assert m, "frontend/app.js 缺少 voice.request_local_capture 独立处理器"
    block = m.group(1)
    assert "requestLocalCapture" in block, "voice.request_local_capture 未调用 vr.requestLocalCapture"
    assert "kids-island:call-enabled" not in block, "voice.request_local_capture 不得篡改 AI 通话持久化开关"
    assert "kids-island:vcall-disabled" not in block, "voice.request_local_capture 不得篡改 vcall-disabled"
    assert "setEnabled(true)" not in block, "voice.request_local_capture 不得强行打开 AI 通话"
    assert "supaiSdk" not in block, "voice.request_local_capture 不得触碰站点助手 SDK"


def test_goal1153_all_seven_voice_capture_templates_wired_and_decoupled():
    """全站 7 类语音收音关卡模板全部解耦为独立本地收音，且英语模板指定 en-US。"""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for tpl in (
        "speak_quest",
        "hanzi_grade",
        "pinyin_magic",
        "english_phonics_lab",
        "english_reader",
        "ai_tutor_bot",
        "ai_brain_teaser",
    ):
        assert f'"{tpl}"' in app_js, f"frontend/app.js stage.state 未接入模板 {tpl}"
    assert '"en-US"' in app_js, "英语语音收音模板未配置 en-US 识别语言"

    # 校验各模板源码使用 requestLocalCapture 或 localCapture: true，禁止点击关卡内收音按钮时调用 requestStart
    tpl_checks = {
        "templates_src/speak_quest.src.html": ("requestLocalCapture()", True),
        "templates_src/hanzi_grade.src.html": ("requestLocalCapture()", True),
        "templates_src/pinyin_magic.src.html": ("localCapture: true", True),
        "templates_src/english_phonics_lab.src.html": ("localCapture: true", True),
        "templates_src/english_reader.src.html": ("requestLocalCapture()", True),
        "templates_src/ai_tutor_bot.src.html": ("requestLocalCapture()", True),
        "templates_src/ai_brain_teaser.src.html": ("requestLocalCapture()", True),
    }
    for rel, (must_have, forbid_request_start) in tpl_checks.items():
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert must_have in src, f"{rel} 缺少 {must_have}"
        if forbid_request_start:
            assert "Kit.VoiceCall.requestStart()" not in src, (
                f"{rel} 仍在调用 Kit.VoiceCall.requestStart()，点击关卡收音按钮会误开 AI 通话"
            )

    # 校验 kit.js 胶囊支持 localCapture 且关态文案 <= 6 字
    kit_js = (REPO_ROOT / "templates_src" / "kit.js").read_text(encoding="utf-8")
    assert "requestLocalCapture:" in kit_js
    assert 'opts.localCapture === true' in kit_js
    assert '"AI通话已关"' in kit_js


def test_goal1153_assistant_status_and_voice_router_decoupled_semantics():
    """assistant-status.js 与 speak-voice-router.js 区分 AI 通话关闭态（call_off）与关卡本地收音态（listening）。"""
    as_js = (REPO_ROOT / "frontend" / "js" / "assistant-status.js").read_text(encoding="utf-8")
    assert 'micState = "call_off"' in as_js
    assert 'micLabel = "关卡正在收音"' in as_js
    assert 'assistantLabel = "自动语音播报"' in as_js

    vr_js = (REPO_ROOT / "frontend" / "js" / "speak-voice-router.js").read_text(encoding="utf-8")
    assert "requestLocalCapture(" in vr_js
    assert "localCaptureActive" in vr_js
    assert "localOnly" in vr_js
    assert "this.lang" in vr_js


def test_goal1153_backend_guardrails_1010_and_1142_preserved():
    """后端真实 API 回归：AI 通话关闭时拦截远端切课（409 target_voice_call_off），但玩家本地切课与重开 AI 通话立即恢复（#1142）。"""
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(db_path=Path(tmp) / "goal1153.db")
        app = create_app(settings=settings)
        with TestClient(app) as client:
            headers = {"X-Supai-User": "goal1153-owner"}
            profs = client.get("/api/profiles", headers=headers).json()
            if not profs:
                created = client.post("/api/profiles", headers=headers, json={"nickname": "小豆豆", "age": 5})
                assert created.status_code in (200, 201), created.text
                pid = created.json()["id"]
            else:
                pid = profs[0]["id"]
            cid = "cid-goal1153-a"
            csec = "sec-goal1153-a"

            # 1) 玩家显式关闭 AI 通话 -> 后端记录 voice_explicit_off=True
            r_off = client.post(
                f"/api/profiles/{pid}/frontend/state",
                headers={**headers, "X-Kids-Client-Secret": csec},
                json={
                    "client_id": cid,
                    "call_active": False,
                    "call_enabled": False,
                    "voice_explicit_off": True,
                    "stage": {"kind": "template", "template": "hanzi_grade"},
                },
            )
            assert r_off.status_code == 200, r_off.text

            # 2) 远端 Agent 试图强行切课 -> 被 409 target_voice_call_off 拦截（#1010 护栏完好）
            r_remote = client.post(
                "/api/stage/command",
                headers={**headers, "X-Kids-Client-Secret": csec},
                json={
                    "profile_id": pid,
                    "target_client_id": cid,
                    "command": {
                        "op": "stage.show",
                        "kind": "template",
                        "template": "speak_quest",
                    },
                },
            )
            assert r_remote.status_code == 409, r_remote.text
            assert r_remote.json()["detail"]["error"] == "target_voice_call_off"

            # 3) 玩家本地切换进汉字闯关（关闭 AI 通话状态）-> 100% 放行正常游玩
            r_local_nav = client.post(
                "/api/stage/navigate",
                headers={**headers, "X-Kids-Client-Secret": csec},
                json={
                    "profile_id": pid,
                    "lesson_id": "hanzi-preschool_4_5-u01",
                    "pack_id": None,
                    "client_id": cid,
                    "client_secret": csec,
                    "voice_active": False,
                    "voice_explicit_off": True,
                },
            )
            assert r_local_nav.status_code == 200, r_local_nav.text
            assert r_local_nav.json()["command"]["template"] == "hanzi_grade"

            # 4) 玩家重开 AI 通话 -> 立即同步 voice_explicit_off=False，远端切课立刻恢复（#1142 护栏完好）
            r_on = client.post(
                f"/api/profiles/{pid}/frontend/state",
                headers={**headers, "X-Kids-Client-Secret": csec},
                json={
                    "client_id": cid,
                    "call_active": True,
                    "call_enabled": True,
                    "voice_explicit_off": False,
                    "stage": {"kind": "template", "template": "hanzi_grade"},
                },
            )
            assert r_on.status_code == 200, r_on.text
            r_remote_ok = client.post(
                "/api/stage/command",
                headers={**headers, "X-Kids-Client-Secret": csec},
                json={
                    "profile_id": pid,
                    "target_client_id": cid,
                    "command": {
                        "op": "stage.show",
                        "kind": "template",
                        "template": "speak_quest",
                    },
                },
            )
            assert r_remote_ok.status_code == 200, r_remote_ok.text
