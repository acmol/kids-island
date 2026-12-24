"""小学物理与电路动手实验室（science_lab 扩展）确定性物理验算器（#853 / #790 G-P2-02）。

严格以物理定律与控制变量方程校验 4 大小学物理实验台（G3–G5）的每轮配置与答案，
杜绝物理常识错误、矛盾选项或无解关卡：
1. thermal_states   水三态与热传递温控舱
   - water_phase        0℃ 融化/凝固相变与 100℃ 沸腾/凝结相变区间校验
   - heat_conduction    基于真实材料热导率排名的热传导/保温材质校验
   - dissolve_separate  水温+搅拌控制变量溶解速率与“溶解-过滤-蒸发”流程校验
   - air_convection     热空气上升/冷空气下沉热对流方向校验
2. circuit_bench    串并联简易电路与导体绝缘体工作台
   - series_parallel    严格判定通路/断路/短路告警、串联分压变暗与并联独立支路亮灯
   - conductor_test     严格依据导体/绝缘体物理属性表验证测试夹电路通断与分类
3. optics_sound     声光影光学与振动实验台
   - shadow_light       光沿直线传播与光源位置/高度对影长单调性校验
   - mirror_reflect     严格验证平面镜反射定律（反射角 = 入射角）与靶心/潜望镜命中角
   - prism_dispersion   白光经三棱镜临界角区间色散七色光谱校验
   - sound_string       琴弦长度/松紧决定频率音高、拨弦力度决定振幅响度校验
4. lever_mechanics  杠杆力矩平衡与简单机械台
   - lever_balance      严格校验力矩平衡方程 Σ(F1·L1) = F2·L2 有解性及省力/费力/等臂分类
   - pulley_slope       严格以 Decimal 校验定滑轮(F=G)、动滑轮(F=G/2)、滑轮组(F=G/n)、斜面(F=G·h/s)
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

LEGACY_SCIENCE_LABS = (
    "rain_cycle",
    "float_sink",
    "color_mix",
    "brush_teeth",
    "tidy_room",
    "day_night",
    "traffic_safety",
    "rainbow_prism",
    "breath_windmill",
    "ant_trail",
    "seesaw_share",
    "butterfly_life",
    "dino_dig",
    "digestion_slide",
    "rocket_eco",
)

PHYSICS_LABS = (
    "thermal_states",
    "circuit_bench",
    "optics_sound",
    "lever_mechanics",
)

ALL_SCIENCE_LABS = LEGACY_SCIENCE_LABS + PHYSICS_LABS

# 真实材料导热系数近似值（W/(m·K)），用于确定性排序与热传导仿真
MATERIAL_CONDUCTIVITY: dict[str, Decimal] = {
    "copper": Decimal("401"),     # 铜
    "aluminum": Decimal("237"),   # 铝
    "iron": Decimal("80"),        # 铁
    "glass": Decimal("1.0"),      # 玻璃
    "water": Decimal("0.6"),      # 水
    "wood": Decimal("0.15"),      # 木头
    "plastic": Decimal("0.20"),   # 塑料
    "foam": Decimal("0.035"),     # 泡沫/发泡保温层
    "wool": Decimal("0.04"),      # 棉花/毛绒保温层
}

# 常见小学科学实验材料的导电性（True = 导体, False = 绝缘体）
MATERIAL_IS_CONDUCTOR: dict[str, bool] = {
    "copper_wire": True,    # 铜丝
    "iron_nail": True,      # 铁钉
    "graphite": True,       # 铅笔芯（石墨）
    "aluminum_foil": True,  # 铝箔
    "steel_spoon": True,    # 铁勺/钢勺
    "salt_water": True,     # 浓盐水
    "eraser": False,        # 橡皮
    "dry_wood": False,      # 干木棒
    "plastic_ruler": False, # 塑料尺
    "glass_rod": False,     # 玻璃棒
    "ceramic": False,       # 陶瓷片
    "paper": False,         # 干纸片
}

DISSOLVE_STEPS_CANONICAL = ["dissolve", "filter", "evaporate"]


def format_decimal(d: Decimal) -> str:
    norm = d.normalize()
    text = format(norm, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _parse_decimal(raw: Any, field: str) -> Decimal:
    if isinstance(raw, bool) or raw is None:
        raise ValueError(f"{field} must be numeric, got {raw!r}")
    s = str(raw).strip()
    if not s:
        raise ValueError(f"{field} cannot be empty")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"{field}={raw!r} is not a valid decimal") from exc


def _int_field(r: dict[str, Any], key: str, *, lo: int | None = None, hi: int | None = None) -> int:
    val = r.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{key} must be an integer, got {val!r}")
    if lo is not None and val < lo:
        raise ValueError(f"{key}={val} < min {lo}")
    if hi is not None and val > hi:
        raise ValueError(f"{key}={val} > max {hi}")
    return val


def _check_choices(answer: str, choices: Any, field_prefix: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(choices, list) or len(choices) < 2:
        errs.append(f"{field_prefix}: choices must be a list of >=2 strings")
        return errs
    clean = [str(c) for c in choices]
    if len(clean) != len(set(clean)):
        errs.append(f"{field_prefix}: duplicate entries in choices={clean}")
    if str(answer) not in clean:
        errs.append(f"{field_prefix}: answer {answer!r} not in choices={clean}")
    return errs


# ============================================================================
# 1. thermal_states 水三态与热传递温控舱
# ============================================================================
def classify_water_state(temp_c: int | float) -> str:
    """标准大气压下水的三态物态判定（℃）。"""
    if temp_c < 0:
        return "solid"
    if temp_c == 0:
        return "melting_point"
    if temp_c < 100:
        return "liquid"
    return "gas"


def evaluate_dissolve_rate(water_temp: str, stirring: bool) -> int:
    """返回食盐溶解相对速率等级（1..4）：热水与搅拌均加快溶解。"""
    if water_temp not in ("cold", "hot"):
        raise ValueError(f"water_temp must be 'cold' or 'hot', got {water_temp!r}")
    score = 1
    if water_temp == "hot":
        score += 2
    if stirring:
        score += 1
    return score


def _validate_thermal_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "water_phase":
        try:
            init_t = _int_field(r, "init_temp_c", lo=-30, hi=130)
            t_min = _int_field(r, "target_temp_min", lo=-30, hi=130)
            t_max = _int_field(r, "target_temp_max", lo=-30, hi=130)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        if t_min > t_max:
            errs.append(f"{prefix}: target_temp_min={t_min} > target_temp_max={t_max}")
            return errs
        expected_state = str(r.get("target_state") or "")
        if expected_state not in ("solid", "melting_point", "liquid", "gas"):
            errs.append(f"{prefix}: invalid target_state {expected_state!r}")
            return errs
        # 验证区间内全部整数温度都符合 target_state（避免横跨相变点引起物理歧义）
        sample_temps = [t_min, (t_min + t_max) // 2, t_max]
        for st in sample_temps:
            actual = classify_water_state(st)
            if actual != expected_state:
                errs.append(
                    f"{prefix}: temp={st}°C has physical state {actual!r} != target_state {expected_state!r}"
                )
                break
        if init_t >= t_min and init_t <= t_max:
            errs.append(f"{prefix}: init_temp_c={init_t} already inside target [{t_min}, {t_max}]")
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    if sub == "heat_conduction":
        mats = r.get("materials") or []
        if not isinstance(mats, list) or len(mats) < 2:
            return [f"{prefix}: heat_conduction requires >=2 materials"]
        for m in mats:
            if m not in MATERIAL_CONDUCTIVITY:
                errs.append(f"{prefix}: unknown material {m!r}")
        if errs:
            return errs
        if len(set(mats)) != len(mats):
            errs.append(f"{prefix}: duplicate materials {mats}")
        goal = str(r.get("goal") or "")
        if goal not in ("fastest_conductor", "best_insulator"):
            return [f"{prefix}: heat_conduction goal must be 'fastest_conductor' or 'best_insulator'"]
        expected_mat = (
            max(mats, key=lambda m: MATERIAL_CONDUCTIVITY[m])
            if goal == "fastest_conductor"
            else min(mats, key=lambda m: MATERIAL_CONDUCTIVITY[m])
        )
        ans_mat = str(r.get("expected_material") or "")
        if ans_mat != expected_mat:
            errs.append(
                f"{prefix}: heat_conduction expected_material={ans_mat!r} != physics {expected_mat!r} for {mats}"
            )
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    if sub == "dissolve_separate":
        task = str(r.get("task") or "")
        if task == "speed_control":
            wt = str(r.get("target_water_temp") or "")
            st = r.get("target_stirring")
            if wt not in ("cold", "hot") or not isinstance(st, bool):
                return [f"{prefix}: speed_control requires target_water_temp in (cold,hot) and bool target_stirring"]
            rate = evaluate_dissolve_rate(wt, st)
            goal = str(r.get("goal") or "fastest")
            if goal == "fastest" and rate != 4:
                errs.append(f"{prefix}: fastest dissolve requires hot+stirring (rate=4), got {wt}/{st} (rate={rate})")
            elif goal == "slowest" and rate != 1:
                errs.append(f"{prefix}: slowest dissolve requires cold+no_stirring (rate=1), got {wt}/{st} (rate={rate})")
        elif task == "separate_steps":
            seq = list(r.get("expected_sequence") or [])
            if seq != DISSOLVE_STEPS_CANONICAL:
                errs.append(f"{prefix}: separate_steps expected_sequence={seq} != {DISSOLVE_STEPS_CANONICAL}")
        else:
            return [f"{prefix}: dissolve_separate unknown task {task!r}"]
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    if sub == "air_convection":
        heat_side = str(r.get("heat_side") or "")
        if heat_side not in ("left", "right", "bottom"):
            return [f"{prefix}: air_convection heat_side must be left/right/bottom, got {heat_side!r}"]
        expected_flow = str(r.get("expected_flow") or "")
        if expected_flow != "hot_up_cold_down":
            errs.append(f"{prefix}: air_convection violates physics: expected_flow must be 'hot_up_cold_down'")
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    return [f"{prefix}: thermal_states unknown subtype {sub!r}"]


# ============================================================================
# 2. circuit_bench 串并联简易电路与导体绝缘体工作台
# ============================================================================
def evaluate_circuit(
    *,
    topology: str,
    batteries: int,
    main_switch: bool,
    branch1_switch: bool = True,
    branch2_switch: bool = True,
    bulb1_present: bool = True,
    bulb2_present: bool = True,
    short_wire: bool = False,
) -> dict[str, Any]:
    """确定性小学直流电路仿真引擎。

    物理模型：
    - 电源：batteries ∈ {1, 2}，每节 1.5V；
    - short_wire=True 且 main_switch=True（电源正负极直连无负载）→ 短路告警（short_circuit），灯泡熄灭且电源过热；
    - topology == "single"：单灯闭合回路（依赖 main_switch 与 bulb1_present）；
    - topology == "series"：双灯串联（任一灯断开或主开关断开则全灭；闭合时两灯分压变暗 dim，2节电池时为 medium）；
    - topology == "parallel"：双灯并联（主开关闭合时，支路1与支路2独立受 branch1_switch/branch2_switch 控制，亮灯为 bright）。
    """
    if topology not in ("single", "series", "parallel"):
        raise ValueError(f"unknown topology {topology!r}")
    if isinstance(batteries, bool) or not isinstance(batteries, int) or batteries not in (1, 2):
        raise ValueError(f"batteries must be 1 or 2, got {batteries!r}")

    voltage = Decimal("1.5") * batteries
    if short_wire and main_switch:
        return {
            "state": "short_circuit",
            "voltage_v": format_decimal(voltage),
            "bulb1": "off",
            "bulb2": "off",
            "lit_count": 0,
            "hazard": True,
        }

    if not main_switch:
        return {
            "state": "open",
            "voltage_v": format_decimal(voltage),
            "bulb1": "off",
            "bulb2": "off",
            "lit_count": 0,
            "hazard": False,
        }

    if topology == "single":
        if bulb1_present:
            b1 = "bright" if batteries >= 2 else "normal"
            return {"state": "closed", "voltage_v": format_decimal(voltage), "bulb1": b1, "bulb2": "off", "lit_count": 1, "hazard": False}
        return {"state": "open", "voltage_v": format_decimal(voltage), "bulb1": "off", "bulb2": "off", "lit_count": 0, "hazard": False}

    if topology == "series":
        if bulb1_present and bulb2_present and branch1_switch and branch2_switch:
            lvl = "normal" if batteries >= 2 else "dim"
            return {"state": "closed", "voltage_v": format_decimal(voltage), "bulb1": lvl, "bulb2": lvl, "lit_count": 2, "hazard": False}
        return {"state": "open", "voltage_v": format_decimal(voltage), "bulb1": "off", "bulb2": "off", "lit_count": 0, "hazard": False}

    # parallel
    b1_on = bulb1_present and branch1_switch
    b2_on = bulb2_present and branch2_switch
    lvl = "bright"
    b1 = lvl if b1_on else "off"
    b2 = lvl if b2_on else "off"
    lit = (1 if b1_on else 0) + (1 if b2_on else 0)
    return {
        "state": "closed" if lit > 0 else "open",
        "voltage_v": format_decimal(voltage),
        "bulb1": b1,
        "bulb2": b2,
        "lit_count": lit,
        "hazard": False,
    }


def _validate_circuit_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "series_parallel":
        target_cfg = r.get("target_config")
        if not isinstance(target_cfg, dict):
            return [f"{prefix}: series_parallel requires dict target_config"]
        try:
            sim = evaluate_circuit(
                topology=str(target_cfg.get("topology") or ""),
                batteries=int(target_cfg.get("batteries", 1)),
                main_switch=bool(target_cfg.get("main_switch", True)),
                branch1_switch=bool(target_cfg.get("branch1_switch", True)),
                branch2_switch=bool(target_cfg.get("branch2_switch", True)),
                bulb1_present=bool(target_cfg.get("bulb1_present", True)),
                bulb2_present=bool(target_cfg.get("bulb2_present", True)),
                short_wire=bool(target_cfg.get("short_wire", False)),
            )
        except Exception as e:  # noqa: BLE001
            return [f"{prefix}: invalid target_config: {e}"]

        exp_state = str(r.get("expected_state") or "")
        if exp_state != sim["state"]:
            errs.append(f"{prefix}: expected_state={exp_state!r} != simulated {sim['state']!r}")
        if "expected_lit_count" in r and int(r["expected_lit_count"]) != sim["lit_count"]:
            errs.append(f"{prefix}: expected_lit_count={r['expected_lit_count']} != simulated {sim['lit_count']}")
        if "expected_bulb1" in r and str(r["expected_bulb1"]) != sim["bulb1"]:
            errs.append(f"{prefix}: expected_bulb1={r['expected_bulb1']!r} != simulated {sim['bulb1']!r}")
        if "expected_bulb2" in r and str(r["expected_bulb2"]) != sim["bulb2"]:
            errs.append(f"{prefix}: expected_bulb2={r['expected_bulb2']!r} != simulated {sim['bulb2']!r}")

        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    if sub == "conductor_test":
        items = r.get("items") or []
        if not isinstance(items, list) or len(items) < 3:
            return [f"{prefix}: conductor_test requires >=3 items"]
        for it in items:
            if it not in MATERIAL_IS_CONDUCTOR:
                errs.append(f"{prefix}: unknown test material {it!r}")
        if errs:
            return errs
        if len(set(items)) != len(items):
            errs.append(f"{prefix}: duplicate items {items}")
        goal = str(r.get("goal") or "")
        if goal not in ("find_conductors", "find_insulators"):
            return [f"{prefix}: conductor_test goal must be 'find_conductors' or 'find_insulators'"]
        want_cond = goal == "find_conductors"
        physics_expected = sorted(it for it in items if MATERIAL_IS_CONDUCTOR[it] is want_cond)
        if not physics_expected or len(physics_expected) == len(items):
            errs.append(f"{prefix}: conductor_test items must contain both conductors and insulators: {items}")
        declared = sorted(str(x) for x in (r.get("expected_items") or []))
        if declared != physics_expected:
            errs.append(f"{prefix}: expected_items={declared} != physics {physics_expected}")
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    return [f"{prefix}: circuit_bench unknown subtype {sub!r}"]


# ============================================================================
# 3. optics_sound 声光影光学与振动实验台
# ============================================================================
def compute_reflection_angle(incident_deg: int) -> int:
    """反射定律：反射角严格等于入射角（0° < θ < 90°）。"""
    if isinstance(incident_deg, bool) or not isinstance(incident_deg, int) or not (5 <= incident_deg <= 85):
        raise ValueError(f"incident_deg={incident_deg!r} out of [5..85]")
    return incident_deg


def compute_shadow_length(light_elevation_deg: int, object_height: int) -> Decimal:
    """近似影子长度计算（光源仰角越大影子越短，正上方 90° 影子为 0）。"""
    if not (15 <= light_elevation_deg <= 90):
        raise ValueError(f"light_elevation_deg={light_elevation_deg!r} out of [15..90]")
    if object_height <= 0:
        raise ValueError(f"object_height={object_height!r} must be > 0")
    import math
    if light_elevation_deg == 90:
        return Decimal("0")
    val = object_height / math.tan(math.radians(light_elevation_deg))
    return Decimal(str(round(val, 2)))


def evaluate_string_sound(length_level: str, tension_level: str, pluck_force: str) -> dict[str, Any]:
    """琴弦振动频率(音高)与振幅(响度)确定性物理模型。

    f ∝ sqrt(T) / L：
    - length_level: "short"(+2) | "medium"(+1) | "long"(+0)
    - tension_level: "tight"(+2) | "medium"(+1) | "loose"(+0)
    - pitch_score ∈ [0..4] → low(0..1) / mid(2) / high(3..4)
    - pluck_force: "soft" → quiet, "medium" → medium, "strong" → loud
    """
    len_map = {"long": 0, "medium": 1, "short": 2}
    ten_map = {"loose": 0, "medium": 1, "tight": 2}
    amp_map = {"soft": "quiet", "medium": "medium", "strong": "loud"}
    if length_level not in len_map:
        raise ValueError(f"invalid length_level {length_level!r}")
    if tension_level not in ten_map:
        raise ValueError(f"invalid tension_level {tension_level!r}")
    if pluck_force not in amp_map:
        raise ValueError(f"invalid pluck_force {pluck_force!r}")
    score = len_map[length_level] + ten_map[tension_level]
    pitch = "high" if score >= 3 else ("mid" if score == 2 else "low")
    freq_hz = 220 + score * 95
    return {"pitch": pitch, "pitch_score": score, "freq_hz": freq_hz, "loudness": amp_map[pluck_force]}


def _validate_optics_sound_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "shadow_light":
        try:
            init_el = _int_field(r, "init_elevation_deg", lo=15, hi=90)
            t_min = _int_field(r, "target_elevation_min", lo=15, hi=90)
            t_max = _int_field(r, "target_elevation_max", lo=15, hi=90)
            obj_h = _int_field(r, "object_height", lo=10, hi=100)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        if t_min > t_max:
            errs.append(f"{prefix}: target_elevation_min={t_min} > target_elevation_max={t_max}")
        if t_min <= init_el <= t_max:
            errs.append(f"{prefix}: init_elevation_deg={init_el} already inside target [{t_min}, {t_max}]")
        goal = str(r.get("shadow_goal") or "")
        if goal not in ("longer", "shorter"):
            errs.append(f"{prefix}: shadow_goal must be 'longer' or 'shorter'")
        else:
            init_len = compute_shadow_length(init_el, obj_h)
            mid_len = compute_shadow_length((t_min + t_max) // 2, obj_h)
            if goal == "longer" and not (mid_len > init_len):
                errs.append(f"{prefix}: shadow_goal='longer' violates geometry (init_len={init_len}, target_len={mid_len})")
            if goal == "shorter" and not (mid_len < init_len):
                errs.append(f"{prefix}: shadow_goal='shorter' violates geometry (init_len={init_len}, target_len={mid_len})")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "mirror_reflect":
        try:
            inc = _int_field(r, "incident_deg", lo=10, hi=80)
            exp_ref = _int_field(r, "expected_reflected_deg", lo=10, hi=80)
            target_mirror = _int_field(r, "target_mirror_deg", lo=0, hi=180)
            init_mirror = _int_field(r, "init_mirror_deg", lo=0, hi=180)
            tol = _int_field(r, "tolerance_deg", lo=1, hi=15)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        phys_ref = compute_reflection_angle(inc)
        if exp_ref != phys_ref:
            errs.append(f"{prefix}: reflection law violated: expected_reflected_deg={exp_ref} != incident_deg={phys_ref}")
        if abs(init_mirror - target_mirror) <= tol:
            errs.append(f"{prefix}: init_mirror_deg={init_mirror} already within tolerance {tol} of target {target_mirror}")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "prism_dispersion":
        try:
            init_ang = _int_field(r, "init_prism_deg", lo=0, hi=90)
            t_min = _int_field(r, "target_prism_min", lo=15, hi=75)
            t_max = _int_field(r, "target_prism_max", lo=15, hi=75)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        if t_min > t_max:
            errs.append(f"{prefix}: target_prism_min={t_min} > target_prism_max={t_max}")
        if t_min <= init_ang <= t_max:
            errs.append(f"{prefix}: init_prism_deg={init_ang} already in dispersion band [{t_min}, {t_max}]")
        if r.get("require_white_light") is not True:
            errs.append(f"{prefix}: prism_dispersion must set require_white_light=true")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "sound_string":
        t_len = str(r.get("target_length") or "")
        t_ten = str(r.get("target_tension") or "")
        t_force = str(r.get("target_force") or "")
        try:
            res = evaluate_string_sound(t_len, t_ten, t_force)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        exp_pitch = str(r.get("expected_pitch") or "")
        exp_loud = str(r.get("expected_loudness") or "")
        if exp_pitch != res["pitch"]:
            errs.append(f"{prefix}: expected_pitch={exp_pitch!r} != physics {res['pitch']!r} for ({t_len},{t_ten})")
        if exp_loud != res["loudness"]:
            errs.append(f"{prefix}: expected_loudness={exp_loud!r} != physics {res['loudness']!r} for force={t_force!r}")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    return [f"{prefix}: optics_sound unknown subtype {sub!r}"]


# ============================================================================
# 4. lever_mechanics 杠杆力矩平衡与简单机械台
# ============================================================================
def compute_torque(loads: list[dict[str, int]]) -> int:
    """计算杠杆一侧的总力矩 Σ(weights × pos)。"""
    if not isinstance(loads, list) or not loads:
        raise ValueError("loads must be a non-empty list")
    total = 0
    for item in loads:
        if not isinstance(item, dict):
            raise ValueError(f"load item must be dict, got {item!r}")
        pos = _int_field(item, "pos", lo=1, hi=6)
        w = _int_field(item, "weights", lo=1, hi=8)
        total += pos * w
    return total


def classify_lever(effort_arm: int, load_arm: int) -> str:
    """按动力臂与阻力臂大小判定杠杆类型。"""
    if effort_arm > load_arm:
        return "省力杠杆"
    if effort_arm < load_arm:
        return "费力杠杆"
    return "等臂杠杆"


def compute_machine_force(
    *,
    machine_type: str,
    weight_n: Decimal,
    rope_strands: int = 1,
    slope_height: Decimal | None = None,
    slope_length: Decimal | None = None,
) -> Decimal:
    """计算理想简单机械所需拉力（N）：
    - direct: F = G
    - fixed_pulley: F = G (改方向不省力)
    - movable_pulley: F = G / 2
    - pulley_block: F = G / n (n >= 2)
    - inclined_plane: F = G * h / s (0 < h < s)
    """
    if weight_n <= 0:
        raise ValueError(f"weight_n={weight_n} must be > 0")
    if machine_type in ("direct", "fixed_pulley"):
        return weight_n
    if machine_type == "movable_pulley":
        return weight_n / Decimal("2")
    if machine_type == "pulley_block":
        if rope_strands < 2 or rope_strands > 6:
            raise ValueError(f"pulley_block rope_strands={rope_strands} out of [2..6]")
        return weight_n / Decimal(str(rope_strands))
    if machine_type == "inclined_plane":
        if slope_height is None or slope_length is None or slope_height <= 0 or slope_length <= slope_height:
            raise ValueError(f"inclined_plane requires 0 < slope_height ({slope_height}) < slope_length ({slope_length})")
        return (weight_n * slope_height) / slope_length
    raise ValueError(f"unknown machine_type {machine_type!r}")


def _validate_lever_mechanics_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "lever_balance":
        left_loads = r.get("left_loads") or []
        try:
            left_torque = compute_torque(left_loads)
            sol_pos = _int_field(r, "solution_pos", lo=1, hi=6)
            sol_w = _int_field(r, "solution_weights", lo=1, hi=8)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        right_torque = sol_pos * sol_w
        if right_torque != left_torque:
            errs.append(
                f"{prefix}: lever torque mismatch: left={left_torque} != right({sol_pos}*{sol_w}={right_torque})"
            )
        if "fixed_right_pos" in r and r["fixed_right_pos"] is not None:
            try:
                fpos = _int_field(r, "fixed_right_pos", lo=1, hi=6)
            except ValueError as e:
                errs.append(f"{prefix}: {e}")
            else:
                if fpos != sol_pos:
                    errs.append(f"{prefix}: fixed_right_pos={fpos} != solution_pos={sol_pos}")
                if left_torque % fpos != 0:
                    errs.append(f"{prefix}: left_torque={left_torque} not divisible by fixed_right_pos={fpos}")
        if "lever_type" in r and r["lever_type"] is not None:
            # 仅当左侧单挂点时严格核对动力臂(右侧 sol_pos)与阻力臂(左侧 pos)分类
            if len(left_loads) == 1:
                expected_kind = classify_lever(sol_pos, int(left_loads[0]["pos"]))
                if str(r["lever_type"]) != expected_kind:
                    errs.append(
                        f"{prefix}: lever_type={r['lever_type']!r} != physics {expected_kind!r} "
                        f"(effort_arm={sol_pos}, load_arm={left_loads[0]['pos']})"
                    )
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    if sub == "pulley_slope":
        mtype = str(r.get("target_machine") or "")
        try:
            weight_n = _parse_decimal(r.get("weight_n"), "weight_n")
            strands = int(r.get("rope_strands", 2 if mtype == "movable_pulley" else 1))
            sh = _parse_decimal(r["slope_height"], "slope_height") if r.get("slope_height") is not None else None
            sl = _parse_decimal(r["slope_length"], "slope_length") if r.get("slope_length") is not None else None
            force_n = compute_machine_force(
                machine_type=mtype,
                weight_n=weight_n,
                rope_strands=strands,
                slope_height=sh,
                slope_length=sl,
            )
        except Exception as e:  # noqa: BLE001
            return [f"{prefix}: {e}"]
        exp_force_str = format_decimal(force_n)
        declared_force = format_decimal(_parse_decimal(r.get("expected_force_n"), "expected_force_n"))
        if declared_force != exp_force_str:
            errs.append(
                f"{prefix}: expected_force_n={declared_force} != physics {exp_force_str} for {mtype} (G={weight_n})"
            )
        ans = str(r.get("answer") or "")
        errs.extend(_check_choices(ans, r.get("choices"), prefix))
        return errs

    return [f"{prefix}: lever_mechanics unknown subtype {sub!r}"]


def validate_physics_lab_args(lesson_id: str, args: dict[str, Any]) -> list[str]:
    """校验 science_lab 参数（旧版 15 种零破坏放行；4 大物理实验台与 4 大生命地宇工程实验台严格验算）。"""
    from .life_earth_lab_solver import LIFE_EARTH_LABS, validate_life_earth_lab_args

    lab = str(args.get("lab") or "")
    if lab in LEGACY_SCIENCE_LABS:
        return []
    if lab in LIFE_EARTH_LABS:
        return validate_life_earth_lab_args(lesson_id, args)
    if lab not in PHYSICS_LABS:
        return [f"{lesson_id}: unknown science_lab lab={lab!r}"]

    rounds = args.get("rounds")
    if not isinstance(rounds, list) or len(rounds) < 1:
        return [f"{lesson_id}: science_lab physics mode {lab!r} requires non-empty rounds"]

    errors: list[str] = []
    for idx, r in enumerate(rounds, 1):
        prefix = f"{lesson_id} round#{idx} ({lab})"
        if not isinstance(r, dict):
            errors.append(f"{prefix}: round must be an object")
            continue
        if not str(r.get("prompt") or "").strip():
            errors.append(f"{prefix}: missing non-empty prompt")
        if lab == "thermal_states":
            errors.extend(_validate_thermal_round(prefix, r))
        elif lab == "circuit_bench":
            errors.extend(_validate_circuit_round(prefix, r))
        elif lab == "optics_sound":
            errors.extend(_validate_optics_sound_round(prefix, r))
        elif lab == "lever_mechanics":
            errors.extend(_validate_lever_mechanics_round(prefix, r))
    return errors
