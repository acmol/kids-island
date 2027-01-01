"""目标 #979 / #980 双视口悬浮控件碰撞、语音双键状态机与核心导航自动防复发护栏 E2E（二期）。

针对 #912 -> #922 -> #924 -> #977 反复暴露的 4 类结构性盲区，以及 #979 独立验收指出的 3 项盲区（#980），
建立高确定性双视口运行时不变量门禁：
1. 双视口（桌面 1280×800 & 手机 390×844）全仓全部 14 个调用 mountCue 的课程模板（共 15 个场景，
   含 science_lab 非 phys 刷牙课与 phys 物理课）在关麦最坏态下，且附带“新增调用 mountCue 模板未被矩阵覆盖即打红”守卫：
   - 每个场景必须真实渲染出可见的 .voice-cue 胶囊（floaterCount >= 1，禁止停在未挂载胶囊阶段空扫放行）；
   - 悬浮/角落胶囊（.voice-cue）与所有可见交互按钮 boundingBox 零实质重叠（重叠面积 <= MAX_OVERLAP_AREA_PX2 = 1px²，
     容忍亚像素抗锯齿贴边 1px² 边界误差）；
   - 壳页与课程 iframe 无实质横向溢出（docOverflowX <= MAX_OVERFLOW_X_PX = 2px，按钮左右越界 <= BUTTON_CLIP_TOLERANCE_PX = 2px，
     容忍不同 DPI/字体亚像素渲染与滚动条四舍五入误差）；
   - 壳页顶栏 #btn-home / #btn-call / #btn-lessons / #btn-parent 与 #btn-bobo-talk 热区
     >= MIN_HOTZONE_PX = 43.5px（对应 44×44px Apple HIG / WCAG 触控底线，预留 0.5px 亚像素缩放取整容差）且互不重叠；
   - 家长看板打开时 #toast 与模拟高 z-index 平台 SDK 红色浮层对保存状态区零遮挡（boundingBox + elementFromPoint）；
2. 语音通话关麦/重开状态机、本地存储双键一致性（call-enabled / vcall-disabled）与关麦字幕语义不变量：
   - 默认关麦态双键一致（0/1）、字幕胶囊明确展示「自动语音播报」、严禁「正在叫醒小助手 / 小助手准备好了 / 正在准备语音」
     误导文案、零站点助手消息外发（SDK pushState 与真实 fetch /_supai/agent/* 均为 0）；
   - 单击 #btn-call 一次建连（startVoiceCalls===1，双键同步 1/0）-> 挂断回归关麦零外发 -> 再单击一次重连；
   - 双键历史漂移自愈（call-enabled=1 与 vcall-disabled=1 冲突时默认安全关麦，toggle 立即修复双键一致）；
   - 安全验证：字幕 XSS 载荷严格纯文本渲染（0 img/script 注入）。
3. 核心导航契约守卫：进入多类代表课程后，顶栏存在清晰可见的 #btn-home 与 ← 首页徽标（热区 >=44×44px），
   点击直达首页每日三关（[data-testid="dq-track"]）。
4. 真实浏览器在线反向变异击杀（先红后绿）：
   - 变异 A：390×844 w01-science-lab 制造胶囊与「刷右下牙」按钮重叠 -> 碰撞扫描器必红；
   - 变异 B：关麦态向 #assistant-status-label 注入「正在叫醒小助手…」-> 字幕语义守卫必红；
   - 变异 C：制造 call-enabled=1 与 vcall-disabled=1 双键不一致 -> 双键一致性守卫必红；
   - 变异 D：强行抬高 SDK 浮层 z-index 盖住家长保存状态 -> 遮挡与 elementFromPoint 守卫必红；
   - 变异 E：将 #btn-home 热区缩至 24×24px -> 导航热区守卫必红；
   - 变异 F（#980）：矩阵漏配任意 mountCue 模板或仓库新增未覆盖 mountCue 模板 -> 覆盖守卫必红。
"""
from __future__ import annotations

import os
import re
import textwrap
import time
from pathlib import Path

import pytest

from conftest import api_fetch, assert_layout, get_state, shot
from tools.check_experience_quality_v2_guardrails import discover_mount_cue_templates

REPO_ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    bool(os.environ.get("KIDS_E2E_BASE_URL")),
    reason="目标 #979 / #980 本地真实 uvicorn + Playwright 双视口与状态机防复发护栏",
)

VIEWPORTS = [
    ("desktop", {"width": 1280, "height": 800}),
    ("mobile", {"width": 390, "height": 844}),
]

# 几何判定容差口径常量（#980 显式固化，与 docs/postmortems/experience-quality-guardrails.md §5.3/§5.5 严格一致）
# - MAX_OVERFLOW_X_PX = 2：横向溢出容差（px），兼容跨平台字体/DPI 亚像素渲染与滚动条取整 ±2px 误差；
# - BUTTON_CLIP_TOLERANCE_PX = 2：交互按钮左右视口裁切容差（px），同上 ±2px 亚像素边界误差；
# - MAX_OVERLAP_AREA_PX2 = 1：悬浮胶囊与交互按钮重叠面积容差（px²），容忍亚像素抗锯齿 1px² 边线贴合；
# - MIN_HOTZONE_PX = 43.5：核心触控热区下限（px），对应 44×44px 触控规范并预留 0.5px 亚像素缩放取整容差。
MAX_OVERFLOW_X_PX = 2
BUTTON_CLIP_TOLERANCE_PX = 2
MAX_OVERLAP_AREA_PX2 = 1
MIN_HOTZONE_PX = 43.5

