/** 同路常开语音通话与语音代理适配层。 */

const DISABLED_KEY = "kids-island:vcall-disabled";
const isHostedOrigin = () => !/^(|localhost|127\.0\.0\.1|::1)$/.test((window.location && window.location.hostname) || "") || !!window.__kidsEnableSupaiSdk;

function storageGet(k) {
  try { return window.localStorage.getItem(k); } catch (e) { return null; }
}
function storageSet(k, v) {
  try { window.localStorage.setItem(k, v); } catch (e) { /* ignore */ }
}

export class VoiceCompanion {
  constructor({ getClientId, onStateChange, onTranscript, onCommand, onDiag }) {
    this.getClientId = getClientId || (() => "cli-local");
    this.onStateChange = onStateChange || (() => {});
    this.onTranscript = onTranscript || (() => {});
    this.onCommand = onCommand || (() => {});
    this.onDiag = onDiag || (() => {});

    this.state = {
      mode: "probing", // probing | tonglu_vcall | local_fallback | offline | user_off
      platformSupported: false,
      platformStatus: null,
      callActive: false,
      userDisabled: storageGet(DISABLED_KEY) === "1",
      offline: typeof navigator !== "undefined" ? navigator.onLine === false : false,
      asrSupported: !!(window.SpeechRecognition || window.webkitSpeechRecognition),
      listening: false,
      uplinkPaused: false,
      fallbackReason: null,
    };
    this.ws = null;
    this.recognition = null;
    this._boundOnline = () => this._handleNetwork(false);
    this._boundOffline = () => this._handleNetwork(true);
  }

  _emit() {
    this.onStateChange(this.getState());
  }

  _handleNetwork(isOffline) {
    this.state.offline = isOffline;
    if (isOffline) {
      this._closeWs();
      this.state.callActive = false;
      this.state.mode = "offline";
      this.state.fallbackReason = "network_offline";
      this._emit();
    } else {
      this.probeAndConnect();
    }
  }

  start() {
    window.addEventListener("online", this._boundOnline);
    window.addEventListener("offline", this._boundOffline);
    if (this.state.offline) {
      this.state.mode = "offline";
      this.state.fallbackReason = "network_offline";
      this._emit();
      return Promise.resolve(this.getState());
    }
    return this.probeAndConnect();
  }

  stop() {
    window.removeEventListener("online", this._boundOnline);
    window.removeEventListener("offline", this._boundOffline);
    this._closeWs();
    this.stopLocalAsr();
  }

