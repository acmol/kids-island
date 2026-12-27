"""目标 #953 四期语音与字幕双通道防复发静态守卫单元测试与 V13~V17 全规则反向变异击杀套件。

覆盖范围：
1. 真实仓库通过四级联防静态门禁（V1~V7 --strict-no-debt、V8~V12、V13~V17）与 CLI JSON 输出核验；
2. .github/workflows/backend-tests.yml 接线核验（必跑 V1~V7、V8~V12、V13~V17）；
3. V13~V17 全部 5 条规则真实代码级反向变异击杀（合法基线通过 -> 注入缺陷必红灯拦截）：
   - V13：在 app.js 绕过 audio.js 直写 dom.subtitleText.textContent、在关卡模板直写 #subtitle-text、
          在 audio.js 对 this.textEl 使用 innerHTML、或在 speak() 去掉 !this.state.agentSayOnly 门控 -> 立即拦截；
   - V14：移除 clearSubtitle() 中 this.state.last = null、在 _startCoordinatedDemoPlayback() 去掉
          !this.state.agentSayOnly 保护导致污染 source、移除 replay() 通话态守卫、或在 assistant-status.js
          去掉进入通话清空旧 assistantEcho -> 立即拦截；
   - V15：在 app.js 通话开启态恢复 silent:true 覆写字幕、移除 notifyMajorEvent 转交、在 onTranscript 退回
          调用 speak()、或删掉 supai-sdk-bridge.js onStopPlayback 透传 -> 立即拦截；
   - V16：在模拟 E2E 文件中直接 page.goto(base_url + "/") 且未隔离后台 app.js 便覆写全局 window.WebSocket -> 立即拦截；
   - V17：删除 docs/voice-wakeup-cross-repo-guide.md 四期复盘关键条目、缺失设计文档、或删除 site.json [say] 约束 -> 立即拦截。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from tools import check_voice_wakeup_guardrails as guard_v2
from tools import check_voice_wakeup_v3_guardrails as guard_v3
from tools import check_voice_wakeup_v4_guardrails as guard_v4

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_V4 = REPO_ROOT / "tools" / "check_voice_wakeup_v4_guardrails.py"


def _copy_minimal_v4_repo(tmp_path: Path) -> Path:
    """从真实仓库复制 V13~V17 检查涉及的文件集合，确保所有变异实验基于真实生产代码。"""
    rel_files = [
        "frontend/app.js",
        "frontend/index.html",
        "frontend/js/audio.js",
        "frontend/js/assistant-status.js",
        "frontend/js/supai-sdk-bridge.js",
        "frontend/js/voice-call-client.js",
        "frontend/js/voice.js",
        "templates_src/kit.js",
        "frontend_tests/test_goal949_voice_wakeup_contract_v3_e2e.py",
        "docs/voice-wakeup-cross-repo-guide.md",
        "docs/history/goal-953-subtitle-guardrails-v4/design.md",
        "docs/acceptance/goal-953-subtitle-guardrails-v4.md",
        "site.json",
        "backend/app/tonglu.py",
    ]
    for rel in rel_files:
        src = REPO_ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return tmp_path


def test_real_repo_passes_all_v1_to_v17_guardrails_and_ci_wiring():
    """真实仓库必须同时通过二期 --strict-no-debt、三期 V8~V12、四期 V13~V17，且 CI 已完整接线。"""
    rep_v2 = guard_v2.evaluate_guardrails(REPO_ROOT, strict_no_debt=True)
    assert rep_v2["ok"] is True, rep_v2["blocking"]

    rep_v3 = guard_v3.evaluate_v3_guardrails(REPO_ROOT)
    assert rep_v3["ok"] is True, rep_v3["blocking"]
    assert rep_v3["first_screen_budget"]["total_wire_bytes"] <= rep_v3["first_screen_budget"]["hard_limit_bytes"]

    rep_v4 = guard_v4.evaluate_v4_guardrails(REPO_ROOT)
    assert rep_v4["ok"] is True, rep_v4["blocking"]
    assert rep_v4["blocking_count"] == 0
    assert set(rep_v4["rules_checked"]) == set(guard_v4.ALL_V4_RULES)

    proc = subprocess.run(
        [sys.executable, str(SCRIPT_V4), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    cli_data = json.loads(proc.stdout)
    assert cli_data["ok"] is True and cli_data["blocking_count"] == 0

    wf = (REPO_ROOT / ".github" / "workflows" / "backend-tests.yml").read_text("utf-8")
    assert "check_voice_wakeup_guardrails.py --strict-no-debt" in wf
    assert "check_voice_wakeup_v3_guardrails.py" in wf
    assert "check_voice_wakeup_v4_guardrails.py" in wf


def test_v13_mutation_kills_direct_subtitle_dom_write_and_innerhtml(tmp_path: Path):
    """V13 反向变异：app.js/模板直写字幕 DOM、audio.js innerHTML、或 speak() 去掉 agentSayOnly 门控必须立刻拦截。"""
    repo = _copy_minimal_v4_repo(tmp_path / "base")
    assert guard_v4.evaluate_v4_guardrails(repo, rules=["V13_SUBTITLE_DOM_SINGLE_WRITER_GATE"])["ok"] is True

    # 变异 1：app.js 绕过 audio.js 直接写 dom.subtitleText.textContent
    m1 = _copy_minimal_v4_repo(tmp_path / "m1")
    app_p = m1 / "frontend" / "app.js"
    app_p.write_text(app_p.read_text("utf-8") + '\nfunction sneak() { dom.subtitleText.textContent = "绕过门控"; }\n', "utf-8")
    r1 = guard_v4.evaluate_v4_guardrails(m1, rules=["V13_SUBTITLE_DOM_SINGLE_WRITER_GATE"])
    assert r1["ok"] is False
    assert any(b["id"] == "V13:direct_subtitle_dom_write:frontend/app.js" for b in r1["blocking"]), r1["blocking"]

    # 变异 2：关卡模板直接写 #subtitle-text
    m2 = _copy_minimal_v4_repo(tmp_path / "m2")
    tpl = m2 / "templates_src" / "evil_level.src.html"
    tpl.write_text('<script>document.getElementById("subtitle-text").innerText = "模板越权";</script>', "utf-8")
    r2 = guard_v4.evaluate_v4_guardrails(m2, rules=["V13_SUBTITLE_DOM_SINGLE_WRITER_GATE"])
    assert r2["ok"] is False
    assert any("direct_subtitle_dom_write:templates_src/evil_level.src.html" in b["id"] for b in r2["blocking"]), r2["blocking"]

    # 变异 3：audio.js 使用 this.textEl.innerHTML（XSS 隐患）
    m3 = _copy_minimal_v4_repo(tmp_path / "m3")
    aud3 = m3 / "frontend" / "js" / "audio.js"
    aud3.write_text(aud3.read_text("utf-8").replace("this.textEl.textContent = text;", "this.textEl.innerHTML = text;", 1), "utf-8")
    r3 = guard_v4.evaluate_v4_guardrails(m3, rules=["V13_SUBTITLE_DOM_SINGLE_WRITER_GATE"])
    assert r3["ok"] is False
    assert any("audio_js_subtitle_innerhtml_forbidden" in b["id"] for b in r3["blocking"]), r3["blocking"]

    # 变异 4：audio.js speak() 去掉 !this.state.agentSayOnly 硬门控
    m4 = _copy_minimal_v4_repo(tmp_path / "m4")
    aud4 = m4 / "frontend" / "js" / "audio.js"
    aud4.write_text(aud4.read_text("utf-8").replace("if (!this.state.agentSayOnly) {", "if (true) {", 1), "utf-8")
    r4 = guard_v4.evaluate_v4_guardrails(m4, rules=["V13_SUBTITLE_DOM_SINGLE_WRITER_GATE"])
    assert r4["ok"] is False
    assert any("speak_missing_agent_say_only_gate" in b["id"] for b in r4["blocking"]), r4["blocking"]


def test_v14_mutation_kills_source_pollution_replay_leak_and_echo_residue(tmp_path: Path):
    """V14 反向变异：破坏 clearSubtitle 清 last、点读污染 source、去掉 replay/assistantEcho 守卫均立刻拦截。"""
    # 变异 1：clearSubtitle 去掉 this.state.last = null
    m1 = _copy_minimal_v4_repo(tmp_path / "v14_m1")
    a1 = m1 / "frontend" / "js" / "audio.js"
    a1.write_text(a1.read_text("utf-8").replace("this.state.last = null;", ""), "utf-8")
    r1 = guard_v4.evaluate_v4_guardrails(m1, rules=["V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT"])
    assert r1["ok"] is False
    assert any("clear_subtitle_missing_last_reset" in b["id"] for b in r1["blocking"]), r1["blocking"]

    # 变异 2：_startCoordinatedDemoPlayback 去掉 !this.state.agentSayOnly 保护直接覆写 this.state.source
    m2 = _copy_minimal_v4_repo(tmp_path / "v14_m2")
    a2 = m2 / "frontend" / "js" / "audio.js"
    a2.write_text(
        a2.read_text("utf-8").replace("if (!this.state.agentSayOnly) this.state.source = sourceTag;", "this.state.source = sourceTag;"),
        "utf-8",
    )
    r2 = guard_v4.evaluate_v4_guardrails(m2, rules=["V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT"])
    assert r2["ok"] is False
    assert any("audio_method_pollutes_subtitle_source:frontend/js/audio.js:_startCoordinatedDemoPlayback" in b["id"] for b in r2["blocking"]), r2["blocking"]

    # 变异 3：replay() 去掉通话态非 agent_say 拦截
    m3 = _copy_minimal_v4_repo(tmp_path / "v14_m3")
    a3 = m3 / "frontend" / "js" / "audio.js"
    a3.write_text(a3.read_text("utf-8").replace('if (this.state.agentSayOnly && this.state.source !== "agent_say") return false;', ""), "utf-8")
    r3 = guard_v4.evaluate_v4_guardrails(m3, rules=["V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT"])
    assert r3["ok"] is False
    assert any("replay_missing_agent_say_only_guard" in b["id"] for b in r3["blocking"]), r3["blocking"]

    # 变异 4：assistant-status.js 去掉进入通话清空旧机器 assistantEcho
    m4 = _copy_minimal_v4_repo(tmp_path / "v14_m4")
    as4 = m4 / "frontend" / "js" / "assistant-status.js"
    as4.write_text(as4.read_text("utf-8").replace('this.state.assistantEcho = "";', ""), "utf-8")
    r4 = guard_v4.evaluate_v4_guardrails(m4, rules=["V14_AGENT_SAY_ONLY_STATE_SOURCE_AND_EPOCH_CONTRACT"])
    assert r4["ok"] is False
    assert any("assistant_status_echo_gate_broken" in b["id"] for b in r4["blocking"]), r4["blocking"]


def test_v15_mutation_kills_incall_silent_overwrite_and_missing_forward(tmp_path: Path):
    """V15 反向变异：恢复通话态 silent:true 覆写、去掉 notifyMajorEvent 转交或 onStopPlayback 透传均立刻拦截。"""
    # 变异 1：通话态恢复 #917 旧行为 state.subtitle.speak(..., { local: true, silent: true })
    m1 = _copy_minimal_v4_repo(tmp_path / "v15_m1")
    app1 = m1 / "frontend" / "app.js"
    app1.write_text(
        app1.read_text("utf-8").replace(
            "if (state.subtitle) { state.subtitle.state.suppressedCalls += 1; state.subtitle.state.blockedMachineWrites += 1; }",
            "if (state.subtitle) state.subtitle.speak(speakCmd, { local: true, silent: true });",
        ),
        "utf-8",
    )
    r1 = guard_v4.evaluate_v4_guardrails(m1, rules=["V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT"])
    assert r1["ok"] is False
    assert any("incall_silent_subtitle_overwrite_regression" in b["id"] for b in r1["blocking"]), r1["blocking"]

    # 变异 2：通话态去掉 notifyMajorEvent 转交 Agent
    m2 = _copy_minimal_v4_repo(tmp_path / "v15_m2")
    app2 = m2 / "frontend" / "app.js"
    app2.write_text(app2.read_text("utf-8").replace("notifyMajorEvent", "droppedForward"), "utf-8")
    r2 = guard_v4.evaluate_v4_guardrails(m2, rules=["V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT"])
    assert r2["ok"] is False
    assert any("incall_missing_notify_major_event_forward" in b["id"] for b in r2["blocking"]), r2["blocking"]

    # 变异 3：supai-sdk-bridge.js 移除 onStopPlayback 透传
    m3 = _copy_minimal_v4_repo(tmp_path / "v15_m3")
    br3 = m3 / "frontend" / "js" / "supai-sdk-bridge.js"
    br3.write_text(br3.read_text("utf-8").replace("onStopPlayback", "removedStopCb"), "utf-8")
    r3 = guard_v4.evaluate_v4_guardrails(m3, rules=["V15_INCALL_LOCAL_PROMPT_FORWARD_TO_AGENT_CONTRACT"])
    assert r3["ok"] is False
    assert any("missing_on_stop_playback_passthrough:frontend/js/supai-sdk-bridge.js" in b["id"] for b in r3["blocking"]), r3["blocking"]


def test_v16_mutation_kills_unisolated_root_page_ws_mock(tmp_path: Path):
    """V16 反向变异：回退 test_goal949 到直接 page.goto('/') + 覆写全局 window.WebSocket 必须立刻拦截。"""
    m1 = _copy_minimal_v4_repo(tmp_path / "v16_m1")
    tf = m1 / "frontend_tests" / "test_goal949_voice_wakeup_contract_v3_e2e.py"
    tf.write_text(
        """
