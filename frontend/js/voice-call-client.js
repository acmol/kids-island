/** 小小AI启蒙岛 · 实时语音通话客户端适配层。 */

const STORAGE_KEY = "kids-island:call-enabled";
const DISABLED_STORAGE_KEY = "kids-island:vcall-disabled";
const BACKPRESSURE_BYTES = 512 * 1024;
const SDK_CONNECTED_STATES = new Set(["listening", "connected", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);
const isHostedVoiceOrigin = () => !/^(|localhost|127\.0\.0\.1|::1)$/.test((window.location && window.location.hostname) || "") || !!window.__kidsEnableSupaiSdk;

export function buildVoiceCallHelloFrame({ ticket, clientId = "", profileId = null, isMock = false } = {}) {
  const f = { type: "hello", ticket, client_source: "site_sdk", audio: { format: "pcm_s16le", rate: 16000 }, tts: { formats: ["pcm_s16le"] } };
  if (isMock) { f.client_id = clientId; f.profile_id = profileId; f.caps = ["stage", "frontend_state"]; }
  return f;
}

export function mapSdkVoiceStateToCallState(sdkState, { requestedEnabled = true } = {}) {
  const s = sdkState && typeof sdkState === "object" ? sdkState : {};
  const explicitOff = !!(s.explicitOff || s.voiceExplicitOff);
  if (!requestedEnabled || explicitOff) {
    return {
      enabled: false,
      status: "disabled",
      reason: "已关闭通话",
      errorCode: "",
      micError: false,
    };
  }

  const rawState = String(s.voiceState || s.state || "off").toLowerCase();
  const okFlag = typeof s.ok === "boolean" ? s.ok : null;
  const micError = !!(s.micError || s.voiceMicError);
  const errorCode = String(s.errorCode || s.voiceErrorCode || "");
  const detail = String(s.voiceDetail || s.detail || s.voiceError || s.error || "").trim().slice(0, 200);
  const active = !!(s.voiceActive || s.active);

  if (okFlag === false || rawState === "error" || micError) {
    const isDenied =
      errorCode === "denied" ||
      errorCode === "policy-blocked" ||
      (micError && errorCode !== "no-device");
    const status = isDenied ? "denied" : "error";
    const fallbackReason = isDenied
      ? "麦克风权限被拒绝，请在浏览器允许麦克风后重试"
      : "语音连接失败，请稍后点击重试";
    return {
      enabled: false,
      status,
      reason: detail || fallbackReason,
      errorCode: errorCode || (isDenied ? "denied" : "connect-failed"),
      micError,
    };
  }

  if (SDK_CONNECTED_STATES.has(rawState) || (active && rawState !== "off" && rawState !== "connecting")) {
    const audioSuspended = !!(s.audioSuspended || s.voiceAudioSuspended);
    const uplinkStalled = !!(s.uplinkStalled || s.voiceUplinkStalled);
    if (audioSuspended) {
      return {
        enabled: true,
        status: "audio_suspended",
        reason: detail || "声音被浏览器暂停，点顶部按钮即可恢复",
        errorCode: "audio-suspended",
        micError: false,
      };
    }
    if (uplinkStalled) {
      return {
        enabled: true,
        status: "no_audio",
        reason: detail || "未收到麦克风声音，点顶部橘色按钮重连",
        errorCode: "uplink-zero",
        micError: false,
      };
    }
    return {
      enabled: true,
      status: "connected",
      reason: "波波在线，随时可以说话",
      errorCode: "",
      micError: false,
    };
  }

  if (rawState === "connecting") {
    const slowConnect = !!(s.slowConnect || s.voiceSlowConnect);
    if (slowConnect) {
      return {
        enabled: true,
        status: "slow_connect",
        reason: detail || "语音连接较慢，请稍候或点顶部按钮重试",
        errorCode: "ws-connect-slow",
        micError: false,
      };
    }
    return {
      enabled: true,
      status: "connecting",
      reason: detail || "正在叫醒小助手…",
      errorCode: "",
      micError: false,
    };
  }

  if (rawState === "awaiting_gesture" || rawState === "needs_gesture" || s.voiceAwaitingGesture || s.awaitingGesture) {
    return {
      enabled: true,
      status: "awaiting_gesture",
      reason: detail || "轻触页面任意处即可自动开启语音通话",
      errorCode: "",
      micError: false,
    };
  }

  if (s.taskWaking && !explicitOff) {
    return {
      enabled: false,
      status: "waking",
      reason: detail || "站点正在启动中，正在叫醒波波…",
      errorCode: "",
      micError: false,
    };
  }

  if (s.pendingVoiceStart && !explicitOff) {
    return {
      enabled: true,
      status: "connecting",
      reason: detail || "正在叫醒小助手…",
      errorCode: "",
      micError: false,
    };
  }

  return {
    enabled: false,
    status: "standby",
    reason: detail || "点一下就能叫醒小助手",
    errorCode: "",
    micError: false,
  };
}

export function checkMicPolicy() {
  try {
    const pp = document.permissionsPolicy || document.featurePolicy;
    if (pp && typeof pp.allowsFeature === "function") {
      return { checked: true, allowed: !!pp.allowsFeature("microphone") };
    }
  } catch (e) { /* ignore */ }
  return { checked: false, allowed: true };
}

function readPreference() {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    if (v === "0" || v === "false") return false;
    if (window.localStorage.getItem(DISABLED_STORAGE_KEY) === "1") return false;
  } catch (e) { /* ignore */ }
  return true; // 默认开启，除非用户显式关掉
}

