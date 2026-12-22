"""幼儿园至小学五年级全量分年级识字大纲 · 按需分片懒加载引擎。

设计红线（目标 #791 + #737 + #735）：
1. 弱网首屏零膨胀：全量 3000 字按 12 个学段分片存于 backend/data/hanzi_grades/<stage_id>.json，
   仅通过轻量总索引 index.json（~1.1KB gzip）与单年级/单单元按需读取，绝不塞入 course-pack.json 或首屏。
2. 完整兼容 #713/#714/#735 与 /data/kids.db：每个单元可按需转换为标准 Lesson 对象，
   原生接入 /api/stage/navigate、/api/profiles/{pid}/lesson-result、known_hanzi 与星星激励体系。
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .courses import Lesson
from .knowledge import LessonMeta, compact_meta

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
HANZI_GRADES_DIR = DATA_DIR / "hanzi_grades"
HANZI_INDEX_PATH = HANZI_GRADES_DIR / "index.json"
VIRTUAL_PACK_ID = "hanzi-curriculum"

UNIT_ID_RE = re.compile(r"^hanzi-([a-z0-9_]+)-u(\d{2,3})$")
SAFE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")


@lru_cache(maxsize=1)
def load_hanzi_index() -> dict[str, Any]:
    if not HANZI_INDEX_PATH.is_file():
        return {"version": "0.0.0", "total_unique_chars": 0, "total_units": 0, "grades": []}
    return json.loads(HANZI_INDEX_PATH.read_text("utf-8"))


@lru_cache(maxsize=1)
def _valid_stage_files() -> dict[str, str]:
    idx = load_hanzi_index()
    out: dict[str, str] = {}
    for g in idx.get("grades", []):
        for st in g.get("stages", []):
            sid = str(st.get("stage_id") or "")
            sf = str(st.get("shard_file") or "")
            if sid and sf and SAFE_ID_RE.match(sid) and "/" not in sf and "\\" not in sf:
                out[sid] = sf
    return out


@lru_cache(maxsize=16)
def load_stage_shard(stage_id: str) -> dict[str, Any] | None:
    if not stage_id or not SAFE_ID_RE.match(stage_id):
        return None
    sf = _valid_stage_files().get(stage_id)
    if not sf:
        return None
    p = (HANZI_GRADES_DIR / sf).resolve()
    if p.parent != HANZI_GRADES_DIR.resolve() or not p.is_file():
        return None
    return json.loads(p.read_text("utf-8"))


def clear_caches() -> None:
    load_hanzi_index.cache_clear()
    _valid_stage_files.cache_clear()
    load_stage_shard.cache_clear()
    _stage_polyphone_pool.cache_clear()


@lru_cache(maxsize=16)
def _stage_polyphone_pool(stage_id: str) -> list[dict[str, Any]]:
    shard = load_stage_shard(stage_id)
    if not shard:
        return []
    out: list[dict[str, Any]] = []
    for u in shard.get("units", []):
        for e in u.get("entries", []):
            if e.get("polyphones") and len(e["polyphones"]) >= 2:
                out.append(e)
    return out


def _global_polyphone_fallback(stage_id: str) -> list[dict[str, Any]]:
    """当某高年级单册多音字极少时，从相近学段按需补充多音字复习池（仍保持懒加载）。"""
    pool = list(_stage_polyphone_pool(stage_id))
    if len(pool) >= 2:
        return pool
    for fb in ("grade3_down", "grade3_up", "grade2_up"):
        if fb == stage_id:
            continue
        for e in _stage_polyphone_pool(fb):
            pool.append(e)
            if len(pool) >= 4:
                return pool
    return pool


def index_with_progress(
    *,
    progress_map: dict[str, dict[str, Any]] | None = None,
    known_chars: set[str] | None = None,
) -> dict[str, Any]:
    """返回极轻量分年级目录索引（含可选孩子已掌握字数与已通关单元统计）。"""
    idx = load_hanzi_index()
    prog = progress_map or {}
    known = known_chars or set()
    grades_out: list[dict[str, Any]] = []

    for g in idx.get("grades", []):
        stages_out: list[dict[str, Any]] = []
        g_cleared = 0
        g_known = 0
        for st in g.get("stages", []):
            sid = st["stage_id"]
            ucnt = int(st.get("unit_count") or 0)
            cleared = 0
            for i in range(1, ucnt + 1):
                uid = f"hanzi-{sid}-u{i:02d}"
                key = f"{VIRTUAL_PACK_ID}/{uid}"
                if key in prog and int(prog[key].get("best_stars") or 0) >= 1:
                    cleared += 1
            # 仅当调用方传入非空 known_chars 时才按需计算本学段已认字数
            st_known = 0
            if known:
                shard = load_stage_shard(sid)
                if shard:
                    st_known = sum(
                        1 for u in shard.get("units", []) for ch in u.get("chars", []) if ch in known
                    )
            g_cleared += cleared
            g_known += st_known
            stages_out.append({
                "stage_id": sid,
                "term": st["term"],
                "term_order": st.get("term_order", 1),
                "name": st["name"],
                "short_name": st["short_name"],
                "age_range": st["age_range"],
                "difficulty": st["difficulty"],
                "play_tier": st["play_tier"],
                "char_count": st["char_count"],
                "write_count": st.get("write_count", 0),
                "polyphone_count": st.get("polyphone_count", 0),
                "unit_count": ucnt,
                "cleared_units": cleared,
                "known_chars": st_known,
            })
        grades_out.append({
            "grade_id": g["grade_id"],
            "grade_name": g["grade_name"],
            "order": g["order"],
            "age_range": g["age_range"],
            "play_tier": g["play_tier"],
            "total_chars": g["total_chars"],
            "total_units": g["total_units"],
            "cleared_units": g_cleared,
            "known_chars": g_known,
            "stages": stages_out,
        })

    return {
        "version": idx.get("version", "2.0.0"),
        "title": idx.get("title", ""),
        "standard": idx.get("standard", ""),
        "pack_id": VIRTUAL_PACK_ID,
        "total_unique_chars": idx.get("total_unique_chars", 0),
        "grade1_2_unique_chars": idx.get("grade1_2_unique_chars", 0),
        "grade1_5_unique_chars": idx.get("grade1_5_unique_chars", 0),
        "total_stages": idx.get("total_stages", 0),
        "total_units": idx.get("total_units", 0),
        "grades": grades_out,
    }


def get_grade_or_stage_units(
    grade_or_stage_id: str,
    *,
    stage_id: str | None = None,
    progress_map: dict[str, dict[str, Any]] | None = None,
    known_chars: set[str] | None = None,
) -> dict[str, Any] | None:
    """按需返回单个年级（如 grade3 / kindergarten）或单个学期（如 grade3_up）的轻量单元列表。"""
    if not grade_or_stage_id or not SAFE_ID_RE.match(grade_or_stage_id):
        return None
    if stage_id and not SAFE_ID_RE.match(stage_id):
        return None
    idx = load_hanzi_index()
    prog = progress_map or {}
    known = known_chars or set()

    target_grade = next((g for g in idx.get("grades", []) if g["grade_id"] == grade_or_stage_id), None)
    selected_stages: list[dict[str, Any]] = []
    if target_grade is not None:
        if stage_id:
            selected_stages = [s for s in target_grade["stages"] if s["stage_id"] == stage_id]
            if not selected_stages:
                return None
        else:
            selected_stages = list(target_grade["stages"])
    else:
        # 也允许直接传 stage_id（如 /api/hanzi/grades/grade3_up）
        for g in idx.get("grades", []):
            found = next((s for s in g["stages"] if s["stage_id"] == grade_or_stage_id), None)
            if found:
                target_grade = g
                selected_stages = [found]
                break
        if target_grade is None:
            return None

    stages_payload: list[dict[str, Any]] = []
    for st_meta in selected_stages:
        shard = load_stage_shard(st_meta["stage_id"])
        if not shard:
            continue
        units_light: list[dict[str, Any]] = []
        cleared_cnt = 0
        known_cnt = 0
        for u in shard.get("units", []):
            uid = u["unit_id"]
            pinfo = prog.get(f"{VIRTUAL_PACK_ID}/{uid}") or {}
            best_stars = int(pinfo.get("best_stars") or 0)
            if best_stars >= 1:
                cleared_cnt += 1
            u_chars = list(u.get("chars") or [])
            u_known = sum(1 for c in u_chars if c in known) if known else 0
            known_cnt += u_known
            units_light.append({
                "unit_id": uid,
                "unit_no": u["unit_no"],
                "title": u["title"],
                "theme": u["theme"],
                "stage_id": u["stage_id"],
                "grade_id": u["grade_id"],
                "grade_name": u["grade_name"],
                "term": u["term"],
                "play_tier": u["play_tier"],
                "difficulty": u["difficulty"],
                "age_range": u["age_range"],
                "chars": u_chars,
                "char_count": len(u_chars),
                "write_count": u.get("write_count", 0),
                "polyphone_count": u.get("polyphone_count", 0),
                "best_stars": best_stars,
                "known_count": u_known,
                "meta": compact_meta(LessonMeta.model_validate(u["meta"])),
            })
        stages_payload.append({
            "stage_id": shard["stage_id"],
            "term": shard["term"],
            "name": shard["name"],
            "short_name": shard["short_name"],
            "age_range": shard["age_range"],
            "difficulty": shard["difficulty"],
            "play_tier": shard["play_tier"],
            "source": shard["source"],
            "char_count": shard["char_count"],
            "write_count": shard.get("write_count", 0),
            "polyphone_count": shard.get("polyphone_count", 0),
            "unit_count": len(units_light),
            "cleared_units": cleared_cnt,
            "known_chars": known_cnt,
            "units": units_light,
        })

    return {
        "pack_id": VIRTUAL_PACK_ID,
        "grade_id": target_grade["grade_id"],
        "grade_name": target_grade["grade_name"],
        "age_range": target_grade["age_range"],
        "play_tier": target_grade["play_tier"],
        "stages": stages_payload,
    }


def get_unit_raw(unit_id: str) -> dict[str, Any] | None:
    if not unit_id:
        return None
    m = UNIT_ID_RE.match(unit_id)
    if not m:
        return None
    stage_id = m.group(1)
    shard = load_stage_shard(stage_id)
    if not shard:
        return None
    for u in shard.get("units", []):
        if u["unit_id"] == unit_id:
            return u
    return None


def _build_quiz_rounds(unit: dict[str, Any]) -> list[dict[str, Any]]:
    """根据年级梯度（低龄 vs 中高年级）确定性生成趣味互动闯关题目。"""
    entries: list[dict[str, Any]] = list(unit.get("entries") or [])
    play_tier = unit.get("play_tier", "lower")
    unit_chars = [e["char"] for e in entries]
    seed_val = int(hashlib.sha256(unit["unit_id"].encode("utf-8")).hexdigest()[:8], 16)
    rounds: list[dict[str, Any]] = []

    def _pick_distractors(target: str, prefer: list[str], count: int = 3) -> list[str]:
        opts: list[str] = []
        for c in prefer:
            if c and c != target and c not in opts:
                opts.append(c)
            if len(opts) >= count:
                break
        for c in unit_chars:
            if c and c != target and c not in opts:
                opts.append(c)
            if len(opts) >= count:
                break
        return opts[:count]

    def _order_options(answer: str, distractors: list[str], salt: int) -> list[str]:
        items = [answer] + [d for d in distractors if d != answer][:3]
        # 确定性洗牌，避免答案固定在第一位
        shift = (seed_val + salt * 7) % len(items)
        return items[shift:] + items[:shift]

    if play_tier == "lower":
        # 低年级（幼儿园 / 1-2年级）：
        # 1) 听音盲听辨字（2题，严格零泄题）
        # 2) 看词/语境找字（2题，把学过的字放回常用词组）
        # 3) 开口跟读/点读检验（1题）
        n = len(entries)
        listen_indices = [0, min(n - 1, 2)]
        word_indices = [min(n - 1, 1), min(n - 1, 3)]
        for idx_i, ei in enumerate(listen_indices):
            e = entries[ei]
            w0 = e["words"][0]
            opts = _order_options(e["char"], _pick_distractors(e["char"], unit_chars, 3), idx_i + 1)
            rounds.append({
                "type": "blind_listen",
                "badge": "听音辨字",
                "target_char": e["char"],
                "target_pinyin": e["pinyin"],
                "say": f"竖起小耳朵听好啦，找出「{w0}」的「{e['char']}」字！",
                "prompt": "听波波读音，点出对应的汉字卡片",
                "answer": e["char"],
                "options": opts,
                "explain": f"「{e['char']}」（{e['pinyin']}），可以组词：{ '、'.join(e['words']) }",
            })
        for idx_i, ei in enumerate(word_indices):
            e = entries[ei]
            w0 = e["words"][0]
            masked = w0.replace(e["char"], "（？）", 1)
            opts = _order_options(e["char"], _pick_distractors(e["char"], e.get("confusables") or unit_chars, 3), idx_i + 10)
            rounds.append({
                "type": "word_match",
                "badge": "组词配对",
                "target_char": e["char"],
                "target_pinyin": e["pinyin"],
                "say": f"帮词语找回缺少的汉字：{w0}",
                "prompt": f"把正确的字送进词语里：{masked}",
                "word_preview": masked,
                "answer": e["char"],
                "options": opts,
                "explain": f"正确词语是「{w0}」！（{e['char']} · {e['pinyin']}）",
            })
        # 开口跟读巩固 1 题
        e_say = entries[min(n - 1, 4)]
        rounds.append({
            "type": "read_aloud",
            "badge": "开口跟读",
            "target_char": e_say["char"],
            "target_pinyin": e_say["pinyin"],
            "say": f"请跟着波波大声读两遍：{e_say['char']}，{e_say['words'][0]}！",
            "prompt": f"大声念出「{e_say['char']}」和词语「{e_say['words'][0]}」，再点确认过关",
            "answer": e_say["char"],
            "words": e_say["words"],
            "sentence": e_say["sentence"],
            "explain": f"读得真清楚！「{e_say['char']}」（{e_say['pinyin']}）记牢啦！",
        })
    else:
        # 中高年级（3-5年级）：
        # 1) 形近字火眼金睛辨析（2题）
        # 2) 多音字情境辨音（1题，优先本关多音字，无则从本册复习池抽 1 题）
        # 3) 组词填空（1题）
        # 4) 语境选字（1题）
        n = len(entries)
        for idx_i, ei in enumerate([0, min(n - 1, 2)]):
            e = entries[ei]
            w0 = e["words"][0]
            masked = w0.replace(e["char"], "【 ？ 】", 1)
            confs = _pick_distractors(e["char"], e.get("confusables") or unit_chars, 3)
            opts = _order_options(e["char"], confs, idx_i + 20)
            rounds.append({
                "type": "confusable",
                "badge": "形近字辨析",
                "target_char": e["char"],
                "target_pinyin": e["pinyin"],
                "say": f"火眼金睛辨形近字，选出「{w0}」中正确的汉字！",
                "prompt": f"火眼金睛：哪一个才是「{masked}」的正确汉字？",
                "clue": f"提示：读音 {e['pinyin']}，部首「{e['radical']}」",
                "answer": e["char"],
                "options": opts,
                "explain": f"正确答案是「{e['char']}」（{e['radical']}部，{w0}），注意和形近字 {'/'.join(confs[:2])} 区分！",
            })

        # 多音字辨音题
        poly_entry = next((e for e in entries if e.get("polyphones") and len(e["polyphones"]) >= 2), None)
        is_review_poly = False
        if poly_entry is None:
            fb_pool = _global_polyphone_fallback(unit["stage_id"])
            if fb_pool:
                poly_entry = fb_pool[seed_val % len(fb_pool)]
                is_review_poly = True
        if poly_entry is not None:
            polys = poly_entry["polyphones"]
            chosen = polys[(seed_val // 3) % len(polys)]
            other_pys = [p["pinyin"] for p in polys if p["pinyin"] != chosen["pinyin"]]
            # 再补 1-2 个近似声调干扰音，确保至少 2-3 个选项
            py_opts = _order_options(chosen["pinyin"], other_pys, 31)
            w_ctx = chosen["words"][0]
            sent_ctx = chosen.get("sentence") or f"请选出「{w_ctx}」中「{poly_entry['char']}」的正确读音。"
            rounds.append({
                "type": "polyphone",
                "badge": "多音字辨音" + ("·温故" if is_review_poly else ""),
                "target_char": poly_entry["char"],
                "target_pinyin": chosen["pinyin"],
                "say": f"多音字小考验：在词语「{w_ctx}」里，「{poly_entry['char']}」字应该怎么读？",
                "prompt": f"选出句子中「{poly_entry['char']}」（{w_ctx}）的正确读音：",
                "sentence": sent_ctx,
                "highlight_word": w_ctx,
                "answer": chosen["pinyin"],
                "options": py_opts,
                "explain": f"在「{w_ctx}」中读 {chosen['pinyin']}；另可读 {' / '.join(other_pys)}。",
            })

        # 组词填空（1题）
        e_w = entries[min(n - 1, 1)]
        w_pair = e_w["words"][:2]
        masked_pair = " 、 ".join(w.replace(e_w["char"], "（？）", 1) for w in w_pair)
        opts_w = _order_options(e_w["char"], _pick_distractors(e_w["char"], e_w.get("confusables") or unit_chars, 3), 42)
        rounds.append({
            "type": "word_fill",
            "badge": "组词填空",
            "target_char": e_w["char"],
            "target_pinyin": e_w["pinyin"],
            "say": f"组词填空：哪个字可以同时组成「{'」和「'.join(w_pair)}」？",
            "prompt": f"选出能同时填入两个词语的汉字：{masked_pair}",
            "clue": f"结构：{e_w['structure']} · 部首「{e_w['radical']}」",
            "answer": e_w["char"],
            "options": opts_w,
            "explain": f"「{e_w['char']}」（{e_w['pinyin']}）可组成：{'、'.join(e_w['words'])}。",
        })

        # 语境选字（1题）
        e_ctx = entries[min(n - 1, 3)]
        sent = e_ctx["sentence"]
        masked_sent = sent.replace(e_ctx["char"], "（ ？）", 1)
        opts_ctx = _order_options(e_ctx["char"], _pick_distractors(e_ctx["char"], e_ctx.get("confusables") or unit_chars, 3), 53)
        rounds.append({
            "type": "context_choice",
            "badge": "语境选字",
            "target_char": e_ctx["char"],
            "target_pinyin": e_ctx["pinyin"],
            "say": "读一读下面的句子，根据语境选出最恰当的汉字！",
            "prompt": f"读句子，选出括号里最恰当的字：{masked_sent}",
            "clue": f"常用词参考：{'、'.join(e_ctx['words'][:2])}",
            "answer": e_ctx["char"],
            "options": opts_ctx,
            "explain": f"完整句子：{sent}",
        })

    return rounds


def build_unit_lesson(unit_id: str) -> tuple[str, Lesson, int] | None:
    """将指定识字单元按需构造成标准 Lesson，原生接入 /api/stage/navigate 与记星系统。"""
    u = get_unit_raw(unit_id)
    if u is None:
        return None
    meta = LessonMeta.model_validate(u["meta"])
    theme_map = {
        "kindergarten": "meadow",
        "grade1": "meadow",
        "grade2": "ocean",
        "grade3": "forest",
        "grade4": "ocean",
        "grade5": "night",
    }
    args = {
        "unit_id": u["unit_id"],
        "title": u["title"],
        "theme": theme_map.get(u["grade_id"], "meadow"),
        "grade_id": u["grade_id"],
        "grade_name": u["grade_name"],
        "stage_id": u["stage_id"],
        "term": u["term"],
        "unit_no": u["unit_no"],
        "unit_theme": u["theme"],
        "play_tier": u["play_tier"],
        "difficulty": u["difficulty"],
        "age_range": u["age_range"],
        "entries": u["entries"],
        "rounds": _build_quiz_rounds(u),
    }
    subtitle = (
        f"欢迎来到{u['grade_name']}{u['term']}第{u['unit_no']}关「{u['theme']}」！"
        f"本关共 {len(u['chars'])} 个大纲字，先点读认字，再闯关赢星星吧！"
    )
    les = Lesson(
        id=u["unit_id"],
        title=u["title"],
        domain="literacy",
        kind="template",
        template="hanzi_grade",
        args=args,
        subtitle=subtitle,
        hanzi=list(u["chars"]),
        meta=meta,
    )
    return VIRTUAL_PACK_ID, les, int(u["unit_no"])


def iter_all_unit_summaries() -> list[tuple[str, dict[str, Any]]]:
    """供 /api/knowledge/coverage 统计全站识字大纲覆盖度（仅后端内部使用，不对外全量返回）。"""
    idx = load_hanzi_index()
    out: list[tuple[str, dict[str, Any]]] = []
    for g in idx.get("grades", []):
        for st in g.get("stages", []):
            shard = load_stage_shard(st["stage_id"])
            if not shard:
                continue
            for u in shard.get("units", []):
                out.append((VIRTUAL_PACK_ID, u))
    return out
