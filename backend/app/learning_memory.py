"""孩子细颗粒度学习程度持久化记忆档案（目标 #714）。

设计铁律：
1. 严格物理隔离：仅落盘于启蒙岛持久卷 `<learning_memory_dir>/profile_<pid>.md`（线上为 `/data/learning_memory/profile_<pid>.md`），
   严禁读取或写入属主个人全局记忆 `/data/memory/*.md`；文件路径完全由后端按认证后的 `profile_id` 拼接，绝不接受外部路径参数。
2. 四道防误写护栏：
   - 不提供整文件覆盖接口，仅允许结构化增量 patch；
   - 单次 patch 最多 5 条操作、单条文本 ≤ 120 字；
   - AI 不可删除已掌握记录（永久删除仅限家长算术锁），且 AI 演示/代玩局绝不自动晋级为 `mastered`；
   - 每次写入前自动保存历史快照（保留最近 20 版），家长看板支持一键回滚。
3. 防膨胀硬上限：Markdown 文件硬上限 16 KB（顶部速览 + 分学科细颗粒度表格 + 滚动最近 10 条里程碑）。
"""
from __future__ import annotations

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ALLOWED_DOMAINS = ("math", "literacy", "pinyin", "coding", "english", "science")
ALLOWED_STATUSES = ("mastered", "learning", "needs_review", "unstarted")
STATUS_BADGES = {
    "mastered": "✅ 已熟练",
    "learning": "🟡 学习中",
    "needs_review": "🔁 需巩固",
    "unstarted": "⬜ 未接触",
}
DOMAIN_LABELS = {
    "math": "数学与数感",
    "literacy": "识字与语言表达",
    "pinyin": "拼音",
    "coding": "编程与逻辑",
    "english": "英语启蒙",
    "science": "科普与习惯",
}
MAX_OPS_PER_PATCH = 5
MAX_TEXT_LEN = 120
MAX_REVISIONS_KEEP = 20
MAX_MARKDOWN_BYTES = 16 * 1024
MAX_MILESTONES_IN_MD = 10
SKILL_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,63}$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SNAKE_EN_RE = re.compile(r"[a-z]+_[a-z0-9_]+")

# 常见历史/测试扩展 skill_tag 中文能力映射（补全 knowledge_catalog.json 173 项之外的别名）
EXTRA_SKILL_LABELS: dict[str, tuple[str, str]] = {
    "add_within_10": ("10 以内加法运算", "math"),
    "add_within_20": ("20 以内加法运算", "math"),
    "add_sub_within_10": ("10 以内加减法", "math"),
    "add_sub_within_20": ("20 以内加减法", "math"),
    "mul_div_intro": ("乘除法启蒙", "math"),
    "count_within_5": ("5 以内点数", "math"),
    "count_within_10": ("10 以内点数", "math"),
    "count_within_20": ("20 以内点数", "math"),
    "pinyin_tones": ("拼音四声调", "pinyin"),
    "hanzi_sun_moon": ("象形识字：日月自然", "literacy"),
    "hanzi_demo": ("趣味识字体验", "literacy"),
    "oral_story": ("看图口语讲故事", "literacy"),
    "maze_g3_cond_01": ("条件判断迷宫（基础）", "coding"),
    "maze_g3_cond_02": ("条件判断迷宫（进阶）", "coding"),
    "w08_cap": ("第 8 周综合能力挑战", "math"),
    "ai_creative_design": ("AI 创意造物与表达", "coding"),
    "ocean_engineering_creativity": ("海洋工程创意设计", "science"),
    "imaginative_story_creation": ("想象力造物与情境表达", "literacy"),
    "future_invention_design": ("未来发明工程创意", "coding"),
}


@lru_cache(maxsize=1)
def _load_catalog_skill_entries() -> tuple[dict[str, str], list[dict[str, str]]]:
    """加载 backend/data/knowledge_catalog.json 全量 skill_tag → 中文名称映射与选项表。"""
    cat_path = Path(__file__).resolve().parents[1] / "data" / "knowledge_catalog.json"
    label_map: dict[str, str] = {}
    options: list[dict[str, str]] = []
    if cat_path.is_file():
        try:
            raw = json.loads(cat_path.read_text("utf-8"))
            for kp in raw.get("knowledge_points") or []:
                tag = str(kp.get("skill_tag") or "").strip().lower()
                name = str(kp.get("name") or "").strip()
                dom = str(kp.get("domain") or "math").strip()
                if tag and name:
                    label_map[tag] = name
                    options.append({"domain": dom, "skill_tag": tag, "label": name})
        except Exception:
            pass
    for tag, (name, dom) in EXTRA_SKILL_LABELS.items():
        if tag not in label_map:
            label_map[tag] = name
            options.append({"domain": dom, "skill_tag": tag, "label": name})
    return label_map, options


