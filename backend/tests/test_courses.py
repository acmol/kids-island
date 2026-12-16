import json
import shutil

from backend.app.config import ROOT


def test_healthz_and_openapi(client):
    h = client.get("/healthz")
    assert h.status_code == 200 and h.json()["status"] == "ok"
    assert h.json()["packs"] == ["sample"]
    spec = client.get("/openapi.json").json()
    for p in ("/api/stage/navigate", "/api/profiles/{pid}/lesson-result", "/_supai/whoami", "/healthz"):
        assert p in spec["paths"]


def test_catalog_lists_weeks_domains_and_lessons(client):
    cat = client.get("/api/courses/sample/catalog").json()
    assert cat["pack_id"] == "sample"
    assert [w["week"] for w in cat["weeks"]] == [1]
    ids = [x["id"] for x in cat["weeks"][0]["lessons"]]
    assert ids == ["sample-math-1", "sample-literacy-1", "sample-image-1", "sample-video-1"]
    assert cat["by_domain"]["science"] == ["sample-image-1", "sample-video-1"]
    kinds = {x["id"]: x["kind"] for x in cat["weeks"][0]["lessons"]}
    assert {"template", "image", "video"} <= set(kinds.values())


def test_lesson_detail_resolves_assets_and_stage_command(client):
    img = client.get("/api/courses/sample/lessons/sample-image-1").json()
    assert img["stage"] == {"op": "stage.show", "kind": "image", "src": "/courses/sample/media/rainbow.svg",
                            "caption": "彩虹有七种颜色"}
    assert img["asset_exists"] is True
    vid = client.get("/api/courses/sample/lessons/sample-video-1").json()
    assert vid["placeholder"] is True and vid["stage"]["kind"] == "video" and vid["stage"]["autoplay"] is True
    tpl = client.get("/api/courses/sample/lessons/sample-math-1").json()
    assert tpl["stage"] == {"op": "stage.show", "kind": "template", "template": "sample_tap", "args": {"target": 5}}
    assert client.get("/api/courses/sample/lessons/nope").status_code == 404
    assert client.get("/api/courses/nope/catalog").status_code == 404


def test_generic_loader_hot_loads_other_age_and_domains(client, settings):
    """加载器不写死年龄段/领域/题目：新增一个完全不同的包，无需重启即出现。"""
    pack = {"pack_id": "age-9-10", "title": "小学高年级", "domains": [{"id": "english", "name": "英语"}],
            "weeks": [{"week": 3, "title": "W3", "lessons": [
                {"id": "e-1", "title": "colors", "domain": "english", "kind": "html", "html": "<p>red</p>"}]}]}
    d = settings.courses_dir / "age-9-10"
    d.mkdir()
    (d / "course-pack.json").write_text(json.dumps(pack), "utf-8")
    packs = {p["pack_id"] for p in client.get("/api/courses").json()["packs"]}
    assert packs == {"sample", "age-9-10"}
    cat = client.get("/api/courses/age-9-10/catalog").json()
    assert cat["by_domain"] == {"english": ["e-1"]} and cat["weeks"][0]["week"] == 3
    assert client.get("/api/courses/age-9-10/lessons/e-1").json()["stage"]["html"] == "<p>red</p>"


def test_invalid_pack_is_reported_not_fatal(client, settings):
    bad = settings.courses_dir / "broken"
    bad.mkdir()
    (bad / "course-pack.json").write_text(json.dumps({
        "pack_id": "broken", "weeks": [{"week": 1, "lessons": [
            {"id": "x", "domain": "undeclared", "kind": "image", "src": "a.png"}]}]}), "utf-8")
    dup = settings.courses_dir / "dup"
    dup.mkdir()
    (dup / "course-pack.json").write_text("{not json", "utf-8")
    r = client.get("/api/courses").json()
    assert [p["pack_id"] for p in r["packs"]] == ["sample"]
    assert "undeclared" in r["invalid"]["broken"] and "dup" in r["invalid"]
    assert client.get("/healthz").json()["invalid_packs"].keys() >= {"broken", "dup"}


def test_pack_id_mismatch_and_traversal_rejected(client, settings):
    d = settings.courses_dir / "mismatch"
    d.mkdir()
    (d / "course-pack.json").write_text(json.dumps({"pack_id": "other", "weeks": []}), "utf-8")
    assert "mismatch" in client.get("/api/courses").json()["invalid"]
    assert client.get("/api/courses/..%2Fsecret/catalog").status_code == 404


def test_static_routes(client):
    assert client.get("/templates/sample_tap.html").status_code == 200
    assert "StageBridge" in client.get("/templates/sample_tap.html").text
    assert client.get("/courses/sample/media/rainbow.svg").headers["content-type"].startswith("image/svg")
    assert client.get("/courses/sample/course-pack.json").status_code == 404  # 不暴露课程包配置
    assert client.get("/api/templates").json() == {"templates": ["sample_tap"]}
    assert client.get("/media/none.png").status_code == 404
