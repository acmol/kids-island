"""目标 #622：教学大纲驱动课程包生成管道、4～5 岁 12 周课程包、TTS 预生成与变异验证。"""
from __future__ import annotations

import base64
import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from generator.build_course import build_course_pack, load_curriculum, main as cli_main, parse_week_selector  # noqa: E402
from generator.tts_volc import TTSConfigError, TTSSynthesisError, VolcTTSClient, VolcTTSConfig  # noqa: E402
from generator.validator import ValidationFailure, validate_course_pack  # noqa: E402

CURRICULUM_PATH = ROOT / "curriculum" / "age-4-5.yaml"
PACK_DIR = ROOT / "courses" / "age-4-5"
PACK_FILE = PACK_DIR / "course-pack.json"

# 严格对照 docs/curriculum-4-5.md 第三节 64 个高频启蒙汉字分阶表
EXPECTED_L1_24 = list("日月山水火木石土田人口目耳手足大小多少上下天地云")
EXPECTED_L2_24 = list("鸟鱼虫马牛羊花草果雨风雪星门车船家爸妈爱吃喝走飞")
EXPECTED_L3_16 = list("开关红黄蓝绿高矮长短快慢笑哭看听")
EXPECTED_ALL_64 = EXPECTED_L1_24 + EXPECTED_L2_24 + EXPECTED_L3_16


def test_curriculum_yaml_matches_docs_curriculum_4_5():
    """curriculum/age-4-5.yaml 严格映射 12 周、3 阶、4 大领域、64 个高频汉字与 7 天周循环。"""
    cur = load_curriculum(CURRICULUM_PATH)
    assert cur["pack_id"] == "age-4-5"
    assert [d["id"] for d in cur["domains"]] == ["math", "literacy", "coding", "science"]
    assert sum(d["weight"] for d in cur["domains"]) == 100
    assert [s["id"] for s in cur["stages"]] == ["L1", "L2", "L3"]
    assert [w["week"] for w in cur["weeks"]] == list(range(1, 13))
    assert len(cur["weekly_rhythm"]) == 7
    assert any(d.get("screen_free") for d in cur["weekly_rhythm"])

    bank = cur["hanzi_bank"]
    assert len(bank) == 64
    assert [x["glyph"] for x in bank if x["stage"] == "L1"] == EXPECTED_L1_24
    assert [x["glyph"] for x in bank if x["stage"] == "L2"] == EXPECTED_L2_24
    assert [x["glyph"] for x in bank if x["stage"] == "L3"] == EXPECTED_L3_16
    assert len({x["id"] for x in bank}) == 64


def test_committed_age_4_5_pack_passes_full_validation_and_api(client):
    """首期落仓课程包 courses/age-4-5/ 全量通过校验、6 类模板齐备、64 汉字完整，且后端 API 正常提供。"""
    pack_data = json.loads(PACK_FILE.read_text("utf-8"))
    summary = validate_course_pack(pack_data, PACK_DIR, expected_hanzi=EXPECTED_ALL_64, check_assets=True)
    assert summary["pack_id"] == "age-4-5"
    assert summary["weeks"] == 12
    assert summary["hanzi_count"] == 64
    assert set(summary["templates"].keys()) == {
        "count_bond", "pattern_strip", "flash_card", "hanzi_magic", "science_lab", "ai_theater", "block_maze", "classify_lab"
    }
    assert summary["kinds"]["image"] >= 1
    assert summary["kinds"]["video"] >= 1

    # 后端目录与详情 API 透传阶段/新字/亲子延伸卡，且保留 island 全部既有课程
    cat = client.get("/api/courses/age-4-5/catalog").json()
    assert len(cat["weeks"]) == 12
    assert cat["weeks"][0]["stage"] == "L1"
    assert cat["weeks"][0]["hanzi"] == list("日月山水火木")
    assert len(cat["weeks"][0]["parent_tips"]) >= 4
    assert len(cat["weekly_rhythm"]) == 7
    assert all(len(cat["by_domain"][d]) >= 12 for d in ("math", "literacy", "coding", "science"))

    # 验证向后兼容：island 仍完整包含算术 28 关与编程 24 关
    island = client.get("/api/courses/island/catalog").json()
    island_ids = {les["id"] for w in island["weeks"] for les in w["lessons"]}
    assert sum(1 for i in island_ids if i.startswith("arith-")) == 28
    assert {"maze-stage-1", "maze-stage-2", "maze-stage-3", "maze-stage-4"} <= island_ids