def list_skill_options() -> list[dict[str, str]]:
    """返回全量中文知识点选项（供家长看板快捷选择，避免手敲英文 skill_tag）。"""
    _map, options = _load_catalog_skill_entries()
    return list(options)


def resolve_skill_label(
    skill_tag: str | None,
    label: str | None = None,
    domain: str | None = None,
) -> str:
    """将英文 skill_tag 映射为家长一眼读懂的自然中文能力名，杜绝裸露下划线英文标识。"""
    clean_lbl = _clean_text(label, 80) if label else ""
    if clean_lbl and _CJK_RE.search(clean_lbl) and not _SNAKE_EN_RE.search(clean_lbl):
        return clean_lbl

    tag = str(skill_tag or "").strip().lower()
    if tag:
        label_map, _ = _load_catalog_skill_entries()
        if tag in label_map:
            return label_map[tag]
        if tag in EXTRA_SKILL_LABELS:
            return EXTRA_SKILL_LABELS[tag][0]
        # 常见数值规则智能中文翻译兜底（如 add_within_50 / sub_within_20 / count_1_20）
        m_add = re.fullmatch(r"add_within_(\d+)", tag)
        if m_add:
            return f"{m_add.group(1)} 以内加法"
        m_sub = re.fullmatch(r"sub_within_(\d+)", tag)
        if m_sub:
            return f"{m_sub.group(1)} 以内减法"
        m_addsub = re.fullmatch(r"add_sub_within_(\d+)", tag)
        if m_addsub:
            return f"{m_addsub.group(1)} 以内加减法"
        m_cnt = re.fullmatch(r"count(?:_within)?_(\d+)(?:_(\d+))?", tag)
        if m_cnt:
            if m_cnt.group(2):
                return f"{m_cnt.group(1)}～{m_cnt.group(2)} 点数"
            return f"{m_cnt.group(1)} 以内点数"

    dom_name = DOMAIN_LABELS.get(str(domain or ""), "综合学习")
    return f"{dom_name}练习要点"


def _clean_text(val: str | None, max_len: int = MAX_TEXT_LEN) -> str:
    if not val:
        return ""
    s = re.sub(r"[\r\n\t\x00-\x1f\x7f]+", " ", str(val)).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:max_len]


def _md_cell(val: str) -> str:
    return val.replace("|", "｜").replace("\n", " ").strip() or "—"


class MemoryPatchOp(BaseModel):
    op: Literal[
        "upsert_skill",
        "delete_skill",
        "add_mistake_pair",
        "resolve_mistake",
        "append_milestone",
        "update_traits",
    ]
    # upsert_skill / delete_skill
    domain: str | None = None
    skill_tag: str | None = None
    label: str | None = Field(default=None, max_length=80)
    status: Literal["mastered", "learning", "needs_review", "unstarted"] | None = None
    boundary_note: str | None = Field(default=None, max_length=MAX_TEXT_LEN)
    stuck_point: str | None = Field(default=None, max_length=MAX_TEXT_LEN)
    practice_delta: int = Field(default=0, ge=0, le=50)
    recent_accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    # add_mistake_pair / resolve_mistake
    left: str | None = Field(default=None, max_length=16)
    right: str | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=MAX_TEXT_LEN)
    # append_milestone
    category: str | None = Field(default=None, max_length=32)
    text: str | None = Field(default=None, max_length=MAX_TEXT_LEN)
    day: str | None = Field(default=None, max_length=16)
    # update_traits
    age_pace: str | None = Field(default=None, max_length=MAX_TEXT_LEN)
    interests: list[str] | None = Field(default=None, max_length=16)
    learning_hanzi: list[str] | None = Field(default=None, max_length=32)
    oral_note: str | None = Field(default=None, max_length=MAX_TEXT_LEN)

    @model_validator(mode="after")
    def _validate_op(self) -> "MemoryPatchOp":
        if self.op in ("upsert_skill", "delete_skill"):
            if not self.domain or self.domain not in ALLOWED_DOMAINS:
                raise ValueError(f"domain 必须是 {ALLOWED_DOMAINS} 之一")
            tag = (self.skill_tag or "").strip().lower()
            if not SKILL_TAG_RE.match(tag):
                raise ValueError("skill_tag 必须是 2~64 位小写字母/数字/下划线/连字符")
            self.skill_tag = tag
        elif self.op in ("add_mistake_pair", "resolve_mistake"):
            if not (self.left and self.left.strip() and self.right and self.right.strip()):
                raise ValueError("易混字对必须提供 left 和 right")
        elif self.op == "append_milestone":
            if not (self.text and self.text.strip()):
                raise ValueError("里程碑必须提供 text")
        return self


