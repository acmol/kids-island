"""目标 #844 后端专项测试：english_reader 分级英语互动绘本馆模板、Schema、确定性校验器、25 关 Meta/覆盖度、导航路由、system_prompt<=4000 守卫、安全与反向变异。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.courses import CourseStore, _merge_week_modules
from backend.app.english_reader_rules import (
    GRADE_SPECS,
    sentence_contains_word,
    validate_english_reader_args,
)
from backend.app.knowledge import compute_coverage, load_knowledge_catalog
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-844"}
MAX_SYSTEM_PROMPT_CHARS = 4000


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids844.db",
        ai_provider="director",
        secret="sec-844",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_english_reader_registered_built_and_schema_valid():
    """english_reader 已注册、源构建一致、零外链/无内联事件安全合规，示例全部通过 Schema 与校验器。"""
    assert "english_reader" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "english_reader" in schemas

    tpl_file = ROOT / "templates" / "english_reader.html"
    src_file = ROOT / "templates_src" / "english_reader.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "english-reader" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"english_reader.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"english_reader.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "english_reader.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    assert len(examples) >= 2
    tiers = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["english_reader"])
        assert validate_english_reader_args(ex["args"]) == []
        tiers.add(ex["args"]["vocab_tier"])
    assert tiers == {"picture", "definition"}


def test_english_reader_validator_positive_and_negative_rules():
    """确定性校验器正向/负向用例：分级码、蓝思区间、词汇对齐、3 类互动任务与 XSS 拦截。"""
    assert sentence_contains_word("He shares sweet apples.", "share") is True
    assert sentence_contains_word("Autumn paints every maple leaf.", "paint") is True
    assert sentence_contains_word("A tiny seed sleeps.", "rocket") is False

    ex_path = ROOT / "templates" / "schemas" / "examples" / "english_reader.json"
    base_g1 = copy.deepcopy(json.loads(ex_path.read_text("utf-8"))[0]["args"])
    assert validate_english_reader_args(base_g1) == []

    # 1. RAZ 等级与年级不匹配（G1 不能用 RAZ U）
    bad_raz = copy.deepcopy(base_g1)
    bad_raz["raz_level"] = "U"
    errs = validate_english_reader_args(bad_raz)
    assert any("requires raz_level" in e for e in errs), errs

    # 2. 蓝思值越界
    bad_lex = copy.deepcopy(base_g1)
    bad_lex["lexile"] = "920L"
    errs = validate_english_reader_args(bad_lex)
    assert any("lexile" in e and "out of range" in e for e in errs), errs

    # 3. 词汇卡片层级不匹配（G1 应为 picture）
    bad_tier = copy.deepcopy(base_g1)
    bad_tier["vocab_tier"] = "definition"
    errs = validate_english_reader_args(bad_tier)
    assert any("requires vocab_tier='picture'" in e for e in errs), errs

    # 4. focus_words 不在句子中
    bad_fw = copy.deepcopy(base_g1)
    bad_fw["pages"][0]["sentences"][0]["focus_words"] = ["puppy"]
    errs = validate_english_reader_args(bad_fw)
    assert any("not found in sentence" in e for e in errs), errs

    # 5. scene_fill 答案不在选项中
    bad_fill = copy.deepcopy(base_g1)
    bad_fill["tasks"][0]["answer"] = "cloudy"
    errs = validate_english_reader_args(bad_fill)
    assert any("not in options" in e for e in errs), errs

    # 6. 缺少 speak_echo 任务
    bad_tasks = copy.deepcopy(base_g1)
    bad_tasks["tasks"] = bad_tasks["tasks"][:2]
    errs = validate_english_reader_args(bad_tasks)
    assert any("speak_echo" in e for e in errs), errs

    # 7. XSS 脚本片段拦截
    bad_xss = copy.deepcopy(base_g1)
    bad_xss["pages"][0]["caption_cn"] = "hello <script>alert(1)</script>"
    errs = validate_english_reader_args(bad_xss)
    assert any("unsafe text pattern" in e for e in errs), errs


def test_english_reader_week_pack_25_lessons_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/english_reader.json 25 关全通过校验、覆盖 G1–G5 全部英语 KP、支持懒加载且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 404，路径穿越 404
    assert client.get("/courses/island/weeks/english_reader.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验（Schema + english_reader_rules + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    er_file = island_dir / "weeks" / "english_reader.json"
    er_raw = json.loads(er_file.read_text("utf-8"))

    merged = _merge_week_modules(island_dir, base, [er_file])
    assert len(merged["weeks"]) >= 7

    er_only_pack = {**base, "weeks": er_raw["weeks"]}
    summary = validate_course_pack(er_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 5
    assert summary["lessons"] == 25
    assert summary["templates"] == {"english_reader": 25}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），25 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    er_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "english_reader"]
    assert len(er_lessons) == 25

    grades_seen = set()
    genres_seen = set()
    task_types_seen = set()
    stages_seen = set()
    for les in er_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "english"
        assert len(meta["knowledge_points"]) >= 2
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        grades_seen.add(args["grade"])
        genres_seen.add(args["genre"])
        for t in args["tasks"]:
            task_types_seen.add(t["type"])

    assert grades_seen == set(GRADE_SPECS.keys())
    assert genres_seen == {"fiction", "nonfiction"}
    assert {"scene_fill", "story_match", "story_order", "speak_echo"} <= task_types_seen
    assert {
        "grade1_up", "grade1_down",
        "grade2_up", "grade2_down",
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 知识图谱覆盖度：全站 173 KP 零改动，english 学科 22/22（100%）全覆盖
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 724
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]
    eng_cat = next(c for c in cov["by_category"] if c["category"] == "english")
    assert eng_cat["covered"] == eng_cat["total"] == 22
    assert eng_cat["missing_points_total"] == 0

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/english_reader.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/english_reader.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_english_reader(tmp_path: Path):
    """语音与导航接口精准命中 english_reader，且不破坏 english_phonics_lab / ai_theater 既有路由。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "安安"}, headers=ALICE).json()["id"]

    for q in (
        "我想看英语绘本",
        "打开分级阅读绘本馆",
        "读一篇 RAZ 英文故事",
        "看看英语科普阅读",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "english_reader", (q, r.json())

    # 不破坏既有自然拼读与共创剧场导航
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "自然拼读 phonics"}, headers=ALICE).json()["command"]["template"] == "english_phonics_lab"
    assert c.post("/api/agent/navigate", json={"profile_id": pid, "query": "编故事剧场"}, headers=ALICE).json()["command"]["template"] == "ai_theater"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去英语绘本馆看蓝思绘本"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "english_reader"