# 覆盖全仓全部 17 个调用 mountCue 的课程模板（含 science_lab 非 phys 刷牙课与 phys 物理课，共 18 个双视口场景）
COLLISION_MATRIX_LESSONS = [
    ("ai_detective", "island", "ai-det-honey-pie", "ai_detective"),
    ("ai_brain_teaser", "island", "bt-k45-animals", "ai_brain_teaser"),
    ("ai_magic_studio", "island", "ms-space-beast", "ai_magic_studio"),
    ("ai_roleplay_world", "island", "rp-london-bakery", "ai_roleplay_world"),
    ("science_lab_brush", "age-4-5", "w01-science-lab", "science_lab"),
    ("science_lab_phys", "island", "phys-g3-thermal-05", "science_lab"),
    ("ai_theater", "age-4-5", "w03-story-ai", "ai_theater"),
    ("count_bond", "age-4-5", "w01-math-count", "count_bond"),
    ("english_phonics_lab", "english", "en-k56-raz-ac", "english_phonics_lab"),
    ("flash_card", "age-4-5", "w01-literacy-flash", "flash_card"),
    ("idiom_vocab_arena", "island", "iva-g2-pinyin-01", "idiom_vocab_arena"),
    ("life_math_studio", "island", "lm-shapes3d-01", "life_math_studio"),
    ("math_lab_g35", "island", "mlg-g3-frac-01", "math_lab_g35"),
    ("pattern_strip", "age-4-5", "w04-math-pattern", "pattern_strip"),
    ("pinyin_magic", "pinyin", "pinyin-s2-yw-bdpq", "pinyin_magic"),
    ("poetry_garden", "island", "pg-g1-poem-01", "poetry_garden"),
    ("reading_detective", "island", "rd-g3-predict-01", "reading_detective"),
    ("sentence_builder", "island", "sb-g1-train-01", "sentence_builder"),
    ("word_problem_atelier", "island", "wpa-k56-queue-01", "word_problem_atelier"),
]


def assert_collision_matrix_covers_all_mount_cue_templates(
    root: Path = REPO_ROOT,
    matrix_lessons: list[tuple[str, str, str, str]] = COLLISION_MATRIX_LESSONS,
) -> list[str]:
    """守卫断言（#980）：仓库中任意调用 mountCue( 的模板若未被 COLLISION_MATRIX_LESSONS 覆盖即自动打红。"""
    actual_templates = set(discover_mount_cue_templates(root))
    covered_templates = {tpl for _, _, _, tpl in matrix_lessons}
    missing = sorted(actual_templates - covered_templates)
    assert not missing, (
        f"COLLISION_MATRIX_LESSONS 遗漏调用 mountCue 的模板：{missing} "
        f"(仓库实际 {len(actual_templates)} 个，矩阵覆盖 {len(covered_templates)} 个)"
    )
    return sorted(actual_templates)

HOME_NAV_REPRESENTATIVE_LESSONS = [
    ("age-4-5", "w01-science-lab", "science_lab"),
    ("age-4-5", "w01-coding-maze", "block_maze"),
    ("age-4-5", "w01-math-count", "count_bond"),
]

FORBIDDEN_VOICE_OFF_SUBTITLE_TOKENS = (
    "正在叫醒小助手",
    "小助手准备好了",
    "正在准备语音",
)


def _wait_eval(page, expr: str, timeout_ms: int = 8000):
    deadline = time.time() + timeout_ms / 1000.0
    last = None
    while time.time() < deadline:
        try:
            last = page.evaluate(expr)
            if last:
                return last
        except Exception as e:
            last = e
        page.wait_for_timeout(80)
    raise AssertionError(f"wait_eval 超时({timeout_ms}ms): {expr[:120]} last={last}")


def _stub_no_sdk_routes(page) -> None:
    page.route(
        "**/_supai/voice-call/info*",
        lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":false}'),
    )
    page.route(
        "**/_supai/sdk.js*",
        lambda r: r.fulfill(status=200, content_type="application/javascript", body=""),
    )


def _install_sdk_probe_979(page, *, init_off: bool = True, async_connect_ms: int = 100):
    init_off_js = "true" if init_off else "false"
    page.add_init_script(
        textwrap.dedent(
            f"""
            (() => {{
              if (window.parent !== window) return;
              if ({init_off_js}) {{
                window.localStorage.setItem("kids-island:call-enabled", "0");
                window.localStorage.setItem("kids-island:vcall-disabled", "1");
              }}
              window.__kidsEnableSupaiSdk = true;
              window.__p979 = {{
                startVoiceCalls: 0,
                stopVoiceCalls: 0,
                pushes: [],
                voiceActive: false,
                opts: null,
                emitTranscript(tr) {{
                  if (this.opts && typeof this.opts.onTranscript === "function") {{
                    this.opts.onTranscript(tr);
                  }}
                }},
              }};
              window.SupaiSiteSDK = {{
                create(opts) {{
                  window.__p979.opts = opts;
                  return {{
                    clientId: "cli-979-guard",
                    isVoiceActive: () => !!window.__p979.voiceActive,
                    async init() {{
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: {init_off_js} }});
                      }}
                      return {{
                        permissions: ["microphone", "voice:call", "site_agent:task", "site_agent:control"],
                        task_no: 2100,
                        reused: true,
                        needs_consent: false,
                      }};
                    }},
                    async startVoice() {{
                      window.__p979.startVoiceCalls += 1;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "connecting", active: false, muted: false, explicitOff: false }});
                      }}
                      await new Promise((r) => setTimeout(r, {async_connect_ms}));
                      window.__p979.voiceActive = true;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "listening", active: true, muted: false, explicitOff: false }});
                      }}
                      return {{ ok: true, state: "listening", active: true }};
                    }},
                    stopVoice() {{
                      window.__p979.stopVoiceCalls += 1;
                      window.__p979.voiceActive = false;
                      if (opts.onVoiceState) {{
                        opts.onVoiceState({{ state: "off", active: false, muted: false, explicitOff: true }});
                      }}
                    }},
                    async pushState(po) {{
                      window.__p979.pushes.push(po || {{}});
                      return {{ ok: true }};
                    }},
                    destroy() {{}},
                  }};
                }},
              }};
            }})();
            """
        )
    )