function savePreference(enabled) {
  try {
    window.localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
    window.localStorage.setItem(DISABLED_STORAGE_KEY, enabled ? "0" : "1");
  } catch (e) { /* ignore */ }
}

function downsampleToPcm16(float32, srcRate, dstRate = 16000) {
  const ratio = srcRate / dstRate;
  const outLen = Math.max(1, Math.floor(float32.length / ratio));
  const out = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(float32.length, Math.floor((i + 1) * ratio));
    let acc = 0;
    let cnt = 0;
    for (let j = start; j < end; j++) {
      acc += float32[j];
      cnt += 1;
    }
    const sample = cnt > 0 ? acc / cnt : float32[start] || 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    out[i] = clamped < 0 ? Math.round(clamped * 32768) : Math.round(clamped * 32767);
  }
  return out;
}

export class VoiceCallClient {
  constructor(options = {}) {
    this.clientId = options.clientId || "client-unknown";
    this.getProfileId = options.getProfileId || (() => null);
    this.onStateChange = options.onStateChange || (() => {});
    this.onLevel = options.onLevel || (() => {});
    this.onTranscript = options.onTranscript || (() => {});
    this.onAgentSay = options.onAgentSay || (() => {});
    this.onStopPlayback = options.onStopPlayback || (() => {});
    this.onDiag = options.onDiag || (() => {});

    this.enabled = readPreference();
    this.status = this.enabled ? "standby" : "disabled";
    this.reason = "";
    this.errorCode = "";
    this.micError = false;
    this.httpStatus = null;
    this.config = null;
    this.ws = null;
    this.wsReady = false;
    this.stream = null;
    this.audioCtx = null;
    this.analyser = null;
    this.processor = null;
    this.levelTimer = null;
    this.lastLevel = 0;
    this.lastBars = [0, 0, 0, 0, 0];
    this.policyBlocked = false;
    this.micActive = false;
    this.playQueueTime = 0;
    this.playSources = [];
    this.ttsRate = 24000;
    this.oddByte = null;
    this.uplinkFrames = 0;
    this.uplinkPaused = false;
    this.uplinkPauseReason = "";
    this.connecting = false;
    this._seq = 0;
  }

  _notify() {
    this.onStateChange(this.getState());
  }

