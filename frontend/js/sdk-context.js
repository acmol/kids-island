/**
 * 启蒙岛站点 Agent 上下文极简 Push 构造器、日常操作静默同步格式化器与重大事件建议话术格式化器（目标 #917 / #993）。
 * 严格白名单 + 优先级结构化裁剪（<=200 字符 / <=380 字节，100% 合法 JSON 零截断）+ 盲听/凭据/家长层脱敏。
 * 目标 #1024：零静态依赖已打包入口模块（内建极轻 stripSayPrefix 纯函数），杜绝重复下载 /js/audio.js 与双实例化。
 */

/** 防御性剥离平台语音/对话协议残留的 [say] / 【say】 前缀标记（与 audio.js stripSayPrefix 同口径，零外部依赖）。 */
function _stripSayPrefix(raw) {
  if (typeof raw !== "string") return "";
  return raw
    .replace(/\r\n/g, "\n")
    .replace(/(?:^|\n)(?:[ \t]*[\[【]\s*say\s*[\]】][ \t]*)+/gi, (m) => (m.startsWith("\n") ? "\n" : ""))
    .trim();
}

export const SDK_PUSH_MAX_CHARS = 200;
export const SDK_PUSH_MAX_BYTES = 380;
export const SUGGESTED_SPEECH_MAX_CHARS = 60;
export const MAJOR_EVENT_SUMMARY_MAX_CHARS = 120;
export const USER_ACTION_SUMMARY_MAX_CHARS = 180;

export const SDK_PUSH_FORBIDDEN_KEYS = Object.freeze([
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
]);

const SENSITIVE_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/gi;

const EVENT_LABELS = {
  lesson_intro: "切换关卡",
  stage_changed: "切换关卡",
  lesson_completed: "通关鼓励",
  stage_wrong: "卡关提醒",
  eyecare_reached: "护眼休息",
  parent_note: "家长叮嘱",
  user_help_hint: "听提示求助",
  template_read_aloud: "游戏读题提示",
  template_speech: "游戏播报提示",
  advisory_hint: "站点提示",
};

const ACTION_LABELS = {
  go_home: "回首页",
  open_lesson: "选课进关",
  stage_show: "切舞台",
  layer_open: "开面板",
  layer_close: "关面板",
  tap_option: "点选项",
  click_control: "点按钮",
  request_hint: "听提示",
  stage_wrong: "答错",
  lesson_result: "结算",
  game_finished: "通关",
  game_progress: "答题进度",
  replay_lesson: "重玩",
  daily_quest_reroll: "换一换",
  daily_quest_chest: "开宝箱",
  companion_tap: "点波波",
  eyecare_open: "护眼休息",
  eyecare_close: "结束休息",
  voice_call_on: "开启通话",
  voice_call_off: "关闭通话",
  stage_state_update: "页面更新",
};

function utf8Bytes(str) {
  try {
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(str).length;
  } catch (e) { /* ignore */ }
  return String(str || "").length * 2;
}

export function sanitizeContextText(raw, maxLen = 60) {
  if (raw == null) return "";
  const cleaned = _stripSayPrefix(String(raw))
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(SENSITIVE_RE, "[已脱敏]")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleaned) return "";
  return cleaned.length <= maxLen ? cleaned : cleaned.slice(0, Math.max(1, maxLen - 1)) + "…";
}

function redactBlindText(text, blindForbidden, fallback = "[盲听项]") {
  if (!text || !Array.isArray(blindForbidden) || !blindForbidden.length) return text;
  const low = text.toLowerCase();
  if (blindForbidden.some((tok) => tok && low.includes(String(tok).toLowerCase()))) {
    return fallback;
  }
  return text;
}

function cleanShortId(raw, maxLen = 48) {
  if (raw == null) return "";
  return String(raw).trim().replace(/[\u0000-\u001f\u007f\s]/g, "").slice(0, maxLen);
}

