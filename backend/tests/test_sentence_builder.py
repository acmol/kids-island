"""目标 #800 后端专项测试：sentence_builder 句型语法医院与词块造句火车模板、Schema、语义校验、Meta 覆盖、导航路由、安全与反向变异。"""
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
from generator.validator import KNOWN_TEMPLATES, ValidationFailure, load_schemas, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"x-supai-user-id": "alice-800"}


def _director_client(tmp_path: Path) -> TestClient:
    s = Settings(
        db_path=tmp_path / "kids800.db",
        ai_provider="director",
        secret="sec-800",
        allow_local_owner=False,
    )
    return TestClient(create_app(s))


def test_sentence_builder_registered_built_and_schema_valid():
    """sentence_builder 已注册、源构建一致、零外链/零内联事件安全合规，且 4 模式示例全量通过 Schema 校验。"""
    assert "sentence_builder" in KNOWN_TEMPLATES
    schemas = load_schemas()
    assert "sentence_builder" in schemas

    tpl_file = ROOT / "templates" / "sentence_builder.html"
    src_file = ROOT / "templates_src" / "sentence_builder.src.html"
    assert tpl_file.is_file() and src_file.is_file()
    html = tpl_file.read_text("utf-8")
    src_html = src_file.read_text("utf-8")
    assert "StageBridge" in html and "Kit" in html and "sentence-builder" in html

    # 安全与零外链校验（纯内联 SVG，零外链与 data:image）
    clean_html = html.replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in clean_html and "https://" not in clean_html
    assert "<script src" not in html.lower()
    assert "data:image/" not in html.lower()
    for bad in ("onerror=", "onload="):
        assert bad not in html.lower(), f"sentence_builder.html contains forbidden {bad}"
    for bad in ("onerror=", "onload=", "javascript:"):
        assert bad not in src_html.lower(), f"sentence_builder.src.html contains forbidden {bad}"

    ex_path = ROOT / "templates" / "schemas" / "examples" / "sentence_builder.json"
    examples = json.loads(ex_path.read_text("utf-8"))
    modes = set()
    for ex in examples:
        jsonschema.validate(ex["args"], schemas["sentence_builder"])
        modes.add(ex["args"]["mode"])
    assert modes == {"train_compose", "punctuation_signal", "track_switch", "sentence_clinic"}


