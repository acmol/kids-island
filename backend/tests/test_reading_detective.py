"""目标 #845 后端专项测试：reading_detective 阅读策略小侦探模板、Schema、4 模式确定性校验器、24 关 Meta/覆盖度、导航路由、system_prompt<=4000 守卫、安全与反向变异。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore, _merge_week_modules
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.main import create_app
from backend.app.reading_detective_validator import (
    EXPOSITORY_METHODS,
    QUESTION_CATEGORIES,
    VALID_MODES,
    validate_expository_lab_round,
    validate_predict_clue_round,
    validate_question_note_round,
    validate_reading_detective_round,
    validate_speed_spotlight_round,
)
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-845"}
MAX_SYSTEM_PROMPT_CHARS = 4000


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids845.db",
        ai_provider="director",
        secret="sec-845",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_reading_detective_registered_built_and_schema_valid():
    """reading_detective 已注册、源构建一致、零外链/零内联事件安全合规，且 4 模式示例全量通过 Schema 与语义校验。"""
    assert "reading_detective" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "reading_detective" in schemas

    tpl_file = ROOT / "templates" / "reading_detective.html"
    src_file = ROOT / "templates_src" / "reading_detective.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "reading-detective" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"reading_detective.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"reading_detective.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "reading_detective.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        args = ex["args"]
        jsonschema.validate(args, schemas["reading_detective"])
        modes.add(args["mode"])
        for idx, r in enumerate(args["rounds"], 1):
            errs = validate_reading_detective_round(ex["name"], idx, args["mode"], r)
            assert errs == [], f"{ex['name']} round#{idx} unexpected errors: {errs}"
    assert modes == set(VALID_MODES)


def test_deterministic_reading_validators_positive_and_negative():
    """4 大阅读策略确定性校验器正向合法通过 + 越界索引/非法标签/缺失答案严格拦截。"""
    # 1. predict_clue 正向 & 越界索引/答案缺失负向
    valid_predict = {
        "prompt": "圈线索预测",
        "story_title": "神秘脚印",
        "paragraphs": ["第一段梅花脚印。", "第二段纸箱喵呜声。"],
        "clue_indices": [0, 1],
        "clue_note": "脚印和叫声指向小猫",
        "question": "纸箱里是谁？",
        "options": [
            {"id": "a", "text": "小猫"},
            {"id": "b", "text": "乌龟"},
            {"id": "c", "text": "飞机"},
        ],
        "answer_id": "a",
        "reveal_text": "果然是小花猫！",
    }
    assert validate_predict_clue_round("p1", valid_predict) == []
    bad_predict = copy.deepcopy(valid_predict)
    bad_predict["clue_indices"] = [0, 5]
    assert any("out of bounds" in e for e in validate_predict_clue_round("p1", bad_predict))
    bad_predict2 = copy.deepcopy(valid_predict)
    bad_predict2["answer_id"] = "z"
    assert any("answer_id" in e for e in validate_predict_clue_round("p1", bad_predict2))

    # 2. question_note 正向 & 非法分类/越界句子索引负向
    valid_qnote = {
        "prompt": "贴便签选好问题",
        "passage_title": "蒲公英",
        "sentences": ["句一。", "句二。", "句三。"],
        "sticky_tasks": [
            {"sentence_index": 0, "note_text": "为什么这样比喻？", "category": "craft"},
            {"sentence_index": 2, "note_text": "这给了我们什么启发？", "category": "life"},
        ],
        "value_question": "哪个问题最有价值？",
        "candidate_questions": [
            {"id": "q1", "text": "问题一", "category": "content"},
            {"id": "q2", "text": "问题二", "category": "craft"},
            {"id": "q3", "text": "问题三", "category": "life"},
        ],
        "best_question_id": "q1",
    }
    assert validate_question_note_round("q1", valid_qnote) == []
    bad_qnote = copy.deepcopy(valid_qnote)
    bad_qnote["sticky_tasks"][0]["category"] = "invalid_cat"
    assert any("invalid category" in e for e in validate_question_note_round("q1", bad_qnote))
    bad_qnote2 = copy.deepcopy(valid_qnote)
    bad_qnote2["sticky_tasks"][1]["sentence_index"] = 9
    assert any("out of bounds" in e for e in validate_question_note_round("q1", bad_qnote2))

    # 3. speed_spotlight 正向 & 证据索引越界/异常 cpm 负向
    valid_speed = {
        "prompt": "追光速读",
        "passage_title": "地下快递网",
        "chunks": ["第一块较长文本。", "第二块较长文本。", "第三块较长文本。"],
        "key_chunk_indices": [0, 2],
        "target_cpm": 300,
        "questions": [
            {
                "id": "s1",
                "kind": "central_sentence",
                "prompt": "中心句是什么？",
                "options": [
                    {"id": "a", "text": "选项一"},
                    {"id": "b", "text": "选项二"},
                    {"id": "c", "text": "选项三"},
                ],
                "answer_id": "a",
                "evidence_chunk_index": 0,
            }
        ],
    }
    assert validate_speed_spotlight_round("s1", valid_speed) == []
    bad_speed = copy.deepcopy(valid_speed)
    bad_speed["questions"][0]["evidence_chunk_index"] = 8
    assert any("out of bounds" in e for e in validate_speed_spotlight_round("s1", bad_speed))
    bad_speed2 = copy.deepcopy(valid_speed)
    bad_speed2["target_cpm"] = 999
    assert any("target_cpm" in e for e in validate_speed_spotlight_round("s1", bad_speed2))

    # 4. expository_lab 正向 & 子串不匹配/方法未注册/中心句越界负向
    valid_expo = {
        "prompt": "说明方法解剖",
        "passage_title": "蓝鲸",
        "sentences": ["蓝鲸很大。", "身长可达 30 米。", "像巨大的气球。"],
        "center_sentence_index": 0,
        "available_methods": ["list_numbers", "metaphor"],
        "method_targets": [
            {"sentence_index": 1, "method": "list_numbers", "clue_phrase": "30 米", "effect": "数据准确"},
            {"sentence_index": 2, "method": "metaphor", "clue_phrase": "像巨大的气球", "effect": "生动形象"},
        ],
    }
    assert validate_expository_lab_round("e1", valid_expo) == []
    bad_expo = copy.deepcopy(valid_expo)
    bad_expo["method_targets"][0]["clue_phrase"] = "500 公里"
    assert any("not found in sentences" in e for e in validate_expository_lab_round("e1", bad_expo))
    bad_expo2 = copy.deepcopy(valid_expo)
    bad_expo2["center_sentence_index"] = 4
    assert any("out of bounds" in e for e in validate_expository_lab_round("e1", bad_expo2))
    assert set(QUESTION_CATEGORIES) == {"content", "craft", "life"}
    assert set(EXPOSITORY_METHODS) == {"list_numbers", "compare", "metaphor", "give_example"}


def test_reading_detective_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/reading_detective.json 通过完整校验、覆盖 G3–G5 四模式与全部 42 个语文 KP、懒加载合规且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 404，路径穿越 404
    assert client.get("/courses/island/weeks/reading_detective.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验器（Schema + 确定性阅读策略校验器 + #735 Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    rd_file = island_dir / "weeks" / "reading_detective.json"
    rd_raw = json.loads(rd_file.read_text("utf-8"))

    merged = _merge_week_modules(island_dir, base, [rd_file])
    assert len(merged["weeks"]) >= 6

    rd_only_pack = {**base, "weeks": rd_raw["weeks"]}
    summary = validate_course_pack(rd_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 4
    assert summary["lessons"] == 24
    assert summary["templates"] == {"reading_detective": 24}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），24 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    rd_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "reading_detective"]
    assert len(rd_lessons) == 24

    modes_seen = set()
    stages_seen = set()
    total_rounds = 0
    for les in rd_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "literacy"
        assert len(meta["knowledge_points"]) >= 2
        assert meta["difficulty"] in ("L3", "L4", "L5")
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        modes_seen.add(args["mode"])
        total_rounds += len(args["rounds"])

    assert modes_seen == set(VALID_MODES)
    assert total_rounds == 48
    assert {
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 750（726 + 24），语文 literacy 42/42 (100%) 全实关覆盖
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 750
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]

    lit_cat = next(c for c in cov["by_category"] if c["category"] == "literacy")
    assert lit_cat["covered"] == lit_cat["total"] == 42, f"literacy 覆盖未达 42/42: {lit_cat}"

    kp_to_module = {kp.id: kp.module_id for kp in kcat.knowledge_points}
    covered_modules = set()
    for les in rd_lessons:
        for kp_id in les["meta"]["knowledge_points"]:
            if kp_id in kp_to_module:
                covered_modules.add(kp_to_module[kp_id])
    assert {
        "g3.chinese.classical_reading_writing",
        "g4.chinese.classical_question_writing",
        "g5.chinese.speed_reading_classics_writing",
    } <= covered_modules

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/reading_detective.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/reading_detective.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_reading_detective(tmp_path: Path):
    """语音与导航接口按“阅读策略/预测小侦探/提问批注/速读追光灯/说明方法”精准命中 reading_detective，且不破坏既有模板。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "安安"}, headers=ALICE).json()["id"]

    for q in (
        "我想玩阅读策略小侦探",
        "打开预测小侦探",
        "去做四年级提问批注本",
        "体验五年级速读追光灯",
        "练习说明方法解剖台",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "reading_detective", (q, r.json())

    # 不破坏既有模板路由
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "挑战鸡兔同笼"}, headers=ALICE).json()["command"]["template"] == "word_problem_atelier"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "音序查字典"}, headers=ALICE).json()["command"]["template"] == "idiom_vocab_arena"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "玩古诗飞花令"}, headers=ALICE).json()["command"]["template"] == "poetry_garden"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去玩说明方法和阅读策略小侦探"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "reading_detective"


