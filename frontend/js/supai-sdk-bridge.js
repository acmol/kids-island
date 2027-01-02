import { stripJargonForUser } from "./assistant-status.js";

let _sdkCtxMod = null;
async function ensureSdkContextMod() {
  if (_sdkCtxMod) return _sdkCtxMod;
  try { _sdkCtxMod = await import("./sdk-context.js"); } catch (e) { _sdkCtxMod = null; }
  return _sdkCtxMod;
}

function fallbackCompactSnap(raw) {
  const s = raw && typeof raw === "object" ? raw : {};
  const o = { stage: String(s.stage_kind || s.stage || "companion").slice(0, 24) || "companion" };
  if (s.lesson_id) o.lesson_id = String(s.lesson_id).slice(0, 48);
  if (s.lesson_title) o.lesson_title = String(s.lesson_title).slice(0, 24);
  if (s.template) o.template = String(s.template).slice(0, 32);
  if (s.localSpeech && s.localSpeech.speaking === true) {
    const txt = String(s.localSpeech.text || s.localSpeech.currentText || "").slice(0, 28);
    o.localSpeech = txt ? { speaking: true, text: txt, ...(Number.isFinite(Number(s.localSpeech.ts)) ? { ts: Number(s.localSpeech.ts) } : {}) } : { speaking: true };
  }
  if (Array.isArray(s.shadowProtectTerms) && s.shadowProtectTerms.length && s.open_layer !== "parent_private") {
    o.shadowProtectTerms = s.shadowProtectTerms.slice(0, 5);
  }
  return o;
}

const CONNECTED_VOICE_STATES = new Set(["listening", "connected", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);
const STAGE_SWITCH_SDK_ACTIONS = new Set(["open_lesson", "open_level", "navigate_stage", "remix_lesson", "add_level", "click_stage_action", "voice_interact"]);
const WAKING_TASK_STATES = new Set(["stop", "stopped", "starting", "creating", "pending", "queued", "waking"]);
const GESTURE_VOICE_STATES = new Set(["awaiting_gesture", "needs_gesture"]);
export const DEFAULT_SDK_SCRIPT_TIMEOUT_MS = 25000;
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
    uplinkStallWarnMs: Math.max(300, Number(cfg.uplinkStallWarnMs) || 6000),
    pollMs: Math.max(100, Number(cfg.pollMs) || 500),
    sdkLoadTimeoutMs: Math.max(50, Number(cfg.sdkLoadTimeoutMs) || DEFAULT_SDK_SCRIPT_TIMEOUT_MS),
  };
}

export function isSdkVoiceConnectedState(stateName) {
  return CONNECTED_VOICE_STATES.has(String(stateName || "").toLowerCase());
}

export function extractSdkSpeakerFlags(vs) {
  const s = vs && typeof vs === "object" ? vs : {};
  const ls = s.localSpeech && typeof s.localSpeech === "object" ? s.localSpeech : null;
  const stateName = String(s.state || "off").toLowerCase();
  const aiSpeaking = (
    stateName === "speaking"
    || !!s.aiSpeaking
    || !!s.assistantSpeaking
    || !!(ls && (ls.aiSpeaking || ls.activeSource === "ai"))
  );
  const userSpeaking = (
    stateName === "hearing"
    || stateName === "user_speaking"
    || stateName === "user-speaking"
    || !!s.userSpeaking
    || !!s.user_speaking
    || !!s.vadActive
    || !!s.interruptLocalSpeech
    || !!(ls && (ls.userSpeaking || ls.activeSource === "user"))
  );
  return { stateName, aiSpeaking, userSpeaking };
}

export function classifySdkVoiceError(source) {
  const src = source && typeof source === "object" ? source : { message: source != null ? String(source) : "" };
  const name = String(src.name || src.errorCode || src.code || "").trim();
  const rawDetail = sanitizeDiagDetail(src.detail || src.error || src.message || "", 160);
  const low = `${name} ${rawDetail}`.toLowerCase();
  const isPolicy = /permissions policy|policy-blocked|policy/.test(low);
  const isDenied = /^(NotAllowed|PermissionDenied|Security)Error$/.test(name) || /notallowed|permission denied|denied/.test(low) || /拒绝|未授权|麦克风权限/.test(rawDetail);
  const isNoDevice = /^(NotFound|DevicesNotFound)Error$/.test(name) || /notfound|no device/.test(low) || rawDetail.includes("未检测到麦克风");
  const micError = !!(src.micError || isPolicy || isDenied || isNoDevice || /^(NotReadable|TrackStart)Error$/.test(name) || /microphone|getusermedia/.test(low) || rawDetail.includes("麦克风"));
  const [code, friendly] = isPolicy
    ? ["policy-blocked", "麦克风权限被限制了，请检查站点权限后重试"]
    : isDenied ? ["denied", "需要允许麦克风权限才能说话，请在浏览器点允许后重试"]
    : isNoDevice ? ["no-device", "没有找到可用麦克风，请检查设备后重试"]
    : micError ? ["mic-error", "麦克风没打开成功，请检查权限或设备后重试"]
    : ["connect-failed", "没连上小助手，点我重试"];
  const detail = (/[\u4e00-\u9fff]/.test(rawDetail) ? stripJargonForUser(rawDetail, friendly) : friendly) || friendly;
  return { code, micError, message: friendly, detail, rawDetail };
}

export function detectUplinkPauseCapability(sdk) {
  const ws = typeof window !== "undefined" ? window.supai : null;
  const isP = () => (sdk && typeof sdk.isUplinkPaused === "function" ? !!sdk.isUplinkPaused() : null);
  if (sdk && typeof sdk === "object") {
    if (typeof sdk.setUplinkPaused === "function") return { method: "setUplinkPaused", supported: true, apply: (p, r) => (sdk.setUplinkPaused(!!p, r), true), isPaused: isP };
    if (typeof sdk.setMicPaused === "function") return { method: "setMicPaused", supported: true, apply: (p, r) => (sdk.setMicPaused(!!p, r), true), isPaused: isP };
    if (typeof sdk.pauseUplink === "function") return { method: "pauseUplink", supported: true, apply: (p) => (p ? sdk.pauseUplink(true) : (typeof sdk.resumeUplink === "function" ? sdk.resumeUplink() : sdk.pauseUplink(false)), true), isPaused: () => null };
    if (typeof sdk.setMuted === "function") return { method: "setMuted", supported: true, apply: (p) => (sdk.setMuted(!!p), true), isPaused: () => null };
  }
  if (ws && typeof ws.setUplinkPaused === "function") {
    return { method: "window.supai.setUplinkPaused", supported: true, apply: (p, r) => (ws.setUplinkPaused(!!p, r), true), isPaused: () => (ws.voice && typeof ws.voice.isUplinkPaused === "function" ? !!ws.voice.isUplinkPaused() : null) };
  }
  return { method: "none", supported: false, apply: () => false, isPaused: () => null };
}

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

function isRealHost() {
  try { return !/^(|localhost|127\.0\.0\.1|::1)$/.test((window.location && window.location.hostname) || ""); } catch (e) { return false; }
}
function isHostedTongluOrigin() { return isRealHost() || !!(typeof window !== "undefined" && window.__kidsEnableSupaiSdk); }

const _sdkLoader = { state: "idle", startedAt: 0, promise: null, lateCbs: new Set() };