export function normalizeLayerName(rawLayer) {
  if (!rawLayer) return null;
  const s = String(rawLayer).trim();
  if (!s) return null;
  if (s === "parent-lock-layer" || s === "parent-layer" || s === "parent_private") return "parent_private";
  return s.replace(/-layer$/, "").slice(0, 24) || null;
}

function fitsBudget(obj, maxChars, maxBytes) {
  const s = JSON.stringify(obj);
  return s.length <= maxChars && utf8Bytes(s) <= maxBytes;
}

function _extractStageBtns(src) {
  const list = src && src.interactive_actions;
  return Array.isArray(list) ? list.filter((a) => a && !a.disabled && a.scope !== "shell") : [];
}

function _shrinkSnapshotFields(obj, maxChars, maxBytes) {
  if (typeof obj.q === "string" && obj.q.length > 14) {
    obj.q = obj.q.slice(0, 14);
    if (fitsBudget(obj, maxChars, maxBytes)) return true;
  }
  const b = obj.btns;
  if (Array.isArray(b) && b.length > 2) {
    b.splice(2);
    for (let i = 0; i < b.length; i += 1) b[i] = String(b[i]).slice(0, 6);
    if (fitsBudget(obj, maxChars, maxBytes)) return true;
  }
  return false;
}

export function buildSdkPushSnapshot(raw = {}, { maxChars = SDK_PUSH_MAX_CHARS, maxBytes = SDK_PUSH_MAX_BYTES } = {}) {
  const src = raw && typeof raw === "object" ? raw : {};
  const stage = cleanShortId(src.stage_kind || src.stage || "companion", 24) || "companion";
  const out = { stage };

  const lessonId = cleanShortId(src.lesson_id, 48);
  if (lessonId) out.lesson_id = lessonId;

  const lessonTitle = sanitizeContextText(src.lesson_title || src.title || "", 24);
  if (lessonTitle) out.lesson_title = lessonTitle;

  const tpl = cleanShortId(src.template, 32);
  if (tpl) out.template = tpl;

  const domain = cleanShortId(src.domain, 24);
  if (domain) out.domain = domain;

  const layer = normalizeLayerName(src.open_layer != null ? src.open_layer : src.layer);
  if (layer) out.layer = layer;
  const isParentPrivate = layer === "parent_private";

  const hint = isParentPrivate ? "" : sanitizeContextText(src.suggested_speech || src.hint || "", 36);
  if (hint) out.hint = hint;

  if (stage === "companion") {
    const scene = cleanShortId(src.scene, 24);
    if (scene && scene !== "island") out.scene = scene;
  }

  if (src.rest_open === true || src.rest === true) out.rest = true;

  const vr = src.voice_route && typeof src.voice_route === "object" ? src.voice_route : null;
  const roundType = (vr && vr.active && vr.round_type)
    ? cleanShortId(vr.round_type, 24)
    : cleanShortId(src.speak_round, 24);
  if (roundType) out.speak_round = roundType;

  const ls = src.localSpeech && typeof src.localSpeech === "object" ? src.localSpeech : null;
  if (ls && ls.speaking === true) {
    const lsText = isParentPrivate ? "" : sanitizeContextText(ls.text || ls.currentText || "", 28);
    out.localSpeech = lsText
      ? { speaking: true, text: lsText, ...(Number.isFinite(Number(ls.ts)) ? { ts: Number(ls.ts) } : {}) }
      : { speaking: true };
  }

  // 目标 #993 / #1134：无时间戳低优先级实时页面上下文指针（家长私密层严格省略，超 200 字符预算最先自动裁剪）
  if (!isParentPrivate) {
    const act = sanitizeContextText(src.last_user_action || src.act || "", 24);
    if (act) out.act = act;
    const pc = src.page_context && typeof src.page_context === "object" ? src.page_context : null;
    const sc = src.stage_context && typeof src.stage_context === "object" ? src.stage_context : null;
    const fallbackStageBtns = _extractStageBtns(src);
    if (!(pc && pc.blind)) {
      const q = sanitizeContextText((pc && pc.prompt) || (sc && sc.prompt) || src.last_read_prompt || "", 28);
      if (q) out.q = q;
      const rawBtns = (pc && Array.isArray(pc.visible_buttons) && pc.visible_buttons.length)
        ? pc.visible_buttons
        : (fallbackStageBtns.length
          ? fallbackStageBtns
          : (stage === "companion" && pc && Array.isArray(pc.recommendations)
            ? pc.recommendations
            : (stage === "companion" && Array.isArray(src.dq) ? src.dq : [])));
      if (rawBtns.length) {
        const compactBtns = rawBtns
          .map((b) => sanitizeContextText(typeof b === "string" ? b : (b && (b.text || b.title || b.label || b.lesson_id || "")), 10))
          .filter(Boolean)
          .slice(0, 4);
        if (compactBtns.length) out.btns = compactBtns;
      }
    }
    if (Array.isArray(src.shadowProtectTerms) && src.shadowProtectTerms.length && !(pc && pc.blind)) {
      const compactTerms = src.shadowProtectTerms
        .map((t) => sanitizeContextText(t, 12))
        .filter(Boolean)
        .slice(0, 5);
      if (compactTerms.length) out.shadowProtectTerms = compactTerms;
    }
  }

  if (fitsBudget(out, maxChars, maxBytes)) return out;
  if (_shrinkSnapshotFields(out, maxChars, maxBytes)) return out;

  for (const key of ["shadowProtectTerms", "scene", "act", "hint", "q", "btns", "domain", "speak_round", "layer", "template"]) {
    if (key in out) {
      delete out[key];
      if (fitsBudget(out, maxChars, maxBytes)) return out;
    }
  }
  if (out.localSpeech && (out.localSpeech.text || out.localSpeech.ts != null)) {
    out.localSpeech = { speaking: true };
    if (fitsBudget(out, maxChars, maxBytes)) return out;
  }

  if (out.lesson_title) {
    for (const lim of [12, 6]) {
      out.lesson_title = sanitizeContextText(out.lesson_title, lim);
      if (fitsBudget(out, maxChars, maxBytes)) return out;
    }
    delete out.lesson_title;
    if (fitsBudget(out, maxChars, maxBytes)) return out;
  }

  if ("rest" in out) {
    delete out.rest;
    if (fitsBudget(out, maxChars, maxBytes)) return out;
  }

  if (out.lesson_id && out.lesson_id.length > 24) {
    out.lesson_id = out.lesson_id.slice(0, 24);
    if (fitsBudget(out, maxChars, maxBytes)) return out;
  }

  for (const key of ["lesson_id", "localSpeech"]) {
    if (key in out) {
      delete out[key];
      if (fitsBudget(out, maxChars, maxBytes)) return out;
    }
  }

  return { stage };
}

