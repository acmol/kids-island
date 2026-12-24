"""几何空间沙盒（geometry_sandbox）确定性几何验算器（#846 / #790 G-P1-07）。

覆盖全部 4 种小学 3–5 年级几何空间实验室教具的确定性求解与合法性校验：
1. protractor_angle   透明量角器与角分类仪（measure_angle 量角 / classify_angle 分类 / draw_angle 画角 / triangle_sum 三角形内角和180°）
2. area_cut_fill      多边形面积割补拼合台（perimeter_shift 平移补全 / parallelogram_cut 平行四边形割补 / triangle_double 全等三角形拼合 / trapezoid_double 梯形拼合 / composite_split 组合图形割补）
3. net_3d_folder      正方体/长方体 3D 展开图折叠器（cube_net_valid 11种正方体展开图3D折叠判真伪 / cube_opposite 折叠找相对面 / cuboid_surface 长正方体表面积与棱长 / three_views 立体三视图投影）
4. volume_water_lab   阿基米德排水体积量筒（cuboid_volume 长正方体体积叠层 / water_displacement 量筒排水法 V=V2-V1 / unit_convert 体积容积单位换算）
"""
from __future__ import annotations

from collections import deque
from decimal import Decimal, InvalidOperation
from typing import Any

VALID_MODES = (
    "protractor_angle",
    "area_cut_fill",
    "net_3d_folder",
    "volume_water_lab",
)

# 体积/容积单位换算因子（以 cm3 = mL 为基准 1）
VOLUME_UNIT_TO_CM3: dict[str, Decimal] = {
    "cm3": Decimal("1"),
    "mL": Decimal("1"),
    "dm3": Decimal("1000"),
    "L": Decimal("1000"),
    "m3": Decimal("1000000"),
}


def format_decimal(d: Decimal) -> str:
    """规范格式化十进制数值字符串，无科学计数法与多余尾零。"""
    norm = d.normalize()
    text = format(norm, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _parse_decimal(raw: Any, field: str) -> Decimal:
    if isinstance(raw, bool) or raw is None:
        raise ValueError(f"{field} must be a number or decimal string, got {raw!r}")
    s = str(raw).strip()
    if not s:
        raise ValueError(f"{field} cannot be empty")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"{field}={raw!r} is not a valid decimal") from exc


def _int_field(r: dict[str, Any], key: str) -> int:
    val = r.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{key} must be an integer, got {val!r}")
    return val


def classify_angle_deg(deg: int) -> str:
    """按小学人教/北师大四年级课标标准精确分类角（1°..360°）。"""
    if isinstance(deg, bool) or not isinstance(deg, int) or deg < 1 or deg > 360:
        raise ValueError(f"angle_deg={deg!r} out of range [1..360]")
    if deg < 90:
        return "锐角"
    if deg == 90:
        return "直角"
    if deg < 180:
        return "钝角"
    if deg == 180:
        return "平角"
    if deg == 360:
        return "周角"
    return "优角"


def _neg3(v: tuple[int, int, int]) -> tuple[int, int, int]:
    return (-v[0], -v[1], -v[2])


def fold_cube_net(
    cells: list[tuple[int, int]] | list[list[int]],
) -> tuple[bool, dict[tuple[int, int], tuple[int, int, int]], dict[tuple[int, int], tuple[int, int]]]:
    """用 3D 正交标架 (normal, right, down) 对 2D 网格做确定性 BFS 折叠仿真。

    返回:
      (is_valid_cube, normals_by_cell, opposite_cell_map)
    - 严格等价于全部 11 种正方体合法展开图（任意旋转/镜像），零硬编码漏判；
    - 非 6 格、有重复格、不连通或折叠后出现面重叠时均返回 is_valid_cube=False。
    """
    if not isinstance(cells, list) or len(cells) != 6:
        return False, {}, {}
    coords: list[tuple[int, int]] = []
    for item in cells:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            return False, {}, {}
        r, c = item[0], item[1]
        if isinstance(r, bool) or isinstance(c, bool) or not isinstance(r, int) or not isinstance(c, int):
            return False, {}, {}
        coords.append((r, c))

    cell_set = set(coords)
    if len(cell_set) != 6:
        return False, {}, {}

    start = coords[0]
    # 初始底面位于 z=0 平面：外法线 n=(0,0,-1)，+col 方向 right=(1,0,0)，+row 方向 down=(0,1,0)
    orient: dict[tuple[int, int], tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
        start: ((0, 0, -1), (1, 0, 0), (0, 1, 0))
    }
    q: deque[tuple[int, int]] = deque([start])

    while q:
        r, c = q.popleft()
        n, right, down = orient[(r, c)]
        # 向四个邻接格沿公共边向上（-n 方向）折起 90°
        neighbors = (
            ((r, c + 1), (right, _neg3(n), down)),
            ((r, c - 1), (_neg3(right), n, down)),
            ((r + 1, c), (down, right, _neg3(n))),
            ((r - 1, c), (_neg3(down), right, n)),
        )
        for nxt, neo in neighbors:
            if nxt in cell_set and nxt not in orient:
                orient[nxt] = neo
                q.append(nxt)

    if len(orient) != 6:
        # 存在不连通孤岛
        return False, {}, {}

    normals = {cell: frame[0] for cell, frame in orient.items()}
    if len(set(normals.values())) != 6:
        # 存在折叠重叠面（非 11 种正方体展开图之一）
        return False, normals, {}

    normal_to_cell = {n: cell for cell, n in normals.items()}
    opposite_map: dict[tuple[int, int], tuple[int, int]] = {}
    for cell, n in normals.items():
        opposite_map[cell] = normal_to_cell[_neg3(n)]
    return True, normals, opposite_map