class LearningMemoryPatchRequest(BaseModel):
    profile_id: int | None = None
    ops: list[MemoryPatchOp] = Field(min_length=1, max_length=MAX_OPS_PER_PATCH)
    summary: str = Field(default="", max_length=MAX_TEXT_LEN)
    game_session_id: str | None = Field(default=None, max_length=80)


def profile_memory_path(memory_dir: Path, profile_id: int) -> Path:
    """安全拼接孩子学习档案文件路径：绝不接受外部路径参数，杜绝路径穿越与 /data/memory 串味。"""
    resolved_dir = memory_dir.resolve()
    if str(resolved_dir) == "/data/memory" or str(resolved_dir).startswith("/data/memory/"):
        raise ValueError("学习记忆档案严禁访问 /data/memory 目录")
    pid = int(profile_id)
    if pid <= 0:
        raise ValueError("非法 profile_id")
    target = (resolved_dir / f"profile_{pid}.md").resolve()
    if target.parent != resolved_dir:
        raise ValueError("检测到非法路径穿越")
    return target


def delete_memory_file(memory_dir: Path, profile_id: int) -> bool:
    try:
        p = profile_memory_path(memory_dir, profile_id)
        if p.exists():
            p.unlink()
            return True
    except Exception:
        pass
    return False


def _ensure_meta(conn: sqlite3.Connection, pid: int, now: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM learning_memory_meta WHERE profile_id=?", (pid,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO learning_memory_meta(profile_id,version,age_pace,interests_json,learning_hanzi_json,"
            "mistake_pairs_json,oral_note,milestones_json,updated_at) VALUES (?,1,'','[]','[]','[]','','[]',?)",
            (pid, now),
        )
        row = conn.execute("SELECT * FROM learning_memory_meta WHERE profile_id=?", (pid,)).fetchone()
    return row


def _fetch_state(conn: sqlite3.Connection, profile: sqlite3.Row, now: str) -> dict[str, Any]:
    pid = int(profile["id"])
    meta_row = _ensure_meta(conn, pid, now)
    skills = []
    for r in conn.execute(
        "SELECT domain, skill_tag, label, status, boundary_note, stuck_point, practice_count, recent_accuracy, updated_at "
        "FROM learning_skills WHERE profile_id=? ORDER BY domain, id",
        (pid,),
    ).fetchall():
        item = dict(r)
        item["display_label"] = resolve_skill_label(item.get("skill_tag"), item.get("label"), item.get("domain"))
        skills.append(item)
    known_hanzi = [
        r["hanzi"]
        for r in conn.execute(
            "SELECT hanzi FROM known_hanzi WHERE profile_id=? ORDER BY first_seen, hanzi",
            (pid,),
        ).fetchall()
    ]
    return {
        "profile_id": pid,
        "nickname": profile["nickname"],
        "version": int(meta_row["version"]),
        "updated_at": meta_row["updated_at"],
        "age_pace": meta_row["age_pace"] or "",
        "interests": json.loads(meta_row["interests_json"] or "[]"),
        "learning_hanzi": json.loads(meta_row["learning_hanzi_json"] or "[]"),
        "known_hanzi": known_hanzi,
        "mistake_pairs": json.loads(meta_row["mistake_pairs_json"] or "[]"),
        "oral_note": meta_row["oral_note"] or "",
        "milestones": json.loads(meta_row["milestones_json"] or "[]"),
        "skills": skills,
    }


def _domain_one_liner(domain: str, skills: list[dict[str, Any]], known_hanzi: list[str], mistake_pairs: list[dict[str, Any]]) -> str:
    dom_skills = [s for s in skills if s["domain"] == domain]
    if domain == "literacy":
        parts = [f"已稳认 {len(known_hanzi)} 个汉字" if known_hanzi else "识字刚起步"]
        open_pairs = [f"{m['left']}/{m['right']}" for m in mistake_pairs if not m.get("resolved")]
        if open_pairs:
            parts.append(f"易混淆「{'」「'.join(open_pairs[:3])}」")
        if dom_skills:
            parts.append("、".join(f"{s.get('display_label') or resolve_skill_label(s['skill_tag'], s.get('label'), domain)}({STATUS_BADGES.get(s['status'], s['status'])})" for s in dom_skills[:3]))
        return "；".join(parts)
    if not dom_skills:
        return "尚未记录细分知识点"
    mastered = [s.get("display_label") or resolve_skill_label(s["skill_tag"], s.get("label"), domain) for s in dom_skills if s["status"] == "mastered"]
    learning = [s.get("display_label") or resolve_skill_label(s["skill_tag"], s.get("label"), domain) for s in dom_skills if s["status"] in ("learning", "needs_review")]
    parts = []
    if mastered:
        parts.append(f"已熟练：{'、'.join(mastered[:4])}")
    if learning:
        parts.append(f"进行中/巩固：{'、'.join(learning[:4])}")
    if not parts:
        parts.append(f"已登记 {len(dom_skills)} 项知识点")
    return "；".join(parts)


