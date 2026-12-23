"""目标 #801 后端专项测试：idiom_vocab_arena 查字典小侦探与词语成语擂台模板、Schema、语义校验、Meta 覆盖、导航路由、system_prompt<=4000 守卫、安全与反向变异。"""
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
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-801"}
MAX_SYSTEM_PROMPT_CHARS = 4000

PG_FORBIDDEN_IDIOMS = {
    "坐井观天", "亡羊补牢", "揠苗助长", "画龙点睛", "刻舟求剑",
    "狐假虎威", "掩耳盗铃", "春暖花开", "骄阳似火", "秋高气爽",
    "冰天雪地", "百发百中", "四面八方", "提心吊胆", "手忙脚乱",
}


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids801.db",
        ai_provider="director",
        secret="sec-801",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_idiom_vocab_arena_registered_built_and_schema_valid():
    """idiom_vocab_arena 已注册、源构建一致、零外链/零内联事件安全合规，且 4 模式示例全量通过 Schema 校验。"""
    assert "idiom_vocab_arena" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "idiom_vocab_arena" in schemas

    tpl_file = ROOT / "templates" / "idiom_vocab_arena.html"
    src_file = ROOT / "templates_src" / "idiom_vocab_arena.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "idiom-vocab-arena" in html

    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"idiom_vocab_arena.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"idiom_vocab_arena.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "idiom_vocab_arena.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["idiom_vocab_arena"])
        modes.add(ex["args"]["mode"])
    assert modes == {"pinyin_dict", "radical_dict", "polyphone_theater", "vocab_idiom_arena"}


