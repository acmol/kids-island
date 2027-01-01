import json
import shutil

from backend.app.config import ROOT


def test_healthz_and_openapi(client):
    h = client.get("/healthz")
    assert h.status_code == 200 and h.json()["status"] == "ok"
    assert h.json()["packs"] == ["age-4-5", "english", "island", "pinyin", "sample"]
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
    assert img["stage"] == {
        "op": "stage.show", "kind": "image", "src": "/courses/sample/media/rainbow.svg",
        "caption": "彩虹有七种颜色", "lesson_id": "sample-image-1", "lesson_title": "彩虹的颜色",
        "domain": "science", "pack_id": "sample",
    }
    assert img["asset_exists"] is True
    vid = client.get("/api/courses/sample/lessons/sample-video-1").json()
    assert vid["placeholder"] is True and vid["stage"]["kind"] == "video" and vid["stage"]["autoplay"] is True
    tpl = client.get("/api/courses/sample/lessons/sample-math-1").json()
    assert tpl["stage"] == {
        "op": "stage.show", "kind": "template", "template": "sample_tap", "args": {"target": 5},
        "lesson_id": "sample-math-1", "lesson_title": "点一点数一数", "domain": "math", "pack_id": "sample",
    }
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
    assert packs == {"age-4-5", "age-9-10", "english", "island", "pinyin", "sample"}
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
    assert [p["pack_id"] for p in r["packs"]] == ["age-4-5", "english", "island", "pinyin", "sample"]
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
    assert client.get("/api/templates").json() == {"templates": ["ai_brain_teaser", "ai_detective", "ai_magic_studio", "ai_roleplay_world", "ai_theater", "ai_tutor_bot", "block_maze", "classify_lab", "count_bond", "data_chart_lab", "english_phonics_lab", "english_reader", "flash_card", "geometry_sandbox", "hanzi_grade", "hanzi_magic", "idiom_vocab_arena", "life_math_studio", "math_lab_g35", "pattern_strip", "pinyin_magic", "poetry_garden", "reading_detective", "sample_tap", "science_lab", "sentence_builder", "speak_quest", "stage_count", "story_theater", "word_problem_atelier"]}
    assert client.get("/media/none.png").status_code == 404


def test_frontend_pwa_served_without_shadowing_api(client, settings):
    root = client.get("/")
    assert root.status_code == 200 and "小小AI启蒙岛" in root.text and "manifest.webmanifest" in root.text
    assert root.headers["cache-control"] == "no-cache"
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200 and manifest.json()["display"] == "standalone"
    js = client.get("/app.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    assert client.get("/icons/icon-512.png").headers["content-type"].startswith("image/png")
    assert client.get("/api/courses").headers["content-type"].startswith("application/json")
    assert client.get("/sw.js").headers["cache-control"] == "no-cache"
    font = client.get("/fonts/ZCOOLKuaiLe-Regular.ttf")
    assert font.status_code == 200 and font.headers["access-control-allow-origin"] == "*"
    # 导航指令中的相对音频路径解析成课程包静态地址
    audio_pack = settings.courses_dir / "audio-demo"
    (audio_pack / "audio").mkdir(parents=True)
    (audio_pack / "audio" / "hello.wav").write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    (audio_pack / "course-pack.json").write_text(
        json.dumps({
            "pack_id": "audio-demo",
            "title": "音频解析测试包",
            "weeks": [{"week": 1, "title": "第1周", "lessons": [{
                "id": "audio-demo-1", "title": "音频测试课", "domain": "science",
                "kind": "companion", "scene": "island",
                "audio_url": "audio/hello.wav", "subtitle": "听一听欢迎声音",
            }]}],
        }),
        "utf-8",
    )
    pid = client.post("/api/profiles", json={"nickname": "音频测试"}, headers={"x-supai-user-id": "audio-owner"}).json()["id"]
    nav = client.post("/api/stage/navigate", json={"profile_id": pid, "pack_id": "audio-demo", "lesson_id": "audio-demo-1"},
                      headers={"x-supai-user-id": "audio-owner"})
    assert nav.status_code == 200
    state = client.get(f"/api/profiles/{pid}/stage/state", headers={"x-supai-user-id": "audio-owner"}).json()
    assert state["subtitle"]["audio_url"] == "/courses/audio-demo/audio/hello.wav"
    assert client.get(state["subtitle"]["audio_url"]).status_code == 200
    assert client.get("/courses/island/course-pack.json").status_code == 404
    assert client.get("/courses/island/weeks/arithmetic.json").status_code == 404
    assert client.get("/courses/island/audio/welcome.wav").status_code == 200


def test_modular_week_files_loaded_hot_reloaded_and_protected(client, settings):
    """courses/<pack>/weeks/*.json 自动合并、热加载、重复 id 校验且静态路由屏蔽。"""
    cat = client.get("/api/courses/island/catalog").json()
    ids = {les["id"] for w in cat["weeks"] for les in w["lessons"]}
    arith_ids = sorted(i for i in ids if i.startswith("arith-"))
    assert len(arith_ids) == 28, arith_ids
    assert {"arith-add-01", "arith-sub-01", "arith-mix-01", "arith-mul-01", "arith-div-01", "arith-all-03"} <= set(arith_ids)
    assert client.get("/courses/island/weeks/arithmetic.json").status_code == 404

    # 临时包验证热加载新增/删除 weeks/*.json 与重复 lesson_id 拦截
    d = settings.courses_dir / "mod-test"
    (d / "weeks").mkdir(parents=True)
    (d / "course-pack.json").write_text(json.dumps({
        "pack_id": "mod-test", "title": "模块化测试", "domains": [{"id": "math", "name": "数学"}],
        "weeks": [{"week": 1, "title": "基础", "lessons": [
            {"id": "m-1", "title": "基课", "domain": "math", "kind": "html", "html": "<p>1</p>"}]}]}), "utf-8")
    assert [x["id"] for w in client.get("/api/courses/mod-test/catalog").json()["weeks"] for x in w["lessons"]] == ["m-1"]

    extra = d / "weeks" / "extra.json"
    extra.write_text(json.dumps({"weeks": [{"week": 2, "title": "扩展", "lessons": [
        {"id": "m-2", "title": "扩课", "domain": "math", "kind": "html", "html": "<p>2</p>"}]}]}), "utf-8")
    assert [x["id"] for w in client.get("/api/courses/mod-test/catalog").json()["weeks"] for x in w["lessons"]] == ["m-1", "m-2"]
    assert client.get("/courses/mod-test/weeks/extra.json").status_code == 404

    # 重复 lesson_id 报告为无效包而不崩溃
    extra.write_text(json.dumps({"weeks": [{"week": 2, "title": "冲突", "lessons": [
        {"id": "m-1", "title": "重复", "domain": "math", "kind": "html", "html": "<p>dup</p>"}]}]}), "utf-8")
    assert "duplicate lesson id m-1" in client.get("/api/courses").json()["invalid"]["mod-test"]