  async probeAndConnect() {
    if (this.state.offline) {
      this.state.mode = "offline";
      this.state.fallbackReason = "network_offline";
      this._emit();
      return this.getState();
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 3000);
    try {
      const res = await fetch("/_supai/voice-call/info", {
        credentials: "same-origin",
        cache: "no-store",
        signal: ctrl.signal,
      });
      clearTimeout(timer);
      this.state.platformStatus = res.status;
      if (!res.ok) {
        this.state.platformSupported = false;
        this.state.callActive = false;
        if (res.status === 401) {
          this.state.mode = "auth_expired";
          this.state.fallbackReason = "platform_http_401";
          console.warn("[kids-island][voice-diag] voice_info_401", { status: 401, mode: this.state.mode });
          this.onDiag({ stage: "voice_probe", kind: "error", code: "auth_expired", detail: "登录已失效，请重新打开页面" });
        } else if (res.status === 403) {
          this.state.mode = "voice_error";
          this.state.fallbackReason = "platform_http_403";
          console.warn("[kids-island][voice-diag] voice_info_403", { status: 403, mode: this.state.mode });
        } else {
          this.state.mode = "local_fallback";
          this.state.fallbackReason = `platform_http_${res.status}`;
        }
        this._emit();
        return this.getState();
      }
      const info = await res.json().catch(() => ({}));
      const enabled = !!(info && (info.enabled === true || info.ws_path || info.ws_url || info.ticket_url));
      this.state.platformSupported = enabled;
      if (!enabled) {
        this.state.callActive = false;
        this.state.mode = "local_fallback";
        this.state.fallbackReason = "platform_voice_disabled";
        this._emit();
        return this.getState();
      }
      // 若同路平台官方 SupaiSiteSDK 已接管同源语音通话，避免重复建立第二条 WS，并对照 SDK 真实状态
      if (window.__kidsSupaiSdkVoiceOwned) {
        const sdkState = window.__kidsSupaiSdk && typeof window.__kidsSupaiSdk.getState === "function"
          ? window.__kidsSupaiSdk.getState()
          : null;
        const isErr = !!(sdkState && (sdkState.voiceState === "error" || sdkState.voiceMicError));
        const isActive = !!(sdkState && sdkState.voiceActive && !isErr);
        const explicitOff = !!(this.state.userDisabled || (sdkState && sdkState.voiceExplicitOff));
        this.state.callActive = !explicitOff && isActive;
        this.state.mode = explicitOff ? "user_off" : (isErr ? "voice_error" : (isActive ? "tonglu_vcall" : "local_fallback"));
        this.state.fallbackReason = isErr ? (sdkState.voiceErrorCode || "sdk_voice_error") : null;
        this._emit();
        return this.getState();
      }
      if (isHostedOrigin() && window.__kidsSupaiSdk) {
        this._closeWs();
        this.state.callActive = false;
        this.state.mode = this.state.userDisabled ? "user_off" : "probing";
        this.state.fallbackReason = this.state.userDisabled ? "user_disabled" : "waiting_for_sdk";
        this._emit();
        return this.getState();
      }
      // 对齐 #699 用户原话 1：除非用户显式关闭，默认自动开启常驻通话
      if (this.state.userDisabled) {
        this.state.callActive = false;
        this.state.mode = "user_off";
        this.state.fallbackReason = "user_disabled";
        this._emit();
        return this.getState();
      }
      await this._connectTongluVcall(info);
      return this.getState();
    } catch (e) {
      clearTimeout(timer);
      this.state.platformSupported = false;
      this.state.callActive = false;
      const isAuthSup = !!(e && e.message === "auth_expired_poll_suppressed");
      this.state.mode = isAuthSup ? "auth_expired" : (this.state.offline ? "offline" : "local_fallback");
      this.state.fallbackReason = isAuthSup ? "platform_http_401" : (e && e.name === "AbortError" ? "probe_timeout" : "probe_network_error");
      this.onDiag({ stage: "voice_probe", kind: isAuthSup ? "error" : "warn", code: isAuthSup ? "auth_expired" : this.state.fallbackReason, detail: (e && e.message) || this.state.fallbackReason });
      this._emit();
      return this.getState();
    }
  }

