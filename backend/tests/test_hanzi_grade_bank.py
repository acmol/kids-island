"""目标 #791 自动化守卫测试：
1. 幼儿园至小学五年级全量分年级识字大纲字库完整性（3000 去重字、12 学段、412 关、0 重复/0 缺项/100% #735 Meta 合法）；
2. 多音字与中高年级常见难检字抽检；
3. 按需分片懒加载 API、ETag 304、响应体积守卫与安全边界（路径穿越/XSS/跨账号隔离）；
4. 虚拟单元原生接入 /api/stage/navigate、JSON Schema 校验、/api/profiles/{pid}/lesson-result 正常记星与 known_hanzi 落库；
5. 全站覆盖度 API 轻量化（<40KB）与 12 学段全覆盖核验。
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import jsonschema
from fastapi.testclient import TestClient

from backend.app import hanzi_bank
from backend.app.knowledge import (
    LessonMeta,
    load_hanzi_curriculum,
    load_knowledge_catalog,
    validate_meta_against_catalog,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "templates" / "schemas" / "hanzi_grade.json"
ALICE = {"x-supai-user-id": "owner_791_alice"}
BOB = {"x-supai-user-id": "owner_791_bob"}

EXPECTED_STAGE_COUNTS = {
    "preschool_4_5": 64,
    "preschool_5_6": 150,
    "grade1_up": 300,
    "grade1_down": 403,
    "grade2_up": 477,
    "grade2_down": 459,
    "grade3_up": 250,
    "grade3_down": 250,
    "grade4_up": 250,
    "grade4_down": 250,
    "grade5_up": 200,
    "grade5_down": 200,
}


def test_full_k_to_g5_bank_integrity_and_meta_guard():
    """全量幼儿园至五年级 12 学段字库：0 重复、0 缺拼音/部首/结构/组词/例句/口诀/形近字、100% 通过 #735 Meta 守卫。"""
    cat = load_knowledge_catalog()
    hc = load_hanzi_curriculum()
    idx = hanzi_bank.load_hanzi_index()

    assert len(idx["grades"]) == 6
    assert [g["grade_id"] for g in idx["grades"]] == [
        "kindergarten", "grade1", "grade2", "grade3", "grade4", "grade5"
    ]
    assert idx["total_stages"] == 12
    assert idx["grade1_2_unique_chars"] == 1600
    assert idx["grade1_5_unique_chars"] >= 2800
    assert idx["total_unique_chars"] >= 2800

    # hanzi_curriculum.json 与分片索引完全对齐
    hc_map = {s["id"]: s for s in hc["stages"]}
    assert set(EXPECTED_STAGE_COUNTS.keys()).issubset(set(hc_map.keys()))

    seen_units: set[str] = set()
    all_chars: set[str] = set()
    g15_chars: set[str] = set()
    char_entries: dict[str, dict] = {}
    polyphone_chars: set[str] = set()

    for g in idx["grades"]:
        for st in g["stages"]:
            sid = st["stage_id"]
            assert st["char_count"] == EXPECTED_STAGE_COUNTS[sid], sid
            shard = hanzi_bank.load_stage_shard(sid)
            assert shard is not None, f"缺少分片: {sid}"
            stage_chars: list[str] = []
            for u in shard["units"]:
                uid = u["unit_id"]
                assert uid not in seen_units, f"重复 unit_id: {uid}"
                seen_units.add(uid)
                entries = u["entries"]
                assert 6 <= len(entries) <= 10, f"{uid} 字数不在 6-10: {len(entries)}"
                assert u["chars"] == [e["char"] for e in entries]

                meta = LessonMeta.model_validate(u["meta"])
                errs = validate_meta_against_catalog(meta, cat)
                assert not errs, f"{uid} Meta 非法: {errs}"
                assert len(meta.knowledge_points) >= 2

                for e in entries:
                    ch = e["char"]
                    assert len(ch) == 1 and "\u4e00" <= ch <= "\u9fff", f"非法汉字: {ch!r}"
                    assert e["pinyin"] and e["pinyin"] != ch, f"{ch} 缺带调拼音"
                    assert e["radical"], f"{ch} 缺部首"
                    assert e["structure"], f"{ch} 缺结构"
                    assert isinstance(e["write_required"], bool)
                    assert isinstance(e["words"], list) and len(e["words"]) >= 2, f"{ch} 缺常用组词"
                    assert all(ch in w and len(w) >= 2 for w in e["words"]), f"{ch} 组词不含本字: {e['words']}"
                    assert e["sentence"] and ch in e["sentence"], f"{ch} 例句缺失或不含本字"
                    assert e["mnemonic"] and len(e["mnemonic"]) >= 6, f"{ch} 缺助记口诀"
                    assert isinstance(e["confusables"], list) and len(e["confusables"]) >= 2, f"{ch} 缺形近字"
                    assert ch not in e["confusables"], f"{ch} 形近字含自身"
                    stage_chars.append(ch)
                    all_chars.add(ch)
                    if sid.startswith("grade"):
                        g15_chars.add(ch)
                    char_entries.setdefault(ch, e)
                    if e.get("polyphones"):
                        assert len(e["polyphones"]) >= 2
                        for pp in e["polyphones"]:
                            assert pp.get("pinyin") and pp.get("words")
                        polyphone_chars.add(ch)

            assert len(stage_chars) == len(set(stage_chars)), f"{sid} 内出现重复汉字"
            assert stage_chars == hc_map[sid]["chars"], f"{sid} 分片字序与 hanzi_curriculum.json 不一致"

    assert len(all_chars) >= 2800
    assert len(g15_chars) == 3000

    # 高频多音字抽检
    for poly_ch in ("行", "长", "乐", "重", "着", "数", "好", "觉", "发", "弹", "藏", "处", "调", "朝", "泊", "剥", "缝", "劲"):
        assert poly_ch in polyphone_chars, f"多音字 {poly_ch} 缺少多音标注"

    # 3-5 年级代表难检字抽检
    for hard_ch in ("坝", "屹", "鼎", "沸", "鹭", "黛", "嵌", "匣", "嗜", "昼", "耘", "稚", "漪", "蚱", "擂", "弩", "丞", "霹", "雳"):
        assert hard_ch in char_entries, f"高年级代表字 {hard_ch} 未收录"


