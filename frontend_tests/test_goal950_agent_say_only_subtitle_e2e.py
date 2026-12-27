"""目标 #950 前端 Playwright E2E 回归测试：
严格落实属主 2026-12-27 03:07 UTC 原话：
1. 开启语音通话 / 开启站点 Agent 时，页面下方文字提示栏（#subtitle-text）严格只显示 Agent say 内容，
   与实际语音朗读 1:1 对齐（剥离 [say]/【say】、支持 epoch 乱序丢弃与 stop_playback 打断覆盖、零 XSS）；
2. 开启通话 / 开启站点 Agent 时，站点本地/机器提示（首屏静态欢迎语、切关导语 lesson_intro、
   通关/连错/护眼/家长叮嘱、20s idle_nag、盲听提示、点读示范 speakUserDemo、工具入参 open_lesson.subtitle、
   非 advisory subtitle.speak）严禁覆写 #subtitle-text，而是仅上报/转交给站点 Agent；
3. 关闭通话后，恢复站点原有机器/本地提示逻辑（文字提示与本地播报均恢复）；
4. 通话开关往返切换（关→开→关→开）状态干净无旧机器提示残留；
5. 双视口（桌面 1024×768 + 手机 390×844）真实渲染与脱敏截图。
"""
from __future__ import annotations

import time
import pytest

from frontend_tests.conftest import api_fetch, get_state, shot


def _wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(f"() => ({expr})")
            if last:
                return last
        except Exception:
            pass
        page.wait_for_timeout(60)
    raise AssertionError(f"wait_eval 超时 ({timeout_ms}ms): {expr} (last={last!r})")


def _install_sdk_950_probe(page, *, voice_online: bool = True) -> None:
    voice_js = "true" if voice_online else "false"
    page.add_init_script(
        f"""
        window.__kidsEnableSupaiSdk = true;
        window.__probe950 = {{
          voiceOnline: {voice_js},
          opts: null,
          pushes: [],
          localSpeaks: [],
          emitTranscript(tr) {{
            if (this.opts && typeof this.opts.onTranscript === "function") {{
              this.opts.onTranscript(tr);
            }}
          }},
          emitStopPlayback(info) {{
            if (this.opts && typeof this.opts.onStopPlayback === "function") {{
              this.opts.onStopPlayback(info || {{}});
            }}
          }},
          emitVoiceState(vs) {{
            if (this.opts && typeof this.opts.onVoiceState === "function") {{
              this.opts.onVoiceState(vs);
            }}
          }},
        }};
        try {{
          Object.defineProperty(window, "speechSynthesis", {{
            configurable: true,
            value: {{
              speaking: false,
              pending: false,
              getVoices: () => [{{ lang: "zh-CN", name: "MockZH950" }}],
              cancel: () => {{}},
              speak: (u) => {{
                window.__probe950.localSpeaks.push(String((u && u.text) || ""));
                setTimeout(() => {{ if (u && typeof u.onend === "function") u.onend(); }}, 20);
              }},
            }},
          }});
        }} catch (e) {{}}
        window.SupaiSiteSDK = {{
          create(opts) {{
            window.__probe950.opts = opts;
            return {{
              clientId: "cli-950-e2e",
              async init() {{
                if (window.__probe950.voiceOnline && typeof opts.onVoiceState === "function") {{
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
              isVoiceActive: () => !!window.__probe950.voiceOnline,
              startVoice: async () => {{
                window.__probe950.voiceOnline = true;
                if (opts.onVoiceState) opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                return {{ ok: true }};
              }},
              stopVoice: () => {{
                window.__probe950.voiceOnline = false;
                if (opts.onVoiceState) opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
              }},
              reportLocalSpeechStart() {{}},
              reportLocalSpeechEnd() {{}},
              async pushState(po) {{
                const snap = typeof opts.getState === "function" ? opts.getState() : {{}};
                window.__probe950.pushes.push({{
                  notifyAgent: !!(po && po.notifyAgent),
                  summary: String((po && po.summary) || ""),
                  snap,
                  ts: Date.now(),
                }});
                return {{ ok: true, seq: window.__probe950.pushes.length }};
              }},
              destroy() {{}},
            }};
          }},
        }};
        """
    )


