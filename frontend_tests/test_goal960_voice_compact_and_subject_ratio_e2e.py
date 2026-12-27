"""目标 #960 底部「语音问波波」与字幕区紧凑化 + 课程主体占比与字图放大回归守卫 E2E。

覆盖：
1. phys-g3-thermal-05（science_lab / thermal_states）在 390×844（手机）、768×1024（平板）、1280×800（桌面）
   下的非通话态与语音通话含 Agent [say] 字幕态：硬约束底部 #subtitle-rail 占屏上限、#main-stage/#stage-view
   与实验主体 .lab-canvas-wrap 占屏下限、.lab-bar 单行高度上限、实验 SVG 尺寸与题干/选项字号下限、
   0 水平溢出、0 console error / 0 pageerror，以及语音/打字/实验完整交互无回归；
2. 跨学科多模板（idiom_vocab_arena / math_lab_g35 / word_problem_atelier）手机与桌面视口占比、
   .voice-cue 单行紧凑与零裁切零溢出巡检；
3. 在线反向变异验证：故意将 .app 改回旧 81fr/19fr 或将 .lab-bar 膨胀至 92px 时，布局契约校验函数必定红灯拦截。
"""
from __future__ import annotations

import os
import pytest

from conftest import assert_layout, close_page, goto_ready, open_page, shot

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="本地真实 uvicorn + SQLite + Chromium 布局占比与反向变异回归测试",
)

SAMPLE_AGENT_SAY = "热空气受热变轻往上飘，冷空气沉下来补充，快点蜡烛和冰袋看看风箱里的气流吧！"


def _install_vcall_probe(page) -> None:
    page.add_init_script(
        """
        (() => {
          if (window.parent !== window) return;
          window.__kidsEnableSupaiSdk = true;
          let _opts = null;
          window.__emit960AgentSay = (txt, epoch = 10) => {
            if (_opts && typeof _opts.onTranscript === "function") {
              _opts.onTranscript({ role: "assistant", text: "[say] " + txt, final: true, epoch });
            }
          };
          window.SupaiSiteSDK = {
            create(opts) {
              _opts = opts;
              let active = true;
              return {
                clientId: "cl_960_e2e",
                isVoiceActive() { return active; },
                isUplinkPaused() { return false; },
                setUplinkPaused() { return true; },
                getAudioDiagnostics() {
                  return { audioSuspended: false, ctxState: "running", uplinkFrames: 120, uplinkPaused: false, trackReadyState: "live" };
                },
                async init() {
                  if (opts && typeof opts.onVoiceState === "function") {
                    opts.onVoiceState({ state: "listening", active: true, explicitOff: false });
                  }
                  return {
                    task_no: 2100,
                    reused: true,
                    needs_consent: false,
                    voice_default_on: true,
                    permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                  };
                },
                async pushState() { return { ok: true }; },
                async startVoice() {
                  active = true;
                  if (opts && typeof opts.onVoiceState === "function") {
                    opts.onVoiceState({ state: "listening", active: true, explicitOff: false });
                  }
                  return { ok: true };
                },
                stopVoice() {
                  active = false;
                  if (opts && typeof opts.onVoiceState === "function") {
                    opts.onVoiceState({ state: "off", active: false, explicitOff: true });
                  }
                },
              };
            },
          };
        })();
        """
    )


