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

// 内联轻量能力探测，避免首屏静态 import 28KB 的 speak-voice-router.js（目标 #737 按需懒加载）
function detectUplinkPauseCapability(sdk) {
  if (!sdk || typeof sdk !== "object") {
    return { method: "none", supported: false, apply: () => false };
  }
  if (typeof sdk.setUplinkPaused === "function") {
    return {
      method: "setUplinkPaused",
      supported: true,
      apply: (paused, reason) => { sdk.setUplinkPaused(!!paused, reason); return true; },
    };
  }
  if (typeof sdk.setMicPaused === "function") {
    return {
      method: "setMicPaused",
      supported: true,
      apply: (paused, reason) => { sdk.setMicPaused(!!paused, reason); return true; },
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
    };
  }
  if (typeof sdk.setMuted === "function") {
    return {
      method: "setMuted",
      supported: true,
      apply: (paused) => { sdk.setMuted(!!paused); return true; },
    };
  }
  return { method: "none", supported: false, apply: () => false };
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
    s.onload = () => resolve(window.SupaiSiteSDK || null);
    s.onerror = () => resolve(null);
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
  }) {
    this.getSnapshot = getSnapshot || (() => ({}));
    this.captureCanvasDataUrl = captureCanvasDataUrl || null;
    this.onAction = onAction || (async () => ({ ok: false, error: "no_handler" }));
    this.onNavigate = onNavigate || null;
    this.onVoiceState = onVoiceState || (() => {});
    this.onTranscript = onTranscript || (() => {});

    this.sdk = null;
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
      uplinkPaused: false,
      uplinkPauseMethod: "none",
      uplinkPauseReason: "",
      clientId: null,
      actionCount: 0,
      pushCount: 0,
      notifyCount: 0,
      lastNotifySummary: "",
      lastNotifyAt: 0,
    };
  }

  async init({ consent = false } = {}) {
    if (this.state.status === "loading") return this.getState();
    this.state.status = "loading";
    const api = await loadPlatformSdkScript();
    if (!api || typeof api.create !== "function") {
      this.state.available = false;
      this.state.status = "unavailable";
      this.state.detail = "sdk_not_present";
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
        getState: () => this.getSnapshot(),
        actions,
        onAction: (name, params) => this._runAction(name, params),
        onNavigate: this.onNavigate ? (url) => this.onNavigate(url) : undefined,
        onScreenshot: this.captureCanvasDataUrl
          ? async (opts) => this.captureCanvasDataUrl(opts || {})
          : undefined,
        onVoiceState: (vs) => {
          this.state.voiceState = (vs && vs.state) || "off";
          this.state.voiceDetail = (vs && vs.detail) || "";
          this.state.voiceActive = !!(vs && vs.active);
          this.state.voiceMuted = !!(vs && vs.muted);
          this.state.voiceExplicitOff = !!(vs && vs.explicitOff);
          this.onVoiceState({ ...vs, voiceOwned: this.state.voiceOwned });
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
      if (this.sdk && typeof this.sdk.isVoiceActive === "function" && this.sdk.isVoiceActive()) {
        this.state.voiceActive = true;
        if (this.state.voiceState === "off") this.state.voiceState = "listening";
      }
      window.__kidsSupaiSdkVoiceOwned = ownsVoice;
      window.__kidsSupaiSdk = this;
      // 补发一次带最新 voiceOwned/voiceActive 的回调，避免 sdk.init() 内部同步回调时 voiceOwned 尚未就绪
      this.onVoiceState({
        state: this.state.voiceState,
        detail: this.state.voiceDetail,
        active: this.state.voiceActive,
        explicitOff: this.state.voiceExplicitOff,
        voiceOwned: this.state.voiceOwned,
      });
      return this.getState();
    } catch (e) {
      const st = e && e.status ? Number(e.status) : null;
      this.state.httpStatus = st;
      this.state.detail = (e && e.message) ? String(e.message).slice(0, 200) : "init_failed";
      this.state.status = st === 403 ? "not_approved" : (st === 404 ? "unavailable" : "error");
      this.state.voiceOwned = false;
      window.__kidsSupaiSdkVoiceOwned = false;
      return this.getState();
    }
  }

  async _runAction(name, params) {
    this.state.actionCount += 1;
    return await this.onAction(name, params || {});
  }

  async pushState({ notifyAgent = false, summary = "" } = {}) {
    if (!this.sdk || this.state.status !== "connected") return null;
    const cleanSummary = String(summary || "").slice(0, 280);
    try {
      const res = await this.sdk.pushState({ notifyAgent: !!notifyAgent, summary: cleanSummary });
      this.state.pushCount += 1;
      if (notifyAgent) {
        this.state.notifyCount += 1;
        this.state.lastNotifySummary = cleanSummary;
        this.state.lastNotifyAt = Date.now();
      }
      return res;
    } catch (e) {
      return null;
    }
  }

  async setVoiceEnabled(enabled) {
    if (!this.sdk) return this.getState();
    if (enabled) {
      await this.sdk.startVoice({ explicit: true }).catch(() => {});
    } else {
      this.sdk.stopVoice();
    }
    return this.getState();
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

  setUplinkPaused(paused, reason = "") {
    const flag = !!paused;
    const cap = detectUplinkPauseCapability(this.sdk);
    this.state.uplinkPauseMethod = cap.method;
    this.state.uplinkPauseReason = String(reason || "");
    if (!cap.supported) {
      this.state.uplinkPaused = false;
      return { ok: false, method: "none" };
    }
    try {
      cap.apply(flag, reason);
      this.state.uplinkPaused = flag;
      if (cap.method === "setMuted") this.state.voiceMuted = flag;
      return { ok: true, method: cap.method };
    } catch (e) {
      return { ok: false, method: cap.method };
    }
  }

  destroy() {
    if (this.sdk && typeof this.sdk.destroy === "function") {
      try { this.sdk.destroy(); } catch (e) { /* ignore */ }
    }
    window.__kidsSupaiSdkVoiceOwned = false;
  }

  getState() {
    return { ...this.state, permissions: this.state.permissions.slice() };
  }
}