function loadPlatformSdkScript({ timeoutMs = DEFAULT_SDK_SCRIPT_TIMEOUT_MS, onLateLoad = null } = {}) {
  if (window.SupaiSiteSDK && typeof window.SupaiSiteSDK.create === "function") {
    return Promise.resolve({ api: window.SupaiSiteSDK, timedOut: false, failed: false, loadMs: 0 });
  }
  if (!isHostedTongluOrigin()) return Promise.resolve({ api: null, timedOut: false, failed: false, loadMs: 0 });
  const effMs = Math.max(50, Number(timeoutMs) || DEFAULT_SDK_SCRIPT_TIMEOUT_MS);

  if (!_sdkLoader.promise || _sdkLoader.state !== "loading") {
    const old = document.querySelector('script[data-supai-sdk="1"]');
    if (old && old.dataset.supaiSdkState !== "loading") { try { old.remove(); } catch (e) {} }
    const s = (old && old.dataset.supaiSdkState === "loading") ? old : document.createElement("script");
    const isNew = s !== old;
    if (isNew) {
      s.src = "/_supai/sdk.js"; s.async = true;
      s.dataset.supaiSdk = "1"; s.dataset.supaiSdkState = "loading";
    }
    _sdkLoader.state = "loading";
    _sdkLoader.startedAt = Date.now();
    _sdkLoader.promise = new Promise((resBase) => {
      const doneLoad = (failed) => {
        const loadMs = Math.max(0, Date.now() - _sdkLoader.startedAt);
        const api = !failed && window.SupaiSiteSDK && typeof window.SupaiSiteSDK.create === "function" ? window.SupaiSiteSDK : null;
        s.dataset.supaiSdkState = api ? "loaded" : "empty";
        _sdkLoader.state = api ? "loaded" : "idle";
        _sdkLoader.promise = null;
        if (!api) { try { s.remove(); } catch (e) {} }
        resBase({ api, loadMs, failed: failed || !api });
        if (api && _sdkLoader.lateCbs.size) {
          console.info("[kids-island][voice-diag] sdk_late_loaded", { loadMs });
          const cbs = Array.from(_sdkLoader.lateCbs);
          _sdkLoader.lateCbs.clear();
          for (const cb of cbs) { try { cb(api, { loadMs }); } catch (e) {} }
        } else if (failed) {
          _sdkLoader.lateCbs.clear();
        }
      };
      s.addEventListener("load", () => doneLoad(false), { once: true });
      s.addEventListener("error", () => doneLoad(true), { once: true });
      if (isNew) document.head.appendChild(s);
    });
  }

  return new Promise((resolve) => {
    let settled = false;
    const finish = (v) => { if (!settled) { settled = true; clearTimeout(timer); resolve(v); } };
    const timer = setTimeout(() => {
      const loadMs = Math.max(0, Date.now() - (_sdkLoader.startedAt || Date.now()));
      if (window.SupaiSiteSDK && typeof window.SupaiSiteSDK.create === "function") {
        finish({ api: window.SupaiSiteSDK, timedOut: false, failed: false, loadMs });
        return;
      }
      if (typeof onLateLoad === "function") _sdkLoader.lateCbs.add(onLateLoad);
      console.warn("[kids-island][voice-diag] sdk_script_timeout", { timeoutMs: effMs, loadMs });
      finish({ api: null, timedOut: true, failed: false, loadMs });
    }, effMs);
    _sdkLoader.promise.then((r) => finish({ api: r.api || null, timedOut: false, failed: !!r.failed, loadMs: r.loadMs || 0 }));
  });
}

function isGestureBlockedError(s) {
  const o = s && typeof s === "object" ? s : { message: s != null ? String(s) : "" };
  if (GESTURE_VOICE_STATES.has(String(o.state || "").toLowerCase())) return true;
  const n = String(o.name || o.errorCode || o.code || "").trim();
  const d = String(o.detail || o.error || o.message || "").toLowerCase();
  if (/permissions policy|policy-blocked|permission denied|notfound/.test(d) || n === "NotFoundError" || n === "DevicesNotFoundError") return false;
  return n === "AutoplayError" || /gesture|autoplay|user interaction|not-allowed|needs_gesture|awaiting_gesture/.test(d);
}
function clearPlatformVoiceOffKey() {
  try { window.localStorage && window.location && window.localStorage.removeItem(`supai:site_voice_off:${window.location.origin || ""}`); } catch (e) {}
}

function isUserExplicitOffPref() {
  try {
    const ce = window.localStorage.getItem("kids-island:call-enabled");
    return ce === "0" || ce === "false" || window.localStorage.getItem("kids-island:vcall-disabled") === "1";
  } catch (e) {
    return false;
  }
}

export class SupaiSdkBridge {
  constructor({
    getSnapshot,
    captureCanvasDataUrl,
    canSendToAgent,
    onAction,
    onNavigate,
    onDomSnapshot,
    onVoiceState,
    onVoiceInteractionState,
    onSdkReady,
    onTranscript,
    onStopPlayback,
    onLocalSpeechInterrupt,
    onStatusChange,
    onDiagError,
    onAuthExpired,
    onLateRecovered,
  }) {
    this.getSnapshot = getSnapshot || (() => ({}));
    this.captureCanvasDataUrl = captureCanvasDataUrl || null;
    this.canSendToAgent = typeof canSendToAgent === "function" ? canSendToAgent : null;
    this.onAction = onAction || (async () => ({ ok: false, error: "no_handler" }));
    this.onNavigate = onNavigate || null;
    this.onDomSnapshot = typeof onDomSnapshot === "function" ? onDomSnapshot : null;
    this.onVoiceState = onVoiceState || (() => {});
    this.onVoiceInteractionState = onVoiceInteractionState || (() => {});
    this.onSdkReady = onSdkReady || (() => {});
    this.onTranscript = onTranscript || (() => {});
    this.onStopPlayback = onStopPlayback || (() => {});
    this.onLocalSpeechInterrupt = onLocalSpeechInterrupt || (() => {});
    this.onStatusChange = onStatusChange || (() => {});
    this.onDiagError = onDiagError || (() => {});
    this.onAuthExpired = typeof onAuthExpired === "function" ? onAuthExpired : (() => {});
    this.onLateRecovered = typeof onLateRecovered === "function" ? onLateRecovered : (() => {});

    this.sdk = null;
    this._destroyed = false;
    this._initPromise = null;
    this._autoStartPromise = null;
    this._healthTimer = null;
    this._gestureCleanup = null;
    this._taskPollTimer = null;
    this._taskPollStartedAt = 0;
    const initialExplicitOff = isUserExplicitOffPref();
    this._sessionExplicitOff = initialExplicitOff;
    this._voiceEpoch = 0;
    this._pendingVoiceEpoch = 0;
    this._voiceOpEpoch = 0;
    this._pendingTimers = new Set();
    this._uplinkZeroSince = 0;
    this._lastUplinkFrames = null;
    this._lastUplinkGrowthAt = 0;
    this._trackEndedSince = 0;
    this._lastPushedSig = "";
    this._lastMajorEventSig = "";
    this._lastMajorEventAt = 0;
    this._aiDrainTimer = null;
    this._aiTranscriptHoldUntil = 0;
    this._lastAiFrames = 0;
    this._lastAiFrameAt = 0;
    this._localSpeechWatching = false;
    this.state = {
      available: false,
      status: "idle", // idle | loading | connected | needs_consent | not_approved | unavailable | error
      httpStatus: null,
      detail: "",
      taskNo: null,
      taskState: "",
      taskWoken: false,
      taskWaking: false,
      reused: null,
      permissions: [],
      voiceOwned: false,
      voiceDefaultOn: true,
      voiceState: "off",
      voiceDetail: "",
      voiceActive: false,
      voiceMuted: false,
      voiceExplicitOff: initialExplicitOff,
      voiceAwaitingGesture: false,
      pendingVoiceStart: false,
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
      voiceTrackReadyState: "",
      voiceLastStopReason: "",
      voiceNativeResumeCount: 0,
      voiceFramesPlayed: 0,
      sdkScriptPending: false,
      sdkLateRecovered: false,
      sdkLoadMs: null,
      androidWebView: detectAndroidWebView(),
      aiSpeaking: false,
      userSpeaking: false,
      localSpeechReportStarts: 0,
      localSpeechReportEnds: 0,
      localSpeechUnifiedReports: 0,
      localPriorityYieldCount: 0,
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
      blockedOutboundCount: 0,
      lastBlockedReason: "",
    };
    if (typeof window !== "undefined") window.__kidsSupaiSdk = this;
  }