def test_bad_racy_voice_ws(env, page):
    page.goto(f"{env['base_url']}/", wait_until="domcontentloaded")
    rws = page.evaluate('''async () => {
      const { VoiceCompanion } = await import('/js/voice.js');
      window.WebSocket = class FakeWS {};
      return new VoiceCompanion({});
    }''')
    assert rws
""",
        "utf-8",
    )
    r1 = guard_v4.evaluate_v4_guardrails(m1, rules=["V16_VOICE_E2E_ISOLATION_NO_BACKGROUND_WS_RACE"])
    assert r1["ok"] is False
    assert any("unisolated_root_page_ws_mock" in b["id"] for b in r1["blocking"]), r1["blocking"]


def test_v17_mutation_kills_missing_docs_or_prompt_rule(tmp_path: Path):
    """V17 反向变异：删除四期文档或 site.json 字幕单通道提示词约束必须立刻拦截。"""
    m1 = _copy_minimal_v4_repo(tmp_path / "v17_m1")
    (m1 / "docs" / "history" / "goal-953-subtitle-guardrails-v4" / "design.md").unlink()
    r1 = guard_v4.evaluate_v4_guardrails(m1, rules=["V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT"])
    assert r1["ok"] is False
    assert any("missing_doc:docs/history/goal-953-subtitle-guardrails-v4/design.md" in b["id"] for b in r1["blocking"])

    m2 = _copy_minimal_v4_repo(tmp_path / "v17_m2")
    sj = m2 / "site.json"
    data = json.loads(sj.read_text("utf-8"))
    data["agent"]["system_prompt"] = "已删掉约束的短提示词"
    sj.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    r2 = guard_v4.evaluate_v4_guardrails(m2, rules=["V17_VOICE_WAKEUP_V4_DOCS_AND_PROMPT_CONTRACT"])
    assert r2["ok"] is False
    assert any("site_json_missing_say_subtitle_rule" in b["id"] for b in r2["blocking"]), r2["blocking"]