def test_build_full_and_incremental_week_rebuild(tmp_path: Path):
    """修改大纲某周主题和汉字后按周增量重生成，只更新该周、其余 11 周原样保留并通过全量校验。"""
    out_dir = tmp_path / "courses"
    r_full = build_course_pack(CURRICULUM_PATH, out_dir)
    assert r_full["mode"] == "full" and r_full["weeks"] == 12 and r_full["hanzi_count"] == 64

    pack_file = out_dir / "age-4-5" / "course-pack.json"
    before = json.loads(pack_file.read_text("utf-8"))
    w1_before = copy.deepcopy(before["weeks"][0])

    # 修改大纲副本：改变第 3 周标题、替换汉字为自定义新字「电、光」，增量仅重编译第 3 周
    cur_copy = yaml.safe_load(CURRICULUM_PATH.read_text("utf-8"))
    cur_copy["require_full_hanzi_bank"] = False
    cur_copy["weeks"][2]["title"] = "第 3 周 · 改大纲实测（电与光）"
    cur_copy["weeks"][2]["hanzi"] = ["电", "光", "大", "小", "多"]
    cur_copy["hanzi_bank"].append(
        {"id": "dian", "glyph": "电", "stage": "L1", "week": 3, "pinyin": "diàn", "meaning": "闪电", "say": "电，闪电的电"}
    )
    cur_copy["hanzi_bank"].append(
        {"id": "guang", "glyph": "光", "stage": "L1", "week": 3, "pinyin": "guāng", "meaning": "阳光", "say": "光，阳光的光"}
    )
    custom_yaml = tmp_path / "age-4-5-edited.yaml"
    custom_yaml.write_text(yaml.safe_dump(cur_copy, allow_unicode=True, sort_keys=False), "utf-8")

    r_inc = build_course_pack(custom_yaml, out_dir, weeks=parse_week_selector("3"))
    assert r_inc["mode"] == "incremental" and r_inc["rebuilt_weeks"] == [3]

    after = json.loads(pack_file.read_text("utf-8"))
    assert after["weeks"][0] == w1_before  # 未选中的第 1 周完全不变
    w3 = after["weeks"][2]
    assert w3["title"] == "第 3 周 · 改大纲实测（电与光）"
    assert w3["hanzi"] == ["电", "光", "大", "小", "多"]
    flash = next(les for les in w3["lessons"] if les["id"] == "w03-literacy-flash")
    assert [c["glyph"] for c in flash["args"]["cards"]] == ["电", "光", "大", "小", "多"]
    assert all("<svg" in c["evolution"][0]["svg"] for c in flash["args"]["cards"])


def test_modified_curriculum_hot_loads_into_backend_without_code_change(client, settings, tmp_path: Path):
    """改大纲产出全新课程包放入 courses_dir 后，后端无需改代码、无需重启即可加载导航与记分。"""
    cur = yaml.safe_load(CURRICULUM_PATH.read_text("utf-8"))
    cur["pack_id"] = "age-custom-demo"
    cur["title"] = "自定义大纲演示包"
    cur["require_full_hanzi_bank"] = False
    cur["weeks"] = [cur["weeks"][0]]
    cur["weeks"][0]["title"] = "第 1 周 · 热加载验证"
    cur["weeks"][0]["hanzi"] = ["日", "月", "云"]
    yaml_file = tmp_path / "custom.yaml"
    yaml_file.write_text(yaml.safe_dump(cur, allow_unicode=True, sort_keys=False), "utf-8")

    rc = cli_main(["--curriculum", str(yaml_file), "--output-dir", str(settings.courses_dir)])
    assert rc == 0

    cat = client.get("/api/courses/age-custom-demo/catalog").json()
    assert cat["title"] == "自定义大纲演示包"
    assert cat["weeks"][0]["title"] == "第 1 周 · 热加载验证"
    assert cat["weeks"][0]["hanzi"] == ["日", "月", "云"]
    flash = client.get("/api/courses/age-custom-demo/lessons/w01-literacy-flash").json()
    assert [c["glyph"] for c in flash["stage"]["args"]["cards"]] == ["日", "月", "云"]


