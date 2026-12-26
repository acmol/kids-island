"""目标 #917 后端与契约专项测试：三层上下文 Push/Pull/纠偏准则、统一开口总控、犯错定点纠偏与安全防丢权守卫。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.config import Settings  # noqa: E402
from backend.app.director import DirectorEngine  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.stage import parse_command  # noqa: E402
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT  # noqa: E402
from tools.build_site_zip import build_manifest, write_zip  # noqa: E402
from tools.verify_site_release import verify_zip_bundle  # noqa: E402

OWNER = "owner_goal917"


def _mk_app(tmp_path: Path, *, ai_provider: str = "director") -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids917.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal917-test-secret",
        allow_local_owner=True,
        ai_provider=ai_provider,
    )
    return TestClient(create_app(settings))


def _mk_profile(client: TestClient, owner: str = OWNER) -> int:
    r = client.post("/api/profiles", json={"nickname": "小探险家917"}, headers={"X-Supai-User": owner})
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_design_doc_exists_and_covers_three_layers_and_unified_speech():
    """AC-1：三层上下文准则与统一开口总控文档已落盘且涵盖全部核心章节与跨仓耦合清单。"""
    doc = REPO_ROOT / "docs" / "design" / "agent-context-push-vs-pull.md"
    assert doc.is_file(), f"缺少设计文档: {doc}"
    text = doc.read_text(encoding="utf-8")
    for token in (
        "第一层",
        "第二层",
        "第三层",
        "Push",
        "Pull",
        "correction_hint",
        "tool_search",
        "search_site_apis",
        "suggested_speech",
        "[say]",
        "沉默",
        "playtime",
        "endedAt",
        "acmol/supai",
    ):
        assert token in text, f"设计文档缺少关键章节/条目: {token}"


def test_system_prompt_and_state_summary_hint_aligned_and_bounded(tmp_path: Path):
    """AC-4：三处 system_prompt 字节一致且 <= 4000，含三层 Push/Pull/纠偏与开口总控条款；state_summary_hint 完备且通过发布守卫。"""
    site = json.loads((REPO_ROOT / "site.json").read_text(encoding="utf-8"))
    p_agent = site["agent"]["system_prompt"]
    p_site = site["site_agent"]["system_prompt"]
    assert p_agent == p_site == SITE_AGENT_SYSTEM_PROMPT, "三处 system_prompt 必须字节级一致"
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000, f"system_prompt 超长: {len(SITE_AGENT_SYSTEM_PROMPT)}"

    for must in (
        "极简现场指针",
        "get_stage_state",
        "list_lessons",
        "search_site_apis",
        "suggested_speech",
        "[say]",
        "沉默",
        "correction_hint",
    ):
        assert must in SITE_AGENT_SYSTEM_PROMPT, f"system_prompt 缺少 #917 关键指引: {must}"

    hint_agent = str(site["agent"].get("state_summary_hint") or "").strip()
    hint_site = str(site["site_agent"].get("state_summary_hint") or "").strip()
    assert hint_agent and hint_agent == hint_site, "agent 与 site_agent 必须配置一致的 state_summary_hint"
    assert len(hint_agent) <= 500, f"state_summary_hint 超过平台 500 字符硬上限: {len(hint_agent)}"
    for field_name in ("stage", "lesson_id", "lesson_title", "template", "layer", "get_stage_state", "list_lessons", "suggested_speech", "[say]"):
        assert field_name in hint_agent, f"state_summary_hint 缺少关键说明: {field_name}"

    # 发布包防丢权守卫必须 100% 通过
    manifest = build_manifest(image="ghcr.io/acmol/kids-island-backend:deadbeef", mode="full")
    assert manifest["agent"]["state_summary_hint"] == hint_agent
    zpath = write_zip(manifest, tmp_path / "site917.zip")
    rep = verify_zip_bundle(zpath)
    assert rep["ok"] is True, f"发布包守卫失败: {rep}"


def test_subtitle_speak_advisory_metadata_and_producer_tagging(tmp_path: Path):
    """AC-3：SubtitleSpeak 支持可选 advisory/event_kind；navigate() 与 director 后台自动提示语携带标记，显式命令不误标。"""
    parsed_plain = parse_command({"op": "subtitle.speak", "text": "波波直接发出的指令"}, 32768)
    assert "advisory" not in parsed_plain
    assert "event_kind" not in parsed_plain

    parsed_adv = parse_command(
        {"op": "subtitle.speak", "text": "拖一拖前进积木吧", "advisory": True, "event_kind": "lesson_intro"},
        32768,
    )
    assert parsed_adv["advisory"] is True
    assert parsed_adv["event_kind"] == "lesson_intro"

    client = _mk_app(tmp_path, ai_provider="director")
    pid = _mk_profile(client)
    headers = {"X-Supai-User": OWNER}

    # 切入带开场字幕的课程 -> 后台生成的 subtitle.speak 必须标 advisory=True, event_kind='lesson_intro'
    r_nav = client.post("/api/stage/navigate", json={"profile_id": pid, "lesson_id": "w01-coding-maze"}, headers=headers)
    assert r_nav.status_code == 200, r_nav.text
    events = client.get(f"/api/profiles/{pid}/stage/events?after=0", headers=headers).json()["events"]
    sub_cmds = [e["command"] for e in events if e["command"].get("op") == "subtitle.speak"]
    assert sub_cmds, "切关未产出 subtitle.speak"
    assert sub_cmds[-1].get("advisory") is True
    assert sub_cmds[-1].get("event_kind") == "lesson_intro"

    # Director 后台自动鼓励语 / 卡关 / 护眼也必须带 advisory=True + 准确 event_kind
    director = DirectorEngine(client.app.state.courses)
    done_cmds = director.handle_signal("lesson.completed", {"nickname": "乐乐", "stars": 3, "total_stars": 12})
    done_sub = next(c for c in done_cmds if c.get("op") == "subtitle.speak")
    assert done_sub.get("advisory") is True and done_sub.get("event_kind") == "lesson_completed"

    wrong_cmds = director.handle_signal("stage.wrong", {"nickname": "乐乐", "consecutive_wrong": 2, "lesson_id": "w01-coding-maze"})
    wrong_sub = next(c for c in wrong_cmds if c.get("op") == "subtitle.speak")
    assert wrong_sub.get("advisory") is True and wrong_sub.get("event_kind") == "stage_wrong"

    eye_cmds = director.handle_signal("eyecare.reached", {"nickname": "乐乐"})
    eye_sub = next(c for c in eye_cmds if c.get("op") == "subtitle.speak")
    assert eye_sub.get("advisory") is True and eye_sub.get("event_kind") == "eyecare_reached"

    # Agent 显式下发 subtitle.speak 不应被误标 advisory=True（保留显式播放语义）
    r_cmd = client.post(
        "/api/agent/command",
        json={"profile_id": pid, "commands": [{"op": "subtitle.speak", "text": "波波显式示范"}]},
        headers=headers,
    )
    assert r_cmd.status_code == 200
    events2 = client.get(f"/api/profiles/{pid}/stage/events?after={events[-1]['id']}", headers=headers).json()["events"]
    assert events2[-1]["command"].get("advisory") is None


def test_correction_hint_only_on_mistake_and_pull_api_complete(tmp_path: Path):
    """AC-5：犯错才提醒——非法参数/不存在关卡返回结构化 correction_hint；成功响应零说教且 Pull API 完整可用。"""
    client = _mk_app(tmp_path, ai_provider="none")
    pid = _mk_profile(client)
    headers = {"X-Supai-User": OWNER}

    # 1) 非法 lesson_id -> 404 带 correction_hint 指引调 list_lessons
    r_bad_lid = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "lesson_id": "nonexistent-lesson-917"},
        headers=headers,
    )
    assert r_bad_lid.status_code == 404
    d1 = r_bad_lid.json()["detail"]
    assert isinstance(d1, dict), f"404 detail 应为结构化对象含 correction_hint: {d1}"
    assert "correction_hint" in d1 and "list_lessons" in d1["correction_hint"]

    # 2) 非法 template -> 422 带 correction_hint 与 available_templates
    r_bad_tpl = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "kind": "template", "template": "bogus_tpl_917"},
        headers=headers,
    )
    assert r_bad_tpl.status_code == 422
    d2 = r_bad_tpl.json()["detail"]
    assert isinstance(d2, dict) and "correction_hint" in d2
    assert "available_templates" in d2 and len(d2["available_templates"]) > 0

    # 3) 关键词查无课程 -> 404 带 correction_hint
    r_bad_q = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "query": "完全不存在的外星量子课917"},
        headers=headers,
    )
    assert r_bad_q.status_code == 404
    d3 = r_bad_q.json()["detail"]
    assert isinstance(d3, dict) and "correction_hint" in d3 and "list_lessons" in d3["correction_hint"]

    # 4) 非法 stage_command -> 422 带 correction_hint
    r_bad_cmd = client.post(
        "/api/agent/command",
        json={"profile_id": pid, "commands": [{"op": "bogus.op"}]},
        headers=headers,
    )
    assert r_bad_cmd.status_code == 422
    d4 = r_bad_cmd.json()["detail"]
    assert isinstance(d4, dict) and "correction_hint" in d4 and "search_site_apis" in d4["correction_hint"]

    # 5) 正常成功调用 -> 200 且不携带冗余 correction_hint 说教
    r_ok = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "lesson_id": "w01-coding-maze"},
        headers=headers,
    )
    assert r_ok.status_code == 200
    ok_body = r_ok.json()
    assert "correction_hint" not in ok_body

    # 6) Pull API get_stage_state 仍完整返回星星、时长、薄弱点、配额与管理员信任上下文（不泄露凭据）
    r_pull = client.get(f"/api/agent/state?profile_id={pid}", headers=headers)
    assert r_pull.status_code == 200
    st = r_pull.json()
    assert "correction_hint" not in st
    assert "stars" in st["profile"]
    assert "playtime" in st and "used_seconds" in st["playtime"]
    assert "star_quota" in st and "viewer_is_site_owner_or_admin" in st
    raw_pull = json.dumps(st, ensure_ascii=False)
    assert "goal917-test-secret" not in raw_pull
