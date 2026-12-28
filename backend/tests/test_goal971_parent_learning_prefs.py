"""目标 #971 后端全链路集成与安全测试：
- 数据驱动 9 大权威课程类别清单 + 存量 SQLite 平滑迁移兼容
- 家长三态读写 API（重点多推/正常开放/完全屏蔽）+ 全屏蔽防呆（400）+ 非法输入校验（422）+ 一键恢复默认
- 核心安全边界（无家长令牌 403 / 伪造令牌 403 / 跨用户 404 / 恶意注入类别 422 / 多档案隔离）
- 选课目录（/api/courses、/catalog、/lessons、/hanzi）屏蔽隐藏 + ETag 联动
- 每日三关（daily_quest）屏蔽过滤 + 重点多推加权 + reroll + 错题过滤 + 改后即时刷新未完成槽位 + 极端单类兜底
- 兼容 #962 共享推荐过滤与权重乘子工具函数
- 防绕过直链/AI 导航拦截（403 category_blocked）+ /api/agent/lessons + /api/agent/state + 三处 system_prompt 一致性
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import daily_quest, learning_prefs
from backend.app.config import Settings
from backend.app.db import init_db
from backend.app.knowledge import load_knowledge_catalog
from backend.app.main import create_app
from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT

REPO_ROOT = Path(__file__).resolve().parents[2]


def _unlock(client: TestClient, headers: dict[str, str]) -> str:
    ch = client.post("/api/parent/challenge", headers=headers).json()
    q = ch["question"]
    a, b = [int(x.strip()) for x in q.split("=")[0].split("×")]
    r = client.post(
        "/api/parent/unlock",
        json={"challenge": ch["challenge"], "answer": a * b},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()["parent_token"]


def _make_profile(client: TestClient, headers: dict[str, str], nickname: str = "小豆豆") -> int:
    r = client.post("/api/profiles", json={"nickname": nickname, "theme": "island"}, headers=headers)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_sqlite_smooth_migration_preserves_legacy_profiles_default_normal(tmp_path: Path):
    """存量老库（无 profile_category_prefs 表）平滑建表迁移：既有档案零破坏且默认全部正常开放。"""
    db_file = tmp_path / "legacy_kids.db"
    init_db(db_file)
    conn = sqlite3.connect(db_file)
    conn.execute("DROP TABLE IF EXISTS profile_category_prefs")
    conn.execute(
        "INSERT INTO profiles(owner_id, nickname, theme, stars, unlocked_outfits, daily_limit_minutes, difficulty, parent_note, parent_note_week, created_at) "
        "VALUES ('legacy-u', '老档案宝贝', 'island', 12, '[]', 20, 'normal', '', '', '2026-12-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()

    # 重新执行 init_db 平滑建表迁移
    init_db(db_file)
    settings = Settings(
        db_path=db_file,
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="test-971-legacy",
        allow_local_owner=False,
        ai_provider="none",
    )
    app = create_app(settings)
    with TestClient(app) as c:
        h = {"X-Supai-User": "legacy-u"}
        profs = c.get("/api/profiles", headers=h).json()
        assert len(profs) == 1
        assert profs[0]["nickname"] == "老档案宝贝"
        assert profs[0]["stars"] == 12
        pid = profs[0]["id"]
        pt = _unlock(c, h)
        r = c.get(f"/api/parent/profiles/{pid}/learning-preferences", headers={**h, "X-Parent-Token": pt})
        assert r.status_code == 200
        data = r.json()
        cat_ids = [x.id for x in load_knowledge_catalog().categories]
        assert [x["id"] for x in data["categories"]] == cat_ids
        assert data["prioritized"] == []
        assert data["blocked"] == []
        assert data["has_custom"] is False
        assert data["open_count"] == len(cat_ids)
        assert all(x["mode"] == "normal" for x in data["categories"])
        assert all(int(x.get("lesson_count", 0)) > 0 for x in data["categories"])


def test_parent_learning_prefs_crud_guardrails_reset_and_profile_isolation(client: TestClient):
    """三态持久化 + 全屏蔽 400 防呆 + 非法输入 422 + 一键恢复默认 + 多档案隔离。"""
    h = {"X-Supai-User": "u-971-crud"}
    pid_a = _make_profile(client, h, "大宝")
    pid_b = _make_profile(client, h, "二宝")
    pt = _unlock(client, h)
    ph = {**h, "X-Parent-Token": pt}

    # 1. 保存三态偏好
    r_put = client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"math": "prioritized", "coding": "prioritized", "english": "blocked", "pinyin": "blocked"}},
        headers=ph,
    )
    assert r_put.status_code == 200, r_put.text
    d = r_put.json()
    assert set(d["prioritized"]) == {"math", "coding"}
    assert set(d["blocked"]) == {"english", "pinyin"}
    assert d["has_custom"] is True

    # 2. 家长报告同步返回最新偏好
    rep = client.get(f"/api/parent/profiles/{pid_a}/report", headers=ph).json()
    assert set(rep["learning_preferences"]["prioritized"]) == {"math", "coding"}
    assert set(rep["learning_preferences"]["blocked"]) == {"english", "pinyin"}

    # 3. 档案隔离：二宝仍为默认全部 normal
    rb = client.get(f"/api/parent/profiles/{pid_b}/learning-preferences", headers=ph).json()
    assert rb["prioritized"] == [] and rb["blocked"] == []

    # 4. 全屏蔽防呆：试图屏蔽全部类别必须返回 400 并保留原配置
    all_cats = [c.id for c in load_knowledge_catalog().categories]
    r_all_blk = client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {cid: "blocked" for cid in all_cats}},
        headers=ph,
    )
    assert r_all_blk.status_code == 400
    assert r_all_blk.json()["detail"]["error"] == "at_least_one_open_category"
    still = client.get(f"/api/parent/profiles/{pid_a}/learning-preferences", headers=ph).json()
    assert set(still["blocked"]) == {"english", "pinyin"}

    # 5. 非法类别 / 非法模式返回 422
    r_bad_cat = client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"nonexistent_cat": "blocked"}},
        headers=ph,
    )
    assert r_bad_cat.status_code == 422
    r_bad_mode = client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"math": "super_boost"}},
        headers=ph,
    )
    assert r_bad_mode.status_code == 422

    # 6. 一键恢复默认
    r_reset = client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"reset_default": True, "modes": {}},
        headers=ph,
    )
    assert r_reset.status_code == 200
    rd = r_reset.json()
    assert rd["prioritized"] == [] and rd["blocked"] == [] and rd["has_custom"] is False


def test_security_parent_token_cross_owner_and_injection(client: TestClient):
    """安全验证：无令牌 403、伪造令牌 403、跨用户越权 404、SQL/非法字符串注入 422。"""
    ha = {"X-Supai-User": "sec-owner-a"}
    hb = {"X-Supai-User": "sec-owner-b"}
    pid_a = _make_profile(client, ha, "A宝")
    _make_profile(client, hb, "B宝")

    # 无家长令牌直接读写家长偏好 -> 403
    assert client.get(f"/api/parent/profiles/{pid_a}/learning-preferences", headers=ha).status_code == 403
    assert client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"english": "blocked"}},
        headers=ha,
    ).status_code == 403

    # 伪造家长令牌 -> 403
    assert client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"english": "blocked"}},
        headers={**ha, "X-Parent-Token": "forged.token.value"},
    ).status_code == 403

    # 跨用户越权：owner-b 用自己的合法家长令牌访问 owner-a 的孩子档案 -> 404
    pt_b = _unlock(client, hb)
    assert client.get(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        headers={**hb, "X-Parent-Token": pt_b},
    ).status_code == 404
    assert client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"english": "blocked"}},
        headers={**hb, "X-Parent-Token": pt_b},
    ).status_code == 404
    assert client.get(f"/api/profiles/{pid_a}/learning-preferences", headers=hb).status_code == 404

    # 注入恶意 SQL payload 作为类别名 -> 白名单 422 拦截且表完好
    pt_a = _unlock(client, ha)
    r_inj = client.put(
        f"/api/parent/profiles/{pid_a}/learning-preferences",
        json={"modes": {"math'; DROP TABLE profiles; --": "blocked"}},
        headers={**ha, "X-Parent-Token": pt_a},
    )
    assert r_inj.status_code == 422
    assert len(client.get("/api/profiles", headers=ha).json()) == 1


def test_catalog_courses_and_hanzi_filtering_with_etag(client: TestClient):
    """选课目录全链路隐藏屏蔽类别 + ETag 随偏好变更失效 + 识字大纲联动屏蔽 + 恢复开放立即重现。"""
    h = {"X-Supai-User": "u-971-cat"}
    pid = _make_profile(client, h, "目录宝")
    pt = _unlock(client, h)
    ph = {**h, "X-Parent-Token": pt}

    # 改前基线：english 课程包有课，island 含 english 课，hanzi 索引有年级
    c0 = client.get(f"/api/courses?profile_id={pid}", headers=h).json()
    p0_map = {p["pack_id"]: p for p in c0["packs"]}
    assert p0_map["english"]["lessons"] > 0
    assert p0_map["pinyin"]["lessons"] > 0
    assert c0["learning_preferences"]["hanzi_curriculum_blocked"] is False

    r_cat0 = client.get(f"/api/courses/island/catalog?profile_id={pid}", headers=h)
    assert r_cat0.status_code == 200
    etag0 = r_cat0.headers["ETag"]
    lessons0 = [l for w in r_cat0.json()["weeks"] for l in w["lessons"]]
    assert any((l.get("meta") or {}).get("category") == "english" for l in lessons0)
    assert any((l.get("meta") or {}).get("category") == "coding" for l in lessons0)

    # 屏蔽 english、pinyin、literacy，重点多推 coding
    r_set = client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={"modes": {"english": "blocked", "pinyin": "blocked", "literacy": "blocked", "coding": "prioritized"}},
        headers=ph,
    )
    assert r_set.status_code == 200

    # /api/courses 计数归零 + hanzi_curriculum_blocked=True
    c1 = client.get(f"/api/courses?profile_id={pid}", headers=h).json()
    p1_map = {p["pack_id"]: p for p in c1["packs"]}
    assert p1_map["english"]["lessons"] == 0
    assert p1_map["pinyin"]["lessons"] == 0
    assert c1["learning_preferences"]["hanzi_curriculum_blocked"] is True

    # /catalog 彻底不含 english/pinyin/literacy，coding 标 prioritized=True，且旧 ETag 绝不返回 304
    r_cat1 = client.get(f"/api/courses/island/catalog?profile_id={pid}", headers={**h, "If-None-Match": etag0})
    assert r_cat1.status_code == 200
    assert r_cat1.headers["ETag"] != etag0
    lessons1 = [l for w in r_cat1.json()["weeks"] for l in w["lessons"]]
    assert len(lessons1) > 0
    assert all((l.get("meta") or {}).get("category") not in {"english", "pinyin", "literacy"} for l in lessons1)
    coding_lessons = [l for l in lessons1 if (l.get("meta") or {}).get("category") == "coding"]
    assert len(coding_lessons) > 0 and all(l.get("prioritized") is True for l in coding_lessons)

    # 单课详情接口拦截已屏蔽课 -> 403
    r_en_les = client.get(f"/api/courses/english/lessons/en-k34-rhyme-animals?profile_id={pid}", headers=h)
    assert r_en_les.status_code == 403
    assert r_en_les.json()["detail"]["error"] == "category_blocked"

    # 分年级识字大纲在 literacy 被屏蔽时彻底隐藏
    hz_idx = client.get(f"/api/hanzi/index?profile_id={pid}", headers=h).json()
    assert hz_idx.get("blocked_by_parent") is True
    assert hz_idx["grades"] == []
    assert client.get(f"/api/hanzi/grades/kindergarten?profile_id={pid}", headers=h).status_code == 403

    # 恢复默认后课程立刻重现
    client.put(f"/api/parent/profiles/{pid}/learning-preferences", json={"reset_default": True, "modes": {}}, headers=ph)
    c2 = client.get(f"/api/courses?profile_id={pid}", headers=h).json()
    p2_map = {p["pack_id"]: p for p in c2["packs"]}
    assert p2_map["english"]["lessons"] == p0_map["english"]["lessons"]
    assert c2["learning_preferences"]["hanzi_curriculum_blocked"] is False


def test_daily_quest_filtering_prioritization_reroll_wrong_review_and_single_category_fallback(client: TestClient):
    """每日三关全链路验证：屏蔽过滤、重点多推加权、reroll、错题过滤、已完成槽位保留、极端只留 pinyin 兜底。"""
    h = {"X-Supai-User": "u-971-dq"}
    pid = _make_profile(client, h, "探险宝")
    pt = _unlock(client, h)
    ph = {**h, "X-Parent-Token": pt}

    # 1. 先在 english 产生一条错题
    r_wrong = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "pack_id": "english",
            "lesson_id": "en-k34-rhyme-animals",
            "domain": "english",
            "template": "english_phonics_lab",
            "score": 40,
            "attempts": 2,
            "wrong_count": 2,
            "duration_sec": 20,
            "wrong_items": [{"detail": "cat"}],
        },
        headers=h,
    )
    assert r_wrong.status_code == 200

    # 2. 家长屏蔽 english/science/math，重点多推 coding
    r_set = client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={"modes": {"english": "blocked", "science": "blocked", "math": "blocked", "coding": "prioritized"}},
        headers=ph,
    )
    assert r_set.status_code == 200

    q = client.get(f"/api/profiles/{pid}/daily-quest", headers=h).json()
    slots = q["slots"]
    assert len(slots) == 3
    # 严禁任何槽位（含错题槽 0）出现被屏蔽类别
    assert all(s["category"] not in {"english", "science", "math"} for s in slots)
    # 重点多推 coding 必须显著优先入选
    coding_slots = [s for s in slots if s["category"] == "coding"]
    assert len(coding_slots) >= 2, f"期望 coding 重点多推显著优先，实际 slots={[(s['lesson_id'], s['category']) for s in slots]}"
    assert all(s["prioritized"] is True for s in coding_slots)

    # 3. 单槽 reroll 连续换关 4 次，绝不泄露已屏蔽类别
    for _ in range(4):
        qr = client.post(f"/api/profiles/{pid}/daily-quest/reroll", json={"slot_index": 1}, headers=h)
        assert qr.status_code == 200
        assert all(s["category"] not in {"english", "science", "math"} for s in qr.json()["slots"])

    # 4. 完成槽 0 后，家长再屏蔽其他类别 -> 已完成槽 0 必须保留，未完成槽 1/2 立即更新不含新屏蔽类别
    slot0_id = q["slots"][0]["lesson_id"]
    slot0_pack = q["slots"][0]["pack_id"]
    slot0_dom = q["slots"][0]["domain"]
    slot0_tpl = q["slots"][0]["template"]
    r_done = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "pack_id": slot0_pack,
            "lesson_id": slot0_id,
            "domain": slot0_dom,
            "template": slot0_tpl,
            "score": 100,
            "attempts": 1,
            "wrong_count": 0,
            "duration_sec": 25,
            "quest_slot": 0,
        },
        headers=h,
    )
    assert r_done.status_code == 200

    # 改为只留 pinyin（屏蔽除 pinyin 外全部 8 类）——实验 E1 极端单类边界（age_4_5 仅 2 门）
    all_cats = [c.id for c in load_knowledge_catalog().categories]
    only_pinyin = {cid: ("normal" if cid == "pinyin" else "blocked") for cid in all_cats}
    r_py = client.put(f"/api/parent/profiles/{pid}/learning-preferences", json={"modes": only_pinyin}, headers=ph)
    assert r_py.status_code == 200
    assert r_py.json()["daily_quest_refreshed"] is True

    q_after = client.get(f"/api/profiles/{pid}/daily-quest", headers=h).json()
    assert q_after["slots"][0]["lesson_id"] == slot0_id and q_after["slots"][0]["completed"] is True
    assert q_after["slots"][1]["category"] == "pinyin"
    assert q_after["slots"][2]["category"] == "pinyin"
    assert q_after["slots"][1]["lesson_id"] != q_after["slots"][2]["lesson_id"]


def test_navigate_block_and_agent_context_and_prompt_consistency(client: TestClient):
    """防绕过直链拦截 + AI 导航拦截 + /api/agent/lessons 过滤加权 + /api/agent/state 注入 + system_prompt 三处一致。"""
    h = {"X-Supai-User": "u-971-agent"}
    pid = _make_profile(client, h, "波波宝")
    pt = _unlock(client, h)
    ph = {**h, "X-Parent-Token": pt}

    client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={"modes": {"english": "blocked", "coding": "prioritized"}},
        headers=ph,
    )

    # 1. 直链 POST /api/stage/navigate 访问已屏蔽英语课 -> 403 category_blocked
    r_nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "english", "lesson_id": "en-k34-rhyme-animals"},
        headers=h,
    )
    assert r_nav.status_code == 403
    det = r_nav.json()["detail"]
    assert det["error"] == "category_blocked"
    assert det["category"] == "english"
    assert "英语" in det["message"]

    # 2. AI 导航按 lesson_id / query / template+args 访问已屏蔽类别 -> 全部 403 category_blocked
    r_an1 = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "lesson_id": "en-k34-rhyme-animals", "pack_id": "english"},
        headers=h,
    )
    assert r_an1.status_code == 403 and r_an1.json()["detail"]["error"] == "category_blocked"

    r_an2 = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "query": "自然拼读"},
        headers=h,
    )
    assert r_an2.status_code == 403 and r_an2.json()["detail"]["error"] == "category_blocked"

    r_an3 = client.post(
        "/api/agent/navigate",
        json={"profile_id": pid, "template": "english_phonics_lab", "args": {"title": "test"}},
        headers=h,
    )
    assert r_an3.status_code == 403 and r_an3.json()["detail"]["error"] == "category_blocked"

    # 3. 开放/重点类别（coding）正常导航成功
    r_ok = client.post("/api/agent/navigate", json={"profile_id": pid, "query": "迷宫"}, headers=h)
    assert r_ok.status_code == 200

    # 4. GET /api/agent/lessons 排除 english 且 prioritized(coding) 排在最前
    r_al = client.get(f"/api/agent/lessons?profile_id={pid}&limit=30", headers=h)
    assert r_al.status_code == 200
    al = r_al.json()
    assert al["learning_preferences"]["blocked"] == ["english"]
    assert al["learning_preferences"]["prioritized"] == ["coding"]
    assert all((l.get("meta") or {}).get("category") != "english" for l in al["lessons"])
    assert al["lessons"][0]["meta"]["category"] == "coding"
    assert al["lessons"][0].get("prioritized") is True

    # 5. GET /api/agent/state 注入精简 learning_preferences
    r_st = client.get(f"/api/agent/state?profile_id={pid}", headers=h)
    assert r_st.status_code == 200
    st = r_st.json()
    lp = st["learning_preferences"]
    assert lp["prioritized"] == ["coding"]
    assert lp["blocked"] == ["english"]
    assert "编程与计算思维" in lp["prioritized_names"]
    assert "英语启蒙与分级阅读" in lp["blocked_names"]
    assert lp["has_custom"] is True

    # 6. 三处 system_prompt 字节一致、<=4000、包含家长学习方向规则
    site = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    assert site["agent"]["system_prompt"] == site["site_agent"]["system_prompt"] == SITE_AGENT_SYSTEM_PROMPT
    assert len(SITE_AGENT_SYSTEM_PROMPT) <= 4000
    assert "learning_preferences" in SITE_AGENT_SYSTEM_PROMPT
    assert "prioritized" in SITE_AGENT_SYSTEM_PROMPT
    assert "blocked" in SITE_AGENT_SYSTEM_PROMPT


def test_shared_recommendation_helpers_for_goal962_compatibility():
    """验证面向 #962 通关 3 选 1 的统一过滤与权重乘子接口行为确定。"""
    prefs = {"prioritized": ["coding"], "blocked": ["english"]}
    cands = [
        {"id": "l-en", "domain": "english", "meta": {"category": "english"}},
        {"id": "l-math", "domain": "math", "meta": {"category": "math"}},
        {"id": "l-code", "domain": "coding", "meta": {"category": "coding"}},
    ]
    ranked = learning_prefs.filter_and_rank_recommendations(cands, prefs)
    assert [x["id"] for x in ranked] == ["l-code", "l-math"]
    assert learning_prefs.preference_weight_multiplier(cands[0], prefs) == 0.0
    assert learning_prefs.preference_weight_multiplier(cands[1], prefs) == 1.0
    assert learning_prefs.preference_weight_multiplier(cands[2], prefs) == 3.0