  requestVoiceStartPending() {
    this._pendingVoiceEpoch += 1;
    this._sessionExplicitOff = false;
    this.state.pendingVoiceStart = true;
    this.state.voiceExplicitOff = false;
    console.info("[kids-island][voice-diag] pending_voice_start_queued", { sdkStatus: this.state.status, voiceOwned: !!this.state.voiceOwned, epoch: this._pendingVoiceEpoch });
    return this._pendingVoiceEpoch;
  }

  cancelPendingVoiceStart(reason = "user_cancel") {
    const had = !!this.state.pendingVoiceStart;
    this._pendingVoiceEpoch += 1;
    this._voiceOpEpoch += 1;
    this._sessionExplicitOff = true;
    this._disarmGestureResume();
    this._stopTaskWakePoll();
    this.state.pendingVoiceStart = false;
    this.state.taskWaking = false;
    this.state.voiceExplicitOff = true;
    if (had) console.info("[kids-island][voice-diag] pending_voice_start_cancelled", { reason: String(reason || "user_cancel"), epoch: this._pendingVoiceEpoch });
  }

  _disarmGestureResume() {
    if (this._gestureCleanup) { try { this._gestureCleanup(); } catch (e) {} this._gestureCleanup = null; }
    this.state.voiceAwaitingGesture = false;
  }

  _armGestureResume(detail = "") {
    if (this._destroyed || this.state.voiceExplicitOff || this._sessionExplicitOff || this.state.voiceActive) return;
    const msg = sanitizeDiagDetail(detail, 140) || "轻触页面任意处即可自动开启语音通话";
    Object.assign(this.state, { voiceAwaitingGesture: true, voiceState: "awaiting_gesture", voiceDetail: msg, voiceActive: false, voiceExplicitOff: false, voiceMicError: false, voiceErrorCode: "", voiceError: "" });
    if (!this._gestureCleanup && typeof window !== "undefined" && window.addEventListener) {
      const onG = (ev) => {
        if (ev && ev.target && ev.target.closest && ev.target.closest("#btn-call")) return;
        this._disarmGestureResume();
        if (!this._destroyed && !this.state.voiceExplicitOff && !this._sessionExplicitOff && !this.state.voiceActive && this.state.voiceOwned) {
          this.setVoiceEnabled(true).catch(() => {});
        }
      };
      ["pointerdown", "keydown"].forEach((t) => window.addEventListener(t, onG, true));
      this._gestureCleanup = () => ["pointerdown", "keydown"].forEach((t) => window.removeEventListener(t, onG, true));
    }
    this._emitVoiceHealthUpdate({ state: "awaiting_gesture", detail: msg, active: false, muted: false, explicitOff: false, awaitingGesture: true, micError: false, errorCode: "", error: "" });
  }

  _stopTaskWakePoll() {
    if (this._taskPollTimer) { clearTimeout(this._taskPollTimer); this._taskPollTimer = null; }
    this._taskPollStartedAt = 0;
  }

  _scheduleTaskWakePoll() {
    if (this._destroyed || !this.state.taskWaking || this.state.voiceExplicitOff || this._sessionExplicitOff || this._taskPollTimer) return;
    const cfg = (typeof window !== "undefined" && window.__kidsVoiceDiagConfig) || {};
    const pollMs = Math.max(120, Number(cfg.taskWakePollMs) || 1500), maxMs = Math.max(800, Number(cfg.taskWakeTimeoutMs) || 45000);
    if (!this._taskPollStartedAt) this._taskPollStartedAt = Date.now();
    if ((Date.now() - this._taskPollStartedAt) >= maxMs) {
      this._stopTaskWakePoll();
      const err = "站点助手唤醒超时，点一下按钮重试";
      Object.assign(this.state, { taskWaking: false, voiceState: "error", voiceErrorCode: "task_wake_timeout", voiceError: err, voiceDetail: err });
      this.onStatusChange(this.getState());
      this._emitVoiceHealthUpdate({ state: "error", active: false, errorCode: "task_wake_timeout", error: err, detail: err });
      return;
    }
    this._taskPollTimer = setTimeout(() => {
      this._taskPollTimer = null;
      if (!this._destroyed && this.state.taskWaking && !this.state.voiceExplicitOff && !this._sessionExplicitOff) this.init({ consent: false }).catch(() => {});
    }, pollMs);
  }

  isVoiceCallActive() {
    if (this.state.voiceExplicitOff) return false;
    if (this.state.voiceState === "error" || this.state.voiceMicError) return false;
    if (this.state.voiceActive) return true;
    return isSdkVoiceConnectedState(this.state.voiceState);
  }

  _canOutboundToAgent() {
    if (this._destroyed) return false;
    return this.canSendToAgent ? !!this.canSendToAgent() : this.isVoiceCallActive();
  }

  cancelPendingOutbound(reason = "voice_call_off") {
    this._voiceEpoch += 1;
    if (this._actT) { clearTimeout(this._actT); this._actT = null; }
    if (this._actQ) this._actQ.length = 0;
    for (const t of this._pendingTimers) clearTimeout(t);
    this._pendingTimers.clear();
    this.state.lastBlockedReason = String(reason || "voice_call_off");
    try {
      if (this.sdk && typeof this.sdk.setStateSyncEnabled === "function") this.sdk.setStateSyncEnabled(false);
    } catch (e) { /* ignore */ }
  }

  _resetVoiceHealth({ keepConnectStart = false } = {}) {
    if (!keepConnectStart) { this.state.voiceConnectStartedAt = 0; this.state.voiceConnectedAt = 0; }
    this._uplinkZeroSince = 0; this._lastUplinkFrames = null; this._lastUplinkGrowthAt = 0; this._trackEndedSince = 0;
    Object.assign(this.state, { voiceSlowConnect: false, voiceUplinkStalled: false, voiceAudioSuspended: false, voiceDiagReason: "", voiceTrackReadyState: "", voiceLastStopReason: "" });
  }

  _stopHealthMonitor() {
    if (this._healthTimer) {
      clearInterval(this._healthTimer);
      this._healthTimer = null;
    }
    this._stopAiDrainWatch();
  }

  _stopAiDrainWatch() {
    if (this._aiDrainTimer) { clearInterval(this._aiDrainTimer); this._aiDrainTimer = null; }
    this._aiTranscriptHoldUntil = 0;
    this._localSpeechWatching = false;
  }

  probeLiveSpeakerState({ includeTranscriptHold = false } = {}) {
    if (!this.isVoiceCallActive()) return { aiSpeaking: false, userSpeaking: false, activeSources: 0, framesPlayed: 0, aiTranscriptHold: false, reason: "voice_off" };
    const now = Date.now(), diag = this.getAudioDiagnostics();
    const eng = diag && diag.engine && typeof diag.engine === "object" ? diag.engine : null;
    const activeSources = eng && Number.isFinite(Number(eng.activeSources)) ? Math.max(0, Number(eng.activeSources)) : 0;
    const framesPlayed = eng && Number.isFinite(Number(eng.framesPlayed)) ? Math.max(0, Number(eng.framesPlayed)) : 0;
    if (framesPlayed > this._lastAiFrames) { this._lastAiFrames = framesPlayed; this._lastAiFrameAt = now; }
    let ls = diag && diag.localSpeech && typeof diag.localSpeech === "object" ? diag.localSpeech : null;
    if (!ls && this.sdk && typeof this.sdk.getLocalSpeechState === "function") {
      try { ls = this.sdk.getLocalSpeechState(); } catch (e) { ls = null; }
    }
    const aiBySrc = activeSources > 0;
    const aiByLs = !!(ls && (ls.aiSpeaking || ls.activeSource === "ai"));
    const aiTranscriptHold = !!(this._aiTranscriptHoldUntil && now < this._aiTranscriptHoldUntil);
    const aiByHold = includeTranscriptHold && aiTranscriptHold;
    const aiBySt = this.state.voiceState === "speaking";
    const userSpeaking = !!(this.state.userSpeaking || (ls && (ls.userSpeaking || ls.activeSource === "user")));
    const aiSpeaking = !!(aiBySt || aiBySrc || aiByLs || aiByHold);
    if (aiSpeaking && !this.state.aiSpeaking) {
      this.state.aiSpeaking = true;
      this._syncAiDrainWatch();
    }
    const reason = aiBySrc ? "sdk_engine_active_sources" : (aiByLs ? "sdk_local_speech_ai" : (aiByHold ? "sdk_assistant_transcript_hold" : (aiBySt ? "sdk_state_speaking" : "")));
    return { aiSpeaking, userSpeaking, activeSources, framesPlayed, aiTranscriptHold, reason };
  }