def render_markdown(state: dict[str, Any], *, tz_label: str = "Asia/Shanghai") -> str:
    pid = state["profile_id"]
    nickname = _clean_text(state.get("nickname") or "小探险家", 32)
    ver = state.get("version", 1)
    updated_at = state.get("updated_at") or ""
    skills: list[dict[str, Any]] = state.get("skills") or []
    known_hanzi: list[str] = state.get("known_hanzi") or []
    learning_hanzi: list[str] = state.get("learning_hanzi") or []
    mistake_pairs: list[dict[str, Any]] = state.get("mistake_pairs") or []
    milestones: list[dict[str, Any]] = state.get("milestones") or []

    lines: list[str] = [
        f"# 学习程度记忆档案 · {nickname}（profile_id: {pid}）",
        f"> 最近更新：{updated_at}（{tz_label}）｜版本号：v{ver}｜状态说明：✅已熟练 / 🟡学习中 / 🔁需巩固 / ⬜未接触",
        "",
        "## 一、快速总览（AI 开场速读）",
        f"- **年龄段与节奏**：{state.get('age_pace') or '4~5 岁启蒙阶段，循序渐进边玩边学。'}",
        f"- **兴趣偏好**：{'、'.join(state.get('interests') or []) or '待在互动中持续观察记录'}",
        "- **当前能力边界一句话**：",
        f"  - 数学：{_domain_one_liner('math', skills, known_hanzi, mistake_pairs)}",
        f"  - 识字：{_domain_one_liner('literacy', skills, known_hanzi, mistake_pairs)}",
        f"  - 拼音：{_domain_one_liner('pinyin', skills, known_hanzi, mistake_pairs)}",
        f"  - 编程/英语/科普：{_domain_one_liner('coding', skills, known_hanzi, mistake_pairs)} / {_domain_one_liner('english', skills, known_hanzi, mistake_pairs)} / {_domain_one_liner('science', skills, known_hanzi, mistake_pairs)}",
        "",
        "## 二、数学与数感（math）",
        "| 细分知识点 (`skill_tag`) | 当前状态 | 掌握边界与具体说明 | 最近正确率 / 次数 | 典型卡壳点 |",
        "|---|---|---|---|---|",
    ]
    math_skills = [s for s in skills if s["domain"] == "math"]
    if math_skills:
        for s in math_skills:
            acc = f"{round(float(s['recent_accuracy']) * 100)}%" if s.get("recent_accuracy") is not None else "—"
            cnt = f"{int(s.get('practice_count') or 0)}次"
            tag_disp = f"`{s['skill_tag']}`" + (f"（{_md_cell(s['label'])}）" if s.get("label") else "")
            lines.append(
                f"| {tag_disp} | {STATUS_BADGES.get(s['status'], s['status'])} | {_md_cell(s.get('boundary_note') or '')} | {acc} / {cnt} | {_md_cell(s.get('stuck_point') or '无')} |"
            )
    else:
        lines.append("| 暂无记录 | ⬜ 未接触 | 待通过数学互动逐步记录（如几以内点数、加减、进退位、乘除启蒙） | — | 无 |")

    lines.extend([
        "",
        "## 三、识字与语言表达（literacy）",
        f"- **累计已熟练汉字（{len(known_hanzi)} 字）**：{'、'.join(known_hanzi[:120]) if known_hanzi else '暂无'}",
        f"- **正在学 / 需复习生字（{len(learning_hanzi)} 字）**：{'、'.join(learning_hanzi[:40]) if learning_hanzi else '暂无'}",
    ])
    open_mistakes = [m for m in mistake_pairs if not m.get("resolved")]
    if open_mistakes:
        lines.append("- **典型易混字对**：")
        for m in open_mistakes[:12]:
            lines.append(f"  - 🔁 `{_md_cell(m['left'])}` vs `{_md_cell(m['right'])}`（{_md_cell(m.get('note') or '待复测')}）")
    else:
        lines.append("- **典型易混字对**：暂无")
    lines.append(f"- **口语与表达**：{state.get('oral_note') or '待互动记录'}")
    lit_skills = [s for s in skills if s["domain"] == "literacy"]
    if lit_skills:
        lines.append("| 细分知识点 (`skill_tag`) | 当前状态 | 具体说明 | 典型卡壳点 |")
        lines.append("|---|---|---|---|")
        for s in lit_skills:
            tag_disp = f"`{s['skill_tag']}`" + (f"（{_md_cell(s['label'])}）" if s.get("label") else "")
            lines.append(
                f"| {tag_disp} | {STATUS_BADGES.get(s['status'], s['status'])} | {_md_cell(s.get('boundary_note') or '')} | {_md_cell(s.get('stuck_point') or '无')} |"
            )

    lines.extend([
        "",
        "## 四、拼音（pinyin）",
        "| 维度 (`skill_tag`) | 当前状态 | 具体明细 | 典型卡壳点 |",
        "|---|---|---|---|",
    ])
    pinyin_skills = [s for s in skills if s["domain"] == "pinyin"]
    if pinyin_skills:
        for s in pinyin_skills:
            tag_disp = f"`{s['skill_tag']}`" + (f"（{_md_cell(s['label'])}）" if s.get("label") else "")
            lines.append(
                f"| {tag_disp} | {STATUS_BADGES.get(s['status'], s['status'])} | {_md_cell(s.get('boundary_note') or '')} | {_md_cell(s.get('stuck_point') or '无')} |"
            )
    else:
        lines.append("| 暂无记录 | ⬜ 未接触 | 待记录单韵母、声母分组、四声调与两拼/三拼进度 | 无 |")

    lines.extend(["", "## 五、其他领域（编程 `coding` / 英语 `english` / 科普 `science`）"])
    for dom in ("coding", "english", "science"):
        d_skills = [s for s in skills if s["domain"] == dom]
        if d_skills:
            desc = "；".join(
                f"{STATUS_BADGES.get(s['status'], s['status'])} `{s['skill_tag']}`({s.get('boundary_note') or s.get('label') or ''})"
                for s in d_skills[:8]
            )
        else:
            desc = "暂未记录"
        lines.append(f"- **{DOMAIN_LABELS[dom]} (`{dom}`)**：{desc}")

    lines.extend(["", f"## 六、最近成长里程碑（滚动保留最近 {MAX_MILESTONES_IN_MD} 条）"])
    recent_ms = milestones[:MAX_MILESTONES_IN_MD]
    if recent_ms:
        for idx, ms in enumerate(recent_ms, start=1):
            cat = f"【{ms['category']}】" if ms.get("category") else ""
            lines.append(f"{idx}. `{ms.get('day') or ''}` · {cat}{ms.get('text') or ''}")
    else:
        lines.append("1. 暂无里程碑记录，完成首次学习突破后自动写入。")

    md = "\n".join(lines).strip() + "\n"
    encoded = md.encode("utf-8")
    if len(encoded) > MAX_MARKDOWN_BYTES:
        # 严格守住 16KB 防膨胀硬上限（按字符边界安全截断并附提示）
        suffix = "\n\n> （已触发 16KB 档案上限保护，更早明细已归档至 SQLite 历史快照）\n"
        budget = MAX_MARKDOWN_BYTES - len(suffix.encode("utf-8"))
        md = encoded[:budget].decode("utf-8", errors="ignore").rstrip() + suffix
    return md


