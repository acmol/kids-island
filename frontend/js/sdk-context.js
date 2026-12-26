/**
 * 启蒙岛站点 Agent 上下文极简 Push 构造器与重大事件建议话术格式化器（目标 #917）。
 * 严格白名单 + 优先级结构化裁剪（<=200 字符 / <=380 字节，100% 合法 JSON 零截断）+ 盲听/凭据脱敏。
 */

import { stripSayPrefix } from "./audio.js";

export const SDK_PUSH_MAX_CHARS = 200;
export const SDK_PUSH_MAX_BYTES = 380;
export const SUGGESTED_SPEECH_MAX_CHARS = 60;
export const MAJOR_EVENT_SUMMARY_MAX_CHARS = 120;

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
  advisory_hint: "站点提示",
};

function utf8Bytes(str) {
  try {
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(str).length;
  } catch (e) { /* ignore */ }
  return String(str || "").length * 2;
}

export function sanitizeContextText(raw, maxLen = 60) {
  if (raw == null) return "";
  const cleaned = stripSayPrefix(String(raw))
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(SENSITIVE_RE, "[已脱敏]")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleaned) return "";
  return cleaned.length <= maxLen ? cleaned : cleaned.slice(0, Math.max(1, maxLen - 1)) + "…";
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

  const hint = sanitizeContextText(src.suggested_speech || src.hint || "", 36);
  if (hint) out.hint = hint;

  if (stage === "companion") {
    const scene = cleanShortId(src.scene, 24);
    if (scene && scene !== "island") out.scene = scene;
  }

  const layer = normalizeLayerName(src.open_layer != null ? src.open_layer : src.layer);
  if (layer) out.layer = layer;

  if (src.rest_open === true || src.rest === true) out.rest = true;

  const vr = src.voice_route && typeof src.voice_route === "object" ? src.voice_route : null;
  const roundType = (vr && vr.active && vr.round_type)
    ? cleanShortId(vr.round_type, 24)
    : cleanShortId(src.speak_round, 24);
  if (roundType) out.speak_round = roundType;

  const ls = src.localSpeech && typeof src.localSpeech === "object" ? src.localSpeech : null;
  if (ls && ls.speaking === true) out.localSpeech = { speaking: true };

  if (fitsBudget(out, maxChars, maxBytes)) return out;

  for (const key of ["scene", "hint", "domain", "speak_round", "layer", "template"]) {
    if (key in out) {
      delete out[key];
      if (fitsBudget(out, maxChars, maxBytes)) return out;
    }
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
