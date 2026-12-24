"""阅读策略小侦探（reading_detective）确定性语义校验器（#845 / #790 G-P1-06）。

覆盖统编小学 3–5 年级 4 大阅读策略模式：
1. predict_clue    : 预测小侦探（G3 · 分段悬念解锁 + 放大镜线索句 + 预测选项 + 揭晓对照）
2. question_note   : 提问批注本（G4 · 三色提问便签内容/写法/联系生活启示 + 高价值问题筛选）
3. speed_spotlight : 速读追光灯（G5 · 连词成句防回读追光 + 中心句/关键信息卡片速答）
4. expository_lab  : 说明方法解剖台（G3–G5 · 列数字/作比较/打比方/举例子徽章 + 中心句锁定）

校验重点：
- 段落/句子/语块索引严格边界校验（0 <= idx < len），杜绝越界索引；
- 线索句、提问便签分类、说明方法标签集合与子串线索严格合法性检查；
- 答案 ID 唯一且非空，杜绝无解、重复 ID 或重复选项。
"""
from __future__ import annotations

from typing import Any

VALID_MODES: tuple[str, ...] = (
    "predict_clue",
    "question_note",
    "speed_spotlight",
    "expository_lab",
)

QUESTION_CATEGORIES: tuple[str, ...] = ("content", "craft", "life")

EXPOSITORY_METHODS: tuple[str, ...] = (
    "list_numbers",
    "compare",
    "metaphor",
    "give_example",
)

SCENE_ICONS: tuple[str, ...] = (
    "magnifying_glass",
    "lantern",
    "forest",
    "lighthouse",
    "book",
    "compass",
    "telescope",
    "footprints",
)


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _check_non_empty_str_list(
    prefix: str, field_name: str, items: Any, *, min_len: int, errors: list[str]
) -> list[str]:
    if not isinstance(items, list) or len(items) < min_len:
        errors.append(f"{prefix}: {field_name} requires at least {min_len} non-empty strings")
        return []
    out: list[str] = []
    for i, item in enumerate(items):
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{prefix}: {field_name}[{i}] must be a non-empty string")
        else:
            out.append(item.strip())
    return out


def _check_unique_index_list(
    prefix: str, field_name: str, indices: Any, upper_bound: int, *, min_len: int, errors: list[str]
) -> list[int]:
    if not isinstance(indices, list) or len(indices) < min_len:
        errors.append(f"{prefix}: {field_name} requires at least {min_len} valid indices")
        return []
    seen: set[int] = set()
    out: list[int] = []
    for pos, raw in enumerate(indices):
        if not _is_int(raw):
            errors.append(f"{prefix}: {field_name}[{pos}]={raw!r} must be an integer")
            continue
        if raw < 0 or raw >= upper_bound:
            errors.append(
                f"{prefix}: {field_name}[{pos}]={raw} out of bounds (valid 0..{upper_bound - 1})"
            )
            continue
        if raw in seen:
            errors.append(f"{prefix}: {field_name} contains duplicate index {raw}")
            continue
        seen.add(raw)
        out.append(raw)
    return out


def _check_unique_options(
    prefix: str, field_name: str, options: Any, answer_id: Any, *, min_len: int = 3, errors: list[str]
) -> None:
    if not isinstance(options, list) or len(options) < min_len:
        errors.append(f"{prefix}: {field_name} requires at least {min_len} options")
        return
    ids: list[str] = []
    texts: list[str] = []
    for i, opt in enumerate(options):
        if not isinstance(opt, dict):
            errors.append(f"{prefix}: {field_name}[{i}] must be an object")
            continue
        oid = str(opt.get("id") or "").strip()
        txt = str(opt.get("text") or "").strip()
        if not oid:
            errors.append(f"{prefix}: {field_name}[{i}] missing non-empty id")
        else:
            ids.append(oid)
        if not txt:
            errors.append(f"{prefix}: {field_name}[{i}] missing non-empty text")
        else:
            texts.append(txt)
    if len(ids) != len(set(ids)):
        errors.append(f"{prefix}: {field_name} contains duplicate ids {ids}")
    if len(texts) != len(set(texts)):
        errors.append(f"{prefix}: {field_name} contains duplicate option texts")
    ans = str(answer_id or "").strip()
    if not ans:
        errors.append(f"{prefix}: answer_id must be non-empty")
    elif ids.count(ans) != 1:
        errors.append(f"{prefix}: answer_id {ans!r} must match exactly one option in {ids}")