def _navigate_to_lesson(page, pid: str, pack_id: str, lesson_id: str, expected_tpl: str):
    prev_tok = page.evaluate("() => document.getElementById('stage-view')?.dataset?.stageToken || ''")
    nav = page.evaluate("([pk, lid]) => window.__kidsIsland.navigateLocal({ pack_id: pk, lesson_id: lid })", [pack_id, lesson_id])
    assert nav["status"] == 200, f"navigate failed for {pack_id}/{lesson_id}: {nav}"
    page.wait_for_function(
        """([tok, tpl]) => {
            const sv = document.getElementById('stage-view');
            const f = sv && sv.querySelector('iframe[data-testid="stage-iframe"]');
            return sv && sv.dataset.stageToken !== tok && f && f.dataset.template === tpl;
        }""",
        arg=[prev_tok, expected_tpl],
        timeout=12000,
    )
    iframe_el = page.query_selector('iframe[data-testid="stage-iframe"]')
    fr = iframe_el.content_frame()
    for _ in range(50):
        if fr and fr.evaluate("() => document.readyState === 'complete' && document.querySelectorAll('button').length > 0"):
            break
        page.wait_for_timeout(80)
    page.wait_for_timeout(300)
    return fr


def _prepare_lesson_for_voice_cue(page, fr, tpl: str) -> None:
    """将多阶段课程推进到真实挂载 .voice-cue 的交互阶段，避免停在学习引导页导致 floaterCount==0 空扫（#980）。"""
    if tpl == "pinyin_magic":
        btn = fr.locator('[data-testid="btn-start-confusable-quiz"]')
        if btn.count() > 0:
            btn.click()
            fr.wait_for_selector(".voice-cue", timeout=5000)
            page.wait_for_timeout(150)
    elif tpl == "flash_card":
        for _ in range(10):
            if fr.locator(".voice-cue").count() > 0:
                break
            nxt = fr.locator('[data-testid="next-card"]')
            if nxt.count() > 0:
                nxt.click()
                page.wait_for_timeout(80)
            else:
                break
        fr.wait_for_selector(".voice-cue", timeout=5000)
        page.wait_for_timeout(150)