export function sdkSnapshotSignature(snap) {
  if (!snap || typeof snap !== "object") return "{}";
  const ordered = {};
  for (const k of Object.keys(snap).sort()) ordered[k] = snap[k];
  return JSON.stringify(ordered);
}

export function normalizeUserAction(action, info = {}, { blindForbidden = [], isParentPrivate = false } = {}) {
  const act = cleanShortId(action || (info && info.action) || "unknown", 32) || "unknown";
  const ts = info && Number.isFinite(Number(info.ts)) ? Math.round(Number(info.ts)) : Math.round(Date.now() / 1000);
  const rawTarget = info && info.target != null ? info.target : "";
  const rawLesson = info && info.lesson_id != null ? info.lesson_id : "";
  const rawDetail = info && info.detail != null ? info.detail : "";
  const targetNorm = isParentPrivate
    ? "parent_private"
    : redactBlindText(sanitizeContextText(rawTarget, 32), blindForbidden, "[盲听项]");
  const detailNorm = isParentPrivate
    ? ""
    : redactBlindText(sanitizeContextText(rawDetail, 48), blindForbidden, "");
  const out = { ts, action: act };
  if (targetNorm) out.target = targetNorm;
  const lid = cleanShortId(rawLesson, 48);
  if (lid) out.lesson_id = lid;
  if (detailNorm) out.detail = detailNorm;
  if (info && Number(info.repeat) > 1) out.repeat = Math.min(99, Math.round(Number(info.repeat)));
  return out;
}

