/**
 * 日常用户操作静默同步懒加载助手（目标 #993，首屏 0 字节开销）。
 * 负责紧凑页面上下文提取、盲听/家长私密脱敏、静默操作转发与「听提示」求助精准直推。
 */

// 目标 #1094：仅显式「听提示/帮帮我」求助按钮走 user_help_hint 唤醒波波；严禁把「听示范/听发音/听读音(btn-hear)」误判为 AI 求助
const HELP_HINT_BTN_RE = /^(?:听提示|帮帮我|求提示)$|btn-(?:guide|learn-guide|world|blocks|fl)-hear/i;

export function extractCompactPageContext(state) {
  if (!state || state.openLayer === "parent-lock-layer" || state.openLayer === "parent-layer") return null;
  const blind = !!(state.blindMode && state.blindMode.active);
  const ctx = blind ? { blind: true } : {};
  const st = state.stage ? state.stage.getState() : {};
  const hs = state.htmlSummary && typeof state.htmlSummary === "object" ? state.htmlSummary : null;
  const ts = state.templateState && typeof state.templateState === "object" ? state.templateState : null;
  if (!blind) {
    const pr = (ts && (ts.prompt || ts.question)) || (hs && hs.prompt) || "";
    if (pr) ctx.prompt = String(pr).replace(/\s+/g, " ").trim().slice(0, 48);
    if (hs && Array.isArray(hs.buttons) && hs.buttons.length) {
      const btns = hs.buttons
        .filter((b) => b && !b.disabled)
        .map((b) => String(b.text || b.testid || "").replace(/\s+/g, " ").trim().slice(0, 16))
        .filter(Boolean)
        .slice(0, 8);
      if (btns.length) ctx.visible_buttons = btns;
    }
  }
  if (st.kind === "companion" && state.dailyQuest && Array.isArray(state.dailyQuest.slots)) {
    const recs = state.dailyQuest.slots
      .map((s) => String((s && (s.title || s.lesson_id)) || "").trim().slice(0, 18))
      .filter(Boolean)
      .slice(0, 3);
    if (recs.length) ctx.recommendations = recs;
  }
  return Object.keys(ctx).length ? ctx : null;
}

export function sanitizeUserActionInput(state, info = {}) {
  const isParent = !!(state && (state.openLayer === "parent-lock-layer" || state.openLayer === "parent-layer"));
  const bf = (state && state.blindMode && state.blindMode.active && Array.isArray(state.blindMode.forbidden))
    ? state.blindMode.forbidden
    : [];
  const raw = info && typeof info === "object" ? { ...info } : {};
  if (isParent) {
    raw.target = "parent_private";
    delete raw.detail;
  } else if (bf.length) {
    for (const k of ["target", "detail"]) {
      if (typeof raw[k] === "string" && raw[k]) {
        const low = raw[k].toLowerCase();
        if (bf.some((tok) => tok && low.includes(String(tok).toLowerCase()))) {
          raw[k] = k === "target" ? "[盲听项]" : "";
        }
      }
    }
  }
  return { raw, blindForbidden: bf };
}

export function syncActionToSdk(state, entry, { immediate = false, isVoiceActive } = {}) {
  if (!state || !state.supaiSdk || (typeof isVoiceActive === "function" && !isVoiceActive())) return null;
  const { blindForbidden } = sanitizeUserActionInput(state, {});
  return state.supaiSdk.syncUserAction(entry, extractCompactPageContext(state) || {}, { immediate, blindForbidden });
}

export function dispatchHelpHintToAgent(state, { detail, speech, blindForbidden = [], dedupe = false, isVoiceActive }) {
  if (!state || !state.supaiSdk || state.supaiSdk.getState().status !== "connected") return false;
  if (typeof isVoiceActive === "function" && !isVoiceActive()) return false;
  if (typeof state.supaiSdk.notifyMajorEvent !== "function" || !speech) return false;
  const now = Date.now();
  if (dedupe && state.lastHelpHintNotifyAt && (now - state.lastHelpHintNotifyAt) <= 600) return false;
  state.lastHelpHintNotifyAt = now;
  state.supaiSdk.notifyMajorEvent({
    eventKind: "user_help_hint",
    title: (state.currentLesson && state.currentLesson.title) || "",
    detail,
    suggestedSpeech: speech,
    allowSilence: false,
    wakeAgent: true,
    blindForbidden,
  }).catch(() => {});
  return true;
}

