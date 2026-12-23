"""数学逻辑思维游乐场（word_problem_atelier）确定性数学验算器（#802 / #790 G-P1-03）。

覆盖全部 6 种物理建模教具的数学唯一解校验：
1. queue_line      排队小队列（前后求总数 / 从前从后求总数 / 两人之间）
2. balance_sub     天平等量代换（一步比例代换 / 链式三物代换 / 图文和差或倍比联立）
3. bar_model       动态线段图（和差 / 和倍含几倍多几 / 差倍含几倍少几）
4. chicken_rabbit  鸡兔抬脚动画（经典鸡兔 + 龟鹤 / 租船 / 车轮变式）
5. motion_timeline 双车相遇追及时间轴（相向相遇 / 同向追及 / 火车过桥）
6. tree_interval   植树间隔模型（两端都栽 / 只栽一端 / 两端不栽 / 封闭环形，含双侧与反求全长）
"""
from __future__ import annotations

from typing import Any

VALID_MODES = (
    "queue_line",
    "balance_sub",
    "bar_model",
    "chicken_rabbit",
    "motion_timeline",
    "tree_interval",
)


def _check_choices(prefix: str, expected: int, r: dict[str, Any], errors: list[str]) -> None:
    ans = r.get("answer")
    if not isinstance(ans, int) or isinstance(ans, bool):
        errors.append(f"{prefix}: answer must be int, got {ans!r}")
    elif ans != expected:
        errors.append(f"{prefix}: answer={ans} != mathematically computed {expected}")

    choices = r.get("choices")
    if not isinstance(choices, list) or len(choices) < 2:
        errors.append(f"{prefix}: choices must be a list of >=2 integers")
        return
    if len(set(choices)) != len(choices):
        errors.append(f"{prefix}: duplicate choices {choices}")
    if expected not in choices:
        errors.append(f"{prefix}: computed answer={expected} not in choices={choices}")
    for c in choices:
        if not isinstance(c, int) or isinstance(c, bool) or c <= 0:
            errors.append(f"{prefix}: invalid choice {c!r} (must be positive int)")