  async init() {
    try {
      const res = await fetch("/api/voice-call/config", { credentials: "same-origin", cache: "no-store" });
      if (res.ok) this.config = await res.json();
      else this.onDiag({ stage: "voice_config", kind: "warn", code: `http_${res.status}`, detail: "读取语音配置失败" });
    } catch (e) {
      this.onDiag({ stage: "voice_config", kind: "warn", code: "fetch_failed", detail: (e && e.message) || "读取语音配置失败" });
    }
    if (window.__kidsSupaiSdkVoiceOwned && window.__kidsSupaiSdk && typeof window.__kidsSupaiSdk.getState === "function") {
      const sdkState = window.__kidsSupaiSdk.getState();
      this.applySdkVoiceState(sdkState, { requestedEnabled: !sdkState.voiceExplicitOff });
      return;
    }
    const pol = checkMicPolicy();
    if (pol.checked && !pol.allowed) this.policyBlocked = true;
    if (this.status === "error" || this.status === "denied" || this.status === "slow_connect" || this.status === "connected" || this.status === "awaiting_gesture" || this.status === "waking") {
      this._notify();
      return;
    }
    if (this.enabled) {
      await this.connect({ auto: true });
    } else {
      this.status = "disabled";
      this.reason = "已手动关闭通话";
      this._notify();
    }
  }

  applySdkVoiceState(sdkState, { requestedEnabled = true } = {}) {
    const mapped = mapSdkVoiceStateToCallState(sdkState, { requestedEnabled });
    this.enabled = mapped.enabled;
    this.status = mapped.status;
    this.reason = mapped.reason;
    this.errorCode = mapped.errorCode;
    this.micError = mapped.micError;
    this._notify();
    return this.getState();
  }

  _finishStatus(enabled, status, reason, errorCode = "") {
    this.enabled = !!enabled;
    this.status = status;
    this.reason = reason;
    this.errorCode = errorCode;
    this.micError = false;
    this._notify();
    return this.getState();
  }

  async setEnabled(next) {
    const reqSeq = ++this._seq;
    const flag = !!next;
    const sdk = window.__kidsSupaiSdk;
    this.enabled = flag;
    savePreference(flag);
    if (!flag) {
      if (sdk && sdk.cancelPendingVoiceStart) sdk.cancelPendingVoiceStart("user_disable");
      if (window.__kidsSupaiSdkVoiceOwned && sdk) {
        await sdk.setVoiceEnabled(false);
        return this._finishStatus(false, "disabled", "已关闭通话");
      }
      this.disconnect("disabled", "已关闭通话");
      return this.getState();
    }
    if (!window.__kidsSupaiSdkVoiceOwned && sdk && isHostedVoiceOrigin() && !window.__kidsCallMock) {
      if (sdk.requestVoiceStartPending) sdk.requestVoiceStartPending();
      this._finishStatus(true, "connecting", "正在叫醒小助手…");
      let initSt = null;
      try { initSt = await sdk.init(); } catch (e) {}
      if (reqSeq !== this._seq || !this.enabled) return this.getState();
      if (window.__kidsSupaiSdkVoiceOwned) {
        if (sdk._autoStartPromise) { try { await sdk._autoStartPromise; } catch (e) {} }
        if (reqSeq !== this._seq || !this.enabled) return this.getState();
        const st = sdk.getState();
        if (st.voiceActive || st.voiceState === "connecting" || st.voiceState === "error" || st.voiceMicError) {
          return this.applySdkVoiceState(st, { requestedEnabled: true });
        }
      } else if (initSt && initSt.detail === "sdk_load_timeout") {
        return this._finishStatus(true, "slow_connect", "语音连接较慢，请稍候或点顶部按钮重试", "ws-connect-slow");
      } else if (initSt && (initSt.status === "error" || initSt.status === "not_approved" || initSt.status === "auth_expired")) {
        return this._finishStatus(false, "error", initSt.voiceError || "语音服务暂时没连上，请稍后点击重试", initSt.voiceErrorCode || initSt.detail || "sdk_init_failed");
      } else if (initSt && initSt.status === "needs_consent") {
        return this._finishStatus(false, "standby", "需要同意站点授权后开启语音");
      }
    }
    if (window.__kidsSupaiSdkVoiceOwned && sdk) {
      this._finishStatus(true, "connecting", "正在叫醒小助手…");
      const res = await sdk.setVoiceEnabled(true);
      if (reqSeq !== this._seq || !this.enabled) return this.getState();
      return this.applySdkVoiceState(res, { requestedEnabled: true });
    }
    await this.connect({ auto: false });
    return this.getState();
  }

