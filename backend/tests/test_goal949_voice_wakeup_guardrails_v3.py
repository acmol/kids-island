"""目标 #949 三期语音唤醒与首屏预算防复发静态守卫单元测试与 V8~V12 全规则反向变异击杀套件。

覆盖范围：
1. 真实仓库通过二期守卫 --strict-no-debt（历史 9 项基线债彻底归零）与三期守卫 V8~V12 全绿；
2. V8~V12 全部 5 条规则真实代码级反向变异击杀（合法态通过 -> 注入缺陷必红灯阻断）：
   - V8：在 voice.js 注入 ws.onopen 假绿灯、移除 ready/error 帧处理或移除 401->auth_expired 分类 -> 立即拦截；
   - V9：在 app.js 静态 import 懒加载模块 speak-voice-router.js，或注入不可压缩负载撑爆 154KB 静态壳预算 -> 立即拦截；
   - V10：移除 AudioArbiter 看门狗超时释放、移除 UplinkGate 空 reasons 强制恢复或移除 app.js pagehide 释放 -> 立即拦截；
   - V11：破坏 CONNECTED_VOICE_STATES 与 SDK_CONNECTED_STATES 对齐、删除 audio_suspended/no_audio 降级映射或破坏 hello 标准帧 -> 立即拦截；
   - V12：在 voice_wakeup_baseline.json 回填未清债务，或删除跨仓文档三期关键条目 -> 立即拦截；
3. 首屏静态预算测量输出结构完整、CLI 退出码/JSON 输出与 backend-tests.yml 双层 CI 接线核验。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from tools import check_voice_wakeup_guardrails as guard_v2
from tools import check_voice_wakeup_v3_guardrails as guard_v3

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_V2 = REPO_ROOT / "tools" / "check_voice_wakeup_guardrails.py"
SCRIPT_V3 = REPO_ROOT / "tools" / "check_voice_wakeup_v3_guardrails.py"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_v3_mini_repo(tmp_path: Path) -> Path:
    """构造满足 V8~V12 全部要求的最小完整模拟仓库。"""
    _write(tmp_path / "frontend" / "index.html", "<!doctype html><html><body><div id='app'></div></body></html>")
    _write(tmp_path / "frontend" / "styles.css", "body { margin: 0; }\n")
    _write(
        tmp_path / "frontend" / "app.js",
        """
import { VoiceCompanion } from "./js/voice.js";
import { VoiceCallClient } from "./js/voice-call-client.js";
import { SupaiSdkBridge } from "./js/supai-sdk-bridge.js";
import { AudioArbiter } from "./js/audio-arbiter.js";