def test_hanzi_lazy_load_api_etag_and_security(client: TestClient):
    """按需分片懒加载 API 轻量预算、ETag 304、非法输入拦截与跨账号进度隔离。"""
    # 1. /api/hanzi/index 极轻量（不含单字条目详情），gzip < 3KB
    r_idx = client.get("/api/hanzi/index", headers={"Accept-Encoding": "gzip"})
    assert r_idx.status_code == 200
    assert r_idx.headers.get("content-encoding") == "gzip"
    gz_len = len(gzip.compress(r_idx.content))
    assert gz_len < 3072, f"/api/hanzi/index gzip 体积超标: {gz_len} B"
    idx_data = r_idx.json()
    assert idx_data["total_unique_chars"] >= 2800
    assert len(idx_data["grades"]) == 6
    assert "entries" not in idx_data and "units" not in idx_data
    for g in idx_data["grades"]:
        assert "units" not in g and "entries" not in g
        for st in g["stages"]:
            assert "units" not in st and "entries" not in st and "chars" not in st

    etag = r_idx.headers.get("etag")
    assert etag
    assert client.get("/api/hanzi/index", headers={"If-None-Match": etag}).status_code == 304

    # 2. 按需拉取单年级（不含 entries 完整词条，仅含轻量单元目录）
    for gid in ("kindergarten", "grade1", "grade3", "grade5"):
        r_g = client.get(f"/api/hanzi/grades/{gid}")
        assert r_g.status_code == 200
        gd = r_g.json()
        assert gd["grade_id"] == gid
        assert len(gd["stages"]) == 2
        for st in gd["stages"]:
            assert len(st["units"]) >= 8
            for u in st["units"]:
                assert "entries" not in u, "年级目录接口禁止泄漏全量 entries"
                assert "rounds" not in u
                assert 6 <= len(u["chars"]) <= 10
        g_etag = r_g.headers.get("etag")
        assert g_etag
        assert client.get(f"/api/hanzi/grades/{gid}", headers={"If-None-Match": g_etag}).status_code == 304

    # 3. 按需拉取单个单元详情（仅 6-10 字）
    r_u = client.get("/api/hanzi/units/hanzi-grade3_up-u01")
    assert r_u.status_code == 200
    ud = r_u.json()
    assert ud["unit_id"] == "hanzi-grade3_up-u01"
    assert 6 <= len(ud["entries"]) <= 10

    # 4. 安全验证：路径穿越、XSS 反射与非法 ID 拦截
    for bad_path in (
        "/api/hanzi/grades/..%2F..%2Fetc%2Fpasswd",
        "/api/hanzi/grades/<script>alert(1)</script>",
        "/api/hanzi/grades/grade99",
        "/api/hanzi/units/hanzi-..%2Fsecret-u01",
        "/api/hanzi/units/not-exist-unit",
    ):
        resp = client.get(bad_path)
        assert resp.status_code in (400, 404, 422), (bad_path, resp.status_code)
        assert "<script>" not in resp.text

    # 5. 跨账号隔离：Alice 完成后，Bob 查询自己的 profile_id 绝不看到 Alice 的进度
    pa = client.post("/api/profiles", json={"nickname": "爱丽丝"}, headers=ALICE).json()["id"]
    pb = client.post("/api/profiles", json={"nickname": "鲍勃"}, headers=BOB).json()["id"]
    client.post(
        "/api/stage/navigate",
        json={"profile_id": pa, "lesson_id": "hanzi-preschool_4_5-u01", "pack_id": "hanzi-curriculum"},
        headers=ALICE,
    )
    client.post(
        f"/api/profiles/{pa}/lesson-result",
        json={"lesson_id": "hanzi-preschool_4_5-u01", "pack_id": "hanzi-curriculum", "score": 100, "wrong_count": 0},
        headers=ALICE,
    )
    idx_a = client.get("/api/hanzi/index", params={"profile_id": pa}, headers=ALICE).json()
    idx_b = client.get("/api/hanzi/index", params={"profile_id": pb}, headers=BOB).json()
    # Bob 越权传 Alice 的 profile_id 也必须忽略（返回 0 进度，不泄密）
    idx_spoof = client.get("/api/hanzi/index", params={"profile_id": pa}, headers=BOB).json()
    k_a = next(g for g in idx_a["grades"] if g["grade_id"] == "kindergarten")
    k_b = next(g for g in idx_b["grades"] if g["grade_id"] == "kindergarten")
    k_s = next(g for g in idx_spoof["grades"] if g["grade_id"] == "kindergarten")
    assert k_a["cleared_units"] == 1 and k_a["known_chars"] >= 8
    assert k_b["cleared_units"] == 0 and k_b["known_chars"] == 0
    assert k_s["cleared_units"] == 0 and k_s["known_chars"] == 0