export function formatUserActionSyncSummary(
  actionsBatch = [],
  pageState = {},
  { blindForbidden = [], maxChars = USER_ACTION_SUMMARY_MAX_CHARS } = {},
) {
  const ps = pageState && typeof pageState === "object" ? pageState : {};
  const layer = normalizeLayerName(ps.open_layer != null ? ps.open_layer : ps.layer);
  const isParentPrivate = layer === "parent_private";

  const list = Array.isArray(actionsBatch) ? actionsBatch : (actionsBatch ? [actionsBatch] : []);
  const actTokens = [];
  for (const raw of list.slice(-4)) {
    const item = normalizeUserAction(raw && raw.action, raw || {}, { blindForbidden, isParentPrivate });
    const label = ACTION_LABELS[item.action] || item.action;
    let tok = item.target ? `${label}:${item.target}` : label;
    if (item.detail && !isParentPrivate) tok += `(${item.detail.slice(0, 16)})`;
    if (item.repeat && item.repeat > 1) tok += `×${item.repeat}`;
    actTokens.push(tok);
  }
  const head = `【操作同步·静默可不说】${actTokens.join("→") || "页面状态更新"}`;
  const parts = [head];

  const lessonTitle = sanitizeContextText(ps.lesson_title || "", 18);
  const stageKind = cleanShortId(ps.stage_kind || ps.stage || "", 16);
  if (lessonTitle) parts.push(`关:${lessonTitle}`);
  else if (stageKind === "companion") parts.push("页:首页");
  if (layer) parts.push(`层:${layer}`);

  if (!isParentPrivate) {
    const prompt = redactBlindText(sanitizeContextText(ps.prompt || "", 26), blindForbidden, "");
    if (prompt) parts.push(`题:${prompt}`);
    const btns = Array.isArray(ps.visible_buttons) && ps.visible_buttons.length
      ? ps.visible_buttons
      : (Array.isArray(ps.recommendations) ? ps.recommendations : []);
    if (btns.length) {
      const btnLabels = btns
        .map((b) => redactBlindText(sanitizeContextText(typeof b === "string" ? b : (b && (b.text || b.title || "")), 10), blindForbidden, ""))
        .filter(Boolean)
        .slice(0, 4);
      if (btnLabels.length) parts.push(`可见:${btnLabels.join("/")}`);
    }
  }

  let text = parts.join("｜");
  if (text.length > maxChars) {
    text = text.slice(0, Math.max(1, maxChars - 1)) + "…";
  }
  return text;
}