# ============================================================================
# 1. protractor_angle 透明量角器与角分类仪
# ============================================================================
def solve_protractor_angle(r: dict[str, Any]) -> tuple[str, str]:
    """校验并返回 (expected_answer_str, explanation_detail)。"""
    sub = str(r.get("subtype") or "")
    base_rot = r.get("base_rotation_deg", 0)
    if isinstance(base_rot, bool) or not isinstance(base_rot, int) or not (0 <= base_rot <= 359):
        raise ValueError(f"base_rotation_deg={base_rot!r} out of range [0..359]")

    if sub == "measure_angle":
        deg = _int_field(r, "angle_deg")
        if deg < 10 or deg > 180:
            raise ValueError(f"measure_angle angle_deg={deg} must be in [10..180]")
        return f"{deg}°", f"对齐量角器中心与零刻度线，射线指向 {deg}°（{classify_angle_deg(deg)}）"

    if sub == "classify_angle":
        deg = _int_field(r, "angle_deg")
        kind = classify_angle_deg(deg)
        if kind == "优角":
            raise ValueError(f"classify_angle angle_deg={deg} is reflex angle; use 1..180 or 360")
        return kind, f"{deg}° 属于{kind}"

    if sub == "draw_angle":
        deg = _int_field(r, "target_deg")
        if deg < 15 or deg > 360 or (180 < deg < 360):
            raise ValueError(f"draw_angle target_deg={deg} must be in [15..180] or 360")
        tol = r.get("tolerance_deg", 5)
        if isinstance(tol, bool) or not isinstance(tol, int) or not (1 <= tol <= 10):
            raise ValueError(f"tolerance_deg={tol!r} must be in [1..10]")
        return f"{deg}°", f"按目标角度画出 {deg}°（{classify_angle_deg(deg)}，容差 ±{tol}°）"

    if sub == "triangle_sum":
        a = _int_field(r, "angle_a")
        b = _int_field(r, "angle_b")
        if a < 10 or b < 10 or a + b >= 170:
            raise ValueError(f"triangle_sum invalid angles angle_a={a}, angle_b={b} (sum must be < 170)")
        c = 180 - a - b
        return f"{c}°", f"三角形内角和=180°，180° - {a}° - {b}° = {c}°"

    raise ValueError(f"unknown protractor_angle subtype {sub!r}")


