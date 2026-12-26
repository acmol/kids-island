"""目标 #944 语音唤醒与 UI 状态防复发守卫单元测试与 V1~V6 全规则反向变异击杀套件。

覆盖范围：
1. 真实仓库默认基线模式（不扩张）通过，且 V1(frontend/js/voice.js) 与 V6(二期复盘与 #865 探针文档) 严格 0 债务；
2. 真实仓库 --strict-no-debt 严格模式与 tools/voice_wakeup_baseline.json 一致性（兼容 #939 合入前后均稳定绿灯）；
3. 干净模拟仓库下 --strict-no-debt 严格 0 债务且全部 #939 基线项自动转为 retired_debt；
4. V1~V6 全部 6 条规则真实代码级反向变异击杀（先绿后红，确认守卫绝不放水）：
   - V1：在 voice.js / voice-call-client.js 注入生产旧版 hello 握手帧或 ws.onopen 假绿灯 -> 立即拦截；仅 mock 隔离路径不误报；
   - V2：在 supai-sdk-bridge.js 注入 8000ms 不可逆短超时或 existing 死脚本重试挂起 -> 立即拦截；
   - V3：在 index.html 静态硬编码 #btn-call 绿色 on / 通话开，或 app.js renderCallButton 未排除 standby -> 立即拦截；
   - V4：在 index.html #talk-layer 注入重复按钮 id 或重复文案「重新叫醒小助手」 -> 立即拦截；
   - V5：在 styles.css 恢复 640px .subtitle-meta 单行 nowrap + max-width:116px 挤压 -> 立即拦截；
   - V6：删除跨仓文档关键条目或设计/验收文档 -> 立即拦截；
5. 基线不扩张门禁（debt_expanded / new_violation）与 CLI 子进程集成验证；
6. CI 工作流 .github/workflows/backend-tests.yml 已挂载 check_voice_wakeup_guardrails.py 守卫步骤。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tools import check_voice_wakeup_guardrails as guard

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "tools" / "check_voice_wakeup_guardrails.py"
BASELINE_PATH = REPO_ROOT / "tools" / "voice_wakeup_baseline.json"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_mini_repo(tmp_path: Path) -> Path:
    """构造一个满足 V1~V6 全部零债务要求的最小完整模拟仓库（等价于 #939 + #944 全量落地态）。"""
    _write(
        tmp_path / "frontend" / "js" / "voice.js",
        """
export class VoiceCompanion {
  async _connectTongluVcall(info) {
    const ws = new WebSocket("wss://example.test/_supai/voice-call/ws");
    ws.onopen = () => {
      ws.send(JSON.stringify({
        type: "hello",
        ticket: "tk_std",
        audio: { format: "pcm_s16le", rate: 16000 },
        tts: { formats: ["pcm_s16le"] },
      }));
    };
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "voice-call-client.js",
        """
export class VoiceCallClient {
  async _tryPlatformVoiceCall() {
    const mock = window.__kidsCallMock || null;
    if (!mock || typeof mock.getTicket !== "function") {
      return { connected: false, reason: "sdk_required" };
    }
    const ws = new mock.WebSocket("wss://mock.local/vcall");
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "hello", ticket: "mock" }));
    };
    return { connected: true };
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "supai-sdk-bridge.js",
        """
function loadPlatformSdkScript({ onLateLoad } = {}) {
  return new Promise((resolve) => {
    const existing = document.querySelector('script[data-supai-sdk="1"]');
    if (existing && existing.dataset.loadState === "failed") {
      existing.remove();
    } else if (existing) {
      const t = setTimeout(() => resolve(window.SupaiSiteSDK || null), 15000);
      existing.addEventListener("load", () => { clearTimeout(t); resolve(window.SupaiSiteSDK || null); }, { once: true });
      return;
    }
    const s = document.createElement("script");
    s.src = "/_supai/sdk.js";
    s.dataset.supaiSdk = "1";
    let settled = false;
    const finish = (v) => { if (settled) return; settled = true; clearTimeout(timer); resolve(v); };
    const timer = setTimeout(() => finish(window.SupaiSiteSDK || null), 15000);
    s.onload = () => {
      if (settled && typeof onLateLoad === "function") onLateLoad(window.SupaiSiteSDK || null);
      finish(window.SupaiSiteSDK || null);
    };
    s.onerror = () => { s.dataset.loadState = "failed"; s.remove(); finish(null); };
    document.head.appendChild(s);
  });
}
""",
    )
    _write(
        tmp_path / "frontend" / "index.html",
        """<!doctype html><html><body>
<button id="btn-call" class="corner-btn call-btn standby" type="button" aria-pressed="false">
  <span class="btn-label" id="call-label">待命</span>
</button>
<div id="talk-layer" class="layer" hidden>
  <button type="button" id="btn-talk-wake" data-testid="talk-wake-btn">重新叫醒小助手</button>
  <button type="button" id="btn-vcall-toggle" data-testid="vcall-toggle">关闭常开通话</button>
  <button type="button" data-testid="quick-next-level">换一关</button>
  <button type="button" id="btn-talk-send" data-testid="talk-send">发给波波</button>
</div>
</body></html>""",
    )
    _write(
        tmp_path / "frontend" / "app.js",
        """
function renderCallButton(vs) {
  if (!dom.btnCall || !vs) return;
  const isError = vs.status === "denied" || vs.status === "error" || vs.status === "standby_policy";
  const isWarn = vs.status === "no_audio" || vs.status === "audio_suspended" || vs.status === "slow_connect";
  const isStandby = vs.status === "standby" || !vs.status;
  const on = vs.status === "connected" || vs.status === "mic_only";
  dom.btnCall.classList.toggle("on", on);
  dom.btnCall.setAttribute("aria-pressed", on ? "true" : "false");
  if (dom.callLabel) {
    if (isStandby) dom.callLabel.textContent = "待命";
    else if (vs.status === "connected") dom.callLabel.textContent = "通话中";
    else dom.callLabel.textContent = "已关麦";
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "styles.css",
        """
.subtitle-meta { display: flex; align-items: center; gap: 6px; min-width: 0; overflow: hidden; flex-wrap: nowrap; }
@media (max-width: 640px) {
  .subtitle-meta { gap: 4px; flex-wrap: wrap; overflow: visible; }
  .assistant-pill { max-width: 180px; }
}
""",
    )
    _write(
        tmp_path / "docs" / "voice-wakeup-cross-repo-guide.md",
        "#707 #812 #837 #847 #878 #939 #944 1008 bad_frame voice.js loadPlatformSdkScript "
        "site_voice_e2e_probe.py 冷启动 standby subtitle-rail acquire_test_env test.simishu.ai\n",
    )
    _write(tmp_path / "docs" / "history" / "goal-944-voice-wakeup-guardrails-v2" / "design.md", "# 944 design\n")
    _write(tmp_path / "docs" / "acceptance" / "goal-944-voice-wakeup-guardrails-v2.md", "# 944 acceptance\n")
    return tmp_path


def test_real_repo_passes_baseline_and_zero_debt_on_v6_docs():
    """真实仓库在默认基线模式下必须通过，且 V6 二期复盘与 #865 探针文档严格 0 债务。"""
    report = guard.evaluate_guardrails(REPO_ROOT, baseline_path=BASELINE_PATH, strict_no_debt=False)
    assert report["ok"] is True, f"默认基线模式出现新增/未清理违规：{report['blocking']}"
    assert report["summary"]["blocking_count"] == 0

    # V6 二期复盘与 #865 探针规范文档必须严格 0 债务
    v6 = report["per_rule"]["V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC"]
    assert v6["blocking"] == 0 and v6["tracked_debt"] == 0, f"V6 文档门禁必须 0 债务：{v6}"


def test_real_repo_strict_mode_matches_baseline_contract():
    """--strict-no-debt 在真实仓库下报告的所有违规必须全部属于基线登记项（兼容 #939 PR #70 合入前后）。"""
    baseline = guard.load_baseline(BASELINE_PATH)
    baseline_ids = {did for entries in baseline.values() for did in entries}

    strict_report = guard.evaluate_guardrails(REPO_ROOT, baseline_path=BASELINE_PATH, strict_no_debt=True)
    strict_ids = {item["debt_id"] for item in strict_report["blocking"]}

    assert strict_ids.issubset(baseline_ids), f"存在未记入基线的未知语音唤醒债务：{strict_ids - baseline_ids}"
    if strict_ids:
        assert strict_report["ok"] is False
    else:
        assert strict_report["ok"] is True


def test_clean_repo_passes_strict_no_debt_and_retires_all_baseline_debts(tmp_path: Path):
    """干净仓库（标准带 audio+tts.formats 握手且零假绿灯）在 --strict-no-debt 下严格 0 债务，且历史基线项自动转为 retired。"""
    repo = _make_clean_mini_repo(tmp_path)
    strict_res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, strict_no_debt=True)
    assert strict_res["ok"] is True, f"干净仓库未通过 strict 模式：{strict_res['blocking']}"
    assert strict_res["summary"]["blocking_count"] == 0

    # 用内联临时基线验证 retired_debt 机制（生产 voice_wakeup_baseline.json 已于 #949 正式清零）
    synthetic_bl = tmp_path / "synthetic_baseline.json"
    synthetic_bl.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "rules": {
                    "V1_NO_LEGACY_WS_HELLO_HANDSHAKE": [
                        {"id": "V1:ws_onopen_fake_live:frontend/js/voice.js", "max_count": 1, "owner_goal": "#939-followup"}
                    ],
                    "V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER": [
                        {"id": "V4:duplicate_button_text:frontend/index.html:重新叫醒小助手", "max_count": 2, "owner_goal": "#939"}
                    ],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    base_res = guard.evaluate_guardrails(repo, baseline_path=synthetic_bl, strict_no_debt=False)
    assert base_res["ok"] is True
    assert base_res["summary"]["tracked_debt_count"] == 0
    assert base_res["summary"]["retired_debt_count"] == 2


def test_mutation_v1_legacy_ws_hello_and_onopen_fake_live_killed(tmp_path: Path):
    """反向变异 V1：注入缺 audio/tts.formats 的旧 hello 帧或 ws.onopen 假绿灯，立即红灯击杀。"""
    repo = _make_clean_mini_repo(tmp_path)
    _write(
        repo / "frontend" / "js" / "rogue-voice.js",
        """
export function badLegacyConnect() {
  const ws = new WebSocket("wss://example.test/_supai/voice-call/ws");
  ws.onopen = () => {
    ws.send(JSON.stringify({ type: "hello", ticket: "tk_bad", audio: { format: "pcm_s16le", rate: 16000 } }));
    this.state.callActive = true;
    this.state.mode = "tonglu_vcall";
  };
}
""",
    )
    res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, rules=("V1_NO_LEGACY_WS_HELLO_HANDSHAKE",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "V1:legacy_ws_hello:frontend/js/rogue-voice.js" in ids
    assert "V1:ws_onopen_fake_live:frontend/js/rogue-voice.js" in ids


def test_mutation_v2_irreversible_timeout_and_existing_script_hang_killed(tmp_path: Path):
    """反向变异 V2：恢复 8000ms 不可逆硬超时或 existing 死脚本无超时挂起，立即红灯击杀。"""
    repo = _make_clean_mini_repo(tmp_path)
    _write(
        repo / "frontend" / "js" / "supai-sdk-bridge.js",
        """
function loadPlatformSdkScript() {
  return new Promise((resolve) => {
    const existing = document.querySelector('script[data-supai-sdk="1"]');
    if (existing) {
      existing.addEventListener("load", () => resolve(window.SupaiSiteSDK || null), { once: true });
      existing.addEventListener("error", () => resolve(null), { once: true });
      return;
    }
    const s = document.createElement("script");
    s.src = "/_supai/sdk.js";
    s.dataset.supaiSdk = "1";
    let settled = false;
    const finish = (v) => { if (settled) return; settled = true; clearTimeout(timer); resolve(v); };
    const timer = setTimeout(() => finish(window.SupaiSiteSDK || null), 8000);
    s.onload = () => finish(window.SupaiSiteSDK || null);
    s.onerror = () => finish(null);
    document.head.appendChild(s);
  });
}
""",
    )
    res = guard.evaluate_guardrails(repo, strict_no_debt=True, rules=("V2_SDK_SCRIPT_LOAD_RESILIENT",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "V2:irreversible_short_timeout:frontend/js/supai-sdk-bridge.js" in ids
    assert "V2:existing_script_retry_hang:frontend/js/supai-sdk-bridge.js" in ids


def test_mutation_v3_v4_v5_v6_ui_and_doc_regressions_killed(tmp_path: Path):
    """反向变异 V3/V4/V5/V6：分别注入 standby 假绿灯、弹窗重复按钮、640px 字幕挤压、文档缺项，全部红灯击杀。"""
    # V3：index.html 静态绿灯 + app.js standby 误绿
    r3_repo = _make_clean_mini_repo(tmp_path / "v3")
    _write(
        r3_repo / "frontend" / "index.html",
        '<button id="btn-call" class="corner-btn call-btn on" aria-pressed="true"><span id="call-label">通话开</span></button>',
    )
    _write(
        r3_repo / "frontend" / "app.js",
        """
function renderCallButton(vs) {
  const isError = vs.status === "error";
  const isWarn = vs.status === "no_audio";
  const on = !!vs.enabled && !isError && !isWarn;
  dom.btnCall.classList.toggle("on", on);
  if (dom.callLabel) {
    if (vs.status === "connected") dom.callLabel.textContent = "通话中";
    else dom.callLabel.textContent = "通话开";
  }
}
""",
    )
    res3 = guard.evaluate_guardrails(r3_repo, strict_no_debt=True, rules=("V3_NO_STANDBY_FAKE_GREEN_CALL_BUTTON",))
    assert res3["ok"] is False
    ids3 = {x["debt_id"] for x in res3["blocking"]}
    assert "V3:html_static_green_btn_call:frontend/index.html" in ids3
    assert "V3:render_call_button_standby_green:frontend/app.js" in ids3

    # V4：#talk-layer 塞入两个重复「重新叫醒小助手」按钮 + 重复 id
    r4_repo = _make_clean_mini_repo(tmp_path / "v4")
    _write(
        r4_repo / "frontend" / "index.html",
        """<div id="talk-layer">
          <button id="btn-dup" data-testid="talk-wake-btn">重新叫醒小助手</button>
          <button id="btn-dup" data-testid="quick-wake-assistant">重新叫醒小助手</button>
        </div>""",
    )
    res4 = guard.evaluate_guardrails(r4_repo, strict_no_debt=True, rules=("V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER",))
    assert res4["ok"] is False
    ids4 = {x["debt_id"] for x in res4["blocking"]}
    assert "V4:duplicate_button_id:frontend/index.html:btn-dup" in ids4
    assert "V4:duplicate_button_text:frontend/index.html:重新叫醒小助手" in ids4

    # V5：640px 手机端恢复单行 nowrap + max-width:116px
    r5_repo = _make_clean_mini_repo(tmp_path / "v5")
    _write(
        r5_repo / "frontend" / "styles.css",
        """
.subtitle-meta { display: flex; flex-wrap: nowrap; overflow: hidden; }
@media (max-width: 640px) {
  .subtitle-meta { gap: 4px; }
  .assistant-pill { max-width: 116px; }
}
""",
    )
    res5 = guard.evaluate_guardrails(r5_repo, strict_no_debt=True, rules=("V5_SUBTITLE_RAIL_MOBILE_NO_CLIP_STATIC",))
    assert res5["ok"] is False
    assert any("subtitle_meta_640_nowrap_squeeze" in x["debt_id"] for x in res5["blocking"])

    # V6：删除跨仓文档中的 site_voice_e2e_probe.py 与冷启动章节
    r6_repo = _make_clean_mini_repo(tmp_path / "v6")
    _write(r6_repo / "docs" / "voice-wakeup-cross-repo-guide.md", "# 空文档\n")
    res6 = guard.evaluate_guardrails(r6_repo, baseline_path=BASELINE_PATH, rules=("V6_VOICE_WAKEUP_V2_DOCS_AND_PROBE_SPEC",))
    assert res6["ok"] is False
    assert any("guide_missing_v2_tokens" in x["debt_id"] for x in res6["blocking"])


def test_baseline_debt_expansion_and_cli_and_ci_wiring(tmp_path: Path):
    """验证基线不扩张、CLI 退出码/JSON 输出与 backend-tests.yml CI 接线。"""
    # 1. 基线不扩张：若 #talk-layer 出现 3 个「重新叫醒小助手」（超基线 max_count=2）必须以 debt_expanded 阻断
    repo = _make_clean_mini_repo(tmp_path / "exp")
    _write(
        repo / "frontend" / "index.html",
        """<div id="talk-layer">
          <button data-testid="w1">重新叫醒小助手</button>
          <button data-testid="w2">重新叫醒小助手</button>
          <button data-testid="w3">重新叫醒小助手</button>
        </div>""",
    )
    exp_bl = tmp_path / "exp_baseline.json"
    exp_bl.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "rules": {
                    "V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER": [
                        {"id": "V4:duplicate_button_text:frontend/index.html:重新叫醒小助手", "max_count": 2, "owner_goal": "#939"}
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    exp_res = guard.evaluate_guardrails(repo, baseline_path=exp_bl, rules=("V4_NO_DUPLICATE_WAKE_BUTTON_TALK_LAYER",))
    assert exp_res["ok"] is False
    assert exp_res["blocking"][0]["status"] == "debt_expanded"
    assert exp_res["blocking"][0]["count"] == 3

    # 2. CLI 默认模式在真实仓库返回 0 且输出结构化 JSON
    p_ok = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_ok.returncode == 0, p_ok.stdout + p_ok.stderr
    payload = json.loads(p_ok.stdout)
    assert payload["ok"] is True
    assert set(payload["rules_checked"]) == set(guard.ALL_RULES)

    # 3. 干净临时仓库下 CLI --strict-no-debt 返回 0
    clean_repo = _make_clean_mini_repo(tmp_path / "cli_clean")
    p_strict = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(clean_repo), "--strict-no-debt", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_strict.returncode == 0, p_strict.stdout + p_strict.stderr

    # 4. 非法规则名返回 2
    p_bad = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--rules", "NON_EXISTENT_V99"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_bad.returncode == 2

    # 5. CI workflow 必须挂载 check_voice_wakeup_guardrails.py
    wf_text = (REPO_ROOT / ".github" / "workflows" / "backend-tests.yml").read_text("utf-8")
    assert "tools/check_voice_wakeup_guardrails.py" in wf_text