def test_site_manifest_and_system_prompt_include_english_reader_and_within_4000_chars():
    """三处 system_prompt 严格一致、纳入 english_reader 引导且全部 <= 4000 字符。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "english_reader" in text, f"{label} 缺少 english_reader 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )


def test_negative_mutations_rejected_by_english_reader_validator_and_schema():
    """课程包级反向变异测试：篡改 story_order 排列、speak_echo 关键词或非法 scene 必须全部拒绝。"""
    er_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "english_reader.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-844",
        "title": "分级英语绘本变异测试包",
        "domains": [{"id": "english", "name": "英语"}],
        "weeks": copy.deepcopy(er_weeks),
    }

    # 变异 1：story_order 的 correct_order 含有不存在的卡片 ID
    m1 = copy.deepcopy(base_pack)
    m1["weeks"][0]["lessons"][2]["args"]["tasks"][1]["correct_order"] = ["c1", "c2", "ghost"]
    with pytest.raises(ValidationFailure, match="must be a permutation"):
        validate_course_pack(m1, None, check_assets=False)

    # 变异 2：speak_echo 的关键词未出现在目标句中
    m2 = copy.deepcopy(base_pack)
    m2["weeks"][0]["lessons"][0]["args"]["tasks"][2]["keywords"] = ["share", "spaceship"]
    with pytest.raises(ValidationFailure, match="not found in target_sentence"):
        validate_course_pack(m2, None, check_assets=False)

    # 变异 3：JSON Schema 拒绝非法 scene 名称
    m3 = copy.deepcopy(base_pack)
    m3["weeks"][0]["lessons"][0]["args"]["cover_scene"] = "illegal_scene_999"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m3, None, check_assets=False)
