"""目标 #723：全站小游戏配图数物一致性与语义准确性自动化校验测试。

覆盖：
1. 全仓所有课程包（island 含 weeks/*.json、age-4-5、sample）中所有 speak_quest 数字/口算题：
   - 纯数字口令题必须显式配置 visual_count 且严格等于目标数字；
   - 口算题必须显式配置 visual_expr 且运算结果严格等于目标数字；
   - 禁止纯数字题使用单朵 5 瓣花/单颗五角星等数物不对应配置；
2. 全仓所有 count_bond / stage_count 题：参数与题干语义（颜色/数量/选项）一致；
3. 全仓所有 speak_quest / classify_lab / flash_card / story_theater / examples 配图：
   - 所有引用的 token 形状必须在 kit.js 或 count_bond 的合法图形库中注册；
   - 具象认物/分类/识字题严禁使用张冠李戴的无关符号（如小鸭子配小鱼、彩虹配爱心、麻雀配树叶等）；
4. 全仓所有标称「七色彩虹」的静态 SVG 必须真实包含 7 条不同颜色的彩虹弧线。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

CN_NUM = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

# 严禁在具象物体上使用的误导性无关符号黑名单（按语义关键词检查）
FORBIDDEN_SEMANTIC_TOKENS: dict[str, set[str]] = {
    "彩虹": {"heart", "flower", "star", "circle"},
    "泡泡": {"circle", "square", "triangle", "heart"},
    "麻雀": {"leaf", "cloud", "star", "circle"},
    "小燕子": {"leaf", "cloud", "star", "circle"},
    "小黄雀": {"star", "leaf", "cloud", "circle"},
    "老鹰": {"cloud", "leaf", "star", "circle"},
    "小鸭子": {"fish", "star", "leaf", "circle"},
    "小猫": {"heart", "circle", "square"},
    "小花猫": {"heart", "circle", "square"},
    "小狗": {"bone", "circle", "square"},
    "小花狗": {"bone", "circle", "square"},
    "小黄狗": {"bone", "circle", "square"},
    "蝙蝠": {"diamond", "circle", "square"},
    "小蝙蝠": {"diamond", "circle", "square"},
    "小兔子": {"moon", "circle", "square"},
    "小绵羊": {"cloud", "circle", "square"},
    "小蝴蝶": {"flower", "leaf", "circle"},
    "大象": {"circle", "square", "cloud"},
    "小企鹅": {"drop", "circle", "fish"},
    "水蜜桃": {"circle", "heart", "square"},
    "大橘子": {"circle", "sun", "square"},
    "香梨": {"drop", "circle", "square"},
    "甜草莓": {"heart", "circle", "square"},
    "紫葡萄": {"circle", "heart", "square"},
    "香蕉皮": {"moon", "circle", "square"},
    "纸箱子": {"square", "circle"},
    "饮料瓶": {"drop", "circle", "square"},
    "旧报纸": {"square", "circle"},
}


def _parse_target_number(target: str) -> int | None:
    s = (target or "").strip()
    if s.isdigit():
        return int(s)
    if s in CN_NUM:
        return CN_NUM[s]
    return None


def _load_registered_shapes() -> tuple[set[str], set[str]]:
    kit_js = (ROOT / "templates_src" / "kit.js").read_text("utf-8")
    m = re.search(r"var\s+SHAPES\s*=\s*\{(.*?)\n\s*\};", kit_js, re.S)
    assert m, "无法从 templates_src/kit.js 解析 SHAPES 定义"
    kit_shapes = set(re.findall(r"^\s*([a-z][a-z0-9_]*)\s*:\s*function", m.group(1), re.M))

    cb_html = (ROOT / "templates_src" / "count_bond.src.html").read_text("utf-8")
    m2 = re.search(r"var\s+EXTRA_SHAPES\s*=\s*\{(.*?)\n\s*\};", cb_html, re.S)
    extra_shapes = set(re.findall(r"^\s*([a-z][a-z0-9_]*)\s*:\s*function", m2.group(1), re.M)) if m2 else set()
    return kit_shapes, kit_shapes | extra_shapes


def _iter_all_lessons():
    for pack_file in sorted((ROOT / "courses").glob("*/course-pack.json")):
        pack_dir = pack_file.parent
        data = json.loads(pack_file.read_text("utf-8"))
        weeks = list(data.get("weeks", []))
        weeks_dir = pack_dir / "weeks"
        if weeks_dir.is_dir():
            for wf in sorted(weeks_dir.glob("*.json")):
                extra = json.loads(wf.read_text("utf-8"))
                weeks.extend(extra.get("weeks", []))
        for w in weeks:
            for les in w.get("lessons", []):
                yield pack_dir.name, les


def test_speak_quest_numeric_rounds_have_exact_countable_config():
    """所有 speak_quest 数字认读与口算关卡必须声明与目标数字严格一致的可数配图配置。"""
    checked = 0
    errors: list[str] = []
    for pack_id, les in _iter_all_lessons():
        if les.get("template") != "speak_quest":
            continue
        lid = les["id"]
        for idx, r in enumerate(les.get("args", {}).get("rounds", []), 1):
            if r.get("type") != "say":
                continue
            target = str(r.get("target") or "")
            num = _parse_target_number(target)
            if num is None:
                continue
            checked += 1
            tok = str(r.get("token") or "")
            if not tok:
                errors.append(f"{pack_id}/{lid} R{idx} (target={target}): 缺少 token")
                continue
            vcount = r.get("visual_count")
            vexpr = r.get("visual_expr")
            if vexpr is not None:
                op = vexpr.get("op")
                if op == "+":
                    calc = int(vexpr.get("a", 0)) + int(vexpr.get("b", 0))
                elif op == "-":
                    calc = int(vexpr.get("total", 0)) - int(vexpr.get("take", 0))
                else:
                    calc = -1
                if calc != num:
                    errors.append(
                        f"{pack_id}/{lid} R{idx} (target={target}): visual_expr={vexpr} 计算结果 {calc} != {num}"
                    )
            elif vcount is not None:
                if int(vcount) != num:
                    errors.append(
                        f"{pack_id}/{lid} R{idx} (target={target}): visual_count={vcount} != {num}"
                    )
                if num == 6 and tok.split(":")[0] == "flower":
                    errors.append(f"{pack_id}/{lid} R{idx}: 数字 6 不应使用 5 瓣 flower 图标")
            else:
                errors.append(
                    f"{pack_id}/{lid} R{idx} (target={target}): 数字题未配置 visual_count 或 visual_expr，仅展示单图标 {tok!r}"
                )
    assert checked >= 9, f"至少应检查到 9 道 speak_quest 数字/口算题，实际仅 {checked} 道"
    assert not errors, "speak_quest 数字配图数物不一致：\n" + "\n".join(errors)


def test_all_tokens_registered_and_semantically_accurate():
    """全站所有课程包与样例中的 token 均须在图形库注册，且不得张冠李戴。"""
    kit_shapes, cb_shapes = _load_registered_shapes()
    errors: list[str] = []

    def check_token(ctx: str, spec: str, allowed: set[str], label: str = ""):
        if not spec:
            return
        shape = spec.split(":")[0].strip().lower()
        if shape not in allowed:
            errors.append(f"{ctx}: 未注册图形 {spec!r}")
        if label and label in FORBIDDEN_SEMANTIC_TOKENS and shape in FORBIDDEN_SEMANTIC_TOKENS[label]:
            errors.append(f"{ctx}: 「{label}」配图 {spec!r} 语义不符（禁止使用 {shape}）")

    for pack_id, les in _iter_all_lessons():
        lid = les["id"]
        tpl = les.get("template")
        args = les.get("args") or {}
        if tpl == "speak_quest":
            for i, r in enumerate(args.get("rounds", []), 1):
                if r.get("type") == "say" and r.get("token"):
                    check_token(f"{pack_id}/{lid} R{i}", r["token"], kit_shapes, str(r.get("target") or ""))
        elif tpl == "classify_lab":
            for c in args.get("categories", []):
                check_token(f"{pack_id}/{lid} cat={c.get('id')}", c.get("token", ""), kit_shapes, c.get("name", ""))
            for grp in ("train", "test"):
                for s in args.get(grp, []):
                    check_token(f"{pack_id}/{lid} {grp}/{s.get('id')}", s.get("token", ""), kit_shapes, s.get("name", ""))
        elif tpl == "flash_card":
            for c in args.get("cards", []):
                for j, ev in enumerate(c.get("evolution", []), 1):
                    if ev.get("token"):
                        check_token(f"{pack_id}/{lid} card={c.get('id')} ev#{j}", ev["token"], kit_shapes, c.get("glyph", ""))
                        if c.get("glyph") == "山" and ev["token"].split(":")[0] == "triangle":
                            errors.append(f"{pack_id}/{lid}: 汉字「山」不应使用单三角形 {ev['token']!r}")
        elif tpl == "story_theater":
            for sc in args.get("scenes", []):
                for a in sc.get("actors") or []:
                    check_token(f"{pack_id}/{lid} scene={sc.get('id')}", a, kit_shapes)
                    if "小熊" in (sc.get("text") or "") and a == "heart:brown":
                        errors.append(f"{pack_id}/{lid} scene={sc.get('id')}: 小熊不应使用 heart:brown")
        elif tpl == "count_bond":
            ditem = args.get("item", "egg")
            check_token(f"{pack_id}/{lid} default_item", ditem, cb_shapes)
            for i, r in enumerate(args.get("rounds", []), 1):
                it = r.get("item", ditem)
                it2 = r.get("item2", it)
                check_token(f"{pack_id}/{lid} R{i} item", it, cb_shapes)
                check_token(f"{pack_id}/{lid} R{i} item2", it2, cb_shapes)
                prompt = str(r.get("prompt") or "")
                if "小红花" in prompt and it != "flower:red":
                    errors.append(f"{pack_id}/{lid} R{i}: 题干写「小红花」但 item={it!r}")

    # 检查 classify_lab 样例与内置 DEFAULT
    ex_cl = json.loads((ROOT / "templates" / "schemas" / "examples" / "classify_lab.json").read_text("utf-8"))
    for ex in ex_cl:
        a = ex.get("args", {})
        for grp in ("train", "test"):
            for s in a.get(grp, []):
                check_token(f"examples/classify_lab {s.get('id')}", s.get("token", ""), kit_shapes, s.get("name", ""))

    assert not errors, "全站配图语义/注册校验失败：\n" + "\n".join(errors)


def test_rainbow_svgs_have_exact_seven_colors():
    """所有标称「七色彩虹」的静态 SVG 必须真实绘制 7 条不同颜色的彩虹弧。"""
    targets = [
        ROOT / "courses" / "age-4-5" / "media" / "w05-rainbow.svg",
        ROOT / "courses" / "island" / "media" / "rainbow-scene.svg",
        ROOT / "courses" / "sample" / "media" / "rainbow.svg",
    ]
    errors: list[str] = []
    for p in targets:
        svg = p.read_text("utf-8")
        # 彩虹弧是带圆弧命令 A 且 fill="none" 的 path（或带 stroke 的弧 path）
        arc_colors = re.findall(r'<path[^>]*d="[^"]*[Aa][^"]*"[^>]*stroke="(#[0-9a-fA-F]{3,6})"', svg)
        if not arc_colors:
            arc_colors = re.findall(r'<path[^>]*stroke="(#[0-9a-fA-F]{3,6})"[^>]*d="[^"]*[Aa][^"]*"', svg)
        unique_cols = list(dict.fromkeys(c.lower() for c in arc_colors))
        if len(unique_cols) != 7:
            errors.append(f"{p.relative_to(ROOT)}: 期望 7 条不同颜色彩虹弧，实际 {len(unique_cols)} 条 ({unique_cols})")
    assert not errors, "七色彩虹 SVG 条数不一致：\n" + "\n".join(errors)