# ============================================================================
# 2. area_cut_fill 多边形面积割补拼合台
# ============================================================================
def solve_area_cut_fill(r: dict[str, Any]) -> tuple[str, str]:
    """校验并返回 (expected_answer_str, detail)。"""
    sub = str(r.get("subtype") or "")

    if sub == "perimeter_shift":
        ow = _int_field(r, "outer_w")
        oh = _int_field(r, "outer_h")
        cw = _int_field(r, "cut_w")
        ch = _int_field(r, "cut_h")
        if not (3 <= ow <= 14 and 3 <= oh <= 10):
            raise ValueError(f"perimeter_shift outer ({ow}x{oh}) out of visual grid bounds")
        if not (1 <= cw < ow and 1 <= ch < oh):
            raise ValueError(f"perimeter_shift cut ({cw}x{ch}) must be strictly inside outer ({ow}x{oh})")
        ask = str(r.get("ask") or "perimeter")
        if ask == "perimeter":
            val = Decimal(2 * (ow + oh))
            return format_decimal(val), f"平移补成长方形：({ow} + {oh}) × 2 = {format_decimal(val)}"
        if ask == "area":
            val = Decimal(ow * oh - cw * ch)
            return format_decimal(val), f"大长方形减缺角：{ow}×{oh} - {cw}×{ch} = {format_decimal(val)}"
        raise ValueError(f"perimeter_shift invalid ask={ask!r}")

    if sub == "parallelogram_cut":
        base = _int_field(r, "base")
        height = _int_field(r, "height")
        offset = _int_field(r, "offset")
        if not (2 <= base <= 12 and 2 <= height <= 8):
            raise ValueError(f"parallelogram_cut base={base}, height={height} out of bounds")
        if not (1 <= offset <= 5 and base + offset <= 15):
            raise ValueError(f"parallelogram_cut offset={offset} out of visual bounds")
        area = Decimal(base * height)
        return format_decimal(area), f"剪下直角三角形平移拼成长方形：{base} × {height} = {format_decimal(area)}"

    if sub == "triangle_double":
        base = _int_field(r, "base")
        height = _int_field(r, "height")
        apex_x = _int_field(r, "apex_x")
        if not (2 <= base <= 12 and 2 <= height <= 8):
            raise ValueError(f"triangle_double base={base}, height={height} out of bounds")
        if not (0 <= apex_x <= base):
            raise ValueError(f"triangle_double apex_x={apex_x} must be in [0..{base}]")
        area = Decimal(base * height) / Decimal(2)
        return format_decimal(area), f"两个全等三角形拼成平行四边形：{base} × {height} ÷ 2 = {format_decimal(area)}"

    if sub == "trapezoid_double":
        top_b = _int_field(r, "top_base")
        bot_b = _int_field(r, "bottom_base")
        height = _int_field(r, "height")
        top_off = _int_field(r, "top_offset")
        if not (1 <= top_b <= 10 and 2 <= bot_b <= 12 and top_b != bot_b and 2 <= height <= 8):
            raise ValueError(f"trapezoid_double invalid dims top={top_b}, bottom={bot_b}, height={height}")
        if not (0 <= top_off <= max(0, bot_b - top_b)):
            raise ValueError(f"trapezoid_double top_offset={top_off} out of bounds")
        area = Decimal((top_b + bot_b) * height) / Decimal(2)
        return format_decimal(area), f"两个全等梯形倒转拼成平行四边形：({top_b} + {bot_b}) × {height} ÷ 2 = {format_decimal(area)}"

    if sub == "composite_split":
        w1 = _int_field(r, "w1")
        h1 = _int_field(r, "h1")
        w2 = _int_field(r, "w2")
        h2 = _int_field(r, "h2")
        op = str(r.get("op") or "add")
        if not (1 <= w1 <= 12 and 1 <= h1 <= 10 and 1 <= w2 <= 12 and 1 <= h2 <= 10):
            raise ValueError("composite_split dimensions out of bounds [1..12]x[1..10]")
        if op == "add":
            area = Decimal(w1 * h1 + w2 * h2)
            return format_decimal(area), f"分割相加：{w1}×{h1} + {w2}×{h2} = {format_decimal(area)}"
        if op == "sub":
            if w2 >= w1 or h2 >= h1:
                raise ValueError(f"composite_split sub inner ({w2}x{h2}) must fit strictly inside outer ({w1}x{h1})")
            area = Decimal(w1 * h1 - w2 * h2)
            return format_decimal(area), f"补全相减：{w1}×{h1} - {w2}×{h2} = {format_decimal(area)}"
        raise ValueError(f"composite_split invalid op={op!r}")

    raise ValueError(f"unknown area_cut_fill subtype {sub!r}")


