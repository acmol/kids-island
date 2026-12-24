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

/** 防御性剥离平台语音/对话协议残留的 [say] / 【say】 前缀标记（#712 N-10）。 */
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

/**
 * 第一层音频：非人声轻提示音效（SFX）。
 * 始终保持启用，绝不因开启语音通话而被封杀；仅在视频/AI说话/用户说话/本地播报时轻柔闪避增益，避免回采与抢声。
 */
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
    };
  }

  unlock() {
    try {
      if (!this.ctx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        this.ctx = new Ctx();
      }
      if (this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
    } catch (e) { /* audio is best-effort */ }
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
    this.unlock();
    this.plays += 1;
    this.log.push(name);
    if (this.log.length > 50) this.log.shift();
    switch (name) {
      case "tap": this.tone(620, 0, 0.09, "triangle", 0.11); break;
      case "open": this.tone(520, 0, 0.1, "sine", 0.1); this.tone(720, 0.06, 0.12, "sine", 0.09); break;
      case "close": this.tone(420, 0, 0.09, "sine", 0.08); break;
      case "correct":
        [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => this.tone(f, i * 0.11, 0.2, "triangle", 0.13));
        break;
      case "wrong":
        this.tone(310, 0, 0.16, "sine", 0.1);
        this.tone(250, 0.1, 0.2, "sine", 0.09);
        break;
      case "star":
        [1318.5, 1568, 2093].forEach((f, i) => this.tone(f, i * 0.07, 0.16, "sine", 0.09));
        break;
      case "unlock":
        [523.25, 659.25, 783.99, 1046.5, 1318.5].forEach((f, i) => this.tone(f, i * 0.09, 0.24, "triangle", 0.12));
        break;
      case "happy":
        this.tone(880, 0, 0.1, "triangle", 0.1);
        this.tone(1174.7, 0.08, 0.16, "triangle", 0.1);
        break;
      case "rest":
        this.tone(392, 0, 0.4, "sine", 0.08);
        this.tone(329.6, 0.3, 0.6, "sine", 0.07);
        break;
      default: this.tone(600, 0, 0.08, "triangle", 0.1);
    }
  }
}

