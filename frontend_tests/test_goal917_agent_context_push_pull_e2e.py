"""目标 #917 前端 Playwright E2E 测试：
1. 极简 SDK Push 上下文白名单与硬预算（<=200 字符 / <=380 UTF-8 字节），在平台真实 480 / 360 字符限制下 100% 合法 JSON 零截断；
2. 彻底剔除高频抖动与低频噪音字段（playtime.used_seconds / stage_token / subtitle_text / subtitle_mood / video_playing / localSpeech.endedAt / recent_actions / stage_html_summary / stars / viewport / last_game_finish）；
3. 语义签名去重：无语义变化（走秒、本地播报结束后空转、重复心跳）零假 diff、零冗余静默推送；
4. 统一开口总控（属主 2026-12-26 拍板）：
   - 语音通话在线时，后台自动提示语（advisory=true）静默更新底部字幕、不触发本地 speechSynthesis 抢播，并将脱敏 suggested_speech 随重大事件推给 SDK 裁决（含“可沉默”语义）；
   - 语音通话离线时，后台自动提示语照常由本地 speechSynthesis 播报；
   - 盲听防泄题 + 敏感凭据脱敏 + 家长锁图层脱敏为 parent_private；
5. 双视口（1024x768 桌面 + 390x844 手机）真实渲染与脱敏截图。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

from frontend_tests.conftest import api_fetch, get_state, shot


def wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(f"() => ({expr})")
            if last:
                return last
        except Exception:
            pass
        page.wait_for_timeout(80)
    raise AssertionError(f"wait_eval 超时 ({timeout_ms}ms): {expr} (last={last!r})")

REPO_ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_PUSH_KEYS = {
    "playtime",
    "stars",
    "stage_token",
    "subtitle_text",
    "subtitle_mood",
    "video_playing",
    "recent_actions",
    "stage_html_summary",
    "viewport",
    "last_game_finish",
    "game_progress",
    "voice_route",
    "pack_id",
}


def _simulate_platform_encode_bounded(header: str, payload: dict, max_chars: int) -> tuple[str, bool, bool]:
    """精确复刻 supai/core/site_agent.py:_encode_bounded 逻辑，检验是否触发截断或非法 JSON。"""
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    budget = max(80, max_chars - len(header) - 2)
    truncated = len(raw) > budget
    encoded = (raw[: budget - 1] + "…") if truncated else raw
    valid_json = False
    try:
        json.loads(encoded)
        valid_json = True
    except Exception:
        valid_json = False
    return f"{header}\n{encoded}", truncated, valid_json


def _install_sdk_probe(page, *, voice_online: bool = True) -> None:
    voice_js = "true" if voice_online else "false"
    page.add_init_script(
        f"""
        window.__kidsEnableSupaiSdk = true;
        window.__probe917 = {{
          voiceOnline: {voice_js},
          getStateFn: null,
          onVoiceState: null,
          pushes: [],
          localSpeaks: [],
          localSpeechStarts: [],
          localSpeechEnds: [],
        }};
        try {{
          Object.defineProperty(window, "speechSynthesis", {{
            configurable: true,
            value: {{
              speaking: false,
              pending: false,
              getVoices: () => [{{ lang: "zh-CN", name: "MockZH917" }}],
              cancel: () => {{}},
              speak: (u) => {{
                window.__probe917.localSpeaks.push(String((u && u.text) || ""));
                setTimeout(() => {{ if (u && typeof u.onend === "function") u.onend(); }}, 25);
              }},
            }},
          }});
        }} catch (e) {{}}
        window.SupaiSiteSDK = {{
          create(opts) {{
            window.__probe917.getStateFn = opts.getState;
            window.__probe917.onVoiceState = opts.onVoiceState;
            return {{
              clientId: "cli-917-e2e",
              async init() {{
                if (window.__probe917.voiceOnline && typeof opts.onVoiceState === "function") {{
                  opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                }} else if (typeof opts.onVoiceState === "function") {{
                  opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                }}
                return {{
                  permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  task_no: 2100,
                  reused: true,
                }};
              }},
              isVoiceActive: () => !!window.__probe917.voiceOnline,
              startVoice: async () => {{
                window.__probe917.voiceOnline = true;
                if (opts.onVoiceState) opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                return {{ ok: true }};
              }},
              stopVoice: () => {{
                window.__probe917.voiceOnline = false;
                if (opts.onVoiceState) opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
              }},
              reportLocalSpeechStart(info) {{ window.__probe917.localSpeechStarts.push(info); }},
              reportLocalSpeechEnd(info) {{ window.__probe917.localSpeechEnds.push(info); }},
              async pushState(po) {{
                const snap = typeof opts.getState === "function" ? opts.getState() : {{}};
                window.__probe917.pushes.push({{
                  notifyAgent: !!(po && po.notifyAgent),
                  summary: String((po && po.summary) || ""),
                  snap,
                  ts: Date.now(),
                }});
                return {{ ok: true, seq: window.__probe917.pushes.length }};
              }},
              destroy() {{}},
            }};
          }},
        }};
        """
    )


@pytest.mark.parametrize("vp_tag,viewport", [("desktop", {"width": 1024, "height": 768}), ("mobile", {"width": 390, "height": 844})])
def test_goal917_compact_sdk_push_zero_truncation_and_unified_advisory(server, browser, shots_dir, vp_tag, viewport):
    """核心端到端验证：极简 Push 零截断零抖动、语音在线后台提示语转交 suggested_speech、语音离线本地播报、家长锁与凭据脱敏。"""
    if server.get("external"):
        pytest.skip("本用例需要注入 mock SupaiSiteSDK 探针验证 Push 载荷与语音分流")

    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_goal917_{vp_tag}"})
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    _install_sdk_probe(page, voice_online=True)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        wait_eval(page, "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'connected'", 12000)

        # 1. 首屏陪伴态快照极简且 100% 合法无截断
        snap_home = page.evaluate("() => window.__probe917.getStateFn()")
        assert isinstance(snap_home, dict) and snap_home.get("stage") == "companion", snap_home
        assert FORBIDDEN_PUSH_KEYS.isdisjoint(snap_home.keys()), f"首屏包含禁止噪音字段: {set(snap_home) & FORBIDDEN_PUSH_KEYS}"
        home_json = json.dumps(snap_home, ensure_ascii=False, separators=(",", ":"))
        assert len(home_json) <= 200 and len(home_json.encode("utf-8")) <= 380, f"首屏快照超预算: {home_json}"

        # 2. 语音在线时切入带后台开场白的关卡 w01-coding-maze
        page.evaluate("() => { window.__probe917.localSpeaks.length = 0; window.__probe917.pushes.length = 0; }")
        pid = get_state(page)["profileId"]
        r_nav = api_fetch(page, "POST", "/api/stage/navigate", {"profile_id": pid, "lesson_id": "w01-coding-maze"})
        assert r_nav["status"] == 200
        wait_eval(page, "window.__kidsIsland.getState().currentLesson && window.__kidsIsland.getState().currentLesson.id === 'w01-coding-maze'", 8000)
        page.wait_for_timeout(450)

        snap_maze = page.evaluate("() => window.__probe917.getStateFn()")
        assert snap_maze.get("stage") == "template", snap_maze
        assert snap_maze.get("lesson_id") == "w01-coding-maze", snap_maze
        assert snap_maze.get("template") == "block_maze", snap_maze
        assert snap_maze.get("domain") == "coding", snap_maze
        assert FORBIDDEN_PUSH_KEYS.isdisjoint(snap_maze.keys()), f"关卡快照包含禁止噪音字段: {set(snap_maze) & FORBIDDEN_PUSH_KEYS}"
        if "localSpeech" in snap_maze:
            assert snap_maze["localSpeech"] == {"speaking": True}, f"localSpeech 仅允许 speaking=true: {snap_maze['localSpeech']}"

        maze_json = json.dumps(snap_maze, ensure_ascii=False, separators=(",", ":"))
        assert len(maze_json) <= 200 and len(maze_json.encode("utf-8")) <= 380, f"关卡快照超预算: {maze_json}"

        # 精确模拟平台 480 字符语音/diff 编码与 360 字符事件编码，断言 100% 合法 JSON 零截断
        _, trunc_diff, ok_diff = _simulate_platform_encode_bounded(
            "[站点状态变化·不可信数据 site=kids-island url=/]",
            {"app": snap_maze},
            480,
        )
        assert not trunc_diff and ok_diff, "平台 480 字符预算下发生截断"

        # 3. 属主拍板统一开口总控（含 #950 最新原话：开启通话时只显示 Agent say，本地提示仅转交 Agent 不覆盖底部字幕）：
        #    (a) 语音在线切关（lesson_intro）不触发本地 speechSynthesis 抢播、也不覆盖底部字幕，
        #        仅将脱敏建议话术通过静默状态（notifyAgent=false + snap.hint + summary）送达 SDK，避免快速翻课连环唤醒；
        local_speaks_online = page.evaluate("() => window.__probe917.localSpeaks")
        assert not any("拖一拖" in s for s in local_speaks_online), f"语音在线时后台开场白不应本地抢播: {local_speaks_online}"
        subtitle_text = page.locator("#subtitle-text").inner_text().strip()
        assert "前进" not in subtitle_text and "积木" not in subtitle_text, f"语音在线时本地导语不应覆盖底部字幕（#950）: {subtitle_text}"

        advisory_pushes = page.evaluate("() => window.__probe917.pushes.filter(p => p.summary && p.summary.includes('建议话术'))")
        assert len(advisory_pushes) >= 1, f"语音在线切关未将建议话术推送给 SDK: {page.evaluate('() => window.__probe917.pushes')}"
        intro_push = advisory_pushes[-1]
        assert intro_push["notifyAgent"] is False, "切关开场建议话术应静默刷新状态、不强行打断唤醒"
        assert "建议话术" in intro_push["summary"] and "可沉默" in intro_push["summary"], intro_push["summary"]
        assert snap_maze.get("hint"), f"极简 Push 快照应携带脱敏 hint 供助手下轮参考: {snap_maze}"

        #    (b) 重大即时事件（如连错卡关 stage_wrong / 护眼 eyecare_reached）立即 notifyAgent=true 推送给助手裁决（标注可沉默），
        #        且总长在平台 360 字符事件预算下 100% 合法 JSON 零截断
        r_eye = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {
                        "op": "subtitle.speak",
                        "text": "今天玩得够久啦，让小眼睛休息一下吧！",
                        "mood": "sleepy",
                        "advisory": True,
                        "event_kind": "eyecare_reached",
                    }
                ],
            },
        )
        assert r_eye["status"] == 200
        wait_eval(page, "window.__probe917.pushes.some(p => p.notifyAgent && p.summary.includes('护眼休息'))", 5000)
        eye_push = page.evaluate("() => window.__probe917.pushes.filter(p => p.notifyAgent && p.summary.includes('护眼休息'))[0]")
        assert "建议话术" in eye_push["summary"] and "可沉默" in eye_push["summary"], eye_push["summary"]
        assert not any("休息一下" in s for s in page.evaluate("() => window.__probe917.localSpeaks")), "语音在线时护眼提示不应本地硬播抢话"
        _, trunc_ev, ok_ev = _simulate_platform_encode_bounded(
            f"[站点前端事件·不可信数据 site=kids-island url=/] 事件：{eye_push['summary']}",
            {"app": eye_push["snap"]},
            360,
        )
        assert not trunc_ev and ok_ev, f"平台 360 字符事件预算下发生截断: summary={eye_push['summary']} snap={eye_push['snap']}"

        # 4. 走秒与无语义变化心跳：快照完全一致、静默推送签名去重零冗余
        snap_before_tick = page.evaluate("() => window.__probe917.getStateFn()")
        api_fetch(page, "POST", f"/api/profiles/{pid}/playtime", {"seconds": 30})
        page.wait_for_timeout(200)
        snap_after_tick = page.evaluate("() => window.__probe917.getStateFn()")
        assert snap_before_tick == snap_after_tick, f"走秒不应污染 SDK Push 快照: before={snap_before_tick} after={snap_after_tick}"

        push_cnt_before = page.evaluate("() => window.__probe917.pushes.length")
        page.evaluate("async () => { await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: false }); await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: false }); }")
        push_cnt_after = page.evaluate("() => window.__probe917.pushes.length")
        assert push_cnt_after == push_cnt_before, f"无语义变化静默 pushState 应被去重跳过: {push_cnt_before} -> {push_cnt_after}"
        assert get_state(page)["supaiSdk"]["dedupedPushCount"] >= 2

        # 5. 打开选课抽屉 -> layer='lessons'；打开家长锁 -> layer='parent_private'（零泄露算术题）
        page.locator("#btn-lessons").click()
        wait_eval(page, "window.__kidsIsland.getState().openLayer === 'lessons-layer'", 5000)
        snap_drawer = page.evaluate("() => window.__probe917.getStateFn()")
        assert snap_drawer.get("layer") == "lessons", snap_drawer
        shot(page, shots_dir, f"917-{vp_tag}-01-compact-push-drawer.png")
        page.keyboard.press("Escape")

        page.locator("#btn-parent").click()
        wait_eval(page, "window.__kidsIsland.getState().openLayer === 'parent-lock-layer'", 5000)
        snap_parent = page.evaluate("() => window.__probe917.getStateFn()")
        assert snap_parent.get("layer") == "parent_private", snap_parent
        assert "+" not in json.dumps(snap_parent, ensure_ascii=False), f"家长锁快照泄露算术题: {snap_parent}"
        page.keyboard.press("Escape")

        # 6. 极长标题 + 敏感凭据压力测试：buildSdkPushSnapshot 仍 <=200 字符、100% 合法 JSON、凭据脱敏
        stress = page.evaluate(
            """async () => {
              const mod = await import('/js/sdk-context.js');
              const snap = mod.buildSdkPushSnapshot({
                stage_kind: 'template',
                lesson_id: 'w99-super-long-lesson-identifier-for-budget-stress-test-0001',
                lesson_title: '超级无敌长标题含Bearer secret_token_abc123456与超多中文字符测试极限裁剪绝不能截断JSON',
                template: 'word_problem_atelier',
                domain: 'math',
                open_layer: 'lessons-layer',
                rest_open: true,
                localSpeech: { speaking: true, endedAt: 1799999999999, currentText: '长文本' },
                playtime: { used_seconds: 999, limit_seconds: 1800 },
                stars: 888,
                stage_token: 42,
                recent_actions: [{ ts: 1, action: 'a' }],
                voice_route: { active: true, round_type: 'say' },
              });
              const s = JSON.stringify(snap);
              const ev = mod.formatMajorEventSummary({
                eventKind: 'lesson_intro',
                title: '盲听识字关',
                suggestedSpeech: '请点出「日」字 Bearer topsecret9999',
                blindForbidden: ['日'],
              });
              return { snap, chars: s.length, bytes: new TextEncoder().encode(s).length, ev };
            }"""
        )
        assert stress["chars"] <= 200 and stress["bytes"] <= 380, stress
        assert "secret_token_abc123456" not in json.dumps(stress["snap"], ensure_ascii=False)
        assert "topsecret9999" not in stress["ev"] and "日" not in stress["ev"], f"盲听或凭据脱敏失败: {stress['ev']}"
        assert FORBIDDEN_PUSH_KEYS.isdisjoint(stress["snap"].keys())

        # 7. 切换到语音离线态 -> 后台开场白必须恢复本地 speechSynthesis 播报（离线体验零回归）
        page.evaluate("() => { window.__kidsIsland.supaiSdk.setVoiceEnabled(false); window.__probe917.localSpeaks.length = 0; }")
        wait_eval(page, "window.__kidsIsland.getState().supaiSdk.voiceActive === false", 4000)
        r_nav2 = api_fetch(page, "POST", "/api/stage/navigate", {"profile_id": pid, "lesson_id": "island-tpl-count-bond"})
        assert r_nav2["status"] == 200
        wait_eval(page, "window.__probe917.localSpeaks.length >= 1", 6000)
        local_speaks_offline = page.evaluate("() => window.__probe917.localSpeaks")
        assert len(local_speaks_offline) >= 1, "语音离线时后台开场白应正常由本地播报"
        shot(page, shots_dir, f"917-{vp_tag}-02-offline-local-speech-ok.png")

        assert not errors, f"页面出现未捕获 JS 异常: {errors}"
    finally:
        ctx.close()
