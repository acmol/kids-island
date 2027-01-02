/** 目标 #1190 按需懒加载模块：波波默认唤醒词引导、NOMI 四态活体视觉与显式免唤醒模式切换（零静态回流、0 首屏预算开销）。 */

export const DEFAULT_WAKE_WORDS = ["波波", "宝宝", "伯伯", "播播"];
export const DEFAULT_VOICE_TRIGGER_MODE = "wake_word";
export const DEFAULT_REPLY_WINDOW_MS = 6000;

const VT_KEY = "kids-island:voice-trigger-mode";
const MODES = new Set(["wake_word", "free_talk"]);
const STATES = new Set(["standby", "awake", "busy", "reply_window"]);
const SENSITIVE_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/gi;
const JARGON_RE = /\b(ASR|VAD|SDK|WS|WebSocket)\b|全双工/gi;

const NOMI_CSS = `
.bobo .bobo-nomi-halo { opacity: 0; transition: opacity .22s ease; pointer-events: none; }
.bobo .bobo-nomi-ring { transform-origin: 120px 144px; stroke: #4fd1a5; opacity: .82; }
.bobo .bobo-nomi-arc { stroke: #38bdf8; opacity: 0; }
.bobo:is(.nomi-awake, .nomi-busy, .nomi-reply_window) .bobo-nomi-halo { opacity: 1; }
.bobo.nomi-awake .bobo-nomi-ring { stroke: #2ec987; animation: nomiPulse 1.1s ease-out infinite; }
.bobo.nomi-awake .bobo-art { animation: nomiTurn .6s cubic-bezier(.2, .9, .3, 1.1) forwards; }
.bobo.nomi-awake .bobo-spark { display: block; animation: sparkTwinkle .8s ease-in-out infinite alternate; }
.bobo.nomi-busy .bobo-nomi-ring { stroke: #f59e0b; stroke-dasharray: 18 12; animation: nomiSpin 4.2s linear infinite; }
.bobo.nomi-busy .bobo-thought { display: block; animation: thoughtFloat 2.2s ease-in-out infinite; }
.bobo.nomi-reply_window .bobo-nomi-ring { stroke: #2aa7e8; animation: nomiPulse 1.2s ease-in-out infinite; }
.bobo.nomi-reply_window .bobo-nomi-arc { opacity: .9; animation: nomiArc 1.1s ease-in-out infinite alternate; }
@keyframes nomiPulse { 0%, 100% { transform: scale(.96); opacity: .95; } 60% { transform: scale(1.06); opacity: .38; } }
@keyframes nomiTurn { 0% { transform: none; } 50% { transform: rotate(-4deg) translateY(-4px) scale(1.04); } 100% { transform: rotate(-2deg) scale(1.02); } }
@keyframes nomiSpin { to { transform: rotate(360deg); } }
@keyframes nomiArc { from { opacity: .35; } to { opacity: 1; } }
.companion-hint[data-nomi-state="awake"] { background: #e2fcefe6; color: #156644; border-color: #8ee3bb; }
.companion-hint[data-nomi-state="busy"] { background: #fff6e0f2; color: #8c520d; border-color: #f3c879; }
.companion-hint[data-nomi-state="reply_window"] { background: #e0f6fff2; color: #175c82; border-color: #88d1f5; }
.wake-pill { display: inline-flex; align-items: center; gap: 5px; min-width: 0; padding: 1px 8px; border: 1.5px solid #bfe6d2; border-radius: 999px; background: #effcf5; color: #1d6644; font: 600 11px/1.35 system-ui, sans-serif; cursor: pointer; flex: 0 1 auto; }
.wake-pill[hidden] { display: none; }
.wake-dot { width: 7px; height: 7px; border-radius: 50%; flex: 0 0 auto; background: #26b86f; }
.wake-pill[data-nomi-state="awake"] { background: #d6fae6; border-color: #46cc87; color: #125838; }
.wake-pill[data-nomi-state="awake"] .wake-dot { background: #19b864; box-shadow: 0 0 0 3px #19b86447; }
.wake-pill[data-nomi-state="busy"] { background: #fff4db; border-color: #f0bf62; color: #8a4e08; }
.wake-pill[data-nomi-state="busy"] .wake-dot { background: #ef9a19; }
.wake-pill[data-nomi-state="reply_window"] { background: #ddf3ff; border-color: #5ebeed; color: #13557a; }
.wake-pill[data-nomi-state="reply_window"] .wake-dot { background: #1c9be0; box-shadow: 0 0 0 3px #1c9be047; animation: callPulse 1.1s ease-in-out infinite; }
.wake-pill[data-voice-trigger-mode="free_talk"] { background: #fff2e8; border-color: #f2b483; color: #8b4616; }
.wake-pill[data-voice-trigger-mode="free_talk"] .wake-dot { background: #eb7d2b; }
.talk-orb[data-nomi-state="awake"] { box-shadow: 0 0 0 5px #2ec9875c, 0 6px 14px #22805640; }
.talk-orb[data-nomi-state="busy"] { box-shadow: 0 0 0 4px #f59e0b57, 0 6px 14px #a0641438; }
.talk-orb[data-nomi-state="reply_window"] { box-shadow: 0 0 0 6px #2aa7e866, 0 6px 14px #1872a847; }
@media (max-width: 640px) { .wake-pill { padding: 1px 6px; font-size: 11px; } }
@media (prefers-reduced-motion: reduce) { .bobo-nomi-ring, .bobo-nomi-arc, .wake-dot { animation: none !important; } }
`;