def _write_markdown(memory_dir: Path, pid: int, md: str) -> Path:
    path = profile_memory_path(memory_dir, pid)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(md, encoding="utf-8")
    tmp.replace(path)
    return path


def _save_revision(
    conn: sqlite3.Connection,
    pid: int,
    state: dict[str, Any],
    md: str,
    *,
    actor: str,
    summary: str,
    now: str,
) -> int:
    snap = {
        "version": state["version"],
        "age_pace": state["age_pace"],
        "interests": state["interests"],
        "learning_hanzi": state["learning_hanzi"],
        "mistake_pairs": state["mistake_pairs"],
        "oral_note": state["oral_note"],
        "milestones": state["milestones"],
        "skills": state["skills"],
    }
    cur = conn.execute(
        "INSERT INTO learning_memory_revisions(profile_id,version,actor,summary,snapshot_json,markdown,created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (pid, state["version"], actor, _clean_text(summary, 120), json.dumps(snap, ensure_ascii=False), md, now),
    )
    # 仅保留最近 20 版快照
    old_ids = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM learning_memory_revisions WHERE profile_id=? ORDER BY id DESC LIMIT -1 OFFSET ?",
            (pid, MAX_REVISIONS_KEEP),
        ).fetchall()
    ]
    if old_ids:
        conn.executemany("DELETE FROM learning_memory_revisions WHERE id=?", [(i,) for i in old_ids])
    return int(cur.lastrowid)


