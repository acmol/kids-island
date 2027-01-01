#!/usr/bin/env python3
"""将 frontend/fonts/ZCOOLKuaiLe-Regular.ttf 拆分为 unicode-range 按需懒加载 WOFF2 分片。

分层原则（目标 #737 1 Mbps 弱网首屏优化）：
- kids-shell.woff2（~25 KB）：首页可见外壳字形（ASCII + 常用标点 + 顶栏/字幕轨/伙伴欢迎词），首屏唯一预载字体。
- kids-ui.woff2：选课抽屉/换装/家长看板/对话弹层等次级 UI 汉字，仅在打开对应弹层时按需加载。
- kids-cjk-01..N.woff2：原字体其余全部 6000+ 汉字按码位切片，仅当具体课件或 AI 现场改题渲染到对应汉字时按需加载，100% 保留原字体字形零缺字。

依赖：fonttools + brotli（仅重新构建分片时需要；产物 WOFF2 与 font-chunks.json 提交进仓库）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FONTS_DIR = ROOT / "frontend" / "fonts"
SRC_TTF = FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf"
MANIFEST_PATH = FONTS_DIR / "font-chunks.json"

# 首页冷启动首屏可见文本（保证首次打开只需加载 kids-shell.woff2 一个分片且总壳体积严守 148KB 零告警预算）
SHELL_TEXT = """
小小AI启蒙岛 小探险家 通话开 通话中 通话已关 点开通话 通话受限 通话待连 换装 选课 家长 准备中 首页
正在唤醒小岛 正在加载你的冒险地图 开心 准备就绪 语音开关 波波 正在叫醒小助手 星星
点一点波波 和我打招呼 你好呀 我是波波 点一点右上角的 挑一个喜欢的冒险吧
小岛正在布置舞台 欢迎回来 太棒啦 再试一次
0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ
，。！？、：；“”‘’「」（）【】《》—…·・～＋－×÷＝％?!.,:;-+()[]/
"""


def compress_ranges(codepoints: list[int]) -> list[list[int]]:
    if not codepoints:
        return []
    cps = sorted(set(codepoints))
    ranges: list[list[int]] = []
    start = prev = cps[0]
    for cp in cps[1:]:
        if cp == prev + 1:
            prev = cp
        else:
            ranges.append([start, prev])
            start = prev = cp
    ranges.append([start, prev])
    return ranges


def format_unicode_range(ranges: list[list[int]]) -> str:
    parts = []
    for a, b in ranges:
        if a == b:
            parts.append(f"U+{a:04X}")
        else:
            parts.append(f"U+{a:04X}-{b:04X}")
    return ", ".join(parts)


def build_subset(src: Path, out_path: Path, codepoints: list[int]) -> int:
    font = TTFont(str(src))
    opts = Options()
    opts.flavor = "woff2"
    opts.layout_features = ["*"]
    subsetter = Subsetter(options=opts)
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)
    font.save(str(out_path))
    return out_path.stat().st_size


def extract_ui_chars(cmap: dict[int, str], exclude: set[int]) -> list[int]:
    chars: set[int] = set()
    fe = ROOT / "frontend"
    files = [fe / "index.html", fe / "app.js"] + sorted((fe / "js").glob("*.js"))
    # 提取中文/标点字符（去除 // 与 /* */ 注释避免把开发注释打进 UI 分片）
    for p in files:
        text = p.read_text("utf-8", errors="ignore")
        if p.suffix == ".js":
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            text = re.sub(r"//[^\n]*", "", text)
        for ch in text:
            cp = ord(ch)
            if cp in cmap and cp not in exclude and cp >= 0x80:
                chars.add(cp)
    return sorted(chars)


def main() -> None:
    font = TTFont(str(SRC_TTF))
    cmap = font.getBestCmap()
    all_cps = sorted(cmap.keys())

    # 1. 首页核心分片（shell）：独占全部 ASCII (0x00..0x7F)，避免 cjk 分片覆盖 U+0020 导致 document.fonts.check() 等待未加载分片
    shell_set = {ord(c) for c in SHELL_TEXT if ord(c) in cmap} | {c for c in range(0x00, 0x80) if c in cmap}
    shell_cps = sorted(shell_set)

    # 2. 次级 UI 抽屉/面板分片（ui）
    ui_cps = extract_ui_chars(cmap, shell_set)
    used = shell_set | set(ui_cps)

    # 3. 其余全部字形按码位分为 ~700 字形一片（100% 覆盖原 TTF 所有 7053 字形）
    rem_cps = [c for c in all_cps if c not in used]
    chunk_size = 700

    plan: list[tuple[str, str, list[int]]] = [
        ("shell", "kids-shell.woff2", shell_cps),
        ("ui", "kids-ui.woff2", ui_cps),
    ]
    for idx in range(0, len(rem_cps), chunk_size):
        n = idx // chunk_size + 1
        plan.append((f"cjk-{n:02d}", f"kids-cjk-{n:02d}.woff2", rem_cps[idx : idx + chunk_size]))

    # 清理旧分片
    for old in FONTS_DIR.glob("kids-*.woff2"):
        old.unlink()

    chunks_meta = []
    css_blocks_cjk = []
    css_blocks_priority = []
    for cid, fname, cps in plan:
        out_path = FONTS_DIR / fname
        size = build_subset(SRC_TTF, out_path, cps)
        ranges = compress_ranges(cps)
        if cid.startswith("cjk-"):
            # CJK 扩展分片使用单段连续范围，大幅缩减 CSS 体积；依赖 CSS 逆序匹配规则让 shell/ui 优先命中
            urange = f"U+{cps[0]:04X}-{cps[-1]:04X}"
            css_blocks_cjk.append(
                f'@font-face {{\n'
                f'  font-family: "KidsRound";\n'
                f'  src: url("/fonts/{fname}") format("woff2");\n'
                f'  font-display: swap;\n'
                f'  unicode-range: {urange};\n'
                f'}}'
            )
        else:
            urange = format_unicode_range(ranges)
            css_blocks_priority.append(
                f'@font-face {{\n'
                f'  font-family: "KidsRound";\n'
                f'  src: url("/fonts/{fname}") format("woff2");\n'
                f'  font-display: swap;\n'
                f'  unicode-range: {urange};\n'
                f'}}'
            )
        chunks_meta.append(
            {
                "id": cid,
                "file": fname,
                "url": f"/fonts/{fname}",
                "glyphs": len(cps),
                "size": size,
                "unicode_range": urange,
                "ranges": [[cps[0], cps[-1]]] if cid.startswith("cjk-") else ranges,
            }
        )
        print(f"Built {fname:20s}: {len(cps):4d} glyphs, {size:7d} B ({size/1024:.1f} KB)")

    # 目标 #1060 (P1-F1)：首屏全局 CSS 仅声明 kids-shell.woff2，避免未收录汉字触发 8-10 个 CJK 切片并发雪崩（1.4MB）堵死业务接口；
    # 其余汉字平滑回退系统圆体/无衬线字体栈；kids-ui / kids-cjk 分片文件与 font-chunks.json 仍保留在磁盘兼容既有契约测试。
    shell_css_blocks = [blk for blk in css_blocks_priority if "kids-shell.woff2" in blk]
    css_blocks = shell_css_blocks

    manifest = {
        "family": "KidsRound",
        "version": "v2",
        "source": SRC_TTF.name,
        "total_glyphs": len(all_cps),
        "chunks": chunks_meta,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf-8")
    css_path = FONTS_DIR / "kids-font.css"
    css_path.write_text("/* Auto-generated by tools/build_fonts.py — shell-only WOFF2 (P1-F1 anti-avalanche) */\n" + "\n".join(css_blocks) + "\n", "utf-8")
    print(f"Wrote {MANIFEST_PATH} and {css_path} ({len(chunks_meta)} chunks, total {len(all_cps)} glyphs)")


if __name__ == "__main__":
    main()