# ============================================================================
# 3. net_3d_folder 正方体/长方体 3D 展开图折叠器与三视图
# ============================================================================
def solve_net_3d_folder(r: dict[str, Any]) -> tuple[str, str]:
    """校验并返回 (expected_answer_str, detail)。"""
    sub = str(r.get("subtype") or "")

    if sub == "cube_net_valid":
        cells = r.get("cells")
        if not isinstance(cells, list) or len(cells) != 6:
            raise ValueError("cube_net_valid requires exactly 6 cells")
        # 必须为连通六连块（禁止拆成散块，确保有折叠实验意义）
        cell_set = {(int(c[0]), int(c[1])) for c in cells}
        if len(cell_set) != 6:
            raise ValueError("cube_net_valid contains duplicate cell coordinates")
        start = next(iter(cell_set))
        seen = {start}
        q = deque([start])
        while q:
            rr, cc = q.popleft()
            for nr, nc in ((rr + 1, cc), (rr - 1, cc), (rr, cc + 1), (rr, cc - 1)):
                if (nr, nc) in cell_set and (nr, nc) not in seen:
                    seen.add((nr, nc))
                    q.append((nr, nc))
        if len(seen) != 6:
            raise ValueError("cube_net_valid cells must form a single connected hexomino")

        is_valid, _, _ = fold_cube_net(cells)
        ans = "可以折成正方体" if is_valid else "不能（面会重叠）"
        return ans, f"3D 正交标架折叠校验：{'6面恰好闭合无重叠' if is_valid else '折叠时出现面重叠，无法闭合'}"

    if sub == "cube_opposite":
        cells = r.get("cells")
        labels = r.get("labels")
        query = str(r.get("query_label") or "")
        if not isinstance(cells, list) or len(cells) != 6:
            raise ValueError("cube_opposite requires 6 cells")
        if not isinstance(labels, list) or len(labels) != 6 or len(set(labels)) != 6:
            raise ValueError("cube_opposite requires 6 unique labels")
        is_valid, _, opp_map = fold_cube_net(cells)
        if not is_valid:
            raise ValueError("cube_opposite net is NOT a valid foldable cube net")
        cell_to_label = {(int(cells[i][0]), int(cells[i][1])): str(labels[i]) for i in range(6)}
        label_to_cell = {v: k for k, v in cell_to_label.items()}
        if query not in label_to_cell:
            raise ValueError(f"cube_opposite query_label={query!r} not in labels={labels}")
        opp_cell = opp_map[label_to_cell[query]]
        opp_label = cell_to_label[opp_cell]
        return opp_label, f"折叠成正方体后，「{query}」的正对面是「{opp_label}」"

    if sub == "cuboid_surface":
        l = _int_field(r, "length")
        w = _int_field(r, "width")
        h = _int_field(r, "height")
        if not (1 <= l <= 15 and 1 <= w <= 15 and 1 <= h <= 15):
            raise ValueError(f"cuboid_surface dims ({l},{w},{h}) out of range [1..15]")
        ask = str(r.get("ask") or "surface_area")
        if ask == "surface_area":
            val = 2 * (l * w + l * h + w * h)
            return str(val), f"长方体表面积 = 2×({l}×{w} + {l}×{h} + {w}×{h}) = {val}"
        if ask == "open_top_surface":
            val = l * w + 2 * (l * h + w * h)
            return str(val), f"无盖长方体表面积 = {l}×{w} + 2×({l}×{h} + {w}×{h}) = {val}"
        if ask == "edge_sum":
            val = 4 * (l + w + h)
            return str(val), f"棱长总和 = 4×({l} + {w} + {h}) = {val}"
        raise ValueError(f"cuboid_surface invalid ask={ask!r}")

    if sub == "three_views":
        blocks = r.get("blocks")
        view = str(r.get("view") or "")
        if not isinstance(blocks, list) or not (1 <= len(blocks) <= 18):
            raise ValueError("three_views requires 1..18 blocks")
        pts: set[tuple[int, int, int]] = set()
        for b in blocks:
            if not isinstance(b, list) or len(b) != 3:
                raise ValueError(f"invalid block coord {b!r}")
            x, y, z = b
            if any(isinstance(v, bool) or not isinstance(v, int) or not (0 <= v <= 3) for v in (x, y, z)):
                raise ValueError(f"block coord {b!r} out of [0..3]")
            pts.add((x, y, z))
        if len(pts) != len(blocks):
            raise ValueError("three_views contains duplicate block coordinates")
        # 物理支撑检查：每块积木在地面 z=0 或正下方 (x,y,z-1) 有支撑
        for x, y, z in pts:
            if z > 0 and (x, y, z - 1) not in pts:
                raise ValueError(f"floating block at ({x},{y},{z}) without support underneath")
        if view == "front":
            proj = {(x, z) for x, _, z in pts}
            vname = "前面"
        elif view == "top":
            proj = {(x, y) for x, y, _ in pts}
            vname = "上面"
        elif view == "left":
            proj = {(y, z) for _, y, z in pts}
            vname = "左面"
        else:
            raise ValueError(f"three_views invalid view={view!r}")
        return str(len(proj)), f"从{vname}投影共看到 {len(proj)} 个小正方形"

    raise ValueError(f"unknown net_3d_folder subtype {sub!r}")


