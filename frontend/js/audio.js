import { AudioArbiter } from "./audio-arbiter.js";

const MOOD_LABEL = {
  happy: "开心",
  gentle: "温柔",
  curious: "好奇",
  sleepy: "困困的",
  thinking: "思考中",
  excited: "超开心",
  calm: "安静",
};

// 防御性剥离平台语音/对话协议残留的 [say] / 【say】 前缀标记（#712 N-10）。
export function stripSayPrefix(raw) {
  if (typeof raw !== "string") return "";
  let s = raw.replace(/\r\n/g, "\n");
  // 剥离开头及每行开头可能连续出现的 [say] / 【say】 标记
  s = s.replace(/(?:^|\n)(?:[ \t]*[\[【]\s*say\s*[\]】][ \t]*)+/gi, (m) => (m.startsWith("\n") ? "\n" : ""));
  return s.trim();
}

function safeAudioUrl(url) {
  if (typeof url !== "string" || !url) return null;
  const u = url.trim();
  if (u.startsWith("/") && !u.startsWith("//")) return u;
  try {
    const parsed = new URL(u, window.location.origin);
    if (parsed.origin === window.location.origin) return parsed.pathname + parsed.search;
  } catch (e) { /* ignore */ }
  return null;
}

export function hasWebSpeechSynthesis() {
  try {
    return !!(
      typeof window !== "undefined"
      && window.speechSynthesis
      && typeof window.speechSynthesis.speak === "function"
      && typeof window.SpeechSynthesisUtterance === "function"
    );
  } catch (e) {
    return false;
  }
}

