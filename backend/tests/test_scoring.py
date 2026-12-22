import pytest

from backend.app.scoring import compute_stars
from backend.tests.conftest import result


@pytest.mark.parametrize("score,wrong,expected", [
    (100, 0, 3), (90, 0, 3), (95, 1, 2), (90, 2, 2), (70, 0, 2), (69, 0, 1), (40, 5, 1), (39, 0, 0), (0, 0, 0)])
def test_compute_stars_table(score, wrong, expected):
    assert compute_stars(score, wrong) == expected


def test_perfect_result_persists_everything(client, alice, kid):
    r = result(client, alice, kid, wrong_count=0, hints_used=1, duration_sec=42).json()
    assert r["stars"] == 3 and r["stars_awarded"] == 3 and r["total_stars"] == 3 and r["first_clear"] is True
    # 阶段 2 的 island 包新增了三颗星可解锁的配饰，与 sample 包的 hat_red 一起解锁
    assert r["new_outfits"] == ["dino_hat", "space_helmet", "hat_red"]
    p = client.get(f"/api/profiles/{kid}", headers=alice).json()
    assert p["stars"] == 3 and p["unlocked_outfits"] == ["dino_hat", "hat_red", "space_helmet"]
    st = client.get(f"/api/profiles/{kid}/stats", headers=alice).json()
    assert st["summary"]["results"] == 1 and st["summary"]["lesson_seconds"] == 42
    assert st["summary"]["hints_used"] == 1 and st["summary"]["lessons_cleared"] == 1


def test_server_computes_stars_ignores_client_claim(client, alice, kid):
    r = result(client, alice, kid, score=30, stars=3).json()
    assert r["stars"] == 0 and r["client_stars"] == 3 and r["total_stars"] == 0


def test_replay_only_awards_improvement(client, alice, kid):
    assert result(client, alice, kid, score=50).json()["stars_awarded"] == 1       # 1 星
    assert result(client, alice, kid, score=50).json()["stars_awarded"] == 0       # 刷同样成绩不再加
    assert result(client, alice, kid, score=75, wrong_count=1).json()["stars_awarded"] == 1  # 升到 2 星，补 1
    assert result(client, alice, kid, score=100).json()["stars_awarded"] == 1      # 升到 3 星，补 1
    assert result(client, alice, kid, score=100).json()["stars_awarded"] == 0
    assert client.get(f"/api/profiles/{kid}", headers=alice).json()["stars"] == 3


def test_outfit_unlock_thresholds_accumulate_across_lessons(client, alice, kid):
    result(client, alice, kid, lesson_id="sample-math-1")                      # 3
    result(client, alice, kid, lesson_id="sample-image-1")                     # 6
    r = result(client, alice, kid, lesson_id="sample-literacy-1")              # 9 -> 解锁 cape_blue
    assert r.json()["total_stars"] == 9 and r.json()["new_outfits"] == ["cape_blue"]
    assert client.get(f"/api/profiles/{kid}", headers=alice).json()["unlocked_outfits"] == [
        "cape_blue", "crown", "dino_hat", "doctor_glasses", "hat_red", "magic_hat", "space_helmet"]
    # 再玩不会重复解锁
    assert result(client, alice, kid, lesson_id="sample-literacy-1").json()["new_outfits"] == []


def test_wrong_book_and_resolution(client, alice, kid):
    d = [{"selected": 6, "expected": 5}, {"selected": 4, "expected": 5}]
    result(client, alice, kid, score=60, wrong_count=2, wrong_details=d)
    wb = client.get(f"/api/profiles/{kid}/wrong-book", headers=alice).json()
    assert len(wb) == 2 and wb[0]["detail"] == {"selected": 4, "expected": 5} and wb[0]["lesson_id"] == "sample-math-1"
    assert client.get(f"/api/profiles/{kid}/stats", headers=alice).json()["summary"]["wrong_book_open"] == 2
    # 另一课的干净通关不影响这两条
    result(client, alice, kid, lesson_id="sample-image-1")
    assert len(client.get(f"/api/profiles/{kid}/wrong-book", headers=alice).json()) == 2
    # 同一课干净通关后标记为已攻克
    result(client, alice, kid)
    assert client.get(f"/api/profiles/{kid}/wrong-book", headers=alice).json() == []
    assert len(client.get(f"/api/profiles/{kid}/wrong-book?include_resolved=true", headers=alice).json()) == 2


