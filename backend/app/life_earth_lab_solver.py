"""生命科学、地球宇宙与工程迭代实验室（science_lab 扩展）确定性科学验算器（#857 / #790 G-P2-03）。

严格以生物学、地球天文学、矿物土壤学与工程力学/热学/过滤规律校验 4 大实验室（G2–G5）的每轮配置与答案，
杜绝科学常识错误、无解工程约束或选项自相矛盾：
1. plant_eco_lab       植物生长、磁极探究与生态食物网实验室
   - plant_growth        水分/阳光/温度控制变量种子发芽与光合作用生长 + 植物六大器官功能
   - magnet_explore      磁铁同极相斥/异极相吸物理定律 + 铁镍铁磁性材料辨识
   - food_web            食物链营养级与能量流向（生产者→消费者）+ 物种扰动生态连锁波动仿真
2. body_lifecycle_lab  人体器官系统与生命周期图谱台
   - human_system        消化/呼吸（含膈肌升降）/血液循环严格解剖顺序 + 平衡膳食营养宝塔配比
   - animal_lifecycle    完全变态（有蛹期）/不完全变态（无蛹期）/两栖/卵生/胎生哺乳生命周期严格排序
3. astro_earth_lab     月相三球仪、岩石土壤与地球水循环/地貌演化舱
   - moon_orrery         日地月三球公转角→8大月相几何映射 + 日食/月食三球共线条件 + 23.5°四季成因
   - water_landform      水循环四环节（蒸发→凝结→降水→径流）+ 坡度植被流水侵蚀/内外力地貌演化
   - rock_soil           莫氏硬度划痕不等式与条痕色 + 沙质土>壤土>黏质土严格渗水速率排序
4. eng_iter_lab        工程结构承重、净水过滤与保温杯原型迭代工坊
   - bridge_truss        平板/拱形/三角形桁架 × 材料强度 × 三角斜撑承重与预算双约束 + 必经迭代闭环
   - water_filter        由粗到细分层过滤（小石子→粗砂→细沙/活性炭→脱脂棉）浊度/除味/防堵塞闭环
   - thermos_proto       外壳/夹层/密封盖传热散热30分钟降温曲线 + 成本预算约束 + 必经迭代闭环
"""
from __future__ import annotations

from typing import Any

LIFE_EARTH_LABS = (
    "plant_eco_lab",
    "body_lifecycle_lab",
    "astro_earth_lab",
    "eng_iter_lab",
)

# ============================================================================
# 1. plant_eco_lab 植物生长、磁极与食物网模型
# ============================================================================
PLANT_ORGANS: dict[str, str] = {
    "root": "吸收水分与无机盐、固定植株",
    "stem": "支撑植株并输导水分与养分",
    "leaf": "进行光合作用制造养分并蒸腾散热",
    "flower": "开花传粉孕育果实和种子",
    "fruit": "保护种子并帮助种子传播",
    "seed": "储存胚与营养、发芽长成新植株",
}

MAGNETIC_MATERIALS: dict[str, bool] = {
    "iron_nail": True,      # 铁钉（铁磁）
    "steel_clip": True,     # 钢回形针（铁磁）
    "nickel_coin": True,    # 镍币（铁磁）
    "copper_wire": False,   # 铜丝（非铁磁）
    "aluminum_can": False,  # 铝罐（非铁磁）
    "wood_block": False,    # 木块（非铁磁）
    "plastic_cap": False,   # 塑料盖（非铁磁）
    "glass_marble": False,  # 玻璃珠（非铁磁）
}

# 物种营养级: 0=生产者, 1=初级消费者, 2=次级消费者, 3=三级消费者, -1=分解者
SPECIES_CATALOG: dict[str, dict[str, Any]] = {
    "grass": {"name": "青草", "level": 0},
    "algae": {"name": "水藻", "level": 0},
    "crop": {"name": "水稻", "level": 0},
    "rabbit": {"name": "野兔", "level": 1},
    "locust": {"name": "蝗虫", "level": 1},
    "deer": {"name": "梅花鹿", "level": 1},
    "shrimp": {"name": "小虾", "level": 1},
    "mouse": {"name": "田鼠", "level": 1},
    "fox": {"name": "狐狸", "level": 2},
    "frog": {"name": "青蛙", "level": 2},
    "bird": {"name": "食虫鸟", "level": 2},
    "fish": {"name": "小鱼", "level": 2},
    "wolf": {"name": "灰狼", "level": 2},
    "snake": {"name": "青蛇", "level": 2},
    "eagle": {"name": "老鹰", "level": 3},
    "heron": {"name": "白鹭", "level": 3},
    "decomposer": {"name": "细菌与蘑菇", "level": -1},
}

# 合法能量流向边 (被吃者 -> 捕食者)
VALID_FOOD_EDGES: set[tuple[str, str]] = {
    ("grass", "rabbit"),
    ("grass", "locust"),
    ("grass", "deer"),
    ("grass", "mouse"),
    ("crop", "locust"),
    ("crop", "mouse"),
    ("algae", "shrimp"),
    ("algae", "fish"),
    ("rabbit", "fox"),
    ("rabbit", "wolf"),
    ("rabbit", "eagle"),
    ("deer", "wolf"),
    ("locust", "frog"),
    ("locust", "bird"),
    ("mouse", "snake"),
    ("mouse", "fox"),
    ("mouse", "eagle"),
    ("shrimp", "fish"),
    ("fish", "heron"),
    ("frog", "snake"),
    ("frog", "heron"),
    ("bird", "eagle"),
    ("fox", "eagle"),
    ("snake", "eagle"),
}