def validate_predict_clue_round(prefix: str, r: dict[str, Any]) -> list[str]:
    """校验预测小侦探单轮配置：分段文本、放大镜线索句索引、选项唯一答案与后续揭晓。"""
    errors: list[str] = []
    paragraphs = _check_non_empty_str_list(prefix, "paragraphs", r.get("paragraphs"), min_len=2, errors=errors)
    if paragraphs:
        _check_unique_index_list(prefix, "clue_indices", r.get("clue_indices"), len(paragraphs), min_len=1, errors=errors)
    if not str(r.get("story_title") or "").strip():
        errors.append(f"{prefix}: predict_clue missing story_title")
    if not str(r.get("clue_note") or "").strip():
        errors.append(f"{prefix}: predict_clue missing clue_note")
    if not str(r.get("question") or "").strip():
        errors.append(f"{prefix}: predict_clue missing question")
    if not str(r.get("reveal_text") or "").strip():
        errors.append(f"{prefix}: predict_clue missing reveal_text")
    _check_unique_options(prefix, "options", r.get("options"), r.get("answer_id"), min_len=3, errors=errors)
    return errors


def validate_question_note_round(prefix: str, r: dict[str, Any]) -> list[str]:
    """校验提问批注本单轮配置：句段索引、三色提问便签分类与最高价值问题唯一答案。"""
    errors: list[str] = []
    sentences = _check_non_empty_str_list(prefix, "sentences", r.get("sentences"), min_len=3, errors=errors)
    if not str(r.get("passage_title") or "").strip():
        errors.append(f"{prefix}: question_note missing passage_title")

    tasks = r.get("sticky_tasks")
    if not isinstance(tasks, list) or len(tasks) < 1:
        errors.append(f"{prefix}: question_note requires at least 1 sticky_task")
    else:
        seen_sidx: set[int] = set()
        for tidx, task in enumerate(tasks, 1):
            if not isinstance(task, dict):
                errors.append(f"{prefix} sticky_task#{tidx}: must be an object")
                continue
            sidx = task.get("sentence_index")
            if not _is_int(sidx):
                errors.append(f"{prefix} sticky_task#{tidx}: sentence_index={sidx!r} must be an integer")
            elif sentences and (sidx < 0 or sidx >= len(sentences)):
                errors.append(
                    f"{prefix} sticky_task#{tidx}: sentence_index={sidx} out of bounds (valid 0..{len(sentences) - 1})"
                )
            elif sidx in seen_sidx:
                errors.append(f"{prefix} sticky_task#{tidx}: duplicate sentence_index={sidx}")
            else:
                seen_sidx.add(sidx)

            cat = str(task.get("category") or "").strip()
            if cat not in QUESTION_CATEGORIES:
                errors.append(
                    f"{prefix} sticky_task#{tidx}: invalid category {cat!r}, expected one of {QUESTION_CATEGORIES}"
                )
            if not str(task.get("note_text") or "").strip():
                errors.append(f"{prefix} sticky_task#{tidx}: missing non-empty note_text")

    if not str(r.get("value_question") or "").strip():
        errors.append(f"{prefix}: question_note missing value_question")

    cands = r.get("candidate_questions")
    _check_unique_options(prefix, "candidate_questions", cands, r.get("best_question_id"), min_len=3, errors=errors)
    if isinstance(cands, list):
        for cidx, c in enumerate(cands, 1):
            if isinstance(c, dict):
                ccat = str(c.get("category") or "").strip()
                if ccat not in QUESTION_CATEGORIES:
                    errors.append(
                        f"{prefix} candidate_question#{cidx}: invalid category {ccat!r}, expected one of {QUESTION_CATEGORIES}"
                    )
    return errors


def validate_speed_spotlight_round(prefix: str, r: dict[str, Any]) -> list[str]:
    """校验速读追光灯单轮配置：连词成句语块、关键词索引、目标阅读速度与速答题目证据索引。"""
    errors: list[str] = []
    chunks = _check_non_empty_str_list(prefix, "chunks", r.get("chunks"), min_len=3, errors=errors)
    if chunks:
        _check_unique_index_list(
            prefix, "key_chunk_indices", r.get("key_chunk_indices"), len(chunks), min_len=1, errors=errors
        )
    if not str(r.get("passage_title") or "").strip():
        errors.append(f"{prefix}: speed_spotlight missing passage_title")

    target_cpm = r.get("target_cpm", 300)
    if not _is_int(target_cpm) or target_cpm < 150 or target_cpm > 600:
        errors.append(f"{prefix}: speed_spotlight target_cpm={target_cpm!r} must be integer in [150, 600]")

    questions = r.get("questions")
    if not isinstance(questions, list) or len(questions) < 1:
        errors.append(f"{prefix}: speed_spotlight requires at least 1 comprehension question")
    else:
        qids: list[str] = []
        for qidx, q in enumerate(questions, 1):
            qprefix = f"{prefix} q#{qidx}"
            if not isinstance(q, dict):
                errors.append(f"{qprefix}: must be an object")
                continue
            qid = str(q.get("id") or "").strip()
            if not qid:
                errors.append(f"{qprefix}: missing non-empty id")
            else:
                qids.append(qid)
            if not str(q.get("prompt") or "").strip():
                errors.append(f"{qprefix}: missing non-empty prompt")
            _check_unique_options(qprefix, "options", q.get("options"), q.get("answer_id"), min_len=3, errors=errors)
            eidx = q.get("evidence_chunk_index")
            if not _is_int(eidx):
                errors.append(f"{qprefix}: evidence_chunk_index={eidx!r} must be an integer")
            elif chunks and (eidx < 0 or eidx >= len(chunks)):
                errors.append(
                    f"{qprefix}: evidence_chunk_index={eidx} out of bounds (valid 0..{len(chunks) - 1})"
                )
        if len(qids) != len(set(qids)):
            errors.append(f"{prefix}: speed_spotlight duplicate question ids {qids}")
    return errors