def audit_floating_collision_and_overflow(page, frame, *, require_floater: bool = True) -> dict:
    """扫描壳页与课程 iframe：悬浮控件碰撞（boundingBox）、水平溢出、顶栏核心按钮热区与互不重叠。

    判定容差统一采用模块顶部常量：
    - 横向溢出 <= MAX_OVERFLOW_X_PX (2px)
    - 按钮裁切 <= BUTTON_CLIP_TOLERANCE_PX (2px)
    - 重叠面积 <= MAX_OVERLAP_AREA_PX2 (1px²)
    - 顶栏/语音球热区 >= MIN_HOTZONE_PX (43.5px)
    """
    shell = page.evaluate(
        """(minHotzonePx) => {
            const vw = window.innerWidth;
            const ovfX = Math.max(
                document.documentElement.scrollWidth - vw,
                document.body ? (document.body.scrollWidth - vw) : 0
            );
            const rectOf = (sel) => {
                const el = document.querySelector(sel);
                if (!el || el.hidden) return null;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return null;
                const r = el.getBoundingClientRect();
                return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height };
            };
            const hotzones = {};
            const smallHotzones = [];
            for (const sel of ['#btn-home', '#btn-call', '#btn-lessons', '#btn-parent', '#btn-bobo-talk']) {
                const box = rectOf(sel);
                hotzones[sel] = box ? { w: Math.round(box.w), h: Math.round(box.h) } : null;
                if (!box || box.w < minHotzonePx || box.h < minHotzonePx) {
                    smallHotzones.push({ sel, box });
                }
            }
            const home = rectOf('#btn-home');
            const actions = rectOf('.corner-actions');
            let topbarOverlap = 0;
            if (home && actions) {
                const ix = Math.max(0, Math.min(home.r, actions.r) - Math.max(home.l, actions.l));
                const iy = Math.max(0, Math.min(home.b, actions.b) - Math.max(home.t, actions.t));
                topbarOverlap = Math.round(ix * iy);
            }
            const chip = document.querySelector('[data-testid="brand-home-chip"]');
            const chipVisible = !!(chip && !chip.hidden && getComputedStyle(chip).display !== 'none');
            return {
                vw,
                ovfX: Math.round(ovfX),
                hotzones,
                smallHotzones,
                topbarOverlap,
                homeChipVisible: chipVisible,
            };
        }""",
        MIN_HOTZONE_PX,
    )

    inner = frame.evaluate(
        """([clipTolPx, maxOverlapPx2]) => {
            const vw = window.innerWidth;
            const ovfX = Math.max(
                document.documentElement.scrollWidth - vw,
                document.body ? (document.body.scrollWidth - vw) : 0
            );
            const floaters = Array.from(document.querySelectorAll('.voice-cue, [data-testid$="-voice-cue"]')).filter((el) => {
                if (el.hidden) return false;
                const cs = getComputedStyle(el);
                const r = el.getBoundingClientRect();
                return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width >= 4 && r.height >= 4;
            });
            const overlaps = [];
            const clipped = [];
            for (const el of document.querySelectorAll('button:not(:disabled)')) {
                if (el.hidden) continue;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.1) continue;
                const r = el.getBoundingClientRect();
                if (r.width < 4 || r.height < 4) continue;
                if (r.left < -clipTolPx || r.right > vw + clipTolPx) {
                    clipped.push({
                        text: (el.innerText || el.dataset.testid || '').trim().slice(0, 20),
                        left: Math.round(r.left),
                        right: Math.round(r.right),
                        vw,
                    });
                }
                for (const fl of floaters) {
                    if (el === fl || fl.contains(el) || el.contains(fl)) continue;
                    const fr = fl.getBoundingClientRect();
                    const ix = Math.max(0, Math.min(r.right, fr.right) - Math.max(r.left, fr.left));
                    const iy = Math.max(0, Math.min(r.bottom, fr.bottom) - Math.max(r.top, fr.top));
                    if (ix * iy > maxOverlapPx2) {
                        overlaps.push({
                            floater: (fl.innerText || fl.dataset.testid || '').trim().slice(0, 20),
                            target: (el.innerText || el.dataset.testid || '').trim().slice(0, 20),
                            area: Math.round(ix * iy),
                            ix: Math.round(ix),
                            iy: Math.round(iy),
                        });
                    }
                }
            }
            return {
                vw,
                ovfX: Math.round(ovfX),
                floaterCount: floaters.length,
                overlaps,
                clipped,
            };
        }""",
        [BUTTON_CLIP_TOLERANCE_PX, MAX_OVERLAP_AREA_PX2],
    )

    violations: list[str] = []
    if shell["ovfX"] > MAX_OVERFLOW_X_PX:
        violations.append(f"shell_overflow_x:{shell['ovfX']}")
    if inner["ovfX"] > MAX_OVERFLOW_X_PX:
        violations.append(f"inner_overflow_x:{inner['ovfX']}")
    if shell["smallHotzones"]:
        violations.append(f"small_hotzones:{shell['smallHotzones']}")
    if shell["topbarOverlap"] > 0:
        violations.append(f"topbar_home_actions_overlap:{shell['topbarOverlap']}")
    if not shell["homeChipVisible"]:
        violations.append("missing_home_chip_in_lesson")
    if require_floater and inner["floaterCount"] < 1:
        violations.append("missing_visible_voice_cue_floater")
    if inner["overlaps"]:
        violations.append(f"floater_button_overlaps:{inner['overlaps']}")
    if inner["clipped"]:
        violations.append(f"clipped_buttons:{inner['clipped']}")
    return {"shell": shell, "inner": inner, "violations": violations}


def check_dual_key_consistency(page, *, expected_enabled: bool | None = None) -> list[str]:
    """校验 localStorage 中 kids-island:call-enabled 与 kids-island:vcall-disabled 严格互补一致。"""
    snap = page.evaluate(
        """() => ({
            callEnabled: localStorage.getItem('kids-island:call-enabled'),
            vcallDisabled: localStorage.getItem('kids-island:vcall-disabled'),
        })"""
    )
    ce = snap["callEnabled"]
    vd = snap["vcallDisabled"]
    violations: list[str] = []
    if (ce == "1" and vd != "0") or (ce == "0" and vd != "1"):
        violations.append(f"dual_key_desync:call-enabled={ce!r},vcall-disabled={vd!r}")
    if expected_enabled is True and not (ce == "1" and vd == "0"):
        violations.append(f"expected_enabled_keys_1_0:got=({ce!r},{vd!r})")
    if expected_enabled is False and not (ce == "0" and vd == "1"):
        violations.append(f"expected_disabled_keys_0_1:got=({ce!r},{vd!r})")
    return violations


def check_voice_off_subtitle_semantics(page) -> list[str]:
    """校验关麦态底部字幕语义：明确展示「自动语音播报」，严禁站点助手唤醒误导文案。"""
    snap = page.evaluate(
        """() => ({
            pillLabel: (document.getElementById('assistant-status-label')?.textContent || '').trim(),
            audioStatus: (document.getElementById('audio-status')?.textContent || '').trim(),
            btnStatus: document.getElementById('btn-call')?.dataset.callStatus || '',
        })"""
    )
    violations: list[str] = []
    if snap["pillLabel"] != "自动语音播报":
        violations.append(f"unexpected_voice_off_pill_label:{snap['pillLabel']!r}")
    for bad in FORBIDDEN_VOICE_OFF_SUBTITLE_TOKENS:
        if bad in snap["pillLabel"]:
            violations.append(f"forbidden_token_in_pill:{bad}")
        if bad in snap["audioStatus"]:
            violations.append(f"forbidden_token_in_audio_status:{bad}")
    return violations