export function ensureNomiStyles() {
  if (typeof document === "undefined" || document.getElementById("kids-nomi-css")) return;
  const st = document.createElement("style");
  st.id = "kids-nomi-css";
  st.textContent = NOMI_CSS;
  document.head.appendChild(st);
}

function cleanText(raw, maxLen = 80) {
  return String(raw || "")
    .replace(SENSITIVE_RE, "[已脱敏]")
    .replace(JARGON_RE, "")
    .replace(/[<>]/g, "")
    .replace(/[\u0000-\u001f]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLen);
}

export function readVoiceTriggerModePref() {
  try {
    const v = window.localStorage && window.localStorage.getItem(VT_KEY);
    if (MODES.has(v)) return v;
  } catch (e) {}
  return DEFAULT_VOICE_TRIGGER_MODE;
}

export function hasExplicitVoiceTriggerPref() {
  try {
    return MODES.has(window.localStorage && window.localStorage.getItem(VT_KEY));
  } catch (e) {
    return false;
  }
}

export function saveVoiceTriggerModePref(mode) {
  if (!MODES.has(mode)) return false;
  try {
    if (window.localStorage) window.localStorage.setItem(VT_KEY, mode);
    return true;
  } catch (e) {
    return false;
  }
}

export function sanitizeWakeWords(raw, fb = DEFAULT_WAKE_WORDS) {
  if (!Array.isArray(raw)) return fb.slice();
  const out = [...new Set(raw.filter((x) => typeof x === "string").map((x) => cleanText(x, 20)).filter(Boolean))].slice(0, 12);
  return out.length ? out : fb.slice();
}

export function detectVoiceTriggerCapability(sdk) {
  const wv = (typeof window !== "undefined" && window.supai && window.supai.voice) || null;
  const pick = (n) => (sdk && typeof sdk[n] === "function" ? sdk : (wv && typeof wv[n] === "function" ? wv : null));
  const setter = pick("setVoiceTriggerMode");
  const getter = pick("getVoiceTriggerMode");
  const stGetter = pick("getVoiceInteractionState");
  const sub = pick("onVoiceInteractionState");
  return { supported: !!(setter || stGetter || sub), setter, getter, stGetter, sub };
}

