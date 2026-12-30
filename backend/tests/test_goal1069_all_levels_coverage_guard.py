"""目标 #1069：全关卡纯用户点击/拖拽通关覆盖率防漏测守卫 + 零作弊静态守卫 + UTF-8 孤立代理 422 回归测试。

保障：
1. 全仓库 5 个静态课程包与分年级识字大纲虚拟包中的每一关，要么纳入必测纯点击/拖拽通关套件，
   要么处于显式豁免白名单（仅限语音麦克风输入或非游戏展示页）；未来新增任何未覆盖模板或关卡，CI 立即失败；
2. 静态扫描全关卡驱动与测试源码，严格禁止写 DOM / 改游戏状态 / 调 run.finish / 伪造事件 / 改 input.value 等作弊写法；
3. 验证全部 8 个全关卡 E2E 测试文件真实存在并被 tools/e2e_shards.py 自动发现纳入 CI 分片；
4. 回归测试本轮全量实跑发现的真实生产 Bug：前端 JS .slice() 截断 emoji 产生孤立代理码点（\\ud83d）时，
   /api/profiles/{id}/bridge/sync 与 /api/profiles/{id}/frontend/state 必须优雅剥离并返回 200（不再 422 刷屏）。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from frontend_tests.all_levels_catalog import (
    EXEMPT_KINDS,
    EXEMPT_TEMPLATES,
    HANZI_GRADE_GROUP_1_STAGES,
    HANZI_GRADE_GROUP_2_STAGES,
    HANZI_GRADE_GROUP_3_STAGES,
    HANZI_GRADE_GROUP_4_STAGES,
    SUITE_GROUP_TEST_FILES,
    TEMPLATE_TO_SUITE_GROUP,
    LevelEntry,
    load_all_catalog_entries,
    validate_full_coverage,
)
from tools.e2e_shards import DEFAULT_TESTS_DIR, discover_e2e_files

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_TESTS_DIR = REPO_ROOT / "frontend_tests"


def test_all_repository_lessons_100_percent_classified_and_covered():
    """全量扫描静态课程包 + 分年级识字大纲，零遗漏覆盖校验。"""
    entries = load_all_catalog_entries()
    summary = validate_full_coverage(entries)

    # 必测总量与模板覆盖下限守卫（防止误删或悄悄抽样）
    assert summary["playable_lessons"] >= 875, f"必测关卡数异常偏少：{summary}"
    assert summary["playable_sub_levels"] >= 932, f"必测子关数异常偏少：{summary}"
    assert len(summary["by_template"]) >= 23, f"覆盖模板数不足 23：{sorted(summary['by_template'])}"
    assert set(EXEMPT_TEMPLATES.keys()) == {"speak_quest"}, f"禁止随意扩大豁免模板范围：{EXEMPT_TEMPLATES}"
    assert set(EXEMPT_KINDS.keys()) == {"image", "video", "companion"}, f"豁免非游戏 kind 异常：{EXEMPT_KINDS}"

    # 每个 CI 分组都非空
    for grp in SUITE_GROUP_TEST_FILES:
        assert summary["by_group"].get(grp, 0) > 0, f"分组 {grp} 为空！"

    # hanzi_grade 四分组覆盖全部 12 学段且互不重叠
    hg_groups = [
        set(HANZI_GRADE_GROUP_1_STAGES),
        set(HANZI_GRADE_GROUP_2_STAGES),
        set(HANZI_GRADE_GROUP_3_STAGES),
        set(HANZI_GRADE_GROUP_4_STAGES),
    ]
    union_stages: set[str] = set()
    for s in hg_groups:
        assert not (union_stages & s), f"hanzi_grade 分组存在重叠学段：{union_stages & s}"
        union_stages |= s
    assert len(union_stages) == 12


def test_guard_fails_immediately_when_new_uncovered_template_or_stage_added():
    """反向守卫：模拟未来新增未覆盖模板关卡或新识字学段时，validate_full_coverage 必须立刻报错拦截。"""
    base = load_all_catalog_entries()

    fake_new_tpl = LevelEntry(
        pack_id="island",
        lesson_id="future-untested-level-01",
        title="未来新增互动关",
        kind="template",
        template="brand_new_untested_template",
        week=99,
        args={},
    )
    with pytest.raises(ValueError, match="未纳入全关卡自动化通关覆盖"):
        validate_full_coverage([*base, fake_new_tpl])

    fake_new_stage = LevelEntry(
        pack_id="hanzi-curriculum",
        lesson_id="hanzi-grade6_up-u01",
        title="六年级上第1关",
        kind="template",
        template="hanzi_grade",
        week=1,
        args={},
        stage_id="grade6_up",
    )
    with pytest.raises(ValueError, match="未纳入全关卡自动化通关覆盖"):
        validate_full_coverage([*base, fake_new_stage])


def test_all_suite_group_test_files_exist_and_discovered_by_e2e_shards():
    """确认全部 8 个全关卡 E2E 测试文件真实存在并被 tools/e2e_shards.py 自动发现纳入 CI。"""
    discovered = {p.name for p in discover_e2e_files(DEFAULT_TESTS_DIR)}
    for grp, fname in SUITE_GROUP_TEST_FILES.items():
        fpath = FRONTEND_TESTS_DIR / fname
        assert fpath.is_file(), f"缺少分组 {grp} 对应的 E2E 测试文件：{fpath}"
        assert fname in discovered, f"测试文件 {fname} 未被 tools/e2e_shards.py 自动发现"


def test_zero_cheat_static_guard_on_all_levels_playthrough_code():
    """零作弊静态守卫：全关卡驱动与测试源码禁止写 DOM、改游戏状态、伪造事件或直接调通关回调。"""
    player_files = sorted(FRONTEND_TESTS_DIR.glob("all_levels_player*.py"))
    suite_files = sorted(FRONTEND_TESTS_DIR.glob("test_goal1069_all_levels_*.py"))
    assert len(player_files) >= 5, f"未找到完整玩家驱动模块：{player_files}"
    assert len(suite_files) == len(SUITE_GROUP_TEST_FILES), f"全关卡测试文件数不匹配：{suite_files}"

    forbidden_patterns = [
        (r"run\.finish\s*\(", "禁止直接调用模板内部 run.finish()"),
        (r"StageBridge\.emit\s*\(", "禁止直接调用 StageBridge.emit() 伪造通关消息"),
        (r"postMessage\s*\(", "禁止伪造 window.parent.postMessage 通关"),
        (r"dispatchEvent\s*\(", "禁止 JS 伪造 dispatchEvent 替代真实点击/拖拽"),
        (r"\.value\s*=\s*", "禁止直接用 JS 给 input/slider 赋 .value"),
        (r"\.innerHTML\s*=", "禁止用 JS 篡改 DOM innerHTML"),
        (r"\.textContent\s*=", "禁止用 JS 篡改 DOM textContent"),
        (r"\.setAttribute\s*\(", "禁止用 JS 篡改 DOM 属性"),
        (r"\.classList\.(add|remove|toggle)\s*\(", "禁止用 JS 篡改 DOM 类名"),
        (r"/lesson-result", "禁止绕过 UI 直接请求后端 /lesson-result 接口通关"),
    ]

    for fpath in [*player_files, *suite_files]:
        # 剔除文档字符串与纯注释行，仅校验可执行源码（保留精确行号提示）
        src = fpath.read_text(encoding="utf-8")
        # 去掉模块/函数三引号 docstring 文本，避免规则说明文字误报
        code_only = re.sub(r'"""[\s\S]*?"""', "", src)
        code_only = re.sub(r"'''[\s\S]*?'''", "", code_only)
        lines = [ln for ln in code_only.splitlines() if not ln.lstrip().startswith("#")]
        body = "\n".join(lines)
        for pat, reason in forbidden_patterns:
            m = re.search(pat, body)
            assert m is None, f"零作弊守卫拦截！{fpath.name} 命中禁止模式 {pat!r}（{reason}）：{m.group(0)!r}"


def test_bridge_sync_and_frontend_state_tolerate_lone_utf16_surrogates(client):
    """回归测试：前端 JS .slice() 截断 emoji 留下孤立代理码点 \\ud83d 时，同步接口不得报 422。"""
    headers = {"X-Supai-User": "u-surrogate-1069", "Content-Type": "application/json"}
    r_create = client.post("/api/profiles", json={"nickname": "代理码点测试", "age": 9}, headers=headers)
    assert r_create.status_code in (200, 201), r_create.text
    pid = r_create.json()["id"]

    # 1) 真实 HTTP POST /api/profiles/{pid}/bridge/sync（携带 JS 截断 emoji 产生的 \ud83d）
    raw_sync = '{"client_id":"tab-surrogate-test","snapshot":{"title":"五年级假设法\\ud83d","hint":"截断emoji\\ud83c尾巴"},"recent_actions":[{"action":"tap_option","target":"📢吹哨\\ud83d"}]}'
    r_sync = client.post(f"/api/profiles/{pid}/bridge/sync", content=raw_sync.encode("utf-8"), headers=headers)
    assert r_sync.status_code == 200, f"bridge/sync 应容错孤立代理码点返回 200，实际 {r_sync.status_code}: {r_sync.text}"
    assert r_sync.json().get("ok") is True

    # 2) 真实 HTTP POST /api/profiles/{pid}/frontend/state（携带孤立代理码点 \ud83d）
    raw_fe = '{"client_id":"tab-surrogate-test","visibility":"visible","html_summary":{"text_preview":"探索题干\\ud83d","buttons":[{"text":"🔄 重置\\ud83d"}]}}'
    r_fe = client.post(f"/api/profiles/{pid}/frontend/state", content=raw_fe.encode("utf-8"), headers=headers)
    assert r_fe.status_code == 200, f"frontend/state 应容错孤立代理码点返回 200，实际 {r_fe.status_code}: {r_fe.text}"
    assert r_fe.json().get("ok") is True

    # 3) 校验读取接口正常返回 200 且已彻底清除孤立代理码点
    r_get = client.get(f"/api/profiles/{pid}/frontend/state", headers=headers)
    assert r_get.status_code == 200, r_get.text
    assert "\\ud83d" not in r_get.text and "\ud83d" not in r_get.text