# ============================================================================
# 4. volume_water_lab 阿基米德排水体积量筒
# ============================================================================
def solve_volume_water_lab(r: dict[str, Any]) -> tuple[str, str]:
    """校验并返回 (expected_answer_str, detail)。"""
    sub = str(r.get("subtype") or "")

    if sub == "cuboid_volume":
        l = _int_field(r, "length")
        w = _int_field(r, "width")
        h = _int_field(r, "height")
        if not (1 <= l <= 12 and 1 <= w <= 12 and 1 <= h <= 10):
            raise ValueError(f"cuboid_volume dims ({l},{w},{h}) out of range")
        vol = l * w * h
        return str(vol), f"每层 {l}×{w}={l * w} 个，共 {h} 层，体积 = {l}×{w}×{h} = {vol}"

    if sub == "water_displacement":
        cap = _int_field(r, "capacity_ml")
        v1 = _int_field(r, "initial_ml")
        obj_v = _int_field(r, "object_volume_ml")
        cnt = r.get("object_count", 1)
        if isinstance(cnt, bool) or not isinstance(cnt, int) or not (1 <= cnt <= 6):
            raise ValueError(f"object_count={cnt!r} out of range [1..6]")
        if cap < 100 or cap > 2000:
            raise ValueError(f"capacity_ml={cap} out of range [100..2000]")
        if v1 <= 0 or obj_v <= 0:
            raise ValueError(f"initial_ml={v1} and object_volume_ml={obj_v} must be positive")
        v2 = v1 + obj_v * cnt
        if v2 > cap:
            raise ValueError(f"water overflow: initial_ml({v1}) + {cnt}*{obj_v} = {v2} > capacity_ml({cap})")
        ask = str(r.get("ask") or "object_volume")
        if ask == "object_volume":
            tot = obj_v * cnt
            return str(tot), f"排水法：V = V₂ - V₁ = {v2} - {v1} = {tot} mL（{tot} cm³）"
        if ask == "single_volume":
            return str(obj_v), f"总排水 {v2 - v1} mL ÷ {cnt} = {obj_v} cm³"
        if ask == "final_ml":
            return str(v2), f"投入后液面上升至 {v1} + {obj_v * cnt} = {v2} mL"
        raise ValueError(f"water_displacement invalid ask={ask!r}")

    if sub == "unit_convert":
        val = _parse_decimal(r.get("value"), "value")
        if val <= 0:
            raise ValueError(f"unit_convert value={val} must be positive")
        fu = str(r.get("from_unit") or "")
        tu = str(r.get("to_unit") or "")
        if fu not in VOLUME_UNIT_TO_CM3 or tu not in VOLUME_UNIT_TO_CM3:
            raise ValueError(f"unit_convert unknown unit {fu!r} -> {tu!r}")
        if fu == tu:
            raise ValueError(f"unit_convert from_unit and to_unit cannot be identical ({fu!r})")
        res = (val * VOLUME_UNIT_TO_CM3[fu]) / VOLUME_UNIT_TO_CM3[tu]
        return format_decimal(res), f"{format_decimal(val)} {fu} = {format_decimal(res)} {tu}"

    raise ValueError(f"unknown volume_water_lab subtype {sub!r}")


# ============================================================================
# 统一单回合校验入口（供 generator/validator.py 与单元测试调用）
# ============================================================================
def validate_geometry_sandbox_round(lesson_id: str, idx: int, mode: str, r: dict[str, Any]) -> list[str]:
    """校验单个 geometry_sandbox 回合的数学确定性与题面一致性，返回错误列表。"""
    errors: list[str] = []
    prefix = f"{lesson_id} round#{idx} ({mode})"
    if mode not in VALID_MODES:
        return [f"{prefix}: unknown mode {mode!r}"]

    try:
        if mode == "protractor_angle":
            expected, _ = solve_protractor_angle(r)
        elif mode == "area_cut_fill":
            expected, _ = solve_area_cut_fill(r)
        elif mode == "net_3d_folder":
            expected, _ = solve_net_3d_folder(r)
        elif mode == "volume_water_lab":
            expected, _ = solve_volume_water_lab(r)
        else:
            return [f"{prefix}: unsupported mode {mode!r}"]
    except Exception as exc:  # noqa: BLE001
        return [f"{prefix}: solver error: {exc}"]

    ans = str(r.get("answer") if r.get("answer") is not None else "").strip()
    if ans != expected:
        errors.append(f"{prefix}: answer={ans!r} != mathematically computed {expected!r}")

    choices = r.get("choices")
    if not isinstance(choices, list) or len(choices) < 2:
        errors.append(f"{prefix}: choices must have >=2 items")
    else:
        c_strs = [str(x).strip() for x in choices]
        if len(c_strs) != len(set(c_strs)):
            errors.append(f"{prefix}: duplicate choices {c_strs}")
        if expected not in c_strs:
            errors.append(f"{prefix}: expected answer {expected!r} not in choices={c_strs}")

    return errors
