"""统计图、概率转盘与组合博弈工坊（data_chart_lab）确定性数学验算器（#854 / #790 G-P2-04）。

覆盖全部 4 种小学 2 / 4–5 年级统计与概率、组合计数、策略博弈教具的确定性求解与合法性校验：
1. chart_average  交互式条形/折线统计图与移多补少平均数台
   - tally_bar      正字计数与条形图录入（最多/最少/总计/差值）
   - average_level  移多补少平均数台（Decimal 精确平均数、总和、移块数）
   - grouped_bar    复式条形统计图对比（两组差值/合计/平均）
   - line_trend     折线统计图趋势读取（最大升幅/降幅区间/极差/净变化/均值）
2. prob_spinner   概率转盘涂色与随机试验模拟器
   - certainty_bag  一定/可能/不可能 摸球袋实验
   - spinner_paint  转盘扇区涂色与最简分数概率（Fraction 精确约分）
   - fair_game      游戏公平性判定与胜率概率比较
3. venn_combo     容斥韦恩图与搭配计数树
   - venn_place     双圈韦恩图贴纸入圈（实时验证 |A∪B| = |A| + |B| - |A∩B|）
   - venn_formula   容斥原理计算工坊（求并集/交集/仅A/仅B/圈外/总人数，严防负人数）
   - combo_tree     搭配计数树（分步乘法原理 / 分类加法原理）
4. balance_game   天平找次品与必胜博弈沙盘
   - find_fake_coin 天平三分法找次品（纯整数 3^k >= N 精确计算最少称量次数、最优三分与实战定位）
   - pigeonhole     抽屉原理 / 鸽巢原理（至少同抽屉 ceil(items/drawers) 与最不利原则 colors*(k-1)+1）
   - nim_take       报数取石子巴什博弈（周期 1+max_take 与先手必胜第一手）
"""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from typing import Any

VALID_MODES = (
    "chart_average",
    "prob_spinner",
    "venn_combo",
    "balance_game",
)