function setup(state) {
  state.uplinkGate.acquire("web_tts", "local_speech_start");
  state.uplinkGate.release("web_tts", "web_tts_end");
  window.addEventListener("pagehide", () => {
    state.uplinkGate.release("web_tts", "pagehide");
  });
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "voice.js",
        """
export class VoiceCompanion {
  async probeAndConnect() {
    const res = await fetch("/_supai/voice-call/info");
    if (!res.ok) {
      if (res.status === 401) { this.state.mode = "auth_expired"; return; }
      if (res.status === 403) { this.state.mode = "voice_error"; return; }
    }
    const ws = new WebSocket("wss://example.test/_supai/voice-call/ws");
    ws.onopen = () => {
      ws.send(JSON.stringify({
        type: "hello",
        ticket: "tk",
        client_source: "site_sdk",
        audio: { format: "pcm_s16le", rate: 16000 },
        tts: { formats: ["pcm_s16le"] },
      }));
      this.state.callActive = false;
      this.state.mode = "connecting";
    };
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "ready") { this.state.callActive = true; this.state.mode = "tonglu_vcall"; }
      else if (msg.type === "error") { this.state.callActive = false; this.state.mode = "voice_error"; }
    };
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "voice-call-client.js",
        """
const SDK_CONNECTED_STATES = new Set(["listening", "connected", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);
export function buildVoiceCallHelloFrame({ ticket } = {}) {
  return { type: "hello", ticket, client_source: "site_sdk", audio: { format: "pcm_s16le", rate: 16000 }, tts: { formats: ["pcm_s16le"] } };
}
export function mapSdkVoiceStateToCallState(s) {
  if (s.audioSuspended) return { status: "audio_suspended" };
  if (s.uplinkStalled) return { status: "no_audio" };
  if (s.slowConnect) return { status: "slow_connect" };
  return { status: "connected" };
}
export class VoiceCallClient {}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "supai-sdk-bridge.js",
        """
const CONNECTED_VOICE_STATES = new Set(["listening", "connected", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);
export class UplinkGate {
  reconcile(trigger) {
    const actual = this.isActuallyPaused();
    if (this.reasons.size > 0) {
      this.applyUplinkPause(true, trigger);
    } else if (this.paused || actual === true) {
      this.applyUplinkPause(false, trigger);
    }
  }
}
export class SupaiSdkBridge {
  getAudioDiagnostics() { return this.sdk.getAudioDiagnostics(); }
  _pollVoiceHealth() {
    const diag = this.getAudioDiagnostics();
    const eng = diag.engine;
    return { a: diag.audioSuspended, c: eng.ctxState, u: eng.uplinkFrames, p: diag.uplinkPaused };
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "audio-arbiter.js",
        """
export class AudioArbiter {
  requestLocalSpeech() {
    this._watchdogTimer = setTimeout(() => {
      this._finalizeLocalSpeech(1, "watchdog_timeout", { callStopHook: true });
    }, 12000);
  }
  _finalizeLocalSpeech() {}
}
""",
    )
    _write(
        tmp_path / "tools" / "voice_wakeup_baseline.json",
        json.dumps({"schema_version": 1, "goal": "#949", "rules": {}}, ensure_ascii=False),
    )
    _write(
        tmp_path / "docs" / "voice-wakeup-cross-repo-guide.md",
        "#947 #949 51094521f33f activity_pause SupaiNativeAudio trackReadyState "
        "uplink_stalled_midcall 160 KB auth_expired check_voice_wakeup_v3_guardrails.py\n",
    )
    _write(tmp_path / "docs" / "history" / "goal-949-voice-wakeup-guardrails-v3" / "design.md", "# 949 design\n")
    _write(tmp_path / "docs" / "acceptance" / "goal-949-voice-wakeup-guardrails-v3.md", "# 949 acceptance\n")
    return tmp_path


def test_real_repo_passes_v2_strict_zero_debt_and_v3_all_rules() -> None:
    """真实仓库同时通过二期 --strict-no-debt 严格零债务与三期 V8~V12 全规则检查。"""
    v2 = guard_v2.evaluate_guardrails(REPO_ROOT, strict_no_debt=True)
    assert v2["ok"] is True, f"二期守卫严格模式仍有未清违规：{v2['blocking']}"
    assert v2["summary"]["blocking_count"] == 0

    v3 = guard_v3.evaluate_v3_guardrails(REPO_ROOT)
    assert v3["ok"] is True, f"三期守卫 V8~V12 存在阻断项：{v3['blocking']}"
    assert v3["blocking_count"] == 0
    assert set(v3["rules_checked"]) == set(guard_v3.ALL_V3_RULES)

    budget = v3["first_screen_budget"]
    assert budget is not None
    assert budget["total_wire_bytes"] <= budget["hard_limit_bytes"], budget
    assert budget["forbidden_static_imports"] == []


def test_mutation_v8_voice_js_fake_live_missing_ready_and_missing_401_killed(tmp_path: Path) -> None:
    """反向变异 V8：回退 voice.js 为 ws.onopen 假绿灯、删掉 ready/error 处理与 401 分类 -> 4 项违规全部拦截。"""
    repo = _make_clean_v3_mini_repo(tmp_path / "m_v8")
    assert guard_v3.evaluate_v3_guardrails(repo)["ok"] is True

    _write(
        repo / "frontend" / "js" / "voice.js",
        """
export class VoiceCompanion {
  async probeAndConnect() {
    const res = await fetch("/_supai/voice-call/info");
    if (!res.ok) { this.state.mode = res.status === 403 ? "voice_error" : "local_fallback"; return; }
    const ws = new WebSocket("wss://example.test/_supai/voice-call/ws");
    ws.onopen = () => {
      ws.send(JSON.stringify({
        type: "hello", ticket: "tk", client_source: "site_sdk",
        audio: { format: "pcm_s16le", rate: 16000 }, tts: { formats: ["pcm_s16le"] },
      }));
      this.state.callActive = true;
      this.state.mode = "tonglu_vcall";
    };
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "transcript") this.onTranscript(msg.text);
    };
  }
}
""",
    )
    res = guard_v3.evaluate_v3_guardrails(repo, rules=("V8_VOICE_JS_NO_ONOPEN_FAKE_LIVE_AND_401_CLASSIFY",))
    assert res["ok"] is False
    ids = {x["id"] for x in res["blocking"]}
    assert "V8:voice_js_onopen_fake_live:frontend/js/voice.js" in ids
    assert "V8:voice_js_missing_ready_handler:frontend/js/voice.js" in ids
    assert "V8:voice_js_missing_error_handler:frontend/js/voice.js" in ids
    assert "V8:voice_js_missing_401_auth_expired:frontend/js/voice.js" in ids


def test_mutation_v9_first_screen_budget_overflow_and_lazy_import_leak_killed(tmp_path: Path) -> None:
    """反向变异 V9：首屏静态 import 懒加载模块 + 不可压缩大文件撑爆 154KB 静态预算 -> 立即红灯击杀。"""
    repo = _make_clean_v3_mini_repo(tmp_path / "m_v9")
    _write(repo / "frontend" / "js" / "speak-voice-router.js", "export const x = 1;\n")
    (repo / "frontend" / "fonts").mkdir(parents=True, exist_ok=True)
    # 写入 160 KB 不可压缩伪随机 woff2 撑爆 154 KB 硬上限
    (repo / "frontend" / "fonts" / "kids-shell.woff2").write_bytes(os.urandom(160 * 1024))
    app_js = repo / "frontend" / "app.js"
    app_js.write_text('import "./js/speak-voice-router.js";\n' + app_js.read_text("utf-8"), encoding="utf-8")

    res = guard_v3.evaluate_v3_guardrails(repo, rules=("V9_FIRST_SCREEN_WIRE_BUDGET_STATIC_GUARD",))
    assert res["ok"] is False
    ids = {x["id"] for x in res["blocking"]}
    assert "V9:forbidden_first_screen_static_import:js/speak-voice-router.js" in ids
    assert "V9:first_screen_shell_wire_budget_exceeded:frontend" in ids


def test_mutation_v10_uplink_gate_and_watchdog_removal_killed(tmp_path: Path) -> None:
    """反向变异 V10：删除 AudioArbiter 看门狗、UplinkGate 空 reasons 恢复、app.js pagehide 释放 -> 全部拦截。"""
    repo = _make_clean_v3_mini_repo(tmp_path / "m_v10")
    _write(repo / "frontend" / "js" / "audio-arbiter.js", "export class AudioArbiter { requestLocalSpeech() { return true; } }\n")
    _write(
        repo / "frontend" / "js" / "supai-sdk-bridge.js",
        """