def test_volc_tts_client_mock_cache_and_secret_redaction(tmp_path: Path):
    """火山 TTS 客户端：正确鉴权与落盘、二次运行 100% 命中缓存、无凭证安全降级、日志与异常零密钥泄露。"""
    fake_secret = "SECRET-VOLC-TOKEN-NEVER-PRINT-999"
    cfg = VolcTTSConfig(appid="app-demo", token=fake_secret, cluster="volcano_tts", voice_type="BV700_V2_streaming")
    assert fake_secret not in repr(cfg)

    calls: list[dict[str, Any]] = []
    fake_mp3 = b"ID3\x03\x00\x00\x00\x00\x00\x00FAKEAUDIO"

    class FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any]):
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict[str, Any]:
            return self._payload

    def fake_post(url: str, headers: dict[str, str], json: dict[str, Any], timeout: float):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return FakeResp(200, {"code": 3000, "data": base64.b64encode(fake_mp3).decode("ascii")})

    # 只编译 1 周以加速单测
    cur = yaml.safe_load(CURRICULUM_PATH.read_text("utf-8"))
    cur["pack_id"] = "tts-demo"
    cur["require_full_hanzi_bank"] = False
    cur["weeks"] = [cur["weeks"][0]]
    yaml_file = tmp_path / "tts.yaml"
    yaml_file.write_text(yaml.safe_dump(cur, allow_unicode=True, sort_keys=False), "utf-8")

    # 1) 无凭证 --with-tts + skip -> 安全跳过零网络
    out_skip = tmp_path / "out_skip"
    r_skip = build_course_pack(yaml_file, out_skip, with_tts=True, tts_fallback="skip", env={})
    assert r_skip["tts"]["status"] == "skipped_no_credentials"
    assert r_skip["tts"]["synthesized"] == 0

    # 2) 无凭证 --with-tts + error -> 明确报错
    with pytest.raises(TTSConfigError):
        build_course_pack(yaml_file, out_skip, with_tts=True, tts_fallback="error", env={})

    # 3) Mock 火山 TTS 首次合成 + 二次缓存命中
    out_ok = tmp_path / "out_ok"
    client1 = VolcTTSClient(cfg, out_ok / "tts-demo" / "audio", http_post=fake_post)
    r1 = build_course_pack(yaml_file, out_ok, with_tts=True, tts_client=client1)
    assert r1["tts"]["status"] == "ok"
    assert r1["tts"]["synthesized"] == len(calls) and r1["tts"]["synthesized"] >= 11  # 5 课旁白 + 6 汉字
    assert calls[0]["headers"]["Authorization"] == f"Bearer;{fake_secret}"
    assert calls[0]["json"]["app"]["appid"] == "app-demo"
    pack_json = json.loads((out_ok / "tts-demo" / "course-pack.json").read_text("utf-8"))
    assert pack_json["weeks"][0]["lessons"][0]["audio_url"].startswith("audio/les-")
    assert len(pack_json["hanzi_audio"]) == 6
    assert (out_ok / "tts-demo" / pack_json["weeks"][0]["lessons"][0]["audio_url"]).read_bytes() == fake_mp3

    # 二次重跑：全部命中哈希缓存，0 次新增网络调用
    prev_calls = len(calls)
    client2 = VolcTTSClient(cfg, out_ok / "tts-demo" / "audio", http_post=fake_post)
    r2 = build_course_pack(yaml_file, out_ok, with_tts=True, tts_client=client2)
    assert len(calls) == prev_calls
    assert r2["tts"]["synthesized"] == 0 and r2["tts"]["cached"] >= 5

    # 4) 失败异常绝不泄露 token
    def fail_post(url: str, headers: dict[str, str], json: dict[str, Any], timeout: float):
        raise RuntimeError(f"upstream rejected {fake_secret}")

    bad_client = VolcTTSClient(VolcTTSConfig(appid="a", token=fake_secret, max_retries=0), tmp_path / "bad_audio", http_post=fail_post)
    with pytest.raises(TTSSynthesisError) as ei:
        bad_client.synthesize_to_relpath("k1", "测试")
    assert fake_secret not in str(ei.value)


