"""目标 #947 后端与静态防线回归测试：中途断流监控 V7 规则、变异反向校验与长旁白看门狗上限。"""
from __future__ import annotations

import shutil
from pathlib import Path

from tools import check_voice_wakeup_guardrails as guard

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_v7_midcall_uplink_stall_guardrail_passes_strict_on_repo() -> None:
    report = guard.evaluate_guardrails(
        REPO_ROOT,
        strict_no_debt=True,
        rules=["V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD"],
    )
    assert report["ok"] is True, report
    assert report["summary"]["blocking_count"] == 0


def test_v7_mutation_regression_catches_naive_zero_only_poll_health(tmp_path: Path) -> None:
    bridge_dst = tmp_path / "frontend" / "js" / "supai-sdk-bridge.js"
    bridge_dst.parent.mkdir(parents=True, exist_ok=True)
    # 模拟退回到仅检查 uplinkFrames === 0 的旧版 _pollVoiceHealth
    bridge_dst.write_text(
        """
export class SupaiSdkBridge {
  _pollVoiceHealth() {
    const diag = this.getAudioDiagnostics();
    const eng = diag && diag.engine;
    if (eng && typeof eng.uplinkFrames === "number") {
      if (eng.uplinkFrames > 0) {
        this._uplinkZeroSince = 0;
      } else {
        this.state.voiceUplinkStalled = true;
      }
    }
  }
}
""",
        encoding="utf-8",
    )
    report = guard.evaluate_guardrails(
        tmp_path,
        strict_no_debt=True,
        rules=["V7_MIDCALL_UPLINK_STALL_AND_TRACK_ENDED_GUARD"],
    )
    assert report["ok"] is False
    debt_ids = {item["debt_id"] for item in report["blocking"]}
    assert "V7:missing_track_ended_check:frontend/js/supai-sdk-bridge.js" in debt_ids
    assert "V7:missing_midcall_frame_growth_check:frontend/js/supai-sdk-bridge.js" in debt_ids
    assert "V7:missing_sdk_stalled_propagation:frontend/js/supai-sdk-bridge.js" in debt_ids


def test_audio_arbiter_default_watchdog_allows_long_platform_tts_narration() -> None:
    arbiter_src = (REPO_ROOT / "frontend" / "js" / "audio-arbiter.js").read_text("utf-8")
    assert "defaultWatchdogMs = 24000" in arbiter_src
    assert "text.length * 280 + 3200" in arbiter_src


def test_goal947_docs_and_runbook_exist() -> None:
    design = REPO_ROOT / "docs" / "history" / "goal-947-voice-midcall-stall-and-diag" / "design.md"
    acc = REPO_ROOT / "docs" / "acceptance" / "goal-947-voice-midcall-stall-and-diag.md"
    assert design.is_file() and acc.is_file()
    text = design.read_text("utf-8")
    for token in ("#947", "51094521f33f", "activity_pause", "track_ended", "uplink_stalled_midcall", "再出现时怎么查"):
        assert token in text, f"missing {token} in {design}"
    _ = shutil