/**
 * 第二层音频执行器：字幕轨 + 单一音频仲裁器（无「网站播报开关」）。
 * 统一承载站点本地非 AI 播报（进关导语、课程配音 <audio>、读题与小喇叭示范），
 * 一切发声经 AudioArbiter 仲裁：用户开口 > AI 波波说话 > 本地非 AI 播报，严保零叠音与超时自愈。
 */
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
  }) {
    this.textEl = textEl;
    this.railEl = railEl;
    this.moodEl = moodEl;
    this.statusEl = statusEl;
    this.ttsEndpoint = typeof ttsEndpoint === "string" ? ttsEndpoint.trim() : "/api/tts";
    this.fetchFn = typeof fetchFn === "function" ? fetchFn : null;
    this.onAudioDiag = typeof onAudioDiag === "function" ? onAudioDiag : (() => {});
    this.onSpeakingChange = onSpeakingChange || (() => {});
    this.onLocalSpeechLifecycle = onLocalSpeechLifecycle || (() => {});
    this.onStopExternalLocalAudio = onStopExternalLocalAudio || (() => {});
    this.onMixDuckChange = onMixDuckChange || (() => {});

    this.token = 0;
    this.audioEl = null;
    this.ttsTimer = null;
    this.speaking = false;
    this._activeUtterance = null;
    this._activeObjectUrl = null;
    this._ttsAbort = null;
    this._onFinishOnce = null;
    this._activeArbiterToken = 0;

    this.state = {
      text: "",
      mood: "happy",
      mode: "idle",
      videoPlaying: false,
      voiceCallActive: false,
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
      ttsUnavailableCount: 0,
      ttsBackend: "none",
      ttsError: "",
      source: "none",
      ttsSupported: hasWebSpeechSynthesis(),
      ttsVoicesCount: 0,
      lastTtsEvent: "none",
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
    });
    this._applyIdleStatus();
  }

  _idleStatus() {
    if (this.arbiter.userSpeaking) return ["正在听你说", false, "user-speaking"];
    if (this.arbiter.aiSpeaking) return ["波波说话中", false, "ai-speaking"];
    if (this.state.videoPlaying) return ["视频声音播放中 · 旁白静音", true, "video-muted"];
    if (this.state.voiceCallActive) return ["智能语音协调中", false, "voice-call-muted"];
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

  _teardownPlaybackOnly() {
    this.token += 1;
    if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
    this._abortPendingTts();
    this._activeUtterance = null;
    this._activeArbiterToken = 0;
    if (this.audioEl) {
      try {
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
    this.arbiter.stopLocalSpeech(reason, { isInterrupt: false });
    this.setSpeaking(false);
    if (statusText) this.setStatus(statusText);
  }

  interruptLocalSpeech(reason = "external_interrupt", opts = {}) {
    return this.arbiter.interruptLocalSpeech(reason, opts);
  }

  speak(cmd, { local = false, silent = false, onStart, onEnd } = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const isIdleNag = !!(cmd && (cmd.category === "idle_nag" || cmd.silent === true || text.includes("是不是在认真思考呀")));
    const audioUrl = safeAudioUrl(cmd.audio_url);
    const mood = cmd.mood || "happy";
    this.state.text = text;
    this.state.last = { text, audio_url: audioUrl, mood };
    this.state.source = local ? "local" : "command";
    if (this.textEl) this.textEl.textContent = text;
    this.setMood(mood);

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
    this._playNarration({ text, audio_url: audioUrl, mood }, this.token, decision.token);
    return true;
  }

  _playNarration(payload, token, arbiterToken) {
    const { text, audio_url } = payload;
    if (audio_url) {
      try {
        const audio = new Audio();
        audio.preload = "none";
        audio.src = audio_url;
        audio.volume = 0.9;
        this.audioEl = audio;
        this.state.mode = "audio";
        this.state.source = "audio_file";
        audio.onplaying = () => {
          if (token !== this.token) return;
          this.state.audioPlays += 1;
          this.state.mode = "audio";
          this.state.source = "audio_file";
          this.state.ttsBackend = "audio_file";
          this.state.ttsError = "";
          this.setStatus("正在播放课程语音", false, "local-speaking");
          this.setSpeaking(true);
        };
        audio.onended = () => {
          if (token !== this.token) return;
          this._finish(token, arbiterToken, "audio_ended");
        };
        audio.onerror = () => {
          if (token !== this.token) return;
          this.audioEl = null;
          this._fallbackTts(text, token, { arbiterToken });
        };
        const p = audio.play();
        if (p && typeof p.catch === "function") {
          p.catch(() => {
            if (token !== this.token) return;
            this.audioEl = null;
            this._fallbackTts(text, token, { arbiterToken });
          });
        }
        return;
      } catch (e) {
        // fall through to TTS
      }
    }
    this._fallbackTts(text, token, { arbiterToken });
  }

  setAssistantSpeaking(speaking, reason = "sdk_ai_speaking") {
    this.arbiter.setAiSpeaking(!!speaking, reason);
  }

  setUserSpeaking(speaking, reason = "user_speaking", opts = {}) {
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
      keepSubtitle,
      redactSpeech,
      source: sourceTag,
      watchdogMs: Number(opts.watchdogMs || cmd.watchdogMs) || 0,
      deferredPayload: { cmd: { ...cmd, text }, opts },
    });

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
      keepSubtitle,
      redactSpeech,
      source: sourceTag,
      watchdogMs: Number(opts.watchdogMs || cmd.watchdogMs) || 0,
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
    this.state.source = sourceTag;
    this.state.demoCalls += 1;
    if (essentialPrompt) this.state.essentialCalls += 1;
    // 盲听模式严禁把含目标字的播报正文写入父窗口底部字幕（严守 #702 双层零泄题红线）
    if (!keepSubtitle && this.textEl) {
      this.state.text = text;
      this.textEl.textContent = text;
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
    this._fallbackTts(text, this.token, { statusLabel: label, sourceTag, lang: ttsLang, arbiterToken });
    return true;
  }

  _handleTtsUnavailable(token, arbiterToken, { code = "tts_unavailable", status = null, detail = "", fromError = "" } = {}) {
    if (token !== this.token) return;
    const cleanCode = String(code || "tts_unavailable").slice(0, 64);
    this.state.ttsBackend = "none";
    this.state.ttsUnavailableCount += 1;
    this.state.ttsError = cleanCode;
    this.state.lastTtsEvent = `unavailable:${cleanCode}`;
    this.state.mode = "tts-unavailable";
    console.warn("[kids-island][voice-diag] tts_unavailable", {
      fromError: String(fromError || ""),
      code: cleanCode,
      status,
      source: this.state.source,
    });
    this._finish(token, arbiterToken, "tts_unavailable");
    this.setStatus("朗读暂不可用（可看字幕）", true, "tts-unavailable");
    try {
      this.onAudioDiag({
        kind: "tts_unavailable",
        code: cleanCode,
        status,
        detail: String(detail || "当前环境暂不支持语音朗读，可先看字幕提示").slice(0, 160),
        fromError: String(fromError || ""),
        source: this.state.source,
      });
    } catch (e) { /* ignore */ }
  }

  async _playPlatformTts(text, token, { statusLabel = null, sourceTag = null, lang = "zh-CN", arbiterToken = 0, fromError = "" } = {}) {
    if (token !== this.token) return;
    const fetchImpl = this.fetchFn || (typeof window !== "undefined" && typeof window.fetch === "function" ? window.fetch.bind(window) : null);
    if (!this.ttsEndpoint || !fetchImpl) {
      this._handleTtsUnavailable(token, arbiterToken, {
        code: "tts_endpoint_unavailable",
        detail: "当前环境暂不支持语音朗读，请看字幕提示",
        fromError,
      });
      return;
    }

    const isEn = /^en/i.test(lang || "");
    this.state.mode = "platform-tts";
    this.state.source = sourceTag || this.state.source || "tts";
    this.state.lastTtsEvent = "platform_tts_request";
    this.setStatus("正在准备语音…", false, "local-loading");

    this._abortPendingTts();
    let signal;
    if (typeof AbortController === "function") {
      this._ttsAbort = new AbortController();
      signal = this._ttsAbort.signal;
    }

    try {
      const res = await fetchImpl(this.ttsEndpoint, {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: String(text || "").slice(0, 240),
          lang: lang || "zh-CN",
          format: "wav",
        }),
        signal,
      });
      if (token !== this.token) return;
      if (!res || !res.ok) {
        let code = `http_${(res && res.status) || 0}`;
        let detail = "平台语音朗读暂不可用，请看字幕提示";
        try {
          const errJson = await res.json();
          if (errJson && typeof errJson.code === "string" && errJson.code) code = errJson.code;
          if (errJson && typeof errJson.detail === "string" && errJson.detail) detail = errJson.detail;
        } catch (e) { /* ignore */ }
        this.state.platformTtsErrors += 1;
        this._handleTtsUnavailable(token, arbiterToken, {
          code,
          status: res ? res.status : null,
          detail,
          fromError,
        });
        return;
      }

      const blob = await res.blob();
      if (token !== this.token) return;
      if (!blob || !blob.size) {
        this.state.platformTtsErrors += 1;
        this._handleTtsUnavailable(token, arbiterToken, {
          code: "tts_empty_audio",
          status: res.status,
          detail: "语音合成返回空音频，请看字幕提示",
          fromError,
        });
        return;
      }

      this._revokeObjectUrl();
      const objUrl = URL.createObjectURL(blob);
      this._activeObjectUrl = objUrl;

      const audio = new Audio();
      audio.preload = "auto";
      audio.src = objUrl;
      audio.volume = 0.9;
      this.audioEl = audio;
      const estimate = Math.max(4000, Math.min(15000, text.length * 320 + 3000));
      this.ttsTimer = setTimeout(() => this._finish(token, arbiterToken, "platform_tts_timer_fallback"), estimate);

      audio.onplaying = () => {
        if (token !== this.token) return;
        this.state.audioPlays += 1;
        this.state.platformTtsPlays += 1;
        this.state.mode = "audio";
        this.state.ttsBackend = "platform_tts";
        this.state.ttsError = "";
        this.state.lastTtsEvent = "platform_tts_playing";
        this.setStatus(statusLabel || (isEn ? "英语标准发音朗读" : "正在播报题目"), false, "local-speaking");
        this.setSpeaking(true);
        console.info("[kids-island][voice-diag] platform_tts_playing", {
          fromError: String(fromError || ""),
          source: this.state.source,
          bytes: blob.size,
        });
      };
      audio.onended = () => {
        if (token !== this.token) return;
        this.state.lastTtsEvent = "platform_tts_ended";
        this._finish(token, arbiterToken, "platform_tts_ended");
      };
      audio.onerror = () => {
        if (token !== this.token) return;
        this.state.platformTtsErrors += 1;
        this._handleTtsUnavailable(token, arbiterToken, {
          code: "platform_tts_audio_error",
          detail: "语音播放失败，请点击屏幕后重试",
          fromError,
        });
      };

      const p = audio.play();
      if (p && typeof p.catch === "function") {
        p.catch((err) => {
          if (token !== this.token) return;
          this.state.platformTtsErrors += 1;
          this._handleTtsUnavailable(token, arbiterToken, {
            code: (err && err.name) ? `play_${err.name}` : "platform_tts_play_rejected",
            detail: "浏览器暂停了自动播放，点一下屏幕或小喇叭即可恢复声音",
            fromError,
          });
        });
      }
    } catch (err) {
      if (token !== this.token) return;
      if (err && err.name === "AbortError") return;
      this.state.platformTtsErrors += 1;
      this._handleTtsUnavailable(token, arbiterToken, {
        code: (err && err.name) ? `fetch_${err.name}` : "platform_tts_fetch_error",
        detail: "平台语音合成请求失败，请看字幕提示",
        fromError,
      });
    }
  }

  _fallbackTts(text, token, { statusLabel = null, sourceTag = null, lang = "zh-CN", arbiterToken = 0 } = {}) {
    this.state.mode = "tts";
    this.state.source = sourceTag || (statusLabel ? "user_demo" : "tts");
    this.state.ttsCalls += 1;
    const isEn = /^en/i.test(lang || "");
    const webTtsOk = hasWebSpeechSynthesis();
    this.state.ttsSupported = webTtsOk;

    if (!webTtsOk) {
      this.state.lastTtsEvent = "unsupported";
      console.warn("[kids-island][voice-diag] tts_unsupported", { source: this.state.source });
      this._playPlatformTts(text, token, {
        statusLabel,
        sourceTag,
        lang,
        arbiterToken,
        fromError: "web_tts_unsupported",
      });
      return;
    }

    const synth = window.speechSynthesis;
    let voices = [];
    try {
      voices = synth.getVoices() || [];
      this.state.ttsVoicesCount = voices.length;
    } catch (e) {
      voices = [];
      this.state.ttsVoicesCount = 0;
    }

    // Android WebView 偶发暴露空壳 speechSynthesis（0 语音包），优先走同源平台 TTS 避免静默假播报
    if (isAndroidWebViewEnv() && voices.length === 0) {
      this.state.lastTtsEvent = "webview_zero_voices";
      console.warn("[kids-island][voice-diag] webview_zero_voices_use_platform_tts", { source: this.state.source });
      this._playPlatformTts(text, token, {
        statusLabel,
        sourceTag,
        lang,
        arbiterToken,
        fromError: "webview_zero_voices",
      });
      return;
    }

    this.state.ttsBackend = "speech_synthesis";
    this.state.ttsError = "";
    this.setStatus(statusLabel || (isEn ? "英语标准发音朗读" : "正在播报题目"), false, "local-speaking");
    this.setSpeaking(true);
    const finish = (reason = "tts_ended") => this._finish(token, arbiterToken, reason);
    const estimate = Math.max(1800, Math.min(9000, text.length * 220 + 1200));
    this.ttsTimer = setTimeout(() => finish("tts_timer_fallback"), estimate);
    try {
      if (synth.paused && typeof synth.resume === "function") synth.resume();
      if (synth.speaking || synth.pending) synth.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang || "zh-CN";
      u.rate = isEn ? 0.86 : 0.92;
      u.pitch = isEn ? 1.08 : 1.12;
      try {
        const picked = isEn
          ? (voices.find((v) => /^en[-_]?US/i.test(v.lang)) || voices.find((v) => /^en/i.test(v.lang) || /English/i.test(v.name || "")))
          : voices.find((v) => /^zh/i.test(v.lang) || /Chinese|中文|普通话/i.test(v.name || ""));
        if (picked) u.voice = picked;
      } catch (e) { /* ignore */ }
      u.onstart = () => { this.state.lastTtsEvent = "onstart"; };
      u.onend = () => { this.state.lastTtsEvent = "onend"; finish("tts_onend"); };
      u.onerror = (ev) => {
        if (token !== this.token) return;
        const errCode = String((ev && ev.error) || "unknown");
        this.state.lastTtsEvent = `onerror:${errCode}`;
        console.warn("[kids-island][voice-diag] tts_fallback_error", {
          error: errCode,
          voicesCount: this.state.ttsVoicesCount,
        });
        if (errCode === "canceled" || errCode === "interrupted") {
          finish("tts_onerror");
          return;
        }
        if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
        this._activeUtterance = null;
        this.setSpeaking(false);
        this._playPlatformTts(text, token, {
          statusLabel,
          sourceTag,
          lang,
          arbiterToken,
          fromError: `web_tts_${errCode}`,
        });
      };
      this._activeUtterance = u;
      this.state.lastTtsEvent = "queued";
      synth.speak(u);
    } catch (e) {
      if (token !== this.token) return;
      const errName = (e && e.name) || "Error";
      this.state.lastTtsEvent = "exception";
      console.warn("[kids-island][voice-diag] tts_exception", { name: errName });
      if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
      this._activeUtterance = null;
      this.setSpeaking(false);
      this._playPlatformTts(text, token, {
        statusLabel,
        sourceTag,
        lang,
        arbiterToken,
        fromError: `web_tts_${errName}`,
      });
    }
  }

  _finish(token, arbiterToken = 0, reason = "ended") {
    if (token !== this.token) return;
    if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
    this._abortPendingTts();
    this._activeUtterance = null;
    if (this.audioEl) {
      try {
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

  /**
   * 同步语音通话活跃态（不再一刀切封杀进关非 AI 播报，交由 AudioArbiter 按“用户 > AI > 本地”实时仲裁）。
   */
  setVoiceCallActive(active, reason = "") {
    const next = !!active;
    if (next === this.state.voiceCallActive) return;
    this.state.voiceCallActive = next;
    if (this.railEl) this.railEl.dataset.voiceCallActive = next ? "true" : "false";
    this.arbiter.setVoiceCallActive(next, reason);
    console.info("[kids-island][audio-arbiter] voiceCallActive", {
      voiceCallActive: next,
      reason: String(reason || ""),
    });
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
    return this.speakUserDemo(this.state.last, { userInitiated: true, onStart, onEnd });
  }

  getLocalSpeech() {
    return this.arbiter.getLocalSpeech();
  }

  getState() {
    const arb = this.arbiter.getState();
    return {
      text: this.state.text,
      mood: this.state.mood,
      speaking: this.speaking,
      mode: this.state.mode,
      videoPlaying: this.state.videoPlaying,
      voiceCallActive: this.state.voiceCallActive,
      // 兼容既有监控/回归脚本（#745/#812）检测当前是否处于语音通话协调态
      voiceCallMuted: this.state.voiceCallActive,
      assistantSpeaking: arb.aiSpeaking,
      userSpeaking: arb.userSpeaking,
      activeChannel: arb.activeChannel,
      activeSpeakerCount: arb.activeSpeakerCount,
      hasDeferredPrompt: arb.hasDeferredPrompt,
      localSpeech: arb.localSpeech,
      suppressedCalls: this.state.suppressedCalls,
      demoCalls: this.state.demoCalls,
      essentialCalls: this.state.essentialCalls,
      deferredCalls: this.state.deferredCalls,
      ttsCalls: this.state.ttsCalls,
      audioPlays: this.state.audioPlays,
      platformTtsPlays: this.state.platformTtsPlays,
      platformTtsErrors: this.state.platformTtsErrors,
      ttsUnavailableCount: this.state.ttsUnavailableCount,
      ttsBackend: this.state.ttsBackend,
      ttsError: this.state.ttsError,
      source: this.state.source,
      ttsSupported: this.state.ttsSupported,
      ttsVoicesCount: this.state.ttsVoicesCount,
      lastTtsEvent: this.state.lastTtsEvent,
    };
  }
}
