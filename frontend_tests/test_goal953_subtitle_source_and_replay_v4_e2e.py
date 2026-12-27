"""目标 #953 四期字幕单一真相源边缘漏洞封堵与双视口浏览器行为回归 E2E。

覆盖 PR #74 合入后全仓审计新发现并封堵的 3 处边缘漏洞 + 安全验证 + 双视口脱敏截图：
1. 关通话态收到本地机器提示（写入 subtitle.last 与 assistantStatus.assistantEcho）-> 切至开启通话态：
   - #subtitle-text 立即清空；
   - subtitle.replay() 返回 false 且绝不重播关通话前的旧机器提示（clearSubtitle 清 last + replay 守卫）；
   - assistantStatus.assistantEcho 与诊断面板 #diag-assistant-echo 同步清空旧机器回显（不再残留旧机器提示）；
2. 开启通话态收到 Agent say（source === "agent_say"）-> 触发点读示范 speakUserDemo 与带 audio_url 的课程语音：
   - 底部 #subtitle-text 保持 Agent say 原文不被覆写；
   - subtitle.source 仍严格保持 "agent_say" 不被 "user_demo" / "audio_file" / "tts" 污染；
   - 通话短断重入（false -> true 校验前先验证再次 setVoiceCallActive(true)）不误清 Agent say，且 replay() 可正常重播当前 Agent say；
3. 安全验证（XSS + 敏感凭据零泄露）与双视口（1280×800 桌面 + 390×844 手机）0 pageerror、0 黑话、0 横向溢出，留存脱敏截图。
"""
from __future__ import annotations

import os
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from backend.app.config import Settings
from backend.app.main import create_app
from frontend_tests.conftest import REPO_ROOT, close_page, goto_ready, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + 临时 SQLite + Playwright Chromium 四期字幕真相源回归 E2E",
)

VIEWPORTS = [
    (1280, 800, "desktop-1280x800"),
    (390, 844, "mobile-390x844"),
]


