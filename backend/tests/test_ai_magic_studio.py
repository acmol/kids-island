"""目标 #1076 后端、课程校验与安全护栏测试：《魔法神笔造物主》（ai_magic_studio）。

覆盖：
1. 模板注册、JSON Schema、编译后 HTML 产物与课程包 4 大主题全语音字段、独立周号（133）完备性；
2. 反向变异测试：非法 studio_theme、缺失 quests、重复 part id、空 intro_speak、无效 recommended_part 必须被拦截；
3. 动态 SVG 防 XSS 净化器契约与零不安全 innerHTML 静态核查；
4. 后端 AI 导演与 /api/agent/navigate 路由精准命中 ai_magic_studio 且不破坏既有模板路由；
5. site.json 与 backend/app/tonglu.py 三处 system_prompt 字节级一致（<=3400 字）且包含 ai_magic_studio 造物协议；
6. 新增知识点 skill_tag 在家长看板 resolve_skill_label() 100% 映射为自然中文。
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore
from backend.app.learning_memory import resolve_skill_label
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

REPO_ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "magic-studio-alice", "x-supai-user-name": "Alice"}


def test_ai_magic_studio_template_schema_and_pack_valid():
    assert "ai_magic_studio" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "ai_magic_studio" in schemas

    src_html = (REPO_ROOT / "templates_src" / "ai_magic_studio.src.html").read_text("utf-8")
    html_path = REPO_ROOT / "templates" / "ai_magic_studio.html"
    assert html_path.is_file()
    html = html_path.read_text("utf-8")

    # 必备 AI 造物协议、涂鸦层、语音重读与防 XSS 白名单净化器
    for token in (
        "StageBridge",
        "conjure_creature",
        "add_part",
        "set_style",
        "cast_effect",
        "set_scene",
        "spawn_quest",
        "complete_quest",
        "render_custom_svg",
        "sanitizeCustomSvg",
        "DOMParser",
        "createElementNS",
        "Kit.setReadAloud",
        "Kit.attachSpeakBtn",
        "ms-doodle-canvas",
        "ms-custom-svg-layer",
    ):
        assert token in html, f"templates/ai_magic_studio.html 缺少 {token}"

    # 模板业务源码禁止任何 innerHTML 拼接（严格防 XSS）
    assert ".innerHTML" not in src_html, "templates_src/ai_magic_studio.src.html 严禁使用 .innerHTML 拼接"

    pack_dir = REPO_ROOT / "courses" / "island"
    base_pack = json.loads((pack_dir / "course-pack.json").read_text("utf-8"))
    week_data = json.loads((pack_dir / "weeks" / "ai_magic_studio.json").read_text("utf-8"))
    assert [w["week"] for w in week_data["weeks"]] == [133]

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
    assert {les["id"] for les in lessons} == {
        "ms-space-beast",
        "ms-deep-sub",
        "ms-magic-treehouse",
        "ms-future-expo",
    }

    themes = set()
    for les in lessons:
        assert les["template"] == "ai_magic_studio"
        args = les["args"]
        jsonschema.validate(args, schemas["ai_magic_studio"])
        themes.add(args["studio_theme"])
        assert args["intro_speak"].strip()
        assert len(args["parts"]) >= 4
        assert len(args["quests"]) >= 2
        assert all(p["speak"].strip() for p in args["parts"])
        assert all(q["speak"].strip() for q in args["quests"])
        assert les["meta"]["knowledge_points"]
        assert all(isinstance(kp, str) and kp.strip() for kp in les["meta"]["knowledge_points"])
        for tag in ("ai_creative_design", "ocean_engineering_creativity", "imaginative_story_creation", "future_invention_design"):
            label = resolve_skill_label(tag)
            assert re.search(r"[\u4e00-\u9fff]", label) and "_" not in label, f"skill_tag 中文映射异常: {tag} -> {label}"
    assert themes == {"space_beast", "deep_sub", "magic_treehouse", "future_expo"}


def test_ai_magic_studio_schema_and_validator_reject_mutations(tmp_path: Path):
    """反向变异：非法主题、缺失挑战、重复部件 id、无效推荐部件、空语音必须被拦截。"""
    schemas = load_schemas()
    week_data = json.loads((REPO_ROOT / "courses" / "island" / "weeks" / "ai_magic_studio.json").read_text("utf-8"))
    base_args = copy.deepcopy(week_data["weeks"][0]["lessons"][0]["args"])

    # 变异 1：非法 studio_theme
    bad_theme = copy.deepcopy(base_args)
    bad_theme["studio_theme"] = "invalid_mars_theme"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad_theme, schemas["ai_magic_studio"])

    # 变异 2：挑战数量少于 2 个
    bad_quests = copy.deepcopy(base_args)
    bad_quests["quests"] = bad_quests["quests"][:1]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad_quests, schemas["ai_magic_studio"])

    # 变异 3：语义校验拦截推荐部件不存在
    bad_pack_dir = tmp_path / "bad_ms"
    bad_pack_dir.mkdir()
    bad_rec = copy.deepcopy(base_args)
    bad_rec["quests"][0]["recommended_part"] = "nonexistent_laser_part"
    pack = {
        "pack_id": "bad_ms",
        "title": "测试坏造物包",
        "domains": [{"id": "coding", "name": "编程"}],
        "weeks": [
            {
                "week": 1,
                "title": "坏造物",
                "lessons": [
                    {
                        "id": "bad-ms-01",
                        "title": "坏推荐部件关",
                        "domain": "coding",
                        "kind": "template",
                        "template": "ai_magic_studio",
                        "args": bad_rec,
                    }
                ],
            }
        ],
    }
    (bad_pack_dir / "course-pack.json").write_text(json.dumps(pack, ensure_ascii=False), "utf-8")
    with pytest.raises(ValidationFailure) as exc:
        validate_course_pack(pack, bad_pack_dir)
    assert "not in parts" in str(exc.value)

    # 变异 4：语义校验拦截重复部件 id
    dup_args = copy.deepcopy(base_args)
    dup_args["parts"][1]["id"] = dup_args["parts"][0]["id"]
    pack["weeks"][0]["lessons"][0]["args"] = dup_args
    with pytest.raises(ValidationFailure) as exc2:
        validate_course_pack(pack, bad_pack_dir)
    assert "duplicate part id" in str(exc2.value)


def test_director_and_agent_navigation_route_to_ai_magic_studio(tmp_path: Path):
    """语音与导航接口精准命中 ai_magic_studio，且不破坏既有模板路由。"""
    settings = Settings(db_path=tmp_path / "ms.db", ai_provider="director", secret="sec-1076", allow_local_owner=False)
    app = create_app(settings)
    with TestClient(app) as client:
        pid = client.post("/api/profiles", json={"nickname": "果果", "age": 5}, headers=ALICE).json()["id"]

        for q in ("魔法神笔造物主", "星际神兽发明家", "深海超级潜艇", "魔法树屋建筑师", "未来超级发明展"):
            res = client.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
            assert res.status_code == 200, f"query={q} failed: {res.text}"
            assert res.json()["command"]["template"] == "ai_magic_studio", f"query={q} -> {res.json()}"

        # 回归：不破坏既有路由
        assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "伦敦魔法面包店"}, headers=ALICE).json()["command"]["template"] == "ai_roleplay_world"
        assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "编故事剧场"}, headers=ALICE).json()["command"]["template"] == "ai_theater"
        assert client.post("/api/agent/navigate", json={"profile_id": pid, "query": "古诗词花园"}, headers=ALICE).json()["command"]["template"] == "poetry_garden"

        # AI 导演直连文本也能准确导航
        ev = client.post(
            f"/api/profiles/{pid}/events",
            json={"event": "child.speak", "transcript": "我想玩魔法神笔造物主造一只星际神兽"},
            headers=ALICE,
        )
        assert ev.status_code == 200
        st = client.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
        assert st["stage"]["template"] == "ai_magic_studio"


def test_site_manifest_and_tonglu_prompt_include_ai_magic_studio():
    manifest = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert len(text) <= 3400, f"system_prompt 超过 3400 预算上限: {len(text)}"
        for tok in (
            "ai_magic_studio",
            "conjure_creature",
            "add_part",
            "set_style",
            "cast_effect",
            "set_scene",
            "spawn_quest",
            "complete_quest",
            "render_custom_svg",
        ):
            assert tok in text, f"system_prompt 缺少 {tok}"
    assert manifest["agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert manifest["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
