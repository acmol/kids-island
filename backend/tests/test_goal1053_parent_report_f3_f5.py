"""目标 #1053 后端单测：跨包错题中文解析、全量 skill_tag 中文映射与零工程黑话守卫。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import learning_memory
from backend.app.config import Settings
from backend.app.main import create_app
from tools import check_parent_report_jargon_guardrails as jargon_guard

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        db_path=tmp_path / "kids1053.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        frontend_dir=REPO_ROOT / "frontend",
        learning_memory_dir=tmp_path / "learning_memory",
        allow_local_owner=True,
        ai_provider="director",
    )
    return TestClient(create_app(settings))


def _unlock_parent(client: TestClient, headers: dict[str, str]) -> str:
    ch = client.post("/api/parent/challenge", headers=headers).json()
    a, b = [int(x.strip()) for x in ch["question"].split("=")[0].split("×")]
    r = client.post(
        "/api/parent/unlock",
        headers=headers,
        json={"challenge": ch["challenge"], "answer": a * b, "set_cookie": True},
    )
    assert r.status_code == 200, r.text
    return r.json()["parent_token"]


def test_cross_pack_wrong_book_and_weak_points_include_chinese_lesson_title(tmp_path: Path):
    """F3-1：跨课程包错题（age-4-5/w02-math-count）与薄弱点必须返回可读中文 lesson_title，而非英文 ID。"""
    client = _make_client(tmp_path)
    headers = {"X-Supai-User": "test-1053-cross-pack"}
    prof = client.post("/api/profiles", headers=headers, json={"nickname": "小丸子"}).json()
    pid = prof["id"]

    # 上报跨课程包 age-4-5 的 w02-math-count 错题（低分同时进入 weak_points 与 wrong_book）
    r_res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        headers=headers,
        json={
            "pack_id": "age-4-5",
            "lesson_id": "w02-math-count",
            "domain": "math",
            "template": "count_pick",
            "score": 60,
            "stars": 1,
            "duration_sec": 30,
            "hints_used": 1,
            "wrong_count": 2,
            "wrong_details": [{"selected": 5, "expected": 7, "prompt": "数一数有几颗草莓"}],
        },
    )
    assert r_res.status_code == 200, r_res.text

    tok = _unlock_parent(client, headers)
    rep = client.get(
        f"/api/parent/profiles/{pid}/report",
        headers={**headers, "X-Parent-Token": tok},
    )
    assert rep.status_code == 200, rep.text
    data = rep.json()

    wb = data["wrong_book"]
    assert len(wb) == 1
    assert wb[0]["lesson_id"] == "w02-math-count"
    assert wb[0].get("lesson_title") == "6～10 点数与按数取物", f"错题本缺少跨包中文课程名: {wb[0]}"

    weak = data["stats"]["weak_points"]
    assert len(weak) >= 1
    w02 = next((w for w in weak if w["lesson_id"] == "w02-math-count"), None)
    assert w02 is not None
    assert w02.get("lesson_title") == "6～10 点数与按数取物", f"薄弱点缺少跨包中文课程名: {w02}"


def test_all_catalog_and_extended_skill_tags_map_to_chinese(tmp_path: Path):
    """F3-2：knowledge_catalog.json 全部 173 个 skill_tag 与扩展常用词 100% 映射为自然中文，且学习档案 API 返回 display_label。"""
    cat = json.loads((REPO_ROOT / "backend" / "data" / "knowledge_catalog.json").read_text("utf-8"))
    all_tags = {kp["skill_tag"] for kp in cat["knowledge_points"]}
    assert len(all_tags) >= 170

    resolver = getattr(learning_memory, "resolve_skill_label", None)
    assert callable(resolver), "learning_memory 必须提供 resolve_skill_label()"

    for tag in sorted(all_tags | set(jargon_guard.EXTRA_KNOWN_SKILL_TAGS)):
        zh = resolver(tag)
        assert zh and re.search(r"[\u4e00-\u9fff]", zh), f"{tag} 未映射中文: {zh!r}"
        assert not re.search(r"[a-z]+_[a-z0-9_]+", zh), f"{tag} 仍含英文下划线: {zh!r}"

    # 验证真实家长报表 API 返回的 learning_memory 包含中文 display_label 与中文 domain_overview
    client = _make_client(tmp_path)
    headers = {"X-Supai-User": "test-1053-skill-map"}
    prof = client.post("/api/profiles", headers=headers, json={"nickname": "小汤圆"}).json()
    pid = prof["id"]
    tok = _unlock_parent(client, headers)

    edit_resp = client.post(
        f"/api/parent/profiles/{pid}/learning-memory/edit",
        headers={**headers, "X-Parent-Token": tok},
        json={
            "ops": [
                {
                    "op": "upsert_skill",
                    "domain": "math",
                    "skill_tag": "add_within_10",
                    "status": "learning",
                    "boundary_note": "会用手指算出 8+2",
                },
                {
                    "op": "upsert_skill",
                    "domain": "math",
                    "skill_tag": "mul_div_intro",
                    "status": "learning",
                    "boundary_note": "刚接触平均分",
                },
            ],
            "summary": "测试写入",
        },
    )
    assert edit_resp.status_code == 200, edit_resp.text

    rep = client.get(
        f"/api/parent/profiles/{pid}/report",
        headers={**headers, "X-Parent-Token": tok},
    ).json()
    mem = rep["learning_memory"]
    by_tag = {s["skill_tag"]: s for s in mem["skills"]}
    assert "10 以内加法" in by_tag["add_within_10"].get("display_label", "")
    assert "乘除" in by_tag["mul_div_intro"].get("display_label", "")
    math_ov = mem["summary"]["domain_overview"]["math"]
    assert "add_within_10" not in math_ov and "mul_div_intro" not in math_ov, f"总览裸露英文 skill_tag: {math_ov}"
    assert isinstance(mem.get("skill_options"), list) and len(mem["skill_options"]) >= 50


def test_parent_report_jargon_static_guardrail_zero_findings():
    """F3-4 + F5：静态守卫零违规（含反向变异测试确保守卫能捕获黑话回退）。"""
    findings = jargon_guard.run_all(REPO_ROOT)
    assert findings == [], f"家长看板守卫违规: {findings}"