def get_learning_memory(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    memory_dir: Path,
    *,
    now: str,
    section: str = "summary",
    domain: str | None = None,
    include_revisions: bool = False,
) -> dict[str, Any]:
    pid = int(profile["id"])
    state = _fetch_state(conn, profile, now)
    conn.commit()
    md = render_markdown(state)
    path = profile_memory_path(memory_dir, pid)
    if not path.exists():
        _write_markdown(memory_dir, pid, md)

    if domain:
        if domain not in ALLOWED_DOMAINS:
            raise ValueError(f"未知 domain={domain!r}，可选: {ALLOWED_DOMAINS}")
        dom_skills = [s for s in state["skills"] if s["domain"] == domain]
        out: dict[str, Any] = {
            "profile_id": pid,
            "nickname": state["nickname"],
            "version": state["version"],
            "updated_at": state["updated_at"],
            "section": f"domain:{domain}",
            "domain": domain,
            "skills": dom_skills,
            "file_name": path.name,
            "file_bytes": len(md.encode("utf-8")),
        }
        if domain == "literacy":
            out["known_hanzi"] = state["known_hanzi"]
            out["learning_hanzi"] = state["learning_hanzi"]
            out["mistake_pairs"] = state["mistake_pairs"]
            out["oral_note"] = state["oral_note"]
        return out

    summary_obj = {
        "age_pace": state["age_pace"],
        "interests": state["interests"],
        "known_hanzi_count": len(state["known_hanzi"]),
        "learning_hanzi": state["learning_hanzi"],
        "open_mistake_pairs": [m for m in state["mistake_pairs"] if not m.get("resolved")],
        "domain_overview": {
            d: _domain_one_liner(d, state["skills"], state["known_hanzi"], state["mistake_pairs"])
            for d in ALLOWED_DOMAINS
        },
        "recent_milestones": state["milestones"][:5],
        "skills_count": len(state["skills"]),
        "mastered_count": sum(1 for s in state["skills"] if s["status"] == "mastered"),
    }

    res: dict[str, Any] = {
        "profile_id": pid,
        "nickname": state["nickname"],
        "version": state["version"],
        "updated_at": state["updated_at"],
        "section": section,
        "summary": summary_obj,
        "file_name": path.name,
        "file_bytes": len(md.encode("utf-8")),
    }
    if section == "full":
        res["skills"] = state["skills"]
        res["skill_options"] = list_skill_options()
        res["known_hanzi"] = state["known_hanzi"]
        res["learning_hanzi"] = state["learning_hanzi"]
        res["mistake_pairs"] = state["mistake_pairs"]
        res["oral_note"] = state["oral_note"]
        res["milestones"] = state["milestones"][:MAX_MILESTONES_IN_MD]
        res["markdown"] = md
    if include_revisions:
        revs = [
            {
                "id": r["id"],
                "version": r["version"],
                "actor": r["actor"],
                "summary": r["summary"],
                "created_at": r["created_at"],
            }
            for r in conn.execute(
                "SELECT id, version, actor, summary, created_at FROM learning_memory_revisions "
                "WHERE profile_id=? ORDER BY id DESC LIMIT ?",
                (pid, MAX_REVISIONS_KEEP),
            ).fetchall()
        ]
        res["revisions"] = revs
    return res


