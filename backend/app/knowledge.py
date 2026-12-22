"""权威知识点总清单（Catalog）、统一关卡多知识点 Meta Schema 与覆盖度统计引擎。

设计原则：
1. 与目标 #714 星星激励与学习档案自然互通：每个知识点携带 domain 与 skill_tag，
   可稳定生成 skill:<domain>:<skill_tag>:<difficulty> 规范键。
2. 1 Mbps 弱网按需加载：全站知识点总清单与 1600 字权威识字表仅存后端，
   覆盖度接口默认返回轻量摘要（缺失字仅附少量样例），完整字表按学段分页按需拉取。
3. 100% 向后兼容旧课程与旧动态关卡（meta 可选，内置关卡由守卫测试强制 100% 补齐）。
"""
from __future__ import annotations

from collections import deque
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from .courses import CourseStore, Lesson

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CATALOG_PATH = DATA_DIR / "knowledge_catalog.json"
HANZI_CURRICULUM_PATH = DATA_DIR / "hanzi_curriculum.json"

AGE_RANGE_RE = re.compile(r"^\d{1,2}-\d{1,2}$")
KP_ID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z0-9_]+$")


class LessonMeta(BaseModel):
    """统一关卡结构化 Meta 模型（支持多知识点数组、多类别标签、难度与权威学段）。"""

    model_config = ConfigDict(extra="allow")

    category: str = Field(min_length=1, max_length=40)
    secondary_categories: list[str] = Field(default_factory=list, max_length=8)
    tags: list[str] = Field(default_factory=list, max_length=16)
    knowledge_points: list[str] = Field(min_length=1, max_length=24)
    difficulty: Literal["L1", "L2", "L3", "L4", "L5"] = "L1"
    age_range: str = Field(default="4-5", max_length=16)
    stage_codes: list[str] = Field(default_factory=list, max_length=8)
    learning_goals: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("category")
    @classmethod
    def _clean_category(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("category 不能为空")
        return s

    @field_validator("knowledge_points")
    @classmethod
    def _clean_knowledge_points(cls, v: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in v:
            s = str(raw or "").strip()
            if not s:
                continue
            if not KP_ID_RE.match(s):
                raise ValueError(f"knowledge_point ID 格式非法: {s!r}")
            if s not in seen:
                seen.add(s)
                out.append(s)
        if not out:
            raise ValueError("knowledge_points 不能为空，每关至少包含 1 个知识点")
        return out

    @field_validator("secondary_categories", "tags", "stage_codes", "learning_goals")
    @classmethod
    def _clean_str_list(cls, v: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in v:
            s = str(raw or "").strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s[:80])
        return out

    @field_validator("age_range")
    @classmethod
    def _clean_age_range(cls, v: str) -> str:
        s = v.strip()
        if not AGE_RANGE_RE.match(s):
            raise ValueError(f"age_range 格式须为 '数字-数字'（如 '4-5'），收到: {s!r}")
        return s


class KnowledgeStage(BaseModel):
    id: str
    name: str
    age_range: str
    order: int
    source: str = ""
    stage_group: str = ""


class KnowledgeCategory(BaseModel):
    id: str
    name: str
    domain: str
    description: str = ""


class KnowledgePoint(BaseModel):
    id: str
    category: str
    domain: str
    skill_tag: str
    name: str
    stage: str
    age_range: str
    difficulty: Literal["L1", "L2", "L3", "L4", "L5"]
    source: str = ""
    description: str = ""
    prerequisites: list[str] = Field(default_factory=list)
    module_id: str = ""


class KnowledgeCatalog(BaseModel):
    version: str
    title: str
    standards: list[str] = Field(default_factory=list)
    stages: list[KnowledgeStage]
    categories: list[KnowledgeCategory]
    knowledge_points: list[KnowledgePoint]

    @property
    def kp_map(self) -> dict[str, KnowledgePoint]:
        return {kp.id: kp for kp in self.knowledge_points}

    @property
    def category_map(self) -> dict[str, KnowledgeCategory]:
        return {c.id: c for c in self.categories}

    @property
    def stage_map(self) -> dict[str, KnowledgeStage]:
        return {s.id: s for s in self.stages}


@lru_cache(maxsize=1)
def load_knowledge_catalog(path: Path | None = None) -> KnowledgeCatalog:
    target = path or CATALOG_PATH
    raw = json.loads(target.read_text("utf-8"))
    return KnowledgeCatalog.model_validate(raw)


@lru_cache(maxsize=1)
def load_hanzi_curriculum(path: Path | None = None) -> dict[str, Any]:
    target = path or HANZI_CURRICULUM_PATH
    return json.loads(target.read_text("utf-8"))


ALLOWED_CATALOG_DOMAINS = frozenset({"math", "literacy", "coding", "science", "english"})


def validate_catalog_integrity(catalog: KnowledgeCatalog | None = None) -> list[str]:
    """校验知识图谱自身完整性：学段有序唯一、类别/领域一致、KP 格式与前置依赖零悬空且 DAG 无环。"""
    cat = catalog or load_knowledge_catalog()
    errors: list[str] = []

    stage_ids: set[str] = set()
    stage_orders: list[int] = []
    for st in cat.stages:
        if st.id in stage_ids:
            errors.append(f"重复学段 ID: {st.id!r}")
        stage_ids.add(st.id)
        stage_orders.append(st.order)
    expected_orders = list(range(1, len(cat.stages) + 1))
    if stage_orders != expected_orders:
        errors.append(f"学段 order 必须严格递增为 1..{len(cat.stages)}，实际: {stage_orders}")

    cat_map: dict[str, KnowledgeCategory] = {}
    for c in cat.categories:
        if c.id in cat_map:
            errors.append(f"重复学科类别 ID: {c.id!r}")
        cat_map[c.id] = c
        if c.domain not in ALLOWED_CATALOG_DOMAINS:
            errors.append(f"学科类别 {c.id!r} 的 domain 非法: {c.domain!r}")

    kp_map: dict[str, KnowledgePoint] = {}
    for kp in cat.knowledge_points:
        if kp.id in kp_map:
            errors.append(f"重复知识点 ID: {kp.id!r}")
        kp_map[kp.id] = kp
        if not KP_ID_RE.match(kp.id):
            errors.append(f"知识点 ID 格式非法: {kp.id!r}")
        if not kp.skill_tag or ":" in kp.skill_tag:
            errors.append(f"知识点 {kp.id} 的 skill_tag 非法: {kp.skill_tag!r}")
        if not AGE_RANGE_RE.match(kp.age_range):
            errors.append(f"知识点 {kp.id} 的 age_range 格式非法: {kp.age_range!r}")
        if kp.category not in cat_map:
            errors.append(f"知识点 {kp.id} 引用未知类别 category={kp.category!r}")
        elif kp.domain != cat_map[kp.category].domain:
            errors.append(
                f"知识点 {kp.id} 分类与领域错配: category={kp.category!r} 期望 domain={cat_map[kp.category].domain!r}，实际 {kp.domain!r}"
            )
        if kp.stage not in stage_ids:
            errors.append(f"知识点 {kp.id} 引用未知学段 stage={kp.stage!r}")

    # 前置依赖引用合法性 + Kahn 拓扑排序 DAG 无环校验
    indegree: dict[str, int] = {kp_id: 0 for kp_id in kp_map}
    adj: dict[str, list[str]] = {kp_id: [] for kp_id in kp_map}
    for kp_id, kp in kp_map.items():
        seen_pre: set[str] = set()
        for pre in kp.prerequisites:
            if pre == kp_id:
                errors.append(f"知识点 {kp_id} 存在自引用前置依赖")
                continue
            if pre in seen_pre:
                errors.append(f"知识点 {kp_id} 存在重复前置依赖: {pre!r}")
                continue
            seen_pre.add(pre)
            if pre not in kp_map:
                errors.append(f"知识点 {kp_id} 引用悬空前置依赖: {pre!r}")
                continue
            adj[pre].append(kp_id)
            indegree[kp_id] += 1

    queue = deque(kp_id for kp_id, deg in indegree.items() if deg == 0)
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in adj[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(kp_map):
        cycle_nodes = sorted(kp_id for kp_id, deg in indegree.items() if deg > 0)
        errors.append(f"知识点前置依赖图存在环（非 DAG）: {cycle_nodes}")

    return errors


def validate_meta_against_catalog(
    meta: LessonMeta,
    catalog: KnowledgeCatalog | None = None,
) -> list[str]:
    """校验 LessonMeta 的类别、学段与全部知识点 ID 均在权威总清单中真实存在。"""
    cat = catalog or load_knowledge_catalog()
    errors: list[str] = []
    if meta.category not in cat.category_map:
        errors.append(f"未知主类别 category={meta.category!r}")
    for sc in meta.secondary_categories:
        if sc not in cat.category_map:
            errors.append(f"未知副类别 secondary_category={sc!r}")
    for st in meta.stage_codes:
        if st not in cat.stage_map:
            errors.append(f"未知学段 stage_code={st!r}")
    kp_map = cat.kp_map
    for kp_id in meta.knowledge_points:
        if kp_id not in kp_map:
            errors.append(f"悬空知识点 ID（总清单中不存在）: {kp_id!r}")
    return errors


def compact_meta(meta: LessonMeta | None, catalog: KnowledgeCatalog | None = None) -> dict[str, Any] | None:
    """精简版 meta（用于课程列表、stage.show 与 <8KB 状态注入，不带冗长描述）。"""
    if meta is None:
        return None
    cat = catalog or load_knowledge_catalog()
    cat_info = cat.category_map.get(meta.category)
    kp_map = cat.kp_map
    out: dict[str, Any] = {
        "category": meta.category,
        "category_name": cat_info.name if cat_info else meta.category,
        "knowledge_points": list(meta.knowledge_points),
        "knowledge_point_names": [kp_map[k].name if k in kp_map else k for k in meta.knowledge_points],
        "difficulty": meta.difficulty,
        "age_range": meta.age_range,
    }
    if meta.secondary_categories:
        out["secondary_categories"] = list(meta.secondary_categories)
    if meta.tags:
        out["tags"] = list(meta.tags[:6])
    if meta.stage_codes:
        out["stage_codes"] = list(meta.stage_codes)
    return out


def micro_meta(meta: LessonMeta | None) -> dict[str, Any] | None:
    """极简 meta（用于 <8KB 状态上报与 Agent 快照，字节开销 <250B）。"""
    if meta is None:
        return None
    return {
        "category": meta.category,
        "difficulty": meta.difficulty,
        "age_range": meta.age_range,
        "knowledge_points": list(meta.knowledge_points[:8]),
    }


def skill_key_for_lesson(les: "Lesson", catalog: KnowledgeCatalog | None = None) -> str:
    """生成与目标 #714 互通的规范知识点衰减键：skill:<domain>:<skill_tag>:<difficulty>。"""
    cat = catalog or load_knowledge_catalog()
    diff = les.meta.difficulty if les.meta else "L1"
    if les.meta and les.meta.knowledge_points:
        first_kp = cat.kp_map.get(les.meta.knowledge_points[0])
        if first_kp:
            return f"skill:{les.domain}:{first_kp.skill_tag}:{diff}"
    fallback_tag = re.sub(r"[^a-z0-9_]+", "_", (les.template or les.kind or "general").lower()).strip("_") or "general"
    return f"skill:{les.domain}:{fallback_tag}:{diff}"


def _collect_lessons(
    courses: "CourseStore",
    *,
    pack_id: str | None = None,
    include_sample: bool = False,
    dynamic_lessons: list[tuple[str, "Lesson", int]] | None = None,
) -> list[tuple[str, "Lesson"]]:
    collected: list[tuple[str, "Lesson"]] = []
    if pack_id:
        lp = courses.get(pack_id)
        if lp is not None:
            for w in lp.pack.weeks:
                for les in w.lessons:
                    collected.append((lp.pack.pack_id, les))
    else:
        for lp in courses.packs():
            if not include_sample and lp.pack.pack_id == "sample":
                continue
            for w in lp.pack.weeks:
                for les in w.lessons:
                    collected.append((lp.pack.pack_id, les))
    if dynamic_lessons:
        for pk, les, _ in dynamic_lessons:
            if pack_id and pk != pack_id:
                continue
            collected.append((pk, les))
    return collected


def compute_hanzi_coverage(
    covered_chars: set[str],
    hanzi_curriculum: dict[str, Any] | None = None,
    *,
    sample_limit: int = 24,
    include_all_missing: bool = False,
) -> dict[str, Any]:
    """按权威分阶段字表统计当前启蒙岛汉字覆盖度（弱网默认只返样本缺失字，不返全量字数组）。"""
    hc = hanzi_curriculum or load_hanzi_curriculum()
    stage_stats: list[dict[str, Any]] = []
    g12_target: set[str] = set()
    g15_target: set[str] = set()
    all_target: set[str] = set()
    for st in hc.get("stages", []):
        chars: list[str] = list(st.get("chars") or [])
        sid = str(st.get("id", ""))
        all_target.update(chars)
        if sid.startswith(("grade1_", "grade2_")):
            g12_target.update(chars)
        if sid.startswith("grade"):
            g15_target.update(chars)
        covered = [c for c in chars if c in covered_chars]
        missing = [c for c in chars if c not in covered_chars]
        target_cnt = len(chars)
        cov_cnt = len(covered)
        pct = round((cov_cnt / target_cnt) * 100, 1) if target_cnt else 0.0
        entry: dict[str, Any] = {
            "id": st["id"],
            "grade_id": st.get("grade_id", ""),
            "grade_name": st.get("grade_name", ""),
            "term": st.get("term", ""),
            "name": st["name"],
            "age_range": st.get("age_range", ""),
            "curriculum_ref_count": st.get("curriculum_ref_count", target_cnt),
            "target_count": target_cnt,
            "covered_count": cov_cnt,
            "missing_count": len(missing),
            "coverage_pct": pct,
            "missing_chars_sample": missing[:sample_limit],
        }
        if include_all_missing:
            entry["missing_chars"] = missing
            entry["covered_chars"] = covered
        stage_stats.append(entry)

    g12_covered = g12_target & covered_chars
    g12_pct = round((len(g12_covered) / len(g12_target)) * 100, 1) if g12_target else 0.0
    g15_covered = g15_target & covered_chars
    g15_pct = round((len(g15_covered) / len(g15_target)) * 100, 1) if g15_target else 0.0
    all_covered = all_target & covered_chars
    all_pct = round((len(all_covered) / len(all_target)) * 100, 1) if all_target else 0.0
    return {
        "standard": hc.get("standard", ""),
        "total_unique_covered_chars": len(covered_chars),
        "grade1_2_unique_target": len(g12_target),
        "grade1_2_unique_covered": len(g12_covered),
        "grade1_2_coverage_pct": g12_pct,
        "grade1_5_unique_target": len(g15_target),
        "grade1_5_unique_covered": len(g15_covered),
        "grade1_5_coverage_pct": g15_pct,
        "all_grades_unique_target": len(all_target),
        "all_grades_unique_covered": len(all_covered),
        "all_grades_coverage_pct": all_pct,
        "stages": stage_stats,
    }


def compute_coverage(
    courses: "CourseStore",
    *,
    catalog: KnowledgeCatalog | None = None,
    hanzi_curriculum: dict[str, Any] | None = None,
    pack_id: str | None = None,
    category: str | None = None,
    stage: str | None = None,
    include_sample: bool = False,
    include_all_missing_hanzi: bool = False,
    include_all_gaps: bool = False,
    gap_sample_limit: int = 3,
    dynamic_lessons: list[tuple[str, "Lesson", int]] | None = None,
) -> dict[str, Any]:
    """计算全站（或指定课程包/学科/学段）知识点与识字大纲覆盖度及缺口诊断。"""
    cat = catalog or load_knowledge_catalog()
    lessons = _collect_lessons(
        courses,
        pack_id=pack_id,
        include_sample=include_sample,
        dynamic_lessons=dynamic_lessons,
    )

    kp_lessons: dict[str, list[str]] = {kp.id: [] for kp in cat.knowledge_points}
    cat_lessons: dict[str, set[str]] = {c.id: set() for c in cat.categories}
    stage_lessons: dict[str, set[str]] = {s.id: set() for s in cat.stages}
    covered_hanzi: set[str] = set()
    lessons_with_meta = 0
    multi_kp_lessons = 0
    dangling_refs: list[dict[str, str]] = []
    total_lesson_count = len(lessons)

    def _accumulate_meta(ref_id: str, meta_obj: LessonMeta | None) -> None:
        nonlocal lessons_with_meta, multi_kp_lessons
        if meta_obj is None:
            return
        lessons_with_meta += 1
        if len(meta_obj.knowledge_points) >= 2:
            multi_kp_lessons += 1
        if meta_obj.category in cat_lessons:
            cat_lessons[meta_obj.category].add(ref_id)
        for sc in meta_obj.secondary_categories:
            if sc in cat_lessons:
                cat_lessons[sc].add(ref_id)
        for st_code in meta_obj.stage_codes:
            if st_code in stage_lessons:
                stage_lessons[st_code].add(ref_id)
        for kp_id in meta_obj.knowledge_points:
            if kp_id in kp_lessons:
                kp_lessons[kp_id].append(ref_id)
                kp_obj = cat.kp_map[kp_id]
                cat_lessons[kp_obj.category].add(ref_id)
                stage_lessons[kp_obj.stage].add(ref_id)
            else:
                dangling_refs.append({"lesson": ref_id, "knowledge_point": kp_id})

    for pk, les in lessons:
        ref_id = f"{pk}/{les.id}"
        for ch in les.hanzi or []:
            if "\u4e00" <= str(ch) <= "\u9fff":
                covered_hanzi.add(str(ch))
        _accumulate_meta(ref_id, les.meta)

    # 纳入全量分年级识字大纲按需单元（仅全站或指定 hanzi-curriculum 时统计，不干扰单包统计）
    from . import hanzi_bank

    if pack_id is None or pack_id == hanzi_bank.VIRTUAL_PACK_ID:
        for pk, u in hanzi_bank.iter_all_unit_summaries():
            total_lesson_count += 1
            ref_id = f"{pk}/{u['unit_id']}"
            for ch in u.get("chars") or []:
                if "\u4e00" <= str(ch) <= "\u9fff":
                    covered_hanzi.add(str(ch))
            u_meta = LessonMeta.model_validate(u["meta"]) if u.get("meta") else None
            _accumulate_meta(ref_id, u_meta)

    # 筛选目标知识点集合
    target_kps = [
        kp
        for kp in cat.knowledge_points
        if (not category or kp.category == category) and (not stage or kp.stage == stage)
    ]

    covered_kps = [kp for kp in target_kps if len(kp_lessons[kp.id]) > 0]
    uncovered_kps = [kp for kp in target_kps if len(kp_lessons[kp.id]) == 0]
    weak_kps = [kp for kp in target_kps if len(kp_lessons[kp.id]) == 1]

    total_kp_cnt = len(target_kps)
    cov_kp_cnt = len(covered_kps)
    cov_pct = round((cov_kp_cnt / total_kp_cnt) * 100, 1) if total_kp_cnt else 0.0

    # 分学科统计
    by_category: list[dict[str, Any]] = []
    for c in cat.categories:
        if category and c.id != category:
            continue
        c_kps = [kp for kp in target_kps if kp.category == c.id]
        c_cov = [kp for kp in c_kps if len(kp_lessons[kp.id]) > 0]
        c_uncov = [kp for kp in c_kps if len(kp_lessons[kp.id]) == 0]
        c_weak = [kp for kp in c_kps if len(kp_lessons[kp.id]) == 1]
        c_tot = len(c_kps)
        c_sample = c_uncov if include_all_gaps else c_uncov[:gap_sample_limit]
        by_category.append(
            {
                "category": c.id,
                "name": c.name,
                "domain": c.domain,
                "total": c_tot,
                "covered": len(c_cov),
                "uncovered": len(c_uncov),
                "planned_only": len(c_uncov),
                "weak": len(c_weak),
                "coverage_pct": round((len(c_cov) / c_tot) * 100, 1) if c_tot else 0.0,
                "lesson_count": len(cat_lessons.get(c.id, set())),
                "missing_points_total": len(c_uncov),
                "missing_points": [
                    {"id": kp.id, "name": kp.name, "stage": kp.stage, "difficulty": kp.difficulty}
                    for kp in c_sample
                ],
            }
        )

    # 分学段/年级统计
    by_stage: list[dict[str, Any]] = []
    for st in sorted(cat.stages, key=lambda s: s.order):
        if stage and st.id != stage:
            continue
        s_kps = [kp for kp in target_kps if kp.stage == st.id]
        s_cov = [kp for kp in s_kps if len(kp_lessons[kp.id]) > 0]
        s_uncov = [kp for kp in s_kps if len(kp_lessons[kp.id]) == 0]
        s_tot = len(s_kps)
        s_sample = s_uncov if include_all_gaps else s_uncov[:gap_sample_limit]
        by_stage.append(
            {
                "stage": st.id,
                "stage_group": st.stage_group or st.id,
                "name": st.name,
                "age_range": st.age_range,
                "total": s_tot,
                "covered": len(s_cov),
                "uncovered": len(s_uncov),
                "planned_only": len(s_uncov),
                "coverage_pct": round((len(s_cov) / s_tot) * 100, 1) if s_tot else 0.0,
                "lesson_count": len(stage_lessons.get(st.id, set())),
                "missing_points_total": len(s_uncov),
                "missing_points": [
                    {"id": kp.id, "name": kp.name, "category": kp.category, "difficulty": kp.difficulty}
                    for kp in s_sample
                ],
            }
        )

    hanzi_cov = compute_hanzi_coverage(
        covered_hanzi,
        hanzi_curriculum,
        include_all_missing=include_all_missing_hanzi,
    )
    catalog_integrity_errors = validate_catalog_integrity(cat)

    uncovered_items = []
    for kp in uncovered_kps:
        item: dict[str, Any] = {
            "id": kp.id,
            "name": kp.name,
            "category": kp.category,
            "stage": kp.stage,
            "difficulty": kp.difficulty,
        }
        if include_all_gaps:
            item["coverage_state"] = "planned_only"
            item["source"] = kp.source
            item["module_id"] = kp.module_id
            item["prerequisites"] = list(kp.prerequisites)
        uncovered_items.append(item)

    return {
        "catalog_version": cat.version,
        "scope": {
            "pack_id": pack_id or "all",
            "category": category or "all",
            "stage": stage or "all",
            "include_sample": include_sample,
        },
        "summary": {
            "total_lessons": total_lesson_count,
            "lessons_with_meta": lessons_with_meta,
            "meta_coverage_pct": round((lessons_with_meta / total_lesson_count) * 100, 1) if total_lesson_count else 0.0,
            "multi_kp_lessons": multi_kp_lessons,
            "total_knowledge_points": total_kp_cnt,
            "covered_knowledge_points": cov_kp_cnt,
            "lesson_covered_count": cov_kp_cnt,
            "uncovered_count": len(uncovered_kps),
            "planned_only_count": len(uncovered_kps),
            "weak_count": len(weak_kps),
            "coverage_pct": cov_pct,
            "dangling_refs_count": len(dangling_refs),
            "total_hanzi_covered": len(covered_hanzi),
            "catalog_stages_count": len(cat.stages),
            "catalog_categories_count": len(cat.categories),
            "catalog_dag_ok": len(catalog_integrity_errors) == 0,
        },
        "by_category": by_category,
        "by_stage": by_stage,
        "gaps": {
            "uncovered": uncovered_items,
            "weak": [
                {
                    "id": kp.id,
                    "name": kp.name,
                    "category": kp.category,
                    "stage": kp.stage,
                    "difficulty": kp.difficulty,
                    "lessons": kp_lessons[kp.id],
                }
                for kp in weak_kps
            ],
        },
        "hanzi_coverage": hanzi_cov,
    }


def query_hanzi_stage(
    courses: "CourseStore",
    stage_id: str,
    *,
    offset: int = 0,
    limit: int = 100,
    status: Literal["all", "covered", "missing"] = "all",
    pack_id: str | None = None,
    include_sample: bool = False,
    dynamic_lessons: list[tuple[str, "Lesson", int]] | None = None,
) -> dict[str, Any] | None:
    """弱网按需分页查询单个学段的权威识字表及每个汉字的覆盖状态。"""
    hc = load_hanzi_curriculum()
    target_stage = next((s for s in hc.get("stages", []) if s["id"] == stage_id), None)
    if target_stage is None:
        return None
    lessons = _collect_lessons(
        courses,
        pack_id=pack_id,
        include_sample=include_sample,
        dynamic_lessons=dynamic_lessons,
    )
    char_lessons: dict[str, list[str]] = {}
    for pk, les in lessons:
        for ch in les.hanzi or []:
            char_lessons.setdefault(str(ch), []).append(f"{pk}/{les.id}")

    from . import hanzi_bank

    entry_map: dict[str, dict[str, Any]] = {}
    shard = hanzi_bank.load_stage_shard(stage_id)
    if shard:
        for u in shard.get("units", []):
            uid = u["unit_id"]
            for e in u.get("entries", []):
                ch = str(e["char"])
                entry_map[ch] = e
                if pack_id is None or pack_id == hanzi_bank.VIRTUAL_PACK_ID:
                    char_lessons.setdefault(ch, []).append(f"{hanzi_bank.VIRTUAL_PACK_ID}/{uid}")

    all_chars: list[str] = list(target_stage.get("chars") or [])
    items_full = []
    cov_cnt = 0
    for ch in all_chars:
        lids = char_lessons.get(ch, [])
        is_cov = len(lids) > 0
        if is_cov:
            cov_cnt += 1
        if status == "covered" and not is_cov:
            continue
        if status == "missing" and is_cov:
            continue
        em = entry_map.get(ch)
        row_item: dict[str, Any] = {"char": ch, "covered": is_cov, "lessons": lids[:5]}
        if em:
            row_item["pinyin"] = em.get("pinyin", "")
            row_item["radical"] = em.get("radical", "")
            row_item["write_required"] = bool(em.get("write_required"))
            row_item["unit_id"] = em.get("unit_id", "")
            row_item["words"] = list(em.get("words") or [])[:3]
        items_full.append(row_item)

    page = items_full[offset : offset + limit]
    target_cnt = len(all_chars)
    return {
        "stage": {
            "id": target_stage["id"],
            "name": target_stage["name"],
            "age_range": target_stage.get("age_range", ""),
            "source": target_stage.get("source", ""),
            "target_count": target_cnt,
            "covered_count": cov_cnt,
            "missing_count": target_cnt - cov_cnt,
            "coverage_pct": round((cov_cnt / target_cnt) * 100, 1) if target_cnt else 0.0,
        },
        "filter": {"status": status, "offset": offset, "limit": limit, "total_matched": len(items_full)},
        "items": page,
    }