const CONNECTED_VOICE_STATES = new Set(["listening", "user_speaking"]);
export class UplinkGate {
  reconcile(trigger) {
    if (this.reasons.size > 0) this.applyUplinkPause(true, trigger);
  }
}
""",
    )
    _write(
        repo / "frontend" / "app.js",
        'function setup(state) { state.uplinkGate.acquire("web_tts", "start"); }\n',
    )

    res = guard_v3.evaluate_v3_guardrails(repo, rules=("V10_UPLINK_GATE_AND_AUDIO_ARBITER_WATCHDOG_CONTRACT",))
    assert res["ok"] is False
    ids = {x["id"] for x in res["blocking"]}
    assert "V10:arbiter_missing_watchdog_release:frontend/js/audio-arbiter.js" in ids
    assert "V10:uplink_gate_missing_forced_resume:frontend/js/supai-sdk-bridge.js" in ids
    assert "V10:app_missing_uplink_gate_release_pair:frontend/app.js" in ids


def test_mutation_v11_cross_repo_protocol_drift_killed(tmp_path: Path) -> None:
    """反向变异 V11：破坏状态集合一致、删掉 audio_suspended 映射、破坏标准 hello 帧与诊断字段 -> 全部拦截。"""
    repo = _make_clean_v3_mini_repo(tmp_path / "m_v11")
    _write(
        repo / "frontend" / "js" / "voice-call-client.js",
        """