export function buildSilentActionPayload(
  actionsBatch = [],
  pageState = {},
  { blindForbidden = [] } = {},
) {
  const ps = pageState && typeof pageState === "object" ? pageState : {};
  const layer = normalizeLayerName(ps.open_layer != null ? ps.open_layer : ps.layer);
  const isParentPrivate = layer === "parent_private";
  const actions = (Array.isArray(actionsBatch) ? actionsBatch : [actionsBatch])
    .filter(Boolean)
    .slice(-6)
    .map((a) => normalizeUserAction(a && a.action, a || {}, { blindForbidden, isParentPrivate }));

  const compactPage = {
    stage: cleanShortId(ps.stage_kind || ps.stage || "companion", 24) || "companion",
  };
  if (ps.lesson_id) compactPage.lesson_id = cleanShortId(ps.lesson_id, 48);
  if (ps.lesson_title) compactPage.lesson_title = sanitizeContextText(ps.lesson_title, 24);
  if (ps.template) compactPage.template = cleanShortId(ps.template, 32);
  if (layer) compactPage.layer = layer;
  if (!isParentPrivate) {
    const prompt = redactBlindText(sanitizeContextText(ps.prompt || "", 48), blindForbidden, "");
    if (prompt) compactPage.prompt = prompt;
    if (Array.isArray(ps.visible_buttons) && ps.visible_buttons.length) {
      compactPage.visible_buttons = ps.visible_buttons
        .map((b) => redactBlindText(sanitizeContextText(typeof b === "string" ? b : (b && (b.text || b.testid || "")), 16), blindForbidden, ""))
        .filter(Boolean)
        .slice(0, 8);
    }
    if (Array.isArray(ps.recommendations) && ps.recommendations.length) {
      compactPage.recommendations = ps.recommendations
        .map((r) => sanitizeContextText(typeof r === "string" ? r : (r && (r.title || r.lesson_id || "")), 18))
        .filter(Boolean)
        .slice(0, 3);
    }
  }

  return {
    kind: "user_action",
    silent: true,
    allow_silence: true,
    force_speech: false,
    actions,
    page_state: compactPage,
    summary: formatUserActionSyncSummary(actions, ps, { blindForbidden }),
  };
}

export function queueUserAction(bridge, ev = {}, pageCtx = {}, opts = {}) {
  if (!bridge._canOutboundToAgent()) {
    bridge.state.blockedOutboundCount += 1;
    bridge.state.userActionDroppedOffCount = (bridge.state.userActionDroppedOffCount || 0) + 1;
    bridge.state.lastBlockedReason = "voice_call_off";
    return Promise.resolve({ ok: false, delivered: false, blocked: true, reason: "voice_call_off" });
  }
  if (!bridge.sdk || bridge.state.status !== "connected") {
    return Promise.resolve({ ok: false, delivered: false, reason: "sdk_not_connected" });
  }
  if (!bridge._actQ) bridge._actQ = [];
  const e = ev && typeof ev === "object" ? ev : { action: String(ev || "tap_option") };
  const it = {
    ts: e.ts || Math.round(Date.now() / 1000),
    action: String(e.action || "tap_option").slice(0, 32),
    target: String(e.target || "").slice(0, 32),
    lesson_id: String(e.lesson_id || "").slice(0, 48),
    detail: String(e.detail || "").slice(0, 48),
    repeat: e.repeat || 1,
  };
  const p = bridge._actQ[bridge._actQ.length - 1];
  if (p && p.action === it.action && p.target === it.target && p.lesson_id === it.lesson_id) {
    p.ts = it.ts;
    p.repeat = Math.min(99, (p.repeat || 1) + 1);
    if (it.detail) p.detail = it.detail;
  } else {
    bridge._actQ.push(it);
    if (bridge._actQ.length > 6) bridge._actQ.shift();
  }
  const ep = bridge._voiceEpoch;
  const ms = opts && opts.immediate ? 0 : Math.max(0, Number(opts && opts.debounceMs) || 350);
  if (bridge._actT) { clearTimeout(bridge._actT); bridge._actT = null; }
  if (!ms) return deliverSilentUserAction(bridge, ep, pageCtx, opts || {});
  bridge._actT = setTimeout(() => {
    bridge._actT = null;
    deliverSilentUserAction(bridge, ep, pageCtx, opts || {}).catch(() => {});
  }, ms);
  return Promise.resolve({ ok: true, queued: true, batchSize: bridge._actQ.length });
}