export function buildVoiceTriggerCopy(vi) {
  const info = vi && typeof vi === "object" ? vi : {};
  const mode = info.mode === "free_talk" ? "free_talk" : "wake_word";
  const nomiState = STATES.has(info.state) ? info.state : (mode === "wake_word" ? "standby" : "awake");
  const w = cleanText(info.wakeWord, 12) || "波波";
  if (mode === "free_talk") {
    const busy = nomiState === "busy";
    return {
      mode, nomiState, wakeWord: w,
      pillText: busy ? `${w}忙·免唤醒` : "免唤醒·直说",
      stageHint: busy ? `${w}正在回答，免唤醒模式随时可说话` : `免唤醒已开启，直接开口就能和${w}聊`,
      badgeText: "免唤醒模式（随时直说）",
      descText: `已开启免唤醒：不用喊“${w}”随时直接说，但旁边聊天或环境声可能随时触发或打断${w}。`,
      toggleText: `切回喊“${w}”唤醒`,
    };
  }
  const m = {
    standby: [`喊“${w}”唤醒`, `喊一声“${w}”就可以和我说话哦`, "待机中"],
    awake: ["听见啦，请说", `${w}听见啦，请说吧～`, "已唤醒"],
    busy: [`正在忙·喊“${w}”`, `${w}正在忙，有事喊“${w}”叫我`, "忙碌中"],
    reply_window: ["可以直接回答哦", "可以直接回答哦，不用再喊名字", "等你回答"],
  }[nomiState];
  return {
    mode, nomiState, wakeWord: w,
    pillText: m[0],
    stageHint: m[1],
    badgeText: `喊“${w}”唤醒 · ${m[2]}`,
    descText: `默认喊一声“${w}”才回应，${w}忙时不怕旁边聊天打断；问你问题后可以直接答哦。`,
    toggleText: "开启免唤醒模式",
  };
}

function ensureBoboHaloSvg(svg) {
  if (!svg || svg.querySelector(".bobo-nomi-halo")) return;
  const NS = "http://www.w3.org/2000/svg";
  const g = document.createElementNS(NS, "g");
  g.setAttribute("class", "bobo-nomi-halo");
  g.setAttribute("aria-hidden", "true");
  const c = document.createElementNS(NS, "circle");
  c.setAttribute("class", "bobo-nomi-ring");
  c.setAttribute("cx", "120"); c.setAttribute("cy", "144"); c.setAttribute("r", "96");
  c.setAttribute("fill", "none"); c.setAttribute("stroke-width", "6");
  const a1 = document.createElementNS(NS, "path");
  a1.setAttribute("class", "bobo-nomi-arc arc-l");
  a1.setAttribute("d", "M24 114 Q 10 144 24 174");
  a1.setAttribute("fill", "none"); a1.setAttribute("stroke-width", "5"); a1.setAttribute("stroke-linecap", "round");
  const a2 = document.createElementNS(NS, "path");
  a2.setAttribute("class", "bobo-nomi-arc arc-r");
  a2.setAttribute("d", "M216 114 Q 230 144 216 174");
  a2.setAttribute("fill", "none"); a2.setAttribute("stroke-width", "5"); a2.setAttribute("stroke-linecap", "round");
  g.append(c, a1, a2);
  const art = svg.querySelector(".bobo-art");
  if (art) svg.insertBefore(g, art);
  else svg.appendChild(g);
}

function el(tag, attrs = {}, text = "") {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === true) n.setAttribute(k, "");
    else if (v !== false && v != null) n.setAttribute(k, String(v));
  }
  if (text) n.textContent = text;
  return n;
}