def test_known_hanzi_from_lesson_and_payload(client, alice, kid):
    r = result(client, alice, kid, lesson_id="sample-literacy-1").json()
    assert r["new_hanzi"] == ["日", "月"]
    assert result(client, alice, kid, lesson_id="sample-literacy-1").json()["new_hanzi"] == []
    r = result(client, alice, kid, lesson_id="sample-math-1", learned_chars=["山", "水", "山", "ab"]).json()
    assert r["new_hanzi"] == ["山", "水"]
    got = [h["hanzi"] for h in client.get(f"/api/profiles/{kid}/hanzi", headers=alice).json()]
    assert sorted(got) == sorted(["日", "月", "山", "水"])
    # 没过关（0 星）不记已认字
    r = result(client, alice, kid, lesson_id="sample-literacy-1", score=10, learned_chars=["火"]).json()
    assert r["new_hanzi"] == []


def test_domain_accuracy_weak_points_and_daily(client, alice, kid, clock):
    result(client, alice, kid, lesson_id="sample-math-1", score=100, wrong_count=0, duration_sec=60)
    result(client, alice, kid, lesson_id="sample-math-1", score=50, wrong_count=3, duration_sec=30,
           wrong_details=[{"x": 1}] * 3)
    clock.advance(days=1)
    result(client, alice, kid, lesson_id="sample-image-1", score=90, wrong_count=0, duration_sec=20)
    st = client.get(f"/api/profiles/{kid}/stats?days=3", headers=alice).json()
    dom = {d["domain"]: d for d in st["domains"]}
    assert set(dom) == {"math", "literacy", "coding", "science", "english"}
    assert dom["math"]["results"] == 2 and dom["math"]["avg_score"] == 75.0 and dom["math"]["accuracy"] == 0.75
    assert dom["math"]["clean_rate"] == 0.5
    assert dom["science"]["accuracy"] == 0.9 and dom["science"]["clean_rate"] == 1.0
    assert dom["literacy"]["accuracy"] is None and dom["literacy"]["results"] == 0
    # 薄弱点：math 课程 wrong_total=3 触发（平均 75 但错 ≥2）
    assert [w["lesson_id"] for w in st["weak_points"]] == ["sample-math-1"]
    assert st["weak_points"][0]["wrong_total"] == 3 and st["weak_points"][0]["avg_score"] == 75.0
    assert [d["day"] for d in st["daily"]] == ["2026-12-13", "2026-12-14", "2026-12-15"]
    assert [d["lesson_seconds"] for d in st["daily"]] == [0, 90, 20]
    assert [d["results"] for d in st["daily"]] == [0, 2, 1]


def test_low_average_is_weak_even_without_wrong_count(client, alice, kid):
    result(client, alice, kid, lesson_id="sample-image-1", score=60, wrong_count=0)
    w = client.get(f"/api/profiles/{kid}/stats", headers=alice).json()["weak_points"]
    assert [x["lesson_id"] for x in w] == ["sample-image-1"]


def test_progress_best_per_lesson(client, alice, kid):
    result(client, alice, kid, score=50)
    result(client, alice, kid, score=100)
    pr = client.get(f"/api/profiles/{kid}/progress", headers=alice).json()["sample/sample-math-1"]
    assert pr["best_stars"] == 3 and pr["best_score"] == 100 and pr["plays"] == 2


def test_adhoc_lesson_needs_valid_domain(client, alice, kid):
    r = result(client, alice, kid, lesson_id="ai-made-1")
    assert r.status_code == 422
    r = result(client, alice, kid, lesson_id="ai-made-1", domain="math", template="html")
    assert r.status_code == 200 and r.json()["stars"] == 3
    assert result(client, alice, kid, lesson_id="ai-made-1", domain="bogus").status_code == 422
    assert result(client, alice, kid, lesson_id="ai-made-1", domain="math", pack_id="nope").status_code == 404


@pytest.mark.parametrize("bad", [{"score": 101}, {"score": -1}, {"wrong_count": -1}, {"duration_sec": 99999},
                                 {"stars": 4}, {"hints_used": "x"}])
def test_result_validation(client, alice, kid, bad):
    assert result(client, alice, kid, **bad).status_code == 422
    assert client.get(f"/api/profiles/{kid}/stats", headers=alice).json()["summary"]["results"] == 0


def test_event_endpoint_accepts_lesson_result(client, alice, kid):
    body = {"event": "lesson.result", "lesson_id": "sample-math-1", "domain": "math", "template": "count_bond",
            "score": 100, "stars": 3, "attempts": 3, "wrong_count": 0, "hints_used": 0, "duration_sec": 42,
            "wrong_details": []}
    r = client.post(f"/api/profiles/{kid}/events", json=body, headers=alice)
    assert r.status_code == 200 and r.json()["total_stars"] == 3
    assert client.post(f"/api/profiles/{kid}/events", json={"event": "bogus"}, headers=alice).status_code == 422