def audit_parent_save_status_occlusion(page) -> dict:
    """校验家长看板保存状态区对 #toast 与平台 SDK 浮层零遮挡且三点顶层命中。"""
    res = page.evaluate(
        """() => {
            const st = document.querySelector('[data-testid="parent-prefs-status"]');
            if (!st) return { missingStatus: true };
            st.scrollIntoView({ block: 'center' });
            const sr = st.getBoundingClientRect();
            const toast = document.getElementById('toast');
            const tr = toast && !toast.hidden ? toast.getBoundingClientRect() : null;
            const ix = tr ? Math.max(0, Math.min(sr.right, tr.right) - Math.max(sr.left, tr.left)) : 0;
            const iy = tr ? Math.max(0, Math.min(sr.bottom, tr.bottom) - Math.max(sr.top, tr.top)) : 0;
            const sdkToast = document.getElementById('supai-voice-error-toast');
            const layer = document.getElementById('parent-layer');
            const midY = Math.min(window.innerHeight - 2, Math.max(2, sr.top + sr.height / 2));
            const sampleXs = [
                Math.min(window.innerWidth - 2, Math.max(2, sr.left + 6)),
                Math.min(window.innerWidth - 2, Math.max(2, sr.left + sr.width / 2)),
                Math.min(window.innerWidth - 2, Math.max(2, sr.right - 6)),
            ];
            const hits = sampleXs.map((x) => {
                const el = document.elementFromPoint(x, midY);
                return {
                    x: Math.round(x),
                    tag: el ? el.tagName : null,
                    id: el ? el.id : null,
                    insideParent: !!(el && el.closest('#parent-layer')),
                    isSdkToast: !!(el && el.id === 'supai-voice-error-toast'),
                };
            });
            return {
                missingStatus: false,
                parentOpenClass: document.body.classList.contains('parent-open'),
                toastOverlapArea: Math.round(ix * iy),
                toastPointerEvents: toast ? getComputedStyle(toast).pointerEvents : '',
                sdkToastZ: sdkToast ? Number(getComputedStyle(sdkToast).zIndex) : 0,
                layerZ: layer ? Number(getComputedStyle(layer).zIndex) : 0,
                hits,
            };
        }"""
    )
    violations: list[str] = []
    if res.get("missingStatus"):
        violations.append("missing_parent_prefs_status")
    else:
        if not res["parentOpenClass"]:
            violations.append("missing_body_parent_open_class")
        if res["toastOverlapArea"] > 0:
            violations.append(f"toast_overlaps_save_status:{res['toastOverlapArea']}")
        if res["toastPointerEvents"] != "none":
            violations.append(f"toast_pointer_events_not_none:{res['toastPointerEvents']}")
        if res["sdkToastZ"] >= res["layerZ"]:
            violations.append(f"sdk_toast_z_not_below_layer:{res['sdkToastZ']}>={res['layerZ']}")
        for h in res["hits"]:
            if not h["insideParent"] or h["isSdkToast"]:
                violations.append(f"save_status_occluded_at_point:{h}")
    res["violations"] = violations
    return res


def _unlock_parent(page) -> None:
    page.click('[data-testid="open-parent"]')
    page.wait_for_selector('[data-testid="parent-lock-layer"]:not([hidden])', timeout=6000)
    _wait_eval(page, "!document.getElementById('parent-question').textContent.includes('正在出题')", 6000)
    q_text = page.locator("#parent-question").inner_text()
    nums = [int(x) for x in re.findall(r"\d+", q_text)]
    ans = nums[0] * nums[1] if ("×" in q_text or "*" in q_text) else (nums[0] + nums[1] if "+" in q_text else nums[0] - nums[1])
    page.fill("#parent-answer", str(ans))
    page.press("#parent-answer", "Enter")
    page.wait_for_selector('[data-testid="parent-tab-growth"]', timeout=8000)
    page.click('[data-testid="parent-tab-growth"]')
    page.wait_for_selector('[data-testid="parent-learning-prefs-card"]:visible', timeout=8000)