def _navigate_lesson(page, pid: str, pack_id: str, lesson_id: str, tpl: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    page.evaluate(
        """async ([pid, pk, lid]) => {
            const r = await fetch('/api/stage/navigate', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({profile_id: pid, pack_id: pk, lesson_id: lid}),
            });
            if (!r.ok) throw new Error('navigate failed: ' + r.status);
        }""",
        [pid, pack_id, lesson_id],
    )
    page.wait_for_function(
        """([tok, tpl]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return sv && sv.dataset.stageToken !== tok && f && f.dataset.template === tpl;
        }""",
        arg=[prev_tok, tpl],
        timeout=15000,
    )
    fr = page.query_selector('iframe[data-testid="stage-iframe"]').content_frame()
    for _ in range(50):
        if fr and fr.evaluate("() => document.readyState === 'complete' && !!document.body.dataset.ready"):
            break
        page.wait_for_timeout(80)
    page.wait_for_timeout(250)
    return fr


def collect_subject_layout_metrics(page, fr) -> dict:
    shell = page.evaluate(
        """() => {
            const vw = window.innerWidth, vh = window.innerHeight;
            const stage = document.getElementById('main-stage').getBoundingClientRect();
            const view = document.getElementById('stage-view').getBoundingClientRect();
            const rail = document.getElementById('subtitle-rail').getBoundingClientRect();
            const talkBtn = document.getElementById('btn-bobo-talk').getBoundingClientRect();
            const ovfX = Math.max(document.documentElement.scrollWidth - vw, document.body.scrollWidth - vw);
            return {
                vw, vh,
                ovfX: Math.round(ovfX),
                stageRatio: stage.height / vh,
                viewRatio: view.height / vh,
                railHeight: rail.height,
                railRatio: rail.height / vh,
                overlap: stage.bottom > rail.top + 0.5,
                talkBtnW: talkBtn.width,
                talkBtnH: talkBtn.height,
            };
        }"""
    )
    inner = fr.evaluate(
        """() => {
            const vw = window.innerWidth, vh = window.innerHeight;
            const ovfX = Math.max(document.documentElement.scrollWidth - vw, document.body ? (document.body.scrollWidth - vw) : 0);
            const r = (sel) => {
                const el = document.querySelector(sel);
                if (!el) return null;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return null;
                const b = el.getBoundingClientRect();
                return { w: b.width, h: b.height, fontPx: parseFloat(cs.fontSize) || 0, left: b.left, right: b.right, top: b.top, bottom: b.bottom };
            };
            const bar = r('.lab-bar, .iva-bar, .mlg-bar, .wpa-bar, .rd-bar, .pg-bar, .lm-bar, .sb-bar');
            const cue = r('.voice-cue');
            const canvasWrap = r('.lab-canvas-wrap');
            const svg = r('.phys-svg');
            const prompt = r('.phys-prompt');
            const choice = r('.phys-choice');
            const clipped = [];
            for (const b of document.querySelectorAll('button:not(:disabled)')) {
                if (b.hidden) continue;
                const cs = getComputedStyle(b);
                if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                const br = b.getBoundingClientRect();
                if (br.width < 4 || br.height < 4) continue;
                if (br.left < -2 || br.right > vw + 2) {
                    clipped.push({ text: (b.innerText || '').trim().slice(0, 16), left: Math.round(br.left), right: Math.round(br.right), vw });
                }
            }
            return { vw, vh, ovfX: Math.round(ovfX), bar, cue, canvasWrap, svg, prompt, choice, clipped };
        }"""
    )
    return {"shell": shell, "inner": inner}


def check_subject_layout_contract(metrics: dict, *, is_phys_lab: bool = False) -> list[str]:
    """校验目标 #960 主体占比与底部紧凑硬契约，返回违规列表（空列表代表通过）。"""
    violations: list[str] = []
    sh = metrics["shell"]
    inn = metrics["inner"]
    vh = sh["vh"]

    if sh["ovfX"] > 2:
        violations.append(f"shell_overflow_x:{sh['ovfX']}")
    if inn["ovfX"] > 2:
        violations.append(f"inner_overflow_x:{inn['ovfX']}")
    if sh["overlap"]:
        violations.append("stage_rail_overlap")
    if sh["railRatio"] > 0.12:
        violations.append(f"subtitle_rail_ratio_too_large:{sh['railRatio']:.3f}>0.120")
    if sh["stageRatio"] < 0.85:
        violations.append(f"main_stage_ratio_too_small:{sh['stageRatio']:.3f}<0.850")
    if sh["viewRatio"] < 0.78:
        violations.append(f"stage_view_ratio_too_small:{sh['viewRatio']:.3f}<0.780")
    if inn["bar"] and inn["bar"]["h"] > 44.0:
        violations.append(f"inner_voice_bar_too_tall:{inn['bar']['h']:.1f}px>44px")
    if inn["cue"] and inn["cue"]["h"] > 38.0:
        violations.append(f"voice_cue_too_tall:{inn['cue']['h']:.1f}px>38px")
    if inn["clipped"]:
        violations.append(f"clipped_buttons:{inn['clipped']}")

    if is_phys_lab:
        if not inn["canvasWrap"]:
            violations.append("missing_lab_canvas_wrap")
        else:
            content_ratio = inn["canvasWrap"]["h"] / vh
            if content_ratio < 0.68:
                violations.append(f"phys_content_ratio_too_small:{content_ratio:.3f}<0.680")
        min_svg_h = 180.0 if sh["vw"] <= 500 else (260.0 if sh["vh"] >= 950 else 380.0)
        if not inn["svg"] or inn["svg"]["h"] < min_svg_h:
            got = inn["svg"]["h"] if inn["svg"] else 0.0
            violations.append(f"phys_svg_too_small:{got:.1f}px<{min_svg_h:.1f}px")
        if not inn["prompt"] or inn["prompt"]["fontPx"] < 14.0:
            got = inn["prompt"]["fontPx"] if inn["prompt"] else 0.0
            violations.append(f"phys_prompt_font_too_small:{got:.1f}px<14.0px")
        if not inn["choice"] or inn["choice"]["fontPx"] < 13.0:
            got = inn["choice"]["fontPx"] if inn["choice"] else 0.0
            violations.append(f"phys_choice_font_too_small:{got:.1f}px<13.0px")
    return violations


def _stub_local_supai_probes(page) -> None:
    """本地独立 uvicorn 不经主平台反代，stub 掉预期 404 的 /_supai/ 探针，使真实 0 console error 断言更严密。"""
    page.route(
        "**/_supai/voice-call/info*",
        lambda route: route.fulfill(status=200, content_type="application/json", body='{"available":false}'),
    )
    page.route(
        "**/_supai/sdk.js*",
        lambda route: route.fulfill(status=200, content_type="application/javascript", body="/* stub */"),
    )


@pytest.mark.parametrize(
    "vp_tag,w,h",
    [("mobile_390x844", 390, 844), ("tablet_768x1024", 768, 1024), ("desktop_1280x800", 1280, 800)],
)
@pytest.mark.parametrize("call_mode", ["non_call", "in_call_subtitle"])
def test_960_phys_thermal_05_compact_voice_and_enlarged_subject(browser, server, shots_dir, vp_tag, w, h, call_mode):
    """核心场景 phys-g3-thermal-05：多视口 & 通话含字幕/非通话双态主体占比、字图尺寸与完整交互守卫。"""
    page = open_page(browser, server, w, h, f"g960-{vp_tag}-{call_mode}")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_local_supai_probes(page)
        if call_mode == "in_call_subtitle":
            _install_vcall_probe(page)
        goto_ready(page, server["base_url"])
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")

        fr = _navigate_lesson(page, pid, "island", "phys-g3-thermal-05", "science_lab")
        fr.locator('[data-testid="conv-heat-btn"]').click()
        fr.locator('[data-testid="conv-ice-btn"]').click()
        page.wait_for_timeout(150)

        if call_mode == "in_call_subtitle":
            # 安全验证：先注入带 XSS 载荷的 Agent say，验证严格纯文本渲染（0 img 节点、无脚本执行）
            xss_payload = '<img src=x onerror="window.__xss960=1">热空气受热变轻'
            page.evaluate("(txt) => window.__emit960AgentSay(txt, 9)", xss_payload)
            page.wait_for_function(
                "() => document.getElementById('subtitle-text').textContent.includes('<img')",
                timeout=4000,
            )
            assert page.locator("#subtitle-text img").count() == 0, "Agent say 字幕严禁 HTML/XSS 注入"
            assert page.evaluate("() => window.__xss960 === undefined")

            # 再切换为正常 Agent say 字幕校验紧凑布局
            page.evaluate("(txt) => window.__emit960AgentSay(txt, 10)", SAMPLE_AGENT_SAY)
            page.wait_for_function(
                "() => document.getElementById('subtitle-text').textContent.includes('热空气受热变轻往上飘')",
                timeout=4000,
            )
            assert page.locator("#subtitle-rail").get_attribute("data-agent-say-only") == "true"

        assert_layout(page, w, h, f"g960-{vp_tag}-{call_mode}")
        metrics = collect_subject_layout_metrics(page, fr)
        violations = check_subject_layout_contract(metrics, is_phys_lab=True)
        assert violations == [], f"[{vp_tag}/{call_mode}] 违反 #960 紧凑布局与主体放大契约: {violations} | metrics={metrics}"

        # 验证核心交互完好：可点击正确结论选项，且点击右下角语音/打字球可正常弹出 #talk-layer 并关闭
        page.click("#btn-bobo-talk")
        page.wait_for_selector('[data-testid="talk-layer"]:not([hidden])', timeout=5000)
        page.click('[data-testid="close-talk"]')
        page.wait_for_selector('[data-testid="talk-layer"]', state="hidden", timeout=5000)

        # 验证通话开关按钮可点击切换（不回归语音开关）
        if call_mode == "in_call_subtitle":
            page.click("#btn-call")
            page.wait_for_timeout(150)
            assert page.locator("#subtitle-rail").get_attribute("data-agent-say-only") == "false"
            page.click("#btn-call")
            page.wait_for_timeout(150)
            assert page.locator("#subtitle-rail").get_attribute("data-agent-say-only") == "true"

        shot(page, shots_dir, f"g960_{vp_tag}_{call_mode}_phys_thermal_05.png")
        assert console_errors == [], f"console error: {console_errors}"
        assert page_errors == [], f"pageerror: {page_errors}"
    finally:
        close_page(page)


@pytest.mark.parametrize("vp_tag,w,h", [("mobile_390x844", 390, 844), ("desktop_1280x800", 1280, 800)])
def test_960_multi_templates_compact_voice_zero_overflow(browser, server, shots_dir, vp_tag, w, h):
    """跨学科多模板（语文 idiom_vocab_arena / 数学 math_lab_g35 / 应用题 word_problem_atelier）占比与零溢出守卫。"""
    page = open_page(browser, server, w, h, f"g960-multi-{vp_tag}")
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    try:
        _stub_local_supai_probes(page)
        _install_vcall_probe(page)
        goto_ready(page, server["base_url"])
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")

        for slug, pack_id, lesson_id, tpl in [
            ("idiom_pinyin_01", "island", "iva-g2-pinyin-01", "idiom_vocab_arena"),
            ("math_frac_01", "island", "mlg-g3-frac-01", "math_lab_g35"),
            ("wpa_queue_01", "island", "wpa-k56-queue-01", "word_problem_atelier"),
        ]:
            fr = _navigate_lesson(page, pid, pack_id, lesson_id, tpl)
            page.evaluate("(txt) => window.__emit960AgentSay(txt, 12)", "仔细看上面的题目和图，有疑问随时问波波哦！")
            page.wait_for_timeout(150)
            assert_layout(page, w, h, f"g960-{slug}-{vp_tag}")
            metrics = collect_subject_layout_metrics(page, fr)
            violations = check_subject_layout_contract(metrics, is_phys_lab=False)
            assert violations == [], f"[{slug}/{vp_tag}] 违反 #960 布局契约: {violations} | metrics={metrics}"
            shot(page, shots_dir, f"g960_{vp_tag}_{slug}.png")

        assert console_errors == [], f"console error: {console_errors}"
        assert page_errors == [], f"pageerror: {page_errors}"
    finally:
        close_page(page)


def test_960_reverse_mutation_kills_inflated_voice_rail_and_bar(browser, server):
    """先红后绿反向变异验证：故意恢复旧 81/19 大底栏或让 .lab-bar 膨胀换行，契约校验必定捕获并判红。"""
    page = open_page(browser, server, 390, 844, "g960-mutation")
    try:
        goto_ready(page, server["base_url"])
        pid = page.evaluate("() => window.__kidsIsland.getState().profileId")
        fr = _navigate_lesson(page, pid, "island", "phys-g3-thermal-05", "science_lab")

        # 基线干净态通过
        clean_metrics = collect_subject_layout_metrics(page, fr)
        assert check_subject_layout_contract(clean_metrics, is_phys_lab=True) == []

        # 变异 A：恢复旧版 .app grid-template-rows: minmax(0, 81fr) minmax(84px, 19fr)
        page.evaluate(
            """() => {
                document.getElementById('app').style.gridTemplateRows = 'minmax(0, 81fr) minmax(84px, 19fr)';
            }"""
        )
        page.wait_for_timeout(120)
        mut_a = collect_subject_layout_metrics(page, fr)
        v_a = check_subject_layout_contract(mut_a, is_phys_lab=True)
        assert any("subtitle_rail_ratio_too_large" in v for v in v_a), f"变异 A 未拦截旧 19% 大底栏: {v_a} | {mut_a}"
        assert any("main_stage_ratio_too_small" in v for v in v_a), f"变异 A 未拦截主舞台被压缩: {v_a} | {mut_a}"

        # 还原变异 A
        page.evaluate("() => { document.getElementById('app').style.gridTemplateRows = ''; }")
        page.wait_for_timeout(120)
        assert check_subject_layout_contract(collect_subject_layout_metrics(page, fr), is_phys_lab=True) == []

        # 变异 B：故意把模板内 .lab-bar 撑高到 92px（还原手机换行占两行）
        fr.evaluate("() => { const b = document.querySelector('.lab-bar'); if (b) b.style.minHeight = '92px'; }")
        page.wait_for_timeout(120)
        mut_b = collect_subject_layout_metrics(page, fr)
        v_b = check_subject_layout_contract(mut_b, is_phys_lab=True)
        assert any("inner_voice_bar_too_tall" in v for v in v_b), f"变异 B 未拦截膨胀的模板底栏: {v_b} | {mut_b}"
    finally:
        close_page(page)
