"""目标 #1078 后端与课程包回归测试：《AI 脑洞急转弯擂台》（ai_brain_teaser）。

验证要点：
1. ai_brain_teaser 模板注册在 KNOWN_TEMPLATES、/api/templates、templates/ai_brain_teaser.html 与 JSON Schema 中；
2. 零外链自包含，包含 StageBridge 与 Kit.speak，不绕过 Kit.speak 直接裸调 speechSynthesis.speak；
3. 首发 4 关共 22 道分龄脑筋急转弯全部接入 island 课程包（week 121），首关面向 4-6 岁低龄幼儿，每题含 3 级渐进提示、语义要点与 3 个备选脑洞卡；
4. 每关 meta.knowledge_points 均在权威知识库登记，且通过 validate_course_pack 校验；
5. 反向/变异校验：缺少 3 条不同提示或备选卡正答数不为 1 时，validate_course_pack 严格拒绝；
6. 语音与导航接口精准将“脑筋急转弯/猜谜/脑洞擂台”路由至 ai_brain_teaser；
7. site.json 与 backend/app/tonglu.py 系统提示词均含 ai_brain_teaser 全量 stage.act 联动说明，且严守 3400 字符预算上限。
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.knowledge import load_knowledge_catalog
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack
from tools.build_site_zip import SYSTEM_PROMPT_BUDGET_LIMIT

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-1078"}


def _director_client(tmp_path: Path):
    s = Settings(
        db_path=tmp_path / "kids1078.db",
        ai_provider="director",
        secret="sec-1078",
        allow_local_owner=False,
    )
    return TestClient(create_app(s)), s


def test_ai_brain_teaser_template_schema_and_self_contained():
    """ai_brain_teaser 模板、Schema 与示例齐备，自包含零外链且严格通过 Kit.speak 发声。"""
    assert "ai_brain_teaser" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "ai_brain_teaser" in schemas

    tpl_file = ROOT / "templates" / "ai_brain_teaser.html"
    assert tpl_file.is_file(), f"缺少编译后模板 {tpl_file}"
    html = tpl_file.read_text("utf-8")
    assert "http://" not in html.replace("http://www.w3.org", "")
    assert "https://" not in html
    assert "<script src" not in html
    assert "StageBridge" in html and "Kit.speak" in html

    # 源码本身不得绕过 Kit.speak 直接裸调 speechSynthesis.speak（防重叠红线）
    src_html = (ROOT / "templates_src" / "ai_brain_teaser.src.html").read_text("utf-8")
    assert "speechSynthesis.speak" not in src_html

    ex_path = ROOT / "templates" / "schemas" / "examples" / "ai_brain_teaser.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    assert len(examples) >= 2
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["ai_brain_teaser"])


def test_four_levels_and_22_riddles_in_island_pack_and_catalog(client):
    """island 课程包完整接入 4 关共 22 道分龄脑筋急转弯，且全部知识点合法登记。"""
    tpls = client.get("/api/templates").json()["templates"]
    assert "ai_brain_teaser" in tpls

    cat = client.get("/api/courses/island/catalog").json()
    lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "ai_brain_teaser"]
    assert len(lessons) == 4, f"期望 4 个脑筋急转弯关卡，实际 {len(lessons)}"

    expected_ids = ["bt-k45-animals", "bt-g12-hanzi", "bt-g23-campus", "bt-g34-math"]
    assert [l["id"] for l in lessons] == expected_ids

    cat_kps = set(load_knowledge_catalog().kp_map.keys())
    raw_week = json.loads((ROOT / "courses" / "island" / "weeks" / "ai_brain_teaser.json").read_text("utf-8"))
    raw_lessons = raw_week["weeks"][0]["lessons"]

    total_riddles = 0
    for les in raw_lessons:
        meta = les.get("meta") or {}
        kps = meta.get("knowledge_points") or []
        assert len(kps) >= 2, f"{les['id']} 至少包含 2 个知识点"
        assert all(k in cat_kps for k in kps), f"{les['id']} 含未登记知识点: {kps}"
        riddles = les["args"]["riddles"]
        assert 5 <= len(riddles) <= 6, f"{les['id']} 题数应在 5~6 题，实际 {len(riddles)}"
        total_riddles += len(riddles)
        for r in riddles:
            assert len(r["hints"]) == 3
            assert len(r["accepted_points"]) >= 1
            assert sum(1 for c in r["choices"] if c["is_answer"]) == 1
    assert total_riddles == 22, f"期望 22 道题，实际 {total_riddles}"

    # 首关面向 4-6 岁低龄幼儿
    first = raw_lessons[0]
    assert first["meta"]["age_range"] == "4-6"
    assert first["meta"]["difficulty"] == "L1"


def test_validator_rejects_broken_ai_brain_teaser_variants():
    """变异/反向测试：损坏的提示数或备选卡正答数必须被 validate_course_pack 拒绝。"""
    base_riddle = {
        "id": "r1",
        "icon": "rooster",
        "question": "什么鸡从来不下蛋？",
        "answer": "公鸡",
        "explanation": "只有母鸡会下蛋，大公鸡不下蛋哦！",
        "accepted_points": ["公鸡"],
        "hints": ["提示一", "提示二", "提示三"],
        "choices": [
            {"id": "c1", "label": "公鸡", "icon": "rooster", "is_answer": True},
            {"id": "c2", "label": "母鸡", "icon": "egg", "is_answer": False},
            {"id": "c3", "label": "小鸭", "icon": "duck", "is_answer": False},
        ],
    }

    def _pack_with(riddles):
        return {
            "pack_id": "bad-1078",
            "title": "坏脑洞包",
            "domains": [{"id": "literacy", "name": "识字与表达"}],
            "weeks": [
                {
                    "week": 1,
                    "title": "W1",
                    "lessons": [
                        {
                            "id": "bad-bt",
                            "title": "坏题关",
                            "domain": "literacy",
                            "kind": "template",
                            "template": "ai_brain_teaser",
                            "args": {"title": "测试", "riddles": riddles},
                        }
                    ],
                }
            ],
        }

    # 1) 备选卡出现 2 个正确答案 -> 必须拒绝
    bad_choices_riddle = json.loads(json.dumps(base_riddle))
    bad_choices_riddle["choices"][1]["is_answer"] = True
    with pytest.raises(ValidationFailure):
        validate_course_pack(_pack_with([bad_choices_riddle, dict(base_riddle, id="r2"), dict(base_riddle, id="r3")]), None, check_assets=False)

    # 2) 3 条提示重复 -> 必须拒绝
    dup_hints_riddle = json.loads(json.dumps(base_riddle))
    dup_hints_riddle["hints"] = ["一样", "一样", "一样"]
    with pytest.raises(ValidationFailure):
        validate_course_pack(_pack_with([dup_hints_riddle, dict(base_riddle, id="r2"), dict(base_riddle, id="r3")]), None, check_assets=False)


def test_director_and_agent_navigation_route_to_ai_brain_teaser(tmp_path):
    """语音说“脑筋急转弯/猜谜”与 /api/agent/navigate 均精准路由至 ai_brain_teaser。"""
    c, _ = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "豆豆"}, headers=ALICE).json()["id"]

    r1 = c.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "query": "我想玩脑筋急转弯"},
        headers=ALICE,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["command"]["template"] == "ai_brain_teaser"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波我们来玩脑筋急转弯猜谜吧"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "ai_brain_teaser"


def test_site_manifest_and_tonglu_prompt_include_ai_brain_teaser_within_budget():
    """site.json 与 tonglu.py 系统提示词含 ai_brain_teaser 全部指令且严守 <=3400 预算。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert "ai_brain_teaser" in text
        for act_name in ("reveal_hint", "npc_react", "judge_answer", "flip_answer", "next_riddle", "switch_mode", "complete_round"):
            assert act_name in text, f"提示词缺少 {act_name}"
        assert len(text) <= SYSTEM_PROMPT_BUDGET_LIMIT, f"提示词超预算 {len(text)} > {SYSTEM_PROMPT_BUDGET_LIMIT}"