def test_idiom_vocab_arena_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/idiom_vocab_arena.json 通过完整校验、覆盖 G2–G5 四大玩法与核心 KP、与 #796 零重复、支持懒加载且屏蔽静态直访。"""
    # 1. 安全：静态直访原始 JSON 被屏蔽 404，路径穿越 404
    assert client.get("/courses/island/weeks/idiom_vocab_arena.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验器（Schema + 语义 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    iva_file = island_dir / "weeks" / "idiom_vocab_arena.json"
    iva_text = iva_file.read_text("utf-8")
    iva_raw = json.loads(iva_text)

    # 与 #796 成语寓言剧场零重复
    overlap = [x for x in PG_FORBIDDEN_IDIOMS if x in iva_text]
    assert overlap == [], f"与 #796 poetry_garden 成语重叠: {overlap}"

    merged = _merge_week_modules(island_dir, base, [iva_file])
    assert len(merged["weeks"]) >= 6

    iva_only_pack = {**base, "weeks": iva_raw["weeks"]}
    summary = validate_course_pack(iva_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 4
    assert summary["lessons"] == 20
    assert summary["templates"] == {"idiom_vocab_arena": 20}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），20 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    iva_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "idiom_vocab_arena"]
    assert len(iva_lessons) == 20

    modes_seen = set()
    arena_types_seen = set()
    stages_seen = set()
    total_rounds = 0
    polyphone_chars = set()

    for les in iva_lessons:
        assert "args" not in les, f"#737 懒加载违规：目录中泄露了 {les['id']} 的 args"
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta["category"] == "literacy"
        assert len(meta["knowledge_points"]) >= 2
        assert meta["difficulty"] in ("L2", "L3", "L4", "L5")
        stages_seen.update(meta["stage_codes"])

        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        args = detail["stage"]["args"]
        modes_seen.add(args["mode"])
        for r in args["rounds"]:
            total_rounds += 1
            if args["mode"] == "vocab_idiom_arena":
                arena_types_seen.add(r["type"])
            elif args["mode"] == "polyphone_theater":
                polyphone_chars.add(r["target_char"])

    assert modes_seen == {"pinyin_dict", "radical_dict", "polyphone_theater", "vocab_idiom_arena"}
    assert arena_types_seen == {"antonym_scale", "idiom_chain", "context_arena"}
    assert total_rounds == 80
    assert len(polyphone_chars) >= 24
    assert {
        "grade2_up", "grade2_down",
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 675（保留既有 655 关 + 新增 20 关），查字典/多音字/成语核心 KP 全实关覆盖
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 675
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]
    lit_cat = next(c for c in cov["by_category"] if c["category"] == "literacy")
    assert lit_cat["covered"] >= 38

    kp_counts: dict[str, int] = {}
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.meta:
                    for kp_id in les.meta.knowledge_points:
                        kp_counts[kp_id] = kp_counts.get(kp_id, 0) + 1
    for kp_id in (
        "literacy.dictionary_pinyin_radical",
        "literacy.polyphone_antonym_vocab",
        "literacy.confusable_polyphone_g35",
        "literacy.context_vocab_g35",
        "literacy.homophone_idiom_g3",
        "literacy.hanzi_evolution_etymology",
    ):
        assert kp_counts.get(kp_id, 0) >= 3, f"{kp_id} 覆盖不足: {kp_counts.get(kp_id, 0)}"

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/idiom_vocab_arena.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/idiom_vocab_arena.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_idiom_vocab_arena(tmp_path: Path):
    """语音与导航接口按“查字典/音序/部首/多音字/近反义词/成语接龙/词语擂台”精准命中 idiom_vocab_arena，且不破坏 poetry_garden。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "墨轩"}, headers=ALICE).json()["id"]

    for q in (
        "我想玩音序查字典小侦探",
        "去部首查字典工坊",
        "练习多音字变声剧场",
        "玩近义词和反义词天平",
        "我要挑战成语接龙灯笼桥",
        "辨析词语褒贬感情色彩",
    ):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "idiom_vocab_arena", (q, r.json())

    # 不破坏既有 poetry_garden 的成语寓言路由
    r_pg = c.post("/api/agent/navigate", json={"profile_id": pid, "query": "看成语寓言剧场"}, headers=ALICE)
    assert r_pg.status_code == 200
    assert r_pg.json()["command"]["template"] == "poetry_garden"

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去查字典和成语接龙擂台"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "idiom_vocab_arena"


def test_site_manifest_and_system_prompt_include_idiom_vocab_arena_and_within_4000_chars():
    """v35 工程债守卫：site.json 与 tonglu.py 三处 system_prompt 严格一致、纳入 idiom_vocab_arena 且全部 <= 4000 字符。"""
    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    prompts = (
        ("tonglu.SITE_AGENT_SYSTEM_PROMPT", SITE_AGENT_SYSTEM_PROMPT),
        ("site.json[agent].system_prompt", manifest["agent"]["system_prompt"]),
        ("site.json[site_agent].system_prompt", manifest["site_agent"]["system_prompt"]),
    )
    assert prompts[0][1] == prompts[1][1] == prompts[2][1]
    for label, text in prompts:
        assert "idiom_vocab_arena" in text, f"{label} 缺少 idiom_vocab_arena 引导"
        assert len(text) <= MAX_SYSTEM_PROMPT_CHARS, (
            f"{label} 长度 {len(text)} 超过平台 publish_site 上限 {MAX_SYSTEM_PROMPT_CHARS} 字符"
        )


def test_negative_mutations_rejected_by_schema_and_semantic_validator():
    """反向变异验证：破坏音序字母、部首笔画公式、检字表目标字、多音字读音映射、成语接龙首尾字、语境填词与褒贬标签及 Schema 必须全部拒绝。"""
    iva_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "idiom_vocab_arena.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-801",
        "title": "查字典与成语擂台变异测试包",
        "domains": [{"id": "literacy", "name": "语文"}],
        "weeks": copy.deepcopy(iva_weeks),
    }

    # 变异 1：音序查字典 syllable 首字母与 phonetic_letter 不一致
    m_py = copy.deepcopy(base_pack)
    m_py["weeks"][0]["lessons"][0]["args"]["rounds"][0]["phonetic_letter"] = "S"
    with pytest.raises(ValidationFailure, match="pinyin_dict syllable .* does not start with phonetic_letter"):
        validate_course_pack(m_py, None, check_assets=False)

    # 变异 2：部首查字典 radical_strokes + remaining_strokes != total_strokes
    m_rad = copy.deepcopy(base_pack)
    m_rad["weeks"][0]["lessons"][2]["args"]["rounds"][0]["total_strokes"] = 18
    with pytest.raises(ValidationFailure, match="radical_dict strokes mismatch"):
        validate_course_pack(m_rad, None, check_assets=False)

    # 变异 3：部首检字表漏掉目标汉字
    m_idx = copy.deepcopy(base_pack)
    m_idx["weeks"][0]["lessons"][2]["args"]["rounds"][0]["index_entries"] = [
        {"char": "涂", "pinyin": "tú", "page": 495, "strokes": 7},
        {"char": "溜", "pinyin": "liū", "page": 302, "strokes": 10},
        {"char": "溶", "pinyin": "róng", "page": 416, "strokes": 10},
        {"char": "滴", "pinyin": "dī", "page": 93, "strokes": 11},
    ]
    with pytest.raises(ValidationFailure, match="radical_dict target_char .* not in index_entries"):
        validate_course_pack(m_idx, None, check_assets=False)

    # 变异 4：多音字剧场 scene 指向不存在的 reading_id
    m_poly = copy.deepcopy(base_pack)
    m_poly["weeks"][0]["lessons"][3]["args"]["rounds"][0]["scenes"][0]["correct_reading_id"] = "r99"
    with pytest.raises(ValidationFailure, match="correct_reading_id .* not in readings"):
        validate_course_pack(m_poly, None, check_assets=False)

    # 变异 5：成语接龙首尾字断裂
    m_chain = copy.deepcopy(base_pack)
    m_chain["weeks"][1]["lessons"][3]["args"]["rounds"][0]["steps"][0]["answer"] = "风和日丽"
    m_chain["weeks"][1]["lessons"][3]["args"]["rounds"][0]["steps"][0]["options"][0] = "风和日丽"
    with pytest.raises(ValidationFailure, match="idiom_chain broken link"):
        validate_course_pack(m_chain, None, check_assets=False)

    # 变异 6：语境擂台 full_sentence 拼接不一致
    m_ctx = copy.deepcopy(base_pack)
    m_ctx["weeks"][3]["lessons"][4]["args"]["rounds"][0]["full_sentence"] = "诸葛亮诡计多端，草船借箭巧胜曹军。"
    with pytest.raises(ValidationFailure, match="context_arena full_sentence mismatch"):
        validate_course_pack(m_ctx, None, check_assets=False)

    # 变异 7：褒贬辨析 correct_tone 与答案项 tone 不一致
    m_tone = copy.deepcopy(base_pack)
    m_tone["weeks"][3]["lessons"][4]["args"]["rounds"][0]["correct_tone"] = "negative"
    with pytest.raises(ValidationFailure, match="context_arena correct_tone"):
        validate_course_pack(m_tone, None, check_assets=False)

    # 变异 8：JSON Schema 拦截非法 mode
    m_schema = copy.deepcopy(base_pack)
    m_schema["weeks"][0]["lessons"][0]["args"]["mode"] = "illegal_dict_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m_schema, None, check_assets=False)