def test_hanzi_unit_navigate_schema_and_scoring_persistence(client: TestClient):
    """低/高年级识字单元 navigate、JSON Schema 校验、正常记星、known_hanzi 落库与覆盖度接口核验。"""
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    pid = client.post("/api/profiles", json={"nickname": "豆豆"}, headers=ALICE).json()["id"]

    sample_units = [
        ("hanzi-preschool_4_5-u01", "lower", {"blind_listen", "word_match", "read_aloud"}),
        ("hanzi-grade1_up-u01", "lower", {"blind_listen", "word_match", "read_aloud"}),
        ("hanzi-grade3_up-u01", "upper", {"confusable", "polyphone", "word_fill", "context_choice"}),
        ("hanzi-grade5_down-u01", "upper", {"confusable", "polyphone", "word_fill", "context_choice"}),
    ]
    total_expected_stars = 0
    for uid, expected_tier, expected_types in sample_units:
        r_nav = client.post(
            "/api/stage/navigate",
            json={"profile_id": pid, "lesson_id": uid, "pack_id": "hanzi-curriculum"},
            headers=ALICE,
        )
        assert r_nav.status_code == 200, r_nav.text
        nav = r_nav.json()
        cmd = nav["command"]
        assert cmd["op"] == "stage.show"
        assert cmd["template"] == "hanzi_grade"
        args = cmd["args"]
        jsonschema.validate(instance=args, schema=schema)
        assert args["play_tier"] == expected_tier
        round_types = {r["type"] for r in args["rounds"]}
        assert expected_types.issubset(round_types), f"{uid} 缺少题型: {expected_types - round_types}"

        # 提交真实通关成绩：作为官方内置关绝不走 tainted_by_ai 清零
        r_res = client.post(
            f"/api/profiles/{pid}/lesson-result",
            json={
                "lesson_id": uid,
                "pack_id": "hanzi-curriculum",
                "score": 100,
                "wrong_count": 0,
                "attempts": len(args["rounds"]),
                "game_session_id": nav["game_session"]["session_id"],
            },
            headers=ALICE,
        )
        assert r_res.status_code == 200, r_res.text
        body = r_res.json()
        assert body["tainted_by_ai"] is False
        assert body["stars"] == 3
        assert body["stars_awarded"] == 3
        total_expected_stars += 3
        assert len(body["new_hanzi"]) >= 6

    prof = client.get(f"/api/profiles/{pid}", headers=ALICE).json()
    assert prof["stars"] == total_expected_stars
    known = client.get(f"/api/profiles/{pid}/hanzi", headers=ALICE).json()
    assert len(known) >= 24

    # 覆盖度接口仍保持弱网轻量（<40KB）且 12 个学段识字 100% 覆盖、拼音缺口仍真实可见
    r_cov = client.get("/api/knowledge/coverage")
    assert r_cov.status_code == 200
    assert len(r_cov.content) < 40_000, f"coverage 过大: {len(r_cov.content)}"
    cov = r_cov.json()
    hz_cov = cov["hanzi_coverage"]
    assert hz_cov["grade1_2_unique_target"] == 1600
    assert hz_cov["grade1_2_coverage_pct"] == 100.0
    assert hz_cov["grade1_5_unique_target"] == 3000
    assert hz_cov["grade1_5_coverage_pct"] == 100.0
    assert len(hz_cov["stages"]) == 12
    assert all(st["coverage_pct"] == 100.0 for st in hz_cov["stages"])
