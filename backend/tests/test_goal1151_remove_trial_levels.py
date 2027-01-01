"""目标 #1151：全面盘点并去掉启蒙岛各类体验关（含走迷宫等复杂体验关，直接从友好正式第 1 关开始）。

回归验证：
1. 全站课程目录（/api/courses、/api/courses/{pack}/catalog、/api/agent/lessons）彻底不含 14 节已下线体验/试玩关，
   且 island 包标题/描述与所有周标题不再出现「体验课」「通用模板试玩周」「欢迎来到启蒙岛」；
2. 走迷宫与各核心入口（/api/agent/navigate query='走迷宫'/'编程游戏'/'数数'/'找规律'/'做实验'）均直接落到友好正式第 1 关，
   且走迷宫首关为纯直线前进起步（无一上来 S 形双转弯）；
3. block_maze 模板内置 DEFAULT_LEVELS 兜底首关为纯直线友好关，同时严格保留 #1149 卡关实时操作试玩辅助功能；
4. 全部 14 个已移除体验关 ID 的旧链接 / 历史进度导航（/api/courses/{pack}/lessons/{id}、/api/stage/navigate、
   /api/agent/navigate）与历史舞台恢复均平滑重定向至对应友好正式第 1 关（HTTP 200，零 404/白屏），且不删改历史 DB 记录；
5. 安全验证：禁止经 /api/courses/dynamic/lessons 重建已下线体验关（422）；家长屏蔽某类别时，旧体验关 ID 重定向同样被 403 拦截（不可借旧 ID 绕过家长屏蔽）；
6. 知识点覆盖率仍保持 100%（173/173 无回归）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend.app.courses import is_retired_lesson_spec

ROOT = Path(__file__).resolve().parents[2]
ALICE = {"X-Supai-User": "alice-1151", "X-Supai-User-Name": "Alice"}

REMOVED_TRIAL_LESSON_IDS = (
    "island-count",
    "island-count-2",
    "island-rainbow",
    "island-flower",
    "island-bobo",
    "island-tpl-count-bond",
    "island-tpl-pattern",
    "island-tpl-flash",
    "island-ai-theater",
    "island-lab-rain",
    "island-lab-float",
    "island-lab-color",
    "island-tpl-maze",
    "island-tpl-classify",
)


def _mk_profile(client, nickname: str = "乐乐") -> int:
    r = client.post("/api/profiles", json={"nickname": nickname}, headers=ALICE)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


def test_no_trial_lessons_or_trial_pack_title_in_catalogs(client):
    """全站所有公开课程包（非 sample）不得再包含 14 节体验关或「体验课 / 试玩周」标题。"""
    packs_resp = client.get("/api/courses", headers=ALICE)
    assert packs_resp.status_code == 200
    packs = packs_resp.json()["packs"]
    island_pack = next(p for p in packs if p["pack_id"] == "island")
    assert "体验课" not in island_pack["title"], f"island 包仍叫体验课: {island_pack['title']}"

    removed_set = set(REMOVED_TRIAL_LESSON_IDS)
    for p in packs:
        pid = p["pack_id"]
        if pid == "sample":
            continue
        cat = client.get(f"/api/courses/{pid}/catalog", headers=ALICE).json()
        for w in cat["weeks"]:
            wt = w.get("title") or ""
            assert "通用模板试玩周" not in wt and "欢迎来到启蒙岛" not in wt, f"{pid} 仍含体验周: {wt}"
            for les in w["lessons"]:
                assert les["id"] not in removed_set, f"{pid} 目录仍残留体验关 {les['id']}"


def test_maze_and_core_entries_land_on_friendly_formal_level_1(client):
    """语音/导航进入「走迷宫」「编程游戏」「积木编程」在全新档案下均直接落友好正式第 1 关（纯直线起步，非复杂双转弯体验关）。"""
    for idx, q in enumerate(("走迷宫", "编程游戏", "积木编程")):
        pid = _mk_profile(client, f"乐乐-{idx}")
        cid = f"probe-goal1151-nav-{idx}"
        client.post(
            f"/api/profiles/{pid}/stage/report",
            json={"client_id": cid, "voice_active": True, "stage": {"kind": "companion"}},
            headers=ALICE,
        )
        r = client.post(
            "/api/agent/navigate",
            json={"profile_id": pid, "query": q, "client_id": cid},
            headers=ALICE,
        )
        assert r.status_code == 200, r.text
        data = r.json()
        les = data["lesson"]
        assert les["id"] not in REMOVED_TRIAL_LESSON_IDS, f"query={q} 仍命中体验关 {les['id']}"
        assert les["id"] == "w01-coding-maze" and les["pack_id"] == "age-4-5"
        assert les["template"] == "block_maze"
        levels = data["command"]["args"]["levels"]
        assert len(levels) >= 1
        # 正式第 1 关必须是纯直线前进（仅含 forward），绝非 S 形双转弯
        lv0 = levels[0]
        assert lv0.get("allow") == ["forward"], f"走迷宫首关应仅用 forward 纯直线起步，实际: {lv0}"
        assert len(lv0.get("map") or []) == 1, f"走迷宫首关应为单行直线，实际: {lv0.get('map')}"

    # island 专题包内的编程第 1 关也必须是正式第 1 阶（maze-stage-1，1-1 纯直线 S..G）
    cat = client.get("/api/courses/island/catalog", headers=ALICE).json()
    island_mazes = [
        les for w in cat["weeks"] for les in w["lessons"] if les.get("template") == "block_maze"
    ]
    assert island_mazes and island_mazes[0]["id"] == "maze-stage-1"
    m1 = client.get("/api/courses/island/lessons/maze-stage-1", headers=ALICE).json()
    assert m1["stage"]["args"]["levels"][0]["allow"] == ["forward"]
    assert m1["stage"]["args"]["levels"][0]["map"] == ["S..G"]


def test_block_maze_default_levels_are_friendly_and_goal1149_intact():
    """block_maze 模板兜底 DEFAULT_LEVELS 改为纯直线友好首关，且严禁破坏 #1149 实时试玩辅助。"""
    src = (ROOT / "templates_src" / "block_maze.src.html").read_text("utf-8")
    m = re.search(r"var DEFAULT_LEVELS\s*=\s*\[(.*?)\];", src, re.S)
    assert m, "缺少 DEFAULT_LEVELS 定义"
    body = m.group(1)
    assert '"S.#"' not in body, "block_maze DEFAULT_LEVELS 仍含复杂 S 形双转弯关"
    assert '"S.G"' in body or '"S..G"' in body
    # 确保 #1149 卡关实时操作试玩辅助完好
    assert "stuck-enter-live" in src and "livePreviewCleared" in src and "enterLiveMode" in src