def test_security_boundaries_static_json_blocked_and_svg_clean(client, tmp_path: Path):
    """安全验证：静态路由屏蔽 age-4-5 course-pack.json、非法 pack_id 防路径穿越、所有 SVG 零脚本零外链。"""
    assert client.get("/courses/age-4-5/course-pack.json").status_code == 404
    svg_resp = client.get("/courses/age-4-5/media/w01-brush-teeth.svg")
    assert svg_resp.status_code == 200 and svg_resp.headers["content-type"].startswith("image/svg")

    # 防路径穿越 pack_id
    bad_yaml = tmp_path / "escape.yaml"
    bad_yaml.write_text("pack_id: ../escape\nweeks: [{week: 1, lessons: []}]\n", "utf-8")
    with pytest.raises(ValueError, match="invalid pack_id"):
        build_course_pack(bad_yaml, tmp_path / "out")

    # 检查全部生成 SVG 文件与 flash_card 内联 SVG 无脚本、无事件处理器、无外链
    for svg_file in (PACK_DIR / "media").glob("*.svg"):
        txt = svg_file.read_text("utf-8").lower()
        for bad in ("<script", "onerror=", "onload=", "javascript:", "http://", "https://"):
            assert bad not in txt.replace("http://www.w3.org/2000/svg", ""), f"{svg_file.name} contains {bad}"

    pack_data = json.loads(PACK_FILE.read_text("utf-8"))
    for w in pack_data["weeks"]:
        for les in w["lessons"]:
            if les.get("template") == "flash_card":
                for card in les["args"]["cards"]:
                    for frame in card.get("evolution", []):
                        svg_txt = str(frame.get("svg") or "").lower().replace("http://www.w3.org/2000/svg", "")
                        for bad in ("<script", "onerror=", "onload=", "javascript:", "http://", "https://"):
                            assert bad not in svg_txt, f"{les['id']} {card['glyph']} contains {bad}"


def test_mutation_negative_validator_catches_broken_packs():
    """变异/反向验证：破坏 Schema、迷宫连通性、64 字覆盖、故事跳转、分类特征与媒体路径时校验必须报错。"""
    base = json.loads(PACK_FILE.read_text("utf-8"))

    # 变异 1：count_bond 超出 Schema 上界 (count=99)
    m1 = copy.deepcopy(base)
    m1["weeks"][0]["lessons"][0]["args"]["rounds"][0]["count"] = 99
    with pytest.raises(ValidationFailure, match="schema error"):
        validate_course_pack(m1, PACK_DIR)

    # 变异 2：封死 block_maze 迷宫通路 -> 求解器判 unsolvable
    m2 = copy.deepcopy(base)
    maze_les = next(l for l in m2["weeks"][0]["lessons"] if l["template"] == "block_maze")
    maze_les["args"]["levels"][0]["map"] = ["S#G"]
    with pytest.raises(ValidationFailure, match="unsolvable maze"):
        validate_course_pack(m2, PACK_DIR)

    # 变异 3：删除第 11 周所有包含「听」的课中该字 -> 64 汉字覆盖失败
    m3 = copy.deepcopy(base)
    for les in m3["weeks"][10]["lessons"]:
        if "听" in (les.get("hanzi") or []):
            les["hanzi"] = [ch for ch in les["hanzi"] if ch != "听"]
    with pytest.raises(ValidationFailure, match="missing 1 expected hanzi: 听"):
        validate_course_pack(m3, PACK_DIR, expected_hanzi=EXPECTED_ALL_64)

    # 变异 4：破坏 story_theater 悬空 next 引用
    m4 = copy.deepcopy(base)
    st_les = next(l for l in m4["weeks"][0]["lessons"] if l["template"] == "story_theater")
    st_les["args"]["scenes"][0]["next"] = "non_existent_scene"
    with pytest.raises(ValidationFailure, match="not found"):
        validate_course_pack(m4, PACK_DIR)

    # 变异 5：classify_lab 使用未声明特征
    m5 = copy.deepcopy(base)
    cl_les = next(l for l in m5["weeks"][3]["lessons"] if l.get("template") == "classify_lab")
    cl_les["args"]["train"][0]["features"].append("ghost_feature")
    with pytest.raises(ValidationFailure, match="not in features"):
        validate_course_pack(m5, PACK_DIR)

    # 变异 6：图片课指向不存在文件
    m6 = copy.deepcopy(base)
    img_les = next(l for l in m6["weeks"][0]["lessons"] if l["kind"] == "image")
    img_les["src"] = "media/does-not-exist.svg"
    with pytest.raises(ValidationFailure, match="missing asset"):
        validate_course_pack(m6, PACK_DIR)