def evaluate_plant_growth(water: str, light: str, temp: str, stage: str = "photosynthesis") -> str:
    """确定性植物生长控制变量判定。"""
    if water not in ("dry", "proper", "flood"):
        raise ValueError(f"invalid water={water!r}")
    if light not in ("dark", "sun"):
        raise ValueError(f"invalid light={light!r}")
    if temp not in ("cold", "warm", "hot"):
        raise ValueError(f"invalid temp={temp!r}")
    if stage not in ("germinate", "photosynthesis", "bloom"):
        raise ValueError(f"invalid stage={stage!r}")

    if temp == "cold":
        return "frozen"
    if temp == "hot":
        return "scorched"
    if water == "dry":
        return "dormant" if stage == "germinate" else "wilted"
    if water == "flood":
        return "rot"
    # water == "proper" and temp == "warm"
    if stage == "germinate":
        # 种子发芽必需水分、适宜温度与空气，暗处也可发芽
        return "sprouted"
    if light == "dark":
        return "etiolated"  # 缺光黄化，无法正常光合作用
    return "thriving"


def evaluate_magnet_poles(left_pole: str, right_pole: str) -> str:
    """同极相斥、异极相吸确定性判定。"""
    if left_pole not in ("N", "S") or right_pole not in ("N", "S"):
        raise ValueError(f"poles must be N or S, got {left_pole!r}, {right_pole!r}")
    return "repel" if left_pole == right_pole else "attract"


def evaluate_food_web_perturbation(
    edges: list[tuple[str, str]],
    target_species: str,
    action: str,
) -> dict[str, str]:
    """确定性食物网短期生态扰动预测（移走/骤减某物种对直接关联物种的影响）。

    返回 species -> 'increase' | 'decrease' | 'collapse' | 'stable'
    """
    if action not in ("remove", "increase"):
        raise ValueError(f"invalid action={action!r}")
    species_set: set[str] = set()
    for u, v in edges:
        species_set.add(u)
        species_set.add(v)
    if target_species not in species_set:
        raise ValueError(f"target_species {target_species!r} not in food web")

    effects: dict[str, str] = {sp: "stable" for sp in species_set}
    level = SPECIES_CATALOG.get(target_species, {}).get("level")

    if action == "remove":
        effects[target_species] = "decrease"
        if level == 0:
            # 移走生产者：整个食物网失去能量源头，所有消费者减少/崩溃
            for sp in species_set:
                if sp != target_species and SPECIES_CATALOG.get(sp, {}).get("level", 0) > 0:
                    effects[sp] = "decrease"
            return effects
        # 移走消费者：其直接猎物因天敌减少而短期上升；以它为唯一食源的捕食者下降
        direct_prey = [u for (u, v) in edges if v == target_species]
        direct_pred = [v for (u, v) in edges if u == target_species]
        for p in direct_prey:
            effects[p] = "increase"
        for pr in direct_pred:
            effects[pr] = "decrease"
        return effects

    # action == "increase"
    effects[target_species] = "increase"
    direct_prey = [u for (u, v) in edges if v == target_species]
    direct_pred = [v for (u, v) in edges if u == target_species]
    for p in direct_prey:
        effects[p] = "decrease"
    for pr in direct_pred:
        effects[pr] = "increase"
    return effects


# ============================================================================
# 2. body_lifecycle_lab 人体系统与动物生命周期模型
# ============================================================================
HUMAN_SYSTEM_PATHS: dict[str, list[str]] = {
    "digestion": ["mouth", "esophagus", "stomach", "small_intestine", "large_intestine"],
    "respiration": ["nose", "trachea", "bronchi", "alveoli"],
    "circulation": ["heart", "artery", "capillary", "vein"],
}

ANIMAL_LIFECYCLES: dict[str, dict[str, Any]] = {
    "silkworm": {
        "name": "家蚕",
        "kind": "complete_metamorphosis",
        "stages": ["egg", "larva", "pupa", "adult"],
    },
    "butterfly": {
        "name": "蝴蝶",
        "kind": "complete_metamorphosis",
        "stages": ["egg", "larva", "pupa", "adult"],
    },
    "locust": {
        "name": "蝗虫",
        "kind": "incomplete_metamorphosis",
        "stages": ["egg", "nymph", "adult"],
    },
    "frog": {
        "name": "青蛙",
        "kind": "amphibian_metamorphosis",
        "stages": ["egg", "tadpole", "froglet", "adult_frog"],
    },
    "chicken": {
        "name": "小鸡（鸟类）",
        "kind": "oviparous",
        "stages": ["egg", "chick", "adult_bird"],
    },
    "cat": {
        "name": "小猫（哺乳类）",
        "kind": "viviparous",
        "stages": ["newborn", "juvenile", "adult_mammal"],
    },
}


