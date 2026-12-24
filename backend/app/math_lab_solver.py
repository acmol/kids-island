"""高阶计算与数论实验台（math_lab_g35）确定性数学验算器（#809 / #790 G-P1-04）。

覆盖全部 5 种小学 3–5 年级数学实验室教具的确定性求解与合法性校验：
1. fraction_lab       分数切分通分器（build 等分涂色 / simplify 约分 / compare 通分比较 / add_sub 分数加减）
2. decimal_rail       小数点滑轨（shift 乘除 10/100/1000 位移 / add_sub 对齐加减 / mul_div 缩放乘除）
3. area_distributive  乘法分配律矩形拼合（split_add 拆分 / merge_factor 提公因数拼合 / associative 结合律搭档）
4. prime_sieve        埃拉托斯特尼质数筛网（sieve_primes 百数表筛质数 / gcd_grid 最大公因数 / lcm_grid 最小公倍数）
5. equation_balance   等式代数天平（一元一次方程唯一正整数解 + 任意合法等式变换步骤状态机）
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import math
from typing import Any

VALID_MODES = (
    "fraction_lab",
    "decimal_rail",
    "area_distributive",
    "prime_sieve",
    "equation_balance",
)


def format_fraction(f: Fraction) -> str:
    """将 Fraction 规范格式化为最简字符串（整数返回 'n'，分数返回 'p/q'）。"""
    if f.denominator == 1:
        return str(f.numerator)
    return f"{f.numerator}/{f.denominator}"


def format_decimal(d: Decimal) -> str:
    """将 Decimal 规范格式化为不含科学计数法与多余尾零的十进制字符串。"""
    norm = d.normalize()
    text = format(norm, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _parse_decimal(raw: Any, field: str) -> Decimal:
    if isinstance(raw, bool) or raw is None:
        raise ValueError(f"{field} must be a decimal string or number, got {raw!r}")
    s = str(raw).strip()
    if not s:
        raise ValueError(f"{field} cannot be empty")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"{field}={raw!r} is not a valid decimal") from exc


def _check_str_choices(prefix: str, expected: str, r: dict[str, Any], errors: list[str]) -> None:
    ans = str(r.get("answer") if r.get("answer") is not None else "").strip()
    if ans != expected:
        errors.append(f"{prefix}: answer={ans!r} != mathematically computed {expected!r}")
    choices = r.get("choices")
    if not isinstance(choices, list) or len(choices) < 2:
        errors.append(f"{prefix}: choices must be a list of >=2 items")
        return
    norm_choices = [str(c).strip() for c in choices]
    if len(set(norm_choices)) != len(norm_choices):
        errors.append(f"{prefix}: duplicate choices {choices}")
    if expected not in norm_choices:
        errors.append(f"{prefix}: computed answer={expected!r} not in choices={norm_choices}")


def _check_int_choices(prefix: str, expected: int, r: dict[str, Any], errors: list[str]) -> None:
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


# ==================== 1. 分数切分通分器 ====================
def solve_fraction_lab(r: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """确定性求解分数切分/约分/通分比较/分数加减问题。"""
    sub = r.get("subtype")
    if sub == "build":
        num = int(r["target_num"])
        den = int(r["target_den"])
        if den < 2 or den > 16:
            raise ValueError(f"build target_den={den} out of visual range 2..16")
        if num < 1 or num > den:
            raise ValueError(f"build target_num={num} out of bounds 1..{den}")
        raw_str = f"{num}/{den}"
        return raw_str, {"target_num": num, "target_den": den, "reduced": format_fraction(Fraction(num, den))}

    if sub == "simplify":
        na = int(r["num_a"])
        da = int(r["den_a"])
        if da < 2 or da > 24:
            raise ValueError(f"simplify den_a={da} out of range 2..24")
        if na < 1 or na >= da:
            raise ValueError(f"simplify num_a={na} must satisfy 1 <= num_a < den_a={da}")
        g = math.gcd(na, da)
        if g <= 1:
            raise ValueError(f"simplify fraction {na}/{da} is already irreducible (gcd=1)")
        reduced = Fraction(na, da)
        ans = format_fraction(reduced)
        return ans, {"gcd": g, "reduced_num": reduced.numerator, "reduced_den": reduced.denominator}

    if sub == "compare":
        na, da = int(r["num_a"]), int(r["den_a"])
        nb, db = int(r["num_b"]), int(r["den_b"])
        if da < 2 or db < 2 or da > 16 or db > 16:
            raise ValueError(f"compare denominators da={da}, db={db} out of range 2..16")
        if na < 1 or na > da or nb < 1 or nb > db:
            raise ValueError(f"compare numerators out of bounds: {na}/{da}, {nb}/{db}")
        common_den = math.lcm(da, db)
        if common_den > 24:
            raise ValueError(f"compare common_den={common_den} exceeds visual limit 24")
        fa, fb = Fraction(na, da), Fraction(nb, db)
        if fa == fb:
            raise ValueError(f"compare fractions {na}/{da} and {nb}/{db} are equal")
        ans = ">" if fa > fb else "<"
        return ans, {
            "common_den": common_den,
            "scaled_a": na * (common_den // da),
            "scaled_b": nb * (common_den // db),
        }

    if sub == "add_sub":
        na, da = int(r["num_a"]), int(r["den_a"])
        nb, db = int(r["num_b"]), int(r["den_b"])
        op = r.get("op")
        if op not in ("+", "-"):
            raise ValueError(f"add_sub op must be '+' or '-', got {op!r}")
        if da < 2 or db < 2 or da > 16 or db > 16:
            raise ValueError(f"add_sub denominators da={da}, db={db} out of range 2..16")
        if na < 1 or na > da or nb < 1 or nb > db:
            raise ValueError(f"add_sub numerators out of bounds: {na}/{da}, {nb}/{db}")
        common_den = math.lcm(da, db)
        if common_den > 24:
            raise ValueError(f"add_sub common_den={common_den} exceeds visual limit 24")
        fa, fb = Fraction(na, da), Fraction(nb, db)
        res = (fa + fb) if op == "+" else (fa - fb)
        if res <= 0:
            raise ValueError(f"add_sub result {res} must be positive")
        ans = format_fraction(res)
        return ans, {
            "common_den": common_den,
            "scaled_a": na * (common_den // da),
            "scaled_b": nb * (common_den // db),
            "result_raw_num": (na * (common_den // da)) + (nb * (common_den // db)) if op == "+" else (na * (common_den // da)) - (nb * (common_den // db)),
        }

    raise ValueError(f"unknown fraction_lab subtype {sub!r}")


# ==================== 2. 小数点滑轨 ====================
def solve_decimal_rail(r: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """确定性求解小数点移动、小数对齐加减与小数乘除缩放。"""
    sub = r.get("subtype")
    if sub == "shift":
        base = _parse_decimal(r["base_value"], "base_value")
        if base <= 0:
            raise ValueError(f"shift base_value={base} must be positive")
        steps = int(r["shift_steps"])
        if steps == 0 or abs(steps) > 3:
            raise ValueError(f"shift_steps={steps} must be in -3..-1 or 1..3")
        factor = Decimal(10) ** steps
        res = base * factor
        ans = format_decimal(res)
        return ans, {"base": format_decimal(base), "shift_steps": steps, "result": ans}

    if sub == "add_sub":
        a = _parse_decimal(r["a"], "a")
        b = _parse_decimal(r["b"], "b")
        op = r.get("op")
        if op not in ("+", "-"):
            raise ValueError(f"decimal add_sub op must be '+' or '-', got {op!r}")
        if a <= 0 or b <= 0:
            raise ValueError("decimal add_sub operands must be positive")
        res = (a + b) if op == "+" else (a - b)
        if res <= 0:
            raise ValueError(f"decimal add_sub result {res} must be positive")
        ans = format_decimal(res)
        return ans, {"a": format_decimal(a), "b": format_decimal(b), "result": ans}

    if sub == "mul_div":
        a = _parse_decimal(r["a"], "a")
        b = _parse_decimal(r["b"], "b")
        op = r.get("op")
        if op not in ("*", "/"):
            raise ValueError(f"decimal mul_div op must be '*' or '/', got {op!r}")
        if a <= 0 or b <= 0:
            raise ValueError("decimal mul_div operands must be positive")
        if op == "*":
            res = a * b
        else:
            # 确认精确有限小数（无循环小数截断误差）
            res = a / b
            if res * b != a:
                raise ValueError(f"decimal division {a} / {b} is not exact terminating decimal")
        ans = format_decimal(res)
        if "." in ans and len(ans.split(".")[1]) > 3:
            raise ValueError(f"decimal mul_div result {ans} has >3 decimal places")
        return ans, {"a": format_decimal(a), "b": format_decimal(b), "result": ans}

    raise ValueError(f"unknown decimal_rail subtype {sub!r}")


# ==================== 3. 乘法分配律矩形拼合 ====================
def solve_area_distributive(r: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """确定性求解乘法分配律拆拼与结合律配对问题。"""
    sub = r.get("subtype")
    a = int(r["a"])
    b = int(r["b"])
    c = int(r["c"])
    if a < 1 or b < 1 or c < 1:
        raise ValueError(f"area_distributive requires positive integers, got a={a}, b={b}, c={c}")

    if sub == "split_add":
        ans = a * (b + c)
        assert ans == a * b + a * c
        return ans, {"total_width": b + c, "left_area": a * b, "right_area": a * c}

    if sub == "merge_factor":
        sign = r.get("sign", "+")
        if sign == "+":
            combined = b + c
            ans = a * combined
            assert ans == a * b + a * c
        elif sign == "-":
            if b <= c:
                raise ValueError(f"merge_factor with '-' requires b > c, got b={b}, c={c}")
            combined = b - c
            ans = a * combined
            assert ans == a * b - a * c
        else:
            raise ValueError(f"merge_factor sign must be '+' or '-', got {sign!r}")
        return ans, {"combined": combined, "left_area": a * b, "right_area": a * c}

    if sub == "associative":
        pair = r.get("pair_indices")
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"associative requires pair_indices of length 2, got {pair!r}")
        i, j = int(pair[0]), int(pair[1])
        if not (0 <= i < j <= 2):
            raise ValueError(f"associative pair_indices must satisfy 0 <= i < j <= 2, got {[i, j]}")
        vals = [a, b, c]
        pair_prod = vals[i] * vals[j]
        other = vals[3 - i - j]
        ans = a * b * c
        assert ans == pair_prod * other
        return ans, {"pair_product": pair_prod, "other": other}

    raise ValueError(f"unknown area_distributive subtype {sub!r}")


# ==================== 4. 埃拉托斯特尼质数筛网 ====================
def sieve_primes_upto(limit: int) -> list[int]:
    """确定性埃拉托斯特尼筛法，返回 2..limit 全部质数。"""
    if limit < 2:
        return []
    is_p = [True] * (limit + 1)
    is_p[0] = is_p[1] = False
    p = 2
    while p * p <= limit:
        if is_p[p]:
            for m in range(p * p, limit + 1, p):
                is_p[m] = False
        p += 1
    return [i for i in range(2, limit + 1) if is_p[i]]


def solve_prime_sieve(r: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """确定性求解质数筛、最大公因数(GCD)与最小公倍数(LCM)。"""
    sub = r.get("subtype")
    if sub == "sieve_primes":
        limit = int(r["limit"])
        if limit < 10 or limit > 100:
            raise ValueError(f"sieve_primes limit={limit} out of range 10..100")
        primes = sieve_primes_upto(limit)
        base_primes = [p for p in primes if p * p <= limit]
        ask = r.get("ask", "count")
        if ask == "count":
            ans = len(primes)
        elif ask == "max_prime":
            ans = primes[-1]
        elif ask == "nth_prime":
            nth = int(r["nth"])
            if nth < 1 or nth > len(primes):
                raise ValueError(f"nth={nth} out of bounds 1..{len(primes)}")
            ans = primes[nth - 1]
        else:
            raise ValueError(f"unknown sieve_primes ask={ask!r}")
        return ans, {"primes": primes, "base_primes": base_primes, "count": len(primes)}

    if sub == "gcd_grid":
        a = int(r["num_a"])
        b = int(r["num_b"])
        if a < 2 or b < 2 or a > 60 or b > 60 or a == b:
            raise ValueError(f"gcd_grid requires distinct numbers in 2..60, got a={a}, b={b}")
        g = math.gcd(a, b)
        div_a = [d for d in range(1, a + 1) if a % d == 0]
        div_b = [d for d in range(1, b + 1) if b % d == 0]
        common = sorted(set(div_a) & set(div_b))
        return g, {"div_a": div_a, "div_b": div_b, "common": common, "gcd": g}

    if sub == "lcm_grid":
        a = int(r["num_a"])
        b = int(r["num_b"])
        limit = int(r["limit"])
        if a < 2 or b < 2 or a > 20 or b > 20 or a == b:
            raise ValueError(f"lcm_grid requires distinct numbers in 2..20, got a={a}, b={b}")
        lcm_val = math.lcm(a, b)
        if limit < lcm_val or limit > 100:
            raise ValueError(f"lcm_grid limit={limit} must satisfy {lcm_val} <= limit <= 100")
        return lcm_val, {"lcm": lcm_val, "limit": limit}

    raise ValueError(f"unknown prime_sieve subtype {sub!r}")


# ==================== 5. 等式代数天平（任意合法等式变换状态机） ====================
@dataclass(frozen=True)
class EquationState:
    """线性等式状态：lx * x + lc = rx * x + rc。"""
    lx: int
    lc: int
    rx: int
    rc: int

    def solution(self) -> int:
        dx = self.lx - self.rx
        if dx == 0:
            raise ValueError("equation has no unique solution (lx == rx)")
        dc = self.rc - self.lc
        if dc % dx != 0:
            raise ValueError(f"equation solution is not integer: ({self.rc} - {self.lc}) / ({self.lx} - {self.rx})")
        return dc // dx

    def is_solved(self) -> bool:
        """已化简为 x = ans 或 ans = x。"""
        return (self.lx == 1 and self.lc == 0 and self.rx == 0) or (
            self.rx == 1 and self.rc == 0 and self.lx == 0
        )

    def solved_value(self) -> int | None:
        if self.lx == 1 and self.lc == 0 and self.rx == 0:
            return self.rc
        if self.rx == 1 and self.rc == 0 and self.lx == 0:
            return self.lc
        return None


def apply_equation_step(
    state: EquationState,
    op: str,
    value: int,
    *,
    both_sides: bool = True,
) -> tuple[bool, EquationState, str]:
    """对等式天平执行一步变换，严格校验等式性质合法性。

    支持任意顺序的合法等式变换：
    - add_const: 两边同时 +k (k > 0)
    - sub_const: 两边同时 -k (k > 0)
    - add_x:     两边同时 +kx (k > 0)
    - sub_x:     两边同时 -kx (k > 0)
    - div_both:  两边同时 ÷k (k >= 2，且四项皆可被 k 整除)
    - mul_both:  两边同时 ×k (k >= 2，且系数不超视觉上限 60)
    """
    if not both_sides:
        return False, state, "天平失衡啦！必须对等式两边同时做完全相同的变化，天平才能保持平衡。"

    if not isinstance(value, int) or isinstance(value, bool):
        return False, state, "操作数必须是正整数哦！"

    if op == "add_const":
        if value <= 0 or value > 50:
            return False, state, "两边同加的数必须在 1 到 50 之间。"
        nxt = EquationState(state.lx, state.lc + value, state.rx, state.rc + value)
        return True, nxt, f"两边同时加 {value}，天平依然平衡！"

    if op == "sub_const":
        if value <= 0 or value > 50:
            return False, state, "两边同减的数必须在 1 到 50 之间。"
        nxt = EquationState(state.lx, state.lc - value, state.rx, state.rc - value)
        return True, nxt, f"两边同时减 {value}，天平依然平衡！"

    if op == "add_x":
        if value <= 0 or value > 12:
            return False, state, "两边同加的 x 数量必须在 1 到 12 之间。"
        nxt = EquationState(state.lx + value, state.lc, state.rx + value, state.rc)
        return True, nxt, f"两边同时加 {value}x，天平依然平衡！"

    if op == "sub_x":
        if value <= 0 or value > 12:
            return False, state, "两边同减的 x 数量必须在 1 到 12 之间。"
        nxt = EquationState(state.lx - value, state.lc, state.rx - value, state.rc)
        return True, nxt, f"两边同时减 {value}x，天平依然平衡！"

    if op == "div_both":
        if value < 2 or value > 12:
            return False, state, "两边同除以的数必须在 2 到 12 之间（除数不能为 0 或 1）。"
        if any(v % value != 0 for v in (state.lx, state.lc, state.rx, state.rc)):
            return False, state, f"当前天平有砝码不能被 {value} 整除，先调整常数项再等分吧！"
        nxt = EquationState(state.lx // value, state.lc // value, state.rx // value, state.rc // value)
        return True, nxt, f"两边同时除以 {value} 等分，天平依然平衡！"

    if op == "mul_both":
        if value < 2 or value > 6:
            return False, state, "两边同乘的倍数必须在 2 到 6 之间。"
        nxt = EquationState(state.lx * value, state.lc * value, state.rx * value, state.rc * value)
        if max(abs(nxt.lx), abs(nxt.rx)) > 20 or max(abs(nxt.lc), abs(nxt.rc)) > 120:
            return False, state, "乘完后砝码太多放不下啦，试试减法或除法化简吧！"
        return True, nxt, f"两边同时乘以 {value}，天平依然平衡！"

    return False, state, f"未知等式操作 {op!r}。"


def verify_equation_path(
    initial: EquationState,
    steps: list[tuple[str, int]],
) -> tuple[bool, EquationState, list[str]]:
    """沿给定任意变换序列验证每一步均保持等式解不变，并返回最终是否求解成功。"""
    expected_x = initial.solution()
    cur = initial
    msgs: list[str] = []
    for op, val in steps:
        ok, nxt, msg = apply_equation_step(cur, op, val, both_sides=True)
        msgs.append(msg)
        if not ok:
            return False, cur, msgs
        if nxt.solution() != expected_x:
            raise AssertionError(f"invariant broken: {cur} -> {nxt} changed solution")
        cur = nxt
    return cur.is_solved() and cur.solved_value() == expected_x, cur, msgs


def solve_equation_balance(r: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """确定性校验等式代数天平题目参数，返回唯一正整数解 x。"""
    lx = int(r["lx"])
    lc = int(r["lc"])
    rx = int(r["rx"])
    rc = int(r["rc"])
    if lx < 0 or rx < 0 or max(lx, rx) > 10:
        raise ValueError(f"equation x coefficients out of visual range 0..10: lx={lx}, rx={rx}")
    if lx == rx:
        raise ValueError(f"equation lx={lx} == rx={rx} has no unique x")
    if abs(lc) > 50 or abs(rc) > 60:
        raise ValueError(f"equation constants out of visual range: lc={lc}, rc={rc}")
    st = EquationState(lx, lc, rx, rc)
    x = st.solution()
    if x < 1 or x > 30:
        raise ValueError(f"equation solution x={x} out of range 1..30")
    if st.is_solved():
        raise ValueError("equation is already trivially solved")
    # 校验左边 = 右边
    if lx * x + lc != rx * x + rc:
        raise ValueError("equation substitution verification failed")
    return x, {"x": x, "initial": (lx, lc, rx, rc)}


SOLVER_BY_MODE = {
    "fraction_lab": solve_fraction_lab,
    "decimal_rail": solve_decimal_rail,
    "area_distributive": solve_area_distributive,
    "prime_sieve": solve_prime_sieve,
    "equation_balance": solve_equation_balance,
}


def validate_math_lab_round(lesson_id: str, idx: int, mode: str, r: dict[str, Any]) -> list[str]:
    """校验单个 math_lab_g35 回合的数学确定性与题面一致性，返回错误列表。"""
    prefix = f"{lesson_id} round#{idx}({mode})"
    errors: list[str] = []
    solver = SOLVER_BY_MODE.get(mode)
    if solver is None:
        return [f"{prefix}: unsupported mode {mode!r}"]
    try:
        expected, _derived = solver(r)
    except (KeyError, TypeError, ValueError) as exc:
        return [f"{prefix}: math solver error: {exc}"]

    if mode in ("fraction_lab", "decimal_rail"):
        _check_str_choices(prefix, str(expected), r, errors)
    else:
        _check_int_choices(prefix, int(expected), r, errors)

    formula = str(r.get("formula") or "").strip()
    if not formula:
        errors.append(f"{prefix}: formula must be non-empty")
    elif str(expected) not in formula:
        errors.append(f"{prefix}: formula {formula!r} does not contain computed answer {expected!r}")

    explain = str(r.get("explanation") or "").strip()
    if not explain:
        errors.append(f"{prefix}: explanation must be non-empty")

    return errors
