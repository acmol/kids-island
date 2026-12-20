"""目标 #702 后端专项测试：hanzi_magic 三合一识字模板、64 字覆盖、多知识点 meta、盲听零泄题与变异验证。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from backend.app.courses import CourseStore
from generator.validator import SCHEMAS_DIR, ValidationFailure, validate_course_pack

ROOT = Path(__file__).resolve().parents[2]


def test_hanzi_magic_schema_and_three_mode_examples_valid():
    """hanzi_magic JSON Schema 合法，且活画剧场 / 造字工坊 / 魔法手电筒三大示例全量通过校验。"""
    schema = json.loads((SCHEMAS_DIR / "hanzi_magic.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)

    ex = json.loads((SCHEMAS_DIR / "examples" / "hanzi_magic.json").read_text("utf-8"))
    assert ex["template"] == "hanzi_magic"
    modes = set()
    for variant in ex["variants"]:
        validator.validate(variant["args"])
        modes.add(variant["args"]["mode"])
    assert modes == {"theater", "blocks", "flashlight"}


def test_island_hanzi_magic_week_and_meta_catalog(client):
    """体验包 island 自动热加载 weeks/hanzi_magic.json（6 节覆盖三套玩法 + 多知识点 meta），静态直访 404。"""
    assert client.get("/courses/island/weeks/hanzi_magic.json").status_code == 404

    cat = client.get("/api/courses/island/catalog").json()
    magic_lessons = [
        les for w in cat["weeks"] for les in w["lessons"] if les.get("template") == "hanzi_magic"
    ]
    assert len(magic_lessons) == 6
    ids = {l["id"] for l in magic_lessons}
    assert ids == {
        "hanzi-theater-nature",
        "hanzi-theater-garden",
        "hanzi-blocks-huiyi",
        "hanzi-blocks-radicals",
        "hanzi-flashlight-forest",
        "hanzi-flashlight-farm",
    }
    modes = set()
    for les in magic_lessons:
        assert "汉字找朋友" not in les["title"]
        meta = les.get("meta")
        assert isinstance(meta, dict), f"{les['id']} 缺少 meta"
        assert meta.get("category") == "literacy"
        kps = meta.get("knowledge_points")
        assert isinstance(kps, list) and len(kps) >= 2, f"{les['id']} 知识点应为多项数组: {kps}"
        assert meta.get("difficulty") in ("L1", "L2", "L3")
        assert meta.get("age_range") == "4-5"
        detail = client.get(f"/api/courses/island/lessons/{les['id']}").json()
        modes.add(detail["stage"]["args"].get("mode"))
    assert modes == {"theater", "blocks", "flashlight"}


def test_zero_blind_quiz_spoiler_across_all_packs_and_yaml_typo_fixed():
    """绝对红线：全仓所有课程包全部听音找字题的 prompt 严禁泄出目标字或拼音，且修正 age-4-5 错字。"""
    cur = yaml.safe_load((ROOT / "curriculum" / "age-4-5.yaml").read_text("utf-8"))
    ren_entry = next(h for h in cur["hanzi_bank"] if h["glyph"] == "人")
    assert "仁人" not in ren_entry["say"]

    cs = CourseStore(ROOT / "courses")
    checked_lessons = 0
    checked_questions = 0
    age45_magic_count = 0

    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.template not in ("hanzi_magic", "flash_card"):
                    continue
                checked_lessons += 1
                args = les.args or {}
                if les.template == "hanzi_magic":
                    mode = args.get("mode", "theater")
                    pool = args.get("recipes", []) if mode == "blocks" else args.get("cards", [])
                    if lp.pack.pack_id == "age-4-5":
                        age45_magic_count += 1
                        assert les.meta is not None and len(les.meta.knowledge_points) >= 2
                else:
                    pool = args.get("cards", [])

                by_id = {x["id"]: x for x in pool if isinstance(x, dict) and x.get("id")}
                for idx, q in enumerate((args.get("quiz") or {}).get("questions", []), 1):
                    checked_questions += 1
                    prompt = str(q.get("prompt") or "")
                    for cid in q.get("answers", []):
                        item = by_id[cid]
                        glyph = str(item.get("glyph") or "")
                        pinyin = str(item.get("pinyin") or "")
                        assert glyph not in prompt, f"{lp.pack.pack_id}/{les.id} Q{idx} 泄题: {glyph!r} in {prompt!r}"
                        if pinyin:
                            assert pinyin.lower() not in prompt.lower(), f"{lp.pack.pack_id}/{les.id} Q{idx} 泄拼音: {pinyin!r}"

    assert checked_lessons >= 30
    assert checked_questions >= 60
    assert age45_magic_count == 12


def test_mutation_blind_spoiler_validator_rejects_leaked_prompt():
    """变异/反向验证：故意向 flash_card 与 hanzi_magic 盲听题注入目标字或拼音，校验器必须报错拒绝。"""
    pack_dir = ROOT / "courses" / "age-4-5"
    base = json.loads((pack_dir / "course-pack.json").read_text("utf-8"))

    # 变异 A：在 flash_card 盲听题干中重新注入「月亮」泄题
    m_flash = copy.deepcopy(base)
    fl = next(l for l in m_flash["weeks"][0]["lessons"] if l["id"] == "w01-literacy-flash")
    fl["args"]["quiz"]["questions"][1]["prompt"] = "听一听，点出「月亮」的字"
    with pytest.raises(ValidationFailure, match="blind quiz spoiler leak glyph '月'"):
        validate_course_pack(m_flash, pack_dir)

    # 变异 B：在 hanzi_magic 盲听题干中注入「请找出日」泄题
    m_magic = copy.deepcopy(base)
    hm = next(l for l in m_magic["weeks"][0]["lessons"] if l["id"] == "w01-literacy-magic")
    hm["args"]["quiz"]["questions"] = [
        {"say": "请找出：日", "prompt": "请找出日", "answers": ["ri"], "options": ["ri", "yue", "shan"]}
    ]
    with pytest.raises(ValidationFailure, match="blind quiz spoiler leak glyph '日'"):
        validate_course_pack(m_magic, pack_dir)


def test_agent_navigate_routes_literacy_queries_to_hanzi_magic(client):
    """常驻 AI 导演按自然语言搜索识字/造字/手电筒，直接命中全新 hanzi_magic 关卡。"""
    pid = client.post("/api/profiles", json={"nickname": "乐乐"}).json()["id"]
    for kw in ("识字", "造字", "手电筒"):
        resp = client.post(
            "/api/agent/navigate",
            json={"profile_id": pid, "query": kw},
        )
        assert resp.status_code == 200, (kw, resp.text)
        body = resp.json()
        assert body["command"]["template"] == "hanzi_magic", (kw, body)


def test_hanzi_magic_svg_and_source_security_clean():
    """安全验证：hanzi_magic 模板源码与所有课程包内联 SVG 零外链、零内联事件处理器。"""
    tpl_html = (ROOT / "templates" / "hanzi_magic.html").read_text("utf-8")
    assert "http://" not in tpl_html.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in tpl_html

    cs = CourseStore(ROOT / "courses")
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.template != "hanzi_magic":
                    continue
                for card in (les.args or {}).get("cards", []):
                    for field in ("pic_svg", "oracle_svg"):
                        raw = str(card.get(field) or "").lower().replace("http://www.w3.org/2000/svg", "")
                        for bad in ("<script", "onerror=", "onload=", "javascript:", "http://", "https://"):
                            assert bad not in raw, f"{les.id} {card.get('id')} {field} contains {bad}"


def test_745_all_theater_spell_cues_unique_non_generic_and_zero_glyph_leak():
    """目标 #745：全 12 周与体验包全部 hanzi_magic theater 课前 4 框情景提示互不重复、非占位词、绝不泄目标字。"""
    cs = CourseStore(ROOT / "courses")
    checked = 0
    for lp in cs.packs():
        for w in lp.pack.weeks:
            for les in w.lessons:
                if les.template != "hanzi_magic":
                    continue
                args = les.args or {}
                if (args.get("mode") or "theater") != "theater":
                    continue
                world_cards = (args.get("cards") or [])[:4]
                assert len(world_cards) >= 2, les.id
                cues = [str(c.get("spell_cue") or "").strip() for c in world_cards]
                assert len(set(cues)) == len(cues), f"{les.id} 存在重复 spell_cue: {cues}"
                for c in world_cards:
                    cue = str(c.get("spell_cue") or "").strip()
                    glyph = str(c.get("glyph") or "")
                    assert cue and cue != "施展魔法唤醒宝贝", f"{les.id}({glyph}) 仍为占位词: {cue!r}"
                    assert glyph not in cue, f"{les.id}({glyph}) spell_cue 泄字: {cue!r}"
                checked += 1
    assert checked >= 12


def test_745_mutation_validator_rejects_duplicate_or_placeholder_spell_cues():
    """目标 #745 反向变异验证：故意将 w01-literacy-magic 恢复为相同占位词或泄出目标字，校验器必须报错拒绝。"""
    pack_dir = ROOT / "courses" / "age-4-5"
    base = json.loads((pack_dir / "course-pack.json").read_text("utf-8"))

    m_dup = copy.deepcopy(base)
    hm = next(l for l in m_dup["weeks"][0]["lessons"] if l["id"] == "w01-literacy-magic")
    for c in hm["args"]["cards"][:4]:
        c["spell_cue"] = "施展魔法唤醒宝贝"
    with pytest.raises(ValidationFailure, match="duplicate theater spell_cue"):
        validate_course_pack(m_dup, pack_dir)

    m_leak = copy.deepcopy(base)
    hm2 = next(l for l in m_leak["weeks"][0]["lessons"] if l["id"] == "w01-literacy-magic")
    hm2["args"]["cards"][0]["spell_cue"] = "拖来点亮日出"
    with pytest.raises(ValidationFailure, match="leaks target glyph '日'"):
        validate_course_pack(m_leak, pack_dir)