def patch_learning_memory(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    memory_dir: Path,
    ops: list[MemoryPatchOp],
    *,
    actor: Literal["agent", "parent"] = "agent",
    summary: str = "",
    day: str,
    now: str,
    is_demo_session: bool = False,
) -> dict[str, Any]:
    if not ops or len(ops) > MAX_OPS_PER_PATCH:
        raise ValueError(f"单次增量更新仅允许 1~{MAX_OPS_PER_PATCH} 条操作")
    pid = int(profile["id"])
    before_state = _fetch_state(conn, profile, now)
    before_md = render_markdown(before_state)

    existing_skills = {(s["domain"], s["skill_tag"]): s for s in before_state["skills"]}

    # 护栏预检（全部合法后再写入，确保原子性）
    for item in ops:
        if item.op == "delete_skill":
            if actor != "parent":
                raise ValueError("AI 不可删除已掌握或已记录的知识点，永久删除仅限家长算术锁操作")
        elif item.op == "upsert_skill":
            key = (item.domain, item.skill_tag)
            prev = existing_skills.get(key)
            if actor == "agent":
                if is_demo_session and item.status == "mastered":
                    raise ValueError("AI 演示/代玩局严禁将知识点晋级为已熟练（mastered）")
                if prev and prev["status"] == "mastered" and item.status == "unstarted":
                    raise ValueError("AI 不可抹除孩子已熟练掌握的知识点记录")

    # 写前自动保存快照
    rev_id = _save_revision(
        conn,
        pid,
        before_state,
        before_md,
        actor=actor,
        summary=summary or f"{actor} 增量更新 ({len(ops)} 条)",
        now=now,
    )

    age_pace = before_state["age_pace"]
    interests = list(before_state["interests"])
    learning_hanzi = list(before_state["learning_hanzi"])
    mistake_pairs = list(before_state["mistake_pairs"])
    oral_note = before_state["oral_note"]
    milestones = list(before_state["milestones"])
    applied: list[str] = []

    for item in ops:
        if item.op == "upsert_skill":
            key = (item.domain, item.skill_tag)
            prev = existing_skills.get(key)
            raw_label = _clean_text(item.label, 80) if item.label is not None else (prev["label"] if prev else "")
            label = raw_label or resolve_skill_label(item.skill_tag, None, item.domain)
            status = item.status or (prev["status"] if prev else "learning")
            boundary_note = (
                _clean_text(item.boundary_note, MAX_TEXT_LEN)
                if item.boundary_note is not None
                else (prev["boundary_note"] if prev else "")
            )
            stuck_point = (
                _clean_text(item.stuck_point, MAX_TEXT_LEN)
                if item.stuck_point is not None
                else (prev["stuck_point"] if prev else "")
            )
            practice_count = (int(prev["practice_count"]) if prev else 0) + int(item.practice_delta or 0)
            recent_acc = item.recent_accuracy if item.recent_accuracy is not None else (prev["recent_accuracy"] if prev else None)
            conn.execute(
                """INSERT INTO learning_skills(profile_id,domain,skill_tag,label,status,boundary_note,stuck_point,
                   practice_count,recent_accuracy,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(profile_id,domain,skill_tag) DO UPDATE SET
                     label=excluded.label, status=excluded.status, boundary_note=excluded.boundary_note,
                     stuck_point=excluded.stuck_point, practice_count=excluded.practice_count,
                     recent_accuracy=excluded.recent_accuracy, updated_at=excluded.updated_at""",
                (pid, item.domain, item.skill_tag, label, status, boundary_note, stuck_point, practice_count, recent_acc, now),
            )
            existing_skills[key] = {
                "domain": item.domain,
                "skill_tag": item.skill_tag,
                "label": label,
                "status": status,
                "boundary_note": boundary_note,
                "stuck_point": stuck_point,
                "practice_count": practice_count,
                "recent_accuracy": recent_acc,
                "updated_at": now,
            }
            applied.append(f"upsert_skill:{item.domain}:{item.skill_tag}={status}")
        elif item.op == "delete_skill":
            conn.execute(
                "DELETE FROM learning_skills WHERE profile_id=? AND domain=? AND skill_tag=?",
                (pid, item.domain, item.skill_tag),
            )
            existing_skills.pop((item.domain, item.skill_tag), None)
            applied.append(f"delete_skill:{item.domain}:{item.skill_tag}")
        elif item.op == "add_mistake_pair":
            left = _clean_text(item.left, 16)
            right = _clean_text(item.right, 16)
            note = _clean_text(item.note, MAX_TEXT_LEN)
            found = False
            for m in mistake_pairs:
                if {m.get("left"), m.get("right")} == {left, right}:
                    m["note"] = note or m.get("note", "")
                    m["resolved"] = False
                    m["updated_at"] = now
                    found = True
                    break
            if not found:
                mistake_pairs.insert(0, {"left": left, "right": right, "note": note, "resolved": False, "updated_at": now})
            mistake_pairs = mistake_pairs[:24]
            applied.append(f"add_mistake_pair:{left}/{right}")
        elif item.op == "resolve_mistake":
            left = _clean_text(item.left, 16)
            right = _clean_text(item.right, 16)
            for m in mistake_pairs:
                if {m.get("left"), m.get("right")} == {left, right}:
                    m["resolved"] = True
                    m["updated_at"] = now
            applied.append(f"resolve_mistake:{left}/{right}")
        elif item.op == "append_milestone":
            ms = {
                "day": _clean_text(item.day or day, 16),
                "category": _clean_text(item.category or "成长记录", 32),
                "text": _clean_text(item.text, MAX_TEXT_LEN),
                "created_at": now,
            }
            milestones.insert(0, ms)
            milestones = milestones[:50]
            applied.append(f"append_milestone:{ms['category']}")
        elif item.op == "update_traits":
            if item.age_pace is not None:
                age_pace = _clean_text(item.age_pace, MAX_TEXT_LEN)
            if item.interests is not None:
                interests = [_clean_text(x, 24) for x in item.interests if _clean_text(x, 24)][:16]
            if item.learning_hanzi is not None:
                learning_hanzi = list(dict.fromkeys(_clean_text(x, 4) for x in item.learning_hanzi if _clean_text(x, 4)))[:32]
            if item.oral_note is not None:
                oral_note = _clean_text(item.oral_note, MAX_TEXT_LEN)
            applied.append("update_traits")

    new_version = int(before_state["version"]) + 1
    conn.execute(
        "UPDATE learning_memory_meta SET version=?, age_pace=?, interests_json=?, learning_hanzi_json=?, "
        "mistake_pairs_json=?, oral_note=?, milestones_json=?, updated_at=? WHERE profile_id=?",
        (
            new_version,
            age_pace,
            json.dumps(interests, ensure_ascii=False),
            json.dumps(learning_hanzi, ensure_ascii=False),
            json.dumps(mistake_pairs, ensure_ascii=False),
            oral_note,
            json.dumps(milestones, ensure_ascii=False),
            now,
            pid,
        ),
    )
    conn.commit()
    after_state = _fetch_state(conn, profile, now)
    after_md = render_markdown(after_state)
    path = _write_markdown(memory_dir, pid, after_md)
    return {
        "ok": True,
        "profile_id": pid,
        "version": new_version,
        "backup_revision_id": rev_id,
        "applied": applied,
        "file_name": path.name,
        "file_bytes": len(after_md.encode("utf-8")),
    }