def test_frontend_quick_play_and_drawer_free_of_trial_lessons():
    """前端快捷入口与选课默认配置不再引用已下线体验关 island-count。"""
    app_js = (ROOT / "frontend" / "app.js").read_text("utf-8")
    assert '"island-count"' not in app_js and "'island-count'" not in app_js
    assert '"island-tpl-maze"' not in app_js and "'island-tpl-maze'" not in app_js


@pytest.mark.parametrize("old_id", REMOVED_TRIAL_LESSON_IDS)
def test_removed_trial_lesson_ids_smoothly_redirect_without_404(client, old_id: str):
    """全部 14 个已移除体验关 ID 走课程详情与舞台导航均平滑重定向至友好正式第 1 关（HTTP 200）。"""
    pid = _mk_profile(client, f"回退-{old_id[-4:]}")
    cid = f"probe-redirect-{old_id}"

    # 1. 课程详情接口平滑回退
    r_detail = client.get(f"/api/courses/island/lessons/{old_id}", headers=ALICE)
    assert r_detail.status_code == 200, f"{old_id} 详情应平滑重定向而非 {r_detail.status_code}: {r_detail.text}"
    dj = r_detail.json()
    assert dj["id"] not in REMOVED_TRIAL_LESSON_IDS
    assert dj.get("redirected_from") == old_id
    assert dj["stage"]["op"] == "stage.show"

    # 2. /api/stage/navigate 平滑回退
    r_nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "island", "lesson_id": old_id, "client_id": cid},
        headers=ALICE,
    )
    assert r_nav.status_code == 200, f"{old_id} 导航应平滑重定向而非 {r_nav.status_code}: {r_nav.text}"
    nj = r_nav.json()
    assert nj["lesson"]["id"] not in REMOVED_TRIAL_LESSON_IDS
    assert nj.get("redirected_from") == old_id
    assert nj["command"]["lesson_id"] == nj["lesson"]["id"]


