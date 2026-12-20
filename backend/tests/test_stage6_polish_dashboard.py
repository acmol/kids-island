"""目标 #623 阶段 6 后端专项测试：家长看板深化（周度趋势、64字热力图、错题复练、周日任务卡、AI叮嘱直达）、跨日护眼、多端同步与素材守卫。"""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import ROOT, Settings
from backend.app.main import create_app
from backend.tests.conftest import as_owner, parent_headers, result


def _director_client(tmp_path, clock):
    import shutil

    courses = tmp_path / "courses"
    shutil.copytree(ROOT / "courses", courses, ignore=shutil.ignore_patterns("*.mp4", "*.webm"))
    templates = tmp_path / "templates"
    shutil.copytree(ROOT / "templates", templates)
    (tmp_path / "media").mkdir()
    settings = Settings(
        db_path=tmp_path / "stage6.db",
        courses_dir=courses,
        templates_dir=templates,
        media_dir=tmp_path / "media",
        secret="stage6-secret",
        ai_provider="director",
        allow_local_owner=True,
    )
    app = create_app(settings, clock=clock)
    return TestClient(app)


def test_weekly_trend_and_64_hanzi_heatmap_consistency(tmp_path, clock):
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice")
    pid = client.post("/api/profiles", json={"nickname": "乐乐"}, headers=alice).json()["id"]

    # 第 1 周（周一）玩 120 秒并完成 w01-literacy-flash（2 星）
    assert client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 120}, headers=alice).status_code == 200
    r1 = result(
        client, alice, pid,
        lesson_id="w01-literacy-flash", pack_id="age-4-5", score=80, wrong_count=1, duration_sec=50,
        wrong_details=[{"selected": "月", "expected": "日"}],
    )
    assert r1.status_code == 200

    # 推进 7 天进入下一周，再完成一次满分 3 星（自动消除旧错题并把第 1 周 6 字升级为熟练掌握 level=3）
    clock.advance(days=7)
    assert client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 180}, headers=alice).status_code == 200
    # 第 2 周识字只练过一次没过关（0星），验证 level=1 学习中
    r2 = result(
        client, alice, pid,
        lesson_id="w02-literacy-flash", pack_id="age-4-5", score=20, wrong_count=3, duration_sec=35,
        wrong_details=[{"selected": "土", "expected": "石"}],
    )
    assert r2.status_code == 200
    # 复练 w01 满分过关，消除 w01 错题
    r3 = result(
        client, alice, pid,
        lesson_id="w01-literacy-flash", pack_id="age-4-5", score=100, wrong_count=0, duration_sec=40,
    )
    assert r3.status_code == 200

    ph = parent_headers(client, alice)
    rep = client.get(f"/api/parent/profiles/{pid}/report?weeks=4", headers=ph)
    assert rep.status_code == 200, rep.text
    data = rep.json()

    # 1. 周度趋势精确校验
    wt = data["weekly_trend"]
    assert len(wt) == 4
    assert wt[-1]["is_current"] is True
    assert wt[-1]["play_seconds"] == 180
    assert wt[-1]["results"] == 2
    assert wt[-2]["play_seconds"] == 120
    assert wt[-2]["results"] == 1

    # 2. 64 字热力图与数据库 100% 一致
    hm = data["hanzi_heatmap"]
    assert hm["total"] == 64
    assert hm["by_stage"]["L1"]["total"] == 24
    assert hm["by_stage"]["L2"]["total"] == 24
    assert hm["by_stage"]["L3"]["total"] == 16
    assert hm["known"] == 6
    assert hm["mastered"] == 6
    assert hm["learning"] == 6
    assert hm["unseen"] == 52
    assert hm["known"] == data["stats"]["summary"]["known_hanzi"]
    by_ch = {it["glyph"]: it for it in hm["items"]}
    assert by_ch["日"]["level"] == 3 and by_ch["日"]["lesson_id"] == "w01-literacy-flash"
    assert by_ch["石"]["level"] == 1 and by_ch["石"]["known"] is False
    assert by_ch["鸟"]["level"] == 0

    # 3. 错题本只剩未解决的 w02 错题且带准确 pack_id（支持一键复练）
    wb = data["wrong_book"]
    assert len(wb) == 1
    assert wb[0]["lesson_id"] == "w02-literacy-flash"
    assert wb[0]["pack_id"] == "age-4-5"