  async toggle() {
    if (this.status === "waking") {
      return this.getState();
    }
    if (
      this.status === "no_audio"
      || this.status === "audio_suspended"
      || this.status === "slow_connect"
    ) {
      // 异常降级态下点击顶部按钮：先释放旧连接再用本次用户手势重新建连恢复音频上下文
      if (window.__kidsSupaiSdkVoiceOwned && window.__kidsSupaiSdk) {
        await window.__kidsSupaiSdk.setVoiceEnabled(false);
        return this.setEnabled(true);
      }
      return this.setEnabled(true);
    }
    if (
      this.status === "disabled"
      || this.status === "denied"
      || this.status === "error"
      || this.status === "standby"
      || this.status === "standby_policy"
      || this.status === "awaiting_gesture"
      || this.status === "mic_only"
    ) {
      return this.setEnabled(true);
    }
    return this.setEnabled(!this.enabled);
  }

  _stopAudio() {
    if (this.levelTimer) {
      clearInterval(this.levelTimer);
      this.levelTimer = null;
    }
    if (this.processor) {
      try { this.processor.disconnect(); } catch (e) { /* ignore */ }
      this.processor.onaudioprocess = null;
      this.processor = null;
    }
    this.stopPlayback();
    if (this.stream) {
      try {
        for (const t of this.stream.getTracks()) t.stop();
      } catch (e) { /* ignore */ }
      this.stream = null;
    }
    if (this.audioCtx) {
      try { this.audioCtx.close(); } catch (e) { /* ignore */ }
      this.audioCtx = null;
    }
    this.analyser = null;
    this.micActive = false;
    this.lastLevel = 0;
    this.lastBars = [0, 0, 0, 0, 0];
  }

  stopPlayback() {
    for (const s of this.playSources) {
      try { s.stop(); } catch (e) { /* ignore */ }
    }
    this.playSources = [];
    this.playQueueTime = 0;
    this.oddByte = null;
  }

