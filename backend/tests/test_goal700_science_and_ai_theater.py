"""目标 #700 后端与课程包回归测试（方向 C：动手科普实验 + AI 语音共创绘本剧场）。

验证要点：
1. science_lab 与 ai_theater 模板已注册且通过 JSON Schema 与示例校验（含反向非法参数拒绝）；
2. age-4-5 与 island 课程包已彻底清除旧版 story_theater 课与 age-4-5 静态 science_svg 死海报；
3. age-4-5 覆盖全部 12 周动手科普实验（含造雨/浮沉/混色等经典实验共 >=15 节）与 >=3 节 AI 语音共创剧场；
4. island 体验包包含旗舰动手实验（造雨/浮沉/混色）与 AI 语音共创剧场，且完整保留 #720 清理与算术/迷宫/语音答题关；
5. 后端 AI 导演与导航接口正确将“故事/剧场/绘本”路由至 ai_theater、将“实验/科普/造雨/浮沉”路由至 science_lab；
6. site.json 与 tonglu.py 系统提示词完整包含动手科普陪玩与 AI 语音共创剧场操控指引。
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-700"}


def _director_client(tmp_path: Path):
    s = Settings(
        db_path=tmp_path / "kids700.db",
        ai_provider="director",
        secret="sec-700",
        allow_local_owner=False,
    )
    return TestClient(create_app(s)), s


def test_new_templates_registered_and_schemas_valid():
    """science_lab 与 ai_theater 在 KNOWN_TEMPLATES、templates/ 与 schemas/ 中齐备且校验通过。"""
    assert "science_lab" in KNOWN_TEMPLATES
    assert "ai_theater" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "science_lab" in schemas and "ai_theater" in schemas

    for tid in ("science_lab", "ai_theater"):
        tpl_file = ROOT / "templates" / f"{tid}.html"
        assert tpl_file.is_file(), f"缺少编译后模板 {tpl_file}"
        html = tpl_file.read_text("utf-8")
        assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
        assert "<script src" not in html
        assert "StageBridge" in html and "Kit" in html

        ex_path = ROOT / "templates" / "schemas" / "examples" / f"{tid}.json"
        examples = json.loads(ex_path.read_text("utf-8"))
        assert len(examples) >= 2
        for ex in examples:
            jsonschema.validate(ex["args"], schemas[tid])

    # 反向校验：非法实验类型与空世界必须被拒绝
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"lab": "nonexistent_lab"}, schemas["science_lab"])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"world": "mars_invalid"}, schemas["ai_theater"])


def test_zero_old_story_theater_and_science_svg_in_active_packs(client):
    """age-4-5 与 island 已彻底下线旧版 story_theater，且 age-4-5 已清除 12 张静态科普死海报。"""
    for pack_id in ("age-4-5", "island"):
        cat = client.get(f"/api/courses/{pack_id}/catalog").json()
        lessons = [l for w in cat["weeks"] for l in w["lessons"]]
        old_stories = [l["id"] for l in lessons if l.get("template") == "story_theater"]
        assert old_stories == [], f"{pack_id} 仍残留旧版 story_theater: {old_stories}"

    age_pack = json.loads((ROOT / "courses" / "age-4-5" / "course-pack.json").read_text("utf-8"))
    age_lessons = [l for w in age_pack["weeks"] for l in w["lessons"]]
    old_science_imgs = [l["id"] for l in age_lessons if l.get("domain") == "science" and l.get("kind") == "image"]
    assert old_science_imgs == [], f"age-4-5 仍残留静态科普海报: {old_science_imgs}"

    labs = [l for l in age_lessons if l.get("template") == "science_lab"]
    theaters = [l for l in age_lessons if l.get("template") == "ai_theater"]
    assert len(labs) >= 15, f"age-4-5 应包含 >=15 节动手科普实验，实际 {len(labs)}"
    assert len(theaters) >= 3, f"age-4-5 应包含 >=3 节 AI 语音共创剧场，实际 {len(theaters)}"
    lab_kinds = {l["args"]["lab"] for l in labs}
    expected_labs = {
        "brush_teeth", "rain_cycle", "tidy_room", "float_sink", "day_night",
        "traffic_safety", "rainbow_prism", "color_mix", "breath_windmill",
        "ant_trail", "seesaw_share", "butterfly_life", "dino_dig",
        "digestion_slide", "rocket_eco",
    }
    assert expected_labs <= lab_kinds, f"缺少动手科普实验类型: {expected_labs - lab_kinds}"

    # 目标 #1151：island 原体验周的重复试玩关已移除，旧链接平滑重定向至 age-4-5 正式课；island 专题包保留全部正式科学实验课
    island_cat = client.get("/api/courses/island/catalog").json()
    island_lessons = {l["id"]: l for w in island_cat["weeks"] for l in w["lessons"]}
    for lid in ("island-lab-rain", "island-lab-float", "island-lab-color", "island-ai-theater"):
        assert lid not in island_lessons, f"island 不应再残留体验关 {lid}"
        r_redir = client.get(f"/api/courses/island/lessons/{lid}")
        assert r_redir.status_code == 200 and r_redir.json()["redirected_from"] == lid
    assert any(l.get("template") == "science_lab" for l in island_lessons.values())

    # API 模板列表包含两个新模板
    tpls = client.get("/api/templates").json()["templates"]
    assert "science_lab" in tpls and "ai_theater" in tpls


def test_director_and_agent_navigation_route_to_science_lab_and_ai_theater(tmp_path):
    """语音说“做实验/造雨/浮沉”路由至 science_lab，说“讲故事/绘本剧场”路由至 ai_theater。"""
    c, _ = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "乐乐"}, headers=ALICE).json()["id"]

    r1 = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "query": "我想做造雨科普实验"},
        headers=ALICE,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["command"]["template"] == "science_lab"

    r2 = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "query": "我想玩讲故事绘本剧场"},
        headers=ALICE,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["command"]["template"] == "ai_theater"

    # 孩子直接口头说“讲个故事” / “做科学实验”经黄金节点也路由到新模板
    ev1 = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波我想做科学实验"},
        headers=ALICE,
    )
    assert ev1.status_code == 200
    st1 = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st1["stage"]["template"] == "science_lab"

    ev2 = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波我们来编故事吧"},
        headers=ALICE,
    )
    assert ev2.status_code == 200
    st2 = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st2["stage"]["template"] == "ai_theater"


def test_site_manifest_and_system_prompt_include_new_templates_guidance():
    """site.json 与 tonglu.py 均包含 science_lab 与 ai_theater 的实时陪玩与舞台操控说明。"""
    from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert "science_lab" in text
        assert "ai_theater" in text


def test_validator_rejects_broken_science_lab_and_ai_theater():
    """变异/反向测试：损坏的 science_lab / ai_theater 参数必须被 validate_course_pack 拒绝。"""
    bad_pack = {
        "pack_id": "bad-700",
        "title": "坏包",
        "domains": [{"id": "science", "name": "科普"}],
        "weeks": [
            {
                "week": 1,
                "title": "W1",
                "lessons": [
                    {
                        "id": "bad-lab",
                        "title": "坏实验",
                        "domain": "science",
                        "kind": "template",
                        "template": "science_lab",
                        "args": {"lab": "unknown_magic"},
                    }
                ],
            }
        ],
    }
    with pytest.raises(ValidationFailure):
        validate_course_pack(bad_pack, None, check_assets=False)


def test_all_new_science_and_theater_lessons_have_multi_point_meta(client):
    """目标 #735 对接：所有新建 science_lab 与 ai_theater 关卡均带规范 meta 且含 >=2 个权威知识点 ID。"""
    from backend.app.knowledge import load_knowledge_catalog

    cat_kps = set(load_knowledge_catalog().kp_map.keys())
    checked = 0
    for pack_id in ("age-4-5", "island"):
        cat = client.get(f"/api/courses/{pack_id}/catalog").json()
        for w in cat["weeks"]:
            for les in w["lessons"]:
                if les.get("template") not in ("science_lab", "ai_theater"):
                    continue
                checked += 1
                meta = les.get("meta")
                assert isinstance(meta, dict), f"{pack_id}/{les['id']} 缺少 meta 字段"
                assert meta.get("category") in ("science", "habit_safety", "language", "ai_literacy", "literacy"), f"{les['id']} category 不合法: {meta}"
                kps = meta.get("knowledge_points")
                assert isinstance(kps, list) and len(kps) >= 2, f"{les['id']} 应包含多个知识点: {kps}"
                assert all(k in cat_kps for k in kps), f"{les['id']} 存在未在权威总清单登记的知识点: {kps}"
                if les.get("id", "").startswith(("phys-", "life-", "body-", "astro-", "earth-", "eng-")):
                    assert meta.get("difficulty") in ("L3", "L4")
                    assert meta.get("age_range") in ("7-8", "8-9", "9-10", "9-11", "10-11")
                else:
                    assert meta.get("difficulty") in ("L1", "L2", "L3")
                    assert meta.get("age_range") == "4-5"
    assert checked >= 26, f"期望至少 26 节新建科普/剧场关带 meta，实际 {checked}"
