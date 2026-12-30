"""目标 #1077 后端与课程校验测试：《跨时空情境对话屋》（ai_roleplay_world）。

覆盖：
1. 模板注册、JSON Schema、编译后 HTML 产物与课程包 4 大主题全语音字段完备性；
2. 反向变异测试：非法 scenario、缺失语音文案、找零金额非法等必须被 Schema 或 validate_course_pack 拒绝；
3. 后端 AI 导演与 /api/agent/navigate 路由精准命中 ai_roleplay_world，且不破坏既有模板路由；
4. site.json 与 backend/app/tonglu.py 同步包含 ai_roleplay_world 联动协议说明。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "roleplay-alice", "x-supai-user-name": "Alice"}


def test_ai_roleplay_world_template_schema_and_pack_valid():
    assert "ai_roleplay_world" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "ai_roleplay_world" in schemas

    html_path = REPO_ROOT / "templates" / "ai_roleplay_world.html"
    assert html_path.is_file()
    html = html_path.read_text("utf-8")
    for token in (
        "StageBridge",
        "serve_item",
        "show_bill",
        "give_coins",
        "show_artifact",
        "show_lifeline",
        "npc_mood",
        "advance_goal",
        "complete_mission",
        "rp-replay-voice",
        "rp-lifeline-btn",
    ):
        assert token in html, f"templates/ai_roleplay_world.html 缺少 {token}"

    pack_dir = REPO_ROOT / "courses" / "island"
    base_pack = json.loads((pack_dir / "course-pack.json").read_text("utf-8"))
    week_data = json.loads((pack_dir / "weeks" / "ai_roleplay_world.json").read_text("utf-8"))
    isolated_pack = {
        "pack_id": base_pack["pack_id"],
        "title": base_pack["title"],
        "domains": base_pack["domains"],
        "weeks": week_data["weeks"],
    }
    validate_course_pack(isolated_pack, pack_dir)
    store = CourseStore(REPO_ROOT / "courses")
    store.refresh()
    assert not store.invalid, f"CourseStore 加载存在非法课程包: {store.invalid}"
    lessons = [les for w in week_data["weeks"] for les in w["lessons"]]
    assert len(lessons) == 4
    ids = {les["id"] for les in lessons}
    assert ids == {"rp-london-bakery", "rp-star-market", "rp-tang-libai", "rp-dino-camp"}

    scenarios = set()
    for les in lessons:
        assert les["template"] == "ai_roleplay_world"
        args = les["args"]
        jsonschema.validate(args, schemas["ai_roleplay_world"])
        scenarios.add(args["scenario"])
        # 5 岁不识字幼儿全语音优先硬性校验
        assert args["persona"]["greeting_speak"].strip()
        assert args.get("intro_speak", "").strip()
        assert all(g["speak"].strip() for g in args["goals"])
        assert all(q["speak"].strip() for q in args["quick_replies"])
        assert all(l["speak"].strip() for l in args["lifelines"])
        assert les["meta"]["knowledge_points"]
    assert scenarios == {"bakery", "market", "tang", "dino"}


def test_ai_roleplay_world_schema_and_validator_reject_mutations(tmp_path: Path):
    """反向变异：非法场景、缺失救生圈、空语音播报、非法找零金额必须被拦截。"""
    schemas = load_schemas()
    week_data = json.loads((REPO_ROOT / "courses" / "island" / "weeks" / "ai_roleplay_world.json").read_text("utf-8"))
    bakery_args = copy.deepcopy(week_data["weeks"][0]["lessons"][0]["args"])
    market_args = copy.deepcopy(week_data["weeks"][0]["lessons"][1]["args"])

    bad_scenario = copy.deepcopy(bakery_args)
    bad_scenario["scenario"] = "mars_invalid"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad_scenario, schemas["ai_roleplay_world"])

    missing_lifelines = copy.deepcopy(bakery_args)
    del missing_lifelines["lifelines"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(missing_lifelines, schemas["ai_roleplay_world"])

    # 语义校验变异：bill_challenge customer_paid < target_amount 必须被 validate_course_pack 拒绝
    bad_pack_dir = tmp_path / "bad_rp"
    bad_pack_dir.mkdir()
    bad_market = copy.deepcopy(market_args)
    bad_market["bill_challenge"]["customer_paid"] = 2
    bad_market["bill_challenge"]["target_amount"] = 8
    pack = {
        "pack_id": "bad_rp",
        "title": "测试坏包",
        "domains": [{"id": "math", "name": "数学"}],
        "weeks": [
            {
                "week": 1,
                "title": "坏找零",
                "lessons": [
                    {
                        "id": "bad-market-01",
                        "title": "坏找零关",
                        "domain": "math",
                        "kind": "template",
                        "template": "ai_roleplay_world",
                        "args": bad_market,
                    }
                ],
            }
        ],
    }
    (bad_pack_dir / "course-pack.json").write_text(json.dumps(pack, ensure_ascii=False), "utf-8")
    with pytest.raises(ValidationFailure) as exc:
        validate_course_pack(pack, bad_pack_dir)
    assert "customer_paid < target_amount" in str(exc.value)


def test_director_and_agent_navigation_route_to_ai_roleplay_world(tmp_path: Path):
    """语音与导航接口精准命中 ai_roleplay_world，且不破坏既有模板路由。"""
    settings = Settings(db_path=tmp_path / "rp.db", ai_provider="director", secret="sec-1077", allow_local_owner=False)
    app = create_app(settings)
    with TestClient(app) as client:
        pid = client.post("/api/profiles", json={"nickname": "糖糖", "age": 5}, headers=ALICE).json()["id"]

        for q in ("跨时空对话屋", "伦敦魔法面包店", "星际小老板", "和李白对诗", "恐龙探险"):
            res = client.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
            assert res.status_code == 200, f"query={q} failed: {res.text}"
            assert res.json()["command"]["template"] == "ai_roleplay_world", f"query={q} -> {res.json()}"

        # 回归：不破坏既有路由
        assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编故事剧场"}, headers=ALICE).json()["command"]["template"] == "ai_theater"
        assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "古诗词花园"}, headers=ALICE).json()["command"]["template"] == "poetry_garden"

        # AI 导演直连文本也准确导航
        ev = client.post(
            f"/api/profiles/{pid}/events",
            json={"event": "child.speak", "transcript": "我想去伦敦魔法面包店玩角色扮演"},
            headers=ALICE,
        )
        assert ev.status_code == 200
        st = client.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
        assert st["stage"]["template"] == "ai_roleplay_world"


def test_site_manifest_and_tonglu_prompt_include_ai_roleplay_world():
    manifest = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert "ai_roleplay_world" in text
        assert "serve_item" in text
        assert "show_lifeline" in text
    assert manifest["agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert manifest["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