def test_sentence_builder_week_pack_valid_meta_coverage_and_lazy_protection(client: TestClient):
    """courses/island/weeks/sentence_builder.json 通过完整校验、覆盖 G1–G5 四大玩法与语文核心 KP、支持懒加载且屏蔽静态直访。"""
    # 1. 静态直访被安全屏蔽 404，路径穿越 404
    assert client.get("/courses/island/weeks/sentence_builder.json").status_code == 404
    assert client.get("/courses/island/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404

    # 2. 完整课程包校验器（Schema + 语义 + Meta）
    island_dir = ROOT / "courses" / "island"
    base = json.loads((island_dir / "course-pack.json").read_text("utf-8"))
    sb_file = island_dir / "weeks" / "sentence_builder.json"
    sb_raw = json.loads(sb_file.read_text("utf-8"))
    merged = _merge_week_modules(island_dir, base, [sb_file])
    assert len(merged["weeks"]) >= 7

    sb_only_pack = {**base, "weeks": sb_raw["weeks"]}
    summary = validate_course_pack(sb_only_pack, island_dir, check_assets=False)
    assert summary["weeks"] == 5
    assert summary["lessons"] == 20
    assert summary["templates"] == {"sentence_builder": 20}

    # 3. 首页轻量目录不含单关 args（#737 懒加载守卫），20 关全含合法多知识点 Meta
    cat = client.get("/api/courses/island/catalog").json()
    sb_lessons = [l for w in cat["weeks"] for l in w["lessons"] if l.get("template") == "sentence_builder"]
    assert len(sb_lessons) == 20

    modes_seen = set()
    stages_seen = set()
    clinic_tools_seen = set()
    track_types_seen = set()
    train_types_seen = set()
    total_rounds = 0

    for les in sb_lessons:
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
            if args["mode"] == "train_compose":
                train_types_seen.add(r["type"])
            elif args["mode"] == "track_switch":
                track_types_seen.add(r["type"])
            elif args["mode"] == "sentence_clinic":
                clinic_tools_seen.add(r["type"])

    assert modes_seen == {"train_compose", "punctuation_signal", "track_switch", "sentence_clinic"}
    assert train_types_seen == {"four_elements", "expand_shrink", "rhetoric_build"}
    assert track_types_seen == {"transform_switch", "conjunction_bridge"}
    assert clinic_tools_seen == {"delete", "replace", "insert", "swap"}
    assert total_rounds == 80
    assert {
        "grade1_up", "grade1_down",
        "grade2_up", "grade2_down",
        "grade3_up", "grade3_down",
        "grade4_up", "grade4_down",
        "grade5_up", "grade5_down",
    } <= stages_seen

    # 4. 覆盖度：知识图谱 173 KP 零改动，全站关卡 655（保留既有 635 关 + 新增 20 关），句型/修辞/复句/病句核心 KP 全实关覆盖
    kcat = load_knowledge_catalog()
    assert len(kcat.knowledge_points) == 173
    cs = CourseStore(ROOT / "courses")
    cov = compute_coverage(cs, catalog=kcat)
    assert cov["summary"]["total_lessons"] >= 655
    assert cov["summary"]["lessons_with_meta"] == cov["summary"]["total_lessons"]
    lit_cat = next(c for c in cov["by_category"] if c["category"] == "literacy")
    assert lit_cat["covered"] >= 37
    kp_counts: dict[str, int] = {}
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.meta:
                    for kp_id in les.meta.knowledge_points:
                        kp_counts[kp_id] = kp_counts.get(kp_id, 0) + 1
    for kp_id in (
        "literacy.ba_bei_sentence_writing",
        "literacy.rhetoric_paragraph_writing_g3",
        "literacy.complex_sentence_conjunctions",
        "literacy.sick_sentence_diagnosis",
    ):
        assert kp_counts.get(kp_id, 0) >= 4, f"{kp_id} 覆盖不足: {kp_counts.get(kp_id, 0)}"

    # 5. Gzip + ETag 304 懒加载缓存校验
    tpl_r = client.get("/templates/sentence_builder.html", headers={"Accept-Encoding": "gzip"})
    assert tpl_r.status_code == 200
    assert tpl_r.headers.get("content-encoding") == "gzip"
    etag = tpl_r.headers.get("etag")
    assert etag
    assert client.get("/templates/sentence_builder.html", headers={"If-None-Match": etag}).status_code == 304


def test_director_and_agent_navigation_route_to_sentence_builder(tmp_path: Path):
    """语音与导航接口按“造句/标点/把字句/被字句/关联词/病句/修辞”准确命中 sentence_builder。"""
    c = _director_client(tmp_path)
    pid = c.post("/api/profiles", json={"nickname": "语轩"}, headers=ALICE).json()["id"]

    for q in ("我想玩词块造句火车", "练习标点信号灯", "学把字句和被字句转换", "去病句小医院治病句", "练习关联词复句"):
        r = c.post("/api/agent/navigate", json={"profile_id": pid, "query": q}, headers=ALICE)
        assert r.status_code == 200, (q, r.text)
        assert r.json()["command"]["template"] == "sentence_builder", (q, r.json())

    ev = c.post(
        f"/api/profiles/{pid}/events",
        json={"event": "child.speak", "transcript": "波波带我去病句小医院和造句火车"},
        headers=ALICE,
    )
    assert ev.status_code == 200
    st = c.get(f"/api/profiles/{pid}/stage/state", headers=ALICE).json()
    assert st["stage"]["template"] == "sentence_builder"


def test_site_manifest_and_system_prompt_include_sentence_builder():
    """site.json 与 tonglu.py 系统提示词均已纳入 sentence_builder 引导。"""
    from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

    manifest = json.loads((ROOT / "site.json").read_text("utf-8"))
    for text in (
        SITE_AGENT_SYSTEM_PROMPT,
        manifest["agent"]["system_prompt"],
        manifest["site_agent"]["system_prompt"],
    ):
        assert "sentence_builder" in text


def test_negative_mutations_rejected_by_schema_and_semantic_validator():
    """反向变异验证：破坏车厢成句、标点拼合、关联词槽位、病句手术结果及 Schema 必须全部报错拒绝。"""
    sb_weeks = json.loads((ROOT / "courses" / "island" / "weeks" / "sentence_builder.json").read_text("utf-8"))["weeks"]
    base_pack = {
        "pack_id": "mut-800",
        "title": "句型语法变异测试包",
        "domains": [{"id": "literacy", "name": "语文"}],
        "weeks": copy.deepcopy(sb_weeks),
    }

    # 变异 1：词块造句火车 target_sentence 与车厢拼接不一致
    m_train = copy.deepcopy(base_pack)
    m_train["weeks"][0]["lessons"][0]["args"]["rounds"][0]["target_sentence"] = "小白兔在海边采蘑菇。"
    with pytest.raises(ValidationFailure, match="train_compose target_sentence mismatch"):
        validate_course_pack(m_train, None, check_assets=False)

    # 变异 2：标点信号灯答案不在 palette 面板中
    m_punc = copy.deepcopy(base_pack)
    m_punc["weeks"][0]["lessons"][2]["args"]["rounds"][0]["palette"] = ["？", "！"]
    with pytest.raises(ValidationFailure, match="punctuation_signal answer .* not in palette"):
        validate_course_pack(m_punc, None, check_assets=False)

    # 变异 3：把/被字句变轨器 correct_switch 非法
    m_sw = copy.deepcopy(base_pack)
    m_sw["weeks"][1]["lessons"][0]["args"]["rounds"][0]["correct_switch"] = "nonexistent_track"
    with pytest.raises(ValidationFailure, match="transform_switch correct_switch"):
        validate_course_pack(m_sw, None, check_assets=False)

    # 变异 4：关联词变轨器 full_sentence 与拼合句不一致
    m_conj = copy.deepcopy(base_pack)
    m_conj["weeks"][3]["lessons"][0]["args"]["rounds"][0]["full_sentence"] = "虽然下大雨，所以迟到了。"
    with pytest.raises(ValidationFailure, match="conjunction_bridge full_sentence mismatch"):
        validate_course_pack(m_conj, None, check_assets=False)

    # 变异 5：病句小医院删除索引错误导致 healed_sentence 不一致
    m_clinic = copy.deepcopy(base_pack)
    m_clinic["weeks"][2]["lessons"][2]["args"]["rounds"][0]["target_index"] = 0
    with pytest.raises(ValidationFailure, match="clinic delete"):
        validate_course_pack(m_clinic, None, check_assets=False)

    # 变异 6：病句小医院调换语序结果不一致
    m_swap = copy.deepcopy(base_pack)
    m_swap["weeks"][2]["lessons"][3]["args"]["rounds"][0]["swap_indices"] = [0, 1]
    with pytest.raises(ValidationFailure, match="clinic swap healed_sentence mismatch"):
        validate_course_pack(m_swap, None, check_assets=False)

    # 变异 7：JSON Schema 拦截非法 mode
    m_schema = copy.deepcopy(base_pack)
    m_schema["weeks"][0]["lessons"][0]["args"]["mode"] = "invalid_syntax_mode"
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m_schema, None, check_assets=False)