export function isAndroidWebViewEnv() {
  try {
    const ua = (typeof navigator !== "undefined" && navigator && navigator.userAgent) ? String(navigator.userAgent) : "";
    return /Android/i.test(ua) && (/\bwv\b/i.test(ua) || /SupaiApp\//i.test(ua));
  } catch (e) {
    return false;
  }
}

// 第一层音效 SFX（轻柔闪避，不因通话封杀）。
export class Sfx {
  constructor() {
    this.ctx = null;
    this.plays = 0;
    this.log = [];
    this.enabled = true;
    this.duckReasons = { video: false, voiceCall: false, aiSpeaking: false, userSpeaking: false, narration: false };
    this.mixGain = 1.0;
  }

  setMixDuck(patch = {}) {
    if (patch && typeof patch === "object") {
      if ("video" in patch) this.duckReasons.video = !!patch.video;
      if ("voiceCall" in patch) this.duckReasons.voiceCall = !!patch.voiceCall;
      if ("aiSpeaking" in patch) this.duckReasons.aiSpeaking = !!patch.aiSpeaking;
      if ("userSpeaking" in patch) this.duckReasons.userSpeaking = !!patch.userSpeaking;
      if ("narration" in patch) this.duckReasons.narration = !!patch.narration;
    }
    if (this.duckReasons.video) this.mixGain = 0.32;
    else if (this.duckReasons.userSpeaking || this.duckReasons.aiSpeaking) this.mixGain = 0.36;
    else if (this.duckReasons.voiceCall) this.mixGain = 0.44;
    else if (this.duckReasons.narration) this.mixGain = 0.52;
    else this.mixGain = 1.0;
    return this.mixGain;
  }

  getMixState() {
    return {
      enabled: this.enabled,
      mixGain: this.mixGain,
      duckReasons: { ...this.duckReasons },
      plays: this.plays,
      ctxState: this.ctx ? this.ctx.state : "none",
    };
  }

  unlock() {
    try {
      if (!this.ctx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return null;
        this.ctx = new Ctx();
      }
      if (this.ctx.state === "suspended") return this.ctx.resume().catch(() => {});
    } catch (e) { /* audio is best-effort */ }
    return null;
  }

  tone(freq, delay, dur, type = "triangle", vol = 0.14) {
    if (!this.enabled || !this.ctx) return;
    const effVol = Math.max(0.002, vol * this.mixGain);
    try {
      const t0 = this.ctx.currentTime + (delay || 0);
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, t0);
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(effVol, t0 + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(gain);
      gain.connect(this.ctx.destination);
      osc.start(t0);
      osc.stop(t0 + dur + 0.03);
    } catch (e) { /* ignore */ }
  }

  play(name) {
    const resuming = this.unlock();
    this.plays += 1;
    this.log.push(name);
    if (this.log.length > 50) this.log.shift();
    const notes = {
      tap: [[620, 0, 0.09, "triangle", 0.11]],
      open: [[520, 0, 0.1, "sine", 0.1], [720, 0.06, 0.12, "sine", 0.09]],
      close: [[420, 0, 0.09, "sine", 0.08]],
      correct: [523.25, 659.25, 783.99, 1046.5].map((f, i) => [f, i * 0.11, 0.2, "triangle", 0.13]),
      wrong: [[310, 0, 0.16, "sine", 0.1], [250, 0.1, 0.2, "sine", 0.09]],
      star: [1318.5, 1568, 2093].map((f, i) => [f, i * 0.07, 0.16, "sine", 0.09]),
      unlock: [523.25, 659.25, 783.99, 1046.5, 1318.5].map((f, i) => [f, i * 0.09, 0.24, "triangle", 0.12]),
      happy: [[880, 0, 0.1, "triangle", 0.1], [1174.7, 0.08, 0.16, "triangle", 0.1]],
      rest: [[392, 0, 0.4, "sine", 0.08], [329.6, 0.3, 0.6, "sine", 0.07]],
    }[name] || [[600, 0, 0.08, "triangle", 0.1]];
    const emit = () => notes.forEach((n) => this.tone(...n));
    if (resuming && this.ctx && this.ctx.state === "suspended") {
      resuming.then(() => { if (this.ctx && this.ctx.state === "running") emit(); });
      return;
    }
    emit();
  }
}

// 第二层音频执行器：字幕轨 + AudioArbiter（user > ai > local）。
export class SubtitleTrack {
  constructor({
    textEl,
    railEl,
    moodEl,
    statusEl,
    arbiter = null,
    ttsEndpoint = "/api/tts",
    fetchFn = null,
    onAudioDiag = null,
    onSpeakingChange,
    onLocalSpeechLifecycle,
    onStopExternalLocalAudio,
    onMixDuckChange,
    onStatusChange = null,
    isExternalAudioBusy = null,
  }) {
    this.textEl = textEl;
    this.railEl = railEl;
    this.moodEl = moodEl;
    this.statusEl = statusEl;
    this.ttsEndpoint = typeof ttsEndpoint === "string" ? ttsEndpoint.trim() : "/api/tts";
    this.platformTtsEnabled = true;
    this._platformTtsCooldownUntil = 0;
    this.fetchFn = typeof fetchFn === "function" ? fetchFn : null;
    this.onAudioDiag = typeof onAudioDiag === "function" ? onAudioDiag : (() => {});
    this.onSpeakingChange = onSpeakingChange || (() => {});
    this.onLocalSpeechLifecycle = onLocalSpeechLifecycle || (() => {});
    this.onStopExternalLocalAudio = onStopExternalLocalAudio || (() => {});
    this.onMixDuckChange = onMixDuckChange || (() => {});
    this.onStatusChange = typeof onStatusChange === "function" ? onStatusChange : (() => {});
    this.isExternalAudioBusy = typeof isExternalAudioBusy === "function" ? isExternalAudioBusy : null;

    this.token = 0;
    this.audioEl = null;
    this.ttsTimer = null;
    this._speechStartTimer = null;
    this.speaking = false;
    this._activeUtterance = null;
    this._activeObjectUrl = null;
    this._ttsAbort = null;
    this._loadGateCleanup = null;
    this._autoplayRetry = null;
    this._autoplayRetryCleanup = null;
    this._onFinishOnce = null;
    this._activeArbiterToken = 0;

    this.state = {
      text: "",
      mood: "happy",
      mode: "idle",
      videoPlaying: false,
      voiceCallActive: false,
      agentSayOnly: false,
      agentSayEpoch: null,
      blockedMachineWrites: 0,
      suppressedCalls: 0,
      demoCalls: 0,
      essentialCalls: 0,
      deferredCalls: 0,
      pending: null,
      last: null,
      ttsCalls: 0,
      audioPlays: 0,
      platformTtsPlays: 0,
      platformTtsErrors: 0,
      platformTtsDeferredForLoad: 0,
      platformTtsDeduped: 0,
      platformTtsCacheHits: 0,
      platformTtsInFlight: 0,
      platformTtsMaxInFlight: 0,
      ttsUnavailableCount: 0,
      ttsBackend: "none",
      ttsError: "",
      source: "none",
      ttsSupported: hasWebSpeechSynthesis(),
      ttsVoicesCount: 0,
      lastTtsEvent: "none",
      lastDemoDecision: null,
      demoDecisionSeq: 0,
      autoplayRetryPending: false,
    };

    this.arbiter = arbiter || new AudioArbiter({
      onStopLocalPlayback: (reason) => {
        this._teardownPlaybackOnly();
        try { this.onStopExternalLocalAudio(reason); } catch (e) { /* ignore */ }
        this.setSpeaking(false);
        this._applyIdleStatus();
      },
      onExecuteDeferred: (deferredPayload) => {
        if (!deferredPayload) return;
        this._executeCoordinatedDemo(deferredPayload.cmd, deferredPayload.opts);
      },
      onLocalSpeechChange: (phase, localSpeech, meta) => {
        try {
          this.onLocalSpeechLifecycle(phase, localSpeech, meta);
        } catch (e) { /* ignore */ }
      },
      onMixDuckChange: (duckPatch) => {
        try { this.onMixDuckChange(duckPatch); } catch (e) { /* ignore */ }
      },
      onStateChange: () => {
        this._syncIdleVisualState();
      },
      isExternalBusy: this.isExternalAudioBusy,
    });
    this._applyIdleStatus();
  }

  _idleStatus() {
    if (this.arbiter.userSpeaking) return ["正在听你说", false, "user-speaking"];
    if (this.arbiter.aiSpeaking) return ["波波说话中", false, "ai-speaking"];
    if (this.state.videoPlaying) return ["视频声音播放中 · 旁白静音", true, "video-muted"];
    if (this.state.voiceCallActive) return ["正在听你说话", false, "voice-call-muted"];
    return ["准备就绪", false, "idle"];
  }

  _applyIdleStatus() {
    const [txt, muted, badgeState] = this._idleStatus();
    this.setStatus(txt, muted, badgeState);
  }

  _syncIdleVisualState() {
    if (!this.speaking) {
      this.state.mode = this.arbiter.userSpeaking
        ? "user-speaking"
        : (this.arbiter.aiSpeaking
          ? "ai-speaking"
          : (this.state.videoPlaying
            ? "video-muted"
            : (this.state.voiceCallActive ? "voice-call-coordinated" : "idle")));
      this._applyIdleStatus();
    }
  }

  setMood(mood) {
    const m = mood && MOOD_LABEL[mood] ? mood : "happy";
    this.state.mood = m;
    if (this.moodEl) {
      this.moodEl.textContent = MOOD_LABEL[m];
      this.moodEl.dataset.mood = m;
    }
    if (this.railEl) this.railEl.dataset.mood = m;
  }

  setStatus(text, muted = false, badgeState = "") {
    if (!this.statusEl) return;
    this.statusEl.textContent = text;
    this.statusEl.classList.toggle("muted", !!muted);
    const isCallBadge = badgeState === true || badgeState === "voice-call-muted";
    this.statusEl.classList.toggle("voice-call-muted", isCallBadge);
    this.statusEl.classList.toggle("ai-speaking", badgeState === "ai-speaking");
    this.statusEl.classList.toggle("user-speaking", badgeState === "user-speaking");
    this.statusEl.classList.toggle("local-speaking", badgeState === "local-speaking");
    if (typeof badgeState === "string" && badgeState) {
      this.statusEl.dataset.audioState = badgeState;
    }
    try { this.onStatusChange(text, typeof badgeState === "string" ? badgeState : ""); } catch (e) { /* ignore */ }
  }

  setSpeaking(on) {
    if (this.speaking === on) return;
    this.speaking = on;
    if (this.railEl) this.railEl.classList.toggle("speaking", on);
    if (!on) {
      this._syncIdleVisualState();
    }
    this.onSpeakingChange(on);
  }

  _flushFinishCallback() {
    if (typeof this._onFinishOnce === "function") {
      const cb = this._onFinishOnce;
      this._onFinishOnce = null;
      try { cb(); } catch (e) { /* ignore */ }
    }
  }

  _revokeObjectUrl() {
    if (this._activeObjectUrl) {
      try { URL.revokeObjectURL(this._activeObjectUrl); } catch (e) { /* ignore */ }
      this._activeObjectUrl = null;
    }
  }

  _abortPendingTts() {
    if (this._ttsAbort) {
      try { this._ttsAbort.abort(); } catch (e) { /* ignore */ }
      this._ttsAbort = null;
    }
  }

  _clearLoadGate() {
    if (this._loadGateCleanup) { try { this._loadGateCleanup(); } catch (e) {} this._loadGateCleanup = null; }
  }

  _clearAutoplayRetry() {
    this._autoplayRetry = null;
    this.state.autoplayRetryPending = false;
    if (this._autoplayRetryCleanup) { try { this._autoplayRetryCleanup(); } catch (e) {} this._autoplayRetryCleanup = null; }
  }

  _armAutoplayRetry(retryCtx) {
    if (!retryCtx || typeof window === "undefined" || !window.addEventListener) return;
    this._clearAutoplayRetry();
    this._autoplayRetry = { ...retryCtx, ts: Date.now() };
    this.state.autoplayRetryPending = true;
    const go = () => {
      const item = this._autoplayRetry;
      this._clearAutoplayRetry();
      if (!item || (Date.now() - item.ts) > 30000) return;
      if (this.arbiter.aiSpeaking || this.arbiter.userSpeaking || this.state.videoPlaying) return;
      this.speakUserDemo(item.cmd, { ...item.opts, userInitiated: true });
    };
    window.addEventListener("pointerdown", go, true);
    window.addEventListener("keydown", go, true);
    this._autoplayRetryCleanup = () => {
      window.removeEventListener("pointerdown", go, true);
      window.removeEventListener("keydown", go, true);
    };
  }

  _teardownPlaybackOnly() {
    this.token += 1;
    if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
    if (this._speechStartTimer) { clearTimeout(this._speechStartTimer); this._speechStartTimer = null; }
    this._clearLoadGate();
    this._clearAutoplayRetry();
    this._abortPendingTts();
    this._activeUtterance = null;
    this._activeArbiterToken = 0;
    if (this.audioEl) {
      try {
        this.audioEl.onloadedmetadata = null;
        this.audioEl.onplaying = null;
        this.audioEl.onended = null;
        this.audioEl.onerror = null;
        this.audioEl.pause();
        this.audioEl.removeAttribute("src");
        this.audioEl.load();
      } catch (e) { /* ignore */ }
      this.audioEl = null;
    }
    this._revokeObjectUrl();
    try {
      if (hasWebSpeechSynthesis()) window.speechSynthesis.cancel();
    } catch (e) { /* ignore */ }
    this._flushFinishCallback();
  }

  _teardownAudio(reason = "teardown") {
    this._teardownPlaybackOnly();
    if (this.arbiter.localSpeech.speaking) {
      this.arbiter.stopLocalSpeech(reason, { isInterrupt: false, silentState: true });
    }
  }

  stopSpeech(statusText, reason = "stop_speech") {
    this.arbiter._clearDeferred(reason);
    this._teardownPlaybackOnly();
    this.arbiter.stopLocalSpeech(reason, { isInterrupt: false });
    this.setSpeaking(false);
    if (statusText) this.setStatus(statusText);
  }

  interruptLocalSpeech(reason = "external_interrupt", opts = {}) {
    return this.arbiter.interruptLocalSpeech(reason, opts);
  }

  clearSubtitle(r = "clear") {
    this.state.text = ""; this.state.source = "none"; this.state.last = null;
    if (this.textEl) this.textEl.textContent = "";
    console.info("[kids-island][subtitle] cleared", { reason: String(r || "") });
  }
  _isOlderEpoch(ep, cur) {
    if (cur == null) return false;
    const d = (cur - ep) & 0xffff;
    return d > 0 && d < 0x8000;
  }
  setAgentSay(raw, { mood = "happy", epoch = null } = {}) {
    const text = stripSayPrefix(typeof raw === "string" ? raw : "");
    if (!text) return false;
    if (Number.isFinite(epoch)) {
      const ep = epoch & 0xffff;
      if (this._isOlderEpoch(ep, this.state.agentSayEpoch)) return false;
      this.state.agentSayEpoch = ep;
    }
    this.state.text = text; this.state.last = { text, audio_url: null, mood }; this.state.source = "agent_say";
    if (this.textEl) this.textEl.textContent = text;
    this.setMood(mood);
    if (!this.speaking) { this.state.mode = "text"; this._applyIdleStatus(); }
    return true;
  }
  handleAgentStopPlayback({ epoch = null, reason = "stop_playback" } = {}) {
    this.arbiter.setAiSpeaking(false, reason);
    if (Number.isFinite(epoch)) {
      const ep = epoch & 0xffff;
      if (!this._isOlderEpoch(ep, this.state.agentSayEpoch)) this.state.agentSayEpoch = ep;
    }
  }

  speak(cmd, { local = false, silent = false, userInitiated = false, onStart, onEnd } = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const isIdleNag = !!(cmd && (cmd.category === "idle_nag" || cmd.silent === true || text.includes("是不是在认真思考呀")));
    const audioUrl = safeAudioUrl(cmd.audio_url);
    const mood = cmd.mood || "happy";
    if (!this.state.agentSayOnly) {
      this.state.text = text;
      this.state.last = { text, audio_url: audioUrl, mood };
      this.state.source = local ? "local" : "command";
      if (this.textEl) this.textEl.textContent = text;
      this.setMood(mood);
    } else {
      this.state.blockedMachineWrites += 1;
    }

    if (silent) {
      // 仅更新字幕（如 AI 说话的同步文字或首屏欢迎静默文字），不打断也不抢占本地声道
      if (!this.speaking) {
        this.state.mode = "text";
        this._applyIdleStatus();
      }
      return false;
    }

    if (isIdleNag) {
      this.state.suppressedCalls += 1;
      this.state.pending = null;
      this._applyIdleStatus();
      return false;
    }

    if (this.state.videoPlaying) {
      this._teardownAudio("video_playing");
      this.setSpeaking(false);
      this.state.pending = { text, audio_url: audioUrl, mood };
      this.state.mode = "video-muted";
      this.setStatus("视频声音优先 · 旁白静音", true, "video-muted");
      return false;
    }

    const decision = this.arbiter.requestLocalSpeech({
      text,
      audioUrl,
      source: audioUrl ? "audio_file" : "narration",
      userInitiated: false,
      essentialPrompt: false,
      keepSubtitle: false,
      watchdogMs: Number(cmd.watchdogMs) || 0,
    });

    if (!decision.allowed) {
      this.state.suppressedCalls += 1;
      this.state.pending = null;
      this._syncIdleVisualState();
      return false;
    }

    this._onFinishOnce = typeof onEnd === "function" ? onEnd : null;
    this._activeArbiterToken = decision.token;
    if (typeof onStart === "function") {
      try { onStart(); } catch (e) { /* ignore */ }
    }
    this.token += 1;
    this._playNarration({ text, audio_url: audioUrl, mood }, this.token, decision.token, !!userInitiated);
    return true;
  }

  _prePlayYielded(token, arbiterToken, deferredPayload = null) {
    if (token !== this.token) return true;
    const ext = this.isExternalAudioBusy ? this.isExternalAudioBusy() : null;
    if (ext && ext.userSpeaking) this.arbiter.setUserSpeaking(true, ext.reason || "pre_play_user");
    if (ext && ext.aiSpeaking) this.arbiter.setAiSpeaking(true, ext.reason || "pre_play_ai");
    if (!this.arbiter.aiSpeaking && !this.arbiter.userSpeaking && !this.state.videoPlaying) return false;
    console.info("[kids-island][audio-arbiter] pre_play_focus_yield", {
      ai: this.arbiter.aiSpeaking,
      user: this.arbiter.userSpeaking,
      hasRetry: !!deferredPayload,
    });
    this._finish(token, arbiterToken, "pre_play_focus_yield");
    if (this.arbiter.aiSpeaking && !this.arbiter.userSpeaking && deferredPayload && deferredPayload.cmd) {
      this.speakUserDemo(deferredPayload.cmd, { ...(deferredPayload.opts || {}), deferWhenAiSpeaking: true });
    }
    return true;
  }

  _playNarration(payload, token, arbiterToken, userInitiated = false) {
    if (this._prePlayYielded(token, arbiterToken, null)) return;
    const { text, audio_url } = payload;
    if (audio_url) {
      try {
        const audio = new Audio();
        audio.preload = "none";
        audio.src = audio_url;
        audio.volume = 0.9;
        this.audioEl = audio;
        this.state.mode = "audio";
        if (!this.state.agentSayOnly) this.state.source = "audio_file";
        const fb = () => { if (token !== this.token) return; this.audioEl = null; this._fallbackTts(text, token, { arbiterToken, userInitiated }); };
        audio.onplaying = () => {
          if (token !== this.token) return;
          this.state.audioPlays += 1;
          this.state.mode = "audio";
          if (!this.state.agentSayOnly) this.state.source = "audio_file";
          this.state.ttsBackend = "audio_file";
          this.state.ttsError = "";
          this.setStatus("正在播放课程语音", false, "local-speaking");
          this.setSpeaking(true);
        };
        audio.onended = () => { if (token === this.token) this._finish(token, arbiterToken, "audio_ended"); };
        audio.onerror = fb;
        const p = audio.play();
        if (p && p.catch) p.catch(fb);
        return;
      } catch (e) {}
    }
    this._fallbackTts(text, token, { arbiterToken, userInitiated, retryCtx: !userInitiated ? { cmd: { text, mood: payload.mood || "happy" }, opts: {} } : null });
  }

  setAssistantSpeaking(speaking, reason = "sdk_ai_speaking") {
    if (speaking) this._clearAutoplayRetry();
    this.arbiter.setAiSpeaking(!!speaking, reason);
  }

  setUserSpeaking(speaking, reason = "user_speaking", opts = {}) {
    if (speaking) this._clearAutoplayRetry();
    this.arbiter.setUserSpeaking(!!speaking, reason, opts);
  }

  speakUserDemo(cmd, opts = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const userInitiated = opts.userInitiated !== false;
    const essentialPrompt = !!opts.essentialPrompt;
    const keepSubtitle = !!opts.keepSubtitle;
    const redactSpeech = opts.redactSpeech !== undefined ? !!opts.redactSpeech : keepSubtitle;
    const sourceTag = userInitiated
      ? "user_demo"
      : (essentialPrompt ? "essential_prompt" : "template_auto");

    if (!userInitiated && this.state.videoPlaying) {
      return false;
    }

    const decision = this.arbiter.requestLocalSpeech({
      text,
      userInitiated,
      essentialPrompt,
      deferWhenAiSpeaking: !!opts.deferWhenAiSpeaking,
      keepSubtitle,
      redactSpeech,
      source: sourceTag,
      watchdogMs: Number(opts.watchdogMs || cmd.watchdogMs) || 0,
      deferredPayload: { cmd: { ...cmd, text }, opts },
    });
    this.state.demoDecisionSeq = (this.state.demoDecisionSeq || 0) + 1;
    this.state.lastDemoDecision = {
      allowed: !!decision.allowed,
      deferred: !!decision.deferred,
      routedToAgent: false,
      reason: decision.reason || "",
      source: sourceTag,
      seq: this.state.demoDecisionSeq,
      ts: Date.now(),
    };

    if (decision.deferred) {
      this.state.deferredCalls += 1;
      return true;
    }
    if (!decision.allowed) {
      this.state.suppressedCalls += 1;
      return false;
    }

    return this._startCoordinatedDemoPlayback({ ...cmd, text }, opts, decision.token, sourceTag);
  }

  _executeCoordinatedDemo(cmd, opts = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const userInitiated = opts.userInitiated !== false;
    const essentialPrompt = !!opts.essentialPrompt;
    const keepSubtitle = !!opts.keepSubtitle;
    const redactSpeech = opts.redactSpeech !== undefined ? !!opts.redactSpeech : keepSubtitle;
    const sourceTag = userInitiated
      ? "user_demo"
      : (essentialPrompt ? "essential_prompt" : "template_auto");

    const decision = this.arbiter.requestLocalSpeech({
      text,
      userInitiated,
      essentialPrompt,
      deferWhenAiSpeaking: !!opts.deferWhenAiSpeaking,
      keepSubtitle,
      redactSpeech,
      source: sourceTag,
      watchdogMs: Number(opts.watchdogMs || cmd.watchdogMs) || 0,
      deferredPayload: { cmd: { ...cmd, text }, opts },
    });
    if (!decision.allowed) {
      this.state.suppressedCalls += 1;
      return false;
    }
    return this._startCoordinatedDemoPlayback({ ...cmd, text }, opts, decision.token, sourceTag);
  }

  _startCoordinatedDemoPlayback(
    cmd,
    { onStart, onEnd, keepSubtitle = false, essentialPrompt = false, userInitiated = true, lang = null } = {},
    arbiterToken,
    sourceTag
  ) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const mood = cmd.mood || "happy";
    const ttsLang = (typeof (lang || cmd.lang) === "string" && (lang || cmd.lang).trim()) ? String(lang || cmd.lang).trim() : "zh-CN";

    this._teardownPlaybackOnly();
    this._activeArbiterToken = arbiterToken;
    if (!this.state.agentSayOnly) this.state.source = sourceTag;
    this.state.demoCalls += 1;
    if (essentialPrompt) this.state.essentialCalls += 1;
    // 盲听模式与通话 Agent Say 独占态严禁把本地示范正文覆写入底部字幕（#702/#950）
    if (!keepSubtitle && !this.state.agentSayOnly && this.textEl) {
      this.state.text = text;
      this.textEl.textContent = text;
    } else if (this.state.agentSayOnly) {
      this.state.blockedMachineWrites += 1;
    }
    this.setMood(mood);
    this._onFinishOnce = typeof onEnd === "function" ? onEnd : null;
    if (typeof onStart === "function") {
      try { onStart(); } catch (e) { /* ignore */ }
    }
    const label = this.state.voiceCallActive
      ? (userInitiated ? "波波示范发音 · 智能防叠音" : "正在播报题目 · 智能防叠音")
      : (userInitiated ? "波波示范发音" : "正在播报课程题目");
    this.token += 1;
    const retryCtx = !userInitiated ? { cmd: { ...cmd, text }, opts: { keepSubtitle, essentialPrompt, lang: ttsLang } } : null;
    const audioUrl = safeAudioUrl(cmd.audio_url);
    if (audioUrl) {
      this._playNarration({ text, audio_url: audioUrl, mood }, this.token, arbiterToken, !!userInitiated);
      return true;
    }
    this._fallbackTts(text, this.token, { statusLabel: label, sourceTag, lang: ttsLang, arbiterToken, userInitiated, retryCtx });
    return true;
  }

  refreshWatchdog(token, arbiterToken, ms) {
    if (token === this.token && arbiterToken) this.arbiter.refreshWatchdog(arbiterToken, ms);
  }

  setPlatformTtsEnabled(enabled) {
    this.platformTtsEnabled = !!enabled;
    if (this.platformTtsEnabled) {
      this._platformTtsCooldownUntil = 0;
    }
  }

  _handleTtsUnavailable(token, arbiterToken, { code = "tts_unavailable", status = null, detail = "", fromError = "", retryCtx = null, userInitiated = false } = {}) {
    if (token !== this.token) return;
    const cleanCode = String(code || "tts_unavailable").slice(0, 64);
    this.state.ttsBackend = "none";
    this.state.ttsUnavailableCount += 1;
    this.state.ttsError = cleanCode;
    this.state.lastTtsEvent = `unavailable:${cleanCode}`;
    this.state.mode = "tts-unavailable";
    console.warn("[kids-island][voice-diag] tts_unavailable", { fromError: String(fromError || ""), code: cleanCode, status, source: this.state.source });
    this._finish(token, arbiterToken, "tts_unavailable");
    if (!userInitiated && retryCtx && /not[-_]?allowed|NotAllowedError/i.test(`${cleanCode} ${fromError}`)) {
      this._armAutoplayRetry(retryCtx);
    }
    this.setStatus("朗读暂不可用（可看字幕）", true, "tts-unavailable");
    try { this.onAudioDiag({ kind: "tts_unavailable", code: cleanCode, status, detail: String(detail || "当前环境暂不支持语音朗读，可先看字幕提示").slice(0, 160), fromError: String(fromError || ""), source: this.state.source }); } catch (e) {}
  }

  _schedulePlatformTtsAfterLoad(text, token, opts) {
    this._clearLoadGate();
    this.state.platformTtsDeferredForLoad += 1;
    this.state.mode = "platform-tts-deferred";
    this.state.lastTtsEvent = "platform_tts_deferred_for_load";
    let done = false, t2 = null;
    const go = () => {
      if (done) return;
      done = true;
      this._clearLoadGate();
      if (token !== this.token || this.state.voiceCallActive || this.arbiter.aiSpeaking || this.arbiter.userSpeaking || this.state.videoPlaying) return;
      this._playPlatformTts(text, token, { ...opts, _afterLoad: true });
    };
    const onLoad = () => { t2 = setTimeout(go, 120); };
    const t1 = setTimeout(go, 6000);
    if (typeof window !== "undefined" && window.addEventListener) window.addEventListener("load", onLoad, { once: true });
    this._loadGateCleanup = () => {
      done = true; clearTimeout(t1); if (t2) clearTimeout(t2);
      if (typeof window !== "undefined" && window.removeEventListener) window.removeEventListener("load", onLoad);
    };
  }

  async _playPlatformTts(text, token, opts = {}) {
    if (token !== this.token) return;
    const { arbiterToken = 0, fromError = "", userInitiated = false, _afterLoad = false } = opts;
    if (!this.platformTtsEnabled) {
      this._handleTtsUnavailable(token, arbiterToken, { code: "tts_not_configured", detail: "当前环境未启用平台语音朗读，请看字幕提示", fromError });
      return;
    }
    if (this._platformTtsCooldownUntil && Date.now() < this._platformTtsCooldownUntil) {
      this._handleTtsUnavailable(token, arbiterToken, { code: this.state.ttsError || "tts_cooldown", detail: "平台语音朗读暂不可用，请看字幕提示", fromError });
      return;
    }
    if (!userInitiated && !_afterLoad && typeof document !== "undefined" && document.readyState !== "complete") {
      this._schedulePlatformTtsAfterLoad(text, token, opts);
      return;
    }
    try {
      const mod = await import("./platform-tts.js");
      if (token !== this.token) return;
      await mod.playPlatformTtsAudio(this, text, token, opts);
    } catch (err) {
      if (token !== this.token) return;
      this.state.platformTtsErrors += 1;
      this._handleTtsUnavailable(token, arbiterToken, { code: "platform_tts_load_error", detail: "平台语音模块加载失败，请看字幕提示", fromError });
    }
  }

  _fallbackTts(text, token, { statusLabel = null, sourceTag = null, lang = "zh-CN", arbiterToken = 0, userInitiated = false, retryCtx = null } = {}) {
    this.state.mode = "tts";
    if (!this.state.agentSayOnly) this.state.source = sourceTag || (statusLabel ? "user_demo" : "tts");
    this.state.ttsCalls += 1;
    const isEn = /^en/i.test(lang || "");
    const webTtsOk = hasWebSpeechSynthesis();
    this.state.ttsSupported = webTtsOk;
    const toPlat = (fromError) => this._playPlatformTts(text, token, { statusLabel, sourceTag, lang, arbiterToken, userInitiated, fromError, retryCtx });

    if (!webTtsOk) {
      this.state.lastTtsEvent = "unsupported";
      console.warn("[kids-island][voice-diag] tts_unsupported", { source: this.state.source });
      toPlat("web_tts_unsupported");
      return;
    }

    const synth = window.speechSynthesis;
    let voices = [];
    try { voices = synth.getVoices() || []; this.state.ttsVoicesCount = voices.length; }
    catch (e) { voices = []; this.state.ttsVoicesCount = 0; }

    if (isAndroidWebViewEnv() && voices.length === 0) {
      this.state.lastTtsEvent = "webview_zero_voices";
      console.warn("[kids-island][voice-diag] webview_zero_voices_use_platform_tts", { source: this.state.source });
      toPlat("webview_zero_voices");
      return;
    }

    this.state.ttsBackend = "speech_synthesis";
    this.state.ttsError = "";
    this.setStatus(statusLabel || (isEn ? "英语标准发音朗读" : "正在播报题目"), false, "local-speaking");
    this.setSpeaking(true);
    const finish = (reason = "tts_ended") => this._finish(token, arbiterToken, reason);
    const clearWeb = () => {
      if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
      if (this._speechStartTimer) { clearTimeout(this._speechStartTimer); this._speechStartTimer = null; }
    };
    const onWebFail = (code) => {
      clearWeb();
      this._activeUtterance = null;
      this.setSpeaking(false);
      if (!this.platformTtsEnabled) {
        this._handleTtsUnavailable(token, arbiterToken, { code, detail: "当前环境语音朗读暂不可用，可先看字幕提示", fromError: code, retryCtx, userInitiated });
        return;
      }
      toPlat(code);
    };
    const estimate = Math.max(1800, Math.min(9000, text.length * 220 + 1200));
    this.ttsTimer = setTimeout(() => finish("tts_timer_fallback"), estimate);
    try {
      if (synth.paused && synth.resume) synth.resume();
      const wasBusy = !!(synth.speaking || synth.pending);
      if (wasBusy) synth.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang || "zh-CN";
      u.rate = isEn ? 0.86 : 0.92;
      u.pitch = isEn ? 1.08 : 1.12;
      try {
        const isLang = isEn
          ? (v) => /^en/i.test(v.lang) || /English/i.test(v.name || "")
          : (v) => /^zh/i.test(v.lang) || /Chinese|中文|普通话/i.test(v.name || "");
        const us = (v) => /^en[-_]?US/i.test(v.lang);
        const picked = (isEn && voices.find((v) => v.localService && us(v)))
          || voices.find((v) => v.localService && isLang(v))
          || (isEn && voices.find(us))
          || voices.find(isLang);
        if (picked) u.voice = picked;
      } catch (e) {}
      u.onstart = () => {
        if (this._speechStartTimer) { clearTimeout(this._speechStartTimer); this._speechStartTimer = null; }
        this.state.lastTtsEvent = "onstart";
      };
      u.onend = () => { clearWeb(); this.state.lastTtsEvent = "onend"; finish("tts_onend"); };
      u.onerror = (ev) => {
        if (token !== this.token) return;
        const errCode = String((ev && ev.error) || "unknown");
        this.state.lastTtsEvent = `onerror:${errCode}`;
        console.warn("[kids-island][voice-diag] tts_fallback_error", { error: errCode, voicesCount: this.state.ttsVoicesCount });
        if (errCode === "canceled" || errCode === "interrupted") { finish("tts_onerror"); return; }
        onWebFail(`web_tts_${errCode}`);
      };
      this._activeUtterance = u;
      this.state.lastTtsEvent = "queued";
      if (this.platformTtsEnabled) {
        this._speechStartTimer = setTimeout(() => {
          if (token !== this.token || this._activeUtterance !== u || this.state.lastTtsEvent === "onstart") return;
          try { synth.cancel(); } catch (e) {}
          onWebFail("web_tts_start_timeout");
        }, 1500);
      }
      if (wasBusy) setTimeout(() => {
        if (token === this.token && this._activeUtterance === u && !this._prePlayYielded(token, arbiterToken, retryCtx)) synth.speak(u);
      }, 24);
      else if (!this._prePlayYielded(token, arbiterToken, retryCtx)) synth.speak(u);
    } catch (e) {
      if (token !== this.token) return;
      const errName = (e && e.name) || "Error";
      this.state.lastTtsEvent = "exception";
      console.warn("[kids-island][voice-diag] tts_exception", { name: errName });
      onWebFail(`web_tts_${errName}`);
    }
  }

  _finish(token, arbiterToken = 0, reason = "ended") {
    if (token !== this.token) return;
    if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
    if (this._speechStartTimer) { clearTimeout(this._speechStartTimer); this._speechStartTimer = null; }
    this._abortPendingTts();
    this._activeUtterance = null;
    if (this.audioEl) {
      try {
        this.audioEl.onloadedmetadata = null;
        this.audioEl.onplaying = null;
        this.audioEl.onended = null;
        this.audioEl.onerror = null;
      } catch (e) { /* ignore */ }
      this.audioEl = null;
    }
    this._revokeObjectUrl();
    this._activeArbiterToken = 0;
    this.setSpeaking(false);
    if (arbiterToken) {
      this.arbiter.finishLocalSpeech(arbiterToken, reason);
    } else if (this.arbiter.localSpeech.speaking) {
      this.arbiter.finishLocalSpeech(null, reason);
    }
    this._syncIdleVisualState();
    this._flushFinishCallback();
  }

  // 同步语音通话活跃态与 Agent Say 独占字幕门控。
  setVoiceCallActive(active, reason = "") {
    const next = !!active;
    if (next === this.state.voiceCallActive) return;
    this.state.voiceCallActive = this.state.agentSayOnly = next;
    if (this.railEl) {
      this.railEl.dataset.voiceCallActive = this.railEl.dataset.agentSayOnly = next ? "true" : "false";
    }
    if (next) {
      this._clearAutoplayRetry();
      this.arbiter._clearDeferred("voice_call_enter");
      if (this.speaking || this.arbiter.localSpeech.speaking) {
        this.interruptLocalSpeech("voice_call_enter");
      }
      if (this.state.source !== "agent_say") this.clearSubtitle(`enter:${reason || ""}`);
    } else {
      this.state.agentSayEpoch = null;
    }
    this.arbiter.setVoiceCallActive(next, reason);
    console.info("[kids-island][audio-arbiter] voiceCallActive", { voiceCallActive: next, agentSayOnly: next, reason: String(reason || "") });
    this._syncIdleVisualState();
  }

  // 向后兼容旧调用名
  setVoiceCallMuted(active, reason = "") {
    this.setVoiceCallActive(active, reason);
  }

  setVideoPlaying(playing) {
    const next = !!playing;
    if (this.state.videoPlaying === next) return;
    this.state.videoPlaying = next;
    this.arbiter.setVideoPlaying(next, "video_change");
    if (next) {
      this.state.pending = null;
      this.state.mode = "video-muted";
      this.setStatus("视频声音播放中 · 旁白静音", true, "video-muted");
    } else {
      if (this.state.pending) {
        const pending = this.state.pending;
        this.state.pending = null;
        this.speak(pending);
      } else {
        this._syncIdleVisualState();
      }
    }
  }

  replay({ onStart, onEnd } = {}) {
    if (!this.state.last || this.state.videoPlaying) return false;
    if (this.state.agentSayOnly && this.state.source !== "agent_say") return false;
    return this.speakUserDemo(this.state.last, { userInitiated: true, onStart, onEnd });
  }

  getLocalSpeech() {
    return this.arbiter.getLocalSpeech();
  }

  getState() {
    const arb = this.arbiter.getState();
    const { pending, last, ...s } = this.state;
    return {
      ...s,
      speaking: this.speaking,
      voiceCallMuted: s.voiceCallActive,
      assistantSpeaking: arb.aiSpeaking,
      userSpeaking: arb.userSpeaking,
      activeChannel: arb.activeChannel,
      activeSpeakerCount: arb.activeSpeakerCount,
      hasDeferredPrompt: arb.hasDeferredPrompt,
      localSpeech: arb.localSpeech,
      platformTtsDiag: s.platformTtsDiag || null,
      demoDecisionSeq: s.demoDecisionSeq || 0,
      autoplayRetryPending: !!s.autoplayRetryPending,
    };
  }
}
