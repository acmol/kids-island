/**
 * 小小AI启蒙岛 · 语音答题关（speak_quest）单通道语音分流协调器（目标 #722）。
 *
 * 核心原则：
 * 1. 多原因引用计数管理 AI 语音上行暂停（speak_quest / demo_speak）：
 *    - 进入 speak_quest 语音答题关时立即暂停向外部 AI 直发语音上行（保持通话连接与 AI 播报在线）；
 *    - 点击「听波波示范」期间同时暂停本地 ASR 与保持 AI 上行暂停，播完冷却后若仍在关卡内则继续保持
 *      AI 上行暂停、仅恢复本地 ASR，绝不误解冻；
 *    - 离开关卡、整局通关或页面卸载时自动停止本地 ASR 并无感恢复 AI 语音通话上行。
 * 2. 本地优先判题 + 单通道分流：
 *    - 父窗口统一托管单路本地 SpeechRecognition，避免沙箱 iframe opaque-origin 限制与麦克风抢占；
 *    - 命中答案 / 答题成功：就地过关，0 次转发给 AI 助手；
 *    - 未命中 / 读错 / 求助 / 闲聊：经防抖去重与脱敏限长后，附当前目标词/题面极简上下文转发常驻助手；
 *    - 助手通过下行通道开口教读期间，本地 ASR 自动暂避回声，避免示范/教读音自激过关。
 */

const SENSITIVE_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/gi;

export function sanitizeSpeechText(raw, maxLen = 120) {
  if (raw == null) return "";
  return String(raw)
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(SENSITIVE_RE, "[已脱敏]")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLen);
}

