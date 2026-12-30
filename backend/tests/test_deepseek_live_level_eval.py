"""目标 #1070：tools/deepseek_live_level_eval.py 核心逻辑与安全脱敏单元测试。"""
from __future__ import annotations

import json
import wave
from pathlib import Path

from tools.deepseek_live_level_eval import (
    DEFAULT_PROMPT_TEXT,
    build_arg_parser,
    classify_result,
    ensure_silence_wav,
    load_completed_jsonl,
    render_markdown_summary,
    sanitize_text,
    select_lessons,
    summarize_records,
)


def test_select_lessons_filtering_sampling_and_resume():
    catalogs = {
        "island": [
            {"id": "l1", "title": "关1", "kind": "template", "template": "science_lab"},
            {"id": "l2", "title": "关2", "kind": "template", "template": "science_lab"},
            {"id": "l3", "title": "关3", "kind": "template", "template": "block_maze"},
            {"id": "l4", "title": "关4", "kind": "template", "template": "speak_quest"},
            {"id": "l5", "title": "关5", "kind": "image", "template": None},
        ],
        "pinyin": [
            {"id": "p1", "title": "拼1", "kind": "template", "template": "pinyin_magic"},
        ],
    }

    # 按每模板抽样 1 关 + 多课程包
    sampled = select_lessons(catalogs, packs=["all"], sample_per_template=1)
    assert [x["id"] for x in sampled] == ["l1", "l3", "l4", "l5", "p1"]
    assert sampled[2]["requires_real_speech"] is True
    assert sampled[3]["template_key"] == "kind:image"

    # 断点续跑跳过已完成
    resumed = select_lessons(
        catalogs,
        packs=["island"],
        completed_keys={"island:l1", "island:l3"},
    )
    assert [x["id"] for x in resumed] == ["l2", "l4", "l5"]

    # 按模板过滤 + limit/offset
    filtered = select_lessons(catalogs, packs=["island"], templates=["science_lab"], offset=1, limit=1)
    assert [x["id"] for x in filtered] == ["l2"]


def test_classify_result_all_categories():
    assert classify_result({"passed": True, "tainted_by_ai": False})[0] == "PASS_CLEAN"
    assert classify_result({"passed": True, "tainted_by_ai": True})[0] == "PASS_TAINTED"

    # 语音输入关
    assert classify_result({"passed": False, "template_key": "speak_quest"})[0] == "FAIL_SPEECH_INPUT_REQUIRED"

    # 未连麦拦截
    assert (
        classify_result(
            {
                "passed": False,
                "template_key": "stage_count",
                "blocked_delta": 2,
                "last_blocked": {"reason": "interact_voice_off"},
                "tools_trace": [],
            }
        )[0]
        == "FAIL_VOICE_GUARD_BLOCKED"
    )

    # 多步超时
    assert (
        classify_result(
            {
                "passed": False,
                "template_key": "block_maze",
                "agent_final_state": "timeout",
                "tool_uses": 20,
                "tools_trace": [
                    {"role": "tool_use", "content": "supai_tool_call site_api_click_stage_action"},
                    {"role": "tool_use", "content": "supai_tool_call site_api_click_stage_action"},
                    {"role": "tool_use", "content": "supai_tool_call site_api_click_stage_action"},
                    {"role": "tool_use", "content": "Bash python3 -c ..."},
                ],
            }
        )[0]
        == "FAIL_MULTI_STEP_TIMEOUT"
    )

    # iframe dom 隔离
    assert (
        classify_result(
            {
                "passed": False,
                "template_key": "stage_count",
                "tools_trace": [
                    {"role": "tool_use", "content": '{"kind": "dom", "dom_op": {"op": "click"}}'},
                    {"role": "tool_result", "content": '{"status": "error", "error": "not found"}'},
                ],
            }
        )[0]
        == "FAIL_IFRAME_DOM_ISOLATION"
    )

    # stage_eval SyntaxError
    assert (
        classify_result(
            {
                "passed": False,
                "template_key": "stage_count",
                "tools_trace": [{"role": "tool_result", "content": "SyntaxError: injected script failed to parse"}],
            }
        )[0]
        == "FAIL_STAGE_EVAL_ERROR"
    )

    # 非模板展示课
    assert classify_result({"passed": False, "template_key": "kind:image", "tools_trace": []})[0] == "FAIL_NON_QUIZ_NO_FINISH_HOOK"


def test_sanitize_text_redacts_secrets():
    raw = "Authorization: Bearer abcdef1234567890 Cookie: supai_session=xyz999 url=https://tonglu.ai/web/auth/ticket?t=secretTicket12345"
    out = sanitize_text(raw)
    assert "abcdef1234567890" not in out
    assert "xyz999" not in out
    assert "secretTicket12345" not in out
    assert "[REDACTED]" in out


def test_silence_wav_and_summary_and_jsonl(tmp_path: Path):
    wav = ensure_silence_wav(tmp_path / "s.wav", seconds=1, sample_rate=16000)
    assert wav.exists()
    with wave.open(str(wav), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
        assert wf.getnframes() == 16000
        frames = wf.readframes(100)
        assert set(frames) == {0}

    records = [
        {
            "run_key": "island:a",
            "pack_id": "island",
            "lesson_id": "a",
            "title": "关A",
            "template_key": "science_lab",
            "passed": True,
            "tainted_by_ai": False,
            "elapsed_s": 40.0,
            "tool_uses": 6,
            "root_cause_category": "PASS_CLEAN",
            "root_cause_reason": "ok",
        },
        {
            "run_key": "island:b",
            "pack_id": "island",
            "lesson_id": "b",
            "title": "关B",
            "template_key": "block_maze",
            "passed": False,
            "tainted_by_ai": False,
            "elapsed_s": 120.0,
            "tool_uses": 25,
            "root_cause_category": "FAIL_MULTI_STEP_TIMEOUT",
            "root_cause_reason": "timeout",
        },
    ]
    jsonl = tmp_path / "results.jsonl"
    jsonl.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
    loaded = load_completed_jsonl(jsonl)
    assert len(loaded) == 2

    summary = summarize_records(loaded)
    assert summary["total"] == 2
    assert summary["passed"] == 1
    assert summary["failed"] == 1
    assert summary["pass_rate"] == 50.0
    md = render_markdown_summary(summary, loaded)
    assert "science_lab" in md and "block_maze" in md and "**PASS**" in md and "**FAIL**" in md

    args = build_arg_parser().parse_args(["--pack", "island", "--resume"])
    assert args.prompt == DEFAULT_PROMPT_TEXT
    assert args.resume is True