function playWakeSfx(sfx, kind) {
  if (!sfx) return;
  try {
    const res = sfx.unlock ? sfx.unlock() : null;
    sfx.plays = (sfx.plays || 0) + 1;
    if (Array.isArray(sfx.log)) { sfx.log.push(kind); if (sfx.log.length > 50) sfx.log.shift(); }
    const notes = kind === "reply_window"
      ? [[740, 0, 0.07, "sine", 0.06], [987.8, 0.05, 0.11, "sine", 0.05]]
      : [[880, 0, 0.085, "sine", 0.11], [1318.5, 0.055, 0.16, "sine", 0.1]];
    const emit = () => { if (sfx.tone) notes.forEach((n) => sfx.tone(...n)); };
    if (res && sfx.ctx && sfx.ctx.state === "suspended") res.then(() => { if (sfx.ctx && sfx.ctx.state === "running") emit(); });
    else emit();
  } catch (e) {}
}

export function createVoiceTriggerController({
  getBridge,
  getStage,
  getVoiceCall,
  isVoiceCallOff,
  isVoiceCallActive,
  sfx,
  toast,
  openTalkLayer,
  onModeChanged,
}) {
  ensureNomiStyles();
  const state = {
    mode: readVoiceTriggerModePref(),
    state: readVoiceTriggerModePref() === "wake_word" ? "standby" : "awake",
    wakeWord: DEFAULT_WAKE_WORDS[0],
    wakeWords: DEFAULT_WAKE_WORDS.slice(),
    replyWindowMs: DEFAULT_REPLY_WINDOW_MS,
    expiresInMs: 0,
    hint: "",
    reason: "init",
    sdkSupported: false,
  };
  let replyTimer = null;
  let unsubSdk = null;
  let destroyed = false;
  let firstGuideShown = false;

  // 动态挂载轻量 DOM 节点（0 首屏 HTML 膨胀）
  let wakePill = document.getElementById("voice-wake-pill");
  let wakeLabel = document.getElementById("voice-wake-label");
  if (!wakePill) {
    const asPill = document.getElementById("assistant-status-pill");
    if (asPill && asPill.parentNode) {
      wakePill = el("span", {
        id: "voice-wake-pill", class: "wake-pill", role: "button", tabindex: "0",
        "data-testid": "voice-wake-pill", "data-nomi-state": state.state,
        "data-voice-trigger-mode": state.mode, title: "点这里查看或切换唤醒方式", hidden: true,
      });
      const dot = el("span", { class: "wake-dot", "aria-hidden": "true" });
      wakeLabel = el("span", { id: "voice-wake-label", class: "wake-pill-label", "data-testid": "voice-wake-label" }, "喊“波波”唤醒");
      wakePill.append(dot, wakeLabel);
      asPill.parentNode.insertBefore(wakePill, asPill.nextSibling);
    }
  }

  let talkCard = document.getElementById("talk-trigger-card");
  let talkBadge = document.getElementById("talk-trigger-badge");
  let talkDesc = document.getElementById("talk-trigger-desc");
  let talkBtn = document.getElementById("btn-voice-trigger-toggle");
  if (!talkCard) {
    const vbar = document.querySelector("#talk-layer .talk-vcall-bar");
    if (vbar && vbar.parentNode) {
      talkCard = el("div", { id: "talk-trigger-card", class: "talk-trigger-card", "data-testid": "talk-trigger-card", "data-voice-trigger-mode": state.mode, "data-nomi-state": state.state });
      const head = el("div", { class: "talk-trigger-head" });
      talkBadge = el("span", { id: "talk-trigger-badge", class: "talk-trigger-badge", "data-testid": "talk-trigger-badge" });
      talkBtn = el("button", { type: "button", class: "mini-btn talk-trigger-toggle", id: "btn-voice-trigger-toggle", "data-testid": "voice-trigger-toggle" });
      head.append(talkBadge, talkBtn);
      talkDesc = el("p", { id: "talk-trigger-desc", class: "talk-trigger-desc", "data-testid": "talk-trigger-desc" });
      talkCard.append(head, talkDesc);
      vbar.parentNode.insertBefore(talkCard, vbar.nextSibling);
    }
  }

  let diagBox = document.getElementById("diag-trigger-box");
  let diagLabel = document.getElementById("diag-trigger-label");
  let diagDesc = document.getElementById("diag-trigger-desc");
  let diagBtn = document.getElementById("btn-diag-trigger-toggle");
  if (!diagBox) {
    const echoBox = document.getElementById("diag-echo-box");
    if (echoBox && echoBox.parentNode) {
      diagBox = el("div", { id: "diag-trigger-box", class: "diag-trigger-box", "data-testid": "diag-trigger-box", "data-voice-trigger-mode": state.mode, "data-nomi-state": state.state });
      const row = el("div", { class: "diag-trigger-row" });
      diagLabel = el("strong", { id: "diag-trigger-label", class: "diag-trigger-label", "data-testid": "diag-trigger-label" });
      diagBtn = el("button", { type: "button", class: "mini-btn diag-trigger-btn", id: "btn-diag-trigger-toggle", "data-testid": "diag-trigger-toggle" });
      row.append(diagLabel, diagBtn);
      diagDesc = el("p", { id: "diag-trigger-desc", class: "diag-trigger-desc", "data-testid": "diag-trigger-desc" });
      diagBox.append(row, diagDesc);
      echoBox.parentNode.insertBefore(diagBox, echoBox);
    }
  }

  function clearTimer() {
    if (replyTimer) { clearTimeout(replyTimer); replyTimer = null; }
  }

  function getState() {
    return { ...state, wakeWords: state.wakeWords.slice() };
  }

  function isCallLive() {
    if (typeof isVoiceCallOff === "function" && isVoiceCallOff()) return false;
    const vc = typeof getVoiceCall === "function" ? getVoiceCall() : null;
    return !!((typeof isVoiceCallActive === "function" && isVoiceCallActive()) || (vc && vc.status === "connected"));
  }

  function render({ playFeedback = false, prevState = null } = {}) {
    const callActive = isCallLive();
    const c = buildVoiceTriggerCopy(state);

    // 同步首页波波 SVG 光环与提示气泡
    const stage = typeof getStage === "function" ? getStage() : null;
    const boboSvg = document.querySelector("#stage-view svg.bobo");
    if (boboSvg) {
      ensureBoboHaloSvg(boboSvg);
      const effNomi = callActive ? c.nomiState : "standby";
      boboSvg.classList.remove("nomi-standby", "nomi-awake", "nomi-busy", "nomi-reply_window");
      boboSvg.classList.add(`nomi-${effNomi}`);
      boboSvg.dataset.nomiState = effNomi;
    }
    const hintEl = document.querySelector('#stage-view [data-testid="companion-hint"]');
    const isSleepy = stage && stage.current && stage.current.cmd && stage.current.cmd.scene === "sleepy";
    if (hintEl && !isSleepy) {
      if (callActive) {
        hintEl.textContent = c.stageHint;
        hintEl.dataset.nomiState = c.nomiState;
        hintEl.dataset.voiceTriggerMode = c.mode;
      } else {
        hintEl.textContent = "点一点波波，和我打招呼";
        delete hintEl.dataset.nomiState;
        delete hintEl.dataset.voiceTriggerMode;
      }
    }

    if (wakePill) {
      wakePill.hidden = !callActive;
      wakePill.dataset.nomiState = c.nomiState;
      wakePill.dataset.voiceTriggerMode = c.mode;
      wakePill.title = `${c.stageHint}（点此切换唤醒方式）`;
    }
    if (wakeLabel) wakeLabel.textContent = c.pillText;

    const orb = document.getElementById("btn-bobo-talk");
    if (orb) {
      if (callActive) { orb.dataset.nomiState = c.nomiState; orb.dataset.voiceTriggerMode = c.mode; }
      else { delete orb.dataset.nomiState; delete orb.dataset.voiceTriggerMode; }
    }

    for (const [box, lbl, desc, btn] of [
      [talkCard, talkBadge, talkDesc, talkBtn],
      [diagBox, diagLabel, diagDesc, diagBtn],
    ]) {
      if (box) { box.dataset.voiceTriggerMode = c.mode; box.dataset.nomiState = c.nomiState; }
      if (lbl) lbl.textContent = c.badgeText;
      if (desc) desc.textContent = c.descText;
      if (btn) btn.textContent = c.toggleText;
    }

    if (playFeedback && callActive && c.mode === "wake_word") {
      const prevN = prevState && prevState.state ? String(prevState.state) : "";
      if (c.nomiState === "awake" && prevN !== "awake") {
        playWakeSfx(sfx, "wake");
        if (stage && typeof stage.reaction === "function") stage.reaction("happy", 900);
      } else if (c.nomiState === "reply_window" && prevN !== "reply_window") {
        playWakeSfx(sfx, "reply_window");
      }
    }
    const vbarSt = document.getElementById("talk-vcall-status");
    if (vbarSt && callActive) {
      vbarSt.textContent = c.mode === "free_talk"
        ? "波波在线，免唤醒模式可直接说话或打字"
        : `波波在线，喊一声“${c.wakeWord}”或打字就能聊`;
    }
    return { ...getState(), callActive, copy: c };
  }

  function applyState(raw, { source = "sdk", silent = false } = {}) {
    if (!raw || typeof raw !== "object") return getState();
    const prev = getState();
    const words = Array.isArray(raw.wakeWords || raw.wake_words)
      ? sanitizeWakeWords(raw.wakeWords || raw.wake_words, state.wakeWords)
      : state.wakeWords;
    const rawW = raw.wakeWord || raw.wake_word || raw.primary_wake_word;
    const wake = typeof rawW === "string" ? cleanText(rawW, 20) : "";
    const mc = String(raw.mode || raw.voiceTriggerMode || raw.voice_trigger_mode || "").trim().toLowerCase();
    const mode = MODES.has(mc) ? mc : state.mode;
    const sc = String(raw.state || "").trim().toLowerCase();
    const st = STATES.has(sc) ? sc : (mode === "wake_word" ? "standby" : "awake");
    const rwN = Number(raw.replyWindowMs ?? raw.reply_window_ms);
    const rw = Number.isFinite(rwN) && (rwN === 0 || (rwN >= 1000 && rwN <= 15000)) ? Math.round(rwN) : state.replyWindowMs;
    const expN = Number(raw.expiresInMs ?? raw.expires_in_ms ?? raw.window_ms);
    const exp = st === "reply_window" ? Math.max(0, Math.min(20000, Number.isFinite(expN) ? Math.round(expN) : rw)) : 0;
    Object.assign(state, {
      wakeWords: words,
      wakeWord: wake || words[0] || DEFAULT_WAKE_WORDS[0],
      mode,
      state: st,
      replyWindowMs: rw,
      expiresInMs: exp,
      hint: typeof raw.hint === "string" ? cleanText(raw.hint, 120) : "",
      reason: cleanText(raw.reason || source || "", 48),
    });
    if (source === "sdk_cb" || source.startsWith("supai:voice-")) state.sdkSupported = true;

    clearTimer();
    if (st === "reply_window" && exp > 0) {
      replyTimer = setTimeout(() => {
        replyTimer = null;
        if (!destroyed && state.state === "reply_window") {
          applyState({ mode: state.mode, state: state.mode === "wake_word" ? "standby" : "awake", expiresInMs: 0, reason: "reply_window_timeout" }, { source: "local_timeout" });
        }
      }, exp + 150);
    }

    const snap = getState();
    if (prev.mode !== snap.mode || prev.state !== snap.state || prev.wakeWord !== snap.wakeWord) {
      console.info("[kids-island][voice-trigger] state", {
        mode: snap.mode, state: snap.state, reason: snap.reason, expiresInMs: snap.expiresInMs, sdkSupported: snap.sdkSupported, source,
      });
    }
    if (!silent) render({ playFeedback: true, prevState: prev });
    return snap;
  }

  function setMode(mode, { source = "user_ui" } = {}) {
    const clean = String(mode || "").trim().toLowerCase();
    if (!MODES.has(clean)) return { ok: false, ...getState() };
    saveVoiceTriggerModePref(clean);
    const bridge = typeof getBridge === "function" ? getBridge() : null;
    const cap = detectVoiceTriggerCapability(bridge && bridge.sdk);
    state.sdkSupported = !!cap.supported;
    let sdkRes = null;
    if (cap.setter) {
      try { sdkRes = cap.setter.setVoiceTriggerMode(clean); } catch (e) {
        console.warn("[kids-island][voice-trigger] sdk_set_mode_failed", cleanText(e && e.message, 80));
      }
    }
    const next = applyState(
      sdkRes && typeof sdkRes === "object"
        ? { ...sdkRes, mode: clean, reason: sdkRes.reason || source }
        : { mode: clean, state: clean === "wake_word" ? "standby" : "awake", expiresInMs: 0, reason: source },
      { source, silent: true }
    );
    render({ playFeedback: false });
    console.info("[kids-island][voice-trigger] mode_changed", { mode: next.mode, state: next.state, sdkSupported: next.sdkSupported, source });
    if (typeof onModeChanged === "function") onModeChanged(next);
    return { ok: true, ...next };
  }

  function toggleMode(source = "user_ui") {
    const next = state.mode === "free_talk" ? "wake_word" : "free_talk";
    const res = setMode(next, { source });
    if (typeof toast === "function") {
      toast(
        next === "free_talk"
          ? "已开启免唤醒模式：旁边聊天或环境声可能随时触发或打断波波"
          : `已切回喊“${res.wakeWord || "波波"}”唤醒模式`,
        next === "free_talk" ? 3200 : 2200
      );
    }
    return res;
  }

  function syncWithSdk(sdk, info = null) {
    const cap = detectVoiceTriggerCapability(sdk);
    state.sdkSupported = !!cap.supported;
    const hasPref = hasExplicitVoiceTriggerPref();
    if (info && (info.wake_words || info.voice_trigger_mode || info.reply_window_ms !== undefined)) {
      const effM = hasPref ? state.mode : (info.voice_trigger_mode || state.mode);
      applyState({
        wakeWords: info.wake_words, wakeWord: info.primary_wake_word, mode: effM,
        replyWindowMs: info.reply_window_ms, state: effM === "wake_word" ? "standby" : "awake", reason: "session_init",
      }, { source: "session_init", silent: true });
    }
    if (cap.stGetter) {
      try { const st = cap.stGetter.getVoiceInteractionState(); if (st && typeof st === "object") applyState(st, { source: "sdk_sync", silent: true }); } catch (e) {}
    }
    if (cap.sub && !unsubSdk) {
      try { const u = cap.sub.onVoiceInteractionState((st) => applyState(st, { source: "sdk_cb" })); if (typeof u === "function") unsubSdk = u; } catch (e) {}
    }
    if (cap.setter && hasPref) {
      try { cap.setter.setVoiceTriggerMode(state.mode); } catch (e) {}
    }
    render({ playFeedback: false });
  }

  function onVoiceStateChanged({ active = false, aiSpeaking = false, newlyConnected = false } = {}) {
    if (newlyConnected && !firstGuideShown && state.mode === "wake_word" && typeof toast === "function") {
      firstGuideShown = true;
      toast(`波波在线啦！喊一声“${state.wakeWord || "波波"}”就可以和我说话哦`, 2800);
    }
    if (!state.sdkSupported && active) {
      const derived = aiSpeaking ? "busy" : (state.mode === "wake_word" ? "standby" : "awake");
      if (derived !== state.state) {
        applyState({ mode: state.mode, state: derived, reason: aiSpeaking ? "legacy_ai_speaking" : "legacy_idle" }, { source: "legacy_derive" });
        return;
      }
    }
    render({ playFeedback: false });
  }

  const onWinEv = (ev) => {
    if (ev && ev.detail && typeof ev.detail === "object") applyState(ev.detail, { source: ev.type || "window_event" });
  };
  window.addEventListener("supai:voice-interaction-state", onWinEv);
  window.addEventListener("supai:voice-trigger-mode", onWinEv);

  if (wakePill) {
    const act = () => {
      if (sfx && typeof sfx.play === "function") sfx.play("open");
      if (typeof openTalkLayer === "function") openTalkLayer();
      render({ playFeedback: false });
    };
    wakePill.addEventListener("click", act);
    wakePill.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); act(); } });
  }
  if (talkBtn) talkBtn.addEventListener("click", () => { if (sfx && sfx.play) sfx.play("tap"); toggleMode("talk_layer_toggle"); });
  if (diagBtn) diagBtn.addEventListener("click", () => { if (sfx && sfx.play) sfx.play("tap"); toggleMode("diag_panel_toggle"); });

  render({ playFeedback: false });

  return {
    getState,
    getMode: () => state.mode,
    setMode,
    toggleMode,
    applyState,
    syncWithSdk,
    onVoiceStateChanged,
    render,
    destroy() {
      destroyed = true;
      clearTimer();
      if (unsubSdk) { try { unsubSdk(); } catch (e) {} unsubSdk = null; }
      window.removeEventListener("supai:voice-interaction-state", onWinEv);
      window.removeEventListener("supai:voice-trigger-mode", onWinEv);
    },
  };
}