  disconnect(nextStatus = "disabled", reason = "") {
    this._seq += 1;
    this.connecting = false;
    this.wsReady = false;
    if (this.ws) {
      const ws = this.ws;
      this.ws = null;
      ws.onopen = ws.onmessage = ws.onerror = ws.onclose = null;
      try {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "bye", reason: "user_close" }));
        ws.close();
      } catch (e) { /* ignore */ }
    }
    this._stopAudio();
    if (nextStatus === "disabled") this.enabled = false;
    this.status = nextStatus;
    this.reason = reason;
    this._notify();
  }

  async _openMic(seq) {
    const pol = checkMicPolicy();
    if (pol.checked && !pol.allowed) {
      this.policyBlocked = true;
      return { ok: false, code: "policy-blocked" };
    }
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") {
      return { ok: false, code: "unsupported" };
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (seq !== this._seq || !this.enabled) {
        for (const t of stream.getTracks()) t.stop();
        return { ok: false, code: "aborted" };
      }
      this.stream = stream;
      this.policyBlocked = false;
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        const ctx = new AC();
        if (ctx.state === "suspended") ctx.resume().catch(() => {});
        const src = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.55;
        src.connect(analyser);

        // 零回放增益节点拉取采样，用于连上同路 /web/vcall/ws 时发 16kHz PCM16 帧
        const mute = ctx.createGain();
        mute.gain.value = 0;
        if (typeof ctx.createScriptProcessor === "function") {
          const proc = ctx.createScriptProcessor(2048, 1, 1);
          proc.onaudioprocess = (ev) => {
            if (this.uplinkPaused) return;
            if (!this.ws || !this.wsReady || this.ws.readyState !== WebSocket.OPEN) return;
            if (this.ws.bufferedAmount > BACKPRESSURE_BYTES) return;
            const input = ev.inputBuffer.getChannelData(0);
            const pcm = downsampleToPcm16(input, ctx.sampleRate || 48000, 16000);
            try {
              this.ws.send(pcm.buffer);
              this.uplinkFrames += 1;
            } catch (e) { /* ignore */ }
          };
          src.connect(proc);
          proc.connect(mute);
          mute.connect(ctx.destination);
          this.processor = proc;
        }
        this.audioCtx = ctx;
        this.analyser = analyser;

        const timeBuf = new Float32Array(analyser.fftSize);
        const freqBuf = new Uint8Array(analyser.frequencyBinCount);
        this.levelTimer = setInterval(() => {
          if (!this.enabled || seq !== this._seq || !this.analyser) return;
          let sum = 0;
          if (typeof this.analyser.getFloatTimeDomainData === "function") {
            this.analyser.getFloatTimeDomainData(timeBuf);
            for (let i = 0; i < timeBuf.length; i++) sum += timeBuf[i] * timeBuf[i];
          }
          const rms = Math.sqrt(sum / timeBuf.length);
          const level = Math.min(1, Number((rms * 3.8).toFixed(3)));
          this.analyser.getByteFrequencyData(freqBuf);
          const bars = [];
          const step = Math.max(1, Math.floor(freqBuf.length / 10));
          for (let b = 0; b < 5; b++) {
            const val = freqBuf[Math.min(freqBuf.length - 1, (b + 1) * step)] || 0;
            bars.push(Number(Math.min(1, Math.max(level * 0.65, val / 220)).toFixed(2)));
          }
          this.lastLevel = level;
          this.lastBars = bars;
          this.onLevel({ level, rms: Number(rms.toFixed(4)), bars });
        }, 55);
      }
      this.micActive = true;
      return { ok: true };
    } catch (e) {
      const name = (e && e.name) || "";
      const msg = String((e && e.message) || "").toLowerCase();
      if (msg.includes("policy") || msg.includes("permissions policy")) {
        this.policyBlocked = true;
        return { ok: false, code: "policy-blocked" };
      }
      if (name === "NotFoundError" || name === "DevicesNotFoundError") return { ok: false, code: "no-device" };
      return { ok: false, code: "denied" };
    }
  }

  _playPcmBytes(arrayBuffer) {
    if (!this.audioCtx) return;
    if (this.audioCtx.state === "suspended") this.audioCtx.resume().catch(() => {});
    let u8 = new Uint8Array(arrayBuffer);
    if (this.oddByte !== null) {
      const merged = new Uint8Array(u8.length + 1);
      merged[0] = this.oddByte;
      merged.set(u8, 1);
      u8 = merged;
      this.oddByte = null;
    }
    if (u8.length % 2 === 1) {
      this.oddByte = u8[u8.length - 1];
      u8 = u8.subarray(0, u8.length - 1);
    }
    if (u8.length < 2) return;
    const samples = u8.length / 2;
    const view = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
    const buf = this.audioCtx.createBuffer(1, samples, this.ttsRate);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < samples; i++) {
      ch[i] = view.getInt16(i * 2, true) / 32768;
    }
    const src = this.audioCtx.createBufferSource();
    src.buffer = buf;
    src.connect(this.audioCtx.destination);
    const now = this.audioCtx.currentTime;
    const startAt = Math.max(now + 0.01, this.playQueueTime);
    src.start(startAt);
    this.playQueueTime = startAt + buf.duration;
    this.playSources.push(src);
    src.onended = () => {
      const idx = this.playSources.indexOf(src);
      if (idx >= 0) this.playSources.splice(idx, 1);
    };
  }

  async _tryPlatformVoiceCall(seq) {
    // 支持测试注入 mock（验证全链路协议），或连接同路平台 #699 开放的同源通话端点
    const endpoints = (this.config && this.config.endpoints) || {
      info: "/_supai/voice-call/info",
      ticket: "/_supai/voice-call/ticket",
      ws: "/_supai/voice-call/ws",
    };
    const mock = window.__kidsCallMock || null;
    let ticket = null;
    let wsUrl = null;

    if (mock && typeof mock.getTicket === "function") {
      const tk = await mock.getTicket({ clientId: this.clientId, profileId: this.getProfileId() });
      ticket = tk && tk.ticket;
      wsUrl = (tk && tk.wsUrl) || null;
    } else {
      try {
        const infoRes = await fetch(endpoints.info, { credentials: "same-origin", cache: "no-store" });
        if (!infoRes.ok) {
          const reason = infoRes.status === 403 ? "permission_forbidden" : "platform_pending";
          return { connected: false, reason, httpStatus: infoRes.status };
        }
        const info = await infoRes.json();
        if (!info || !info.enabled) return { connected: false, reason: "platform_disabled", httpStatus: infoRes.status };
        if (isHostedVoiceOrigin()) {
          if (window.SupaiSiteSDK && window.__kidsSupaiSdk && typeof window.__kidsSupaiSdk.init === "function") {
            try { await window.__kidsSupaiSdk.init(); } catch (e) {}
            if (window.__kidsSupaiSdkVoiceOwned) return { connected: false, reason: "delegated_to_sdk", httpStatus: infoRes.status };
          }
          const st = window.__kidsSupaiSdk && window.__kidsSupaiSdk.getState ? window.__kidsSupaiSdk.getState() : null;
          const pending = !!(st && (st.sdkScriptPending || st.status === "loading" || st.detail === "sdk_load_timeout"));
          console.warn("[kids-island][voice-diag] legacy_ws_blocked_wait_sdk", { sdkStatus: st ? st.status : "none", sdkScriptPending: pending });
          return { connected: false, reason: pending ? "sdk_loading_timeout" : "sdk_required", httpStatus: infoRes.status };
        }
        const tkRes = await fetch(endpoints.ticket, {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-Requested-With": "kids-island" },
          body: JSON.stringify({ client_id: this.clientId, profile_id: this.getProfileId() }),
        });
        if (!tkRes.ok) {
          const reason = tkRes.status === 403 ? "permission_forbidden" : "ticket_unavailable";
          return { connected: false, reason, httpStatus: tkRes.status };
        }
        const tkData = await tkRes.json();
        ticket = tkData && tkData.ticket;
        const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
        wsUrl = `${proto}//${window.location.host}${tkData.ws_path || endpoints.ws}`;
      } catch (e) {
        return { connected: false, reason: "platform_pending", httpStatus: null };
      }
    }

    if (!ticket || !wsUrl || seq !== this._seq || !this.enabled) {
      return { connected: false, reason: "platform_pending" };
    }

    const WS = (mock && mock.WebSocket) || window.WebSocket;
    return new Promise((resolve) => {
      let settled = false;
      const done = (res) => { if (!settled) { settled = true; resolve(res); } };
      try {
        const ws = new WS(wsUrl);
        ws.binaryType = "arraybuffer";
        this.ws = ws;
        ws.onopen = () => {
          if (seq !== this._seq || !this.enabled) { ws.close(); done({ connected: false }); return; }
          ws.send(JSON.stringify(buildVoiceCallHelloFrame({
            ticket,
            clientId: this.clientId,
            profileId: this.getProfileId(),
            isMock: !!mock,
          })));
        };
        ws.onmessage = (ev) => {
          if (seq !== this._seq || !this.enabled) return;
          if (ev.data instanceof ArrayBuffer) {
            this._playPcmBytes(ev.data);
            return;
          }
          let msg;
          try { msg = JSON.parse(String(ev.data)); } catch (e) { return; }
          if (msg.type === "ready") {
            this.wsReady = true;
            if (msg.tts && msg.tts.rate) this.ttsRate = Number(msg.tts.rate) || 24000;
            this.status = "connected";
            this.reason = "与波波实时通话中";
            this._notify();
            done({ connected: true });
          } else if (msg.type === "error") {
            const errCode = String(msg.code || "ws_protocol_error").slice(0, 48);
            console.warn("[kids-island][voice-diag] voice_ws_error", { code: errCode });
            this.onDiag({ stage: "voice_ws", kind: "error", code: errCode, detail: "语音连接异常，请点我重试" });
            done({ connected: false, reason: errCode, protocolError: true });
          } else if (msg.type === "transcript" && msg.text) {
            this.onTranscript(String(msg.text), msg);
          } else if (msg.type === "say" && msg.text) {
            this.onAgentSay(String(msg.text), msg);
          } else if (msg.type === "stop_playback") {
            this.stopPlayback();
            this.onStopPlayback({ epoch: Number.isFinite(msg.epoch) ? msg.epoch : null });
          } else if (msg.type === "bye") {
            this.wsReady = false;
            this.status = this.micActive ? "mic_only" : "standby";
            this.reason = msg.reason || "通话已结束";
            this._notify();
          }
        };
        ws.onerror = () => {
          this.onDiag({ stage: "voice_ws", kind: "error", code: "ws_error", detail: "语音连接失败，点我重试" });
          done({ connected: false, reason: "ws_error" });
        };
        ws.onclose = (ev) => {
          const closeCode = ev && typeof ev.code === "number" ? ev.code : null;
          this.wsReady = false;
          if (this.ws === ws) this.ws = null;
          if (!settled) {
            if (closeCode === 1008) {
              console.warn("[kids-island][voice-diag] voice_ws_error", { code: "ws_1008", closeCode: 1008 });
            }
            this.onDiag({ stage: "voice_ws", kind: "error", code: closeCode === 1008 ? "ws_1008" : "ws_closed", detail: "语音连接断开了，点我重试" });
            done({ connected: false, reason: closeCode === 1008 ? "ws_1008" : "ws_closed", closeCode, protocolError: closeCode === 1008 });
          } else if (this.enabled && seq === this._seq) {
            this.status = this.micActive ? "mic_only" : "standby";
            this.reason = "语音断开了，点我重新叫醒";
            this.onDiag({ stage: "voice_ws", kind: "warn", code: "ws_closed", detail: this.reason });
            this._notify();
          }
        };
        setTimeout(() => done({ connected: false, reason: "timeout" }), 3500);
      } catch (e) {
        this.onDiag({ stage: "voice_ws", kind: "error", code: "ws_error", detail: (e && e.message) || "语音连接异常" });
        done({ connected: false, reason: "ws_error" });
      }
    });
  }

  async connect({ auto = false } = {}) {
    if (!this.enabled) return;
    if (window.__kidsSupaiSdkVoiceOwned) {
      const sdkState = window.__kidsSupaiSdk && typeof window.__kidsSupaiSdk.getState === "function"
        ? window.__kidsSupaiSdk.getState()
        : null;
      if (sdkState) {
        this.applySdkVoiceState(sdkState, { requestedEnabled: !sdkState.voiceExplicitOff });
      } else {
        this.enabled = false;
        this.status = "standby";
        this.reason = "等待点击唤醒语音";
        this.errorCode = "";
        this.micError = false;
        this._notify();
      }
      return;
    }
    if (this.connecting) return;
    this.connecting = true;
    this._seq += 1;
    const seq = this._seq;
    this.status = "connecting";
    this.reason = "正在连接波波语音通话…";
    this._notify();

    try {
      const mic = await this._openMic(seq);
      if (seq !== this._seq || !this.enabled) return;

      const call = await this._tryPlatformVoiceCall(seq);
      if (seq !== this._seq || !this.enabled) return;

      const sdkState = window.__kidsSupaiSdk && typeof window.__kidsSupaiSdk.getState === "function"
        ? window.__kidsSupaiSdk.getState()
        : null;
      const sdkForbidden = !!(sdkState && (sdkState.httpStatus === 403 || sdkState.status === "not_approved"));
      const callForbidden = call.httpStatus === 403 || call.reason === "permission_forbidden";
      const isPolicyBlocked = !mic.ok && mic.code === "policy-blocked";
      this.httpStatus = call.httpStatus || (sdkForbidden ? 403 : null);

      if (call.reason === "delegated_to_sdk" && window.__kidsSupaiSdkVoiceOwned && window.__kidsSupaiSdk) {
        this._stopAudio();
        if (this.enabled) {
          const res = await window.__kidsSupaiSdk.setVoiceEnabled(true);
          this.applySdkVoiceState(res, { requestedEnabled: true });
        } else {
          const latestSdk = window.__kidsSupaiSdk.getState();
          this.applySdkVoiceState(latestSdk, { requestedEnabled: !latestSdk.voiceExplicitOff });
        }
        return;
      }

      if (call.connected) {
        this.status = "connected";
        this.errorCode = "";
        this.micError = false;
        this.reason = "与波波实时通话中";
      } else if (call.reason === "sdk_loading_timeout") {
        this._stopAudio();
        this.status = "slow_connect";
        this.micError = false;
        this.errorCode = "ws-connect-slow";
        this.reason = "语音连接较慢，正在等待小助手接通或点顶部按钮重试";
      } else if (call.reason === "sdk_required") {
        this._stopAudio();
        this.enabled = false;
        this.status = "standby";
        this.micError = false;
        this.errorCode = "";
        this.reason = "小助手准备中，点一下就能叫醒";
      } else if (call.protocolError || call.closeCode === 1008 || call.reason === "bad_frame") {
        this._stopAudio();
        this.enabled = false;
        this.status = "error";
        this.micError = false;
        this.errorCode = call.reason || "ws_1008";
        this.reason = "语音连接失败，请稍后点击重试";
      } else if (isPolicyBlocked || callForbidden || sdkForbidden) {
        // 目标 #837：Permissions-Policy: microphone=() 或平台 403 权限被拒时，严禁保留 enabled=true 伪装绿灯“通话开”
        this.enabled = false;
        this.status = isPolicyBlocked ? "denied" : "error";
        this.micError = isPolicyBlocked;
        this.errorCode = isPolicyBlocked ? "policy-blocked" : "permission-403";
        this.reason = isPolicyBlocked
          ? (callForbidden || sdkForbidden
            ? "站点麦克风和语音权限还没打开，请检查站点权限后重试"
            : "麦克风权限被站点限制了，请检查站点权限后重试")
          : "站点语音权限还没生效，请检查权限设置后重试";
        this.onDiag({ stage: "voice_connect", kind: "error", code: this.errorCode, detail: this.reason });
        console.warn("[kids-island][voice-diag] voice_call_blocked", {
          status: this.status,
          errorCode: this.errorCode,
          httpStatus: this.httpStatus,
          policyBlocked: this.policyBlocked,
          micCode: mic.code || (mic.ok ? "ok" : "unknown"),
          sdkStatus: sdkState ? sdkState.status : "none",
          sdkHttpStatus: sdkState ? sdkState.httpStatus : null,
        });
      } else if (!mic.ok && mic.code === "denied") {
        this.enabled = false;
        this.status = "denied";
        this.micError = true;
        this.errorCode = "denied";
        this.reason = "需要允许麦克风权限才能说话，也可以先点选课继续玩";
        this.onDiag({ stage: "mic_open", kind: "error", code: "denied", detail: this.reason });
      } else if (mic.ok) {
        this.status = "mic_only";
        this.errorCode = "";
        this.micError = false;
        this.reason = "麦克风已打开，可以直接说话或点右下角打字";
      } else {
        this.status = "standby";
        this.errorCode = "";
        this.micError = false;
        this.reason = auto ? "小助手待命中，点一下就能叫醒" : "语音暂时没连上，点一下重试或先打字聊";
      }
      this._notify();
    } finally {
      if (seq === this._seq) this.connecting = false;
    }
  }

  resumeAudio() {
    if (this.audioCtx && this.audioCtx.state === "suspended") {
      this.audioCtx.resume().catch(() => {});
    }
  }

  interrupt() {
    this.stopPlayback();
    if (this.ws && this.wsReady && this.ws.readyState === WebSocket.OPEN) {
      try { this.ws.send(JSON.stringify({ type: "interrupt" })); } catch (e) { /* ignore */ }
    }
  }

  setUplinkPaused(paused, reason = "") {
    const next = !!paused;
    const changed = this.uplinkPaused !== next;
    this.uplinkPaused = next;
    this.uplinkPauseReason = next ? String(reason || "") : "";
    if (changed) this._notify();
    return { ok: true, method: "voiceCallClient", paused: this.uplinkPaused };
  }

  getState() {
    return {
      enabled: this.enabled,
      status: this.status,
      active: this.enabled && (this.status === "connected" || this.status === "mic_only"),
      wsConnected: this.wsReady,
      micActive: this.micActive,
      policyBlocked: this.policyBlocked,
      lastLevel: this.lastLevel,
      uplinkFrames: this.uplinkFrames,
      uplinkPaused: this.uplinkPaused,
      uplinkPauseReason: this.uplinkPauseReason,
      reason: this.reason,
      errorCode: this.errorCode,
      micError: this.micError,
      httpStatus: this.httpStatus,
      clientId: this.clientId,
    };
  }
}