def solve_queue_line(r: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """确定性求解排队问题，返回 (answer, derived_meta)。"""
    sub = r.get("subtype")
    if sub == "total_by_front_back":
        front = int(r["front"])
        back = int(r["back"])
        if front < 1 or back < 1:
            raise ValueError(f"front={front}, back={back} must be >= 1")
        total = front + back + 1
        if total > 18:
            raise ValueError(f"queue total={total} exceeds visual limit 18")
        return total, {"total": total, "hero_pos": front + 1}

    if sub == "total_by_ranks":
        from_front = int(r["from_front"])
        from_back = int(r["from_back"])
        if from_front < 2 or from_back < 2:
            raise ValueError(f"from_front={from_front}, from_back={from_back} must be >= 2")
        total = from_front + from_back - 1
        if total > 18:
            raise ValueError(f"queue total={total} exceeds visual limit 18")
        return total, {"total": total, "hero_pos": from_front}

    if sub == "between_two":
        pos_a = int(r["pos_a"])
        pos_b = int(r["pos_b"])
        total = int(r.get("total", max(pos_a, pos_b) + 1))
        if pos_a < 1 or pos_b < 1 or pos_a == pos_b:
            raise ValueError(f"invalid positions pos_a={pos_a}, pos_b={pos_b}")
        if abs(pos_b - pos_a) < 2:
            raise ValueError(f"pos_a={pos_a} and pos_b={pos_b} have no person between them")
        if total < max(pos_a, pos_b) or total > 18:
            raise ValueError(f"queue total={total} out of bounds for positions ({pos_a}, {pos_b})")
        between = abs(pos_b - pos_a) - 1
        return between, {"total": total, "between": between}

    raise ValueError(f"unknown queue_line subtype {sub!r}")


def solve_balance_sub(r: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """确定性求解天平等量代换问题。"""
    sub = r.get("subtype")
    if sub == "direct_scale":
        lc = int(r["left_count"])
        rc = int(r["right_count"])
        qc = int(r["query_count"])
        if lc < 1 or rc < 1 or qc < 1:
            raise ValueError("direct_scale counts must be >= 1")
        if (qc * rc) % lc != 0:
            raise ValueError(f"direct_scale not divisible: ({qc} * {rc}) % {lc} != 0")
        ans = (qc * rc) // lc
        if ans < 1 or ans > 24:
            raise ValueError(f"direct_scale answer={ans} out of visual range 1..24")
        return ans, {"expected_right": ans}

    if sub == "chain_scale":
        a_to_b = int(r["a_to_b"])
        b_to_c = int(r["b_to_c"])
        qa = int(r["query_a"])
        if a_to_b < 1 or b_to_c < 1 or qa < 1:
            raise ValueError("chain_scale ratios must be >= 1")
        ans = qa * a_to_b * b_to_c
        if ans < 2 or ans > 30:
            raise ValueError(f"chain_scale answer={ans} out of visual range 2..30")
        return ans, {"expected_c": ans}

    if sub == "sum_diff_scale":
        sum_ab = int(r["sum_ab"])
        target = r.get("query_target")
        if target not in ("A", "B"):
            raise ValueError(f"invalid query_target={target!r}")
        if r.get("ratio") is not None:
            ratio = int(r["ratio"])
            if ratio < 2:
                raise ValueError(f"ratio={ratio} must be >= 2")
            if sum_ab <= 0 or sum_ab % (ratio + 1) != 0:
                raise ValueError(f"sum_ab={sum_ab} not divisible by (ratio+1)={ratio + 1}")
            val_b = sum_ab // (ratio + 1)
            val_a = val_b * ratio
        elif r.get("diff_ab") is not None:
            diff_ab = int(r["diff_ab"])
            if diff_ab <= 0 or sum_ab <= diff_ab or (sum_ab + diff_ab) % 2 != 0:
                raise ValueError(f"invalid sum_ab={sum_ab}, diff_ab={diff_ab}")
            val_a = (sum_ab + diff_ab) // 2
            val_b = (sum_ab - diff_ab) // 2
        else:
            raise ValueError("sum_diff_scale requires either ratio or diff_ab")
        if val_a <= 0 or val_b <= 0:
            raise ValueError(f"non-positive solution A={val_a}, B={val_b}")
        ans = val_a if target == "A" else val_b
        return ans, {"val_a": val_a, "val_b": val_b}

    raise ValueError(f"unknown balance_sub subtype {sub!r}")


def solve_bar_model(r: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """确定性求解和差/和倍/差倍动态线段图问题。"""
    sub = r.get("subtype")
    target = r.get("query_target")
    if target not in ("large", "small"):
        raise ValueError(f"bar_model query_target must be 'large' or 'small', got {target!r}")

    if sub == "sum_diff":
        total = int(r["total"])
        diff = int(r["diff"])
        if diff <= 0 or total <= diff or (total + diff) % 2 != 0:
            raise ValueError(f"sum_diff unsolvable: total={total}, diff={diff}")
        large = (total + diff) // 2
        small = (total - diff) // 2
        return (large if target == "large" else small), {"large": large, "small": small}

    if sub == "sum_mult":
        total = int(r["total"])
        mult = int(r["mult"])
        extra = int(r.get("extra", 0))
        if mult < 2:
            raise ValueError(f"sum_mult mult={mult} must be >= 2")
        adjusted = total - extra
        if adjusted <= 0 or adjusted % (mult + 1) != 0:
            raise ValueError(f"sum_mult unsolvable: (total={total} - extra={extra}) % {mult + 1} != 0")
        small = adjusted // (mult + 1)
        large = small * mult + extra
        if small <= 0 or large <= 0 or large + small != total:
            raise ValueError(f"sum_mult invalid solution small={small}, large={large}")
        return (large if target == "large" else small), {"large": large, "small": small}

    if sub == "diff_mult":
        diff = int(r["diff"])
        mult = int(r["mult"])
        extra = int(r.get("extra", 0))
        if mult < 2:
            raise ValueError(f"diff_mult mult={mult} must be >= 2")
        adjusted = diff - extra
        if adjusted <= 0 or adjusted % (mult - 1) != 0:
            raise ValueError(f"diff_mult unsolvable: (diff={diff} - extra={extra}) % {mult - 1} != 0")
        small = adjusted // (mult - 1)
        large = small * mult + extra
        if small <= 0 or large <= 0 or large - small != diff:
            raise ValueError(f"diff_mult invalid solution small={small}, large={large}")
        return (large if target == "large" else small), {"large": large, "small": small}

    raise ValueError(f"unknown bar_model subtype {sub!r}")


def solve_chicken_rabbit(r: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """确定性求解鸡兔同笼及变式（龟鹤/租船/多轮车）。"""
    heads = int(r["heads"])
    legs = int(r["legs"])
    small_legs = int(r.get("small_legs", 2))
    big_legs = int(r.get("big_legs", 4))
    target = r.get("query_target")
    if target not in ("big", "small"):
        raise ValueError(f"chicken_rabbit query_target must be 'big' or 'small', got {target!r}")
    if heads < 2 or heads > 20:
        raise ValueError(f"heads={heads} out of visual range 2..20")
    if small_legs < 1 or big_legs <= small_legs:
        raise ValueError(f"invalid legs per item: small_legs={small_legs}, big_legs={big_legs}")
    delta = legs - heads * small_legs
    step = big_legs - small_legs
    if delta < 0 or delta % step != 0:
        raise ValueError(f"chicken_rabbit unsolvable: heads={heads}, legs={legs}, small={small_legs}, big={big_legs}")
    big_count = delta // step
    small_count = heads - big_count
    if big_count < 1 or small_count < 1:
        raise ValueError(f"chicken_rabbit needs both types >= 1, got small={small_count}, big={big_count}")
    if small_count * small_legs + big_count * big_legs != legs:
        raise ValueError("chicken_rabbit leg sum verification failed")
    ans = big_count if target == "big" else small_count
    return ans, {"small_count": small_count, "big_count": big_count, "extra_legs": delta}


def solve_motion_timeline(r: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """确定性求解双车相遇、同向追及与火车过桥时间轴问题。"""
    sub = r.get("subtype")
    ask = r.get("ask", "time")
    if sub == "meeting":
        dist = int(r["distance"])
        va = int(r["speed_a"])
        vb = int(r["speed_b"])
        if dist <= 0 or va <= 0 or vb <= 0:
            raise ValueError("meeting distance and speeds must be positive")
        if dist % (va + vb) != 0:
            raise ValueError(f"meeting time not integer: {dist} % ({va}+{vb}) != 0")
        t = dist // (va + vb)
        if t < 1 or t > 20:
            raise ValueError(f"meeting time t={t} out of timeline range 1..20")
        if ask == "time":
            ans = t
        elif ask == "dist_a":
            ans = t * va
        elif ask == "dist_b":
            ans = t * vb
        else:
            raise ValueError(f"unknown meeting ask={ask!r}")
        return ans, {"time": t, "dist_a": t * va, "dist_b": t * vb}

    if sub == "chasing":
        dist = int(r["distance"])
        va = int(r["speed_a"])  # 前方较慢车
        vb = int(r["speed_b"])  # 后方追赶较快车
        if dist <= 0 or va <= 0 or vb <= va:
            raise ValueError(f"chasing requires speed_b > speed_a > 0, got va={va}, vb={vb}")
        if dist % (vb - va) != 0:
            raise ValueError(f"chasing time not integer: {dist} % ({vb}-{va}) != 0")
        t = dist // (vb - va)
        if t < 1 or t > 20:
            raise ValueError(f"chasing time t={t} out of timeline range 1..20")
        if ask == "time":
            ans = t
        elif ask == "dist_b":
            ans = t * vb
        elif ask == "dist_a":
            ans = t * va
        else:
            raise ValueError(f"unknown chasing ask={ask!r}")
        return ans, {"time": t, "dist_a": t * va, "dist_b": t * vb}

    if sub == "bridge_train":
        train_len = int(r["train_len"])
        bridge_len = int(r["bridge_len"])
        va = int(r["speed_a"])
        if train_len <= 0 or bridge_len <= 0 or va <= 0:
            raise ValueError("bridge_train dimensions and speed must be positive")
        total_dist = train_len + bridge_len
        if total_dist % va != 0:
            raise ValueError(f"bridge_train time not integer: ({train_len}+{bridge_len}) % {va} != 0")
        t = total_dist // va
        if t < 1 or t > 30:
            raise ValueError(f"bridge_train time t={t} out of timeline range 1..30")
        if ask != "time":
            raise ValueError(f"bridge_train ask must be 'time', got {ask!r}")
        return t, {"time": t, "total_dist": total_dist}

    raise ValueError(f"unknown motion_timeline subtype {sub!r}")


def solve_tree_interval(r: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """确定性求解植树间隔模型（两端都栽/只栽一端/两端不栽/封闭环形，含单双侧与反求全长）。"""
    sub = r.get("subtype")
    road_len = int(r["road_len"])
    gap = int(r["gap"])
    sides = int(r.get("sides", 1))
    ask = r.get("ask", "trees")
    if road_len <= 0 or gap <= 0 or road_len % gap != 0:
        raise ValueError(f"tree_interval road_len={road_len} not divisible by gap={gap}")
    intervals = road_len // gap
    if intervals < 2 or intervals > 16:
        raise ValueError(f"tree_interval intervals={intervals} out of visual range 2..16")
    if sides not in (1, 2):
        raise ValueError(f"tree_interval sides must be 1 or 2, got {sides}")
    if sub == "closed_ring" and sides != 1:
        raise ValueError("closed_ring must have sides=1")

    if sub == "both_ends":
        one_side = intervals + 1
    elif sub == "one_end":
        one_side = intervals
    elif sub == "no_ends":
        if intervals < 3:
            raise ValueError(f"no_ends requires intervals >= 3, got {intervals}")
        one_side = intervals - 1
    elif sub == "closed_ring":
        if intervals < 3:
            raise ValueError(f"closed_ring requires intervals >= 3, got {intervals}")
        one_side = intervals
    else:
        raise ValueError(f"unknown tree_interval subtype {sub!r}")

    total_trees = one_side * sides
    if ask == "trees":
        ans = total_trees
    elif ask == "length":
        ans = road_len
    else:
        raise ValueError(f"unknown tree_interval ask={ask!r}")
    return ans, {"intervals": intervals, "one_side_trees": one_side, "total_trees": total_trees, "road_len": road_len}


SOLVER_BY_MODE = {
    "queue_line": solve_queue_line,
    "balance_sub": solve_balance_sub,
    "bar_model": solve_bar_model,
    "chicken_rabbit": solve_chicken_rabbit,
    "motion_timeline": solve_motion_timeline,
    "tree_interval": solve_tree_interval,
}


def validate_word_problem_round(lesson_id: str, idx: int, mode: str, r: dict[str, Any]) -> list[str]:
    """校验单个 word_problem_atelier 回合的数学确定性与题面一致性，返回错误列表。"""
    prefix = f"{lesson_id} round#{idx}({mode})"
    errors: list[str] = []
    solver = SOLVER_BY_MODE.get(mode)
    if solver is None:
        return [f"{prefix}: unsupported mode {mode!r}"]
    try:
        expected, _derived = solver(r)
    except (KeyError, TypeError, ValueError) as exc:
        return [f"{prefix}: math solver error: {exc}"]

    _check_choices(prefix, expected, r, errors)

    formula = str(r.get("formula") or "").strip()
    if not formula:
        errors.append(f"{prefix}: formula must be non-empty")
    elif str(expected) not in formula:
        errors.append(f"{prefix}: formula {formula!r} does not contain computed answer {expected}")

    explain = str(r.get("explanation") or "").strip()
    if not explain:
        errors.append(f"{prefix}: explanation must be non-empty")

    return errors