  _syncAiDrainWatch() {
    if (this._destroyed || !this.isVoiceCallActive()) { this._stopAiDrainWatch(); return; }
    const need = !!(this.state.aiSpeaking || this._localSpeechWatching || (this._aiTranscriptHoldUntil && Date.now() < this._aiTranscriptHoldUntil));
    if (!need) { if (this._aiDrainTimer) { clearInterval(this._aiDrainTimer); this._aiDrainTimer = null; } return; }
    if (this._aiDrainTimer) return;
    this._aiDrainTimer = setInterval(() => {
      if (this._destroyed || !this.isVoiceCallActive()) { this._stopAiDrainWatch(); return; }
      const live = this.probeLiveSpeakerState();
      if (live.activeSources > 0 && this._aiTranscriptHoldUntil) this._aiTranscriptHoldUntil = 0;
      const holdExpired = this._aiTranscriptHoldUntil > 0 && Date.now() >= this._aiTranscriptHoldUntil;
      if (holdExpired) this._aiTranscriptHoldUntil = 0;
      if (live.aiSpeaking !== this.state.aiSpeaking || live.userSpeaking !== this.state.userSpeaking || (holdExpired && !live.aiSpeaking)) {
        this.state.aiSpeaking = live.aiSpeaking;
        this.state.userSpeaking = live.userSpeaking;
        this._emitVoiceHealthUpdate({ aiSpeaking: live.aiSpeaking, userSpeaking: live.userSpeaking });
      }
      if (!live.aiSpeaking && !this._localSpeechWatching && (!this._aiTranscriptHoldUntil || Date.now() >= this._aiTranscriptHoldUntil)) {
        this._aiTranscriptHoldUntil = 0; clearInterval(this._aiDrainTimer); this._aiDrainTimer = null;
      }
    }, 80);
  }

  noteAssistantTranscript(holdMs = 900) {
    if (!this.isVoiceCallActive()) return false;
    this._aiTranscriptHoldUntil = Date.now() + Math.max(300, Number(holdMs) || 900);
    this._syncAiDrainWatch();
    return true;
  }

  noteAiInterrupt(holdMs = 1200) {
    if (!this.isVoiceCallActive()) return false;
    if (!this.probeLiveSpeakerState().activeSources) this._aiTranscriptHoldUntil = Math.max(this._aiTranscriptHoldUntil || 0, Date.now() + Math.max(300, Number(holdMs) || 1200));
    if (!this.state.aiSpeaking) { this.state.aiSpeaking = true; this._emitVoiceHealthUpdate({ aiSpeaking: true }); }
    this._syncAiDrainWatch();
    return true;
  }

  noteStopPlayback() {
    this._aiTranscriptHoldUntil = 0;
    const stillAi = this.probeLiveSpeakerState().activeSources > 0;
    if (this.state.aiSpeaking !== stillAi) { this.state.aiSpeaking = stillAi; this._emitVoiceHealthUpdate({ aiSpeaking: stillAi }); }
    this._syncAiDrainWatch();
  }

  setLocalSpeechMonitor(active) {
    this._localSpeechWatching = !!active && this.isVoiceCallActive();
    this._syncAiDrainWatch();
  }