const SDK_CONNECTED_STATES = new Set(["listening", "connected"]);
export function buildVoiceCallHelloFrame({ ticket } = {}) {
  return { type: "hello", ticket };
}
export function mapSdkVoiceStateToCallState(s) {
  return { status: "connected" };
}
""",
    )
    _write(
        repo / "frontend" / "js" / "supai-sdk-bridge.js",
        """
const CONNECTED_VOICE_STATES = new Set(["listening", "connected", "user_speaking"]);
export class SupaiSdkBridge {}
""",
    )

    res = guard_v3.evaluate_v3_guardrails(repo, rules=("V11_CROSS_REPO_VOICE_PROTOCOL_CONTRACT",))
    assert res["ok"] is False
    ids = {x["id"] for x in res["blocking"]}
    assert "V11:connected_voice_states_drift:frontend/js" in ids
    assert "V11:map_sdk_state_missing_degraded_states:frontend/js/voice-call-client.js" in ids
    assert "V11:voice_call_client_hello_contract_drift:frontend/js/voice-call-client.js" in ids
    assert "V11:sdk_bridge_missing_diag_fields:frontend/js/supai-sdk-bridge.js" in ids


def test_mutation_v12_baseline_debt_regression_and_missing_v3_docs_killed(tmp_path: Path) -> None:
    """反向变异 V12：往基线表回填历史债务并清空三期文档 -> 立即拦截。"""
    repo = _make_clean_v3_mini_repo(tmp_path / "m_v12")
    _write(
        repo / "tools" / "voice_wakeup_baseline.json",
        json.dumps(
            {"schema_version": 1, "rules": {"V1_NO_LEGACY_WS_HELLO_HANDSHAKE": [{"id": "V1:zombie", "max_count": 1}]}},
            ensure_ascii=False,
        ),
    )
    _write(repo / "docs" / "voice-wakeup-cross-repo-guide.md", "# stripped\n")

    res = guard_v3.evaluate_v3_guardrails(repo, rules=("V12_VOICE_WAKEUP_V3_DOCS_AND_BASELINE_CLEAN",))
    assert res["ok"] is False
    ids = {x["id"] for x in res["blocking"]}
    assert "V12:baseline_not_clean:tools/voice_wakeup_baseline.json" in ids
    assert "V12:guide_missing_v3_tokens:docs/voice-wakeup-cross-repo-guide.md" in ids


def test_cli_and_backend_ci_workflow_wiring() -> None:
    """验证二期 --strict-no-debt 与三期 V8~V12 CLI 均返回 0，且已接入 backend-tests.yml CI。"""
    p2 = subprocess.run(
        [sys.executable, str(SCRIPT_V2), "--strict-no-debt", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p2.returncode == 0, p2.stdout + p2.stderr
    assert json.loads(p2.stdout)["ok"] is True

    p3 = subprocess.run(
        [sys.executable, str(SCRIPT_V3), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p3.returncode == 0, p3.stdout + p3.stderr
    payload3 = json.loads(p3.stdout)
    assert payload3["ok"] is True
    assert payload3["blocking_count"] == 0

    p_bad = subprocess.run(
        [sys.executable, str(SCRIPT_V3), "--rules", "NON_EXISTENT_V99"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_bad.returncode == 2

    wf = (REPO_ROOT / ".github" / "workflows" / "backend-tests.yml").read_text("utf-8")
    assert "tools/check_voice_wakeup_guardrails.py --strict-no-debt" in wf
    assert "tools/check_voice_wakeup_v3_guardrails.py" in wf