def test_post_clear_next_choices_goal962_integration(client: TestClient):
    """联动 #962 通关后 3 选 1（GET /next-choices 与 POST /lesson-result）：严滤屏蔽类别、优先重点多推、极端单类不泄露。"""
    h = {"X-Supai-User": "u-971-nc"}
    pid = _make_profile(client, h, "选关宝")
    pt = _unlock(client, h)
    ph = {**h, "X-Parent-Token": pt}

    # 1. 屏蔽 english/science/literacy/language/habit_safety，重点多推 coding
    client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={
            "modes": {
                "english": "blocked",
                "science": "blocked",
                "literacy": "blocked",
                "language": "blocked",
                "habit_safety": "blocked",
                "coding": "prioritized",
            }
        },
        headers=ph,
    )

    # 2. 调 GET /api/profiles/{pid}/next-choices（当前刚通关一节 math 课）
    r_nc = client.get(
        f"/api/profiles/{pid}/next-choices?lesson_id=w01-math-count&pack_id=age-4-5",
        headers=h,
    )
    assert r_nc.status_code == 200, r_nc.text
    items = r_nc.json()["items"]
    assert len(items) == 3
    blocked_set = {"english", "science", "literacy", "language", "habit_safety"}
    assert all(it["category"] not in blocked_set for it in items), f"通关 3 选 1 泄露屏蔽类别: {items}"
    assert any(it["category"] == "coding" and it["prioritized"] is True for it in items), (
        f"通关 3 选 1 未优先推荐重点多推 coding: {items}"
    )

    # 3. 调 POST /api/profiles/{pid}/lesson-result 返回的 next_choices 同步生效
    r_res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "pack_id": "age-4-5",
            "lesson_id": "w01-math-count",
            "domain": "math",
            "template": "count_bond",
            "score": 100,
            "attempts": 1,
            "wrong_count": 0,
            "duration_sec": 25,
        },
        headers=h,
    )
    assert r_res.status_code == 200, r_res.text
    nc_items = r_res.json()["next_choices"]["items"]
    assert len(nc_items) == 3
    assert all(it["category"] not in blocked_set for it in nc_items)
    assert any(it["category"] == "coding" and it["prioritized"] is True for it in nc_items)

    # 4. 极端单类开放（仅留 pinyin）：通关后 3 选 1 全部为 pinyin，0 泄露其他 8 类
    all_cats = [c.id for c in load_knowledge_catalog().categories]
    only_pinyin = {cid: ("normal" if cid == "pinyin" else "blocked") for cid in all_cats}
    client.put(f"/api/parent/profiles/{pid}/learning-preferences", json={"modes": only_pinyin}, headers=ph)
    r_py = client.get(
        f"/api/profiles/{pid}/next-choices?lesson_id=pinyin-s1-aoe&pack_id=pinyin",
        headers=h,
    )
    assert r_py.status_code == 200, r_py.text
    py_items = r_py.json()["items"]
    assert len(py_items) == 3
    assert all(it["category"] == "pinyin" for it in py_items), f"仅开放 pinyin 时 3 选 1 泄露其他类别: {py_items}"

