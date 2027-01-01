"""目标 #1061 后端与源码契约回归测试：
1. P1-F3：StageHub 切关/回大厅清零旧字幕（防跨关残留与刷新重放），以及无顶层 subtitle 课程（如古诗 pg-g1-poem-01）回退 args.intro；
2. P2-F5：english_phonics_lab / pinyin_magic / science_lab 触控尺寸（>=44px）与竖屏分层媒体查询契约。
"""
from __future__ import annotations

import re
from pathlib import Path

from backend.app.stage import StageHub

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_f3_stage_hub_clears_stale_subtitle_on_stage_show():
    """切关（stage.show）必须清零该端与全局旧字幕，且旧无定向字幕不得回流覆盖新关卡。"""
    hub = StageHub()
    pid = 101
    cid = "e2e-tab-f3"

    # 1) 旧无定向字幕 + 本端进入迷宫产生字幕
    hub.publish(pid, {"op": "subtitle.speak", "text": "很早之前的全局字幕"})
    hub.publish(pid, {"op": "stage.show", "kind": "template", "template": "block_maze"}, target_client_id=cid, source="local_nav")
    hub.publish(pid, {"op": "subtitle.speak", "text": "拼一拼积木，让小机器人走到旗子那里！"}, target_client_id=cid, source="local_nav")
    st_maze = hub.state(pid, client_id=cid, allow_untargeted_subtitle=True)
    assert st_maze["subtitle"] is not None
    assert "拼一拼积木" in st_maze["subtitle"]["text"]

    # 2) 切入无字幕新关（仅 stage.show）-> 本端 subtitle 必须清零，且不得回流更早的无定向全局字幕
    hub.publish(pid, {"op": "stage.show", "kind": "template", "template": "poetry_garden"}, target_client_id=cid, source="local_nav")
    st_poetry = hub.state(pid, client_id=cid, allow_untargeted_subtitle=True)
    assert st_poetry["stage"]["template"] == "poetry_garden"
    assert st_poetry["subtitle"] is None, f"切关后残留旧字幕: {st_poetry['subtitle']}"

    # 3) 切关后若后续发布新的无定向字幕，应正常可见
    hub.publish(pid, {"op": "subtitle.speak", "text": "新关卡实时语音提示"})
    st_after = hub.state(pid, client_id=cid, allow_untargeted_subtitle=True)
    assert st_after["subtitle"] is not None
    assert st_after["subtitle"]["text"] == "新关卡实时语音提示"

    # 4) 全局 stage.show（返回大厅 companion）同样清空全局旧字幕
    hub.publish(pid, {"op": "stage.show", "kind": "companion", "scene": "island"})
    st_global = hub.state(pid)
    assert st_global["stage"]["kind"] == "companion"
    assert st_global["subtitle"] is None, f"全局切回大厅后残留旧字幕: {st_global['subtitle']}"


def test_f3_navigate_block_maze_to_poetry_and_companion_no_stale_subtitle(client):
    """真实 API 链路：编程迷宫 -> 古诗《咏鹅》(pg-g1-poem-01) -> 返回大厅，stage/state 绝不残留迷宫字幕。"""
    headers = {"x-supai-user-id": "f3-owner-1061"}
    pid = client.post("/api/profiles", json={"nickname": "字幕测试娃"}, headers=headers).json()["id"]
    cid = "e2e-f3-nav-client"

    # 1) 进入正式编程迷宫第 1 关
    r1 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "age-4-5", "lesson_id": "w01-coding-maze", "client_id": cid},
        headers=headers,
    )
    assert r1.status_code == 200
    st1 = client.get(f"/api/profiles/{pid}/stage/state", params={"client_id": cid}, headers=headers).json()
    assert st1["subtitle"] and "前进" in st1["subtitle"]["text"]

    # 2) 切入古诗《咏鹅》pg-g1-poem-01（课程 JSON 无顶层 subtitle，有 args.intro）
    r2 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "pack_id": "island", "lesson_id": "pg-g1-poem-01", "client_id": cid},
        headers=headers,
    )
    assert r2.status_code == 200
    st2 = client.get(f"/api/profiles/{pid}/stage/state", params={"client_id": cid}, headers=headers).json()
    sub2 = (st2.get("subtitle") or {}).get("text", "")
    assert "前进" not in sub2, f"切入古诗后仍残留编程迷宫字幕: {sub2!r}"
    assert "白鹅" in sub2 or "咏鹅" in sub2, f"古诗关应同步当前关引导文案，实际: {sub2!r}"

    # 3) 返回首页大厅 companion（不传 lesson_id）-> 旧关字幕必须清零
    r3 = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "scene": "island", "client_id": cid},
        headers=headers,
    )
    assert r3.status_code == 200
    st3 = client.get(f"/api/profiles/{pid}/stage/state", params={"client_id": cid}, headers=headers).json()
    assert st3["stage"]["kind"] == "companion"
    assert st3["subtitle"] is None, f"返回大厅后 stage/state 仍残留旧字幕: {st3['subtitle']}"