def test_sunday_tasks_persistence_and_security(tmp_path, clock):
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice")
    bob = as_owner(client, "bob")
    pid = client.post("/api/profiles", json={"nickname": "暖暖"}, headers=alice).json()["id"]

    # 未过家长锁拒绝 403
    assert client.post(f"/api/parent/profiles/{pid}/sunday-tasks/1", json={"completed": True}, headers=alice).status_code == 403

    # 另一用户越权打卡返回 404
    bob_ph = parent_headers(client, bob)
    assert client.post(f"/api/parent/profiles/{pid}/sunday-tasks/1", json={"completed": True}, headers=bob_ph).status_code == 404

    ph = parent_headers(client, alice)
    # 非法周次 422
    assert client.post(f"/api/parent/profiles/{pid}/sunday-tasks/13", json={"completed": True}, headers=ph).status_code == 422

    # 第 1 周打卡并验证持久化
    r = client.post(f"/api/parent/profiles/{pid}/sunday-tasks/1", json={"completed": True, "note": "公园找到三片叶子"}, headers=ph)
    assert r.status_code == 200
    body = r.json()
    assert body["completed"] is True
    assert body["sunday_tasks"]["total"] == 12
    assert body["sunday_tasks"]["completed_count"] == 1
    assert body["sunday_tasks"]["recommended_week"] == 2

    rep = client.get(f"/api/parent/profiles/{pid}/report", headers=ph).json()
    w1 = next(x for x in rep["sunday_tasks"]["items"] if x["week"] == 1)
    assert w1["completed"] is True
    assert len(w1["steps"]) >= 3


def test_parent_note_reaches_ai_director_and_deliver_endpoint(tmp_path, clock):
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice")
    pid = client.post("/api/profiles", json={"nickname": "果果"}, headers=alice).json()["id"]
    ph = parent_headers(client, alice)

    # 无叮嘱时主动转达返回 422
    assert client.post(f"/api/parent/profiles/{pid}/note/deliver", headers=ph).status_code == 422
    # 无家长锁拒绝 403
    assert client.post(f"/api/parent/profiles/{pid}/note/deliver", headers=alice).status_code == 403

    note = "今天记得喝温水，玩完一起拼积木"
    saved = client.patch(f"/api/parent/profiles/{pid}/settings", json={"parent_note": note}, headers=ph)
    assert saved.status_code == 200
    assert saved.json()["parent_note"] == note

    # 1. 家长看板显示已同步 AI 导演
    rep = client.get(f"/api/parent/profiles/{pid}/report", headers=ph).json()
    assert rep["parent_note_sync"]["synced_to_director"] is True
    assert rep["parent_note_sync"]["note"] == note

    # 2. 家长点击「让波波轻声转达」立刻下发字幕指令
    deliv = client.post(f"/api/parent/profiles/{pid}/note/deliver", headers=ph)
    assert deliv.status_code == 200
    assert deliv.json()["event_ids"]
    evs = client.get(f"/api/profiles/{pid}/stage/events?after=0", headers=alice).json()["events"]
    assert any(e["command"].get("op") == "subtitle.speak" and note in e["command"].get("text", "") for e in evs)

    # 3. 孩子过关时 AI 导演自然融入家长叮嘱
    last_id = evs[-1]["id"]
    res = result(client, alice, pid, lesson_id="sample-math-1", score=100, wrong_count=0)
    assert res.status_code == 200
    evs2 = client.get(f"/api/profiles/{pid}/stage/events?after={last_id}", headers=alice).json()["events"]
    assert any(e["command"].get("op") == "subtitle.speak" and note in e["command"].get("text", "") for e in evs2)