export async function deliverSilentUserAction(bridge, ep, pageContext, { blindForbidden = [] } = {}) {
  const batch = bridge._actQ ? bridge._actQ.splice(0) : [];
  if (!batch.length) return { ok: true, delivered: false, reason: "empty_batch" };
  const deny = (r) => {
    bridge.state.blockedOutboundCount += 1;
    bridge.state.userActionDroppedOffCount = (bridge.state.userActionDroppedOffCount || 0) + 1;
    bridge.state.lastBlockedReason = r;
    return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
  };
  if (ep !== bridge._voiceEpoch || !bridge._canOutboundToAgent()) return deny("voice_call_off");
  if (!bridge.sdk || bridge.state.status !== "connected") return { ok: false, delivered: false, reason: "sdk_not_connected" };
  let rawSnap = {};
  try { rawSnap = bridge.getSnapshot ? (bridge.getSnapshot() || {}) : {}; } catch (e) {}
  const merged = { ...(rawSnap || {}), ...(pageContext && typeof pageContext === "object" ? pageContext : {}) };
  const payload = buildSilentActionPayload(batch, merged, { blindForbidden });
  const sig = `${payload.summary}|${payload.page_state.stage}|${payload.page_state.lesson_id || ""}`;
  const now = Date.now();
  if (sig && sig === bridge._lastActSig && (now - (bridge._lastActAt || 0)) < 600) {
    bridge.state.dedupedPushCount += 1;
    return { ok: true, delivered: false, deduped: true, summary: payload.summary };
  }
  bridge._lastActSig = sig;
  bridge._lastActAt = now;
  try {
    const summaryText = String(payload.summary || "操作同步");
    try {
      Object.defineProperty(payload, "toString", { value: () => summaryText, enumerable: false, configurable: true });
      Object.defineProperty(payload, "valueOf", { value: () => summaryText, enumerable: false, configurable: true });
    } catch (eDef) {}
    const ch = ["reportUserAction", "reportEvent", "pushContextEvent"].find((k) => typeof bridge.sdk[k] === "function");
    bridge.state.sdkActionChannel = ch || "pushState";
    const res = ch
      ? await bridge.sdk[ch](payload, summaryText)
      : await bridge.sdk.pushState({ notifyAgent: false, silent: true, eventType: "user_action", summary: summaryText, actionEvent: payload });
    const compact = bridge.getCompactSnapshot();
    bridge._lastPushedSig = sdkSnapshotSignature(compact);
    bridge.state.pushCount += 1;
    bridge.state.userActionSyncCount = (bridge.state.userActionSyncCount || 0) + 1;
    bridge.state.lastUserActionSummary = payload.summary;
    return { ok: true, delivered: true, silent: true, channel: bridge.state.sdkActionChannel, payload, res };
  } catch (e) {
    return { ok: false, delivered: false, reason: "sync_failed" };
  }
}

export function formatMajorEventSummary({
  eventKind = "advisory_hint",
  title = "",
  detail = "",
  suggestedSpeech = "",
  allowSilence = true,
  blindForbidden = [],
  maxChars = MAJOR_EVENT_SUMMARY_MAX_CHARS,
} = {}) {
  const label = EVENT_LABELS[eventKind] || EVENT_LABELS.advisory_hint;
  const cleanTitle = sanitizeContextText(title, 20);
  const cleanDetail = sanitizeContextText(detail, 28);
  let cleanSpeech = sanitizeContextText(suggestedSpeech, SUGGESTED_SPEECH_MAX_CHARS);

  if (cleanSpeech && Array.isArray(blindForbidden) && blindForbidden.length > 0) {
    const low = cleanSpeech.toLowerCase();
    if (blindForbidden.some((tok) => tok && low.includes(String(tok).toLowerCase()))) {
      cleanSpeech = "请引导小朋友认真听题再选择";
    }
  }

  const head = cleanTitle ? `【${label}】${cleanTitle}` : `【${label}】`;
  const parts = cleanDetail ? [head, cleanDetail] : [head];
  const silenceTag = allowSilence ? "（可沉默）" : "";

  if (cleanSpeech) {
    const prefix = `${parts.join("｜")}｜建议话术：`;
    const remain = maxChars - prefix.length - silenceTag.length;
    if (remain >= 6) {
      const fitted = cleanSpeech.length > remain ? cleanSpeech.slice(0, Math.max(1, remain - 1)) + "…" : cleanSpeech;
      return `${prefix}${fitted}${silenceTag}`;
    }
  }

  const base = `${parts.join("｜")}${silenceTag}`;
  return base.length <= maxChars ? base : base.slice(0, Math.max(1, maxChars - 1)) + "…";
}