def test_goal979_mount_cue_template_coverage_guard_and_mutation(tmp_path: Path):
    """目标 #980 守卫：全仓全部 17 个 mountCue 模板必须 100% 纳入碰撞矩阵，漏配或新增未覆模板必红灯拦截。"""
    actual = assert_collision_matrix_covers_all_mount_cue_templates(REPO_ROOT, COLLISION_MATRIX_LESSONS)
    assert len(actual) == 18, f"预期仓库含 18 个 mountCue 模板，实际扫描到 {len(actual)} 个：{actual}"

    # 反向变异 1：从矩阵中移除任一模板（pinyin_magic），守卫必须立即报错并指出缺失模板名
    trimmed_matrix = [row for row in COLLISION_MATRIX_LESSONS if row[3] != "pinyin_magic"]
    with pytest.raises(AssertionError, match="pinyin_magic"):
        assert_collision_matrix_covers_all_mount_cue_templates(REPO_ROOT, trimmed_matrix)

    # 反向变异 2：模拟仓库新增调用 mountCue 的模板但未加入矩阵，守卫必须报错阻断
    fake_src_dir = tmp_path / "templates_src"
    fake_src_dir.mkdir(parents=True)
    for tpl in actual:
        (fake_src_dir / f"{tpl}.src.html").write_text("Kit.VoiceCall.mountCue({});", encoding="utf-8")
    (fake_src_dir / "unregistered_voice_tpl.src.html").write_text(
        "<script>Kit.VoiceCall.mountCue({ label: '开口说' });</script>",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="unregistered_voice_tpl"):
        assert_collision_matrix_covers_all_mount_cue_templates(tmp_path, COLLISION_MATRIX_LESSONS)


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal979_dual_viewport_floating_collision_hotzone_and_overflow_matrix(
    server, browser, shots_dir, vp_tag, viewport
):
    """双视口巡检全仓全部 14 个 mountCue 模板（15 场景）与家长看板：真实渲染胶囊零重叠、热区 >=43.5px、横向溢出 <=2px。"""
    assert_collision_matrix_covers_all_mount_cue_templates()
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_979_matrix_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    _stub_no_sdk_routes(page)
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    page.add_init_script(
        "(() => { if (window.parent !== window) return; localStorage.setItem('kids-island:call-enabled','0'); localStorage.setItem('kids-island:vcall-disabled','1'); })();"
    )

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        pid = get_state(page)["profileId"]

        matrix_failures = []
        for label, pack_id, lesson_id, tpl in COLLISION_MATRIX_LESSONS:
            fr = _navigate_to_lesson(page, pid, pack_id, lesson_id, tpl)
            _prepare_lesson_for_voice_cue(page, fr, tpl)
            audit = audit_floating_collision_and_overflow(page, fr, require_floater=True)
            if audit["violations"]:
                matrix_failures.append((label, lesson_id, audit["violations"]))
            if label == "science_lab_brush":
                shot(page, shots_dir, f"979-{vp_tag}-01-science-lab-zero-collision.png")
            elif label == "pinyin_magic":
                shot(page, shots_dir, f"980-{vp_tag}-05-pinyin-magic-voice-cue-zero-collision.png")
            elif label == "flash_card":
                shot(page, shots_dir, f"980-{vp_tag}-06-flash-card-quiz-voice-cue-zero-collision.png")

        assert matrix_failures == [], f"[{vp_tag}] 双视口悬浮碰撞/热区/溢出矩阵失败: {matrix_failures}"

        # 家长看板保存状态避让（含 #toast 与模拟平台 SDK 高 z-index 红浮层）
        _unlock_parent(page)
        page.evaluate(
            """() => {
              const sdkToast = document.createElement('div');
              sdkToast.id = 'supai-voice-error-toast';
              sdkToast.className = 'supai-voice-toast';
              sdkToast.textContent = '未检测到可用麦克风，点击重试';
              Object.assign(sdkToast.style, {
                position: 'fixed', right: '16px', bottom: '16px', zIndex: '99999',
                padding: '10px 14px', borderRadius: '12px', background: '#d93025', color: '#fff', fontSize: '13px'
              });
              document.body.appendChild(sdkToast);
            }"""
        )
        page.click('[data-testid="parent-prefs-save"]')
        _wait_eval(page, "document.querySelector('[data-testid=\"parent-prefs-status\"]')?.textContent?.includes('已保存')", 6000)
        parent_audit = audit_parent_save_status_occlusion(page)
        assert parent_audit["violations"] == [], f"[{vp_tag}] 家长看板保存状态被遮挡: {parent_audit}"
        shot(page, shots_dir, f"979-{vp_tag}-02-parent-save-zero-occlusion.png")

        page.click('[data-testid="close-parent"]')
        page.wait_for_selector('[data-testid="parent-layer"]', state="hidden", timeout=4000)
        assert_layout(page, viewport["width"], viewport["height"], f"979-matrix-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal979_voice_state_machine_dual_key_and_subtitle_invariants(
    server, browser, shots_dir, vp_tag, viewport
):
    """双视口语音关麦/重开状态机不变量、双键一致性、关麦零助手外发与字幕 XSS 安全防线。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_979_fsm_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    agent_network_posts: list[str] = []

    page.route("**/_supai/voice-call/info*", lambda r: r.fulfill(status=200, content_type="application/json", body='{"enabled":true}'))
    for pat in ("**/_supai/agent/state*", "**/_supai/agent/message*", "**/_supai/agent/events*", "**/_supai/agent/notify*"):
        page.route(pat, lambda r: (agent_network_posts.append(f"{r.request.method} {r.request.url}"), r.fulfill(status=200, content_type="application/json", body='{"ok":true}')))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))
    _install_sdk_probe_979(page, init_off=True, async_connect_ms=90)

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true' && window.__kidsIsland.getState().supaiSdk.status === 'connected'", 10000)

        # 1) 初始关麦态不变量：双键 (0,1) + 字幕语义洁净 + 零站点助手外发（含原始 fetch 拦截安全检验）
        assert check_dual_key_consistency(page, expected_enabled=False) == []
        assert check_voice_off_subtitle_semantics(page) == []
        page.evaluate(
            """async () => {
              await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: "muted_init_must_block" });
              await fetch("/_supai/agent/state", { method: "POST", body: JSON.stringify({ state: "probe" }) });
              await fetch("/_supai/agent/message", { method: "POST", body: JSON.stringify({ text: "probe" }) });
            }"""
        )
        page.wait_for_timeout(150)
        assert page.evaluate("() => window.__p979.pushes.length") == 0
        assert agent_network_posts == [], f"关麦态网络层出现站点助手请求泄露: {agent_network_posts}"
        shot(page, shots_dir, f"979-{vp_tag}-03-voice-off-clean-subtitle.png")

        # 2) 单击一次 #btn-call -> 一次建连 connected（绝不停在 standby）+ 双键立即翻转为 (1,0)
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)
        assert check_dual_key_consistency(page, expected_enabled=True) == []
        assert page.evaluate("() => window.__p979.startVoiceCalls") == 1
        assert page.locator("#assistant-status-label").inner_text().strip() == "小助手在线"

        # 安全验证：通话中 Agent say 注入 XSS 载荷必须严格按纯文本渲染（0 img/script 节点）
        xss_text = '<img src=x onerror="window.__xss979=1">欢迎来到启蒙岛'
        page.evaluate("(txt) => window.__p979.emitTranscript({ role: 'assistant', text: '[say] ' + txt, final: true, epoch: 7 })", xss_text)
        _wait_eval(page, "document.getElementById('subtitle-text').textContent.includes('<img')", 4000)
        assert page.locator("#subtitle-text img, #subtitle-text script").count() == 0
        assert page.evaluate("() => window.__xss979 === undefined")

        # 3) 挂断 -> 立刻回归关麦态 (0,1)、恢复「自动语音播报」、零外发
        page.evaluate("() => { window.__p979.pushes.length = 0; }")
        agent_network_posts.clear()
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'disabled'", 5000)
        assert check_dual_key_consistency(page, expected_enabled=False) == []
        assert check_voice_off_subtitle_semantics(page) == []
        page.evaluate("async () => { await window.__kidsIsland.supaiSdk.pushState({ notifyAgent: true, summary: 'after_hangup' }); }")
        assert page.evaluate("() => window.__p979.pushes.length") == 0 and agent_network_posts == []

        # 4) 挂断后再次单击一次 #btn-call -> 一次重连成功（幂等二次循环）
        page.click("#btn-call")
        _wait_eval(page, "document.getElementById('btn-call')?.dataset.callStatus === 'connected'", 5000)
        assert check_dual_key_consistency(page, expected_enabled=True) == []
        assert page.evaluate("() => window.__p979.startVoiceCalls") == 2

        # 5) 双键历史漂移自愈不变量（模拟旧版本遗留 call-enabled='1' 与 vcall-disabled='1' 冲突）
        heal = page.evaluate(
            """async () => {
              const { VoiceCallClient } = await import('/js/voice-call-client.js');
              localStorage.setItem('kids-island:call-enabled', '1');
              localStorage.setItem('kids-island:vcall-disabled', '1');
              const vc = new VoiceCallClient({ clientId: 'test-979-heal' });
              const safeInitialEnabled = vc.enabled;
              vc.disconnect('disabled', 'heal_check');
              const res = await vc.toggle();
              return {
                safeInitialEnabled,
                status: res.status,
                enabled: res.enabled,
                ce: localStorage.getItem('kids-island:call-enabled'),
                vd: localStorage.getItem('kids-island:vcall-disabled'),
              };
            }"""
        )
        assert heal["safeInitialEnabled"] is False, f"双键冲突时未安全默认关麦: {heal}"
        assert heal["status"] == "connected" and heal["enabled"] is True, heal
        assert heal["ce"] == "1" and heal["vd"] == "0", f"toggle 后双键未自愈同步: {heal}"

        assert_layout(page, viewport["width"], viewport["height"], f"979-fsm-{vp_tag}")
        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


@pytest.mark.parametrize("vp_tag,viewport", VIEWPORTS)
def test_goal979_core_home_navigation_contract_across_lessons(
    server, browser, shots_dir, vp_tag, viewport
):
    """核心导航契约守卫：双视口进入 3 类代表课程后顶栏回首页入口清晰可用（>=44px），点击直达每日三关。"""
    ctx = browser.new_context(viewport=viewport, extra_http_headers={"X-Supai-User": f"e2e_979_nav_{vp_tag}"})
    page = ctx.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    _stub_no_sdk_routes(page)
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        pid = get_state(page)["profileId"]

        for idx, (pack_id, lesson_id, tpl) in enumerate(HOME_NAV_REPRESENTATIVE_LESSONS, start=1):
            _navigate_to_lesson(page, pid, pack_id, lesson_id, tpl)
            home_btn = page.locator('[data-testid="btn-home"]')
            home_chip = page.locator('[data-testid="brand-home-chip"]')
            assert home_btn.is_visible(), f"[{vp_tag}/{lesson_id}] #btn-home 不可见"
            assert home_chip.is_visible(), f"[{vp_tag}/{lesson_id}] ← 首页徽标不可见"
            box = home_btn.bounding_box()
            assert box and box["width"] >= 44 and box["height"] >= 44, f"[{vp_tag}/{lesson_id}] 热区不足 44px: {box}"

            home_btn.click()
            _wait_eval(page, "document.getElementById('stage-view')?.dataset.stageKind === 'companion'", 5000)
            assert home_chip.is_hidden()
            assert page.locator('[data-testid="companion-stage"]').is_visible()
            assert page.locator('[data-testid="dq-track"]').is_visible()
            if idx == 1:
                shot(page, shots_dir, f"979-{vp_tag}-04-home-navigation-daily-quest.png")

        assert console_errors == [] and page_errors == [], (console_errors, page_errors)
    finally:
        ctx.close()


def test_goal979_live_browser_mutation_killing(server, browser):
    """5 组真实浏览器先红后绿反向变异验证：人为制造五类回归缺陷，新护栏检查器必须全部红灯拦截。"""
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, extra_http_headers={"X-Supai-User": "e2e_979_mutation"})
    page = ctx.new_page()
    _stub_no_sdk_routes(page)
    page.add_init_script(
        "(() => { if (window.parent !== window) return; localStorage.setItem('kids-island:call-enabled','0'); localStorage.setItem('kids-island:vcall-disabled','1'); })();"
    )
    try:
        page.goto(server["base_url"] + "/", wait_until="domcontentloaded")
        _wait_eval(page, "document.body.dataset.ready === 'true'", 10000)
        pid = get_state(page)["profileId"]

        # 进入 w01-science-lab 确认干净态通过
        fr = _navigate_to_lesson(page, pid, "age-4-5", "w01-science-lab", "science_lab")
        clean_audit = audit_floating_collision_and_overflow(page, fr)
        assert clean_audit["violations"] == [], f"基线干净态未通过: {clean_audit}"

        # 变异 1（P2-2 几何碰撞）：人为拉宽胶囊使其覆盖「刷右下牙」按钮 -> 碰撞扫描器必红
        fr.evaluate(
            """() => {
              const cue = document.querySelector('[data-testid="lab-voice-cue"]');
              const target = document.querySelector('.lab-actions .lbtn:last-child');
              if (cue && target) {
                cue.dataset.origStyle = cue.getAttribute('style') || '';
                cue.style.position = 'fixed';
                const tr = target.getBoundingClientRect();
                cue.style.left = Math.max(0, tr.left + 2) + 'px';
                cue.style.top = Math.max(0, tr.top) + 'px';
                cue.style.zIndex = '999';
              }
            }"""
        )
        mut1 = audit_floating_collision_and_overflow(page, fr)
        assert any(v.startswith("floater_button_overlaps:") for v in mut1["violations"]), (
            f"反向变异 1 未能拦截胶囊碰撞: {mut1}"
        )
        fr.evaluate("() => { const cue = document.querySelector('[data-testid=\"lab-voice-cue\"]'); if (cue) cue.setAttribute('style', cue.dataset.origStyle || ''); }")

        # 变异 2（P2-3 关麦误导字幕）：注入「正在叫醒小助手…」-> 字幕语义守卫必红
        page.evaluate("() => { document.getElementById('assistant-status-label').textContent = '正在叫醒小助手…'; }")
        mut2 = check_voice_off_subtitle_semantics(page)
        assert any("forbidden_token_in_pill:正在叫醒小助手" in v for v in mut2), f"反向变异 2 未拦截误导字幕: {mut2}"
        page.evaluate("() => { document.getElementById('assistant-status-label').textContent = '自动语音播报'; }")

        # 变异 3（P1-2 双键不同步）：制造 call-enabled='1' 与 vcall-disabled='1' 漂移 -> 双键守卫必红
        page.evaluate("() => { localStorage.setItem('kids-island:call-enabled', '1'); localStorage.setItem('kids-island:vcall-disabled', '1'); }")
        mut3 = check_dual_key_consistency(page)
        assert any(v.startswith("dual_key_desync:") for v in mut3), f"反向变异 3 未拦截双键漂移: {mut3}"
        page.evaluate("() => { localStorage.setItem('kids-island:call-enabled', '0'); localStorage.setItem('kids-island:vcall-disabled', '1'); }")

        # 变异 4（P2-4 顶栏回首页热区退化）：将 #btn-home 缩至 24×24px -> 热区守卫必红
        page.evaluate("() => { const b = document.getElementById('btn-home'); b.style.cssText = 'min-width:24px;min-height:24px;width:24px;height:24px;padding:0;'; }")
        mut4 = audit_floating_collision_and_overflow(page, fr)
        assert any(v.startswith("small_hotzones:") and "#btn-home" in v for v in mut4["violations"]), (
            f"反向变异 4 未拦截热区退化: {mut4}"
        )
        page.evaluate("() => { document.getElementById('btn-home').style.cssText = ''; }")

        # 变异 5（P2-5 SDK 浮层盖住家长保存状态）：强行抬高 SDK 浮层盖在保存状态正上方 -> 遮挡守卫必红
        _unlock_parent(page)
        page.click('[data-testid="parent-prefs-save"]')
        _wait_eval(page, "document.querySelector('[data-testid=\"parent-prefs-status\"]')?.textContent?.includes('已保存')", 6000)
        page.evaluate(
            """() => {
              const st = document.querySelector('[data-testid="parent-prefs-status"]');
              st.scrollIntoView({ block: 'center' });
              const sr = st.getBoundingClientRect();
              const sdkToast = document.createElement('div');
              sdkToast.id = 'supai-voice-error-toast';
              sdkToast.textContent = '模拟遮挡红浮层';
              sdkToast.setAttribute('style',
                `position:fixed;left:${Math.max(0, sr.left - 4)}px;top:${Math.max(0, sr.top - 4)}px;` +
                `width:${Math.max(120, sr.width + 8)}px;height:${Math.max(36, sr.height + 8)}px;` +
                `z-index:99999 !important;pointer-events:auto !important;background:#d93025;color:#fff;`
              );
              document.body.appendChild(sdkToast);
            }"""
        )
        mut5 = audit_parent_save_status_occlusion(page)
        assert any("sdk_toast_z_not_below_layer" in v for v in mut5["violations"]) and any(
            "save_status_occluded_at_point" in v for v in mut5["violations"]
        ), f"反向变异 5 未拦截 SDK 浮层遮挡: {mut5}"
    finally:
        ctx.close()