def validate_expository_lab_round(prefix: str, r: dict[str, Any]) -> list[str]:
    """校验说明方法解剖台单轮配置：句子索引、中心句索引、方法标签合法性及原文线索子串命中。"""
    errors: list[str] = []
    sentences = _check_non_empty_str_list(prefix, "sentences", r.get("sentences"), min_len=3, errors=errors)
    if not str(r.get("passage_title") or "").strip():
        errors.append(f"{prefix}: expository_lab missing passage_title")

    cidx = r.get("center_sentence_index")
    if not _is_int(cidx):
        errors.append(f"{prefix}: center_sentence_index={cidx!r} must be an integer")
    elif sentences and (cidx < 0 or cidx >= len(sentences)):
        errors.append(
            f"{prefix}: center_sentence_index={cidx} out of bounds (valid 0..{len(sentences) - 1})"
        )

    avail = r.get("available_methods")
    avail_set: set[str] = set()
    if not isinstance(avail, list) or len(avail) < 2:
        errors.append(f"{prefix}: expository_lab available_methods requires at least 2 methods")
    else:
        for m in avail:
            ms = str(m or "").strip()
            if ms not in EXPOSITORY_METHODS:
                errors.append(f"{prefix}: invalid available_method {ms!r}, expected one of {EXPOSITORY_METHODS}")
            elif ms in avail_set:
                errors.append(f"{prefix}: duplicate available_method {ms!r}")
            else:
                avail_set.add(ms)

    targets = r.get("method_targets")
    if not isinstance(targets, list) or len(targets) < 2:
        errors.append(f"{prefix}: expository_lab requires at least 2 method_targets")
    else:
        seen_sidx: set[int] = set()
        for tidx, tgt in enumerate(targets, 1):
            tprefix = f"{prefix} method_target#{tidx}"
            if not isinstance(tgt, dict):
                errors.append(f"{tprefix}: must be an object")
                continue
            sidx = tgt.get("sentence_index")
            if not _is_int(sidx):
                errors.append(f"{tprefix}: sentence_index={sidx!r} must be an integer")
            elif sentences and (sidx < 0 or sidx >= len(sentences)):
                errors.append(
                    f"{tprefix}: sentence_index={sidx} out of bounds (valid 0..{len(sentences) - 1})"
                )
            elif sidx in seen_sidx:
                errors.append(f"{tprefix}: duplicate sentence_index={sidx}")
            else:
                seen_sidx.add(sidx)

            method = str(tgt.get("method") or "").strip()
            if method not in EXPOSITORY_METHODS:
                errors.append(f"{tprefix}: invalid method {method!r}, expected one of {EXPOSITORY_METHODS}")
            elif avail_set and method not in avail_set:
                errors.append(f"{tprefix}: method {method!r} not in available_methods={sorted(avail_set)}")

            phrase = str(tgt.get("clue_phrase") or "").strip()
            if not phrase:
                errors.append(f"{tprefix}: missing non-empty clue_phrase")
            elif sentences and _is_int(sidx) and 0 <= sidx < len(sentences):
                if phrase not in sentences[sidx]:
                    errors.append(
                        f"{tprefix}: clue_phrase {phrase!r} not found in sentences[{sidx}]"
                    )
            if not str(tgt.get("effect") or "").strip():
                errors.append(f"{tprefix}: missing non-empty effect explanation")
    return errors


def validate_reading_detective_round(
    lesson_id: str, round_idx: int, mode: str, r: dict[str, Any]
) -> list[str]:
    """统一入口：按 mode 校验单轮 reading_detective 配置并返回错误列表。"""
    prefix = f"{lesson_id} round#{round_idx}"
    if mode not in VALID_MODES:
        return [f"{prefix}: unknown reading_detective mode {mode!r}"]
    if not isinstance(r, dict):
        return [f"{prefix}: round must be an object"]
    errors: list[str] = []
    if not str(r.get("prompt") or "").strip():
        errors.append(f"{prefix}: missing non-empty prompt")
    icon = r.get("scene_icon")
    if icon is not None and str(icon) not in SCENE_ICONS:
        errors.append(f"{prefix}: unknown scene_icon {icon!r}")

    if mode == "predict_clue":
        errors.extend(validate_predict_clue_round(prefix, r))
    elif mode == "question_note":
        errors.extend(validate_question_note_round(prefix, r))
    elif mode == "speed_spotlight":
        errors.extend(validate_speed_spotlight_round(prefix, r))
    elif mode == "expository_lab":
        errors.extend(validate_expository_lab_round(prefix, r))
    return errors
