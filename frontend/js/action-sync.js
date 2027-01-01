/**
 * 日常用户操作静默同步懒加载助手（目标 #993，首屏 0 字节开销）。
 * 负责紧凑页面上下文提取、盲听/家长私密脱敏、静默操作转发与「听提示」求助精准直推。
 */

// 目标 #1134：仅开放式 AI 创意剧场类模板在连麦自动开场时允许交由 AI 主持；常规关卡一律走 Layer 1 原生语音（0 大模型）
export const AI_HOSTED_INTRO_TEMPLATES = new Set(["ai_theater", "ai_roleplay_world", "ai_magic_studio"]);
const SHADOW_SECRET_RE = /(Bearer\s+\S+|supai_session=\S+|x-supai-token\S*|parent_token\S*|cookie\s*[:=]\S+)/i;

export function extractShadowProtectTerms(state, extraText = "") {
  if (!state || state.openLayer === "parent-lock-layer" || state.openLayer === "parent-layer") return [];
  const blind = !!(state.blindMode && state.blindMode.active);
  const bf = blind && Array.isArray(state.blindMode.forbidden)
    ? state.blindMode.forbidden.map((x) => String(x || "").toLowerCase()).filter(Boolean)
    : [];
  const rawList = [];
  const push = (v) => {
    if (Array.isArray(v)) { v.forEach(push); return; }
    if (typeof v !== "string") return;
    const clean = v.replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim();
    if (!clean || SHADOW_SECRET_RE.test(clean)) return;
    if (bf.length && bf.some((tok) => clean.toLowerCase().includes(tok))) return;
    rawList.push(clean);
  };
  const ts = state.templateState && typeof state.templateState === "object" ? state.templateState : null;
  if (ts && !blind) {
    push(ts.pinyin);
    push(ts.target);
    push(ts.word);
    push(ts.char || ts.glyph);
    push(ts.keywords);
    push(ts.prompt || ts.question);
  }
  const sc = state.stageContext && typeof state.stageContext === "object" ? state.stageContext : null;
  if (sc && !blind) {
    push(sc.target);
    push(sc.prompt);
  }
  if (state.currentLesson && !blind) {
    push(state.currentLesson.title);
    if (state.currentLesson.meta && Array.isArray(state.currentLesson.meta.knowledge_points)) {
      push(state.currentLesson.meta.knowledge_points.slice(0, 4));
    }
  }
  if (!blind) {
    push(state.lastReadPrompt);
    push(extraText);
  }
  const terms = [];
  const seen = new Set();
  for (const raw of rawList) {
    const parts = raw.length > 24 ? raw.split(/[，。！？、；：,\.!?;:\s]+/) : [raw];
    for (const part of parts) {
      const t = part.trim().slice(0, 24);
      if (t.length < 1 || seen.has(t)) continue;
      if (SHADOW_SECRET_RE.test(t) || (bf.length && bf.some((tok) => t.toLowerCase().includes(tok)))) continue;
      seen.add(t);
      terms.push(t);
      if (terms.length >= 12) return terms;
    }
  }
  return terms;
}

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
    const sc = state.stageContext && typeof state.stageContext === "object" ? state.stageContext : null;
    const pr = (ts && (ts.prompt || ts.question)) || (hs && hs.prompt) || (sc && sc.prompt) || "";
    if (pr) ctx.prompt = String(pr).replace(/\s+/g, " ").trim().slice(0, 48);
    if (hs && Array.isArray(hs.buttons) && hs.buttons.length) {
      const btns = hs.buttons
        .filter((b) => b && !b.disabled)
        .map((b) => String(b.text || b.testid || "").replace(/\s+/g, " ").trim().slice(0, 16))
        .filter(Boolean)
        .slice(0, 8);
      if (btns.length) ctx.visible_buttons = btns;
    } else if (Array.isArray(state.stageActions) && state.stageActions.length) {
      const btns = state.stageActions
        .filter((a) => a && !a.disabled && a.scope !== "shell")
        .map((a) => String(a.label || a.testid || a.action_id || "").replace(/\s+/g, " ").trim().slice(0, 16))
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
 * 目标 #1134（废除 #1064 方案 A）：常规关卡自动读题/点播全部归 Layer 1 原生语音直出（0 大模型），
 * 仅开放式 AI 创意剧场类模板（ai_theater / ai_roleplay_world / ai_magic_studio）连麦自动开场保留转发波波。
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
  const tpl = String((state.currentLesson && state.currentLesson.template) || (state.stage && state.stage.getState && state.stage.getState().template) || "").trim();
  if (!AI_HOSTED_INTRO_TEMPLATES.has(tpl)) return false;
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
