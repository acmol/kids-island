"""目标 #1074 后端与 Schema/安全/AI 导演综合测试：《我是小老师 · 教笨笨机器人》（ai_tutor_bot）。

覆盖：
1. ai_tutor_bot 已注册于 KNOWN_TEMPLATES、templates/ai_tutor_bot.html、templates/schemas/ai_tutor_bot.json 及 examples；
2. courses/island/weeks/ai_tutor_bot.json 4 关跨学科（数学/科学/语文/英语）全量通过校验、带 #735 权威知识点且静态直访 404；
3. 变异/反向测试：缺少步骤、非法 scene、全错卡片、缺少语音播报字段均被 validate_course_pack 严格拒绝；
4. AI 导演与 /api/agent/navigate 路由精准命中 ai_tutor_bot，不破坏 ai_theater / science_lab；
5. site.json 与 backend/app/tonglu.py 同步包含 ai_tutor_bot 全部 stage.act 联动协议且严守 system_prompt 预算线。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"X-Supai-User": "u_alice", "X-Supai-Name": "Alice"}


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(
        Settings(
            db_path=tmp_path / "tutor.db",
            courses_dir=REPO_ROOT / "courses",
            templates_dir=REPO_ROOT / "templates",
            frontend_dir=REPO_ROOT / "frontend",
            ai_provider="director",
        )
    )
    return TestClient(app)


def test_ai_tutor_bot_registered_with_schema_and_example():
    """ai_tutor_bot 在 KNOWN_TEMPLATES、templates/、schemas/ 与 examples/ 中齐备且通过校验。"""
    assert "ai_tutor_bot" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "ai_tutor_bot" in schemas
    tpl_html = REPO_ROOT / "templates" / "ai_tutor_bot.html"
    assert tpl_html.is_file()
    html_text = tpl_html.read_text("utf-8")
    for marker in ("StageBridge", "bot_try", "bot_demo_step", "bot_lightbulb", "bot_note", "bot_graduated", "read_aloud"):
        assert marker in html_text, f"templates/ai_tutor_bot.html 缺少 {marker}"

    example_path = REPO_ROOT / "templates" / "schemas" / "examples" / "ai_tutor_bot.json"
    assert example_path.is_file()
    example = json.loads(example_path.read_text("utf-8"))
    jsonschema.validate(example, schemas["ai_tutor_bot"])

    # 反向 Schema 拒绝非法 scene
    bad = copy.deepcopy(example)
    bad["scene"] = "invalid_scene_xyz"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, schemas["ai_tutor_bot"])


def test_island_week_pack_valid_cross_subject_and_security_404(tmp_path: Path):
    """courses/island/weeks/ai_tutor_bot.json 4 关跨学科通过全量校验、带权威 meta，且静态直访与路径穿越返回 404。"""
    week_file = REPO_ROOT / "courses" / "island" / "weeks" / "ai_tutor_bot.json"
    assert week_file.is_file()
    raw = json.loads(week_file.read_text("utf-8"))
    lessons = [les for w in raw["weeks"] for les in w["lessons"]]
    assert len(lessons) == 4
    subjects = {les["args"]["subject"] for les in lessons}
    assert subjects == {"math", "science", "literacy", "english"}
    scenes = {les["args"]["scene"] for les in lessons}
    assert scenes == {"math_concat", "science_float", "chinese_measure", "english_plural"}

    # 全语音硬约束：每一关与每一步、每张示范卡都必须有清晰非空语音脚本文案
    for les in lessons:
        args = les["args"]
        assert str(args.get("intro_speech") or "").strip()
        assert str(args.get("mistake_speech") or "").strip()
        assert str(args.get("graduated_speech") or "").strip()
        assert len(args["steps"]) == 3
        for st in args["steps"]:
            assert str(st.get("speak_prompt") or "").strip()
            assert str(st.get("demo_say") or "").strip()
            for card in st["cards"]:
                assert str(card.get("speak") or "").strip()
        meta = les["meta"]
        assert meta["category"] == "ai_literacy"
        assert "ai.error_correction_feedback" in meta["knowledge_points"]
        assert len(meta["knowledge_points"]) >= 2

    # 独立周包严格校验通过（含 JSON Schema、语义规则与权威 #735 知识点元数据）
    week_pack = {
        "pack_id": "island",
        "title": "我是小老师验证包",
        "domains": [{"id": "coding", "name": "编程与AI启蒙"}],
        "weeks": raw["weeks"],
    }
    validate_course_pack(week_pack, pack_dir=REPO_ROOT / "courses" / "island")

    # API 列表与安全路由校验
    client = _make_client(tmp_path)
    assert client.get("/courses/island/weeks/ai_tutor_bot.json").status_code == 404
    assert client.get("/templates/../../courses/island/weeks/ai_tutor_bot.json").status_code == 404
    assert "ai_tutor_bot" in client.get("/api/templates").json()["templates"]

    pack = client.get("/api/courses/island/catalog", headers=ALICE).json()
    tutor_weeks = [w for w in pack["weeks"] if any(l.get("template") == "ai_tutor_bot" for l in w.get("lessons", []))]
    assert len(tutor_weeks) == 1
    assert "我是小老师" in tutor_weeks[0]["title"]


def test_validator_mutation_rejects_broken_ai_tutor_bot():
    """变异/反向测试：损坏的 ai_tutor_bot 参数必须被 validate_course_pack 拒绝。"""
    example = json.loads((REPO_ROOT / "templates" / "schemas" / "examples" / "ai_tutor_bot.json").read_text("utf-8"))

    def _pack_with(args_obj: dict) -> dict:
        return {
            "pack_id": "mut-tutor",
            "title": "Mutation Test",
            "domains": [{"id": "coding", "name": "编程与AI启蒙"}],
            "weeks": [{
                "week": 1,
                "title": "Test",
                "lessons": [{
                    "id": "mut-tutor-1",
                    "title": "测试小老师",
                    "domain": "coding",
                    "kind": "template",
                    "template": "ai_tutor_bot",
                    "args": args_obj,
                }],
            }],
        }

    # 1) 全错卡片（无正确示范卡，导致无 AI 降级死锁）
    all_wrong = copy.deepcopy(example)
    for c in all_wrong["steps"][0]["cards"]:
        c["correct"] = False
    with pytest.raises(ValidationFailure) as ei1:
        validate_course_pack(_pack_with(all_wrong), pack_dir=REPO_ROOT / "courses" / "island")
    assert "correct card" in str(ei1.value)

    # 2) 步骤不足 3 步
    two_steps = copy.deepcopy(example)
    two_steps["steps"] = two_steps["steps"][:2]
    with pytest.raises(ValidationFailure):
        validate_course_pack(_pack_with(two_steps), pack_dir=REPO_ROOT / "courses" / "island")

    # 3) 卡片缺少语音播报字段 speak
    no_speak = copy.deepcopy(example)
    del no_speak["steps"][0]["cards"][0]["speak"]
    with pytest.raises(ValidationFailure):
        validate_course_pack(_pack_with(no_speak), pack_dir=REPO_ROOT / "courses" / "island")


def test_director_and_agent_navigate_route_to_ai_tutor_bot(tmp_path: Path):
    """语音说“我是小老师 / 教机器人 / 迷糊波比”精准导航到 ai_tutor_bot，且不破坏既有路由。"""
    client = _make_client(tmp_path)
    p = client.post("/api/profiles", json={"nickname": "朵朵"}, headers=ALICE).json()
    pid = p["id"]

    for q in ("打开我是小老师", "我想教笨笨机器人", "找迷糊波比"):
        r = client.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200
        assert r.json()["command"]["template"] == "ai_tutor_bot", f"query={q} 路由错误: {r.json()}"

    # 回归护栏：ai_theater 与 science_lab 路由不受影响
    assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编故事剧场"}, headers=ALICE).json()["command"]["template"] == "ai_theater"
    assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "科学实验"}, headers=ALICE).json()["command"]["template"] == "science_lab"


def test_site_manifest_and_tonglu_prompt_document_ai_tutor_bot():
    """site.json 与 tonglu.py 均包含 ai_tutor_bot 导演协议且完全同步、严守 3400 字预算。"""
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    agent_p = site["agent"]["system_prompt"]
    sa_p = site["site_agent"]["system_prompt"]
    assert agent_p == sa_p == SITE_AGENT_SYSTEM_PROMPT
    assert len(agent_p) <= 3400
    for kw in ("ai_tutor_bot", "bot_try", "bot_demo_step", "bot_lightbulb", "bot_note", "bot_graduated"):
        assert kw in agent_p, f"system_prompt 缺少 {kw}"