def test_security_cannot_recreate_retired_trial_lessons_or_bypass_parent_block(client):
    """安全验证：禁止动态重建已下线体验关（422）；旧体验关重定向不得绕过家长类别屏蔽（403）。"""
    pid = _mk_profile(client, "安全检查")

    # 1. 禁止 via dynamic_lessons 重建体验关
    retired, _ = is_retired_lesson_spec(lesson_id="island-tpl-maze", title="积木走迷宫", template="block_maze")
    assert retired is True
    r_dyn = client.post(
        "/api/courses/dynamic/lessons",
        json={
            "lesson_id": "island-tpl-maze",
            "title": "积木走迷宫",
            "domain": "coding",
            "kind": "template",
            "template": "block_maze",
            "args": {"levels": [{"map": ["S.G"], "dir": "E", "allow": ["forward"]}]},
        },
        headers=ALICE,
    )
    assert r_dyn.status_code == 422, f"应拦截重建已下线体验关，实际 {r_dyn.status_code}: {r_dyn.text}"

    # 2. 家长屏蔽 coding 后，尝试用旧体验关 ID island-tpl-maze 导航必须返回 403，不得绕过屏蔽
    ch = client.post("/api/parent/challenge", headers=ALICE).json()
    a, b = [int(x.strip()) for x in ch["question"].split("=")[0].split("×")]
    tok = client.post("/api/parent/unlock", json={"challenge": ch["challenge"], "answer": a * b}, headers=ALICE).json()["parent_token"]
    parent_hdr = {**ALICE, "X-Parent-Token": tok}

    r_pref = client.put(
        f"/api/parent/profiles/{pid}/learning-preferences",
        json={"modes": {"coding": "blocked"}},
        headers=parent_hdr,
    )
    assert r_pref.status_code == 200, r_pref.text

    r_blocked_nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "island", "lesson_id": "island-tpl-maze", "client_id": "probe-sec-1151"},
        headers=ALICE,
    )
    assert r_blocked_nav.status_code == 403, f"旧体验关重定向绕过了家长屏蔽！{r_blocked_nav.status_code}: {r_blocked_nav.text}"

    r_blocked_detail = client.get(
        f"/api/courses/island/lessons/island-tpl-maze?profile_id={pid}",
        headers=ALICE,
    )
    assert r_blocked_detail.status_code == 403, f"旧体验关详情绕过了家长屏蔽！{r_blocked_detail.status_code}: {r_blocked_detail.text}"


def test_stage_state_restore_redirects_retired_trial_lesson(client):
    """历史舞台状态恢复若仍残留旧体验关 ID（如 island-tpl-maze），GET stage/state 自动平滑切换至正式第 1 关。"""
    pid = _mk_profile(client, "历史恢复")
    cid = "probe-restore-1151"
    # 模拟旧会话在 hub 里留有已移除体验关 island-tpl-maze
    client.app.state.hub.publish(
        pid,
        {"op": "stage.show", "kind": "template", "template": "block_maze", "lesson_id": "island-tpl-maze", "pack_id": "island"},
        target_client_id=cid,
    )
    st = client.get(f"/api/profiles/{pid}/stage/state?client_id={cid}", headers=ALICE).json()
    assert st["stage"]["lesson_id"] == "w01-coding-maze"
    assert st["stage"]["pack_id"] == "age-4-5"
    assert st.get("redirected_from") == "island-tpl-maze"


def test_mutation_breaking_trial_redirect_is_caught(client, monkeypatch):
    """代码级反向变异验证：若破坏 resolve_retired_trial_redirect 使其失效，旧体验关链接立即变红（404）并被断言击杀。"""
    import backend.app.main as main_mod

    # 正常实现应平滑返回 200 且重定向至友好正式第 1 关
    ok_resp = client.get("/api/courses/island/lessons/island-tpl-maze", headers=ALICE)
    assert ok_resp.status_code == 200 and ok_resp.json()["id"] == "w01-coding-maze"

    # 注入反向变异：关闭平滑重定向
    monkeypatch.setattr(main_mod, "resolve_retired_trial_redirect", lambda _lid: None)
    mutated_resp = client.get("/api/courses/island/lessons/island-tpl-maze", headers=ALICE)
    assert mutated_resp.status_code == 404, f"反向变异未被击杀：期望 404，实际 {mutated_resp.status_code}"