def test_f3_frontend_app_resets_subtitle_on_stage_lifecycle():
    """静态源码契约：frontend/app.js 在切关、stage.show 与回大厅生命周期均通过 SubtitleTrack 受控接口清零/重置字幕。"""
    src = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "function resetSubtitleForStage(" in src
    assert "state.subtitle.clearSubtitle(" in src
    # navigateToLesson 与 applyCommand(stage.show) 与 showWelcomeCompanion 均接入
    nav_m = re.search(r"async function navigateToLesson\([\s\S]*?\n\}", src)
    assert nav_m and "resetSubtitleForStage(" in nav_m.group(0)
    show_m = re.search(r'if \(cmd\.op === "stage\.show"\) \{[\s\S]*?state\.stage\.show\(cmd', src)
    assert show_m and "resetSubtitleForStage(" in show_m.group(0)
    home_m = re.search(r"function showWelcomeCompanion\(\) \{[\s\S]*?\n\}", src)
    assert home_m and ("resetSubtitleForStage(" in home_m.group(0) or "clearSubtitle(" in home_m.group(0))


def test_f5_english_pinyin_science_touch_target_css_contract():
    """静态源码契约：英/拼/科三大模板核心互动按钮须声明 >=44px 儿童友好触控高度且区分矮屏与常规竖屏。"""
    en = (REPO_ROOT / "templates_src" / "english_phonics_lab.src.html").read_text(encoding="utf-8")
    py = (REPO_ROOT / "templates_src" / "pinyin_magic.src.html").read_text(encoding="utf-8")
    sc = (REPO_ROOT / "templates_src" / "science_lab.src.html").read_text(encoding="utf-8")

    # 英语：朗读钮 .ep-spk-btn、操作钮 .ls-acts .btn、词卡 .ls-chip 均 >=44px，且不再在普通 max-width:480px 压到 34/32px
    assert re.search(r"\.ep-spk-btn\{[^}]*min-height:\s*(?:4[4-9]|[5-9]\d)px", en), "english .ep-spk-btn 缺 >=44px"
    assert not re.search(r"\.ls-acts\s+\.btn\{[^}]*min-height:\s*3[0-9]px", en), "english .ls-acts .btn 仍被压到 <40px"
    assert not re.search(r"\.ls-chip\{[^}]*height:\s*3[0-9]px", en), "english .ls-chip 仍被压到 <40px"
    assert "max-height:680px" in en or "max-height: 680px" in en, "english 缺少 680px 矮屏分层媒体查询"

    # 拼音：朗读钮 .pm-spk-btn、操作钮 .cl-acts .btn、字母胶囊 .cl-chip 均 >=44px
    assert re.search(r"\.pm-spk-btn\{[^}]*min-height:\s*(?:4[4-9]|[5-9]\d)px", py), "pinyin .pm-spk-btn 缺 >=44px"
    assert not re.search(r"\.cl-acts\s+\.btn\{[^}]*min-height:\s*3[0-9]px", py), "pinyin .cl-acts .btn 仍被压到 <40px"
    assert not re.search(r"\.cl-chip\{[^}]*height:\s*3[0-9]px", py), "pinyin .cl-chip 仍被压到 <40px"
    assert "max-height:680px" in py or "max-height: 680px" in py, "pinyin 缺少 680px 矮屏分层媒体查询"

    # 科学：非 phys-mode .lbtn 具备 >=44px 儿童友好触控高度（且保留非 phys-mode 窄屏 flex-wrap:wrap）
    assert re.search(r"body:not\(\.phys-mode\)\s+\.lbtn\{[^}]*min-height:\s*(?:4[4-9]|[5-9]\d)px", sc), "science .lbtn 缺 >=44px"
    assert re.search(r"body:not\(\.phys-mode\)\s+\.lab-actions\{[^}]*flex-wrap:wrap", sc)