  _emitVoiceHealthUpdate(extra = {}) {
    const s = this.state;
    this.onVoiceState({
      state: s.voiceState, detail: s.voiceDetail, active: s.voiceActive, muted: s.voiceMuted,
      aiSpeaking: s.aiSpeaking, userSpeaking: s.userSpeaking, explicitOff: s.voiceExplicitOff,
      awaitingGesture: !!s.voiceAwaitingGesture, taskWaking: !!s.taskWaking, taskState: s.taskState || "",
      pendingVoiceStart: !!s.pendingVoiceStart, micError: s.voiceMicError, errorCode: s.voiceErrorCode,
      error: s.voiceError, voiceOwned: s.voiceOwned, slowConnect: s.voiceSlowConnect,
      uplinkStalled: s.voiceUplinkStalled, audioSuspended: s.voiceAudioSuspended,
      uplinkFrames: s.voiceUplinkFrames, ctxState: s.voiceCtxState, diagReason: s.voiceDiagReason,
      trackReadyState: s.voiceTrackReadyState, lastStopReason: s.voiceLastStopReason,
      nativeResumeCount: s.voiceNativeResumeCount, framesPlayed: s.voiceFramesPlayed, wsConnectMs: s.voiceConnectMs,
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
    const { connectWarnMs, uplinkZeroWarnMs, uplinkStallWarnMs } = getVoiceDiagThresholds();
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
    if (eng) {
      if (typeof eng.ctxState === "string") this.state.voiceCtxState = eng.ctxState;
      if (typeof eng.trackReadyState === "string") this.state.voiceTrackReadyState = eng.trackReadyState;
      if (typeof eng.lastStopReason === "string") this.state.voiceLastStopReason = eng.lastStopReason;
      if (typeof eng.nativeResumeCount === "number") this.state.voiceNativeResumeCount = eng.nativeResumeCount;
      if (typeof eng.framesPlayed === "number") this.state.voiceFramesPlayed = eng.framesPlayed;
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
      const isDocHidden = typeof document !== "undefined" && document.visibilityState === "hidden";
      const shouldExpectFrames = !!diag.active && diag.ready !== false && !diag.muted && !diag.uplinkPaused;
      if (!shouldExpectFrames) {
        this._uplinkZeroSince = 0; this._trackEndedSince = 0; this._lastUplinkFrames = eng.uplinkFrames; this._lastUplinkGrowthAt = now;
        return;
      }
      if (isDocHidden) { this._lastUplinkGrowthAt = now; this._trackEndedSince = 0; return; }
      const trackEnded = eng.trackReadyState === "ended", sdkStalled = !!diag.uplinkStalled;
      if (eng.uplinkFrames > 0) {
        this._uplinkZeroSince = 0;
        const grew = this._lastUplinkFrames === null || eng.uplinkFrames > this._lastUplinkFrames;
        if (grew) { this._lastUplinkFrames = eng.uplinkFrames; this._lastUplinkGrowthAt = now; }
        this._trackEndedSince = trackEnded ? (this._trackEndedSince || now) : 0;
        const trackEndedStalled = trackEnded && (sdkStalled || (now - this._trackEndedSince) >= Math.min(1200, uplinkStallWarnMs));
        const stallElapsed = this._lastUplinkGrowthAt ? (now - this._lastUplinkGrowthAt) : 0;
        if (sdkStalled || trackEndedStalled || (!grew && stallElapsed >= uplinkStallWarnMs)) {
          const reason = trackEnded ? "track_ended" : "uplink_stalled_midcall";
          if (!this.state.voiceUplinkStalled || this.state.voiceDiagReason !== reason) {
            this.state.voiceUplinkStalled = true; this.state.voiceDiagReason = reason;
            this.state.voiceDetail = "麦克风收音已中断，点顶部橘色按钮重连";
            console.warn(`[kids-island][voice-diag] ${trackEnded ? "voice_uplink_track_ended" : "voice_uplink_stalled_midcall"}`, {
              uplinkFrames: eng.uplinkFrames, trackReadyState: this.state.voiceTrackReadyState, lastStopReason: this.state.voiceLastStopReason,
              sdkStalled, elapsedMs: stallElapsed, ctxState: this.state.voiceCtxState, androidWebView: this.state.androidWebView,
            });
            this._emitVoiceHealthUpdate();
          }
        } else if (grew && this.state.voiceUplinkStalled) {
          this.state.voiceUplinkStalled = false;
          if (!this.state.voiceAudioSuspended) { this.state.voiceDiagReason = ""; this.state.voiceDetail = ""; }
          console.info("[kids-island][voice-diag] voice_uplink_recovered", { uplinkFrames: eng.uplinkFrames, trackReadyState: this.state.voiceTrackReadyState, ctxState: this.state.voiceCtxState });
          this._emitVoiceHealthUpdate();
        }
      } else {
        this._lastUplinkFrames = 0; this._lastUplinkGrowthAt = now;
        if (!this._uplinkZeroSince) this._uplinkZeroSince = now;
        const zeroElapsed = now - this._uplinkZeroSince;
        if (zeroElapsed >= uplinkZeroWarnMs && !this.state.voiceUplinkStalled) {
          this.state.voiceUplinkStalled = true;
          this.state.voiceDiagReason = suspended ? "audio_suspended" : "uplink_zero_frames";
          this.state.voiceDetail = suspended ? "声音已暂停且无收音，点顶部按钮恢复" : "未收到麦克风声音，点顶部橘色按钮重连";
          console.warn("[kids-island][voice-diag] voice_uplink_zero", { uplinkFrames: 0, ctxState: this.state.voiceCtxState, audioSuspended: suspended, elapsedMs: zeroElapsed, androidWebView: this.state.androidWebView });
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

  async captureDomSnapshot(baseSnap = null, params = {}) {
    if (this._destroyed || !this.onDomSnapshot) return null;
    try {
      const res = await this.onDomSnapshot(baseSnap, params && typeof params === "object" ? params : {});
      return res && typeof res === "object" ? res : null;
    } catch (e) {
      return null;
    }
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

  _handleLateSdkScriptLoad(lateApi, meta = {}) {
    if (this._destroyed || !lateApi || this.state.status === "connected") return;
    this.state.sdkScriptPending = false;
    if (meta && typeof meta.loadMs === "number") {
      this.state.sdkLoadMs = meta.loadMs;
    }
    this.init({ consent: false }).then((st) => {
      if (this._destroyed || !st || st.status !== "connected") return;
      this.state.sdkLateRecovered = true;
      this.state.voiceSlowConnect = false;
      if (this.state.voiceDiagReason === "sdk_load_timeout") this.state.voiceDiagReason = "";
      console.info("[kids-island][voice-diag] sdk_late_recovered", {
        loadMs: this.state.sdkLoadMs,
        voiceOwned: !!this.state.voiceOwned,
        voiceState: this.state.voiceState,
      });
      this.onStatusChange(this.getState());
      this._emitVoiceHealthUpdate();
      this.onLateRecovered(this.getState());
    }).catch(() => {});
  }

  async _runInit({ consent = false } = {}) {
    const prefOff = isUserExplicitOffPref();
    const canHosted = isHostedTongluOrigin() || !!(window.SupaiSiteSDK && typeof window.SupaiSiteSDK.create === "function");
    if (canHosted && !prefOff && !this._sessionExplicitOff) {
      clearPlatformVoiceOffKey();
      this.state.taskWaking = true;
    }
    this.state.status = "loading";
    this.onStatusChange(this.getState());
    const { sdkLoadTimeoutMs } = getVoiceDiagThresholds();
    const loadRes = await loadPlatformSdkScript({
      timeoutMs: sdkLoadTimeoutMs,
      onLateLoad: (lateApi, meta) => this._handleLateSdkScriptLoad(lateApi, meta),
    });
    const api = loadRes && loadRes.api ? loadRes.api : null;
    if (loadRes && typeof loadRes.loadMs === "number") {
      this.state.sdkLoadMs = loadRes.loadMs;
    }
    if (!api || typeof api.create !== "function") {
      const hadPending = !!this.state.pendingVoiceStart;
      this.state.pendingVoiceStart = false;
      this.state.taskWaking = false;
      this._stopTaskWakePoll();
      this.state.available = false;
      if (loadRes && loadRes.timedOut) {
        this.state.sdkScriptPending = true;
        this.state.status = "error";
        this.state.detail = "sdk_load_timeout";
        this.state.voiceSlowConnect = true;
        this.state.voiceDiagReason = "sdk_load_timeout";
      } else {
        this.state.sdkScriptPending = false;
        this.state.status = "unavailable";
        this.state.detail = (loadRes && loadRes.failed) ? "sdk_script_error" : "sdk_not_present";
      }
      if (hadPending) {
        console.warn("[kids-island][voice-diag] pending_voice_start_cleared_on_init_fail", {
          status: this.state.status,
          detail: this.state.detail,
        });
      }
      window.__kidsSupaiSdk = this;
      this.onStatusChange(this.getState());
      return this.getState();
    }
    this.state.sdkScriptPending = false;
    this.state.available = true;
    await ensureSdkContextMod();

    const actions = {
      open_lesson: (params) => this._runAction("open_lesson", params),
      open_level: (params) => this._runAction("open_lesson", params),
      navigate_stage: (params) => this._runAction("navigate_stage", params),
      click_stage_action: (params) => this._runAction("click_stage_action", params),
      voice_interact: (params) => this._runAction("click_stage_action", params),
      get_stage_actions: (params) => this._runAction("get_stage_actions", params),
      stage_command: (params) => this._runAction("stage_command", params),
      "stage.act": (params) => this._runAction("stage.act", params),
      stage_act: (params) => this._runAction("stage.act", params),
      read_aloud: (params) => this._runAction("read_aloud", params),
      stage_eval: (params) => this._runAction("stage_eval", params),
      frontend_eval: (params) => this._runAction("stage_eval", params),
      remix_lesson: (params) => this._runAction("remix_lesson", params),
      add_level: (params) => this._runAction("add_level", params),
      voice_answer: (params) => this._runAction("voice_answer", params),
    };

    if (!this.sdk) {
      const prefOff = isUserExplicitOffPref();
      let vtMode = "wake_word";
      try { if (localStorage.getItem("kids-island:voice-trigger-mode") === "free_talk") vtMode = "free_talk"; } catch (e) {}
      this.sdk = api.create({
        voiceDefaultOn: !prefOff, autoConnect: true, pollIntervalMs: 1200, stateIntervalMs: 15000,
        wakeWords: ["波波", "宝宝", "伯伯", "播播"], voiceTriggerMode: vtMode, replyWindowMs: 6000, voicePromptBar: false,
        onVoiceInteractionState: (st) => this.onVoiceInteractionState(st), getState: () => this.getCompactSnapshot(),
        actions,
        onAction: (name, params) => this._runAction(name, params),
        onNavigate: this.onNavigate ? (url) => (this._blockIfVoiceOff() || this.onNavigate(url)) : undefined,
        onScreenshot: this.captureCanvasDataUrl
          ? async (opts) => this.captureCanvasDataUrl(opts || {})
          : undefined,
        onDomSnapshot: this.onDomSnapshot
          ? async (baseSnap, params) => this.captureDomSnapshot(baseSnap, params)
          : undefined,
        onVoiceState: (vs) => {
          const { stateName, aiSpeaking, userSpeaking } = extractSdkSpeakerFlags(vs);
          const isErr = stateName === "error" || !!(vs && vs.micError);
          if (vs && typeof vs.uplinkPaused === "boolean") {
            this.state.uplinkPaused = vs.uplinkPaused;
          }
          if (GESTURE_VOICE_STATES.has(stateName)) {
            this._stopHealthMonitor();
            this._resetVoiceHealth();
            this.state.taskWaking = false;
            this._stopTaskWakePoll();
            this._armGestureResume(vs && vs.detail);
            return;
          }
          if (isErr) {
            this.cancelPendingOutbound("sdk_voice_error");
            this._stopHealthMonitor(); this._resetVoiceHealth(); this._disarmGestureResume();
            const c = classifySdkVoiceError(vs);
            Object.assign(this.state, { voiceState: "error", voiceDetail: c.detail, voiceActive: false, voiceMuted: false, aiSpeaking: false, userSpeaking: false, voiceExplicitOff: !!(vs && vs.explicitOff), voiceMicError: c.micError, voiceErrorCode: c.code, voiceError: c.message });
            console.info("[kids-island][voice-sdk] onVoiceState error", { code: c.code, micError: c.micError, detail: c.detail.slice(0, 80) });
            this._emitVoiceHealthUpdate({ ...(vs && typeof vs === "object" ? vs : {}), state: "error", active: false, muted: false, aiSpeaking: false, userSpeaking: false, micError: c.micError, errorCode: c.code, error: c.message, detail: c.detail, diagReason: c.code });
            return;
          }
          const prevState = this.state.voiceState;
          if (stateName === "off" && this.state.voiceAwaitingGesture && !(vs && vs.explicitOff)) return;
          this.state.voiceState = stateName;
          this.state.voiceDetail = (vs && vs.detail) ? sanitizeDiagDetail(vs.detail, 200) : "";
          this.state.voiceActive = vs && typeof vs.active === "boolean"
            ? vs.active
            : isSdkVoiceConnectedState(stateName);
          this.state.voiceMuted = !!(vs && vs.muted);
          let effAi = aiSpeaking;
          let effUser = userSpeaking;
          if (this.state.voiceActive && !effAi) {
            const live = this.probeLiveSpeakerState();
            if (live.activeSources > 0) effAi = true;
            else if (prevState === "speaking" || stateName === "off") this._aiTranscriptHoldUntil = 0;
          } else if (effAi) {
            this._aiTranscriptHoldUntil = 0;
          }
          this.state.aiSpeaking = effAi;
          this.state.userSpeaking = effUser;
          this.state.voiceExplicitOff = (this.state.pendingVoiceStart && stateName === "off")
            ? false
            : (!!(vs && vs.explicitOff) || (stateName === "off" && (this.state.voiceExplicitOff || isUserExplicitOffPref())));
          if (this.state.voiceExplicitOff) {
            this._disarmGestureResume();
            this._stopTaskWakePoll();
            this.state.taskWaking = false;
          }
          this.state.voiceMicError = false;
          this.state.voiceErrorCode = "";
          this.state.voiceError = "";
          if (vs && typeof vs.audioSuspended === "boolean") {
            this.state.voiceAudioSuspended = vs.audioSuspended;
            if (vs.audioSuspended) this.state.voiceDiagReason = "audio_suspended";
          }
          if (stateName === "connecting") {
            this._disarmGestureResume();
            if (prevState !== "connecting") {
              this._resetVoiceHealth({ keepConnectStart: false });
              this.state.voiceConnectStartedAt = Date.now();
            }
            this._ensureHealthMonitor();
          } else if (this.state.voiceActive && !this.state.voiceExplicitOff) {
            this._disarmGestureResume();
            this.state.taskWaking = false;
            this._stopTaskWakePoll();
            if (this.state.voiceConnectStartedAt && !this.state.voiceConnectedAt) {
              this.state.voiceConnectedAt = Date.now();
              this.state.voiceConnectMs = Math.max(0, this.state.voiceConnectedAt - this.state.voiceConnectStartedAt);
            }
            this.state.voiceSlowConnect = false;
            if (this.state.voiceDiagReason === "ws_connect_slow") this.state.voiceDiagReason = "";
            this._ensureHealthMonitor();
            this._syncAiDrainWatch();
          } else {
            this.cancelPendingOutbound(this.state.voiceExplicitOff ? "user_voice_off" : `sdk_voice_${stateName || "off"}`);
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
          if (tr && tr.role === "assistant" && !this._canOutboundToAgent()) return;
          this.onTranscript(tr);
        },
        onStopPlayback: (info) => {
          this.noteStopPlayback();
          this.onStopPlayback(info || {});
        },
      });
      this.state.clientId = this.sdk.clientId || null;
    }

    try {
      const info = await this.sdk.init({ consent });
      try { this.onSdkReady(this.sdk, info); } catch (e) {}
      this.state.httpStatus = 200;
      this.state.permissions = Array.isArray(info && info.permissions) ? info.permissions.slice() : [];
      this.state.taskNo = info && info.task_no != null ? info.task_no : null;
      this.state.taskState = String((info && info.task_state) || "").toLowerCase();
      this.state.taskWoken = !!(info && info.woken);
      this.state.voiceDefaultOn = !(info && info.voice_default_on === false);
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
      const userClosedNow = !!(this._sessionExplicitOff || isUserExplicitOffPref());
      if (userClosedNow && !this.state.voiceActive) {
        this.state.voiceExplicitOff = true;
      }
      const taskStillBooting = !!(ownsVoice && !userClosedNow && !this.state.voiceActive && ((this.state.taskState && WAKING_TASK_STATES.has(this.state.taskState)) || (info && info.task_ready === false)));
      this.state.taskWaking = taskStillBooting;
      window.__kidsSupaiSdkVoiceOwned = ownsVoice;
      window.__kidsSupaiSdk = this;
      console.info("[kids-island][voice-diag] sdk_init_ok", {
        httpStatus: 200,
        status: this.state.status,
        permissionsCount: this.state.permissions.length,
        voiceOwned: ownsVoice,
        taskState: this.state.taskState || "",
        taskWaking: taskStillBooting,
        voiceDefaultOn: this.state.voiceDefaultOn,
      });
      if (ownsVoice && (this.state.voiceState === "connecting" || this.state.voiceActive)) {
        this._ensureHealthMonitor();
      }
      if (taskStillBooting) {
        this.onStatusChange(this.getState());
        this._emitVoiceHealthUpdate();
        this._scheduleTaskWakePoll();
        return this.getState();
      }
      this._stopTaskWakePoll();
      const pendingStart = !!(this.state.pendingVoiceStart && !this.state.voiceExplicitOff);
      const serverStalePrefOff = !!(info && info.voice_enabled_pref === false && info.voice_default_on !== false && !userClosedNow && (!this.state.voiceDetail || this.state.voiceDetail === "user_disabled"));
      const defaultStart = !!(this.state.voiceDefaultOn && !userClosedNow && this.state.voiceState !== "error" && !this.state.voiceMicError && (!this.state.voiceExplicitOff || serverStalePrefOff));
      const shouldAutoStart = !!(ownsVoice && (pendingStart || defaultStart) && !this.state.voiceActive && this.state.voiceState !== "connecting" && !this.state.voiceAwaitingGesture);
      if (shouldAutoStart) {
        const pendingEp = this._pendingVoiceEpoch;
        this.state.pendingVoiceStart = false;
        if (serverStalePrefOff) {
          this.state.voiceExplicitOff = false;
          clearPlatformVoiceOffKey();
          if (typeof fetch === "function" && isHostedTongluOrigin() && !window.__kidsCallMock) {
            fetch("/_supai/agent/voice-pref", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ voice_enabled: true }) }).catch(() => {});
          }
        }
        console.info("[kids-island][voice-diag] voice_auto_dispatch", {
          reason: pendingStart ? "pending" : (serverStalePrefOff ? "default_override_stale_pref" : "default_on"),
          epoch: pendingEp,
          voiceState: this.state.voiceState,
          voiceActive: !!this.state.voiceActive,
        });
        this.onStatusChange(this.getState());
        const autoRun = this.setVoiceEnabled(true, { auto: !pendingStart });
        this._autoStartPromise = autoRun;
        try { await autoRun; } finally { if (this._autoStartPromise === autoRun) this._autoStartPromise = null; }
        return this.getState();
      }
      if (!ownsVoice && this.state.pendingVoiceStart) {
        this.state.pendingVoiceStart = false;
      }
      this.onStatusChange(this.getState());
      this._emitVoiceHealthUpdate();
      return this.getState();
    } catch (e) {
      const st = e && e.status ? Number(e.status) : null;
      const rawMsg = (e && e.message) ? String(e.message).slice(0, 200) : "init_failed";
      const hadPending = !!this.state.pendingVoiceStart;
      this.state.pendingVoiceStart = false;
      this.state.taskWaking = false;
      this._stopTaskWakePoll();
      this._pendingVoiceEpoch += 1;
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
      if (st === 403 || hadPending) {
        this.state.voiceState = "error";
        this.state.voiceActive = false;
        this.state.voiceErrorCode = st === 403 ? "permission-403" : (st ? `http_${st}` : "sdk_init_failed");
        this.state.voiceError = st === 403 ? "站点语音权限还没生效，请检查权限设置后重试" : "语音服务暂时没连上，请稍后点击重试";
        this.state.voiceDetail = this.state.voiceError;
      }
      window.__kidsSupaiSdkVoiceOwned = false;
      window.__kidsSupaiSdk = this;
      console.warn("[kids-island][voice-diag] sdk_init_failed", {
        httpStatus: st,
        status: this.state.status,
        voiceErrorCode: this.state.voiceErrorCode || "",
        hadPendingVoiceStart: hadPending,
      });
      this.onDiagError({ stage: "sdk_init", code: this.state.voiceErrorCode || `http_${st || "err"}`, detail: rawMsg });
      if (st === 403 || hadPending) {
        this._emitVoiceHealthUpdate({
          state: "error",
          active: false,
          muted: false,
          diagReason: this.state.voiceErrorCode || "sdk_init_failed",
        });
      }
      this.onStatusChange(this.getState());
      return this.getState();
    }
  }

  _blockIfVoiceOff(interactOnly = false) {
    if (!this.state.voiceExplicitOff && (interactOnly || !(isRealHost() && !this._canOutboundToAgent()))) return null;
    this.state.blockedOutboundCount += 1;
    this.state.lastBlockedReason = "voice_call_off";
    return { ok: false, blocked: true, error: "voice_call_off" };
  }

  async _runAction(name, params) {
    const p = params || {};
    const cs = Array.isArray(p.commands) ? p.commands : null;
    const isInteractOnly = name === "click_stage_action" || name === "voice_interact" || (name === "stage_command" && (p.op === "stage.interact" || (cs && cs.length > 0 && cs.every((c) => c && c.op === "stage.interact"))));
    const sw = STAGE_SWITCH_SDK_ACTIONS.has(name) || isInteractOnly || (name === "stage_command" && (p.op === "stage.show" || (cs && cs.some((c) => c && c.op === "stage.show"))));
    const blk = sw && this._blockIfVoiceOff(isInteractOnly);
    if (blk) return blk;
    this.state.actionCount += 1;
    return await this.onAction(name, p);
  }

  getCompactSnapshot() {
    let raw = {};
    try { raw = this.getSnapshot ? (this.getSnapshot() || {}) : {}; } catch (e) { raw = {}; }
    const c = _sdkCtxMod ? _sdkCtxMod.buildSdkPushSnapshot(raw) : fallbackCompactSnap(raw);
    const s = JSON.stringify(c);
    this.state.lastPushChars = s.length;
    this.state.lastPushBytes = typeof TextEncoder !== "undefined" ? new TextEncoder().encode(s).length : s.length * 2;
    return c;
  }

  async pushState({ notifyAgent = false, summary = "", force = false } = {}) {
    if (!this.sdk || this.state.status !== "connected") return null;
    if (!this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1;
      this.state.lastBlockedReason = "voice_call_off";
      return null;
    }
    const epoch = this._voiceEpoch;
    const cleanSummary = String(summary || "").slice(0, notifyAgent ? 200 : 120);
    const compact = this.getCompactSnapshot();
    const sig = _sdkCtxMod ? _sdkCtxMod.sdkSnapshotSignature(compact) : JSON.stringify(compact);
    if (!notifyAgent && !force && !cleanSummary && this._lastPushedSig && sig === this._lastPushedSig) {
      this.state.dedupedPushCount += 1;
      return { ok: true, deduped: true };
    }
    if (epoch !== this._voiceEpoch || !this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1;
      this.state.lastBlockedReason = "voice_call_off";
      return null;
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

  async notifyMajorEvent(opts = {}) {
    if (!this.sdk || this.state.status !== "connected") return { ok: false, delivered: false, reason: "sdk_not_connected" };
    if (!this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1; this.state.lastBlockedReason = "voice_call_off";
      return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
    }
    const ep = this._voiceEpoch, mod = await ensureSdkContextMod();
    if (ep !== this._voiceEpoch || !this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1; this.state.lastBlockedReason = "voice_call_off_mid_async";
      return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
    }
    if (mod && mod.sendMajorEvent) return mod.sendMajorEvent(this, opts);
    const res = await this.pushState({ notifyAgent: opts.wakeAgent !== false, summary: String(opts.suggestedSpeech || opts.title || "").slice(0, 120), force: true });
    return res ? { ok: true, delivered: true, res } : { ok: false, delivered: false, reason: "push_failed" };
  }

  async reportTemplateSpeechEvent(opts = {}) {
    if (!this.sdk || this.state.status !== "connected") return { ok: false, delivered: false, reason: "sdk_not_connected" };
    if (!this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1; this.state.lastBlockedReason = "voice_call_off";
      return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
    }
    const ep = this._voiceEpoch, mod = await ensureSdkContextMod();
    if (ep !== this._voiceEpoch || !this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1; this.state.lastBlockedReason = "voice_call_off_mid_async";
      return { ok: false, delivered: false, blocked: true, reason: "voice_call_off" };
    }
    return mod && mod.sendTemplateSpeechEvent ? mod.sendTemplateSpeechEvent(this, opts) : this.notifyMajorEvent({ ...opts, wakeAgent: false });
  }

  syncUserAction(ev = {}, pageCtx = {}, opts = {}) {
    if (!this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1; this.state.lastBlockedReason = "voice_call_off";
      return Promise.resolve({ ok: false, blocked: true, reason: "voice_call_off" });
    }
    return ensureSdkContextMod().then((m) => (m && m.queueUserAction ? m.queueUserAction(this, ev, pageCtx, opts) : null));
  }

  requestAiYieldForLocalSpeech(reason = "user_local_priority") {
    if (!this._canOutboundToAgent()) return { ok: false, called: false, method: "none" };
    const ws = typeof window !== "undefined" ? window.supai : null;
    for (const obj of [this.sdk, ws, ws && ws.voice]) {
      if (!obj) continue;
      for (const fn of ["stopPlayback", "interruptPlayback", "interrupt"]) {
        if (typeof obj[fn] === "function") {
          try {
            obj[fn]({ reason: String(reason) });
            this.state.localPriorityYieldCount += 1;
            this._aiTranscriptHoldUntil = 0;
            this.state.aiSpeaking = false;
            if (this.state.voiceState === "speaking") this.state.voiceState = "listening";
            return { ok: true, called: true, method: fn };
          } catch (e) {}
        }
      }
    }
    return { ok: true, called: false, method: "none" };
  }

  _callSdkLocalSpeech(methodName, p) {
    if (!this._canOutboundToAgent()) {
      this.state.blockedOutboundCount += 1;
      this.state.lastBlockedReason = "voice_call_off";
      return { ok: false, blocked: true, sdkMethodCalled: false, unifiedCalled: false, reason: "voice_call_off" };
    }
    let ok = false, unifiedOk = false;
    const ws = typeof window !== "undefined" ? window.supai : null;
    const up = {
      speaking: !!(p && p.speaking),
      text: String((p && (p.text || p.currentText || p.lastSpokenText)) || "").slice(0, 120),
      ts: (p && Number.isFinite(Number(p.ts))) ? Number(p.ts) : Date.now(),
      protectTerms: Array.isArray(p && p.protectTerms) ? p.protectTerms.map((t) => String(t || "").trim().slice(0, 24)).filter(Boolean).slice(0, 12) : [],
    };
    try {
      const fn = (this.sdk && this.sdk.reportLocalSpeech) || (ws && ws.reportLocalSpeech);
      if (typeof fn === "function") { fn.call(this.sdk && this.sdk.reportLocalSpeech ? this.sdk : ws, up); unifiedOk = true; this.state.localSpeechUnifiedReports += 1; }
    } catch (e) {}
    try {
      const fn = (this.sdk && this.sdk[methodName]) || (ws && ws[methodName]);
      if (typeof fn === "function") { fn.call(this.sdk && this.sdk[methodName] ? this.sdk : ws, p); ok = true; }
    } catch (e) {}
    if (this.sdk && this.state.status === "connected" && this._canOutboundToAgent()) this.pushState({ notifyAgent: false, summary: "" }).catch(() => {});
    return { ok: true, sdkMethodCalled: ok || unifiedOk, unifiedCalled: unifiedOk };
  }

  reportLocalSpeechStart(ls = {}, protectTerms = []) {
    this.state.localSpeechReportStarts += 1;
    const text = String(ls.text || ls.currentText || "").slice(0, 120);
    return this._callSdkLocalSpeech("reportLocalSpeechStart", {
      speaking: true, text, ts: ls.ts != null ? Number(ls.ts) : Date.now(),
      protectTerms: Array.isArray(protectTerms) ? protectTerms : [],
      currentText: text, lastSpokenText: String(ls.lastSpokenText || "").slice(0, 120), source: String(ls.source || "local"),
    });
  }

  reportLocalSpeechEnd(ls = {}, protectTerms = []) {
    this.state.localSpeechReportEnds += 1;
    const endedAt = ls.endedAt || Date.now();
    return this._callSdkLocalSpeech("reportLocalSpeechEnd", {
      speaking: false, text: "", ts: endedAt,
      protectTerms: Array.isArray(protectTerms) ? protectTerms : [],
      currentText: "", lastSpokenText: String(ls.lastSpokenText || "").slice(0, 120), endedAt, source: String(ls.source || "local"),
    });
  }

  _failStartVoice(errSource, logTag) {
    this._stopHealthMonitor(); this._resetVoiceHealth();
    const c = classifySdkVoiceError(errSource);
    Object.assign(this.state, { voiceState: "error", voiceActive: false, voiceExplicitOff: false, voiceMicError: c.micError, voiceErrorCode: c.code, voiceError: c.message, voiceDetail: c.detail, voiceDiagReason: c.code });
    console.info(`[kids-island][voice-sdk] ${logTag}`, { code: c.code, micError: c.micError, detail: c.detail.slice(0, 80) });
    this._emitVoiceHealthUpdate({ state: "error", active: false, muted: false, explicitOff: false, micError: c.micError, errorCode: c.code, error: c.message, detail: c.detail, diagReason: c.code });
    return { ...this.getState(), ok: false, connected: false, error: c.message, errorCode: c.code, micError: c.micError, detail: c.detail };
  }

  async setVoiceEnabled(enabled, { auto = false } = {}) {
    const flag = !!enabled;
    if (!flag) this.cancelPendingVoiceStart("set_voice_disabled");
    if (!this.sdk) return flag ? { ...this.getState(), ok: false, connected: false, error: "语音服务未就绪", errorCode: "sdk-unavailable", micError: false, detail: "语音服务未就绪" } : { ...this.getState(), ok: true, connected: false, error: "", errorCode: "", micError: false };
    if (!flag) {
      this.cancelPendingOutbound("user_voice_off");
      this._stopHealthMonitor(); this._resetVoiceHealth(); this._disarmGestureResume(); this._stopTaskWakePoll();
      Object.assign(this.state, { taskWaking: false, voiceMicError: false, voiceErrorCode: "", voiceError: "", voiceActive: false, voiceMuted: false, aiSpeaking: false, userSpeaking: false, voiceExplicitOff: true, voiceState: "off", voiceDetail: "" });
      this.sdk.stopVoice();
      this._emitVoiceHealthUpdate({ state: "off", active: false, muted: false, aiSpeaking: false, userSpeaking: false, explicitOff: true, detail: "" });
      return { ...this.getState(), ok: true, connected: false, error: "", errorCode: "", micError: false };
    }
    try { if (typeof this.sdk.setStateSyncEnabled === "function") this.sdk.setStateSyncEnabled(true); } catch (e) {}
    const opEpoch = ++this._voiceOpEpoch;
    this._sessionExplicitOff = false; this._disarmGestureResume(); this._resetVoiceHealth();
    this.state.voiceExplicitOff = false;
    Object.assign(this.state, { pendingVoiceStart: false, voiceConnectStartedAt: Date.now(), voiceMicError: false, voiceErrorCode: "", voiceError: "" });
    if (this.state.voiceOwned) this._ensureHealthMonitor();
    try {
      const res = await this.sdk.startVoice({ explicit: !auto });
      if (opEpoch !== this._voiceOpEpoch || this.state.voiceExplicitOff) {
        try { this.sdk.stopVoice(); } catch (e) {}
        return { ...this.getState(), ok: true, connected: false, cancelled: true, error: "", errorCode: "", micError: false };
      }
      if (auto && (this.state.voiceAwaitingGesture || GESTURE_VOICE_STATES.has(this.state.voiceState) || isGestureBlockedError(res))) {
        this._stopHealthMonitor(); this._armGestureResume(res && (res.detail || res.message));
        return { ...this.getState(), ok: true, connected: false, awaitingGesture: true, error: "", errorCode: "", micError: false };
      }
      if (res === false || (res && typeof res === "object" && res.ok === false) || this.state.voiceState === "error" || this.state.voiceMicError) {
        const errSource = (res && typeof res === "object" && (res.error || res.detail || res.micError || res.code || res.name))
          ? { ...res, detail: res.detail || res.error || this.state.voiceDetail || this.state.voiceError, micError: !!(res.micError || this.state.voiceMicError), errorCode: res.errorCode || res.code || this.state.voiceErrorCode }
          : { state: "error", detail: this.state.voiceDetail || this.state.voiceError, micError: this.state.voiceMicError, errorCode: this.state.voiceErrorCode };
        return this._failStartVoice(errSource, "startVoice failed result");
      }
      const resState = res && typeof res === "object" && typeof res.state === "string" ? res.state.toLowerCase() : "";
      if (resState && (this.state.voiceState === "off" || !this.state.voiceState)) this.state.voiceState = resState;
      const connected = isSdkVoiceConnectedState(this.state.voiceState) || this.state.voiceActive || (typeof this.sdk.isVoiceActive === "function" && !!this.sdk.isVoiceActive()) || !!(res && typeof res === "object" && (res.active === true || isSdkVoiceConnectedState(resState)));
      if (connected) {
        if (this.state.voiceState === "off" || !this.state.voiceState) this.state.voiceState = "listening";
        Object.assign(this.state, { voiceActive: true, voiceExplicitOff: false, taskWaking: false });
        this._stopTaskWakePoll(); this._emitVoiceHealthUpdate();
        return { ...this.getState(), ok: true, connected: true, pending: false, error: "", errorCode: "", micError: false };
      }
      if (this.state.voiceState === "connecting" || (res && typeof res === "object" && res.pending === true)) {
        Object.assign(this.state, { voiceState: "connecting", voiceExplicitOff: false });
        return { ...this.getState(), ok: true, connected: false, pending: true, error: "", errorCode: "", micError: false };
      }
      return this._failStartVoice({ detail: this.state.voiceDetail || "语音未成功连接，请点击重试" }, "startVoice did not connect");
    } catch (err) {
      if (auto && (this.state.voiceAwaitingGesture || isGestureBlockedError(err))) {
        this._stopHealthMonitor(); this._armGestureResume(err && (err.detail || err.message));
        return { ...this.getState(), ok: true, connected: false, awaitingGesture: true, error: "", errorCode: "", micError: false };
      }
      return this._failStartVoice(err, "startVoice rejected");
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
    this._destroyed = true;
    this.state.pendingVoiceStart = false;
    this.state.taskWaking = false;
    this._disarmGestureResume();
    this._stopTaskWakePoll();
    this._pendingVoiceEpoch += 1;
    this._voiceOpEpoch += 1;
    if (this._actT) { clearTimeout(this._actT); this._actT = null; }
    if (this._actQ) this._actQ.length = 0;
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