def test_cross_day_eyecare_reset_and_multi_device_outfit_sync(tmp_path, clock):
    client = _director_client(tmp_path, clock)
    alice = as_owner(client, "alice")
    pid = client.post("/api/profiles", json={"nickname": "星星"}, headers=alice).json()["id"]
    ph = parent_headers(client, alice)
    client.patch(f"/api/parent/profiles/{pid}/settings", json={"daily_limit_minutes": 1}, headers=ph)

    # 双设备（iPad + 桌面）同天累加到上限
    p1 = client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 35, "client_id": "ipad-tab-1"}, headers=alice).json()
    assert p1["reached"] is False
    p2 = client.post(f"/api/profiles/{pid}/playtime", json={"seconds": 30, "client_id": "desktop-tab-2"}, headers=alice).json()
    assert p2["reached"] is True and p2["just_reached"] is True and p2["used_seconds"] == 65
    day1 = p2["day"]

    # 推进虚拟时钟到次日 08:00：跨日自动清零
    clock.advance(hours=23)
    p3 = client.get(f"/api/profiles/{pid}/playtime", headers=alice).json()
    assert p3["day"] != day1
    assert p3["used_seconds"] == 0
    assert p3["reached"] is False

    # 跨设备换装同步：未解锁配饰 403，已解锁（dino_hat 0星）可保存并在另一设备读到
    assert client.patch(f"/api/profiles/{pid}", json={"equipped_outfit": "crown"}, headers=alice).status_code == 403
    ok_eq = client.patch(f"/api/profiles/{pid}", json={"equipped_outfit": "dino_hat"}, headers=alice)
    assert ok_eq.status_code == 200
    assert ok_eq.json()["equipped_outfit"] == "dino_hat"
    fetched = client.get(f"/api/profiles/{pid}", headers=alice).json()
    assert fetched["equipped_outfit"] == "dino_hat"


def test_upgraded_science_svgs_and_ready_videos_with_cache_headers(client):
    # 1. 全站无 placeholder 课程，且 2 部新原创短片均存在且轻量化 (<300KB)
    cat = client.get("/api/courses/age-4-5/catalog").json()
    lessons = [l for w in cat["weeks"] for l in w["lessons"]]
    assert all(not l.get("placeholder") for l in lessons)
    vids = {l["id"]: l for l in lessons if l["kind"] == "video"}
    assert {"w01-science-video", "w06-science-video", "w12-science-video"} <= set(vids)

    media_dir = ROOT / "courses" / "age-4-5" / "media"
    for fn in ("brush-teeth-song.mp4", "brush-teeth-song.webm", "rocket-launch.mp4", "rocket-launch.webm"):
        fp = media_dir / fn
        assert fp.is_file(), f"missing video asset {fn}"
        assert 10_000 < fp.stat().st_size < 300_000, f"unexpected video size for {fn}: {fp.stat().st_size}"

    # 2. 全部 12 张科普图解 SVG 安全（零脚本/零事件/零外链）且返回长效缓存头，JSON 仍返回 404
    for svg_path in sorted(media_dir.glob("w*.svg")):
        raw = svg_path.read_text("utf-8")
        assert "<script" not in raw.lower()
        assert not re.search(r"\bon[a-z]+\s*=", raw, re.I)
        stripped = raw.replace("http://www.w3.org/2000/svg", "")
        assert "http://" not in stripped and "https://" not in stripped
        resp = client.get(f"/courses/age-4-5/media/{svg_path.name}")
        assert resp.status_code == 200
        assert "max-age=" in resp.headers.get("cache-control", "")

    assert client.get("/courses/age-4-5/course-pack.json").status_code == 404