export function getTalkVcallLabel(vstate, mode = "wake_word") {
  const r = vstate && vstate.fallbackReason;
  const map = {
    tonglu_vcall: mode === "free_talk" ? "波波在线，免唤醒模式可直接说话或打字" : "波波在线，喊一声“波波”或打字就能聊",
    voice_degraded: r === "audio_suspended" ? "声音被浏览器暂停了，点顶部橘色按钮就能恢复" : (r === "ws_connect_slow" ? "正在叫醒小助手，网络有点慢，可以稍等或点我重试" : "还没收到麦克风声音，点顶部橘色按钮或这里重连"),
    voice_error: r === "platform_http_403" ? "小助手语音权限还没打开，请检查站点权限后重试" : "语音暂时没连上，请允许麦克风权限或点我重试",
    local_fallback: "小助手待命中，可以直接打字或点快捷按钮一起玩",
    user_off: "AI 通话已关闭，点右侧按钮可随时打开（普通语音关仍正常收音）",
    offline: "当前没联网，选课和小游戏一样可以玩",
    probing: "正在叫醒小助手…",
  };
  return map[vstate && vstate.mode] || "小助手待命中，可以直接打字一起玩";
}

export function mountVoiceTrigger(state, h) {
  state.loadedModules.add("voice-trigger-ui");
  const ctrl = createVoiceTriggerController({
    getBridge: () => state.supaiSdk,
    getStage: () => state.stage,
    getVoiceCall: () => (state.voiceCall ? state.voiceCall.getState() : null),
    isVoiceCallOff: h.off,
    isVoiceCallActive: h.on,
    sfx: state.sfx,
    toast: h.toast,
    openTalkLayer: h.openTalk,
    onModeChanged: h.syncVoice,
  });
  ctrl.getTalkLabel = (vs) => getTalkVcallLabel(vs, ctrl.getMode());
  state.voiceTriggerCtrl = ctrl;
  if (state._vtSdk) { ctrl.syncWithSdk(state._vtSdk[0], state._vtSdk[1]); state._vtSdk = null; }
  if (state._vtEv) { ctrl.applyState(state._vtEv, { source: "sdk_cb" }); state._vtEv = null; }
  ctrl.render();
  return ctrl;
}