def rollback_learning_memory(
    conn: sqlite3.Connection,
    profile: sqlite3.Row,
    memory_dir: Path,
    revision_id: int,
    *,
    now: str,
) -> dict[str, Any]:
    pid = int(profile["id"])
    rev = conn.execute(
        "SELECT * FROM learning_memory_revisions WHERE id=? AND profile_id=?",
        (revision_id, pid),
    ).fetchone()
    if rev is None:
        raise KeyError("快照版本不存在")

    before_state = _fetch_state(conn, profile, now)
    before_md = render_markdown(before_state)
    backup_id = _save_revision(
        conn,
        pid,
        before_state,
        before_md,
        actor="parent",
        summary=f"回滚至 v{rev['version']} 前的自动备份",
        now=now,
    )

    snap = json.loads(rev["snapshot_json"])
    new_version = int(before_state["version"]) + 1
    conn.execute("DELETE FROM learning_skills WHERE profile_id=?", (pid,))
    for s in snap.get("skills") or []:
        conn.execute(
            "INSERT INTO learning_skills(profile_id,domain,skill_tag,label,status,boundary_note,stuck_point,"
            "practice_count,recent_accuracy,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                pid,
                s["domain"],
                s["skill_tag"],
                s.get("label", ""),
                s.get("status", "learning"),
                s.get("boundary_note", ""),
                s.get("stuck_point", ""),
                int(s.get("practice_count") or 0),
                s.get("recent_accuracy"),
                s.get("updated_at") or now,
            ),
        )
    conn.execute(
        "UPDATE learning_memory_meta SET version=?, age_pace=?, interests_json=?, learning_hanzi_json=?, "
        "mistake_pairs_json=?, oral_note=?, milestones_json=?, updated_at=? WHERE profile_id=?",
        (
            new_version,
            snap.get("age_pace", ""),
            json.dumps(snap.get("interests") or [], ensure_ascii=False),
            json.dumps(snap.get("learning_hanzi") or [], ensure_ascii=False),
            json.dumps(snap.get("mistake_pairs") or [], ensure_ascii=False),
            snap.get("oral_note", ""),
            json.dumps(snap.get("milestones") or [], ensure_ascii=False),
            now,
            pid,
        ),
    )
    conn.commit()
    after_state = _fetch_state(conn, profile, now)
    after_md = render_markdown(after_state)
    path = _write_markdown(memory_dir, pid, after_md)
    return {
        "ok": True,
        "profile_id": pid,
        "version": new_version,
        "restored_from_revision_id": revision_id,
        "restored_from_version": int(rev["version"]),
        "backup_revision_id": backup_id,
        "file_name": path.name,
        "file_bytes": len(after_md.encode("utf-8")),
    }


def is_skill_mastered(conn: sqlite3.Connection, pid: int, domain: str, skill_tag: str) -> bool:
    if not domain or not skill_tag:
        return False
    row = conn.execute(
        "SELECT status FROM learning_skills WHERE profile_id=? AND domain=? AND skill_tag=?",
        (pid, domain, skill_tag.strip().lower()),
    ).fetchone()
    return bool(row and row["status"] == "mastered")