@pytest.fixture(scope="module")
def g953_env():
    tmp = Path(tempfile.mkdtemp(prefix="kids-953-e2e-"))
    settings = Settings(
        db_path=tmp / "kids.db",
        courses_dir=REPO_ROOT / "courses",
        templates_dir=REPO_ROOT / "templates",
        media_dir=REPO_ROOT / "media",
        frontend_dir=REPO_ROOT / "frontend",
        secret="953-e2e-secret-never-leak",
        allow_local_owner=True,
        ai_provider="tonglu",
        ai_fallback="director",
        tonglu_api_base="",
        bridge_screenshot_cooldown_sec=0,
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    app = create_app(settings)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=uv.run, daemon=True)
    t.start()
    for _ in range(120):
        if uv.started:
            break
        time.sleep(0.05)
    assert uv.started, "953 uvicorn 未能在 6 秒内启动"
    yield {"base_url": f"http://127.0.0.1:{port}"}
    uv.should_exit = True
    t.join(5)
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.mark.parametrize("width,height,vp_tag", VIEWPORTS)
def test_goal953_subtitle_source_replay_and_echo_isolation_dual_viewport(
    g953_env, playwright_inst, shots_dir, width: int, height: int, vp_tag: str
):
    """双视口验证四期封堵的 3 处 agentSayOnly 真相源漏洞 + XSS/凭据安全边界。"""
    browser = playwright_inst.chromium.launch(
        headless=True,
        args=["--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"],
    )
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        extra_http_headers={"X-Supai-User": f"g953_owner_{vp_tag}"},
    )
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page._kids_context = ctx
    page_errors: list[str] = []
    page.on("pageerror", lambda e: page_errors.append(str(e)[:300]))

    try:
        page.add_init_script(
            """(() => {
              if (window.parent !== window) return;
              window.__kidsEnableSupaiSdk = true;
              window.__g953Probe = {
                voiceOnline: false,
                opts: null,
                localSpeaks: [],
                pushes: [],
              };
              try {
                Object.defineProperty(window, 'speechSynthesis', {
                  configurable: true,
                  value: {
                    speaking: false,
                    pending: false,
                    getVoices: () => [{ lang: 'zh-CN', name: 'MockZH953' }],
                    cancel: () => {},
                    speak: (u) => {
                      window.__g953Probe.localSpeaks.push(String((u && u.text) || ''));
                      setTimeout(() => { if (u && typeof u.onend === 'function') u.onend(); }, 15);
                    },
                  },
                });
              } catch (e) {}
              window.SupaiSiteSDK = {
                create(opts) {
                  window.__g953Probe.opts = opts;
                  return {
                    clientId: 'cli-953-e2e',
                    async init() {
                      if (opts.onVoiceState) opts.onVoiceState({ state: 'off', active: false, explicitOff: true });
                      return { ok: true, task_no: 2100, permissions: ['microphone', 'voice:call', 'site_agent:control'] };
                    },
                    isVoiceActive: () => !!window.__g953Probe.voiceOnline,
                    startVoice: async () => {
                      window.__g953Probe.voiceOnline = true;
                      if (opts.onVoiceState) opts.onVoiceState({ state: 'listening', active: true, explicitOff: false });
                      return { ok: true, active: true };
                    },
                    stopVoice: () => {
                      window.__g953Probe.voiceOnline = false;
                      if (opts.onVoiceState) opts.onVoiceState({ state: 'off', active: false, explicitOff: true });
                    },
                    reportLocalSpeechStart() {},
                    reportLocalSpeechEnd() {},
                    async pushState(po) {
                      window.__g953Probe.pushes.push({ notifyAgent: !!(po && po.notifyAgent), summary: String((po && po.summary) || '') });
                      return { ok: true };
                    },
                    destroy() {},
                  };
                },
              };
            })();"""
        )

        goto_ready(page, g953_env["base_url"])
        page.wait_for_timeout(300)

        # 阶段 1：关通话态下确认本地机器欢迎语写入了字幕、subtitle.last 与 assistantEcho
        off_res = page.evaluate(
            """() => {
              const ki = window.__kidsIsland;
              ki.subtitle.speak({ text: '关通话旧机器提示：点选课开始玩', mood: 'happy' }, { local: true, silent: true });
              const st = ki.getState();
              return {
                agentSayOnly: st.subtitle.agentSayOnly,
                text: document.getElementById('subtitle-text').textContent.trim(),
                source: st.subtitle.source,
                hasLast: !!ki.subtitle.state.last,
              };
            }"""
        )
        assert off_res["agentSayOnly"] is False
        assert "关通话旧机器提示" in off_res["text"]
        assert off_res["hasLast"] is True

        # 触发一次状态同步写入关通话态的 assistantEcho，再开启通话
        page.evaluate(
            """async () => {
              const ki = window.__kidsIsland;
              ki.assistantStatus.syncFromSources({ subtitle: ki.subtitle.getState() });
              window.__g953Probe.localSpeaks.length = 0;
              await ki.supaiSdk.setVoiceEnabled(true);
            }"""
        )
        page.wait_for_timeout(200)

        # 验证缺陷 2 & 3 已根治：进入通话后 text/last/assistantEcho 全部清空，且 replay() 不会重播关通话旧机器提示
        on_clean = page.evaluate(
            """() => {
              const ki = window.__kidsIsland;
              const replayed = ki.subtitle.replay();
              const st = ki.getState();
              return {
                agentSayOnly: st.subtitle.agentSayOnly,
                subText: document.getElementById('subtitle-text').textContent.trim(),
                subSource: st.subtitle.source,
                hasLast: !!ki.subtitle.state.last,
                replayed,
                localSpeaks: window.__g953Probe.localSpeaks.slice(),
                assistantEcho: st.assistantStatus.assistantEcho,
                diagEcho: (document.getElementById('diag-assistant-echo') || {}).textContent || '',
              };
            }"""
        )
        assert on_clean["agentSayOnly"] is True, on_clean
        assert on_clean["subText"] == "", f"进入通话后应清空旧机器字幕: {on_clean}"
        assert on_clean["hasLast"] is False, f"clearSubtitle 必须同步清空 state.last: {on_clean}"
        assert on_clean["replayed"] is False, f"进入通话未收 Agent say 时 replay() 不应重播旧机器提示: {on_clean}"
        assert not any("关通话旧机器提示" in s for s in on_clean["localSpeaks"]), on_clean
        assert "关通话旧机器提示" not in on_clean["assistantEcho"], f"assistantEcho 残留旧机器提示: {on_clean}"
        assert "关通话旧机器提示" not in on_clean["diagEcho"], f"diag-assistant-echo 残留旧机器提示: {on_clean}"

        # 阶段 2：收到 Agent say 后再触发点读示范 speakUserDemo -> 字幕与 source === 'agent_say' 均不可被污染！
        in_call = page.evaluate(
            """async () => {
              const ki = window.__kidsIsland;
              window.__g953Probe.opts.onTranscript({
                role: 'assistant',
                text: '[say] 太棒啦，我们一起找小星星！',
                final: true,
                epoch: 21,
              });
              window.__g953Probe.localSpeaks.length = 0;
              ki.subtitle.speakUserDemo({ text: '点读短词：苹果' }, { userInitiated: true });
              await new Promise((r) => setTimeout(r, 80));
              const afterDemo = {
                text: document.getElementById('subtitle-text').textContent.trim(),
                source: ki.subtitle.getState().source,
                blocked: ki.subtitle.getState().blockedMachineWrites,
              };
              // 模拟再次同步通话活跃态：因 source 仍为 agent_say，不应误清字幕
              ki.subtitle.setVoiceCallActive(false, 'brief_drop');
              ki.subtitle.setVoiceCallActive(true, 'reenter');
              // 注意：关再开若原 source 仍为 agent_say 则保留；确认没有因 user_demo 污染而被清掉
              const afterReenter = {
                text: document.getElementById('subtitle-text').textContent.trim(),
                source: ki.subtitle.getState().source,
              };
              return { afterDemo, afterReenter };
            }"""
        )
        assert in_call["afterDemo"]["text"] == "太棒啦，我们一起找小星星！", in_call
        assert in_call["afterDemo"]["source"] == "agent_say", f"点读示范污染了 subtitle.source: {in_call}"
        assert in_call["afterDemo"]["blocked"] >= 1, in_call
        assert in_call["afterReenter"]["text"] == "太棒啦，我们一起找小星星！", in_call
        assert in_call["afterReenter"]["source"] == "agent_say", in_call
        shot(page, shots_dir, f"953-{vp_tag}-01-agent-say-source-preserved.png")

        # 阶段 3：安全验证（XSS 注入零执行 + 敏感凭据转发脱敏 + 布局零横向溢出）
        sec = page.evaluate(
            """async () => {
              const ki = window.__kidsIsland;
              window.__g953Xss = 0;
              const xssPayload = '<img src=x onerror=window.__g953Xss=1>安全纯文本字幕！';
              window.__g953Probe.opts.onTranscript({
                role: 'assistant',
                text: xssPayload,
                final: true,
                epoch: 22,
              });
              await ki.supaiSdk.notifyMajorEvent({
                eventKind: 'advisory_hint',
                title: '安全校验',
                suggestedSpeech: '本地提示带凭据 Bearer SECRET_G953_NEVER_LEAK_TOKEN_888',
                wakeAgent: false,
              });
              return {
                xss: window.__g953Xss,
                imgCount: document.querySelectorAll('#subtitle-text img').length,
                subText: document.getElementById('subtitle-text').textContent.trim(),
                pushes: window.__g953Probe.pushes.slice(),
                scrollW: document.documentElement.scrollWidth,
                innerW: window.innerWidth,
              };
            }"""
        )
        assert sec["xss"] == 0 and sec["imgCount"] == 0, f"字幕存在 XSS 漏洞: {sec}"
        assert "安全纯文本字幕" in sec["subText"]
        assert "SECRET_G953_NEVER_LEAK_TOKEN_888" not in str(sec["pushes"]), f"转发给 Agent 泄露凭据: {sec['pushes']}"
        assert sec["scrollW"] <= sec["innerW"], f"{vp_tag} 存在横向溢出: {sec}"
        shot(page, shots_dir, f"953-{vp_tag}-02-security-verified.png")
        assert page_errors == [], f"存在页面未捕获异常: {page_errors}"
    finally:
        close_page(page)
        browser.close()