export function normalizeDedupeKey(text) {
  return sanitizeSpeechText(text, 120)
    .toLowerCase()
    .replace(/[\s，。！？、,.!?;:：；"'“”‘’（）()\[\]【】~～\-—_+]/g, "");
}

export function formatUnmatchedSummary(ctx = {}) {
  const title = sanitizeSpeechText(ctx.title || "开口魔法屋", 32) || "开口魔法屋";
  const roundNo = Number.isFinite(Number(ctx.roundIndex)) ? Number(ctx.roundIndex) + 1 : 1;
  const target = sanitizeSpeechText(ctx.target || "", 24);
  const pinyin = sanitizeSpeechText(ctx.pinyin || "", 24);
  const meaning = sanitizeSpeechText(ctx.meaning || "", 24);
  const spoken = sanitizeSpeechText(ctx.transcript || "", 72);
  const metaParts = [pinyin, meaning].filter(Boolean);
  const targetDesc = target
    ? `目标「${target}${metaParts.length ? `（${metaParts.join("·")}）` : ""}」`
    : "当前语音答题";
  const msg = `【语音答题未命中/求助】当前关卡「${title}」第${roundNo}题${targetDesc}，小朋友说：「${spoken}」。请温柔教读或自然回应孩子。`;
  return msg.slice(0, 220);
}

/**
 * 探测平台 SDK 暂停音频上行能力（按优先级优先对接专用上行暂停方法，当前线上原生兼容 setMuted）。
 */
export function detectUplinkPauseCapability(sdk) {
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

export class SpeakVoiceRouter {
  constructor(options = {}) {
    this.isVoiceCallActive = options.isVoiceCallActive || (() => false);
    this.applyUplinkPause = options.applyUplinkPause || (() => ({ ok: false, method: "none" }));
    this.isActuallyPaused = options.isActuallyPaused || (() => null);
    this.uplinkGate = options.uplinkGate || null;
    this.needsLocalLevel = options.needsLocalLevel || (() => false);
    this.onDispatchTranscript = options.onDispatchTranscript || (() => {});
    this.onForwardToAi = options.onForwardToAi || (async () => ({ delivered: false, channel: "none" }));
    this.onRouteStateChange = options.onRouteStateChange || (() => {});
    this.onLocalLevel = options.onLocalLevel || (() => {});
    this.nowFn = options.nowFn || (() => Date.now());
    this.dedupeWindowMs = Number(options.dedupeWindowMs) || 2500;
    this.minForwardIntervalMs = Number(options.minForwardIntervalMs) || 1000;
    this.asrRestartDelayMs = Number(options.asrRestartDelayMs) || 260;

    this.active = false;
    this.lessonId = null;
    this.title = "";
    this.template = null;
    this.roundType = "say"; // say | energy
    this.lang = "zh-CN";
    this.localOnly = false;
    this.roundIndex = 0;
    this.target = "";
    this.pinyin = "";
    this.meaning = "";
    this.prompt = "";

    this.pauseReasons = new Set();
    this.uplinkPaused = false;
    this.uplinkPauseMethod = "none";
    this.pauseTransitions = 0;
    this.resumeTransitions = 0;
    this._syncingUplink = false;
    this._lastAppliedPaused = false;

    this.demoPlaying = false;
    this.assistantSpeaking = false;
    this.echoGuardUntil = 0;
    this._demoCooldownTimer = null;
    this._assistantCooldownTimer = null;

    this.asrSupported = this._hasAsrSupport();
    this.asrActive = false;
    this.asrError = null;
    this._asrInstance = null;
    this._asrRestartTimer = null;
    this._asrPermanentError = false;
    this._utteranceSeq = 0;

    this._localLevelStream = null;
    this._localLevelCtx = null;
    this._localLevelTimer = null;
    this.localLevelActive = false;
    this.localLevelError = null;

    this.localMatchedCount = 0;
    this.forwardedToAiCount = 0;
    this.dedupedCount = 0;
    this.throttledCount = 0;
    this.echoSuppressedCount = 0;
    this.passiveSuppressedCount = 0;
    this.lastForwardAt = 0;
    this.lastForwardKey = "";
    this._seenUtteranceIds = new Set();
    this.lastForwarded = null;
    this.history = [];
  }

  _hasAsrSupport() {
    try {
      return !!(
        window.__kidsLocalAsrFactory
        || window.SpeechRecognition
        || window.webkitSpeechRecognition
      );
    } catch (e) {
      return false;
    }
  }

  _createAsr() {
    try {
      if (typeof window.__kidsLocalAsrFactory === "function") {
        return window.__kidsLocalAsrFactory();
      }
      const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (typeof Rec === "function") return new Rec();
    } catch (e) { /* ignore */ }
    return null;
  }

  _emitState() {
    try {
      this.onRouteStateChange(this.getState());
    } catch (e) { /* ignore */ }
  }

  _syncUplinkPause(reason = "sync") {
    if (this.uplinkGate) {
      if (this.pauseReasons.has("speak_quest")) this.uplinkGate.acquire("speak_quest", reason);
      else this.uplinkGate.release("speak_quest", reason);
      if (this.pauseReasons.has("demo_speak")) this.uplinkGate.acquire("demo_speak", reason);
      else this.uplinkGate.release("demo_speak", reason);
      const gs = this.uplinkGate.reconcile(reason);
      this.uplinkPaused = !!gs.paused;
      if (gs.method && gs.method !== "none") this.uplinkPauseMethod = gs.method;
      this.pauseTransitions = gs.pauseCount;
      this.resumeTransitions = gs.resumeCount;
      this._lastAppliedPaused = !!gs.sdkApplied;
      this._emitState();
      return;
    }
    if (this._syncingUplink) return;
    this._syncingUplink = true;
    try {
      const shouldPause = this.pauseReasons.size > 0;
      const callActive = !!this.isVoiceCallActive();
      const actual = this.isActuallyPaused();

      if (shouldPause) {
        if (callActive) {
          if (!this.uplinkPaused || !this._lastAppliedPaused || actual === false) {
            const res = this.applyUplinkPause(true, reason) || {};
            if (res.method && res.method !== "none") this.uplinkPauseMethod = res.method;
            this.uplinkPaused = true;
            this._lastAppliedPaused = res.sdkApplied !== undefined ? !!res.sdkApplied : !!res.ok;
            this.pauseTransitions += 1;
            console.info("[kids-island][voice-route] uplink paused", {
              reason,
              pauseReasons: Array.from(this.pauseReasons),
              method: this.uplinkPauseMethod,
              sdkApplied: this._lastAppliedPaused,
              lessonId: this.lessonId,
            });
          }
        } else {
          // 通话暂未连接，清掉已应用标记，等通话连上时 syncVoiceCallConnection 自动补暂停
          this.uplinkPaused = false;
          this._lastAppliedPaused = false;
        }
      } else if (this.uplinkPaused || this._lastAppliedPaused || actual === true) {
        const wasPaused = this.uplinkPaused || actual === true;
        this.uplinkPaused = false;
        this._lastAppliedPaused = false;
        const res = this.applyUplinkPause(false, reason) || {};
        if (res.method && res.method !== "none") this.uplinkPauseMethod = res.method;
        if (wasPaused) {
          this.resumeTransitions += 1;
          console.info("[kids-island][voice-route] uplink resumed", {
            reason,
            method: this.uplinkPauseMethod,
          });
        }
      }
      this._emitState();
    } finally {
      this._syncingUplink = false;
    }
  }

  _shouldRunLocalAsr() {
    if (!this.active) return false;
    if (this.roundType !== "say") return false;
    if (this.localOnly && this.isVoiceCallActive()) return false;
    if (this.demoPlaying || this.assistantSpeaking) return false;
    if (this.nowFn() < this.echoGuardUntil) return false;
    if (this._asrPermanentError) return false;
    return this._hasAsrSupport();
  }

  _clearAsrRestartTimer() {
    if (this._asrRestartTimer) {
      clearTimeout(this._asrRestartTimer);
      this._asrRestartTimer = null;
    }
  }

  _startLocalAsr() {
    this.asrSupported = this._hasAsrSupport();
    if (!this._shouldRunLocalAsr()) return false;
    if (this._asrInstance && this.asrActive) return true;
    this._clearAsrRestartTimer();
    this._stopLocalAsr({ keepError: false });

    const rec = this._createAsr();
    if (!rec) return false;
    this._asrInstance = rec;
    try {
      rec.lang = this.lang || "zh-CN";
      rec.continuous = true;
      rec.interimResults = false;
      rec.maxAlternatives = 3;
    } catch (e) { /* ignore */ }

    rec.onstart = () => {
      if (this._asrInstance !== rec) return;
      this.asrActive = true;
      this.asrError = null;
      this._emitState();
    };

    rec.onresult = (ev) => {
      if (this._asrInstance !== rec || !this.active) return;
      const now = this.nowFn();
      if (this.demoPlaying || this.assistantSpeaking || now < this.echoGuardUntil) {
        this.echoSuppressedCount += 1;
        console.info("[kids-island][voice-route] local ASR result ignored in echo guard", {
          demoPlaying: this.demoPlaying,
          assistantSpeaking: this.assistantSpeaking,
        });
        return;
      }
      const results = ev && ev.results;
      if (!results || !results.length) return;
      const startIdx = Math.max(0, Number(ev.resultIndex) || 0);
      for (let i = startIdx; i < results.length; i++) {
        const res = results[i];
        if (!res || !res.length) continue;
        if (res.isFinal === false) continue;
        const primary = sanitizeSpeechText(res[0] && res[0].transcript, 240);
        if (!primary) continue;
        const alts = [];
        for (let j = 1; j < res.length && j < 4; j++) {
          const alt = sanitizeSpeechText(res[j] && res[j].transcript, 120);
          if (alt && alt !== primary) alts.push(alt);
        }
        this._utteranceSeq += 1;
        const utteranceId = `loc-${this._utteranceSeq}`;
        this.onDispatchTranscript({
          transcript: primary,
          alternatives: alts,
          isFinal: true,
          source: "local_asr",
          utteranceId,
        });
      }
    };

    rec.onerror = (ev) => {
      if (this._asrInstance !== rec) return;
      const code = String((ev && ev.error) || "asr_error");
      this.asrError = code;
      if (code === "not-allowed" || code === "service-not-allowed") {
        this._asrPermanentError = true;
      }
      this.asrActive = false;
      this._emitState();
    };

    rec.onend = () => {
      if (this._asrInstance !== rec) return;
      this._asrInstance = null;
      this.asrActive = false;
      this._emitState();
      if (this._shouldRunLocalAsr()) {
        this._clearAsrRestartTimer();
        this._asrRestartTimer = setTimeout(() => {
          this._asrRestartTimer = null;
          if (this._shouldRunLocalAsr()) this._startLocalAsr();
        }, this.asrRestartDelayMs);
      }
    };

    try {
      rec.start();
      return true;
    } catch (e) {
      this._asrInstance = null;
      this.asrActive = false;
      this.asrError = (e && e.message) || "asr_start_failed";
      this._emitState();
      return false;
    }
  }

  _stopLocalAsr({ keepError = true } = {}) {
    this._clearAsrRestartTimer();
    const rec = this._asrInstance;
    this._asrInstance = null;
    if (rec) {
      const noop = () => {};
      rec.onstart = rec.onresult = rec.onerror = rec.onend = noop;
      try {
        if (typeof rec.abort === "function") rec.abort();
        else if (typeof rec.stop === "function") rec.stop();
      } catch (e) { /* ignore */ }
    }
    this.asrActive = false;
    if (!keepError) this.asrError = null;
    this._emitState();
  }

  async _startLocalLevelIfNeeded({ force = false } = {}) {
    if (!this.active || this.roundType !== "energy") return;
    if ((!force && !this.needsLocalLevel()) || this.localLevelActive) return;
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") return;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    this.localLevelError = null;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (!this.active || this.roundType !== "energy") {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const ctx = new AC();
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.55;
      src.connect(analyser);
      const timeBuf = new Float32Array(analyser.fftSize);
      const freqBuf = new Uint8Array(analyser.frequencyBinCount);
      this._localLevelStream = stream;
      this._localLevelCtx = ctx;
      this.localLevelActive = true;
      this._localLevelTimer = setInterval(() => {
        if (!this.active || this.roundType !== "energy") {
          this._stopLocalLevel();
          return;
        }
        let sum = 0;
        if (typeof analyser.getFloatTimeDomainData === "function") {
          analyser.getFloatTimeDomainData(timeBuf);
          for (let i = 0; i < timeBuf.length; i++) sum += timeBuf[i] * timeBuf[i];
        }
        const rms = Math.sqrt(sum / timeBuf.length);
        const level = Math.min(1, Number((rms * 3.8).toFixed(3)));
        analyser.getByteFrequencyData(freqBuf);
        const bars = [];
        const step = Math.max(1, Math.floor(freqBuf.length / 10));
        for (let b = 0; b < 5; b++) {
          const val = freqBuf[Math.min(freqBuf.length - 1, (b + 1) * step)] || 0;
          bars.push(Number(Math.min(1, Math.max(level * 0.65, val / 220)).toFixed(2)));
        }
        this.onLocalLevel({ level, rms: Number(rms.toFixed(4)), bars });
      }, 55);
      this._emitState();
    } catch (e) {
      this.localLevelActive = false;
      this.localLevelError = (e && (e.name || e.message)) || "mic_error";
      this._emitState();
    }
  }

  _stopLocalLevel() {
    if (this._localLevelTimer) {
      clearInterval(this._localLevelTimer);
      this._localLevelTimer = null;
    }
    if (this._localLevelStream) {
      try { this._localLevelStream.getTracks().forEach((t) => t.stop()); } catch (e) { /* ignore */ }
      this._localLevelStream = null;
    }
    if (this._localLevelCtx) {
      try { this._localLevelCtx.close(); } catch (e) { /* ignore */ }
      this._localLevelCtx = null;
    }
    if (this.localLevelActive) {
      this.localLevelActive = false;
      this._emitState();
    }
  }

  enterSpeakQuest(meta = {}) {
    this.active = true;
    this.lessonId = meta.lessonId || null;
    this.title = sanitizeSpeechText(meta.title || "开口魔法屋", 40);
    this.template = meta.template || "speak_quest";
    this.localOnly = !!meta.localOnly;
    const defaultLang = (this.template === "english_phonics_lab" || this.template === "english_reader") ? "en-US" : "zh-CN";
    this.lang = typeof meta.lang === "string" && meta.lang.trim() ? meta.lang.trim() : defaultLang;
    this.roundType = meta.roundType === "energy" ? "energy" : "say";
    this.roundIndex = Number(meta.roundIndex) || 0;
    this.target = sanitizeSpeechText(meta.target || "", 30);
    this.pinyin = sanitizeSpeechText(meta.pinyin || "", 32);
    this.meaning = sanitizeSpeechText(meta.meaning || "", 30);
    this.prompt = sanitizeSpeechText(meta.prompt || "", 80);
    this._asrPermanentError = false;
    this.asrError = null;
    this.localLevelError = null;

    // 关键时序：先暂停外部 AI 语音上行（仅确定性语音关），再按需启动本地单路采集，防止麦克风抢占与双路重听
    if (!this.localOnly) {
      this.pauseReasons.add("speak_quest");
      if (meta.demoPlaying) {
        this.demoPlaying = true;
        this.echoGuardUntil = this.nowFn() + 9000;
        this.pauseReasons.add("demo_speak");
      }
      this._syncUplinkPause("enter_speak_quest");
    } else if (meta.demoPlaying) {
      this.demoPlaying = true;
      this.echoGuardUntil = this.nowFn() + 9000;
    }

    if (this.roundType === "say") {
      this._stopLocalLevel();
      this._startLocalAsr();
    } else {
      this._stopLocalAsr();
      this._startLocalLevelIfNeeded();
    }
    this._emitState();
    return this.getState();
  }

  updateStageState(tplState) {
    if (!this.active || !tplState || typeof tplState !== "object") return;
    if (tplState.finished === true || tplState.completed === true || tplState.graduated === true) {
      this.exitSpeakQuest("lesson_finished");
      return;
    }
    if (tplState.title) this.title = sanitizeSpeechText(tplState.title, 40);
    if (Number.isFinite(Number(tplState.round_index))) this.roundIndex = Number(tplState.round_index);
    if (typeof tplState.target === "string") this.target = sanitizeSpeechText(tplState.target, 30);
    if (typeof tplState.pinyin === "string") this.pinyin = sanitizeSpeechText(tplState.pinyin, 32);
    if (typeof tplState.meaning === "string") this.meaning = sanitizeSpeechText(tplState.meaning, 30);
    if (typeof tplState.prompt === "string") this.prompt = sanitizeSpeechText(tplState.prompt, 80);
    if (typeof tplState.lang === "string" && tplState.lang.trim()) this.lang = tplState.lang.trim();

    const nextType = tplState.round_type === "energy" ? "energy" : "say";
    const typeChanged = nextType !== this.roundType;
    this.roundType = nextType;
    if (this.localOnly && this.isVoiceCallActive()) {
      this._stopLocalAsr();
      this._stopLocalLevel();
    } else if (typeChanged) {
      if (nextType === "say") {
        this._stopLocalLevel();
        if (this._shouldRunLocalAsr()) this._startLocalAsr();
      } else {
        this._stopLocalAsr();
        this._startLocalLevelIfNeeded();
      }
    } else if (nextType === "say" && this._shouldRunLocalAsr() && !this.asrActive) {
      this._startLocalAsr();
    } else if (nextType === "energy" && !this.localLevelActive && this.needsLocalLevel()) {
      this._startLocalLevelIfNeeded();
    }
    this._emitState();
  }

  requestLocalCapture(reason = "user_tap") {
    if (!this.active) return this.getState();
    this._asrPermanentError = false;
    this.asrError = null;
    this.localLevelError = null;
    // 用户主动点麦克风开口跟读时，立即解除上一段示范朗读的回声保护窗
    this.demoPlaying = false;
    this.echoGuardUntil = 0;
    if (this._demoCooldownTimer) {
      clearTimeout(this._demoCooldownTimer);
      this._demoCooldownTimer = null;
    }
    if (this.roundType === "energy") {
      this._stopLocalAsr();
      this._startLocalLevelIfNeeded({ force: true });
    } else {
      this._stopLocalLevel();
      this._startLocalAsr();
    }
    console.info("[kids-island][voice-route] local capture requested", {
      reason,
      template: this.template,
      roundType: this.roundType,
      lang: this.lang,
      asrActive: this.asrActive,
      localLevelActive: this.localLevelActive,
    });
    this._emitState();
    return this.getState();
  }

  exitSpeakQuest(reason = "exit") {
    const wasActive = this.active;
    const wasLocalOnly = this.localOnly;
    this.active = false;
    this.localOnly = false;
    this.lang = "zh-CN";
    this.lessonId = null;
    this.template = null;
    this.target = "";
    this.pinyin = "";
    this.meaning = "";
    this.prompt = "";

    // 关键时序：先停本地 ASR 与本地电平采集释放音频设备，再恢复 AI 上行
    this._stopLocalAsr();
    this._stopLocalLevel();
    const removed = this.pauseReasons.delete("speak_quest");
    if (!wasLocalOnly && (wasActive || removed || this.uplinkPaused)) {
      this._syncUplinkPause(reason);
    } else {
      this._emitState();
    }
    return this.getState();
  }

  syncVoiceCallConnection(reason = "voice_state") {
    if (!this.localOnly) {
      if (this.uplinkGate) {
        const gs = this.uplinkGate.reconcile(reason);
        this.uplinkPaused = !!gs.paused;
        if (gs.method && gs.method !== "none") this.uplinkPauseMethod = gs.method;
        this.pauseTransitions = gs.pauseCount;
        this.resumeTransitions = gs.resumeCount;
      } else if (this.pauseReasons.size > 0) {
        this._syncUplinkPause(reason);
      }
    }
    // 目标 #1153：AI 通话中途关闭释放麦克风时，普通语音收音关无缝接力本地采集；localOnly 关在 AI 通话开启时自动让位
    if (this.active) {
      if (this.localOnly && this.isVoiceCallActive()) {
        this._stopLocalAsr();
        this._stopLocalLevel();
      } else if (this.roundType === "energy") {
        if (!this.localLevelActive && this.needsLocalLevel()) {
          this._startLocalLevelIfNeeded();
        }
      } else if (this._shouldRunLocalAsr() && !this.asrActive) {
        this._startLocalAsr();
      }
    }
    this._emitState();
  }

  beginDemoSpeak(guardMs = 9000) {
    if (this._demoCooldownTimer) {
      clearTimeout(this._demoCooldownTimer);
      this._demoCooldownTimer = null;
    }
    this.demoPlaying = true;
    this.echoGuardUntil = this.nowFn() + Math.max(1200, Number(guardMs) || 9000);
    this._stopLocalAsr();
    this.pauseReasons.add("demo_speak");
    this._syncUplinkPause("demo_start");
    this._emitState();
  }

  endDemoSpeak(cooldownMs = 380) {
    const waitMs = Math.max(120, Number(cooldownMs) || 380);
    this.demoPlaying = false;
    // 硬不变式：冷却窗期间绝不保持 asrActive=true，避免本地 ASR 看似就绪却被 echoGuardUntil 静默丢字
    if (this.asrActive) this._stopLocalAsr();
    this.echoGuardUntil = this.assistantSpeaking ? this.nowFn() + 10000 : this.nowFn() + waitMs;
    if (this._demoCooldownTimer) clearTimeout(this._demoCooldownTimer);
    this._demoCooldownTimer = setTimeout(() => {
      this._demoCooldownTimer = null;
      this.pauseReasons.delete("demo_speak");
      if (!this.demoPlaying && !this.assistantSpeaking) {
        this.echoGuardUntil = Math.min(this.echoGuardUntil, this.nowFn());
      }
      // 若仍在 speak_quest 中，pauseReasons 仍含 "speak_quest"，AI 上行继续保持暂停，仅恢复本地 ASR！
      this._syncUplinkPause("demo_end");
      if (this._shouldRunLocalAsr()) {
        this._startLocalAsr();
      }
      this._emitState();
    }, waitMs);
    this._emitState();
  }

  setAssistantSpeaking(speaking, cooldownMs = 420) {
    const next = !!speaking;
    if (next) {
      if (this._assistantCooldownTimer) {
        clearTimeout(this._assistantCooldownTimer);
        this._assistantCooldownTimer = null;
      }
      this.assistantSpeaking = true;
      this.echoGuardUntil = this.nowFn() + 10000;
      if (this.active) this._stopLocalAsr();
      this._emitState();
      return;
    }
    if (!this.assistantSpeaking) return;
    const waitMs = Math.max(150, Number(cooldownMs) || 420);
    this.assistantSpeaking = false;
    // 助手教读已结束：把回声保护窗收敛为精确尾音冷却窗
    this.echoGuardUntil = this.demoPlaying ? this.nowFn() + 9000 : this.nowFn() + waitMs;
    if (this._assistantCooldownTimer) clearTimeout(this._assistantCooldownTimer);
    this._assistantCooldownTimer = setTimeout(() => {
      this._assistantCooldownTimer = null;
      if (!this.demoPlaying && !this.assistantSpeaking) {
        this.echoGuardUntil = Math.min(this.echoGuardUntil, this.nowFn());
      }
      if (this._shouldRunLocalAsr()) {
        this._startLocalAsr();
      }
      this._emitState();
    }, waitMs);
    this._emitState();
  }

  shouldIgnorePassiveTranscript() {
    const now = this.nowFn();
    if (this.demoPlaying || this.assistantSpeaking || now < this.echoGuardUntil) {
      this.echoSuppressedCount += 1;
      return true;
    }
    // 处于 speak_quest 单通道分流且本地 ASR 可用、AI 上行已暂停时，拦截任何滞留在途的被动外部转写，杜绝双路重复
    if (this.active && this.uplinkPaused && this.asrSupported) {
      this.passiveSuppressedCount += 1;
      return true;
    }
    return false;
  }

  async handleStageJudge(data = {}) {
    if (!data || typeof data !== "object") return { ok: false, reason: "invalid_payload" };
    const outcome = String(data.outcome || "").toLowerCase();
    const source = String(data.source || "local_asr");
    const utteranceId = typeof data.utterance_id === "string" ? data.utterance_id.slice(0, 48) : "";
    const transcript = sanitizeSpeechText(data.transcript || data.spoken || "", 120);

    if (outcome === "matched") {
      this.localMatchedCount += 1;
      this._recordHistory({ outcome: "matched", source, target: sanitizeSpeechText(data.target || this.target, 24), transcript, forwarded: false });
      console.info("[kids-island][voice-route] local matched (0 sent to AI)", {
        lessonId: this.lessonId,
        roundIndex: this.roundIndex,
        source,
      });
      this._emitState();
      return { ok: true, outcome: "matched", forwarded: false };
    }

    if (outcome !== "unmatched") {
      return { ok: false, reason: "unknown_outcome" };
    }

    // AI 自己通过 stage.act voice_answer 下发的判错绝不回环重发
    if (source === "agent_action") {
      return { ok: false, ignored: true, reason: "agent_action_no_loop" };
    }

    const now = this.nowFn();
    if (this.demoPlaying || this.assistantSpeaking || now < this.echoGuardUntil) {
      this.echoSuppressedCount += 1;
      return { ok: false, ignored: true, reason: "echo_guard" };
    }

    if (!transcript) {
      return { ok: false, ignored: true, reason: "empty_transcript" };
    }

    if (utteranceId && this._seenUtteranceIds.has(utteranceId)) {
      this.dedupedCount += 1;
      return { ok: false, deduped: true, reason: "duplicate_utterance_id" };
    }

    const dedupeKey = normalizeDedupeKey(transcript);
    if (dedupeKey && dedupeKey === this.lastForwardKey && (now - this.lastForwardAt) < this.dedupeWindowMs) {
      this.dedupedCount += 1;
      console.info("[kids-island][voice-route] duplicate unmatched deduped", {
        deltaMs: now - this.lastForwardAt,
      });
      this._emitState();
      return { ok: false, deduped: true, reason: "duplicate_window" };
    }

    if (this.lastForwardAt > 0 && (now - this.lastForwardAt) < this.minForwardIntervalMs) {
      this.throttledCount += 1;
      console.info("[kids-island][voice-route] unmatched forward throttled", {
        deltaMs: now - this.lastForwardAt,
      });
      this._emitState();
      return { ok: false, throttled: true, reason: "rate_limited" };
    }

    if (utteranceId) {
      this._seenUtteranceIds.add(utteranceId);
      if (this._seenUtteranceIds.size > 100) {
        const first = this._seenUtteranceIds.values().next().value;
        if (first) this._seenUtteranceIds.delete(first);
      }
    }
    this.lastForwardAt = now;
    this.lastForwardKey = dedupeKey;

    const ctx = {
      title: data.title || this.title || "开口魔法屋",
      roundIndex: Number.isFinite(Number(data.round_index)) ? Number(data.round_index) : this.roundIndex,
      target: data.target || this.target || "",
      pinyin: data.pinyin || this.pinyin || "",
      meaning: data.meaning || this.meaning || "",
      prompt: data.prompt || this.prompt || "",
      transcript,
      lessonId: this.lessonId,
    };
    const summary = formatUnmatchedSummary(ctx);

    let delivery = { delivered: false, channel: "none", reason: "no_handler" };
    try {
      const res = await this.onForwardToAi({ summary, transcript, context: ctx });
      if (res && typeof res === "object") delivery = res;
    } catch (e) {
      delivery = { delivered: false, channel: "error", reason: (e && e.message) || "forward_failed" };
    }

    this.forwardedToAiCount += 1;
    this.lastForwarded = {
      summary,
      target: sanitizeSpeechText(ctx.target, 24),
      transcript,
      channel: delivery.channel || "none",
      delivered: !!delivery.delivered,
      ts: Math.round(now / 1000),
    };
    this._recordHistory({
      outcome: "unmatched",
      source,
      target: sanitizeSpeechText(ctx.target, 24),
      transcript,
      forwarded: true,
      delivered: !!delivery.delivered,
    });
    console.info("[kids-island][voice-route] forwarded unmatched to AI", {
      lessonId: this.lessonId,
      roundIndex: ctx.roundIndex,
      delivered: !!delivery.delivered,
      channel: delivery.channel || "none",
    });
    this._emitState();
    return { ok: true, outcome: "unmatched", forwarded: true, summary, delivery };
  }

  _recordHistory(item) {
    this.history.push({ ...item, ts: Math.round(this.nowFn() / 1000) });
    if (this.history.length > 10) this.history.shift();
  }

  destroy() {
    if (this._demoCooldownTimer) { clearTimeout(this._demoCooldownTimer); this._demoCooldownTimer = null; }
    if (this._assistantCooldownTimer) { clearTimeout(this._assistantCooldownTimer); this._assistantCooldownTimer = null; }
    this.pauseReasons.clear();
    this.exitSpeakQuest("destroy");
  }

  _isLocalCaptureArmed() {
    if (!this.active) return false;
    if (this.asrActive || this.localLevelActive) return true;
    // 读题/示范短时回声保护窗内本地收音处于自动恢复就绪态，保持 UI 稳定不闪烁为未开麦（asrActive 仍严格为 false）
    const duckedForEcho = !!(this.demoPlaying || this.nowFn() < this.echoGuardUntil);
    if (
      this.roundType === "say"
      && duckedForEcho
      && !this.assistantSpeaking
      && !this._asrPermanentError
      && !(this.localOnly && this.isVoiceCallActive())
      && this._hasAsrSupport()
    ) {
      return true;
    }
    return false;
  }

  getSnapshotSummary() {
    return {
      active: this.active,
      round_type: this.active ? this.roundType : null,
      lang: this.active ? this.lang : null,
      local_only: this.localOnly,
      uplink_paused: this.uplinkPaused,
      pause_method: this.uplinkPauseMethod,
      asr_active: this.asrActive,
      local_level_active: this.localLevelActive,
      local_capture_active: this._isLocalCaptureArmed(),
    };
  }

  getState() {
    return {
      active: this.active,
      lessonId: this.lessonId,
      template: this.template,
      roundType: this.roundType,
      lang: this.lang,
      localOnly: this.localOnly,
      roundIndex: this.roundIndex,
      target: this.target,
      uplinkPaused: this.uplinkPaused,
      uplinkPauseMethod: this.uplinkPauseMethod,
      pauseReasons: Array.from(this.pauseReasons),
      pauseTransitions: this.pauseTransitions,
      resumeTransitions: this.resumeTransitions,
      demoPlaying: this.demoPlaying,
      assistantSpeaking: this.assistantSpeaking,
      echoGuardRemainingMs: Math.max(0, Math.round(this.echoGuardUntil - this.nowFn())),
      asrSupported: this.asrSupported,
      asrActive: this.asrActive,
      asrError: this.asrError,
      localLevelActive: this.localLevelActive,
      localLevelError: this.localLevelError,
      localCaptureActive: this._isLocalCaptureArmed(),
      localMatchedCount: this.localMatchedCount,
      forwardedToAiCount: this.forwardedToAiCount,
      dedupedCount: this.dedupedCount,
      throttledCount: this.throttledCount,
      echoSuppressedCount: this.echoSuppressedCount,
      passiveSuppressedCount: this.passiveSuppressedCount,
      lastForwarded: this.lastForwarded ? { ...this.lastForwarded } : null,
      history: this.history.slice(-5),
    };
  }
}
