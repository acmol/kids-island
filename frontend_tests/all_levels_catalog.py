"""目标 #1069：启蒙岛全关卡清点台账、豁免白名单与 CI 分组注册表（唯一权威数据源）。

职责：
1. 动态扫描 `courses/` 下全部静态课程包与 `backend/data/hanzi_grades/` 分年级识字大纲虚拟包；
2. 明确划分「必测纯用户点击/拖拽关卡全集」与「显式豁免清单」（语音麦克风输入 / 非通关展示型内容）；
3. 将全部 23 个可玩模板（875 课 / 含 block_maze 80 子关）100% 映射到对应的 E2E 回归测试分组，
   供防漏测守卫（backend/tests/test_goal1069_all_levels_coverage_guard.py）与全关卡套件共同引用。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.app import hanzi_bank
from backend.app.courses import CourseStore, is_retired_lesson_spec

REPO_ROOT = Path(__file__).resolve().parents[1]
COURSES_DIR = REPO_ROOT / "courses"

# 显式豁免模板：确需真实麦克风语音 / 外部非点击输入（绝不允许把可点击模板放进这里）
EXEMPT_TEMPLATES: dict[str, str] = {
    "speak_quest": "核心玩法依赖真实麦克风开口朗读评测与声音能量采集（需外部语音输入；语音路由与无麦家长兜底已有专项 E2E 覆盖）",
}

# 显式豁免非游戏展示型 kind：绘本图片、科普短片播放器与波波欢迎页，无游戏通关结算态
EXEMPT_KINDS: dict[str, str] = {
    "image": "纯静态绘本插图缩放展示页，无游戏通关判定态",
    "video": "纯科普短片视频播放器，无游戏通关判定态",
    "companion": "波波陪伴欢迎互动页，无游戏通关判定态",
}

# 全部 23 个纯点击/拖拽可通关模板 -> CI E2E 分组归属（严禁抽样、严禁遗漏）
TEMPLATE_TO_SUITE_GROUP: dict[str, str] = {
    # 分组 1：积木编程迷宫（23 课 / 80 子关，含全部常规/条件/变量/画笔/列表/函数/找虫关）
    "block_maze": "block_maze",
    # 分组 2：数感、四则运算、规律与生活数学（72 课）
    "count_bond": "math_core",
    "pattern_strip": "math_core",
    "stage_count": "math_core",
    "sample_tap": "math_core",
    "life_math_studio": "math_core",
    # 分组 3：中高年级数学实验、应用题、几何与数据统计（107 课）
    "math_lab_g35": "math_g35",
    "word_problem_atelier": "math_g35",
    "geometry_sandbox": "math_g35",
    "data_chart_lab": "math_g35",
    # 分组 4：科学实验、AI 剧场、跨时空情境对话屋、魔法神笔造物主、AI 脑洞急转弯擂台、我是小老师与 AI 分类实验室
    "science_lab": "science_ai",
    "ai_theater": "science_ai",
    "ai_detective": "science_ai",
    "ai_roleplay_world": "science_ai",
    "ai_magic_studio": "science_ai",
    "ai_brain_teaser": "science_ai",
    "ai_tutor_bot": "science_ai",
    "classify_lab": "science_ai",
    # 分组 5：识字、拼音、古诗文、造句、成语词海与阅读侦探（133 课）
    "flash_card": "chinese_lang",
    "hanzi_magic": "chinese_lang",
    "pinyin_magic": "chinese_lang",
    "poetry_garden": "chinese_lang",
    "sentence_builder": "chinese_lang",
    "idiom_vocab_arena": "chinese_lang",
    "reading_detective": "chinese_lang",
    # 分组 6：英语自然拼读与分级绘本阅读（49 课）
    "english_phonics_lab": "english",
    "english_reader": "english",
    # 分组 7 & 8：分年级识字大纲（412 单元，按学段拆为两组并行）
    "hanzi_grade": "hanzi_grade",
}

# hanzi_grade 12 个学段拆分为 4 个均衡分组（116 + 118 + 96 + 82 = 412 单元，单文件 4~7 分钟）
HANZI_GRADE_GROUP_1_STAGES: tuple[str, ...] = (
    "preschool_4_5",
    "preschool_5_6",
    "grade1_up",
    "grade1_down",
)
HANZI_GRADE_GROUP_2_STAGES: tuple[str, ...] = (
    "grade2_up",
    "grade2_down",
)
HANZI_GRADE_GROUP_3_STAGES: tuple[str, ...] = (
    "grade3_up",
    "grade3_down",
    "grade4_up",
)
HANZI_GRADE_GROUP_4_STAGES: tuple[str, ...] = (
    "grade4_down",
    "grade5_up",
    "grade5_down",
)

SUITE_GROUP_TEST_FILES: dict[str, str] = {
    "block_maze": "test_goal1069_all_levels_block_maze.py",
    "math_core": "test_goal1069_all_levels_math_core.py",
    "math_g35": "test_goal1069_all_levels_math_g35.py",
    "science_ai": "test_goal1069_all_levels_science_ai.py",
    "chinese_lang": "test_goal1069_all_levels_chinese_lang.py",
    "english": "test_goal1069_all_levels_english.py",
    "hanzi_grade_1": "test_goal1069_all_levels_hanzi_grade_1.py",
    "hanzi_grade_2": "test_goal1069_all_levels_hanzi_grade_2.py",
    "hanzi_grade_3": "test_goal1069_all_levels_hanzi_grade_3.py",
    "hanzi_grade_4": "test_goal1069_all_levels_hanzi_grade_4.py",
}


@dataclass(frozen=True)
class LevelEntry:
    pack_id: str
    lesson_id: str
    title: str
    kind: str
    template: str | None
    week: int
    args: dict[str, Any]
    sub_level_count: int = 1
    stage_id: str | None = None
    exempt_reason: str | None = None

    @property
    def is_exempt(self) -> bool:
        return self.exempt_reason is not None

    @property
    def suite_group(self) -> str | None:
        if self.is_exempt or self.template is None:
            return None
        if self.template == "hanzi_grade":
            if self.stage_id in HANZI_GRADE_GROUP_1_STAGES:
                return "hanzi_grade_1"
            if self.stage_id in HANZI_GRADE_GROUP_2_STAGES:
                return "hanzi_grade_2"
            if self.stage_id in HANZI_GRADE_GROUP_3_STAGES:
                return "hanzi_grade_3"
            if self.stage_id in HANZI_GRADE_GROUP_4_STAGES:
                return "hanzi_grade_4"
            return None
        return TEMPLATE_TO_SUITE_GROUP.get(self.template)


def load_all_catalog_entries(courses_dir: Path = COURSES_DIR) -> list[LevelEntry]:
    """扫描全部静态课程包 + 分年级识字大纲虚拟包，返回完整未退役关卡清单。"""
    entries: list[LevelEntry] = []
    store = CourseStore(courses_dir)
    for lp in sorted(store.packs(), key=lambda x: x.pack.pack_id):
        pack_id = lp.pack.pack_id
        for w in lp.pack.weeks:
            for les in w.lessons:
                retired, _ = is_retired_lesson_spec(
                    lesson_id=les.id,
                    title=les.title,
                    template=les.template,
                    args=les.args,
                    html=les.html,
                )
                if retired:
                    continue
                exempt_reason: str | None = None
                if les.kind in EXEMPT_KINDS:
                    exempt_reason = EXEMPT_KINDS[les.kind]
                elif les.kind == "template" and les.template in EXEMPT_TEMPLATES:
                    exempt_reason = EXEMPT_TEMPLATES[les.template]

                args = dict(les.args or {})
                sub_cnt = 1
                if les.template == "block_maze":
                    sub_cnt = max(1, len(args.get("levels") or []))
                entries.append(
                    LevelEntry(
                        pack_id=pack_id,
                        lesson_id=les.id,
                        title=les.title or les.id,
                        kind=les.kind,
                        template=les.template,
                        week=int(w.week),
                        args=args,
                        sub_level_count=sub_cnt,
                        exempt_reason=exempt_reason,
                    )
                )

    for vpack_id, unit in hanzi_bank.iter_all_unit_summaries():
        unit_id = str(unit["unit_id"])
        stage_id = str(unit.get("stage_id") or "")
        entries.append(
            LevelEntry(
                pack_id=vpack_id,
                lesson_id=unit_id,
                title=str(unit.get("title") or unit_id),
                kind="template",
                template="hanzi_grade",
                week=int(unit.get("unit_no") or 1),
                args={},
                sub_level_count=1,
                stage_id=stage_id,
                exempt_reason=None,
            )
        )
    return entries


def get_playable_entries_for_group(group: str, courses_dir: Path = COURSES_DIR) -> list[LevelEntry]:
    """返回指定 CI 分组内的全部必测关卡（严格保持稳定排序，零抽样）。"""
    return [
        e
        for e in load_all_catalog_entries(courses_dir)
        if (not e.is_exempt) and e.suite_group == group
    ]


def validate_full_coverage(entries: list[LevelEntry]) -> dict[str, Any]:
    """防漏测核验：确认每条未退役关卡要么在显式豁免白名单，要么归属已注册的 CI 必测分组。"""
    uncovered: list[str] = []
    playable: list[LevelEntry] = []
    exempt: list[LevelEntry] = []
    by_group: dict[str, int] = {}
    by_template: dict[str, int] = {}

    for e in entries:
        if e.is_exempt:
            exempt.append(e)
            continue
        grp = e.suite_group
        if not grp or grp not in SUITE_GROUP_TEST_FILES:
            uncovered.append(f"{e.pack_id}/{e.lesson_id} (kind={e.kind}, template={e.template}, stage={e.stage_id})")
            continue
        playable.append(e)
        by_group[grp] = by_group.get(grp, 0) + 1
        key = e.template or e.kind
        by_template[key] = by_template.get(key, 0) + 1

    if uncovered:
        raise ValueError(
            f"发现 {len(uncovered)} 个未纳入全关卡自动化通关覆盖且不在豁免清单的关卡（禁止漏测）："
            + "; ".join(uncovered[:10])
        )

    return {
        "total": len(entries),
        "playable_lessons": len(playable),
        "playable_sub_levels": sum(e.sub_level_count for e in playable),
        "exempt_lessons": len(exempt),
        "by_group": by_group,
        "by_template": by_template,
    }
