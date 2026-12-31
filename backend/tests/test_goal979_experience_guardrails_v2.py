"""目标 #979 / #980 体验质量与交互状态二期静态守卫（E7~E10）单元测试与全规则反向变异击杀套件。

覆盖：
1. 真实仓库（含 #977 修复后的 master）运行 E7~E10 严格零债务全绿（blocking_count == 0）；
2. E7~E10 全部 4 条规则在隔离临时仓库中的“先红后绿”反向变异击杀：
   - E7：移除 voice-call-client 双键同步 / 移除 toggle disabled 分支 / 移除 disconnect disabled enabled=false /
     移除 delegated_to_sdk 主动 setVoiceEnabled(true) / 延后清除 voiceExplicitOff / 删除 setVoiceEnabled 或 dom.btnCall /
     app.js 缺失双键同步 -> 全部红灯拦截；
   - E8：移除 assistant-status 关麦分支 / 调换关麦分支到 waking 之后 / startAssistantWarmup 未守卫关麦态 /
     platform-tts.js 退回「正在准备语音…」-> 全部红灯拦截；
   - E9：index.html 退回 <div class="brand"> / 缺少 brand-home-chip / app.js 缺少回首页绑定 /
     stage.js 缺少 onStageKindChange / styles.css 热区不足 -> 全部红灯拦截；
   - E10：kit.js 退回「通话已关·点此重开」或超 6 字文案 / science_lab 丢失窄屏 wrap /
     app.js 丢失 parent-open / styles.css .toast 丢 pointer-events:none 或 SDK 浮层 z-index >= .layer -> 全部红灯拦截；
3. 目标 #980 盲区加固验证：
   - 全部 10 个受检目标文件（14 组 rule × file）任一缺失时立即阻断（严禁 is_file() 静默放过），含 CLI 返回码 1 验证；
   - 全仓 templates_src/*.src.html 中全部 14 个调用 mountCue( 的模板 100% 覆盖于 E2E COLLISION_MATRIX_LESSONS，
     并验证漏配/新增未覆模板必红灯拦截；
4. CLI 子进程（--json / --rules / 未知规则 exit 2 / 变异仓库与缺失文件仓库 exit 1）。
"""
from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools import check_experience_quality_v2_guardrails as guard2

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "tools" / "check_experience_quality_v2_guardrails.py"
E2E_GUARD_PATH = REPO_ROOT / "frontend_tests" / "test_goal979_dual_viewport_and_state_guardrails_e2e.py"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_v2_repo(tmp_path: Path) -> Path:
    """构造满足 E7~E10 全部严格零债务契约的最小完整模拟仓库。"""
    _write(
        tmp_path / "frontend" / "js" / "voice-call-client.js",
        """
const STORAGE_KEY = "kids-island:call-enabled";
const DISABLED_STORAGE_KEY = "kids-island:vcall-disabled";
function readPreference() {
  if (window.localStorage.getItem(STORAGE_KEY) === "0") return false;
  if (window.localStorage.getItem(DISABLED_STORAGE_KEY) === "1") return false;
  return true;
}
function savePreference(enabled) {
  window.localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
  window.localStorage.setItem(DISABLED_STORAGE_KEY, enabled ? "0" : "1");
}
export class VoiceCallClient {
  async toggle() {
    if (this.status === "disabled" || this.status === "standby") return this.setEnabled(true);
    return this.setEnabled(false);
  }
  disconnect(nextStatus = "disabled") {
    if (nextStatus === "disabled") this.enabled = false;
    this.status = nextStatus;
  }
  async connect() {
    if (call.reason === "delegated_to_sdk" && window.__kidsSupaiSdk) {
      if (this.enabled) {
        await window.__kidsSupaiSdk.setVoiceEnabled(true);
      }
      return;
    }
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "supai-sdk-bridge.js",
        """
export class SupaiSdkBridge {
  async setVoiceEnabled(enabled) {
    this.state.voiceExplicitOff = false;
    return await this.sdk.startVoice();
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "assistant-status.js",
        """
export class AssistantStatusStore {
  sync() {
    const isExplicitVoiceOff = vcStatus === "disabled" || !!(voice && voice.userDisabled);
    if (offline) {
      this.state.assistantLabel = "当前没联网";
    } else if (isExplicitVoiceOff) {
      this.state.assistantLabel = "自动语音播报";
    } else if (sdkStatus === "loading") {
      this.state.assistantLabel = slow ? "叫醒有点慢…" : "正在叫醒小助手…";
    }
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "platform-tts.js",
        """
export async function playPlatformTtsAudio(track) {
  track.setStatus("自动语音加载中…", false, "local-loading");
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "stage.js",
        """
export class StageManager {
  show(kind) {
    if (this.options.onStageKindChange) this.options.onStageKindChange(kind);
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "index.html",
        """
<button id="btn-home" class="brand brand-home-btn" type="button" data-testid="btn-home">
  <span class="brand-home-chip" id="brand-home-chip" data-testid="brand-home-chip" hidden>← 首页</span>
</button>
""",
    )
    _write(
        tmp_path / "frontend" / "app.js",
        """
function syncHomeButtonUi(kind) { return kind; }
function syncOpenLayerBodyAttrs() {
  document.body.classList.toggle("parent-open", state.openLayer === "parent-layer");
}
function handleStageEvent(name) {
  if (name === "voice.request_call") {
    storageSet("kids-island:call-enabled", "1");
    storageSet("kids-island:vcall-disabled", "0");
  }
}
function bindUi() {
  if (dom.btnHome) {
    dom.btnHome.addEventListener("click", () => showWelcomeCompanion());
  }
  if (dom.btnCall) {
    dom.btnCall.addEventListener("click", async () => {
      const wantEnable = !curVc.enabled || curVc.status === "disabled";
      if (wantEnable) {
        storageSet("kids-island:call-enabled", "1");
        storageSet("kids-island:vcall-disabled", "0");
      }
    });
  }
}
function startAssistantWarmup() {
  if (isVoiceCallExplicitlyOff()) {
    syncAssistantStatus();
  } else {
    state.assistantStatus.markWaking("正在叫醒小助手");
  }
}
""",
    )
    _write(
        tmp_path / "frontend" / "styles.css",
        """
.brand-home-btn { min-height: 48px; min-width: 48px; }
.layer { position: fixed; inset: 0; z-index: 60; }
.toast { position: fixed; z-index: 82; pointer-events: none; }
body.parent-open .toast { top: 12px; left: 25%; }
body.parent-open [id*="supai-voice" i],
body.parent-open [class*="supai-toast" i],
body.parent-open [data-supai-toast] {
  z-index: 50 !important;
  pointer-events: none !important;
}
""",
    )
    _write(
        tmp_path / "templates_src" / "kit.js",
        """
function sync(st) {
  var on = st.enabled !== false;
  txt.textContent = on ? labelText : "已关麦·重开";
  btn.title = on ? labelText : "通话已关，点此重新开启语音通话";
}
""",
    )
    _write(
        tmp_path / "templates_src" / "science_lab.src.html",
        """
<style>
@media (max-width:720px){
  body:not(.phys-mode) .lab-bar{flex-wrap:wrap;row-gap:4px}
  body:not(.phys-mode) .lab-actions{flex-wrap:wrap}
}
</style>
""",
    )
    return tmp_path


def test_real_repo_passes_e7_to_e10_zero_debt():
    """真实仓库在 E7~E10 二期守卫下必须严格 0 债务全绿。"""
    report = guard2.evaluate_guardrails(REPO_ROOT)
    assert report["ok"] is True, f"E7~E10 二期守卫发现违规：{report['blocking']}"
    assert report["summary"]["blocking_count"] == 0
    for rule in guard2.ALL_RULES:
        assert report["per_rule"][rule]["blocking"] == 0


def test_clean_mini_repo_passes_e7_to_e10(tmp_path: Path):
    repo = _make_clean_v2_repo(tmp_path)
    report = guard2.evaluate_guardrails(repo)
    assert report["ok"] is True, report["blocking"]


def test_mutation_e7_dual_key_and_toggle_regressions_are_killed(tmp_path: Path):
    """反向变异 E7：双键不同步、toggle 遗漏 disabled、delegated_to_sdk 不拉起、延后清 voiceExplicitOff 均被红灯拦截。"""
    repo = _make_clean_v2_repo(tmp_path)

    # 变异 1：回退 voice-call-client.js 为仅单键 + 无 disabled 分支 + 不拉起 SDK
    _write(
        repo / "frontend" / "js" / "voice-call-client.js",
        """
const STORAGE_KEY = "kids-island:call-enabled";
function readPreference() { return window.localStorage.getItem(STORAGE_KEY) !== "0"; }
function savePreference(enabled) { window.localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0"); }
export class VoiceCallClient {
  async toggle() {
    if (this.status === "standby") return this.setEnabled(true);
    return this.setEnabled(false);
  }
  disconnect(nextStatus = "disabled") { this.status = nextStatus; }
  async connect() {
    if (call.reason === "delegated_to_sdk" && window.__kidsSupaiSdk) {
      this.applySdkVoiceState(window.__kidsSupaiSdk.getState());
      return;
    }
  }
}
""",
    )
    res = guard2.evaluate_guardrails(repo, rules=("E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "E7:voice_call_client:missing_disabled_storage_key" in ids
    assert "E7:voice_call_client:toggle_missing_disabled_branch" in ids
    assert "E7:voice_call_client:disconnect_disabled_stale_enabled" in ids
    assert "E7:voice_call_client:delegated_to_sdk_no_start_voice" in ids

    # 变异 2：sdk-bridge 延后到 startVoice 之后才清 voiceExplicitOff
    repo2 = _make_clean_v2_repo(tmp_path / "m2")
    _write(
        repo2 / "frontend" / "js" / "supai-sdk-bridge.js",
        """
export class SupaiSdkBridge {
  async setVoiceEnabled(enabled) {
    const r = await this.sdk.startVoice();
    this.state.voiceExplicitOff = false;
    return r;
  }
}
""",
    )
    res2 = guard2.evaluate_guardrails(repo2, rules=("E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE",))
    assert res2["ok"] is False
    assert any(x["debt_id"] == "E7:sdk_bridge:voice_explicit_off_not_cleared_before_start" for x in res2["blocking"])


def test_mutation_e8_misleading_voice_off_subtitle_is_killed(tmp_path: Path):
    """反向变异 E8：关麦态缺失「自动语音播报」、warmup 无条件 markWaking、platform-tts 含「正在准备语音」均被拦截。"""
    repo = _make_clean_v2_repo(tmp_path)
    _write(
        repo / "frontend" / "js" / "assistant-status.js",
        'export class AssistantStatusStore { sync() { this.state.assistantLabel = "正在叫醒小助手…"; } }',
    )
    _write(
        repo / "frontend" / "app.js",
        'function startAssistantWarmup() { state.assistantStatus.markWaking("正在叫醒小助手"); }',
    )
    _write(
        repo / "frontend" / "js" / "platform-tts.js",
        'export async function playPlatformTtsAudio(track) { track.setStatus("正在准备语音…"); }',
    )
    res = guard2.evaluate_guardrails(repo, rules=("E8_VOICE_OFF_SUBTITLE_SEMANTICS",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "E8:assistant_status:missing_explicit_voice_off_label" in ids
    assert "E8:app_js:warmup_unconditional_mark_waking" in ids
    assert "E8:platform_tts:ambiguous_preparing_voice_copy" in ids


def test_mutation_e9_missing_home_navigation_contract_is_killed(tmp_path: Path):
    """反向变异 E9：顶栏退回非交互 div 或缺失回首页热区/回调，立即红灯拦截。"""
    repo = _make_clean_v2_repo(tmp_path)
    _write(repo / "frontend" / "index.html", '<div class="brand"><span>小小AI启蒙岛</span></div>')
    _write(repo / "frontend" / "js" / "stage.js", "export class StageManager { show(k) {} }")
    _write(repo / "frontend" / "styles.css", ".brand-home-btn { min-height: 24px; }")
    res = guard2.evaluate_guardrails(repo, rules=("E9_STAGE_HOME_NAVIGATION_CONTRACT",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "E9:index_html:missing_btn_home_button" in ids
    assert "E9:index_html:missing_brand_home_chip" in ids
    assert "E9:stage_js:missing_stage_kind_change_hook" in ids
    assert "E9:styles_css:brand_home_btn_missing_hotzone" in ids


def test_mutation_e10_capsule_bloat_and_toast_zindex_regressions_are_killed(tmp_path: Path):
    """反向变异 E10：胶囊文案膨胀、science_lab 丢窄屏换行、toast 丢 pointer-events 或 SDK z-index 高于 .layer 均拦截。"""
    repo = _make_clean_v2_repo(tmp_path)
    _write(
        repo / "templates_src" / "kit.js",
        'function sync(st) { txt.textContent = on ? labelText : "通话已关·点此重开"; }',
    )
    _write(
        repo / "templates_src" / "science_lab.src.html",
        "<style>@media (max-width:720px){ .lab-bar{gap:4px} }</style>",
    )
    _write(
        repo / "frontend" / "styles.css",
        """
.layer { position: fixed; z-index: 60; }
.toast { position: fixed; z-index: 82; }
body.parent-open [id*="supai-voice" i] { z-index: 99 !important; }
""",
    )
    res = guard2.evaluate_guardrails(repo, rules=("E10_OVERLAY_ZINDEX_AND_MOBILE_COLLISION_STATIC",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "E10:kit_js:bloated_off_capsule_text" in ids
    assert "E10:science_lab:missing_narrow_wrap_guard" in ids
    assert "E10:styles_css:toast_missing_pointer_events_none" in ids
    assert "E10:styles_css:missing_parent_open_toast_dodge" in ids
    assert "E10:styles_css:sdk_toast_z_not_below_layer" in ids


def test_cli_subprocess_v2_guardrails(tmp_path: Path):
    """CLI 子进程在真实仓库返回 0、变异仓库返回 1、未知规则返回 2。"""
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
    assert set(payload["rules_checked"]) == set(guard2.ALL_RULES)

    # 变异仓库应返回 1
    bad_repo = _make_clean_v2_repo(tmp_path / "bad_cli")
    _write(bad_repo / "frontend" / "js" / "platform-tts.js", 'track.setStatus("正在准备语音…");')
    p_fail = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(bad_repo), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_fail.returncode == 1
    assert json.loads(p_fail.stdout)["ok"] is False

    # 未知规则应返回 2
    p_bad = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--rules", "NO_SUCH_RULE"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_bad.returncode == 2


def test_missing_target_files_are_blocked_not_silently_skipped(tmp_path: Path):
    """目标 #980：E7~E10 全部受检目标文件缺失或被移动时，静态门禁必须明确阻断而非 is_file() 静默放过。"""
    base = _make_clean_v2_repo(tmp_path / "base")
    assert guard2.evaluate_guardrails(base)["ok"] is True

    all_checked_pairs = [
        (rule, rel_path)
        for rule, files in guard2.RULE_REQUIRED_FILES.items()
        for rel_path in files
    ]
    assert len({rel for _, rel in all_checked_pairs}) == 10

    for idx, (rule, rel_path) in enumerate(all_checked_pairs):
        repo = tmp_path / f"missing_{idx}"
        shutil.copytree(base, repo)
        (repo / rel_path).unlink()

        res_single = guard2.evaluate_guardrails(repo, rules=(rule,))
        assert res_single["ok"] is False, f"{rule} 在缺失 {rel_path} 时静默放过！"
        assert res_single["summary"]["blocking_count"] >= 1
        assert any(
            x["path"] == rel_path and f":missing:{rel_path}" in x["debt_id"]
            for x in res_single["blocking"]
        ), f"{rule} 缺失 {rel_path} 未产出明确 missing 阻断：{res_single['blocking']}"

        res_all = guard2.evaluate_guardrails(repo)
        assert res_all["ok"] is False, f"全量门禁在缺失 {rel_path} 时静默放过！"

    # CLI 子进程反向变异：删除非 voice-call-client.js 的目标文件，CLI 必须返回非零 1
    for rel_path in ("frontend/styles.css", "templates_src/kit.js", "frontend/js/supai-sdk-bridge.js"):
        repo_cli = tmp_path / ("cli_missing_" + rel_path.replace("/", "_"))
        shutil.copytree(base, repo_cli)
        (repo_cli / rel_path).unlink()
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--root", str(repo_cli), "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 1, f"CLI 在缺失 {rel_path} 时应返回 1，实际 {proc.returncode}: {proc.stdout}"
        payload = json.loads(proc.stdout)
        assert payload["ok"] is False
        assert any(f":missing:{rel_path}" in x["debt_id"] for x in payload["blocking"])


def test_mutation_e7_missing_handlers_are_blocked_not_silently_skipped(tmp_path: Path):
    """目标 #980：supai-sdk-bridge.js 缺失 setVoiceEnabled 或 app.js 缺失 btnCall / request_call 必须阻断。"""
    repo = _make_clean_v2_repo(tmp_path)
    _write(repo / "frontend" / "js" / "supai-sdk-bridge.js", "export class SupaiSdkBridge {}")
    _write(repo / "frontend" / "app.js", "function noop() {}")
    res = guard2.evaluate_guardrails(repo, rules=("E7_VOICE_STATE_SINGLE_SOURCE_AND_TOGGLE",))
    assert res["ok"] is False
    ids = {x["debt_id"] for x in res["blocking"]}
    assert "E7:sdk_bridge:missing_set_voice_enabled" in ids
    assert "E7:app_js:missing_btn_call_handler" in ids
    assert "E7:app_js:missing_request_call_handler" in ids


def _extract_e2e_collision_matrix_templates(e2e_path: Path) -> set[str]:
    """用 AST 静态解析 E2E 文件中的 COLLISION_MATRIX_LESSONS 模板集合，避免跨进程导入 Playwright。"""
    tree = ast.parse(e2e_path.read_text("utf-8"), filename=str(e2e_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "COLLISION_MATRIX_LESSONS":
                    rows = ast.literal_eval(node.value)
                    return {row[3] for row in rows}
    raise AssertionError(f"未在 {e2e_path} 中找到 COLLISION_MATRIX_LESSONS 声明")


def test_mount_cue_templates_matrix_coverage_and_mutation(tmp_path: Path):
    """目标 #980：后端单测毫秒级守卫全仓全部 17 个 mountCue 模板覆盖 E2E 碰撞矩阵，并做反向变异击杀。"""
    actual_templates = guard2.discover_mount_cue_templates(REPO_ROOT)
    assert len(actual_templates) == 18, f"预期 18 个 mountCue 模板，实际：{actual_templates}"
    expected_18 = [
        "ai_brain_teaser",
        "ai_detective",
        "ai_magic_studio",
        "ai_roleplay_world",
        "ai_theater",
        "count_bond",
        "english_phonics_lab",
        "flash_card",
        "idiom_vocab_arena",
        "life_math_studio",
        "math_lab_g35",
        "pattern_strip",
        "pinyin_magic",
        "poetry_garden",
        "reading_detective",
        "science_lab",
        "sentence_builder",
        "word_problem_atelier",
    ]
    assert actual_templates == expected_18

    covered = _extract_e2e_collision_matrix_templates(E2E_GUARD_PATH)
    missing = sorted(set(actual_templates) - covered)
    assert not missing, f"E2E COLLISION_MATRIX_LESSONS 遗漏 mountCue 模板：{missing}"

    # 反向变异：临时目录新增一个调用 mountCue( 的模板但未登记到矩阵，必须被捕获
    fake_tpl_dir = tmp_path / "templates_src"
    fake_tpl_dir.mkdir(parents=True)
    for tpl in actual_templates:
        (fake_tpl_dir / f"{tpl}.src.html").write_text("Kit.VoiceCall.mountCue({});", encoding="utf-8")
    (fake_tpl_dir / "new_untested_voice_tpl.src.html").write_text(
        "var c = Kit.VoiceCall.mountCue({ label: '测试' });", encoding="utf-8"
    )
    scanned = set(guard2.discover_mount_cue_templates(tmp_path))
    assert sorted(scanned - covered) == ["new_untested_voice_tpl"]

    # 反向变异：templates_src 目录缺失时必须抛 FileNotFoundError 而非静默返回空列表
    with pytest.raises(FileNotFoundError):
        guard2.discover_mount_cue_templates(tmp_path / "no_such_repo")