def test_site_manifest_and_system_prompt_include_reading_detective_and_within_4000_chars():
    """三处 system_prompt 严格一致、纳入 reading_detective 引导且全部 <= 4000 字符。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "reading_detective" in text, f"{label} 缺少 reading_detective 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )


def test_negative_mutations_rejected_by_reading_validator_and_schema():
    """4 模式反向变异验证：索引越界、非法批注分类、原文子串不匹配、答案缺失与非法 mode 必须全部拒绝。"""
    rd_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "reading_detective.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-845",
        "title": "阅读策略小侦探变异测试包",
        "domains": [{"id": "literacy", "name": "语文"}],
        "weeks": copy.deepcopy(rd_weeks),
    }

    # 变异 1：predict_clue 线索索引越界
    m_p = copy.deepcopy(base_pack)
    m_p["weeks"][0]["lessons"][0]["args"]["rounds"][0]["clue_indices"] = [0, 4]
    with pytest.raises(ValidationFailure, match="out of bounds"):
        validate_course_pack(m_p, None, check_assets=False)

    # 变异 2：question_note 最佳问题答案不在候选列表中
    m_q = copy.deepcopy(base_pack)
    m_q["weeks"][1]["lessons"][0]["args"]["rounds"][0]["best_question_id"] = "q_missing"
    with pytest.raises(ValidationFailure, match="must match exactly one option"):
        validate_course_pack(m_q, None, check_assets=False)

    # 变异 3：speed_spotlight 证据语块索引越界
    m_s = copy.deepcopy(base_pack)
    m_s["weeks"][2]["lessons"][0]["args"]["rounds"][0]["questions"][0]["evidence_chunk_index"] = 6
    with pytest.raises(ValidationFailure, match="out of bounds"):
        validate_course_pack(m_s, None, check_assets=False)

    # 变异 4：expository_lab 原文线索短语不存在于目标句中
    m_e = copy.deepcopy(base_pack)
    m_e["weeks"][3]["lessons"][0]["args"]["rounds"][0]["method_targets"][0]["clue_phrase"] = "不存在的短语"
    with pytest.raises(ValidationFailure, match="not found in sentences"):
        validate_course_pack(m_e, None, check_assets=False)

    # 变异 5：JSON Schema 拦截非法 mode
    m_sc = copy.deepcopy(base_pack)
    m_sc["weeks"][0]["lessons"][0]["args"]["mode"] = "illegal_reading_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m_sc, None, check_assets=False)