export async function sendMajorEvent(bridge, opts = {}) {
  const epoch = bridge._voiceEpoch;
  const wake = opts.wakeAgent !== false;
  const summary = formatMajorEventSummary(opts);
  const now = Date.now();
  const sig = `${opts.eventKind || ""}:${wake ? 1 : 0}:${summary}`;
  if (sig === bridge._lastMajorEventSig && (now - bridge._lastMajorEventAt) < 1500) {
    bridge.state.dedupedPushCount += 1;
    return { ok: true, delivered: false, deduped: true, summary };
  }
  bridge._lastMajorEventSig = sig;
  bridge._lastMajorEventAt = now;
  if (epoch !== bridge._voiceEpoch || !bridge._canOutboundToAgent()) {
    bridge.state.blockedOutboundCount += 1;
    bridge.state.lastBlockedReason = "voice_call_off_mid_async";
    return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
  }
  const res = await bridge.pushState({ notifyAgent: wake, summary, force: true });
  if (res) {
    bridge.state.majorEventCount += 1;
    bridge.state.lastMajorEvent = summary;
    return { ok: true, delivered: true, wakeAgent: wake, summary, res };
  }
  return { ok: false, delivered: false, reason: "push_failed", summary };
}

export async function sendTemplateSpeechEvent(bridge, opts = {}) {
  const epoch = bridge._voiceEpoch;
  if (epoch !== bridge._voiceEpoch || !bridge._canOutboundToAgent()) {
    bridge.state.blockedOutboundCount += 1;
    bridge.state.lastBlockedReason = "voice_call_off_mid_async";
    return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
  }
  const summary = formatMajorEventSummary(opts);
  const speechText = String(opts.suggestedSpeech || "").trim().slice(0, 140);
  if (typeof bridge.sdk.reportEvent === "function") {
    const rawType = String(opts.eventKind || "template_read_aloud").replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 48);
    const eventType = /^[A-Za-z]/.test(rawType) ? rawType : `ev_${rawType.slice(0, 45)}`;
    const dkPrefix = eventType.slice(0, 32) || "tpl";
    const hashSrc = `${eventType}|${speechText}`;
    let h1 = 0x811c9dc5;
    let h2 = 0x9e3779b9;
    for (let i = 0; i < hashSrc.length; i += 1) {
      const c = hashSrc.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 0x01000193);
      h2 = Math.imul(h2 ^ (c + i), 0x85ebca6b);
    }
    const dedupeKey = `${dkPrefix}:${(h1 >>> 0).toString(16).padStart(8, "0")}${(h2 >>> 0).toString(16).padStart(8, "0")}`;
    try {
      const res = await bridge.sdk.reportEvent({
        eventType,
        summary,
        urgency: opts.isPrompt ? "normal" : "low",
        dedupeKey,
        speechIntent: {
          text: speechText,
          mode: opts.isPrompt ? "encourage" : "optional",
          suppressLocalSpeech: true,
          allowInterrupt: true,
        },
      });
      bridge.state.majorEventCount += 1;
      bridge.state.lastMajorEvent = summary;
      return { ok: true, delivered: true, channel: "reportEvent", eventType, dedupeKey, summary, res };
    } catch (e) {
      const st = e && e.status ? Number(e.status) : null;
      const msg = sanitizeContextText((e && e.message) || "report_event_failed", 120);
      console.warn("[kids-island][assistant-diag] report_event_failed", { status: st, eventType, dedupeKey, message: msg });
    }
  }
  return bridge.notifyMajorEvent({ ...opts, wakeAgent: false });
}
