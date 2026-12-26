/**
 * 同路平台 #699 通用 AI 浏览器 SDK（/_supai/sdk.js）适配桥。
 *
 * 1. 在同路托管域名（或测试注入 window.SupaiSiteSDK / window.__kidsEnableSupaiSdk）上自动加载 /_supai/sdk.js；
 *    本地 127.0.0.1 / 离线环境不触发无意义 404，零报错降级回本地适配层。
 * 2. 获批后自动初始化每用户专属常驻 Agent 会话（POST /_supai/agent/session）、上报 <8KB 脱敏状态、
 *    接收 site_agent_control / site_agent_screenshot / site_agent_inject_js 指令，并驱动默认常开语音通话。
 * 3. 注册白名单站点动作（open_lesson / open_level / navigate_stage / stage_command / remix_lesson / add_level / voice_answer），
 *    供专属 Agent 或隔离沙箱 JS 安全调用，严禁泄露家长锁与敏感凭据。
 */

import { stripJargonForUser } from "./assistant-status.js";
import {
  buildSdkPushSnapshot,
  formatMajorEventSummary,
  MAJOR_EVENT_SUMMARY_MAX_CHARS,
  sdkSnapshotSignature,
} from "./sdk-context.js";

const CONNECTED_VOICE_STATES = new Set(["listening", "connected", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);
const SENSITIVE_DIAG_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/gi;

function sanitizeDiagDetail(raw, maxLen = 200) {
  return String(raw || "").replace(SENSITIVE_DIAG_RE, "[已脱敏]").trim().slice(0, maxLen);
}

function detectAndroidWebView() {
  try {
    const ua = (typeof navigator !== "undefined" && navigator && navigator.userAgent) ? String(navigator.userAgent) : "";
    return /Android/i.test(ua) && (/\bwv\b/i.test(ua) || /SupaiApp\//i.test(ua));
  } catch (e) {
    return false;
  }
}

function getVoiceDiagThresholds() {
  const cfg = (typeof window !== "undefined" && window.__kidsVoiceDiagConfig && typeof window.__kidsVoiceDiagConfig === "object")
    ? window.__kidsVoiceDiagConfig
    : {};
  return {
    connectWarnMs: Math.max(200, Number(cfg.connectWarnMs) || 5000),
    uplinkZeroWarnMs: Math.max(200, Number(cfg.uplinkZeroWarnMs) || 3500),
    pollMs: Math.max(100, Number(cfg.pollMs) || 500),
  };
}

export function isSdkVoiceConnectedState(stateName) {
  return CONNECTED_VOICE_STATES.has(String(stateName || "").toLowerCase());
}

export function extractSdkSpeakerFlags(vs) {
  const s = vs && typeof vs === "object" ? vs : {};
  const stateName = String(s.state || "off").toLowerCase();
  const aiSpeaking = stateName === "speaking" || !!s.aiSpeaking || !!s.assistantSpeaking;
  const userSpeaking = (
    stateName === "user_speaking"
    || stateName === "user-speaking"
    || !!s.userSpeaking
    || !!s.user_speaking
    || !!s.vadActive
    || !!s.interruptLocalSpeech
  );
  return { stateName, aiSpeaking, userSpeaking };
}

export function classifySdkVoiceError(source) {
  const src = source && typeof source === "object" ? source : { message: source != null ? String(source) : "" };
  const name = String(src.name || src.errorCode || src.code || "").trim();
  const rawDetail = sanitizeDiagDetail(src.detail || src.error || src.message || "", 160);
  const low = `${name} ${rawDetail}`.toLowerCase();

  const isPolicy = low.includes("permissions policy") || low.includes("policy-blocked") || low.includes("policy");
  const isDenied =
    name === "NotAllowedError" ||
    name === "PermissionDeniedError" ||
    name === "SecurityError" ||
    low.includes("notallowed") ||
    low.includes("permission denied") ||
    low.includes("denied") ||
    rawDetail.includes("拒绝") ||
    rawDetail.includes("未授权") ||
    rawDetail.includes("麦克风权限");
  const isNoDevice =
    name === "NotFoundError" ||
    name === "DevicesNotFoundError" ||
    low.includes("notfound") ||
    low.includes("no device") ||
    rawDetail.includes("未检测到麦克风");
  const micError = !!(
    src.micError ||
    isPolicy ||
    isDenied ||
    isNoDevice ||
    name === "NotReadableError" ||
    name === "TrackStartError" ||
    low.includes("microphone") ||
    low.includes("getusermedia") ||
    rawDetail.includes("麦克风")
  );

  let code = "connect-failed";
  let friendly = "没连上小助手，点我重试";
  if (isPolicy) {
    code = "policy-blocked";
    friendly = "麦克风权限被限制了，请检查站点权限后重试";
  } else if (isDenied) {
    code = "denied";
    friendly = "需要允许麦克风权限才能说话，请在浏览器点允许后重试";
  } else if (isNoDevice) {
    code = "no-device";
    friendly = "没有找到可用麦克风，请检查设备后重试";
  } else if (micError) {
    code = "mic-error";
    friendly = "麦克风没打开成功，请检查权限或设备后重试";
  }

  const hasCjk = /[\u4e00-\u9fff]/.test(rawDetail);
  const cleanedDetail = hasCjk ? stripJargonForUser(rawDetail, friendly) : friendly;
  const detail = cleanedDetail || friendly;

  return {
    code,
    micError,
    message: friendly,
    detail,
    rawDetail,
  };
}

// 内联轻量能力探测，避免首屏静态 import 28KB 的 speak-voice-router.js（目标 #737 按需懒加载）
export function detectUplinkPauseCapability(sdk) {
  const hasWinSupai = typeof window !== "undefined" && window.supai && typeof window.supai.setUplinkPaused === "function";
  if (sdk && typeof sdk === "object") {
    if (typeof sdk.setUplinkPaused === "function") {
      return {
        method: "setUplinkPaused",
        supported: true,
        apply: (paused, reason) => { sdk.setUplinkPaused(!!paused, reason); return true; },
        isPaused: () => (typeof sdk.isUplinkPaused === "function" ? !!sdk.isUplinkPaused() : null),
      };
    }
    if (typeof sdk.setMicPaused === "function") {
      return {
        method: "setMicPaused",
        supported: true,
        apply: (paused, reason) => { sdk.setMicPaused(!!paused, reason); return true; },
        isPaused: () => (typeof sdk.isUplinkPaused === "function" ? !!sdk.isUplinkPaused() : null),
      };
    }
    if (typeof sdk.pauseUplink === "function") {
      return {
        method: "pauseUplink",
        supported: true,
        apply: (paused) => {
          if (paused) sdk.pauseUplink(true);
          else if (typeof sdk.resumeUplink === "function") sdk.resumeUplink();
          else sdk.pauseUplink(false);
          return true;
        },
        isPaused: () => null,
      };
    }
    if (typeof sdk.setMuted === "function") {
      return {
        method: "setMuted",
        supported: true,
        apply: (paused) => { sdk.setMuted(!!paused); return true; },
        isPaused: () => null,
      };
    }
  }
  if (hasWinSupai) {
    return {
      method: "window.supai.setUplinkPaused",
      supported: true,
      apply: (paused, reason) => { window.supai.setUplinkPaused(!!paused, reason); return true; },
      isPaused: () => (window.supai.voice && typeof window.supai.voice.isUplinkPaused === "function"
        ? !!window.supai.voice.isUplinkPaused()
        : null),
    };
  }
  return { method: "none", supported: false, apply: () => false, isPaused: () => null };
}

/**
 * 常驻轻量上行麦引用计数门控（目标 #745）：
 * 统一协调 speak_quest 单通道分流（"speak_quest"）与网页教学/盲听播报防回声（"web_tts"）。
 * 每次 acquire/release/reconcile 均对照真实 SDK 状态校准，彻底根除 _lastAppliedPaused 假锁死与懒加载空窗。
 */
export class UplinkGate {
  constructor({ isVoiceCallActive, applyUplinkPause, isActuallyPaused, onStateChange } = {}) {
    this.isVoiceCallActive = isVoiceCallActive || (() => false);
    this.applyUplinkPause = applyUplinkPause || (() => ({ ok: false, method: "none", sdkApplied: false }));
    this.isActuallyPaused = isActuallyPaused || (() => null);
    this.onStateChange = onStateChange || (() => {});
    this.reasons = new Set();
    this.paused = false;
    this.sdkApplied = false;
    this.method = "none";
    this.pauseCount = 0;
    this.resumeCount = 0;
    this.reconcileFixes = 0;
    this.lastReason = "";
    this._syncing = false;
  }

  acquire(reason, detail = "") {
    if (!reason) return this.getState();
    this.reasons.add(String(reason));
    this.reconcile(detail || `acquire:${reason}`);
    return this.getState();
  }

  release(reason, detail = "") {
    if (!reason) return this.getState();
    this.reasons.delete(String(reason));
    this.reconcile(detail || `release:${reason}`);
    return this.getState();
  }

  has(reason) {
    return this.reasons.has(String(reason));
  }

  reconcile(trigger = "sync") {
    if (this._syncing) return this.getState();
    this._syncing = true;
    try {
      const shouldPause = this.reasons.size > 0;
      const callActive = !!this.isVoiceCallActive();
      const actual = this.isActuallyPaused();

      if (shouldPause) {
        if (callActive) {
          const needsApply = !this.paused || !this.sdkApplied || actual === false;
          if (needsApply) {
            const wasFixing = this.paused && (actual === false || !this.sdkApplied);
            const res = this.applyUplinkPause(true, trigger) || {};
            if (res.method && res.method !== "none") this.method = res.method;
            this.paused = true;
            this.sdkApplied = res.sdkApplied !== undefined ? !!res.sdkApplied : !!res.ok;
            this.lastReason = String(trigger || "");
            if (wasFixing) this.reconcileFixes += 1;
            else this.pauseCount += 1;
            console.info("[kids-island][uplink-gate] paused", {
              trigger,
              reasons: Array.from(this.reasons),
              method: this.method,
              sdkApplied: this.sdkApplied,
              reconcileFix: wasFixing,
            });
          }
        } else {
          // 通话尚未连上：清除已应用标记，待通话连接回调 reconcile 时立即补暂停
          this.paused = false;
          this.sdkApplied = false;
        }
      } else if (this.paused || this.sdkApplied || actual === true) {
        const res = this.applyUplinkPause(false, trigger) || {};
        if (res.method && res.method !== "none") this.method = res.method;
        const wasPaused = this.paused || actual === true;
        this.paused = false;
        this.sdkApplied = false;
        this.lastReason = String(trigger || "");
        if (wasPaused) {
          this.resumeCount += 1;
          console.info("[kids-island][uplink-gate] resumed", {
            trigger,
            method: this.method,
          });
        }
      }
      try { this.onStateChange(this.getState()); } catch (e) { /* ignore */ }
    } finally {
      this._syncing = false;
    }
    return this.getState();
  }

  getState() {
    const actual = this.isActuallyPaused();
    return {
      paused: this.paused,
      sdkApplied: this.sdkApplied,
      sdkActuallyPaused: actual,
      method: this.method,
      reasons: Array.from(this.reasons),
      pauseCount: this.pauseCount,
      resumeCount: this.resumeCount,
      reconcileFixes: this.reconcileFixes,
      lastReason: this.lastReason,
    };
  }
}

function isHostedTongluOrigin() {
  try {
    const host = (window.location && window.location.hostname) || "";
    if (!host || host === "localhost" || host === "127.0.0.1" || host === "::1") {
      return !!window.__kidsEnableSupaiSdk;
    }
    return true;
  } catch (e) {
    return false;
  }
}

function loadPlatformSdkScript() {
  if (window.SupaiSiteSDK && typeof window.SupaiSiteSDK.create === "function") {
    return Promise.resolve(window.SupaiSiteSDK);
  }
  if (!isHostedTongluOrigin()) {
    return Promise.resolve(null);
  }
  return new Promise((resolve) => {
    const existing = document.querySelector('script[data-supai-sdk="1"]');
    if (existing) {
      if (window.SupaiSiteSDK) { resolve(window.SupaiSiteSDK); return; }
      existing.addEventListener("load", () => resolve(window.SupaiSiteSDK || null), { once: true });
      existing.addEventListener("error", () => resolve(null), { once: true });
      return;
    }
    const s = document.createElement("script");
    s.src = "/_supai/sdk.js";
    s.async = true;
    s.dataset.supaiSdk = "1";
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(val);
    };
    const timer = setTimeout(() => finish(window.SupaiSiteSDK || null), 8000);
    s.onload = () => finish(window.SupaiSiteSDK || null);
    s.onerror = () => finish(null);
    document.head.appendChild(s);
  });
}

export class SupaiSdkBridge {
  constructor({
    getSnapshot,
    captureCanvasDataUrl,
    onAction,
    onNavigate,
    onVoiceState,
    onTranscript,
    onLocalSpeechInterrupt,
    onStatusChange,
    onDiagError,
    onAuthExpired,
  }) {
    this.getSnapshot = getSnapshot || (() => ({}));
    this.captureCanvasDataUrl = captureCanvasDataUrl || null;
    this.onAction = onAction || (async () => ({ ok: false, error: "no_handler" }));
    this.onNavigate = onNavigate || null;
    this.onVoiceState = onVoiceState || (() => {});
    this.onTranscript = onTranscript || (() => {});
    this.onLocalSpeechInterrupt = onLocalSpeechInterrupt || (() => {});
    this.onStatusChange = onStatusChange || (() => {});
    this.onDiagError = onDiagError || (() => {});
    this.onAuthExpired = typeof onAuthExpired === "function" ? onAuthExpired : (() => {});

    this.sdk = null;
    this._initPromise = null;
    this._healthTimer = null;
    this._uplinkZeroSince = 0;
    this._lastPushedSig = "";
    this._lastMajorEventSig = "";
    this._lastMajorEventAt = 0;
    this.state = {
      available: false,
      status: "idle", // idle | loading | connected | needs_consent | not_approved | unavailable | error
      httpStatus: null,
      detail: "",
      taskNo: null,
      reused: null,
      permissions: [],
      voiceOwned: false,
      voiceState: "off",
      voiceDetail: "",
      voiceActive: false,
      voiceMuted: false,
      voiceExplicitOff: false,
      voiceMicError: false,
      voiceErrorCode: "",
      voiceError: "",
      voiceConnectStartedAt: 0,
      voiceConnectedAt: 0,
      voiceConnectMs: null,
      voiceSlowConnect: false,
      voiceUplinkStalled: false,
      voiceAudioSuspended: false,
      voiceUplinkFrames: null,
      voiceCtxState: "",
      voiceDiagReason: "",
      androidWebView: detectAndroidWebView(),
      aiSpeaking: false,
      userSpeaking: false,
      localSpeechReportStarts: 0,
      localSpeechReportEnds: 0,
      localSpeechInterrupts: 0,
      uplinkPaused: false,
      uplinkPauseMethod: "none",
      uplinkPauseReason: "",
      clientId: null,
      actionCount: 0,
      pushCount: 0,
      dedupedPushCount: 0,
      notifyCount: 0,
      majorEventCount: 0,
      lastPushChars: 0,
      lastPushBytes: 0,
      lastMajorEvent: "",
      lastNotifySummary: "",
      lastNotifyAt: 0,
    };
  }

  _resetVoiceHealth({ keepConnectStart = false } = {}) {
    if (!keepConnectStart) {
      this.state.voiceConnectStartedAt = 0;
      this.state.voiceConnectedAt = 0;
    }
    this._uplinkZeroSince = 0;
    this.state.voiceSlowConnect = false;
    this.state.voiceUplinkStalled = false;
    this.state.voiceAudioSuspended = false;
    this.state.voiceDiagReason = "";
  }

  _stopHealthMonitor() {
    if (this._healthTimer) {
      clearInterval(this._healthTimer);
      this._healthTimer = null;
    }
  }

  _emitVoiceHealthUpdate(extra = {}) {
    this.onVoiceState({
      state: this.state.voiceState,
      detail: this.state.voiceDetail,
      active: this.state.voiceActive,
      muted: this.state.voiceMuted,
      aiSpeaking: this.state.aiSpeaking,
      userSpeaking: this.state.userSpeaking,
      explicitOff: this.state.voiceExplicitOff,
      micError: this.state.voiceMicError,
      errorCode: this.state.voiceErrorCode,
      error: this.state.voiceError,
      voiceOwned: this.state.voiceOwned,
      slowConnect: this.state.voiceSlowConnect,
      uplinkStalled: this.state.voiceUplinkStalled,
      audioSuspended: this.state.voiceAudioSuspended,
      uplinkFrames: this.state.voiceUplinkFrames,
      ctxState: this.state.voiceCtxState,
      diagReason: this.state.voiceDiagReason,
      wsConnectMs: this.state.voiceConnectMs,
      ...extra,
    });
  }

  getAudioDiagnostics() {
    try {
      if (this.sdk && typeof this.sdk.getAudioDiagnostics === "function") {
        return this.sdk.getAudioDiagnostics();
      }
      if (typeof window !== "undefined" && window.supai && window.supai.voice && typeof window.supai.voice.getAudioDiagnostics === "function") {
        return window.supai.voice.getAudioDiagnostics();
      }
    } catch (e) { /* ignore */ }
    return null;
  }

  _pollVoiceHealth() {
    if (!this.state.voiceOwned || this.state.voiceExplicitOff || this.state.voiceState === "off" || this.state.voiceState === "error") {
      this._stopHealthMonitor();
      return;
    }
    const { connectWarnMs, uplinkZeroWarnMs } = getVoiceDiagThresholds();
    const now = Date.now();

    if (this.state.voiceState === "connecting") {
      if (!this.state.voiceConnectStartedAt) this.state.voiceConnectStartedAt = now;
      const elapsed = now - this.state.voiceConnectStartedAt;
      if (elapsed >= connectWarnMs && !this.state.voiceSlowConnect) {
        this.state.voiceSlowConnect = true;
        this.state.voiceDiagReason = "ws_connect_slow";
        this.state.voiceDetail = "语音连接较慢，请稍候或点顶部按钮重试";
        console.warn("[kids-island][voice-diag] voice_connect_slow", {
          elapsedMs: elapsed,
          androidWebView: this.state.androidWebView,
        });
        this._emitVoiceHealthUpdate();
      }
      return;
    }

    if (!this.state.voiceActive) return;

    const diag = this.getAudioDiagnostics();
    if (!diag || typeof diag !== "object") return;
    const eng = diag.engine && typeof diag.engine === "object" ? diag.engine : null;
    if (eng && typeof eng.ctxState === "string") {
      this.state.voiceCtxState = eng.ctxState;
    }
    const suspended = !!(diag.audioSuspended || (eng && eng.ctxState === "suspended"));
    if (suspended !== this.state.voiceAudioSuspended) {
      this.state.voiceAudioSuspended = suspended;
      if (suspended) {
        this.state.voiceDiagReason = "audio_suspended";
        this.state.voiceDetail = "声音被浏览器暂停，点顶部按钮即可恢复";
        console.warn("[kids-island][voice-diag] voice_audio_suspended", {
          ctxState: this.state.voiceCtxState,
          androidWebView: this.state.androidWebView,
        });
        this._emitVoiceHealthUpdate();
      } else if (!this.state.voiceUplinkStalled) {
        this.state.voiceDiagReason = "";
        this.state.voiceDetail = "";
        this._emitVoiceHealthUpdate();
      }
    }

    if (eng && typeof eng.uplinkFrames === "number") {
      this.state.voiceUplinkFrames = eng.uplinkFrames;
      const shouldExpectFrames = !!diag.active && diag.ready !== false && !diag.muted && !diag.uplinkPaused;
      if (!shouldExpectFrames) {
        this._uplinkZeroSince = 0;
        return;
      }
      if (eng.uplinkFrames > 0) {
        this._uplinkZeroSince = 0;
        if (this.state.voiceUplinkStalled) {
          this.state.voiceUplinkStalled = false;
          if (!this.state.voiceAudioSuspended) {
            this.state.voiceDiagReason = "";
            this.state.voiceDetail = "";
          }
          console.info("[kids-island][voice-diag] voice_uplink_recovered", {
            uplinkFrames: eng.uplinkFrames,
            ctxState: this.state.voiceCtxState,
          });
          this._emitVoiceHealthUpdate();
        }
      } else {
        if (!this._uplinkZeroSince) this._uplinkZeroSince = now;
        const zeroElapsed = now - this._uplinkZeroSince;
        if (zeroElapsed >= uplinkZeroWarnMs && !this.state.voiceUplinkStalled) {
          this.state.voiceUplinkStalled = true;
          this.state.voiceDiagReason = suspended ? "audio_suspended" : "uplink_zero_frames";
          this.state.voiceDetail = suspended
            ? "声音已暂停且无收音，点顶部按钮恢复"
            : "未收到麦克风声音，点顶部橘色按钮重连";
          console.warn("[kids-island][voice-diag] voice_uplink_zero", {
            uplinkFrames: 0,
            ctxState: this.state.voiceCtxState,
            audioSuspended: suspended,
            elapsedMs: zeroElapsed,
            androidWebView: this.state.androidWebView,
          });
          this._emitVoiceHealthUpdate();
        }
      }
    }
  }

  _ensureHealthMonitor() {
    if (this._healthTimer) return;
    const { pollMs } = getVoiceDiagThresholds();
    this._healthTimer = setInterval(() => this._pollVoiceHealth(), pollMs);
  }

  async init({ consent = false } = {}) {
    if (this._initPromise && !consent) {
      return this._initPromise;
    }
    const run = this._runInit({ consent });
    this._initPromise = run;
    try {
      return await run;
    } finally {
      if (this._initPromise === run) {
        this._initPromise = null;
      }
    }
  }

  async _runInit({ consent = false } = {}) {
    this.state.status = "loading";
    this.onStatusChange(this.getState());
    const api = await loadPlatformSdkScript();
    if (!api || typeof api.create !== "function") {
      this.state.available = false;
      this.state.status = "unavailable";
      this.state.detail = "sdk_not_present";
      this.onStatusChange(this.getState());
      return this.getState();
    }
    this.state.available = true;

    const actions = {
      open_lesson: (params) => this._runAction("open_lesson", params),
      open_level: (params) => this._runAction("open_lesson", params),
      navigate_stage: (params) => this._runAction("navigate_stage", params),
      stage_command: (params) => this._runAction("stage_command", params),
      remix_lesson: (params) => this._runAction("remix_lesson", params),
      add_level: (params) => this._runAction("add_level", params),
      voice_answer: (params) => this._runAction("voice_answer", params),
    };

    if (!this.sdk) {
      this.sdk = api.create({
        voiceDefaultOn: true,
        autoConnect: true,
        pollIntervalMs: 1200,
        stateIntervalMs: 15000,
        getState: () => this.getCompactSnapshot(),
        actions,
        onAction: (name, params) => this._runAction(name, params),
        onNavigate: this.onNavigate ? (url) => this.onNavigate(url) : undefined,
        onScreenshot: this.captureCanvasDataUrl
          ? async (opts) => this.captureCanvasDataUrl(opts || {})
          : undefined,
        onVoiceState: (vs) => {
          const { stateName, aiSpeaking, userSpeaking } = extractSdkSpeakerFlags(vs);
          const isErr = stateName === "error" || !!(vs && vs.micError);
          if (vs && typeof vs.uplinkPaused === "boolean") {
            this.state.uplinkPaused = vs.uplinkPaused;
          }
          if (isErr) {
            this._stopHealthMonitor();
            this._resetVoiceHealth();
            const classified = classifySdkVoiceError(vs);
            this.state.voiceState = "error";
            this.state.voiceDetail = classified.detail;
            this.state.voiceActive = false;
            this.state.voiceMuted = false;
            this.state.aiSpeaking = false;
            this.state.userSpeaking = false;
            this.state.voiceExplicitOff = !!(vs && vs.explicitOff);
            this.state.voiceMicError = classified.micError;
            this.state.voiceErrorCode = classified.code;
            this.state.voiceError = classified.message;
            console.info("[kids-island][voice-sdk] onVoiceState error", {
              code: classified.code,
              micError: classified.micError,
              detail: classified.detail.slice(0, 80),
            });
            this._emitVoiceHealthUpdate({
              ...(vs && typeof vs === "object" ? vs : {}),
              state: "error",
              active: false,
              muted: false,
              aiSpeaking: false,
              userSpeaking: false,
              micError: classified.micError,
              errorCode: classified.code,
              error: classified.message,
              detail: classified.detail,
              diagReason: classified.code,
            });
            return;
          }
          const prevState = this.state.voiceState;
          this.state.voiceState = stateName;
          this.state.voiceDetail = (vs && vs.detail) ? sanitizeDiagDetail(vs.detail, 200) : "";
          this.state.voiceActive = vs && typeof vs.active === "boolean"
            ? vs.active
            : isSdkVoiceConnectedState(stateName);
          this.state.voiceMuted = !!(vs && vs.muted);
          this.state.aiSpeaking = aiSpeaking;
          this.state.userSpeaking = userSpeaking;
          this.state.voiceExplicitOff = !!(vs && vs.explicitOff);
          this.state.voiceMicError = false;
          this.state.voiceErrorCode = "";
          this.state.voiceError = "";
          if (vs && typeof vs.audioSuspended === "boolean") {
            this.state.voiceAudioSuspended = vs.audioSuspended;
            if (vs.audioSuspended) this.state.voiceDiagReason = "audio_suspended";
          }
          if (stateName === "connecting") {
            if (prevState !== "connecting") {
              this._resetVoiceHealth({ keepConnectStart: false });
              this.state.voiceConnectStartedAt = Date.now();
            }
            this._ensureHealthMonitor();
          } else if (this.state.voiceActive && !this.state.voiceExplicitOff) {
            if (this.state.voiceConnectStartedAt && !this.state.voiceConnectedAt) {
              this.state.voiceConnectedAt = Date.now();
              this.state.voiceConnectMs = Math.max(0, this.state.voiceConnectedAt - this.state.voiceConnectStartedAt);
            }
            this.state.voiceSlowConnect = false;
            if (this.state.voiceDiagReason === "ws_connect_slow") this.state.voiceDiagReason = "";
            this._ensureHealthMonitor();
          } else {
            this._stopHealthMonitor();
            this._resetVoiceHealth();
          }
          this._emitVoiceHealthUpdate({ ...(vs && typeof vs === "object" ? vs : {}), state: this.state.voiceState, detail: this.state.voiceDetail, active: this.state.voiceActive, muted: this.state.voiceMuted, aiSpeaking: this.state.aiSpeaking, userSpeaking: this.state.userSpeaking, explicitOff: this.state.voiceExplicitOff, micError: false, errorCode: "", error: "" });
        },
        onLocalSpeechInterrupt: (info) => {
          this.state.localSpeechInterrupts += 1;
          const payload = info && typeof info === "object"
            ? info
            : { reason: typeof info === "string" ? info : "sdk_local_speech_interrupt" };
          this.onLocalSpeechInterrupt(payload);
        },
        onTranscript: (tr) => {
          this.onTranscript(tr);
        },
      });
      this.state.clientId = this.sdk.clientId || null;
    }

    try {
      const info = await this.sdk.init({ consent });
      this.state.httpStatus = 200;
      this.state.permissions = Array.isArray(info && info.permissions) ? info.permissions.slice() : [];
      this.state.taskNo = info && info.task_no != null ? info.task_no : null;
      this.state.reused = info && typeof info.reused === "boolean" ? info.reused : null;
      if (info && info.needs_consent) {
        this.state.status = "needs_consent";
        this.state.detail = "visitor_consent_required";
      } else {
        this.state.status = "connected";
        this.state.detail = "ok";
      }
      const ownsVoice = !!(this.state.status === "connected" && this.state.permissions.includes("voice:call"));
      this.state.voiceOwned = ownsVoice;
      if (ownsVoice && this.state.voiceErrorCode === "permission-403") {
        this.state.voiceState = "off";
        this.state.voiceDetail = "";
        this.state.voiceErrorCode = "";
        this.state.voiceError = "";
        this.state.voiceMicError = false;
      }
      if (this.state.voiceState !== "error" && this.sdk && typeof this.sdk.isVoiceActive === "function" && this.sdk.isVoiceActive()) {
        this.state.voiceActive = true;
        if (this.state.voiceState === "off") this.state.voiceState = "listening";
      }
      window.__kidsSupaiSdkVoiceOwned = ownsVoice;
      window.__kidsSupaiSdk = this;
      console.info("[kids-island][voice-diag] sdk_init_ok", {
        httpStatus: 200,
        status: this.state.status,
        permissionsCount: this.state.permissions.length,
        voiceOwned: ownsVoice,
      });
      if (ownsVoice && (this.state.voiceState === "connecting" || this.state.voiceActive)) {
        this._ensureHealthMonitor();
      }
      this.onStatusChange(this.getState());
      // 补发一次带最新 voiceOwned/voiceActive/error 的回调，避免 sdk.init() 内部同步回调时 voiceOwned 尚未就绪
      this._emitVoiceHealthUpdate();
      return this.getState();
    } catch (e) {
      const st = e && e.status ? Number(e.status) : null;
      const rawMsg = (e && e.message) ? String(e.message).slice(0, 200) : "init_failed";
      this._stopHealthMonitor();
      this._resetVoiceHealth();
      this.state.httpStatus = st;
      this.state.detail = rawMsg;
      this.state.status = st === 401 ? "auth_expired" : (st === 403 ? "not_approved" : (st === 404 ? "unavailable" : "error"));
      this.state.voiceOwned = false;
      if (st === 401) {
        this.destroy();
        try { this.onAuthExpired({ source: "sdk_init", status: 401, detail: rawMsg }); } catch (err) { /* ignore */ }
      }
      if (st === 403) {
        this.state.voiceState = "error";
        this.state.voiceActive = false;
        this.state.voiceErrorCode = "permission-403";
        this.state.voiceError = "站点语音权限还没生效，请检查权限设置后重试";
        this.state.voiceDetail = this.state.voiceError;
      }
      window.__kidsSupaiSdkVoiceOwned = false;
      window.__kidsSupaiSdk = this;
      console.warn("[kids-island][voice-diag] sdk_init_failed", {
        httpStatus: st,
        status: this.state.status,
        voiceErrorCode: this.state.voiceErrorCode || "",
      });
      this.onDiagError({ stage: "sdk_init", code: this.state.voiceErrorCode || `http_${st || "err"}`, detail: rawMsg });
      if (st === 403) {
        this._emitVoiceHealthUpdate({
          state: "error",
          active: false,
          muted: false,
          diagReason: "permission-403",
        });
      }
      this.onStatusChange(this.getState());
      return this.getState();
    }
  }

  async _runAction(name, params) {
    this.state.actionCount += 1;
    return await this.onAction(name, params || {});
  }

  getCompactSnapshot() {
    let raw = {};
    try {
      raw = this.getSnapshot ? (this.getSnapshot() || {}) : {};
    } catch (e) {
      raw = {};
    }
    const compact = buildSdkPushSnapshot(raw);
    const serialized = JSON.stringify(compact);
    this.state.lastPushChars = serialized.length;
    try {
      this.state.lastPushBytes = typeof TextEncoder !== "undefined"
        ? new TextEncoder().encode(serialized).length
        : serialized.length * 2;
    } catch (e) {
      this.state.lastPushBytes = serialized.length * 2;
    }
    return compact;
  }

  async pushState({ notifyAgent = false, summary = "", force = false } = {}) {
    if (!this.sdk || this.state.status !== "connected") return null;
    const cleanSummary = String(summary || "").slice(0, notifyAgent ? 200 : 120);
    const compact = this.getCompactSnapshot();
    const sig = sdkSnapshotSignature(compact);
    // 静默同步按语义签名去重（目标 #917）：现场指针无变化时不发冗余 pushState
    if (!notifyAgent && !force && !cleanSummary && this._lastPushedSig && sig === this._lastPushedSig) {
      this.state.dedupedPushCount += 1;
      return { ok: true, deduped: true };
    }
    try {
      const res = await this.sdk.pushState({ notifyAgent: !!notifyAgent, summary: cleanSummary });
      this._lastPushedSig = sig;
      this.state.pushCount += 1;
      if (notifyAgent) {
        this.state.notifyCount += 1;
        this.state.lastNotifySummary = cleanSummary;
        this.state.lastNotifyAt = Date.now();
      }
      return res;
    } catch (e) {
      const st = e && e.status ? Number(e.status) : null;
      const msg = sanitizeDiagDetail((e && e.message) || "push_state_failed", 120);
      console.warn("[kids-island][assistant-diag] push_state_failed", { status: st, message: msg });
      if (st === 401) {
        this.state.httpStatus = 401;
        this.state.status = "auth_expired";
        this.destroy();
        try { this.onAuthExpired({ source: "sdk_push_state", status: 401, detail: msg }); } catch (err) { /* ignore */ }
        return null;
      }
      this.onDiagError({ stage: "push_state", code: "push_failed", detail: msg });
      return null;
    }
  }

  /**
   * 推送重大语义变化与站点建议话术（suggested_speech），交由站点助手在统一开口总控下自主裁决（可沉默）。
   * wakeAgent=true：重大即时事件（如护眼、连续卡关、家长叮嘱）立即 notifyAgent:true 唤醒助手（助手可不带 [say] 沉默）；
   * wakeAgent=false：切关开场建议话术等静默刷新平台状态缓存与摘要，避免孩子快速翻课时连环唤醒消耗 token。
   */
  async notifyMajorEvent({
    eventKind = "advisory_hint",
    title = "",
    detail = "",
    suggestedSpeech = "",
    allowSilence = true,
    wakeAgent = true,
    blindForbidden = [],
  } = {}) {
    if (!this.sdk || this.state.status !== "connected") {
      return { ok: false, delivered: false, reason: "sdk_not_connected" };
    }
    const summary = formatMajorEventSummary({
      eventKind,
      title,
      detail,
      suggestedSpeech,
      allowSilence,
      blindForbidden,
      maxChars: MAJOR_EVENT_SUMMARY_MAX_CHARS,
    });
    const now = Date.now();
    const evSig = `${eventKind}:${wakeAgent ? 1 : 0}:${summary}`;
    if (evSig === this._lastMajorEventSig && (now - this._lastMajorEventAt) < 1500) {
      this.state.dedupedPushCount += 1;
      return { ok: true, delivered: false, deduped: true, summary };
    }
    this._lastMajorEventSig = evSig;
    this._lastMajorEventAt = now;
    const res = await this.pushState({ notifyAgent: !!wakeAgent, summary, force: true });
    if (res) {
      this.state.majorEventCount += 1;
      this.state.lastMajorEvent = summary;
      return { ok: true, delivered: true, wakeAgent: !!wakeAgent, summary, res };
    }
    return { ok: false, delivered: false, reason: "push_failed", summary };
  }

  /**
   * 通知平台 SDK 本地非 AI 播报开始（向后兼容探测 #820 新增 reportLocalSpeechStart，并按语义变更同步 localSpeech.speaking）。
   */
  reportLocalSpeechStart(localSpeech = {}) {
    this.state.localSpeechReportStarts += 1;
    const payload = {
      speaking: true,
      currentText: String(localSpeech.currentText || "").slice(0, 120),
      lastSpokenText: String(localSpeech.lastSpokenText || "").slice(0, 120),
      source: String(localSpeech.source || "local"),
    };
    let sdkMethodCalled = false;
    try {
      if (this.sdk && typeof this.sdk.reportLocalSpeechStart === "function") {
        this.sdk.reportLocalSpeechStart(payload);
        sdkMethodCalled = true;
      } else if (typeof window !== "undefined" && window.supai && typeof window.supai.reportLocalSpeechStart === "function") {
        window.supai.reportLocalSpeechStart(payload);
        sdkMethodCalled = true;
      }
    } catch (e) { /* ignore */ }
    if (this.sdk && this.state.status === "connected") {
      this.pushState({ notifyAgent: false, summary: "" }).catch(() => {});
    }
    return { ok: true, sdkMethodCalled };
  }

  /**
   * 通知平台 SDK 本地非 AI 播报结束（向后兼容探测 #820 新增 reportLocalSpeechEnd，并静默 pushState 刷新 localSpeech）。
   */
  reportLocalSpeechEnd(localSpeech = {}) {
    this.state.localSpeechReportEnds += 1;
    const payload = {
      speaking: false,
      currentText: "",
      lastSpokenText: String(localSpeech.lastSpokenText || "").slice(0, 120),
      endedAt: localSpeech.endedAt || Date.now(),
      source: String(localSpeech.source || "local"),
    };
    let sdkMethodCalled = false;
    try {
      if (this.sdk && typeof this.sdk.reportLocalSpeechEnd === "function") {
        this.sdk.reportLocalSpeechEnd(payload);
        sdkMethodCalled = true;
      } else if (typeof window !== "undefined" && window.supai && typeof window.supai.reportLocalSpeechEnd === "function") {
        window.supai.reportLocalSpeechEnd(payload);
        sdkMethodCalled = true;
      }
    } catch (e) { /* ignore */ }
    if (this.sdk && this.state.status === "connected") {
      this.pushState({ notifyAgent: false, summary: "" }).catch(() => {});
    }
    return { ok: true, sdkMethodCalled };
  }

  async setVoiceEnabled(enabled) {
    const flag = !!enabled;
    if (!this.sdk) {
      if (flag) {
        return {
          ...this.getState(),
          ok: false,
          connected: false,
          error: "语音服务未就绪",
          errorCode: "sdk-unavailable",
          micError: false,
          detail: "语音服务未就绪",
        };
      }
      return { ...this.getState(), ok: true, connected: false, error: "", errorCode: "", micError: false };
    }
    if (!flag) {
      this._stopHealthMonitor();
      this._resetVoiceHealth();
      this.state.voiceMicError = false;
      this.state.voiceErrorCode = "";
      this.state.voiceError = "";
      this.sdk.stopVoice();
      this.state.voiceActive = false;
      this.state.voiceExplicitOff = true;
      this.state.voiceState = "off";
      return { ...this.getState(), ok: true, connected: false, error: "", errorCode: "", micError: false };
    }

    this._resetVoiceHealth();
    this.state.voiceConnectStartedAt = Date.now();
    this.state.voiceMicError = false;
    this.state.voiceErrorCode = "";
    this.state.voiceError = "";
    if (this.state.voiceOwned) this._ensureHealthMonitor();
    try {
      const res = await this.sdk.startVoice({ explicit: true });
      const resFailed = res === false || (res && typeof res === "object" && res.ok === false);
      const stateFailed = this.state.voiceState === "error" || this.state.voiceMicError;
      if (resFailed || stateFailed) {
        this._stopHealthMonitor();
        this._resetVoiceHealth();
        const errSource = (res && typeof res === "object" && (res.error || res.detail || res.micError || res.code || res.name))
          ? {
              ...res,
              detail: res.detail || res.error || this.state.voiceDetail || this.state.voiceError,
              micError: !!(res.micError || this.state.voiceMicError),
              errorCode: res.errorCode || res.code || this.state.voiceErrorCode,
            }
          : {
              state: "error",
              detail: this.state.voiceDetail || this.state.voiceError,
              micError: this.state.voiceMicError,
              errorCode: this.state.voiceErrorCode,
            };
        const classified = classifySdkVoiceError(errSource);
        this.state.voiceState = "error";
        this.state.voiceActive = false;
        this.state.voiceExplicitOff = false;
        this.state.voiceMicError = classified.micError;
        this.state.voiceErrorCode = classified.code;
        this.state.voiceError = classified.message;
        this.state.voiceDetail = classified.detail;
        this.state.voiceDiagReason = classified.code;
        console.info("[kids-island][voice-sdk] startVoice failed result", {
          code: classified.code,
          micError: classified.micError,
          detail: classified.detail.slice(0, 80),
        });
        this._emitVoiceHealthUpdate({
          state: "error",
          active: false,
          muted: false,
          explicitOff: false,
          micError: classified.micError,
          errorCode: classified.code,
          error: classified.message,
          detail: classified.detail,
          diagReason: classified.code,
        });
        return {
          ...this.getState(),
          ok: false,
          connected: false,
          error: classified.message,
          errorCode: classified.code,
          micError: classified.micError,
          detail: classified.detail,
        };
      }

      const sdkSaysActive = typeof this.sdk.isVoiceActive === "function" && !!this.sdk.isVoiceActive();
      const connected = isSdkVoiceConnectedState(this.state.voiceState) || this.state.voiceActive || sdkSaysActive;
      if (connected) {
        if (this.state.voiceState === "off" || !this.state.voiceState) {
          this.state.voiceState = "listening";
        }
        this.state.voiceActive = true;
        this.state.voiceExplicitOff = false;
        return {
          ...this.getState(),
          ok: true,
          connected: true,
          pending: false,
          error: "",
          errorCode: "",
          micError: false,
        };
      }

      if (this.state.voiceState === "connecting") {
        return {
          ...this.getState(),
          ok: true,
          connected: false,
          pending: true,
          error: "",
          errorCode: "",
          micError: false,
        };
      }

      // startVoice 未抛错但也未进入 listening/connected/connecting，按失败处理避免误显通话中
      this._stopHealthMonitor();
      this._resetVoiceHealth();
      const fallback = classifySdkVoiceError({ detail: this.state.voiceDetail || "语音未成功连接，请点击重试" });
      this.state.voiceState = "error";
      this.state.voiceActive = false;
      this.state.voiceExplicitOff = false;
      this.state.voiceMicError = fallback.micError;
      this.state.voiceErrorCode = fallback.code;
      this.state.voiceError = fallback.message;
      this.state.voiceDetail = fallback.detail;
      this.state.voiceDiagReason = fallback.code;
      console.info("[kids-island][voice-sdk] startVoice did not connect", {
        state: this.state.voiceState,
        code: fallback.code,
      });
      this._emitVoiceHealthUpdate({
        state: "error",
        active: false,
        muted: false,
        explicitOff: false,
        micError: fallback.micError,
        errorCode: fallback.code,
        error: fallback.message,
        detail: fallback.detail,
        diagReason: fallback.code,
      });
      return {
        ...this.getState(),
        ok: false,
        connected: false,
        error: fallback.message,
        errorCode: fallback.code,
        micError: fallback.micError,
        detail: fallback.detail,
      };
    } catch (err) {
      this._stopHealthMonitor();
      this._resetVoiceHealth();
      const classified = classifySdkVoiceError(err);
      this.state.voiceState = "error";
      this.state.voiceActive = false;
      this.state.voiceExplicitOff = false;
      this.state.voiceMicError = classified.micError;
      this.state.voiceErrorCode = classified.code;
      this.state.voiceError = classified.message;
      this.state.voiceDetail = classified.detail;
      this.state.voiceDiagReason = classified.code;
      console.info("[kids-island][voice-sdk] startVoice rejected", {
        code: classified.code,
        micError: classified.micError,
        detail: classified.detail.slice(0, 80),
      });
      this._emitVoiceHealthUpdate({
        state: "error",
        active: false,
        muted: false,
        explicitOff: false,
        micError: classified.micError,
        errorCode: classified.code,
        error: classified.message,
        detail: classified.detail,
        diagReason: classified.code,
      });
      return {
        ...this.getState(),
        ok: false,
        connected: false,
        error: classified.message,
        errorCode: classified.code,
        micError: classified.micError,
        detail: classified.detail,
      };
    }
  }

  async toggleVoice() {
    if (!this.sdk) return false;
    return await this.sdk.toggleVoice().catch(() => false);
  }

  setMicMuted(muted) {
    if (!this.sdk || typeof this.sdk.setMuted !== "function") return false;
    try {
      this.sdk.setMuted(!!muted);
      this.state.voiceMuted = !!muted;
      return true;
    } catch (e) {
      return false;
    }
  }

  getUplinkPauseCapability() {
    const cap = detectUplinkPauseCapability(this.sdk);
    return { supported: cap.supported, method: cap.method };
  }

  isUplinkActuallyPaused() {
    if (!this.sdk) {
      const cap = detectUplinkPauseCapability(null);
      if (cap.supported) return cap.isPaused();
      return null;
    }
    if (typeof this.sdk.isUplinkPaused === "function") {
      try { return !!this.sdk.isUplinkPaused(); } catch (e) { /* ignore */ }
    }
    if (this.state.uplinkPauseMethod === "setMuted") {
      return !!this.state.voiceMuted;
    }
    return !!this.state.uplinkPaused;
  }

  setUplinkPaused(paused, reason = "") {
    const flag = !!paused;
    const cap = detectUplinkPauseCapability(this.sdk);
    this.state.uplinkPauseMethod = cap.method;
    this.state.uplinkPauseReason = String(reason || "");
    if (!cap.supported) {
      this.state.uplinkPaused = false;
      return { ok: false, method: "none", sdkApplied: false };
    }
    try {
      cap.apply(flag, reason);
      this.state.uplinkPaused = flag;
      if (cap.method === "setMuted") this.state.voiceMuted = flag;
      return { ok: true, method: cap.method, sdkApplied: true };
    } catch (e) {
      return { ok: false, method: cap.method, sdkApplied: false };
    }
  }

  destroy() {
    this._stopHealthMonitor();
    if (this.sdk && typeof this.sdk.destroy === "function") {
      try { this.sdk.destroy(); } catch (e) { /* ignore */ }
    }
    window.__kidsSupaiSdkVoiceOwned = false;
  }

  getState() {
    return { ...this.state, permissions: this.state.permissions.slice() };
  }
}
