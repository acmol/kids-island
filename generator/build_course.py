"""教学大纲 → 标准课程包编译器（支持全量与按周增量重生成、严格校验、可选火山 TTS 预生成）。

用法示例：
  # 全量构建 4～5 岁 12 周课程包（默认离线零费用）
  python -m generator.build_course --curriculum curriculum/age-4-5.yaml --output-dir courses

  # 仅增量重生成第 3 周与第 5 周（保留其余周次）
  python -m generator.build_course --curriculum curriculum/age-4-5.yaml --output-dir courses --weeks 3,5

  # 开启火山引擎童趣 TTS 预生成（需环境变量 VOLC_TTS_APPID / VOLC_TTS_TOKEN）
  python -m generator.build_course --curriculum curriculum/age-4-5.yaml --output-dir courses --with-tts
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.courses import PACK_ID_RE  # noqa: E402
from generator.svg_factory import (  # noqa: E402
    build_hanzi_chart_svg,
    build_science_poster_svg,
    hanzi_evolution_svgs,
)
from generator.tts_volc import (  # noqa: E402
    TTSConfigError,
    TTSSynthesisError,
    VolcTTSClient,
    VolcTTSConfig,
)
from generator.validator import SCHEMAS_DIR, ValidationFailure, validate_course_pack  # noqa: E402

log = logging.getLogger("kids.generator")


def parse_week_selector(spec: str | None) -> set[int] | None:
    """解析 --weeks 参数，支持 '3'、'1,3,5'、'2-4' 混合写法。"""
    if not spec or not spec.strip():
        return None
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a.strip()), int(b.strip())
            if lo <= 0 or hi < lo:
                raise ValueError(f"invalid week range: {part!r}")
            out.update(range(lo, hi + 1))
        else:
            n = int(part)
            if n <= 0:
                raise ValueError(f"invalid week number: {part!r}")
            out.add(n)
    return out or None


def load_curriculum(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text("utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"curriculum YAML must be a mapping: {path}")
    pack_id = str(raw.get("pack_id") or "").strip()
    if not PACK_ID_RE.match(pack_id):
        raise ValueError(f"invalid pack_id {pack_id!r} in {path}")
    if not isinstance(raw.get("weeks"), list) or not raw["weeks"]:
        raise ValueError(f"curriculum {path} must define non-empty 'weeks'")
    return raw


def _index_hanzi_bank(curriculum: dict[str, Any]) -> dict[str, dict[str, Any]]:
    bank: dict[str, dict[str, Any]] = {}
    for entry in curriculum.get("hanzi_bank") or []:
        if not isinstance(entry, dict) or not entry.get("glyph"):
            continue
        bank[str(entry["glyph"])] = entry
    return bank


def _build_flash_card_lesson(
    week_num: int,
    stage: str,
    theme: str,
    unit: dict[str, Any],
    week_hanzi: list[str],
    hanzi_bank: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """根据本周汉字表与 hanzi_bank 编译标准 flash_card 课程（含象形 SVG 演变与听音辨认挑战）。"""
    chars = list(unit.get("hanzi") or week_hanzi)
    if not chars:
        raise ValueError(f"week {week_num} literacy unit has no hanzi")

    cards: list[dict[str, Any]] = []
    for idx, ch in enumerate(chars):
        meta = hanzi_bank.get(ch) or {}
        cid = str(meta.get("id") or f"w{week_num}_c{idx + 1}")[:20]
        pinyin = str(meta.get("pinyin") or "")[:16]
        meaning = str(meta.get("meaning") or ch)[:20]
        say = str(meta.get("say") or f"{ch}，{meaning}的{ch}")[:40]
        pic_svg, line_svg = hanzi_evolution_svgs(ch)
        evolution = [
            {"caption": "象形图画", "svg": pic_svg},
            {"caption": "古体线条", "svg": line_svg},
            {"caption": "今天的字", "glyph": ch},
        ]
        cards.append(
            {
                "id": cid,
                "glyph": ch,
                "say": say,
                "pinyin": pinyin,
                "meaning": meaning,
                "evolution": evolution,
            }
        )

    # 构造确定性听音辨认挑战（前 3 题单选 + 末题双选，若少于 3 字则全单选）
    questions: list[dict[str, Any]] = []
    card_ids = [c["id"] for c in cards]
    opt_count = min(3, len(card_ids))
    for i in range(min(4, len(cards))):
        target = cards[i]
        distractors = [cid for cid in card_ids if cid != target["id"]]
        picked_opts = [target["id"]] + distractors[: max(1, opt_count - 1)]
        questions.append(
            {
                "say": f"请找出：{target['say']}"[:60],
                "prompt": "仔细辨别声音，点出波波念的字",
                "answers": [target["id"]],
                "options": picked_opts,
            }
        )
    if len(cards) >= 4:
        a, b = cards[-2], cards[-1]
        picked_opts = [cards[0]["id"], a["id"], b["id"]]
        questions.append(
            {
                "say": f"请找出：{a['glyph']} 和 {b['glyph']}"[:60],
                "prompt": "仔细辨别声音，选出波波念的两个字",
                "answers": [a["id"], b["id"]],
                "options": picked_opts,
            }
        )

    glyph_preview = "、".join(chars[:6])
    title = str(unit.get("title") or f"象形识字：{glyph_preview}")[:40]
    subtitle = str(
        unit.get("subtitle") or f"第 {week_num} 周识字小课堂！一起看图认识 {glyph_preview}，再听音找一找吧！"
    )
    args: dict[str, Any] = {
        "title": str(unit.get("stage_title") or f"象形字：{glyph_preview}")[:30],
        "theme": str(unit.get("theme") or theme),
        "phase": str(unit.get("phase") or "both"),
        "seed": int(unit.get("seed") or (week_num * 17 + len(chars))),
        "cards": cards,
        "quiz": {"options": max(2, opt_count), "questions": questions},
    }
    res: dict[str, Any] = {
        "id": str(unit.get("id") or f"w{week_num:02d}-literacy-flash"),
        "title": title,
        "domain": "literacy",
        "kind": "template",
        "template": "flash_card",
        "args": args,
        "hanzi": chars,
        "subtitle": subtitle,
        "stage": stage,
    }
    if unit.get("meta"):
        res["meta"] = copy.deepcopy(unit["meta"])
    return res


HANZI_SPELL_CUES: dict[str, str] = {
    "日": "照亮黑夜变白天",
    "月": "挂起弯弯夜明灯",
    "山": "升起青青高矮峰",
    "水": "浇醒口渴小花苗",
    "火": "煮热冰凉汤锅啦",
    "木": "搭座稳桥过大河",
    "石": "铺出稳稳鹅卵路",
    "土": "培好肥沃小花园",
    "田": "种满金黄香稻穗",
    "人": "叫来热心小伙伴",
    "口": "张嘴唱响欢快歌",
    "目": "睁亮双眼看远方",
    "耳": "竖起双翼听歌声",
    "手": "伸掌接住彩色球",
    "足": "迈步跑向终点线",
    "大": "吹出超级巨泡泡",
    "小": "变出迷你袖珍伞",
    "多": "装满整筐甜甜果",
    "少": "留下一颗珍贵星",
    "上": "搭起云梯往天爬",
    "下": "顺着滑梯滑草坪",
    "天": "展开湛蓝广阔空",
    "地": "铺开绿油油草原",
    "云": "飘来软绵绵棉花",
    "鸟": "唤醒枝头百灵唱",
    "鱼": "放进池塘摆尾游",
    "虫": "藏进草丛爬呀爬",
    "马": "奔腾草原哒哒跑",
    "牛": "哞哞耕地力气足",
    "羊": "咩咩吃草白毛卷",
    "花": "绽放五瓣香缤纷",
    "草": "钻出嫩绿春芽儿",
    "果": "挂满枝头甜滋滋",
    "雨": "洒下清凉滴答滴",
    "风": "吹转彩色小风车",
    "雪": "飘落晶莹白绒片",
    "星": "点亮夜空眨呀眨",
    "门": "推开木扇进屋来",
    "车": "发动轮子嘟嘟跑",
    "船": "扬起白帆渡碧波",
    "家": "点亮温馨暖灯屋",
    "爸": "高大肩膀扛起我",
    "妈": "温柔拥抱哄我睡",
    "爱": "送上暖暖红心意",
    "吃": "品尝香喷喷美餐",
    "喝": "咕咚补充清凉饮",
    "走": "稳稳迈开轻快步",
    "飞": "展开翅膀冲云霄",
    "开": "拧动钥匙启宝箱",
    "关": "轻轻合拢防风窗",
    "红": "涂出鲜艳熟番茄",
    "黄": "涂出灿烂向日葵",
    "蓝": "涂出清澈晴朗海",
    "绿": "涂出翠嫩新树叶",
    "高": "搭起直冲云端塔",
    "矮": "变出贴地小板凳",
    "长": "拉出蜿蜒绵延绳",
    "短": "剪出迷你小小尺",
    "快": "加速冲刺像闪电",
    "慢": "悠闲爬行像蜗牛",
    "笑": "弯起嘴角乐哈哈",
    "哭": "滴落伤心小泪珠",
    "看": "搭手遮眉望远处",
    "听": "凑近海螺辨涛声",
}


def _spell_cue_for(ch: str, meaning: str) -> str:
    cue = HANZI_SPELL_CUES.get(ch)
    if cue and ch not in cue:
        return cue
    clean_meaning = meaning.replace(ch, "").strip()
    if clean_meaning:
        return f"召唤魔法{clean_meaning}"[:16]
    return f"点亮第{ord(ch) % 9 + 1}号魔法阵"


def _build_hanzi_magic_lesson(
    week_num: int,
    stage: str,
    theme: str,
    week_hanzi: list[str],
    hanzi_bank: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """为每周 4～5 岁核心汉字编译全新绘本级 hanzi_magic 互动课（活画魔法剧场主力 + 手电筒寻字/造字积木融合）。"""
    chars = list(week_hanzi)
    # 第 5 周（动物）与第 6 周（植物天气）采用魔法手电筒全景寻字；其余周次主力为活画魔法剧场
    mode = "flashlight" if week_num in (5, 6) else "theater"
    world_map = {
        1: "valley",
        2: "animal_meadow",
        3: "action_park",
        4: "starry_garden",
        7: "home_room",
        8: "home_room",
        9: "color_studio",
        10: "action_park",
        11: "action_park",
    }
    fl_spots = [
        {"x": 22, "y": 28},
        {"x": 76, "y": 24},
        {"x": 26, "y": 68},
        {"x": 52, "y": 54},
        {"x": 76, "y": 72},
        {"x": 42, "y": 30},
    ]
    cards: list[dict[str, Any]] = []
    for idx, ch in enumerate(chars):
        meta = hanzi_bank.get(ch) or {}
        cid = str(meta.get("id") or f"w{week_num}_m{idx + 1}")[:20]
        pinyin = str(meta.get("pinyin") or "")[:16]
        meaning = str(meta.get("meaning") or ch)[:20]
        say = str(meta.get("say") or f"{ch}，{meaning}的{ch}")[:40]
        pic_svg, line_svg = hanzi_evolution_svgs(ch)
        cue = _spell_cue_for(ch, meaning)
        card: dict[str, Any] = {
            "id": cid,
            "glyph": ch,
            "pinyin": pinyin,
            "meaning": meaning,
            "learn_say": f"{ch}！{say}"[:70],
            "blind_say": f"竖起小耳朵听好啦：{say}"[:70],
            "post_say": f"答对啦！这就是{ch}！"[:60],
            "pic_svg": pic_svg,
            "oracle_svg": line_svg,
            "spell_cue": cue,
            "spell_done": f"太棒啦！魔法生效，变出了{meaning}！"[:56],
            "spell_gentle": f"这个框想{cue}哦，看看图画轮廓再换一个字试试！"[:56],
        }
        if mode == "flashlight":
            sp = fl_spots[idx % len(fl_spots)]
            card["spot"] = {"x": sp["x"], "y": sp["y"], "label": "神秘宝贝"}
        cards.append(card)

    mode_label = "魔法手电筒寻字" if mode == "flashlight" else "活画魔法剧场"
    title = f"{mode_label} · 第{week_num}周"[:40]
    subtitle = (
        f"第 {week_num} 周魔法识字大冒险！先玩转图画魔法，再来听声音找字吧！"
    )
    args: dict[str, Any] = {
        "title": title,
        "theme": "night" if (mode == "flashlight" and week_num == 6) else theme,
        "mode": mode,
        "seed": week_num * 31 + len(chars),
        "cards": cards,
        "quiz": {"rounds": min(4, len(cards)), "options": min(4, len(cards))},
    }
    if mode == "theater":
        args["world_scene"] = world_map.get(week_num, "valley")
    else:
        args["flashlight_scene"] = "sunny_farm" if week_num == 5 else "night_forest"
    kp_by_week = {
        1: ["literacy.pictograph_nature", "language.listening_instruction", "literacy.grade1_up_300"],
        2: ["literacy.pictograph_nature", "literacy.pictograph_body_size", "language.listening_instruction"],
        3: ["literacy.pictograph_body_size", "language.listening_instruction"],
        4: ["literacy.pictograph_nature", "literacy.pictograph_body_size", "language.listening_instruction"],
        5: ["literacy.pictograph_animals_plants", "language.listening_instruction"],
        6: ["literacy.pictograph_animals_plants", "literacy.pictograph_nature", "language.listening_instruction"],
        7: ["literacy.life_family_chars", "literacy.pictograph_nature", "language.listening_instruction"],
        8: ["literacy.life_family_chars", "language.listening_instruction"],
        9: ["literacy.color_adj_chars", "language.listening_instruction"],
        10: ["literacy.color_adj_chars", "language.listening_instruction"],
        11: ["literacy.emotion_sense_chars", "literacy.stroke_order_radicals", "language.listening_instruction"],
        12: ["literacy.hanzi_64_review", "language.listening_instruction"],
    }
    stage_diff = stage if stage in ("L1", "L2", "L3") else "L1"
    kps = kp_by_week.get(week_num, ["literacy.hanzi_64_review", "language.listening_instruction"])
    return {
        "id": f"w{week_num:02d}-literacy-magic",
        "title": title,
        "domain": "literacy",
        "kind": "template",
        "template": "hanzi_magic",
        "args": args,
        "hanzi": chars,
        "subtitle": subtitle,
        "stage": stage,
        "meta": {
            "category": "literacy",
            "secondary_categories": ["language"],
            "knowledge_points": kps,
            "difficulty": stage_diff,
            "age_range": "4-5",
            "stage_codes": ["preschool_4_5", "grade1_up"],
            "tags": ["绘本识字", mode_label, f"第{week_num}周"],
            "learning_goals": [f"通过{mode_label}掌握本周新字并通过零泄题语音辨字巩固"],
            "play_mode": mode,
        },
    }


def _copy_video_if_declared(unit: dict[str, Any], pack_dir: Path, curriculum_dir: Path) -> str:
    """处理示例短视频素材：支持从仓库内已有 CC0 素材拷贝到课程包，保证零外链可离线播放。"""
    src_rel = str(unit.get("src") or "media/flower.mp4")
    source_file = unit.get("copy_from")
    if source_file:
        src_path = (ROOT / source_file).resolve()
        if not src_path.is_file():
            src_path = (curriculum_dir / source_file).resolve()
        if src_path.is_file():
            dst = (pack_dir / src_rel).resolve()
            if pack_dir.resolve() not in dst.parents:
                raise ValueError(f"illegal video output path: {src_rel!r}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst != src_path and (not dst.is_file() or dst.stat().st_size != src_path.stat().st_size):
                shutil.copy2(src_path, dst)
            # 若存在配套的 .webm 双格式源也一并拷贝，保证跨浏览器离线可播
            if src_path.suffix.lower() == ".mp4":
                webm_src = src_path.with_suffix(".webm")
                webm_dst = dst.with_suffix(".webm")
                if webm_src.is_file() and webm_dst != webm_src and (
                    not webm_dst.is_file() or webm_dst.stat().st_size != webm_src.stat().st_size
                ):
                    shutil.copy2(webm_src, webm_dst)
    return src_rel


def compile_week(
    week_cfg: dict[str, Any],
    hanzi_bank: dict[str, dict[str, Any]],
    pack_dir: Path,
    curriculum_dir: Path,
    default_rhythm: list[dict[str, Any]],
) -> dict[str, Any]:
    """将单周大纲编译为标准 Week 对象，并写出该周的 SVG 图片与媒体素材。"""
    week_num = int(week_cfg["week"])
    stage = str(week_cfg.get("stage") or "L1")
    theme = str(week_cfg.get("theme") or "meadow")
    week_title = str(week_cfg.get("title") or f"第 {week_num} 周")
    week_hanzi = [str(ch) for ch in (week_cfg.get("hanzi") or [])]

    media_dir = pack_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    lessons: list[dict[str, Any]] = []
    for unit in week_cfg.get("units") or []:
        u = copy.deepcopy(unit)
        kind = str(u.get("kind") or "template")
        domain = str(u["domain"])
        lid = str(u["id"])

        if kind == "flash_card_auto":
            lessons.append(_build_flash_card_lesson(week_num, stage, theme, u, week_hanzi, hanzi_bank))
            # 同步产出本周绘本级多玩法 hanzi_magic 主力识字关（活画魔法剧场 / 魔法手电筒寻字）
            if week_hanzi:
                lessons.append(_build_hanzi_magic_lesson(week_num, stage, theme, week_hanzi, hanzi_bank))
            continue

        if kind == "template":
            tpl = str(u["template"])
            args = copy.deepcopy(u["args"])
            args.setdefault("theme", theme)
            les: dict[str, Any] = {
                "id": lid,
                "title": str(u["title"]),
                "domain": domain,
                "kind": "template",
                "template": tpl,
                "args": args,
                "subtitle": str(u.get("subtitle") or f"一起来玩「{u['title']}」吧！"),
                "stage": stage,
            }
            if u.get("hanzi"):
                les["hanzi"] = [str(c) for c in u["hanzi"]]
            if u.get("meta"):
                les["meta"] = copy.deepcopy(u["meta"])
            lessons.append(les)
            continue

        if kind == "science_svg":
            slug = str(u.get("slug") or lid)
            rel_src = f"media/{slug}.svg"
            svg = build_science_poster_svg(
                title=str(u["title"]),
                subtitle=str(u.get("caption") or u.get("subtitle") or u["title"]),
                scene_kind=str(u.get("scene_kind") or "rainbow"),
                highlights=[str(x) for x in (u.get("highlights") or [])],
                week=week_num,
                stage=stage,
            )
            (pack_dir / rel_src).write_text(svg, "utf-8")
            les_svg: dict[str, Any] = {
                "id": lid,
                "title": str(u["title"]),
                "domain": domain,
                "kind": "image",
                "src": rel_src,
                "caption": str(u.get("caption") or u["title"]),
                "subtitle": str(u.get("subtitle") or u.get("caption") or u["title"]),
                "stage": stage,
            }
            if u.get("meta"):
                les_svg["meta"] = copy.deepcopy(u["meta"])
            lessons.append(les_svg)
            continue

        if kind == "hanzi_chart_svg":
            slug = str(u.get("slug") or lid)
            rel_src = f"media/{slug}.svg"
            chars = [str(c) for c in (u.get("hanzi") or week_hanzi)]
            items = [
                {
                    "glyph": ch,
                    "pinyin": str((hanzi_bank.get(ch) or {}).get("pinyin") or ""),
                    "meaning": str((hanzi_bank.get(ch) or {}).get("meaning") or ch),
                }
                for ch in chars
            ]
            svg = build_hanzi_chart_svg(week_num, stage, items)
            (pack_dir / rel_src).write_text(svg, "utf-8")
            les_hz: dict[str, Any] = {
                "id": lid,
                "title": str(u["title"]),
                "domain": domain,
                "kind": "image",
                "src": rel_src,
                "caption": str(u.get("caption") or f"第 {week_num} 周象形汉字：{'、'.join(chars)}"),
                "subtitle": str(u.get("subtitle") or f"来看看本周新学的字：{'、'.join(chars)}！"),
                "hanzi": chars,
                "stage": stage,
            }
            if u.get("meta"):
                les_hz["meta"] = copy.deepcopy(u["meta"])
            lessons.append(les_hz)
            continue

        if kind == "video":
            rel_src = _copy_video_if_declared(u, pack_dir, curriculum_dir)
            les_v: dict[str, Any] = {
                "id": lid,
                "title": str(u["title"]),
                "domain": domain,
                "kind": "video",
                "src": rel_src,
                "subtitle": str(u.get("subtitle") or f"看一看科普短片：{u['title']}"),
                "placeholder": bool(u.get("placeholder", False)),
                "stage": stage,
            }
            if u.get("credit"):
                les_v["credit"] = str(u["credit"])
            if u.get("meta"):
                les_v["meta"] = copy.deepcopy(u["meta"])
            lessons.append(les_v)
            continue

        if kind in ("image", "html", "companion"):
            les_raw = {k: v for k, v in u.items() if k not in ("slug", "copy_from")}
            les_raw.setdefault("stage", stage)
            lessons.append(les_raw)
            continue

        raise ValueError(f"week {week_num} unit {lid}: unsupported unit kind {kind!r}")

    parent_tips = week_cfg.get("parent_tips") or [
        {"day": r.get("day", ""), "activity": r.get("theme", ""), "tip": r.get("parent_tip", "")}
        for r in default_rhythm
    ]
    return {
        "week": week_num,
        "stage": stage,
        "title": week_title,
        "theme": theme,
        "summary": str(week_cfg.get("summary") or ""),
        "focus": week_cfg.get("focus") or {},
        "hanzi": week_hanzi,
        "parent_tips": parent_tips,
        "lessons": lessons,
    }


def _apply_tts(
    pack_data: dict[str, Any],
    hanzi_bank: dict[str, dict[str, Any]],
    pack_dir: Path,
    selected_weeks: set[int] | None,
    tts_fallback: str,
    tts_client: VolcTTSClient | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """为选中周次的课程旁白与汉字表预生成童趣语音，写入 courses/<pack_id>/audio/。"""
    client = tts_client
    if client is None:
        cfg = VolcTTSConfig.from_env(env)
        if cfg is None:
            msg = "未检测到 VOLC_TTS_APPID / VOLC_TTS_TOKEN 环境变量"
            if tts_fallback == "error":
                raise TTSConfigError(f"{msg}，请配置环境变量后再启用 --with-tts")
            log.warning("%s，按 --tts-fallback=skip 跳过在线 TTS，保持离线可运行", msg)
            return {"status": "skipped_no_credentials", "synthesized": 0, "cached": 0, "failed": 0}
        client = VolcTTSClient(cfg, pack_dir / "audio")

    hanzi_audio = dict(pack_data.get("hanzi_audio") or {})
    for w in pack_data.get("weeks", []):
        if selected_weeks is not None and int(w["week"]) not in selected_weeks:
            continue
        for les in w.get("lessons", []):
            subtitle = str(les.get("subtitle") or "").strip()
            if subtitle:
                try:
                    les["audio_url"] = client.synthesize_to_relpath(f"les-{les['id']}", subtitle)
                except TTSSynthesisError:
                    if tts_fallback == "error":
                        raise
            for ch in les.get("hanzi") or []:
                if ch in hanzi_audio:
                    continue
                meta = hanzi_bank.get(ch) or {}
                cid = str(meta.get("id") or f"u{ord(ch):x}")
                say = str(meta.get("say") or ch)
                try:
                    hanzi_audio[ch] = client.synthesize_to_relpath(f"hanzi-{cid}", say)
                except TTSSynthesisError:
                    if tts_fallback == "error":
                        raise
    if hanzi_audio:
        pack_data["hanzi_audio"] = hanzi_audio
    client.save_manifest()
    return {"status": "ok", **client.stats}


def build_course_pack(
    curriculum_path: Path,
    output_dir: Path,
    *,
    weeks: set[int] | None = None,
    with_tts: bool = False,
    tts_fallback: str = "skip",
    tts_client: VolcTTSClient | None = None,
    validate_only: bool = False,
    schemas_dir: Path = SCHEMAS_DIR,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """编译大纲 YAML → 标准课程包并执行全量严格校验。"""
    curriculum_path = curriculum_path.resolve()
    curriculum = load_curriculum(curriculum_path)
    pack_id = str(curriculum["pack_id"]).strip()
    pack_dir = (output_dir / pack_id).resolve()
    if output_dir.resolve() not in pack_dir.parents:
        raise ValueError(f"pack output escapes output_dir: {pack_id!r}")

    pack_file = pack_dir / "course-pack.json"
    if validate_only:
        if not pack_file.is_file():
            raise FileNotFoundError(f"course-pack.json not found: {pack_file}")
        existing = json.loads(pack_file.read_text("utf-8"))
        expected_hanzi = [str(e["glyph"]) for e in (curriculum.get("hanzi_bank") or []) if e.get("glyph")]
        summary = validate_course_pack(existing, pack_dir, schemas_dir=schemas_dir, expected_hanzi=expected_hanzi)
        return {"mode": "validate_only", "pack_file": str(pack_file), **summary}

    pack_dir.mkdir(parents=True, exist_ok=True)
    hanzi_bank = _index_hanzi_bank(curriculum)
    default_rhythm = list(curriculum.get("weekly_rhythm") or [])

    existing_weeks_by_no: dict[int, dict[str, Any]] = {}
    existing_hanzi_audio: dict[str, str] = {}
    if weeks is not None and pack_file.is_file():
        old_pack = json.loads(pack_file.read_text("utf-8"))
        for ow in old_pack.get("weeks", []):
            existing_weeks_by_no[int(ow["week"])] = ow
        existing_hanzi_audio = dict(old_pack.get("hanzi_audio") or {})

    compiled_weeks: list[dict[str, Any]] = []
    available_week_nos = {int(w["week"]) for w in curriculum["weeks"]}
    if weeks is not None:
        unknown = sorted(weeks - available_week_nos)
        if unknown:
            raise ValueError(f"requested weeks not in curriculum: {unknown}")

    for wcfg in sorted(curriculum["weeks"], key=lambda x: int(x["week"])):
        wno = int(wcfg["week"])
        if weeks is not None and wno not in weeks and wno in existing_weeks_by_no:
            compiled_weeks.append(existing_weeks_by_no[wno])
        else:
            compiled_weeks.append(
                compile_week(wcfg, hanzi_bank, pack_dir, curriculum_path.parent, default_rhythm)
            )

    pack_data: dict[str, Any] = {
        "pack_id": pack_id,
        "title": str(curriculum.get("title") or pack_id),
        "description": str(curriculum.get("description") or ""),
        "age_range": str(curriculum.get("age_range") or ""),
        "generated_from": curriculum_path.name,
        "domains": [
            {"id": str(d["id"]), "name": str(d["name"]), **({"weight": d["weight"]} if "weight" in d else {})}
            for d in (curriculum.get("domains") or [])
        ],
        "stages": list(curriculum.get("stages") or []),
        "weekly_rhythm": default_rhythm,
        "video_manifest": list(curriculum.get("video_manifest") or []),
        "outfits": [
            {"id": str(o["id"]), "name": str(o["name"]), "stars_required": int(o["stars_required"])}
            for o in (curriculum.get("outfits") or [])
        ],
        "weeks": compiled_weeks,
    }
    if existing_hanzi_audio:
        pack_data["hanzi_audio"] = existing_hanzi_audio

    tts_summary: dict[str, Any] = {"status": "disabled", "synthesized": 0, "cached": 0, "failed": 0}
    if with_tts:
        tts_summary = _apply_tts(
            pack_data,
            hanzi_bank,
            pack_dir,
            selected_weeks=weeks,
            tts_fallback=tts_fallback,
            tts_client=tts_client,
            env=env,
        )

    expected_hanzi = None
    if curriculum.get("require_full_hanzi_bank") and (weeks is None or len(compiled_weeks) == len(curriculum["weeks"])):
        expected_hanzi = [str(e["glyph"]) for e in (curriculum.get("hanzi_bank") or []) if e.get("glyph")]

    val_summary = validate_course_pack(
        pack_data,
        pack_dir,
        schemas_dir=schemas_dir,
        expected_hanzi=expected_hanzi,
        check_assets=True,
    )

    tmp_file = pack_dir / "course-pack.json.tmp"
    tmp_file.write_text(json.dumps(pack_data, ensure_ascii=False, indent=2) + "\n", "utf-8")
    os.replace(tmp_file, pack_file)

    return {
        "mode": "incremental" if weeks is not None else "full",
        "rebuilt_weeks": sorted(weeks) if weeks is not None else sorted(available_week_nos),
        "pack_file": str(pack_file),
        "tts": tts_summary,
        **val_summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小小AI启蒙岛 · 教学大纲驱动课程包编译器")
    parser.add_argument("--curriculum", required=True, help="教学大纲 YAML 路径，例如 curriculum/age-4-5.yaml")
    parser.add_argument("--output-dir", default=str(ROOT / "courses"), help="课程包输出根目录（默认 courses）")
    parser.add_argument("--weeks", default=None, help="仅重生成指定周次（增量模式），如 '3' 或 '1,5-7'")
    parser.add_argument("--with-tts", action="store_true", help="启用火山引擎 TTS 预生成（需环境变量凭证）")
    parser.add_argument(
        "--tts-fallback",
        choices=("skip", "error"),
        default="skip",
        help="无凭证或单条合成失败时的行为：skip（默认安全跳过）或 error（立即报错）",
    )
    parser.add_argument("--validate-only", action="store_true", help="仅校验已存在的课程包，不写入")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
    try:
        selected = parse_week_selector(args.weeks)
        result = build_course_pack(
            Path(args.curriculum),
            Path(args.output_dir),
            weeks=selected,
            with_tts=args.with_tts,
            tts_fallback=args.tts_fallback,
            validate_only=args.validate_only,
        )
    except (ValueError, FileNotFoundError, ValidationFailure, TTSConfigError, TTSSynthesisError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