def format_decimal(d: Decimal) -> str:
    """规范格式化十进制数值字符串，无科学计数法与多余尾零。"""
    norm = d.normalize()
    text = format(norm, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def format_fraction(f: Fraction) -> str:
    """规范格式化最简概率分数（0 / 1 / p/q）。"""
    if f.numerator == 0:
        return "0"
    if f.denominator == 1:
        return str(f.numerator)
    return f"{f.numerator}/{f.denominator}"


def _int_field(r: dict[str, Any], key: str) -> int:
    val = r.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{key} must be an integer, got {val!r}")
    return val


def min_weighings_for_coins(n: int) -> int:
    """天平三分法找已知轻重次品的最少保证称量次数：最小整数 k >= 0 使 3^k >= n。

    采用纯整数幂次迭代而非 math.log(n, 3)，彻底杜绝 3^3=27 时浮点精度误差。
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"total_coins={n!r} must be a positive integer")
    k = 0
    cap = 1
    while cap < n:
        k += 1
        cap *= 3
    return k


def optimal_ternary_split(n: int) -> tuple[int, int, int]:
    """给出 n 枚金币天平找次品的标准最优三分方案 (left, right, outside)。

    满足 left == right 且 max(left, outside) <= 3^(k-1)，其中 k = ceil(log_3(n))。
    当存在多个最优三分时，优先取最均衡的 (q, q, n - 2q) 或 (q+1, q+1, n - 2(q+1))。
    """
    if isinstance(n, bool) or not isinstance(n, int) or n < 2:
        raise ValueError(f"optimal_ternary_split requires n >= 2, got {n!r}")
    k = min_weighings_for_coins(n)
    limit = 3 ** (k - 1)
    q, rem = divmod(n, 3)
    if rem == 0:
        return (q, q, q)
    if rem == 1:
        # 优先 (q, q, q+1)（如 4->1,1,2；10->3,3,4 不满足 limit=3，则改用 (q+1, q+1, q-1) 即 4,4,2 不满足；
        # 严格取满足 left == right <= limit 且 outside = n - 2*left <= limit 的最均衡分组）
        if q + 1 <= limit:
            return (q, q, q + 1)
    if rem == 2:
        if q + 1 <= limit:
            return (q + 1, q + 1, q)
    # 通用兜底（如 n=10 时 limit=9，q=3, rem=1 -> (3, 3, 4) 均 <= 9，上面已命中；
    # 若需强制不超 limit，搜索最接近 n/3 的合法等盘数）
    best: tuple[int, int, int] | None = None
    best_spread = 10**9
    for side in range(1, min(limit, n // 2) + 1):
        out = n - 2 * side
        if 0 <= out <= limit:
            spread = max(side, out) - min(side, out)
            if spread < best_spread:
                best_spread = spread
                best = (side, side, out)
    if best is None:
        raise ValueError(f"no valid ternary split for n={n}")
    return best


def is_valid_optimal_split(n: int, left: int, right: int, outside: int) -> bool:
    """判断 (left, right, outside) 是否为 n 枚金币的最优第一步三分。"""
    if left != right or left <= 0 or outside < 0 or left + right + outside != n:
        return False
    k = min_weighings_for_coins(n)
    limit = 3 ** (k - 1)
    return left <= limit and outside <= limit


# ============================================================================
# 1. chart_average 交互式条形/折线统计图与移多补少平均数台
# ============================================================================
def solve_chart_average(r: dict[str, Any]) -> tuple[str, str]:
    sub = str(r.get("subtype") or "")

    if sub == "tally_bar":
        items = r.get("items") or []
        if not isinstance(items, list) or not (2 <= len(items) <= 7):
            raise ValueError(f"tally_bar items length must be in [2..7], got {len(items)}")
        labels = [str(it.get("label") or "").strip() for it in items]
        if any(not lb for lb in labels) or len(labels) != len(set(labels)):
            raise ValueError(f"tally_bar duplicate or empty labels: {labels}")
        counts = [_int_field(it, "count") for it in items]
        if any(c < 0 or c > 30 for c in counts):
            raise ValueError(f"tally_bar counts out of range [0..30]: {counts}")

        ask = str(r.get("ask") or "max_label")
        if ask == "max_label":
            mx = max(counts)
            winners = [labels[i] for i, c in enumerate(counts) if c == mx]
            if len(winners) != 1:
                raise ValueError(f"tally_bar ask=max_label has tie: {winners}")
            return winners[0], f"统计录入后 {winners[0]} 有 {mx} 票，数量最多"
        if ask == "min_label":
            mn = min(counts)
            winners = [labels[i] for i, c in enumerate(counts) if c == mn]
            if len(winners) != 1:
                raise ValueError(f"tally_bar ask=min_label has tie: {winners}")
            return winners[0], f"统计录入后 {winners[0]} 有 {mn} 票，数量最少"
        if ask == "total":
            tot = sum(counts)
            return str(tot), f"各项合计 {'+'.join(map(str, counts))} = {tot}"
        if ask == "diff_max_min":
            diff = max(counts) - min(counts)
            return str(diff), f"最多 {max(counts)} 减去最少 {min(counts)}，相差 {diff}"
        if ask == "diff_pair":
            a_lbl = str(r.get("target_a") or "")
            b_lbl = str(r.get("target_b") or "")
            by_lbl = dict(zip(labels, counts))
            if a_lbl not in by_lbl or b_lbl not in by_lbl or a_lbl == b_lbl:
                raise ValueError(f"tally_bar diff_pair invalid targets: {a_lbl!r}, {b_lbl!r}")
            diff = abs(by_lbl[a_lbl] - by_lbl[b_lbl])
            return str(diff), f"{a_lbl}({by_lbl[a_lbl]}) 与 {b_lbl}({by_lbl[b_lbl]}) 相差 {diff}"
        raise ValueError(f"tally_bar unsupported ask={ask!r}")

    if sub == "average_level":
        items = r.get("items") or []
        if not isinstance(items, list) or not (2 <= len(items) <= 6):
            raise ValueError(f"average_level items length must be in [2..6], got {len(items)}")
        labels = [str(it.get("label") or "").strip() for it in items]
        if any(not lb for lb in labels) or len(labels) != len(set(labels)):
            raise ValueError(f"average_level duplicate or empty labels: {labels}")
        vals = [_int_field(it, "value") for it in items]
        if any(v < 1 or v > 20 for v in vals):
            raise ValueError(f"average_level values out of range [1..20]: {vals}")
        total = sum(vals)
        n = len(vals)
        if total % n != 0:
            raise ValueError(
                f"average_level requires exact integer average for block leveling: sum({vals})={total} not divisible by {n}"
            )
        avg = total // n
        if all(v == avg for v in vals):
            raise ValueError(f"average_level values already flat: {vals}")
        moves = sum(max(0, v - avg) for v in vals)
        ask = str(r.get("ask") or "average")
        if ask == "average":
            return str(avg), f"总数 {total} ÷ {n} 组 = {avg}（共需移多补少 {moves} 块）"
        if ask == "move_count":
            return str(moves), f"每组拉平到 {avg}，需要把多出的 {moves} 块移给较矮的柱子"
        if ask == "total":
            return str(total), f"合并所有柱子总计 {total} 块，平均每组 {avg} 块"
        raise ValueError(f"average_level unsupported ask={ask!r}")

    if sub == "grouped_bar":
        series = r.get("series_names") or []
        if not isinstance(series, list) or len(series) != 2 or any(not str(s).strip() for s in series):
            raise ValueError(f"grouped_bar requires exactly 2 non-empty series_names, got {series!r}")
        cats = r.get("categories") or []
        if not isinstance(cats, list) or not (2 <= len(cats) <= 6):
            raise ValueError(f"grouped_bar categories length must be in [2..6], got {len(cats)}")
        labels = [str(c.get("label") or "").strip() for c in cats]
        if any(not lb for lb in labels) or len(labels) != len(set(labels)):
            raise ValueError(f"grouped_bar duplicate or empty category labels: {labels}")
        v1s = [_int_field(c, "v1") for c in cats]
        v2s = [_int_field(c, "v2") for c in cats]
        if any(v < 0 or v > 100 for v in v1s + v2s):
            raise ValueError("grouped_bar values out of range [0..100]")

        ask = str(r.get("ask") or "max_diff_label")
        if ask == "max_diff_label":
            diffs = [abs(a - b) for a, b in zip(v1s, v2s)]
            mx = max(diffs)
            winners = [labels[i] for i, d in enumerate(diffs) if d == mx]
            if len(winners) != 1:
                raise ValueError(f"grouped_bar max_diff_label tie: {winners}")
            return winners[0], f"{winners[0]} 两组相差 {mx}，差距最大"
        if ask == "series1_total":
            return str(sum(v1s)), f"{series[0]} 合计 {sum(v1s)}"
        if ask == "series2_total":
            return str(sum(v2s)), f"{series[1]} 合计 {sum(v2s)}"
        if ask == "total_diff":
            d = abs(sum(v1s) - sum(v2s))
            return str(d), f"{series[0]}总计 {sum(v1s)} 与 {series[1]}总计 {sum(v2s)} 相差 {d}"
        if ask == "series1_avg":
            avg_d = Decimal(sum(v1s)) / Decimal(len(v1s))
            if (Decimal(sum(v1s)) * 10) % len(v1s) != 0:
                raise ValueError(f"grouped_bar series1_avg not terminating to 1 decimal: {sum(v1s)}/{len(v1s)}")
            return format_decimal(avg_d), f"{series[0]} 平均每项 {format_decimal(avg_d)}"
        if ask == "series2_avg":
            avg_d = Decimal(sum(v2s)) / Decimal(len(v2s))
            if (Decimal(sum(v2s)) * 10) % len(v2s) != 0:
                raise ValueError(f"grouped_bar series2_avg not terminating to 1 decimal: {sum(v2s)}/{len(v2s)}")
            return format_decimal(avg_d), f"{series[1]} 平均每项 {format_decimal(avg_d)}"
        if ask == "max_sum_label":
            sums = [a + b for a, b in zip(v1s, v2s)]
            mx = max(sums)
            winners = [labels[i] for i, s in enumerate(sums) if s == mx]
            if len(winners) != 1:
                raise ValueError(f"grouped_bar max_sum_label tie: {winners}")
            return winners[0], f"{winners[0]} 两组合计 {mx}，总人数最多"
        raise ValueError(f"grouped_bar unsupported ask={ask!r}")

    if sub == "line_trend":
        pts = r.get("points") or []
        if not isinstance(pts, list) or not (3 <= len(pts) <= 8):
            raise ValueError(f"line_trend points length must be in [3..8], got {len(pts)}")
        labels = [str(p.get("label") or "").strip() for p in pts]
        if any(not lb for lb in labels) or len(labels) != len(set(labels)):
            raise ValueError(f"line_trend duplicate or empty point labels: {labels}")
        vals = [_int_field(p, "value") for p in pts]
        if any(v < 0 or v > 200 for v in vals):
            raise ValueError(f"line_trend values out of range [0..200]: {vals}")

        ask = str(r.get("ask") or "max_rise_interval")
        if ask == "max_rise_interval":
            rises = [(vals[i + 1] - vals[i], f"{labels[i]}→{labels[i + 1]}") for i in range(len(vals) - 1)]
            mx = max(d for d, _ in rises)
            if mx <= 0:
                raise ValueError("line_trend max_rise_interval has no positive rise")
            winners = [seg for d, seg in rises if d == mx]
            if len(winners) != 1:
                raise ValueError(f"line_trend max_rise_interval tie: {winners}")
            return winners[0], f"{winners[0]} 上升了 {mx}，涨幅最大"
        if ask == "max_drop_interval":
            drops = [(vals[i] - vals[i + 1], f"{labels[i]}→{labels[i + 1]}") for i in range(len(vals) - 1)]
            mx = max(d for d, _ in drops)
            if mx <= 0:
                raise ValueError("line_trend max_drop_interval has no positive drop")
            winners = [seg for d, seg in drops if d == mx]
            if len(winners) != 1:
                raise ValueError(f"line_trend max_drop_interval tie: {winners}")
            return winners[0], f"{winners[0]} 下降了 {mx}，降幅最大"
        if ask == "range_diff":
            diff = max(vals) - min(vals)
            return str(diff), f"最高 {max(vals)} 与最低 {min(vals)} 相差 {diff}"
        if ask == "net_change":
            diff = vals[-1] - vals[0]
            return str(diff), f"从 {labels[0]}({vals[0]}) 到 {labels[-1]}({vals[-1]}) 变化 {diff}"
        if ask == "average":
            if (Decimal(sum(vals)) * 10) % len(vals) != 0:
                raise ValueError(f"line_trend average not terminating to 1 decimal: {sum(vals)}/{len(vals)}")
            avg_d = Decimal(sum(vals)) / Decimal(len(vals))
            return format_decimal(avg_d), f"平均值 = {sum(vals)} ÷ {len(vals)} = {format_decimal(avg_d)}"
        raise ValueError(f"line_trend unsupported ask={ask!r}")

    raise ValueError(f"chart_average unknown subtype={sub!r}")


# ============================================================================
# 2. prob_spinner 概率转盘涂色与随机试验模拟器
# ============================================================================
def solve_prob_spinner(r: dict[str, Any]) -> tuple[str, str]:
    sub = str(r.get("subtype") or "")

    if sub == "certainty_bag":
        total_balls = _int_field(r, "total_balls")
        target_count = _int_field(r, "target_count")
        if not (2 <= total_balls <= 12):
            raise ValueError(f"certainty_bag total_balls={total_balls} out of [2..12]")
        if not (0 <= target_count <= total_balls):
            raise ValueError(f"certainty_bag target_count={target_count} out of [0..{total_balls}]")
        target_name = str(r.get("target_name") or "红球")
        if target_count == total_balls:
            certainty = "一定"
        elif target_count == 0:
            certainty = "不可能"
        else:
            certainty = "可能"
        ask = str(r.get("ask") or "certainty")
        if ask == "certainty":
            return certainty, f"袋中 {total_balls} 个球里有 {target_count} 个{target_name}，摸到{target_name}是「{certainty}」事件"
        if ask == "target_count":
            return str(target_count), f"要达成目标事件，袋中应放入 {target_count} 个{target_name}（共 {total_balls} 球）"
        if ask == "prob_fraction":
            frac = Fraction(target_count, total_balls)
            return format_fraction(frac), f"摸到{target_name}的理论概率为 {target_count}/{total_balls} = {format_fraction(frac)}"
        raise ValueError(f"certainty_bag unsupported ask={ask!r}")

    if sub == "spinner_paint":
        sectors = _int_field(r, "sectors")
        target_count = _int_field(r, "target_count")
        if not (2 <= sectors <= 12):
            raise ValueError(f"spinner_paint sectors={sectors} out of [2..12]")
        if not (0 <= target_count <= sectors):
            raise ValueError(f"spinner_paint target_count={target_count} out of [0..{sectors}]")
        frac = Fraction(target_count, sectors)
        frac_str = format_fraction(frac)
        ask = str(r.get("ask") or "prob_fraction")
        if ask == "prob_fraction":
            return frac_str, f"{sectors} 等分转盘涂色 {target_count} 格，概率 = {target_count}/{sectors} = {frac_str}"
        if ask == "target_count":
            return str(target_count), f"在 {sectors} 等分转盘上实现概率 {frac_str}，需涂色 {target_count} 格"
        raise ValueError(f"spinner_paint unsupported ask={ask!r}")

    if sub == "fair_game":
        total = _int_field(r, "total_sectors")
        a_cnt = _int_field(r, "player_a_count")
        b_cnt = _int_field(r, "player_b_count")
        if not (2 <= total <= 12):
            raise ValueError(f"fair_game total_sectors={total} out of [2..12]")
        if a_cnt < 0 or b_cnt < 0 or a_cnt + b_cnt > total:
            raise ValueError(f"fair_game invalid counts a={a_cnt}, b={b_cnt}, total={total}")
        name_a = str(r.get("player_a_name") or "甲")
        name_b = str(r.get("player_b_name") or "乙")
        fa = Fraction(a_cnt, total)
        fb = Fraction(b_cnt, total)
        if a_cnt == b_cnt:
            verdict = "公平"
        elif a_cnt > b_cnt:
            verdict = f"不公平，{name_a}更容易赢"
        else:
            verdict = f"不公平，{name_b}更容易赢"
        ask = str(r.get("ask") or "fairness")
        if ask == "fairness":
            return verdict, f"{name_a}胜率 {format_fraction(fa)}，{name_b}胜率 {format_fraction(fb)}，判定：{verdict}"
        if ask == "prob_a":
            return format_fraction(fa), f"{name_a}占 {a_cnt}/{total} = {format_fraction(fa)}"
        if ask == "prob_b":
            return format_fraction(fb), f"{name_b}占 {b_cnt}/{total} = {format_fraction(fb)}"
        raise ValueError(f"fair_game unsupported ask={ask!r}")

    raise ValueError(f"prob_spinner unknown subtype={sub!r}")


# ============================================================================
# 3. venn_combo 容斥韦恩图与搭配计数树
# ============================================================================
def solve_venn_combo(r: dict[str, Any]) -> tuple[str, str]:
    sub = str(r.get("subtype") or "")

    if sub == "venn_place":
        stickers = r.get("stickers") or []
        if not isinstance(stickers, list) or not (3 <= len(stickers) <= 12):
            raise ValueError(f"venn_place stickers length must be in [3..12], got {len(stickers)}")
        ids = [str(s.get("id") or "") for s in stickers]
        if any(not x for x in ids) or len(ids) != len(set(ids)):
            raise ValueError(f"venn_place duplicate or empty sticker ids: {ids}")
        counts = {"only_a": 0, "both": 0, "only_b": 0, "outside": 0}
        for s in stickers:
            reg = str(s.get("region") or "")
            if reg not in counts:
                raise ValueError(f"venn_place invalid sticker region {reg!r}")
            counts[reg] += 1
        set_a = counts["only_a"] + counts["both"]
        set_b = counts["only_b"] + counts["both"]
        union = set_a + set_b - counts["both"]
        assert union == counts["only_a"] + counts["only_b"] + counts["both"]
        total = union + counts["outside"]

        ask = str(r.get("ask") or "union")
        ans_map = {
            "union": (union, f"|A∪B| = {set_a} + {set_b} - {counts['both']} = {union}"),
            "intersection": (counts["both"], f"中间重叠交集有 {counts['both']} 个"),
            "only_a": (counts["only_a"], f"只属于 A 圈的有 {set_a} - {counts['both']} = {counts['only_a']} 个"),
            "only_b": (counts["only_b"], f"只属于 B 圈的有 {set_b} - {counts['both']} = {counts['only_b']} 个"),
            "outside": (counts["outside"], f"两圈之外共有 {counts['outside']} 个"),
            "total": (total, f"圈内 {union} + 圈外 {counts['outside']} = 总计 {total} 个"),
        }
        if ask not in ans_map:
            raise ValueError(f"venn_place unsupported ask={ask!r}")
        val, detail = ans_map[ask]
        return str(val), detail

    if sub == "venn_formula":
        set_a = _int_field(r, "set_a")
        set_b = _int_field(r, "set_b")
        inter = _int_field(r, "intersection")
        outside = _int_field(r, "outside") if "outside" in r else 0
        if set_a < 1 or set_b < 1 or inter < 0 or outside < 0:
            raise ValueError(f"venn_formula negative or zero set size: A={set_a}, B={set_b}, inter={inter}, out={outside}")
        if inter > min(set_a, set_b):
            raise ValueError(f"venn_formula intersection={inter} > min(set_a={set_a}, set_b={set_b})")
        union = set_a + set_b - inter
        only_a = set_a - inter
        only_b = set_b - inter
        total = union + outside
        if r.get("total") is not None:
            declared_total = _int_field(r, "total")
            if declared_total != total:
                raise ValueError(f"venn_formula declared total={declared_total} != computed {total}")

        ask = str(r.get("ask") or "union")
        ans_map = {
            "union": (union, f"容斥公式：{set_a} + {set_b} - {inter} = {union}"),
            "intersection": (inter, f"重叠交集 = {set_a} + {set_b} - {union} = {inter}"),
            "only_a": (only_a, f"仅 A = {set_a} - {inter} = {only_a}"),
            "only_b": (only_b, f"仅 B = {set_b} - {inter} = {only_b}"),
            "outside": (outside, f"圈外 = {total} - {union} = {outside}"),
            "total": (total, f"总人数 = {union} + {outside} = {total}"),
        }
        if ask not in ans_map:
            raise ValueError(f"venn_formula unsupported ask={ask!r}")
        val, detail = ans_map[ask]
        return str(val), detail

    if sub == "combo_tree":
        op = str(r.get("op") or "mul")
        groups = r.get("groups") or []
        if not isinstance(groups, list) or not (2 <= len(groups) <= 4):
            raise ValueError(f"combo_tree groups length must be in [2..4], got {len(groups)}")
        sizes: list[int] = []
        for g in groups:
            items = g.get("items") or []
            if not isinstance(items, list) or not (1 <= len(items) <= 6):
                raise ValueError(f"combo_tree group items length must be in [1..6], got {items!r}")
            if len(items) != len(set(items)):
                raise ValueError(f"combo_tree duplicate items in group: {items!r}")
            sizes.append(len(items))
        if op == "mul":
            ans = 1
            for s in sizes:
                ans *= s
            expr = " × ".join(map(str, sizes))
            return str(ans), f"分步乘法原理：{expr} = {ans} 种搭配"
        if op == "add":
            ans = sum(sizes)
            expr = " + ".join(map(str, sizes))
            return str(ans), f"分类加法原理：{expr} = {ans} 种方案"
        raise ValueError(f"combo_tree unsupported op={op!r}")

    raise ValueError(f"venn_combo unknown subtype={sub!r}")


# ============================================================================
# 4. balance_game 天平找次品与必胜博弈沙盘
# ============================================================================
def solve_balance_game(r: dict[str, Any]) -> tuple[str, str]:
    sub = str(r.get("subtype") or "")

    if sub == "find_fake_coin":
        n = _int_field(r, "total_coins")
        if not (2 <= n <= 81):
            raise ValueError(f"find_fake_coin total_coins={n} out of [2..81]")
        weight = str(r.get("fake_weight") or "lighter")
        if weight not in ("lighter", "heavier"):
            raise ValueError(f"find_fake_coin invalid fake_weight={weight!r}")
        min_w = min_weighings_for_coins(n)
        ask = str(r.get("ask") or "min_weighings")
        if ask == "min_weighings":
            return f"{min_w}次", f"三分法 3^{min_w}={3**min_w} >= {n}，保证找出次品最少只需 {min_w} 次"
        if ask == "locate_fake":
            fake_idx = _int_field(r, "fake_index")
            if not (1 <= fake_idx <= n):
                raise ValueError(f"find_fake_coin fake_index={fake_idx} out of [1..{n}]")
            return f"{fake_idx}号", f"天平三分排除后锁定次品为 {fake_idx}号（{'偏轻' if weight == 'lighter' else '偏重'}），最多需 {min_w} 次"
        if ask == "first_split":
            sp = optimal_ternary_split(n)
            sp_str = f"{sp[0]}, {sp[1]}, {sp[2]}"
            return sp_str, f"{n} 枚金币最优三分：{sp_str}（每份均不超过 3^{min_w - 1}={3**(min_w - 1)}，最少 {min_w} 次锁定）"
        raise ValueError(f"find_fake_coin unsupported ask={ask!r}")

    if sub == "pigeonhole":
        model = str(r.get("model") or "at_least_in_drawer")
        if model == "at_least_in_drawer":
            items = _int_field(r, "items")
            drawers = _int_field(r, "drawers")
            if drawers < 2 or drawers > 12 or items <= drawers or items > 100:
                raise ValueError(f"pigeonhole invalid items={items}, drawers={drawers}")
            ans = (items + drawers - 1) // drawers
            q, rem = divmod(items, drawers)
            return str(ans), f"{items} ÷ {drawers} = {q} 余 {rem}，由抽屉原理至少有 {ans} 个在同一抽屉"
        if model == "worst_case_draw":
            colors = _int_field(r, "colors")
            target_same = _int_field(r, "target_same")
            if not (2 <= colors <= 8) or not (2 <= target_same <= 8):
                raise ValueError(f"pigeonhole invalid colors={colors}, target_same={target_same}")
            ans = colors * (target_same - 1) + 1
            return str(ans), f"最不利原则：{colors} × ({target_same} - 1) + 1 = {ans}"
        raise ValueError(f"pigeonhole unsupported model={model!r}")

    if sub == "nim_take":
        total = _int_field(r, "total_stones")
        max_take = _int_field(r, "max_take")
        if not (3 <= total <= 50) or not (2 <= max_take <= 6):
            raise ValueError(f"nim_take invalid total_stones={total}, max_take={max_take}")
        period = max_take + 1
        first_move = total % period
        ask = str(r.get("ask") or "first_move")
        if ask == "first_move":
            if first_move == 0:
                raise ValueError(f"nim_take ask=first_move requires total % (max_take+1) != 0, got {total} % {period} == 0")
            return f"{first_move}颗", f"每轮凑 {period} 颗：{total} ÷ {period} 余 {first_move}，先手第一步拿 {first_move} 颗必胜"
        if ask == "period":
            return f"{period}颗", f"每次可拿 1~{max_take} 颗，每轮凑成 1 + {max_take} = {period} 颗即可掌控节奏"
        if ask == "winner":
            winner = "先手必胜" if first_move != 0 else "后手必胜"
            return winner, f"{total} ÷ {period} 余 {first_move}，因此 {winner}"
        raise ValueError(f"nim_take unsupported ask={ask!r}")

    raise ValueError(f"balance_game unknown subtype={sub!r}")


# ============================================================================
# 统一回合验算入口（供 generator/validator.py 调用）
# ============================================================================
def validate_data_chart_lab_round(lesson_id: str, idx: int, mode: str, r: dict[str, Any]) -> list[str]:
    """校验单个 data_chart_lab 回合的数学确定性与题面一致性，返回错误列表。"""
    errors: list[str] = []
    if mode not in VALID_MODES:
        return [f"{lesson_id} round#{idx}: unknown data_chart_lab mode {mode!r}"]

    solvers = {
        "chart_average": solve_chart_average,
        "prob_spinner": solve_prob_spinner,
        "venn_combo": solve_venn_combo,
        "balance_game": solve_balance_game,
    }
    try:
        expected_ans, detail = solvers[mode](r)
    except Exception as exc:  # noqa: BLE001
        return [f"{lesson_id} round#{idx} ({mode}): solver rejected params: {exc}"]

    declared_ans = str(r.get("answer") or "").strip()
    if declared_ans != expected_ans:
        errors.append(
            f"{lesson_id} round#{idx} ({mode}/{r.get('subtype')}): answer={declared_ans!r} != expected {expected_ans!r} ({detail})"
        )

    choices = [str(c).strip() for c in (r.get("choices") or [])]
    if len(choices) < 2 or len(choices) > 4:
        errors.append(f"{lesson_id} round#{idx} ({mode}): choices count must be 2..4, got {choices}")
    if len(choices) != len(set(choices)):
        errors.append(f"{lesson_id} round#{idx} ({mode}): duplicate choices {choices}")
    if expected_ans not in choices:
        errors.append(f"{lesson_id} round#{idx} ({mode}): expected answer {expected_ans!r} not in choices={choices}")

    return errors