@pytest.mark.parametrize(
    "vp_tag,viewport",
    [("desktop", {"width": 1024, "height": 768}), ("mobile", {"width": 390, "height": 844})],
)
def test_goal950_agent_say_only_subtitle_and_toggle_contract(server, browser, shots_dir, vp_tag, viewport):
    """全链路验证：开启通话仅显 Agent say + 本地提示转交 Agent + 打断/epoch + 关闭恢复机器提示 + 开关切换无残留。"""
    if server.get("external"):
        pytest.skip("本用例需要注入 mock SupaiSiteSDK 探针验证多通道字幕与 epoch 打断状态机")

    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_goal950_{vp_tag}"})
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    _install_sdk_950_probe(page, voice_online=True)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(
            page,
            "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'connected'",
            12000,
        )

        # 1. 开启通话后，未收到任何 Agent say 前：严禁残留首屏静态欢迎语或“正在唤醒小岛…”
        sub_initial = page.locator("#subtitle-text").inner_text().strip()
        assert "你好呀，我是波波" not in sub_initial, f"开启通话时静态欢迎语不应占着底部文字条: {sub_initial!r}"
        assert "正在唤醒小岛" not in sub_initial, f"开启通话时初始占位语不应残留: {sub_initial!r}"
        assert sub_initial == "", f"未收到 Agent say 前底部文字栏应为空，实际={sub_initial!r}"
        st_init = get_state(page)
        assert st_init["subtitle"]["agentSayOnly"] is True, st_init["subtitle"]
        assert page.locator("#subtitle-rail").get_attribute("data-agent-say-only") == "true"

        # 2. 收到 Agent say（带 [say] 前缀与 epoch=10）：底部文字条精确显示纯文本且 source='agent_say'
        page.evaluate(
            "() => window.__probe950.emitTranscript({ role: 'assistant', text: '[say] 【say】小朋友你好呀，我是波波！', final: true, epoch: 10 })"
        )
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.trim() === '小朋友你好呀，我是波波！'", 3000)
        st_say = get_state(page)
        assert st_say["subtitle"]["source"] == "agent_say"
        assert st_say["subtitle"]["text"] == "小朋友你好呀，我是波波！"
        assert st_say["assistantStatus"]["assistantEcho"] == "小朋友你好呀，我是波波！"
        shot(page, shots_dir, f"950-{vp_tag}-01-in-call-agent-say.png")

        # 3. 开启通话态下，遍历全部站点本地/机器提示入口：严禁覆盖 #subtitle-text，且必须转交给 Agent！
        page.evaluate("() => { window.__probe950.pushes.length = 0; window.__probe950.localSpeaks.length = 0; }")
        pid = st_say["profileId"]

        # 3a. 切关导语（advisory=true, lesson_intro）
        r_nav = api_fetch(page, "POST", "/api/stage/navigate", {"profile_id": pid, "lesson_id": "w01-coding-maze"})
        assert r_nav["status"] == 200
        _wait_eval(
            page,
            "window.__kidsIsland.getState().currentLesson && window.__kidsIsland.getState().currentLesson.id === 'w01-coding-maze'",
            8000,
        )
        page.wait_for_timeout(350)
        assert page.locator("#subtitle-text").inner_text().strip() == "小朋友你好呀，我是波波！", (
            f"切关本地导语违规覆盖了 Agent say 字幕: {page.locator('#subtitle-text').inner_text()!r}"
        )
        assert page.evaluate("() => window.__probe950.pushes.some(p => p.summary && p.summary.includes('建议话术'))"), (
            f"切关本地导语未转交给 Agent: {page.evaluate('() => window.__probe950.pushes')}"
        )

        # 3b. 护眼提醒（advisory=true, eyecare_reached）+ 非 advisory 机器提示 + 敏感凭据脱敏验证
        r_cmds = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {
                        "op": "subtitle.speak",
                        "text": "今天玩得够久啦，让小眼睛休息一下！Bearer secret_tok_950",
                        "mood": "sleepy",
                        "advisory": True,
                        "event_kind": "eyecare_reached",
                    },
                    {
                        "op": "subtitle.speak",
                        "text": "这是一条非 advisory 的机器本地提示，严禁覆盖底部字幕",
                        "mood": "gentle",
                    },
                ],
            },
        )
        assert r_cmds["status"] == 200
        _wait_eval(page, "window.__probe950.pushes.some(p => p.notifyAgent && p.summary.includes('护眼休息'))", 5000)
        _wait_eval(page, "window.__probe950.pushes.some(p => p.summary.includes('非 advisory'))", 5000)
        assert page.locator("#subtitle-text").inner_text().strip() == "小朋友你好呀，我是波波！", (
            f"后端 subtitle.speak 违规覆盖了 Agent say: {page.locator('#subtitle-text').inner_text()!r}"
        )
        # 安全：转发给 Agent 的建议话术必须完成凭据脱敏
        all_summaries = " ".join(page.evaluate("() => window.__probe950.pushes.map(p => p.summary)"))
        assert "secret_tok_950" not in all_summaries, f"转发给 Agent 的提示泄漏敏感凭据: {all_summaries}"
        local_speaks = page.evaluate("() => window.__probe950.localSpeaks")
        assert not any(("休息一下" in s or "非 advisory" in s) for s in local_speaks), f"通话开启态不应本地播报后台机器提示: {local_speaks}"

        # 3c. 20s 静默催促 idle_nag
        page.evaluate("() => window.__kidsIsland.bridge.triggerIdle(22)")
        page.wait_for_timeout(350)
        assert page.locator("#subtitle-text").inner_text().strip() == "小朋友你好呀，我是波波！"

        # 3d. 点读示范 speakUserDemo + 直接底层 subtitle.speak 均不得覆写底部 Agent say 字幕
        page.evaluate("() => window.__kidsIsland.subtitle.speakUserDemo({ text: '苹果苹果真好吃' }, { userInitiated: true })")
        page.evaluate("() => window.__kidsIsland.subtitle.speak({ text: '底层直接机器写入应被门控拦住' }, { local: true, silent: true })")
        page.wait_for_timeout(150)
        assert page.locator("#subtitle-text").inner_text().strip() == "小朋友你好呀，我是波波！", (
            f"点读示范或底层机器写入违规覆盖了 Agent say 字幕: {page.locator('#subtitle-text').inner_text()!r}"
        )

        # 3e. Agent 调 open_lesson 附带非 say 的 subtitle 参数 -> 不覆写底部字幕（非 voice say）
        res_open = page.evaluate(
            "async () => await window.__probe950.opts.actions.open_lesson({ lesson_id: 'w01-coding-maze', subtitle: '工具入参非say文案' })"
        )
        assert res_open["ok"] is True
        page.wait_for_timeout(200)
        assert page.locator("#subtitle-text").inner_text().strip() == "小朋友你好呀，我是波波！"

        # 3f. 盲听模式 stage.blind_mode：
        #     (i) 当前 Agent say 不含禁词 -> 不写入机器安全提示文案，保持原 Agent say
        page.evaluate(
            """() => {
              const f = document.querySelector('[data-testid="stage-iframe"]');
              window.dispatchEvent(new MessageEvent('message', {
                source: f ? f.contentWindow : window,
                data: { type: 'kids-island:stage.blind_mode', data: { active: true, forbidden: ['森林'], safe_subtitle: '机器盲听提示文案' } }
              }));
            }"""
        )
        page.wait_for_timeout(120)
        assert page.locator("#subtitle-text").inner_text().strip() == "小朋友你好呀，我是波波！"
        #     (ii) 若当前 Agent say 恰好含禁词 -> 仅清空防泄题，严禁写入机器提示文案
        page.evaluate("() => window.__probe950.emitTranscript({ role: 'assistant', text: '快找到森林里的波波！', final: true, epoch: 11 })")
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.trim() === '快找到森林里的波波！'", 3000)
        page.evaluate(
            """() => {
              const f = document.querySelector('[data-testid="stage-iframe"]');
              window.dispatchEvent(new MessageEvent('message', {
                source: f ? f.contentWindow : window,
                data: { type: 'kids-island:stage.blind_mode', data: { active: true, forbidden: ['森林'], safe_subtitle: '机器盲听提示文案' } }
              }));
            }"""
        )
        page.wait_for_timeout(120)
        sub_after_blind = page.locator("#subtitle-text").inner_text().strip()
        assert "森林" not in sub_after_blind and "机器盲听提示文案" not in sub_after_blind and sub_after_blind == ""

        # 4. 多句切句、epoch 乱序丢弃、stop_playback 打断与防 XSS
        page.evaluate("() => window.__probe950.emitTranscript({ role: 'assistant', text: '第一句新回复', final: true, epoch: 12 })")
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.trim() === '第一句新回复'", 3000)
        # 乱序旧 epoch=10 必须被丢弃
        page.evaluate("() => window.__probe950.emitTranscript({ role: 'assistant', text: '过期的旧句子', final: true, epoch: 10 })")
        page.wait_for_timeout(100)
        assert page.locator("#subtitle-text").inner_text().strip() == "第一句新回复"
        # 打断 stop_playback(epoch=13)：更新最小 epoch=13，旧 epoch=12 丢弃，新 epoch=13 干净覆盖
        page.evaluate("() => window.__probe950.emitStopPlayback({ epoch: 13 })")
        page.evaluate("() => window.__probe950.emitTranscript({ role: 'assistant', text: '打断前的迟到旧句', final: true, epoch: 12 })")
        page.wait_for_timeout(100)
        assert "迟到旧句" not in page.locator("#subtitle-text").inner_text()
        xss_text = "<img src=x onerror=alert(1)>打断后全新回答！"
        page.evaluate(
            "(t) => window.__probe950.emitTranscript({ role: 'assistant', text: t, final: true, epoch: 13 })",
            xss_text,
        )
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.includes('打断后全新回答')", 3000)
        assert page.locator("#subtitle-text img").count() == 0, "Agent say 严禁 HTML/XSS 注入"
        assert page.locator("#subtitle-text").inner_text().strip() == xss_text
        shot(page, shots_dir, f"950-{vp_tag}-02-in-call-after-interrupt-and-local-blocked.png")

        # 5. 点击顶部通话开关关闭通话 -> 恢复站点机器/本地提示逻辑（文字条 + 本地朗读均恢复）
        page.evaluate("() => { window.__probe950.localSpeaks.length = 0; }")
        page.locator('[data-testid="call-toggle"]').click()
        _wait_eval(page, "window.__kidsIsland.getState().subtitle.agentSayOnly === false", 4000)
        assert page.locator("#subtitle-rail").get_attribute("data-agent-say-only") == "false"

        r_off = api_fetch(
            page,
            "POST",
            "/api/agent/command",
            {
                "profile_id": pid,
                "commands": [
                    {
                        "op": "subtitle.speak",
                        "text": "通话已关闭，机器提示恢复正常显示啦！",
                        "mood": "happy",
                        "advisory": True,
                        "event_kind": "lesson_completed",
                    }
                ],
            },
        )
        assert r_off["status"] == 200
        _wait_eval(
            page,
            "document.getElementById('subtitle-text').textContent.includes('机器提示恢复正常显示啦')",
            5000,
        )
        assert any("机器提示恢复正常显示啦" in s for s in page.evaluate("() => window.__probe950.localSpeaks")), (
            "关闭通话后应恢复本地机器语音播报"
        )
        shot(page, shots_dir, f"950-{vp_tag}-03-call-off-machine-prompt-restored.png")

        # 6. 再次点击顶部通话开关开启通话 -> 刚在关闭态留下的机器提示必须立即清空无残留！
        page.locator('[data-testid="call-toggle"]').click()
        _wait_eval(page, "window.__kidsIsland.getState().subtitle.agentSayOnly === true", 4000)
        sub_reopened = page.locator("#subtitle-text").inner_text().strip()
        assert sub_reopened == "", f"重新开启通话时旧机器提示应清空无残留，实际={sub_reopened!r}"
        page.evaluate("() => window.__probe950.emitTranscript({ role: 'assistant', text: '我又回来陪你啦！', final: true, epoch: 14 })")
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.trim() === '我又回来陪你啦！'", 3000)

        assert errors == [], f"存在未捕获页面异常: {errors}"
    finally:
        ctx.close()