  async _connectTongluVcall(info = {}) {
    this._closeWs();
    try {
      const ticketPath = (info && info.ticket_url) || "/_supai/voice-call/ticket";
      const res = await fetch(ticketPath, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: this.getClientId() }),
      });
      if (!res.ok) {
        this.state.platformStatus = res.status;
        if (res.status === 401 || res.status === 403) {
          this.state.callActive = false;
          this.state.mode = res.status === 401 ? "auth_expired" : "voice_error";
          this.state.fallbackReason = `platform_http_${res.status}`;
          this.onDiag({
            stage: "voice_ticket",
            kind: "error",
            code: res.status === 401 ? "auth_expired" : "permission-403",
            detail: res.status === 401 ? "登录已失效，请重新打开页面" : "站点语音权限还没生效，请检查权限设置后重试",
          });
          this._emit();
          return;
        }
        throw new Error(`ticket_http_${res.status}`);
      }
      const data = await res.json().catch(() => ({}));
      const ticket = data && data.ticket ? String(data.ticket) : "";
      const wsPath = (data && (data.ws_path || data.ws_url)) || (info && (info.ws_path || info.ws_url)) || "/_supai/voice-call/ws";
      const wsUrl = new URL(wsPath, window.location.origin);
      wsUrl.protocol = window.location.protocol === "https:" ? "wss:" : "ws:";

      const ws = new WebSocket(wsUrl.toString());
      this.ws = ws;
      ws.onopen = () => {
        if (this.ws !== ws) return;
        if (ticket) {
          try {
            ws.send(JSON.stringify({
              type: "hello",
              ticket,
              client_source: "site_sdk",
              audio: { format: "pcm_s16le", rate: 16000 },
              tts: { formats: ["pcm_s16le"] },
            }));
          } catch (e) { /* ignore */ }
        }
        this.state.callActive = false;
        this.state.mode = "connecting";
        this.state.fallbackReason = null;
        this._emit();
      };
      ws.onmessage = (ev) => {
        if (this.ws !== ws) return;
        let msg;
        try { msg = JSON.parse(ev.data); } catch (e) { return; }
        if (!msg || typeof msg !== "object") return;
        if (msg.type === "ready") {
          this.state.callActive = true;
          this.state.mode = "tonglu_vcall";
          this.state.fallbackReason = null;
          this._emit();
        } else if (msg.type === "error") {
          const code = String(msg.code || "ws_protocol_error").slice(0, 48);
          this._closeWs();
          this.state.callActive = false;
          this.state.mode = "voice_error";
          this.state.fallbackReason = code;
          this.onDiag({ stage: "voice_ws", kind: "error", code, detail: "语音连接异常，请稍后重试" });
          this._emit();
        } else if (msg.type === "bye") {
          this._closeWs();
          this.state.callActive = false;
          if (!this.state.userDisabled && !this.state.offline) {
            this.state.mode = "local_fallback";
            this.state.fallbackReason = String(msg.reason || "ws_bye").slice(0, 48);
          }
          this._emit();
        } else if (msg.type === "transcript" && typeof msg.text === "string" && msg.text.trim()) {
          if (!this.state.uplinkPaused) this.onTranscript(msg.text.trim(), "tonglu_vcall");
        } else if (msg.op && typeof msg.op === "string") {
          this.onCommand(msg);
        }
      };
      ws.onerror = () => {
        if (this.ws !== ws) return;
        this._closeWs();
        this.state.callActive = false;
        this.state.mode = this.state.offline ? "offline" : "local_fallback";
        this.state.fallbackReason = "ws_error";
        this._emit();
      };
      ws.onclose = () => {
        if (this.ws !== ws) return;
        this.ws = null;
        this.state.callActive = false;
        if (!this.state.userDisabled && !this.state.offline) {
          this.state.mode = "local_fallback";
          this.state.fallbackReason = "ws_closed";
        }
        this._emit();
      };
    } catch (e) {
      this._closeWs();
      this.state.callActive = false;
      const isAuthSup = !!(e && e.message === "auth_expired_poll_suppressed");
      this.state.mode = isAuthSup ? "auth_expired" : (this.state.offline ? "offline" : "local_fallback");
      this.state.fallbackReason = isAuthSup ? "platform_http_401" : ((e && e.message) || "ticket_failed");
      this.onDiag({ stage: "voice_ticket", kind: "error", code: isAuthSup ? "auth_expired" : "ticket_failed", detail: this.state.fallbackReason });
      this._emit();
    }
  }

  _closeWs() {
    if (this.ws) {
      const old = this.ws;
      this.ws = null;
      try { old.close(); } catch (e) { /* ignore */ }
    }
  }

  async setUserCallEnabled(enabled) {
    this.state.userDisabled = !enabled;
    storageSet(DISABLED_KEY, enabled ? "0" : "1");
    if (!enabled) {
      this._closeWs();
      this.state.callActive = false;
      this.state.mode = this.state.offline ? "offline" : "user_off";
      this.state.fallbackReason = "user_disabled";
      this._emit();
      return this.getState();
    }
    return this.probeAndConnect();
  }

  startLocalAsr() {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Rec) return false;
    this.stopLocalAsr();
    try {
      const rec = new Rec();
      rec.lang = "zh-CN";
      rec.continuous = false;
      rec.interimResults = false;
      rec.onstart = () => {
        this.state.listening = true;
        this._emit();
      };
      rec.onresult = (ev) => {
        const text = ev && ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : "";
        if (text && text.trim()) this.onTranscript(text.trim(), "browser_asr");
      };
      rec.onerror = () => {
        this.state.listening = false;
        this._emit();
      };
      rec.onend = () => {
        this.state.listening = false;
        this._emit();
      };
      this.recognition = rec;
      rec.start();
      return true;
    } catch (e) {
      this.state.listening = false;
      this._emit();
      return false;
    }
  }

  stopLocalAsr() {
    if (this.recognition) {
      try { this.recognition.stop(); } catch (e) { /* ignore */ }
      this.recognition = null;
    }
    if (this.state.listening) {
      this.state.listening = false;
      this._emit();
    }
  }

  setUplinkPaused(paused) {
    this.state.uplinkPaused = !!paused;
    this._emit();
  }

  getState() {
    return { ...this.state };
  }
}