def evaluate_nutrition_plate(grain: int, veggie: int, protein: int, oil_sugar: int) -> dict[str, Any]:
    """中国居民平衡膳食宝塔餐盘确定性评估（份数均为 0..5）。

    均衡标准：谷薯主食 2..4 份，蔬果 2..4 份，鱼禽蛋豆奶蛋白 1..3 份，油盐糖 0..1 份，总份数 6..10。
    """
    for k, v in (("grain", grain), ("veggie", veggie), ("protein", protein), ("oil_sugar", oil_sugar)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > 5:
            raise ValueError(f"{k} must be int 0..5, got {v!r}")
    issues: list[str] = []
    if grain < 2:
        issues.append("主食谷薯偏少，能量不足")
    elif grain > 4:
        issues.append("主食过多，占比失衡")
    if veggie < 2:
        issues.append("蔬菜水果偏少，缺少维生素与膳食纤维")
    if protein < 1:
        issues.append("优质蛋白不足，不利于长高长壮")
    elif protein > 3:
        issues.append("肉蛋蛋白过多，消化负担重")
    if oil_sugar > 1:
        issues.append("高油高糖过多，易致蛀牙与肥胖")
    balanced = len(issues) == 0
    return {"balanced": balanced, "issues": issues, "total": grain + veggie + protein + oil_sugar}


# ============================================================================
# 3. astro_earth_lab 月相三球仪、岩石土壤与水循环/地貌模型
# ============================================================================
def classify_moon_phase(angle_deg: int) -> str:
    """将月球相对日-地连线的公转角度（0..360°）确定性映射为 8 大月相。

    约定：0° = 月球位于太阳与地球之间（新月/初一），逆时针公转 90° = 上弦月（初七八），
    180° = 满月（十五十六），270° = 下弦月（廿二三）。
    """
    if isinstance(angle_deg, bool) or not isinstance(angle_deg, int):
        raise ValueError(f"angle_deg must be int, got {angle_deg!r}")
    a = angle_deg % 360
    if a < 23 or a >= 338:
        return "new_moon"
    if a < 68:
        return "waxing_crescent"
    if a < 113:
        return "first_quarter"
    if a < 158:
        return "waxing_gibbous"
    if a < 203:
        return "full_moon"
    if a < 248:
        return "waning_gibbous"
    if a < 293:
        return "last_quarter"
    return "waning_crescent"


def classify_eclipse(angle_deg: int, aligned: bool) -> str:
    """日食与月食严格几何共线判定。"""
    if not aligned:
        return "none"
    a = angle_deg % 360
    if a <= 10 or a >= 350:
        return "solar_eclipse"   # 日-月-地一线，月球影锥落到地球
    if 170 <= a <= 190:
        return "lunar_eclipse"   # 日-地-月一线，月球进入地球本影
    return "none"


SEASON_NORTH_HEMISPHERE: dict[str, dict[str, str]] = {
    "spring": {"subsolar": "equator", "day_length": "equal", "label": "春分"},
    "summer": {"subsolar": "tropic_of_cancer", "day_length": "long_day", "label": "夏至"},
    "autumn": {"subsolar": "equator", "day_length": "equal", "label": "秋分"},
    "winter": {"subsolar": "tropic_of_capricorn", "day_length": "short_day", "label": "冬至"},
}

WATER_CYCLE_CANONICAL = ["evaporation", "condensation", "precipitation", "runoff"]

# 莫氏硬度与条痕特征表
MINERAL_SPECS: dict[str, dict[str, Any]] = {
    "talc": {"name": "滑石", "mohs": 1.0, "streak": "白色", "luster": "珍珠光泽"},
    "gypsum": {"name": "石膏", "mohs": 2.0, "streak": "白色", "luster": "玻璃/丝绢光泽"},
    "calcite": {"name": "方解石", "mohs": 3.0, "streak": "白色", "luster": "玻璃光泽"},
    "hematite": {"name": "赤铁矿", "mohs": 5.5, "streak": "樱红色", "luster": "金属/半金属光泽"},
    "feldspar": {"name": "长石", "mohs": 6.0, "streak": "白色", "luster": "玻璃光泽"},
    "pyrite": {"name": "黄铁矿", "mohs": 6.5, "streak": "绿黑色", "luster": "金属光泽"},
    "quartz": {"name": "石英", "mohs": 7.0, "streak": "白色", "luster": "玻璃光泽"},
}

SCRATCH_TOOLS: dict[str, float] = {
    "fingernail": 2.5,   # 指甲
    "copper_coin": 3.5,  # 铜钥匙/铜币
    "steel_knife": 5.5,  # 钢小刀
}

# 土壤渗水性排名（ml/min，严格满足 sandy > loam > clay）
SOIL_PERCOLATION: dict[str, dict[str, Any]] = {
    "sandy": {"name": "沙质土", "drain_ml": 82, "retain_ml": 18, "rank": 1},
    "loam": {"name": "壤土", "drain_ml": 54, "retain_ml": 46, "rank": 2},
    "clay": {"name": "黏质土", "drain_ml": 20, "retain_ml": 80, "rank": 3},
}


def can_tool_scratch_mineral(tool: str, mineral: str) -> bool:
    """莫氏硬度判定：测试工具硬度 >= 矿物硬度才能刻出划痕。"""
    if tool not in SCRATCH_TOOLS:
        raise ValueError(f"unknown scratch tool {tool!r}")
    if mineral not in MINERAL_SPECS:
        raise ValueError(f"unknown mineral {mineral!r}")
    return SCRATCH_TOOLS[tool] >= float(MINERAL_SPECS[mineral]["mohs"])


def evaluate_erosion_level(slope: str, vegetation: str, rain: str) -> str:
    """流水侵蚀水土流失强度确定性评估。"""
    if slope not in ("gentle", "steep"):
        raise ValueError(f"invalid slope {slope!r}")
    if vegetation not in ("bare", "forest"):
        raise ValueError(f"invalid vegetation {vegetation!r}")
    if rain not in ("light", "heavy"):
        raise ValueError(f"invalid rain {rain!r}")
    score = (2 if slope == "steep" else 0) + (2 if vegetation == "bare" else 0) + (2 if rain == "heavy" else 0)
    if score >= 5:
        return "severe"
    if score >= 2:
        return "moderate"
    return "minimal"


# ============================================================================
# 4. eng_iter_lab 工程结构承重、净水过滤与保温杯原型迭代模型
# ============================================================================
BRIDGE_STRUCTURE_MULT: dict[str, float] = {"flat": 1.0, "arch": 2.0, "truss": 2.6}
BRIDGE_STRUCTURE_COST: dict[str, int] = {"flat": 4, "arch": 8, "truss": 10}
BRIDGE_MATERIAL_BASE: dict[str, float] = {"paper": 4.0, "wood": 10.0, "steel": 18.0}
BRIDGE_MATERIAL_COST: dict[str, int] = {"paper": 2, "wood": 6, "steel": 12}
BRIDGE_BRACE_BONUS: dict[str, float] = {"none": 0.0, "tri_brace": 8.0}
BRIDGE_BRACE_COST: dict[str, int] = {"none": 0, "tri_brace": 4}


def evaluate_bridge_prototype(structure: str, material: str, brace: str) -> dict[str, Any]:
    """确定性桥梁结构承重与成本工程模型。"""
    if structure not in BRIDGE_STRUCTURE_MULT:
        raise ValueError(f"invalid bridge structure {structure!r}")
    if material not in BRIDGE_MATERIAL_BASE:
        raise ValueError(f"invalid bridge material {material!r}")
    if brace not in BRIDGE_BRACE_BONUS:
        raise ValueError(f"invalid bridge brace {brace!r}")
    load_kg = round(BRIDGE_STRUCTURE_MULT[structure] * BRIDGE_MATERIAL_BASE[material] + BRIDGE_BRACE_BONUS[brace])
    cost = BRIDGE_STRUCTURE_COST[structure] + BRIDGE_MATERIAL_COST[material] + BRIDGE_BRACE_COST[brace]
    return {"load_kg": int(load_kg), "cost": int(cost)}


FILTER_LAYER_RANK: dict[str, int] = {
    "pebbles": 1,      # 最上层：拦截大颗粒泥块落叶
    "coarse_sand": 2,  # 中上层：滤除中等沙砾
    "fine_sand": 3,    # 中下层：滤除微细泥粒
    "charcoal": 3,     # 活性炭：吸附色素与异味（可位于细沙上下）
    "cotton": 4,       # 最底层：兜底精滤、防止细沙漏下
}


def evaluate_water_filter(layers_top_to_bottom: list[str]) -> dict[str, Any]:
    """确定性分层净水原型评估（由上到下：由粗到细，脱脂棉垫底，活性炭去味）。"""
    if not isinstance(layers_top_to_bottom, list) or len(layers_top_to_bottom) < 3:
        raise ValueError("water_filter requires >=3 layers")
    for lay in layers_top_to_bottom:
        if lay not in FILTER_LAYER_RANK:
            raise ValueError(f"unknown filter layer {lay!r}")
    if len(set(layers_top_to_bottom)) != len(layers_top_to_bottom):
        raise ValueError(f"duplicate filter layers: {layers_top_to_bottom}")

    ranks = [FILTER_LAYER_RANK[x] for x in layers_top_to_bottom]
    top_layer = layers_top_to_bottom[0]
    bottom_layer = layers_top_to_bottom[-1]
    clogged = top_layer in ("cotton", "fine_sand")
    leaking_sand = bottom_layer != "cotton"
    inversions = sum(1 for i in range(len(ranks) - 1) if ranks[i] > ranks[i + 1])
    odor_removed = "charcoal" in layers_top_to_bottom
    has_coarse = "pebbles" in layers_top_to_bottom or "coarse_sand" in layers_top_to_bottom
    has_fine = "fine_sand" in layers_top_to_bottom

    clarity = 45
    if has_coarse:
        clarity += 15
    if has_fine:
        clarity += 18
    if odor_removed:
        clarity += 12
    if not leaking_sand:
        clarity += 10
    clarity -= inversions * 18
    if clogged:
        clarity -= 20
    clarity = max(15, min(98, clarity))

    return {
        "clarity_pct": clarity,
        "odor_removed": odor_removed,
        "clogged": clogged,
        "leaking_sand": leaking_sand,
        "ordered": inversions == 0 and not clogged and not leaking_sand,
    }


THERMOS_SHELL_LOSS: dict[str, int] = {"metal": 12, "plastic": 7, "wood": 5}
THERMOS_SHELL_COST: dict[str, int] = {"metal": 8, "plastic": 4, "wood": 6}
THERMOS_INSUL_LOSS: dict[str, int] = {"air": 18, "foam": 8, "vacuum": 3}
THERMOS_INSUL_COST: dict[str, int] = {"air": 2, "foam": 5, "vacuum": 11}
THERMOS_LID_LOSS: dict[str, int] = {"open": 22, "loose": 10, "sealed": 3}
THERMOS_LID_COST: dict[str, int] = {"open": 0, "loose": 2, "sealed": 5}


def evaluate_thermos_prototype(shell: str, insulation: str, lid: str) -> dict[str, Any]:
    """超级保温杯 90℃ 热水静置 30 分钟降温曲线与成本确定性模型。"""
    if shell not in THERMOS_SHELL_LOSS:
        raise ValueError(f"invalid shell {shell!r}")
    if insulation not in THERMOS_INSUL_LOSS:
        raise ValueError(f"invalid insulation {insulation!r}")
    if lid not in THERMOS_LID_LOSS:
        raise ValueError(f"invalid lid {lid!r}")
    drop_c = THERMOS_SHELL_LOSS[shell] + THERMOS_INSUL_LOSS[insulation] + THERMOS_LID_LOSS[lid]
    temp_30 = max(25, 90 - drop_c)
    cost = THERMOS_SHELL_COST[shell] + THERMOS_INSUL_COST[insulation] + THERMOS_LID_COST[lid]
    return {"temp_30min_c": temp_30, "temp_drop_c": 90 - temp_30, "cost": cost}


# ============================================================================
# 公共校验辅助与分实验台校验入口
# ============================================================================
def _check_choices(answer: str, choices: Any, prefix: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(choices, list) or len(choices) < 2:
        return [f"{prefix}: choices must be a list of >=2 strings"]
    clean = [str(c) for c in choices]
    if len(clean) != len(set(clean)):
        errs.append(f"{prefix}: duplicate entries in choices={clean}")
    if str(answer) not in clean:
        errs.append(f"{prefix}: answer {answer!r} not in choices={clean}")
    return errs


def _validate_plant_eco_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "plant_growth":
        stage = str(r.get("plant_stage") or "photosynthesis")
        init_c = r.get("init_env") or {}
        targ_c = r.get("target_env") or {}
        try:
            init_out = evaluate_plant_growth(
                str(init_c.get("water", "dry")),
                str(init_c.get("light", "dark")),
                str(init_c.get("temp", "cold")),
                stage,
            )
            targ_out = evaluate_plant_growth(
                str(targ_c.get("water", "")),
                str(targ_c.get("light", "")),
                str(targ_c.get("temp", "")),
                stage,
            )
        except ValueError as e:
            return [f"{prefix}: {e}"]
        exp_out = str(r.get("expected_outcome") or "")
        if exp_out != targ_out:
            errs.append(f"{prefix}: plant_growth expected_outcome={exp_out!r} != biology {targ_out!r}")
        if init_out == targ_out and init_c == targ_c:
            errs.append(f"{prefix}: init_env equals target_env")
        organ = r.get("focus_organ")
        if organ is not None and organ not in PLANT_ORGANS:
            errs.append(f"{prefix}: unknown focus_organ {organ!r}")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "magnet_explore":
        task = str(r.get("magnet_task") or "")
        if task == "poles":
            lp = str(r.get("target_left_pole") or "")
            rp = str(r.get("target_right_pole") or "")
            try:
                actual = evaluate_magnet_poles(lp, rp)
            except ValueError as e:
                return [f"{prefix}: {e}"]
            exp_int = str(r.get("expected_interaction") or "")
            if exp_int != actual:
                errs.append(f"{prefix}: magnet poles ({lp},{rp}) physics={actual!r} != {exp_int!r}")
        elif task == "materials":
            items = list(r.get("magnet_items") or [])
            if len(items) < 3:
                return [f"{prefix}: magnet_explore materials requires >=3 items"]
            for it in items:
                if it not in MAGNETIC_MATERIALS:
                    errs.append(f"{prefix}: unknown magnet item {it!r}")
            if errs:
                return errs
            goal = str(r.get("goal") or "find_magnetic")
            expected = [it for it in items if MAGNETIC_MATERIALS[it] is (goal == "find_magnetic")]
            declared = list(r.get("expected_items") or [])
            if set(declared) != set(expected):
                errs.append(f"{prefix}: expected_items={declared} != physics {expected}")
        else:
            return [f"{prefix}: magnet_explore unknown magnet_task {task!r}"]
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "food_web":
        task = str(r.get("eco_task") or "")
        if task == "build_chain":
            chain = list(r.get("expected_chain") or [])
            if len(chain) < 3:
                return [f"{prefix}: build_chain requires >=3 species"]
            for sp in chain:
                if sp not in SPECIES_CATALOG:
                    errs.append(f"{prefix}: unknown species {sp!r}")
            if errs:
                return errs
            if SPECIES_CATALOG[chain[0]]["level"] != 0:
                errs.append(f"{prefix}: food chain must start with producer (level 0), got {chain[0]!r}")
            for i in range(len(chain) - 1):
                edge = (chain[i], chain[i + 1])
                if edge not in VALID_FOOD_EDGES:
                    errs.append(f"{prefix}: invalid food chain energy flow edge {edge!r}")
            pool = list(r.get("species_pool") or [])
            if not set(chain).issubset(set(pool)):
                errs.append(f"{prefix}: expected_chain {chain} not subset of species_pool {pool}")
        elif task == "perturb":
            raw_edges = r.get("web_edges") or []
            edges: list[tuple[str, str]] = []
            for e in raw_edges:
                if not isinstance(e, list) or len(e) != 2:
                    errs.append(f"{prefix}: invalid edge {e!r}")
                    continue
                pair = (str(e[0]), str(e[1]))
                if pair not in VALID_FOOD_EDGES:
                    errs.append(f"{prefix}: invalid web_edge {pair!r}")
                edges.append(pair)
            if errs or not edges:
                return errs or [f"{prefix}: perturb requires non-empty web_edges"]
            target_sp = str(r.get("perturb_species") or "")
            action = str(r.get("perturb_action") or "remove")
            watch_sp = str(r.get("watch_species") or "")
            exp_eff = str(r.get("expected_effect") or "")
            try:
                effects = evaluate_food_web_perturbation(edges, target_sp, action)
            except ValueError as e:
                return [f"{prefix}: {e}"]
            if watch_sp not in effects:
                errs.append(f"{prefix}: watch_species {watch_sp!r} not in web")
            elif effects[watch_sp] != exp_eff:
                errs.append(
                    f"{prefix}: perturbation ({action} {target_sp}) on {watch_sp} "
                    f"ecology={effects[watch_sp]!r} != expected {exp_eff!r}"
                )
        else:
            return [f"{prefix}: food_web unknown eco_task {task!r}"]
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    return [f"{prefix}: plant_eco_lab unknown subtype {sub!r}"]


def _validate_body_lifecycle_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "human_system":
        task = str(r.get("body_task") or "")
        if task == "trace_path":
            sys_name = str(r.get("system_name") or "")
            if sys_name not in HUMAN_SYSTEM_PATHS:
                return [f"{prefix}: unknown human system {sys_name!r}"]
            canon = HUMAN_SYSTEM_PATHS[sys_name]
            declared = list(r.get("expected_path") or [])
            if declared != canon:
                errs.append(f"{prefix}: expected_path={declared} != canonical {canon} for {sys_name}")
            if sys_name == "respiration" and r.get("breath_phase") is not None:
                bp = str(r.get("breath_phase"))
                if bp not in ("inhale", "exhale"):
                    errs.append(f"{prefix}: invalid breath_phase {bp!r}")
        elif task == "nutrition_plate":
            t_plate = r.get("target_plate") or {}
            try:
                res = evaluate_nutrition_plate(
                    int(t_plate.get("grain", -1)),
                    int(t_plate.get("veggie", -1)),
                    int(t_plate.get("protein", -1)),
                    int(t_plate.get("oil_sugar", -1)),
                )
            except Exception as e:  # noqa: BLE001
                return [f"{prefix}: invalid target_plate: {e}"]
            if not res["balanced"]:
                errs.append(f"{prefix}: target_plate is not nutritionally balanced: {res['issues']}")
        else:
            return [f"{prefix}: human_system unknown body_task {task!r}"]
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "animal_lifecycle":
        animal = str(r.get("animal") or "")
        if animal not in ANIMAL_LIFECYCLES:
            return [f"{prefix}: unknown animal {animal!r}"]
        spec = ANIMAL_LIFECYCLES[animal]
        declared = list(r.get("expected_stages") or [])
        if declared != spec["stages"]:
            errs.append(f"{prefix}: {animal} expected_stages={declared} != biology {spec['stages']}")
        exp_kind = r.get("metamorphosis_kind")
        if exp_kind is not None and str(exp_kind) != spec["kind"]:
            errs.append(f"{prefix}: {animal} metamorphosis_kind={exp_kind!r} != {spec['kind']!r}")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    return [f"{prefix}: body_lifecycle_lab unknown subtype {sub!r}"]


def _validate_astro_earth_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "moon_orrery":
        task = str(r.get("astro_task") or "phase")
        if task == "phase":
            ang = r.get("target_angle_deg")
            if isinstance(ang, bool) or not isinstance(ang, int) or ang < 0 or ang > 360:
                return [f"{prefix}: target_angle_deg must be int 0..360, got {ang!r}"]
            actual_phase = classify_moon_phase(ang)
            exp_phase = str(r.get("expected_phase") or "")
            if exp_phase != actual_phase:
                errs.append(f"{prefix}: moon angle={ang}° astronomy={actual_phase!r} != expected {exp_phase!r}")
            init_ang = r.get("init_angle_deg")
            if isinstance(init_ang, int) and classify_moon_phase(init_ang) == actual_phase:
                errs.append(f"{prefix}: init_angle_deg={init_ang}° already in target phase {actual_phase!r}")
        elif task == "eclipse":
            ang = r.get("target_angle_deg")
            aligned = bool(r.get("require_aligned", True))
            if isinstance(ang, bool) or not isinstance(ang, int):
                return [f"{prefix}: eclipse requires int target_angle_deg"]
            actual_ec = classify_eclipse(ang, aligned)
            exp_ec = str(r.get("expected_eclipse") or "")
            if exp_ec != actual_ec or actual_ec == "none":
                errs.append(f"{prefix}: eclipse angle={ang}° aligned={aligned} astronomy={actual_ec!r} != {exp_ec!r}")
        elif task == "season":
            season = str(r.get("target_season") or "")
            if season not in SEASON_NORTH_HEMISPHERE:
                return [f"{prefix}: unknown target_season {season!r}"]
            exp_sub = r.get("expected_subsolar")
            if exp_sub is not None and exp_sub != SEASON_NORTH_HEMISPHERE[season]["subsolar"]:
                errs.append(
                    f"{prefix}: season {season} subsolar={SEASON_NORTH_HEMISPHERE[season]['subsolar']!r} != {exp_sub!r}"
                )
        else:
            return [f"{prefix}: moon_orrery unknown astro_task {task!r}"]
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "water_landform":
        task = str(r.get("earth_task") or "")
        if task == "water_cycle":
            seq = list(r.get("expected_cycle") or [])
            if seq != WATER_CYCLE_CANONICAL:
                errs.append(f"{prefix}: water_cycle expected_cycle={seq} != {WATER_CYCLE_CANONICAL}")
        elif task == "erosion":
            tc = r.get("target_terrain") or {}
            try:
                actual_lvl = evaluate_erosion_level(
                    str(tc.get("slope", "")),
                    str(tc.get("vegetation", "")),
                    str(tc.get("rain", "")),
                )
            except ValueError as e:
                return [f"{prefix}: {e}"]
            exp_lvl = str(r.get("expected_erosion") or "")
            if exp_lvl != actual_lvl:
                errs.append(f"{prefix}: erosion expected={exp_lvl!r} != physics {actual_lvl!r}")
        elif task == "tectonic":
            ev = str(r.get("tectonic_event") or "")
            exp_force = str(r.get("expected_force_type") or "")
            valid_map = {
                "earthquake": "internal_fast",
                "volcano": "internal_fast",
                "river_deposition": "external_slow",
                "wind_weathering": "external_slow",
            }
            if ev not in valid_map:
                return [f"{prefix}: unknown tectonic_event {ev!r}"]
            if exp_force != valid_map[ev]:
                errs.append(f"{prefix}: tectonic {ev} expected_force_type={exp_force!r} != {valid_map[ev]!r}")
        else:
            return [f"{prefix}: water_landform unknown earth_task {task!r}"]
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "rock_soil":
        task = str(r.get("geo_task") or "")
        if task == "mineral_test":
            mineral = str(r.get("mineral") or "")
            tool = str(r.get("test_tool") or "")
            if mineral not in MINERAL_SPECS:
                return [f"{prefix}: unknown mineral {mineral!r}"]
            if tool == "streak_plate":
                exp_streak = str(r.get("expected_streak") or "")
                actual_streak = str(MINERAL_SPECS[mineral]["streak"])
                if exp_streak != actual_streak:
                    errs.append(f"{prefix}: {mineral} streak={actual_streak!r} != expected {exp_streak!r}")
            else:
                try:
                    actual_sc = can_tool_scratch_mineral(tool, mineral)
                except ValueError as e:
                    return [f"{prefix}: {e}"]
                exp_sc = r.get("expected_scratched")
                if not isinstance(exp_sc, bool) or exp_sc != actual_sc:
                    errs.append(
                        f"{prefix}: {tool} vs {mineral} (Mohs {MINERAL_SPECS[mineral]['mohs']}) "
                        f"scratched={actual_sc} != expected {exp_sc!r}"
                    )
        elif task == "soil_percolation":
            goal = str(r.get("goal") or "")
            exp_soil = str(r.get("expected_soil") or "")
            if goal == "fastest_drain":
                correct = "sandy"
            elif goal == "highest_retain":
                correct = "clay"
            elif goal == "best_crops":
                correct = "loam"
            else:
                return [f"{prefix}: unknown soil goal {goal!r}"]
            if exp_soil != correct:
                errs.append(f"{prefix}: soil goal={goal!r} expected_soil={exp_soil!r} != science {correct!r}")
        else:
            return [f"{prefix}: rock_soil unknown geo_task {task!r}"]
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    return [f"{prefix}: astro_earth_lab unknown subtype {sub!r}"]


def _validate_eng_iter_round(prefix: str, r: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sub = str(r.get("subtype") or "")
    if sub == "bridge_truss":
        init_d = r.get("init_design") or {}
        sol_d = r.get("solution_design") or {}
        req_load = r.get("target_load_kg")
        max_budget = r.get("max_budget")
        if isinstance(req_load, bool) or not isinstance(req_load, int) or req_load < 5:
            return [f"{prefix}: invalid target_load_kg={req_load!r}"]
        if isinstance(max_budget, bool) or not isinstance(max_budget, int) or max_budget < 6:
            return [f"{prefix}: invalid max_budget={max_budget!r}"]
        try:
            init_res = evaluate_bridge_prototype(
                str(init_d.get("structure", "")),
                str(init_d.get("material", "")),
                str(init_d.get("brace", "none")),
            )
            sol_res = evaluate_bridge_prototype(
                str(sol_d.get("structure", "")),
                str(sol_d.get("material", "")),
                str(sol_d.get("brace", "none")),
            )
        except ValueError as e:
            return [f"{prefix}: {e}"]
        # 强制验证工程迭代闭环：初始原型必须不达标（需要发现弱点并迭代改进），参考方案必须同时满足承重与预算
        if init_res["load_kg"] >= req_load and init_res["cost"] <= max_budget:
            errs.append(
                f"{prefix}: init_design already passes (load={init_res['load_kg']}>={req_load}, "
                f"cost={init_res['cost']}<={max_budget}); engineering iteration requires failing initial prototype"
            )
        if sol_res["load_kg"] < req_load:
            errs.append(f"{prefix}: solution_design load={sol_res['load_kg']}kg < target_load_kg={req_load}kg")
        if sol_res["cost"] > max_budget:
            errs.append(f"{prefix}: solution_design cost={sol_res['cost']} > max_budget={max_budget}")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "water_filter":
        init_layers = list(r.get("init_layers") or [])
        sol_layers = list(r.get("solution_layers") or [])
        req_clarity = int(r.get("target_clarity_pct") or 85)
        req_odor = bool(r.get("require_odor_free", False))
        try:
            init_res = evaluate_water_filter(init_layers)
            sol_res = evaluate_water_filter(sol_layers)
        except ValueError as e:
            return [f"{prefix}: {e}"]
        init_ok = init_res["clarity_pct"] >= req_clarity and (not req_odor or init_res["odor_removed"]) and not init_res["clogged"]
        if init_ok:
            errs.append(f"{prefix}: init_layers already passes filter target; requires failing initial prototype")
        if sol_res["clarity_pct"] < req_clarity or sol_res["clogged"] or sol_res["leaking_sand"]:
            errs.append(f"{prefix}: solution_layers {sol_layers} fails clarity/clog check: {sol_res}")
        if req_odor and not sol_res["odor_removed"]:
            errs.append(f"{prefix}: solution_layers missing charcoal when require_odor_free=True")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    if sub == "thermos_proto":
        init_d = r.get("init_thermos") or {}
        sol_d = r.get("solution_thermos") or {}
        req_temp = r.get("target_temp_30min_c")
        max_budget = r.get("max_budget")
        if isinstance(req_temp, bool) or not isinstance(req_temp, int) or req_temp < 40 or req_temp > 85:
            return [f"{prefix}: invalid target_temp_30min_c={req_temp!r}"]
        if isinstance(max_budget, bool) or not isinstance(max_budget, int) or max_budget < 6:
            return [f"{prefix}: invalid max_budget={max_budget!r}"]
        try:
            init_res = evaluate_thermos_prototype(
                str(init_d.get("shell", "")),
                str(init_d.get("insulation", "")),
                str(init_d.get("lid", "")),
            )
            sol_res = evaluate_thermos_prototype(
                str(sol_d.get("shell", "")),
                str(sol_d.get("insulation", "")),
                str(sol_d.get("lid", "")),
            )
        except ValueError as e:
            return [f"{prefix}: {e}"]
        if init_res["temp_30min_c"] >= req_temp and init_res["cost"] <= max_budget:
            errs.append(
                f"{prefix}: init_thermos already passes (temp={init_res['temp_30min_c']}>={req_temp}, "
                f"cost={init_res['cost']}<={max_budget}); requires failing initial prototype"
            )
        if sol_res["temp_30min_c"] < req_temp:
            errs.append(f"{prefix}: solution_thermos temp_30min={sol_res['temp_30min_c']}℃ < target {req_temp}℃")
        if sol_res["cost"] > max_budget:
            errs.append(f"{prefix}: solution_thermos cost={sol_res['cost']} > max_budget={max_budget}")
        errs.extend(_check_choices(str(r.get("answer") or ""), r.get("choices"), prefix))
        return errs

    return [f"{prefix}: eng_iter_lab unknown subtype {sub!r}"]


def validate_life_earth_lab_args(lesson_id: str, args: dict[str, Any]) -> list[str]:
    """校验 4 大生命、地球宇宙与工程迭代实验台参数与科学规律。"""
    lab = str(args.get("lab") or "")
    if lab not in LIFE_EARTH_LABS:
        return [f"{lesson_id}: unknown life_earth_lab lab={lab!r}"]

    rounds = args.get("rounds")
    if not isinstance(rounds, list) or len(rounds) < 1:
        return [f"{lesson_id}: science_lab mode {lab!r} requires non-empty rounds"]

    errors: list[str] = []
    for idx, r in enumerate(rounds, 1):
        prefix = f"{lesson_id} round#{idx} ({lab})"
        if not isinstance(r, dict):
            errors.append(f"{prefix}: round must be an object")
            continue
        if not str(r.get("prompt") or "").strip():
            errors.append(f"{prefix}: missing non-empty prompt")
        if lab == "plant_eco_lab":
            errors.extend(_validate_plant_eco_round(prefix, r))
        elif lab == "body_lifecycle_lab":
            errors.extend(_validate_body_lifecycle_round(prefix, r))
        elif lab == "astro_earth_lab":
            errors.extend(_validate_astro_earth_round(prefix, r))
        elif lab == "eng_iter_lab":
            errors.extend(_validate_eng_iter_round(prefix, r))
    return errors
