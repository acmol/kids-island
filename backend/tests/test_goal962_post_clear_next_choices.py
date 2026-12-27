"""目标 #962 后端推荐引擎、API 契约与安全防线单测：

覆盖场景：
1. w01-coding-maze（非今日三关普通选课通关）：返回固定 3 项，第 1 项为同系列下一关 w02-coding-maze，另 2 项为不同玩法推荐且严格去重、适龄；
2. 难度跃升：w03-coding-maze（L1）→ w05-coding-debug（L2 更高难度）；
3. 同包末尾跨包衔接：w12-coding-grad（age-4-5 最高 block_maze L3）→ island 更高阶 block_maze；
4. 全站系列最高关优雅兜底：maze-g5-debug-02（L5 顶关）→ is_series_fallback=True 且推荐同领域 coding 进阶关，不为空且不重复当前关；
5. 今日三关联动：未完成今日三关槽位优先透传 quest_slot 与 is_wrong_review，支持从今日三关入口通关后无缝连关；
6. 虚拟分年级识字大纲（hanzi-curriculum）顺延下一单元；
7. 未通关（score<40）与 AI 示范（play_mode=demo）不返回通关 3 选 1 推荐；
8. 边界空库与极小课程包（0 课 / 2 课）安全降级无崩溃、无重复；
9. 安全校验：跨 owner 越权拒绝（403/404）、非法 pack_id 注入拒绝（404/422 无堆栈）。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402

OWNER_A = "owner_goal962_a"
OWNER_B = "owner_goal962_b"
HDR_A = {"X-Supai-User": OWNER_A}
HDR_B = {"X-Supai-User": OWNER_B}


def _mk_app(tmp_path: Path, *, courses_dir: Path | None = None) -> tuple[TestClient, Path]:
    db_path = tmp_path / "kids962.db"
    settings = Settings(
        db_path=db_path,
        courses_dir=courses_dir or (REPO_ROOT / "courses"),
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="goal962-test-secret",
        allow_local_owner=True,
        ai_provider="none",
    )
    app = create_app(settings, clock=lambda: datetime(2026, 12, 27, 16, 0, 0))
    return TestClient(app), db_path


def _mk_profile(client: TestClient, headers: dict[str, str], name: str = "小探险家") -> int:
    r = client.post("/api/profiles", json={"nickname": name}, headers=headers)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_w01_coding_maze_clear_returns_3_distinct_choices_with_next_level_first(tmp_path: Path):
    """非今日三关入口通关 w01-coding-maze，稳定返回 3 选 1：第 1 项为 w02-coding-maze，后 2 项为不同游戏推荐。"""
    client, _ = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    r = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w01-coding-maze",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 28,
        },
        headers=HDR_A,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    nc = data.get("next_choices")
    assert nc is not None, f"通关响应必须返回 next_choices: {list(data.keys())}"
    items = nc["items"]
    assert len(items) == 3, items

    # 选项 1：本游戏下一关 w02-coding-maze
    first = items[0]
    assert first["choice_index"] == 0
    assert first["kind"] == "next_level"
    assert first["lesson_id"] == "w02-coding-maze"
    assert first["pack_id"] == "age-4-5"
    assert first["template"] == "block_maze"
    assert first["is_series_fallback"] is False
    assert "下一关" in first["badge"]

    # 选项 2 & 3：另外 2 个不同玩法推荐，严格去重且均非 block_maze / 非当前关
    rec_a, rec_b = items[1], items[2]
    assert rec_a["kind"] == "recommend" and rec_b["kind"] == "recommend"
    lids = [it["lesson_id"] for it in items]
    assert len(set(lids)) == 3, f"3 个选项 lesson_id 存在重复: {lids}"
    assert "w01-coding-maze" not in lids
    assert rec_a["template"] != "block_maze"
    assert rec_b["template"] != "block_maze"
    assert rec_a["template"] != rec_b["template"], f"后两项应推荐不同游戏玩法: {items}"
    for it in items:
        assert it["pack_id"] != "sample"
        assert it["title"] and it["game_label"]


def test_same_series_difficulty_step_up_and_cross_pack_progression(tmp_path: Path):
    """w03-coding-maze(L1) 进阶到 w05-coding-debug(L2)；age-4-5 末关 w12-coding-grad(L3) 跨包衔接更高阶迷宫。"""
    client, _ = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    r1 = client.get(
        f"/api/profiles/{pid}/next-choices",
        params={"lesson_id": "w03-coding-maze", "pack_id": "age-4-5"},
        headers=HDR_A,
    )
    assert r1.status_code == 200, r1.text
    it0 = r1.json()["items"][0]
    assert it0["lesson_id"] == "w05-coding-debug"
    assert it0["difficulty"] == "L2"
    assert it0["is_series_fallback"] is False

    r2 = client.get(
        f"/api/profiles/{pid}/next-choices",
        params={"lesson_id": "w12-coding-grad", "pack_id": "age-4-5"},
        headers=HDR_A,
    )
    assert r2.status_code == 200, r2.text
    items2 = r2.json()["items"]
    assert len(items2) == 3
    assert items2[0]["template"] == "block_maze"
    assert items2[0]["pack_id"] == "island"
    assert items2[0]["difficulty"] in ("L4", "L5")
    assert items2[0]["is_series_fallback"] is False


def test_global_series_max_graceful_fallback_to_same_domain(tmp_path: Path):
    """已是全站系列最高关（maze-g5-debug-02 L5）时，选项 1 优雅兜底同领域进阶关，绝不为空或重复当前关。"""
    client, _ = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    r = client.get(
        f"/api/profiles/{pid}/next-choices",
        params={"lesson_id": "maze-g5-debug-02", "pack_id": "island"},
        headers=HDR_A,
    )
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 3
    first = items[0]
    assert first["kind"] == "next_level"
    assert first["is_series_fallback"] is True
    assert first["lesson_id"] != "maze-g5-debug-02"
    assert first["domain"] == "coding"
    assert "本系列已通关" in first["badge"]
    lids = [it["lesson_id"] for it in items]
    assert len(set(lids)) == 3 and "maze-g5-debug-02" not in lids


def test_daily_quest_slot_integration_and_hanzi_curriculum_progression(tmp_path: Path):
    """今日三关未完成槽位优先进入推荐并透传 quest_slot；虚拟识字大纲支持单元顺延。"""
    client, _ = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    dq = client.get(f"/api/profiles/{pid}/daily-quest", params={"pack_id": "age-4-5"}, headers=HDR_A).json()
    slot0 = dq["slots"][0]

    # 通关今日三关槽 0 后，响应同时带 daily_quest(slot_completed=True) 与 3 项 next_choices，且未完成槽位带 quest_slot
    res = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": slot0["lesson_id"],
            "pack_id": slot0["pack_id"],
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "duration_sec": 25,
            "quest_slot": 0,
            "is_wrong_review": bool(slot0.get("is_wrong_review")),
        },
        headers=HDR_A,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["daily_quest"]["slot_completed"] is True
    assert body["daily_quest"]["completed_count"] == 1
    items = body["next_choices"]["items"]
    assert len(items) == 3
    assert slot0["lesson_id"] not in [it["lesson_id"] for it in items]
    # 至少一个未完成今日三关槽位被联动纳入并透传 quest_slot（slot 1 或 2）
    linked_slots = [it["quest_slot"] for it in items if it["quest_slot"] is not None]
    assert any(s in (1, 2) for s in linked_slots), f"应联动未完成今日三关槽位: {items}"

    # 虚拟识字大纲单元顺延 u01 -> u02
    hz = client.get(
        f"/api/profiles/{pid}/next-choices",
        params={"lesson_id": "hanzi-preschool_4_5-u01", "pack_id": "hanzi-curriculum"},
        headers=HDR_A,
    )
    assert hz.status_code == 200, hz.text
    hz_items = hz.json()["items"]
    assert len(hz_items) == 3
    assert hz_items[0]["lesson_id"] == "hanzi-preschool_4_5-u02"
    assert hz_items[0]["pack_id"] == "hanzi-curriculum"


def test_non_clear_and_demo_do_not_emit_post_clear_choices(tmp_path: Path):
    """未通关（score < 40）与 AI 示范模式（play_mode=demo）不得触发通关 3 选 1 面板。"""
    client, _ = _mk_app(tmp_path)
    pid = _mk_profile(client, HDR_A)

    r_low = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={"lesson_id": "w01-coding-maze", "pack_id": "age-4-5", "score": 20, "attempts": 3, "wrong_count": 3},
        headers=HDR_A,
    )
    assert r_low.status_code == 200
    assert "next_choices" not in r_low.json()

    r_demo = client.post(
        f"/api/profiles/{pid}/lesson-result",
        json={
            "lesson_id": "w01-coding-maze",
            "pack_id": "age-4-5",
            "score": 100,
            "attempts": 3,
            "wrong_count": 0,
            "play_mode": "demo",
        },
        headers=HDR_A,
    )
    assert r_demo.status_code == 200
    assert "next_choices" not in r_demo.json()


def test_empty_and_tiny_course_store_boundary(tmp_path: Path):
    """空课程目录与仅含 2 关的极小课程包均安全返回不重复项、零异常。"""
    empty_dir = tmp_path / "empty_courses"
    empty_dir.mkdir()
    empty_db = tmp_path / "e"
    empty_db.mkdir()
    c_empty, _ = _mk_app(empty_db, courses_dir=empty_dir)
    pid_e = _mk_profile(c_empty, HDR_A)
    re_empty = c_empty.get(f"/api/profiles/{pid_e}/next-choices", params={"lesson_id": "adhoc-1"}, headers=HDR_A)
    assert re_empty.status_code == 200
    assert re_empty.json()["items"] == []

    tiny_dir = tmp_path / "tiny_courses"
    pack_dir = tiny_dir / "mini"
    pack_dir.mkdir(parents=True)
    (pack_dir / "course-pack.json").write_text(
        json.dumps(
            {
                "pack_id": "mini",
                "title": "极简测试包",
                "weeks": [
                    {
                        "week": 1,
                        "title": "第1周",
                        "lessons": [
                            {"id": "m-1", "title": "迷宫一", "domain": "coding", "kind": "template", "template": "block_maze", "args": {}},
                            {"id": "m-2", "title": "数数一", "domain": "math", "kind": "template", "template": "count_bond", "args": {}},
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    tiny_db = tmp_path / "t"
    tiny_db.mkdir()
    c_tiny, _ = _mk_app(tiny_db, courses_dir=tiny_dir)
    pid_t = _mk_profile(c_tiny, HDR_A)
    re_tiny = c_tiny.get(f"/api/profiles/{pid_t}/next-choices", params={"lesson_id": "m-1", "pack_id": "mini"}, headers=HDR_A)
    assert re_tiny.status_code == 200
    t_items = re_tiny.json()["items"]
    assert len(t_items) == 1
    assert t_items[0]["lesson_id"] == "m-2"


def test_security_cross_owner_and_illegal_pack_id_rejected(tmp_path: Path):
    """安全验证：跨 owner 越权访问返回 403/404，非法/注入 pack_id 返回 404/422 且不泄露内部堆栈。"""
    client, _ = _mk_app(tmp_path)
    pid_a = _mk_profile(client, HDR_A)

    # 跨 owner 越权访问
    r_cross = client.get(
        f"/api/profiles/{pid_a}/next-choices",
        params={"lesson_id": "w01-coding-maze", "pack_id": "age-4-5"},
        headers=HDR_B,
    )
    assert r_cross.status_code in (403, 404), r_cross.text

    # 路径穿越与 SQL 注入 pack_id
    for bad_pack in ("../../etc/passwd", "age-4-5' OR '1'='1", "<script>alert(1)</script>"):
        r_bad = client.get(
            f"/api/profiles/{pid_a}/next-choices",
            params={"lesson_id": "w01-coding-maze", "pack_id": bad_pack},
            headers=HDR_A,
        )
        assert r_bad.status_code in (404, 422), f"非法 pack_id={bad_pack!r} 应被拒绝: {r_bad.status_code}"
        assert "Traceback" not in r_bad.text
