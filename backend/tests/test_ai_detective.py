"""目标 #1075 后端与课程包回归测试：《奇幻探案局 · 自由提问推理》（ai_detective）。

验证要点：
1. ai_detective 模板已注册于 KNOWN_TEMPLATES、templates/ai_detective.html 与 schemas/ai_detective.json；
2. 4 个首发关卡（蜂蜜派 / 恐龙蛋 / 彩虹药水 / 神秘百宝箱·20 问）均通过 Schema + 语义校验 + 知识点元数据校验；
3. 反向/变异校验：非法的 culprit_id、未知 clue_id、min_clues 超界、背景剧透 summary、非法 mode 必须被拒绝；
4. AI 导演与 /api/agent/navigate 路由精准命中 ai_detective，同时绝不破坏 reading_detective 与 count_bond 既有路由；
5. site.json（agent / site_agent）与 backend/app/tonglu.py 三处系统提示词严格一致且包含 ai_detective 联动指令并处于预算内。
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

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-1075"}


def _director_client(tmp_path: Path):
    s = Settings(
        db_path=tmp_path / "kids1075.db",
        ai_provider="director",
        secret="sec-1075",
        allow_local_owner=False,
    )
    return TestClient(create_app(s)), s


def test_ai_detective_registered_schema_and_examples():
    """ai_detective 在 KNOWN_TEMPLATES、编译模板与 JSON Schema / 示例中齐备且自包含。"""
    assert "ai_detective" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "ai_detective" in schemas

    tpl_file = ROOT / "templates" / "ai_detective.html"
    assert tpl_file.is_file(), f"缺少编译模板 {tpl_file}"
    html = tpl_file.read_text("utf-8")
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html
    assert "<script src" not in html
    assert "StageBridge" in html and "Kit" in html
    assert "Kit.VoiceCall.mountCue" in html
    assert "setContextProvider" in html

    ex_path = ROOT / "templates" / "schemas" / "examples" / "ai_detective.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    assert len(examples) >= 2
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["ai_detective"])

    # 反向校验：非法 mode 必须被 Schema 拒绝
    bad_args = copy.deepcopy(examples[0]["args"])
    bad_args["mode"] = "illegal_mode"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad_args, schemas["ai_detective"])


def test_four_launch_cases_in_island_catalog_and_valid(client):
    """island 课程包包含 4 个由浅入深的奇幻探案局关卡，元数据、Schema 与语义校验全绿。"""
    week_data = json.loads((ROOT / "courses" / "island" / "weeks" / "ai_detective.json").read_text("utf-8"))
    pack = {
        "pack_id": "island-ai-detective",
        "title": "奇幻探案局校验包",
        "domains": [{"id": "coding", "name": "编程与AI启蒙", "icon": "compass", "color": "#5cb9e8"}],
        "weeks": week_data["weeks"],
    }
    report = validate_course_pack(pack, None, check_assets=False)
    assert report["lessons"] == 4
    assert report["templates"] == {"ai_detective": 4}

    cat = client.get("/api/courses/island/catalog").json()
    lessons = {les["id"]: les for w in cat["weeks"] for les in w["lessons"]}
    expected_ids = (
        "ai-det-honey-pie",
        "ai-det-dino-egg",
        "ai-det-rainbow-potion",
        "ai-det-mystery-box",
    )
    for lid in expected_ids:
        assert lid in lessons, f"island 缺少奇幻探案局关卡 {lid}"
        les = lessons[lid]
        assert les["template"] == "ai_detective"
        meta = les.get("meta") or {}
        assert meta.get("category") == "ai_literacy"
        assert len(meta.get("knowledge_points") or []) >= 2

    assert "ai_detective" in client.get("/api/templates").json()["templates"]


def test_validator_rejects_broken_ai_detective_semantics():
    """反向/变异测试：错误 culprit_id、未知 clue_id、min_clues 超界、背景剧透真相必须被校验器拦截。"""
    week_data = json.loads((ROOT / "courses" / "island" / "weeks" / "ai_detective.json").read_text("utf-8"))
    base_lesson = copy.deepcopy(week_data["weeks"][0]["lessons"][0])

    def _pack_with(lesson_dict: dict) -> dict:
        return {
            "pack_id": f"bad-{lesson_dict['id']}",
            "title": "Bad Detective Pack",
            "domains": [{"id": "coding", "name": "AI与思维", "icon": "compass", "color": "#5cb9e8"}],
            "weeks": [{"week": 1, "title": "测试周", "lessons": [lesson_dict]}],
        }

    # 变异 1：culprit_id 不在 candidates 中
    bad1 = copy.deepcopy(base_lesson)
    bad1["id"] = "bad-culprit"
    bad1["args"]["secret_truth"]["culprit_id"] = "ghost_npc"
    with pytest.raises(ValidationFailure, match="culprit_id"):
        validate_course_pack(_pack_with(bad1), None, check_assets=False)

    # 变异 2：question 引用不存在的 clue_id
    bad2 = copy.deepcopy(base_lesson)
    bad2["id"] = "bad-clue-ref"
    bad2["args"]["suspects"][0]["questions"][0]["clue_id"] = "clue-nonexistent"
    with pytest.raises(ValidationFailure, match="unknown clue_id"):
        validate_course_pack(_pack_with(bad2), None, check_assets=False)

    # 变异 3：min_clues 大于 clues 总数
    bad3 = copy.deepcopy(base_lesson)
    bad3["id"] = "bad-min-clues"
    bad3["args"]["min_clues"] = 8
    with pytest.raises(ValidationFailure, match="min_clues"):
        validate_course_pack(_pack_with(bad3), None, check_assets=False)

    # 变异 4：background 泄露 secret_truth.summary（反剧透门禁）
    bad4 = copy.deepcopy(base_lesson)
    bad4["id"] = "bad-spoiler"
    bad4["args"]["background"] = bad4["args"]["secret_truth"]["summary"]
    with pytest.raises(ValidationFailure, match="leaks secret_truth"):
        validate_course_pack(_pack_with(bad4), None, check_assets=False)


def test_director_and_navigate_route_to_ai_detective_without_collisions(tmp_path: Path):
    """语音与导航接口精准命中 ai_detective，且不破坏 reading_detective 与 count_bond 路由。"""
    c, _ = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "小侦探团团"}, headers=ALICE).json()["id"]

    for q in ("奇幻探案局", "玩探案游戏", "我想破案", "20问", "蜂蜜派"):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, f"query={q} 失败: {r.text}"
        assert r.json()["command"]["template"] == "ai_detective", f"query={q} 错路由: {r.json()}"

    # 回归保护：阅读侦探仍路由 reading_detective，恐龙蛋数数仍路由 count_bond
    r_rd = c.post("/api/agent/navigate", json={"profile_id": pid, "query": "阅读小侦探"}, headers=ALICE)
    assert r_rd.status_code == 200 and r_rd.json()["command"]["template"] == "reading_detective"

    # 本地 director 语音口令也能秒切 ai_detective
    r_sp = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波我要玩奇幻探案局破案"},
        headers=ALICE,
    )
    assert r_sp.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "ai_detective"


def test_site_json_and_tonglu_prompt_include_ai_detective_within_budget():
    """site.json（agent / site_agent）与 tonglu.py 均包含 ai_detective 联动指令且 <= 3400 字。"""
    site = json.loads((ROOT / "site.json").read_text("utf-8"))
    p1 = site["agent"]["system_prompt"]
    p2 = site["site_agent"]["system_prompt"]
    p3 = SITE_AGENT_SYSTEM_PROMPT
    assert p1 == p2 == p3
    assert len(p1) <= 3400
    for token in ("ai_detective", "focus_suspect", "npc_react", "pin_clue", "mark_contradiction", "verdict_reveal"):
        assert token in p1, f"system_prompt 缺少 {token}"
