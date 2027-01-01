"""目标 #1144 后端静态与契约回归单测：
1. 动手互动模板（count_bond / flash_card 测验态 / pattern_strip）严禁在被动 VoiceCall.on("transcript") 中自动放物品、点选项或点提交；
2. 壳层 frontend/app.js 与共享库 templates_src/kit.js 双层拦截 isFinal=false / is_final=false 流式中间态；
3. Kit.voiceMatch.parseNumber 具备算式/问句/多数字拒识护栏（isFormulaOrNonAnswer）；
4. 全仓 28 个模板均纳入分类登记，无新增未审查的被动数字自动填答模板；
5. 三处 system_prompt（site.json[agent]、site.json[site_agent]、backend/app/tonglu.py）字节级一致、含防念算式代点约束且 <= 3400 字；
6. 打包站点 zip 通过 tools/verify_site_release.py 权限守卫。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from backend.app.tonglu import SITE_AGENT_SYSTEM_PROMPT
from tools.build_site_zip import build_manifest, write_zip
from tools.verify_site_release import verify_zip_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_SRC = REPO_ROOT / "templates_src"

HANDS_ON_NO_PASSIVE_AUTO_ANSWER = ("count_bond", "flash_card", "pattern_strip")


def test_count_bond_flash_card_pattern_strip_no_passive_auto_submit():
    """核心红线：三类动手互动模板的被动 transcript 监听不得直接触发 submitVoiceNumber/submitVoicePattern 或在 quiz 态触发 submitVoiceCard。"""
    cb = (TEMPLATES_SRC / "count_bond.src.html").read_text("utf-8")
    assert 'Kit.VoiceCall.on("transcript"' in cb
    m_cb = re.search(r'Kit\.VoiceCall\.on\("transcript",\s*function\s*\([^)]*\)\s*\{([\s\S]*?)\}\);', cb)
    assert m_cb, "count_bond 缺少 transcript 监听诊断块"
    assert "submitVoiceNumber" not in m_cb.group(1), "count_bond 被动 transcript 严禁直接调用 submitVoiceNumber"
    assert "passive_transcript_ignored" in m_cb.group(1), "count_bond 缺少脱敏诊断日志"

    ps = (TEMPLATES_SRC / "pattern_strip.src.html").read_text("utf-8")
    m_ps = re.search(r'Kit\.VoiceCall\.on\("transcript",\s*function\s*\([^)]*\)\s*\{([\s\S]*?)\}\);', ps)
    assert m_ps, "pattern_strip 缺少 transcript 监听诊断块"
    assert "submitVoicePattern" not in m_ps.group(1), "pattern_strip 被动 transcript 严禁直接调用 submitVoicePattern"
    assert "passive_transcript_ignored" in m_ps.group(1), "pattern_strip 缺少脱敏诊断日志"

    fc = (TEMPLATES_SRC / "flash_card.src.html").read_text("utf-8")
    m_fc = re.search(r'Kit\.VoiceCall\.on\("transcript",\s*function\s*\([^)]*\)\s*\{([\s\S]*?)\}\);', fc)
    assert m_fc, "flash_card 缺少 transcript 监听块"
    assert '.querySelector(".tiles")' in m_fc.group(1), "flash_card 测验态（存在 .tiles）必须拦截被动 transcript"
    assert "passive_transcript_ignored_in_quiz" in m_fc.group(1)


def test_all_28_templates_have_no_unreviewed_parse_number_on_transcript():
    """全仓 28 模板防回归：不得有任何模板把被动 VoiceCall.on('transcript') 直接喂给 parseNumber 自动点击或放东西。"""
    src_files = sorted(TEMPLATES_SRC.glob("*.src.html"))
    assert len(src_files) >= 28, f"模板数异常: {len(src_files)}"
    for p in src_files:
        text = p.read_text("utf-8")
        if "parseNumber" in text:
            assert p.name == "count_bond.src.html", f"未登记模板使用了 parseNumber: {p.name}"
            m = re.search(r'Kit\.VoiceCall\.on\("transcript",\s*function\s*\([^)]*\)\s*\{([\s\S]*?)\}\);', text)
            assert m and "parseNumber" not in m.group(1) and "submitVoiceNumber" not in m.group(1)


def test_shell_and_kit_filter_interim_transcript_and_guard_formulas():
    """双层防线：frontend/app.js 与 templates_src/kit.js 均拦截 isFinal=false，且 kit.js 具备算式拒识护栏。"""
    app_js = (REPO_ROOT / "frontend" / "app.js").read_text("utf-8")
    assert "skipped_interim_stage_transcript" in app_js
    assert "meta.is_final !== false" in app_js

    kit_js = (TEMPLATES_SRC / "kit.js").read_text("utf-8")
    assert "VM.isFormulaOrNonAnswer" in kit_js
    assert "kit_dropped_interim_transcript" in kit_js
    assert "payload.isFinal === false || payload.is_final === false || payload.final === false" in kit_js


def test_system_prompt_three_places_sync_and_release_zip_guard(tmp_path: Path):
    """三处 system_prompt 字节级一致、包含防念算式代点约束且 <= 3400 字；站点 zip 通过发布守卫。"""
    manifest = json.loads((REPO_ROOT / "site.json").read_text("utf-8"))
    ap = manifest["agent"]["system_prompt"]
    sp = manifest["site_agent"]["system_prompt"]
    assert ap == sp == SITE_AGENT_SYSTEM_PROMPT, "三处 system_prompt 必须字节级一致"
    assert len(ap) <= 3400, f"system_prompt 超出 3400 字健康预算: {len(ap)}"
    assert "念算式" in ap and "勿点" in ap

    zip_path = tmp_path / "kids-island-1144.zip"
    write_zip(build_manifest(image="ghcr.io/acmol/kids-island:latest"), zip_path)
    report = verify_zip_bundle(zip_path, strict_proxy=True)
    assert report["ok"] is True, f"发布包权限/代理守卫未通过: {report}"