export function handleStageUserActionEvent(state, data, { recordUserAction, isVoiceActive }) {
  const d = data && typeof data === "object" ? data : {};
  const blind = !!(state.blindMode && state.blindMode.active);
  if (!blind && (d.prompt || (Array.isArray(d.buttons) && d.buttons.length))) {
    state.htmlSummary = {
      ...(state.htmlSummary && typeof state.htmlSummary === "object" ? state.htmlSummary : {}),
      ...(d.prompt ? { prompt: String(d.prompt).slice(0, 80) } : {}),
      ...(Array.isArray(d.buttons) ? { buttons: d.buttons.slice(0, 8).map((t) => ({ text: String(t || "").slice(0, 20), disabled: false })) } : {}),
    };
  }
  const target = String(d.target || d.testid || "").trim();
  const tid = String(d.testid || "").trim();
  const isPinyinLesson = !!(state.currentLesson && state.currentLesson.template === "pinyin_magic");
  const isHelp = !isPinyinLesson && (HELP_HINT_BTN_RE.test(target) || HELP_HINT_BTN_RE.test(tid));
  const actName = isHelp ? "request_hint" : (d.action || "tap_option");
  if (isHelp) state._helpHintClickedAt = Date.now();
  recordUserAction(actName, {
    target,
    lesson_id: (state.currentLesson && state.currentLesson.id) || "",
    detail: isHelp && !blind && d.hint ? String(d.hint).slice(0, 48) : (d.prompt ? String(d.prompt).slice(0, 32) : ""),
  }, { immediate: isHelp });
  if (isHelp && !blind) {
    const bf = (state.blindMode && state.blindMode.active && Array.isArray(state.blindMode.forbidden)) ? state.blindMode.forbidden : [];
    const speech = String(d.hint || d.prompt || "").slice(0, 60);
    if (speech) {
      dispatchHelpHintToAgent(state, {
        detail: `孩子点了「${String(target || "听提示").slice(0, 12)}」`,
        speech,
        blindForbidden: bf,
        dedupe: true,
        isVoiceActive,
      });
    }
  }
}

export function handleHelpDemoSpeak(state, { text, blindActive, isVoiceActive, recordUserAction }) {
  if (!state || !state._helpHintClickedAt || (Date.now() - state._helpHintClickedAt) > 500) return false;
  if (typeof isVoiceActive === "function" && !isVoiceActive()) return false;
  state._helpHintClickedAt = 0;
  const bf = (state.blindMode && state.blindMode.active && Array.isArray(state.blindMode.forbidden)) ? state.blindMode.forbidden : [];
  const safeHint = blindActive ? "" : String(text || "").slice(0, 60);
  if (typeof recordUserAction === "function") {
    recordUserAction("request_hint", {
      target: "听提示",
      lesson_id: (state.currentLesson && state.currentLesson.id) || "",
      detail: safeHint.slice(0, 48),
    }, { immediate: true, syncSdk: false });
  }
  return dispatchHelpHintToAgent(state, {
    detail: "孩子点了听提示/读一遍",
    speech: safeHint || "请帮小朋友念一遍当前题目提示",
    blindForbidden: bf,
    dedupe: true,
    isVoiceActive,
  });
}

/**
 * 目标 #1064 方案 A：开启语音通话时，所有模板自动读题与页面播报严禁在页面直放本地音频，
 * 统一转为提示发给站点助手波波，由波波自主决定原样 [say] 朗读、换更生动的话说、或视语境不说。
 */
export function forwardTemplateSpeechToAgent(state, {
  text = "",
  lang = "zh-CN",
  blindActive = false,
  isAuto = false,
  essentialPrompt = false,
  userInitiated = false,
  isVoiceActive,
  recordUserAction,
} = {}) {
  if (!state) return false;
  if (typeof isVoiceActive === "function" && !isVoiceActive()) return false;
  const clean = String(text || "").replace(/\s+/g, " ").trim().slice(0, 140);
  if (!clean) return false;
  if (userInitiated) return false;
  if (userInitiated && state._helpHintClickedAt && (Date.now() - state._helpHintClickedAt) <= 500) {
    return handleHelpDemoSpeak(state, { text: clean, blindActive, isVoiceActive, recordUserAction });
  }
  const now = Date.now();
  const sig = `${(state.currentLesson && state.currentLesson.id) || ""}|${clean}`;
  if (state._lastTemplateSpeechFwdSig === sig && (now - (state._lastTemplateSpeechFwdAt || 0)) < 450) {
    return false;
  }
  state._lastTemplateSpeechFwdSig = sig;
  state._lastTemplateSpeechFwdAt = now;
  const isPrompt = !!(essentialPrompt || userInitiated);
  const lessonTitle = (state.currentLesson && state.currentLesson.title) || "";
  const isEn = /^en/i.test(String(lang || ""));
  const detail = blindActive
    ? "盲听题目请直接念出读音（勿写泄题字）"
    : (isPrompt ? (isEn ? "英文自动读题（可 [say] 念出/改说/不说）" : "自动读题（可 [say] 念出/改说/不说）") : "页面提示（可说/可不说）");
  if (!blindActive) {
    state.pendingSuggestedSpeech = clean.slice(0, 60);
  }
  if (!state.supaiSdk || state.supaiSdk.getState().status !== "connected") {
    return false;
  }
  const evOpts = {
    eventKind: isPrompt ? "template_read_aloud" : "template_speech",
    title: lessonTitle,
    detail,
    suggestedSpeech: clean,
    allowSilence: true,
    isPrompt,
    wakeAgent: false,
    blindForbidden: [],
  };
  if (typeof state.supaiSdk.reportTemplateSpeechEvent === "function") {
    state.supaiSdk.reportTemplateSpeechEvent(evOpts).catch(() => {});
  } else if (typeof state.supaiSdk.notifyMajorEvent === "function") {
    state.supaiSdk.notifyMajorEvent(evOpts).catch(() => {});
  }
  return true;
}
