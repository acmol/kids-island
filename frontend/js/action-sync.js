/**
 * 日常用户操作静默同步懒加载助手（目标 #993，首屏 0 字节开销）。
 * 负责紧凑页面上下文提取、盲听/家长私密脱敏与「听提示/读一遍」高语义求助直推。
 */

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
  const actName = d.action || "tap_option";
  const isHelp = !!(d.help || actName === "request_hint");
  recordUserAction(actName, {
    target: d.target || d.testid || "",
    lesson_id: (state.currentLesson && state.currentLesson.id) || "",
    detail: isHelp && !blind && d.hint ? String(d.hint).slice(0, 48) : (d.prompt ? String(d.prompt).slice(0, 32) : ""),
  }, { immediate: isHelp });
  if (isHelp && !blind) {
    const bf = (state.blindMode && state.blindMode.active && Array.isArray(state.blindMode.forbidden)) ? state.blindMode.forbidden : [];
    dispatchHelpHintToAgent(state, {
      detail: `孩子点了「${String(d.target || "听提示").slice(0, 12)}」`,
      speech: String(d.hint || d.prompt || "").slice(0, 60),
      blindForbidden: bf,
      dedupe: true,
      isVoiceActive,
    });
  }
}
