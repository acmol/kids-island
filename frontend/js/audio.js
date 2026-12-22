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

export class Sfx {
  constructor() {
    this.ctx = null;
    this.plays = 0;
    this.log = [];
    this.enabled = true;
    this.duckReasons = { video: false, voiceCall: false, narration: false };
    this.mixGain = 1.0;
  }

  setMixDuck(patch = {}) {
    if (patch && typeof patch === "object") {
      if ("video" in patch) this.duckReasons.video = !!patch.video;
      if ("voiceCall" in patch) this.duckReasons.voiceCall = !!patch.voiceCall;
      if ("narration" in patch) this.duckReasons.narration = !!patch.narration;
    }
    if (this.duckReasons.video) this.mixGain = 0.32;
    else if (this.duckReasons.voiceCall) this.mixGain = 0.42;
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

export class SubtitleTrack {
  constructor({ textEl, railEl, moodEl, statusEl, voiceBtn, onSpeakingChange }) {
    this.textEl = textEl;
    this.railEl = railEl;
    this.moodEl = moodEl;
    this.statusEl = statusEl;
    this.voiceBtn = voiceBtn;
    this.onSpeakingChange = onSpeakingChange || (() => {});
    this.token = 0;
    this.audioEl = null;
    this.ttsTimer = null;
    this.speaking = false;
    this._activeUtterance = null;
    this._onFinishOnce = null;
    this._assistantSpeaking = false;
    this._deferredPrompt = null;
    this._deferredTimer = null;
    this.state = {
      text: "",
      mood: "happy",
      mode: "idle",
      videoPlaying: false,
      userMuted: false,
      voiceCallMuted: false,
      suppressedCalls: 0,
      demoCalls: 0,
      essentialCalls: 0,
      deferredCalls: 0,
      pending: null,
      last: null,
      ttsCalls: 0,
      audioPlays: 0,
      source: "none",
    };
    this._syncVoiceButton();
  }

  _syncVoiceButton() {
    if (!this.voiceBtn) return;
    const effectiveMuted = !!(this.state.voiceCallMuted || this.state.userMuted);
    this.voiceBtn.setAttribute("aria-pressed", String(!effectiveMuted));
    this.voiceBtn.dataset.voiceCallMuted = this.state.voiceCallMuted ? "true" : "false";
    if (this.state.voiceCallMuted) {
      this.voiceBtn.title = "语音通话中 · 教学读题自动防回声协调（挂断通话后恢复常规播报）";
    } else if (this.state.userMuted) {
      this.voiceBtn.title = "站点常规语音已关闭（点一下开启）";
    } else {
      this.voiceBtn.title = "站点常规语音已开启（点一下关闭）";
    }
  }

  _idleStatus() {
    if (this.state.voiceCallMuted) return ["语音通话中 · 防回声协调（常规旁白已静音）", true, true];
    if (this.state.videoPlaying) return ["视频声音播放中 · 旁白静音", true, false];
    if (this.state.userMuted) return ["语音已关闭", true, false];
    return ["准备就绪", false, false];
  }

  _applyIdleStatus() {
    const [txt, muted, callMuted] = this._idleStatus();
    this.setStatus(txt, muted, callMuted);
  }

  setMood(mood) {
    const m = mood && MOOD_LABEL[mood] ? mood : "happy";
    this.state.mood = m;
    this.moodEl.textContent = MOOD_LABEL[m];
    this.moodEl.dataset.mood = m;
    this.railEl.dataset.mood = m;
  }

  setStatus(text, muted = false, voiceCallMuted = false) {
    this.statusEl.textContent = text;
    this.statusEl.classList.toggle("muted", !!muted);
    this.statusEl.classList.toggle("voice-call-muted", !!voiceCallMuted);
  }

  setSpeaking(on) {
    if (this.speaking === on) return;
    this.speaking = on;
    this.railEl.classList.toggle("speaking", on);
    if (!on) {
      this.state.mode = this.state.voiceCallMuted
        ? "voice-call-muted"
        : (this.state.videoPlaying ? "video-muted" : (this.state.userMuted ? "text" : "idle"));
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

  _teardownAudio() {
    if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
    this._activeUtterance = null;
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
    try {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    } catch (e) { /* ignore */ }
    this._flushFinishCallback();
  }

  stopSpeech(statusText) {
    this.token += 1;
    this._teardownAudio();
    this.setSpeaking(false);
    if (statusText) this.setStatus(statusText);
  }

  speak(cmd, { local = false, silent = false } = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return;
    const isIdleNag = !!(cmd && (cmd.category === "idle_nag" || cmd.silent === true || text.includes("是不是在认真思考呀")));
    const audioUrl = safeAudioUrl(cmd.audio_url);
    const mood = cmd.mood || "happy";
    this.state.text = text;
    this.state.last = { text, audio_url: audioUrl, mood };
    this.state.source = local ? "local" : "command";
    this.textEl.textContent = text;
    this.setMood(mood);

    this.token += 1;
    this._teardownAudio();
    this.setSpeaking(false);
    this.state.mode = "text";

    if (isIdleNag) {
      if (!silent) this.state.suppressedCalls += 1;
      this.state.pending = null;
      this.setSpeaking(false);
      this._applyIdleStatus();
      return;
    }

    if (this.state.voiceCallMuted) {
      if (!silent) this.state.suppressedCalls += 1;
      this.state.pending = null;
      this.state.mode = "voice-call-muted";
      this.setSpeaking(false);
      this.setStatus("语音通话中 · 防回声协调（常规旁白已静音）", true, true);
      return;
    }
    if (this.state.videoPlaying) {
      this.state.pending = { text, audio_url: audioUrl, mood };
      this.state.mode = "video-muted";
      this.setSpeaking(false);
      this.setStatus("视频声音优先 · 旁白静音", true);
      return;
    }
    if (this.state.userMuted) {
      this.setStatus("语音已关闭", true);
      return;
    }
    if (silent) {
      this._applyIdleStatus();
      return;
    }
    this._playNarration({ text, audio_url: audioUrl, mood }, this.token);
  }

  _playNarration(payload, token) {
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
          this.setStatus("正在播放课程语音");
          this.setSpeaking(true);
        };
        audio.onended = () => {
          if (token !== this.token) return;
          this._finish(token);
        };
        audio.onerror = () => {
          if (token !== this.token) return;
          this.audioEl = null;
          this._fallbackTts(text, token);
        };
        const p = audio.play();
        if (p && typeof p.catch === "function") {
          p.catch(() => {
            if (token !== this.token) return;
            // 浏览器拦截自动播放或文件不可播：降级为浏览器中文朗读
            this.audioEl = null;
            this._fallbackTts(text, token);
          });
        }
        return;
      } catch (e) {
        // fall through to TTS
      }
    }
    this._fallbackTts(text, token);
  }

  _clearDeferredPrompt() {
    this._deferredPrompt = null;
    if (this._deferredTimer) {
      clearTimeout(this._deferredTimer);
      this._deferredTimer = null;
    }
  }

  setAssistantSpeaking(speaking) {
    const next = !!speaking;
    if (this._assistantSpeaking === next) return;
    this._assistantSpeaking = next;
    if (!next && this._deferredPrompt) {
      const queued = this._deferredPrompt;
      this._clearDeferredPrompt();
      if (Date.now() - queued.createdAt <= 8000) {
        this._deferredTimer = setTimeout(() => {
          this._deferredTimer = null;
          if (!this._assistantSpeaking) {
            this._executeCoordinatedDemo(queued.cmd, queued.opts);
          }
        }, 250);
      }
    }
  }

  speakUserDemo(cmd, opts = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const userInitiated = opts.userInitiated !== false;
    const essentialPrompt = !!opts.essentialPrompt;

    // 核心自动读题尊重用户手动全站静音与视频播放；用户显式点按「再播一遍 / 听读音 / 听波波示范」一律放行发声
    if (!userInitiated && essentialPrompt && (this.state.userMuted || this.state.videoPlaying)) {
      return false;
    }

    // 与 AI 语音通话防叠音：AI 正在说话时，非手势触发的核心教学读题进入单槽错峰队列，等 AI 说完再播
    if (!userInitiated && essentialPrompt && this.state.voiceCallMuted && this._assistantSpeaking) {
      this._clearDeferredPrompt();
      this._deferredPrompt = { cmd: { ...cmd, text }, opts, createdAt: Date.now() };
      this.state.deferredCalls += 1;
      console.info("[kids-island][voice-demo] deferred while assistant speaking", {
        textLen: text.length,
        deferredCalls: this.state.deferredCalls,
      });
      return true;
    }

    this._clearDeferredPrompt();
    return this._executeCoordinatedDemo({ ...cmd, text }, opts);
  }

  _executeCoordinatedDemo(cmd, { onStart, onEnd, keepSubtitle = false, essentialPrompt = false, userInitiated = true, lang = null } = {}) {
    const text = stripSayPrefix(typeof cmd.text === "string" ? cmd.text : "");
    if (!text) return false;
    const mood = cmd.mood || "happy";
    const ttsLang = (typeof (lang || cmd.lang) === "string" && (lang || cmd.lang).trim()) ? String(lang || cmd.lang).trim() : "zh-CN";
    const sourceTag = !userInitiated && essentialPrompt ? "essential_prompt" : "user_demo";
    this.token += 1;
    this._teardownAudio();
    this.setSpeaking(false);
    this.state.source = sourceTag;
    this.state.demoCalls += 1;
    if (essentialPrompt) this.state.essentialCalls += 1;
    // 盲听模式严禁把含目标字的播报正文写入父窗口底部字幕（严守 #702 双层零泄题红线）
    if (!keepSubtitle) {
      this.state.text = text;
      this.textEl.textContent = text;
    }
    this.setMood(mood);
    this._onFinishOnce = typeof onEnd === "function" ? onEnd : null;
    if (typeof onStart === "function") {
      try { onStart(); } catch (e) { /* ignore */ }
    }
    const label = this.state.voiceCallMuted
      ? (essentialPrompt && !userInitiated ? "教学播报中 · 麦克风暂避" : "波波示范发音 · 麦克风暂避")
      : (essentialPrompt && !userInitiated ? "正在播报课程题目" : "波波示范发音");
    this._fallbackTts(text, this.token, { statusLabel: label, sourceTag, lang: ttsLang });
    return true;
  }

  _fallbackTts(text, token, { statusLabel = null, sourceTag = null, lang = "zh-CN" } = {}) {
    this.state.mode = "tts";
    this.state.source = sourceTag || (statusLabel ? "user_demo" : "tts");
    this.state.ttsCalls += 1;
    const isEn = /^en/i.test(lang || "");
    this.setStatus(statusLabel || (isEn ? "英语标准发音朗读" : "浏览器中文朗读"));
    this.setSpeaking(true);
    const finish = () => this._finish(token);
    const estimate = Math.max(1800, Math.min(9000, text.length * 220 + 1200));
    this.ttsTimer = setTimeout(finish, estimate);
    try {
      if ("speechSynthesis" in window && typeof window.SpeechSynthesisUtterance === "function") {
        const synth = window.speechSynthesis;
        if (synth.paused && typeof synth.resume === "function") synth.resume();
        if (synth.speaking || synth.pending) synth.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = lang || "zh-CN";
        u.rate = isEn ? 0.86 : 0.92;
        u.pitch = isEn ? 1.08 : 1.12;
        try {
          const voices = synth.getVoices() || [];
          const picked = isEn
            ? (voices.find((v) => /^en[-_]?US/i.test(v.lang)) || voices.find((v) => /^en/i.test(v.lang) || /English/i.test(v.name || "")))
            : voices.find((v) => /^zh/i.test(v.lang) || /Chinese|中文|普通话/i.test(v.name || ""));
          if (picked) u.voice = picked;
        } catch (e) { /* ignore */ }
        u.onend = finish;
        u.onerror = finish;
        this._activeUtterance = u;
        synth.speak(u);
      }
    } catch (e) { /* 定时兜底会结束说话态 */ }
  }

  _finish(token) {
    if (token !== this.token) return;
    if (this.ttsTimer) { clearTimeout(this.ttsTimer); this.ttsTimer = null; }
    this._activeUtterance = null;
    if (this.audioEl) {
      try {
        this.audioEl.onended = null;
        this.audioEl.onerror = null;
      } catch (e) { /* ignore */ }
      this.audioEl = null;
    }
    this.setSpeaking(false);
    this.state.mode = this.state.voiceCallMuted ? "voice-call-muted" : (this.state.videoPlaying ? "video-muted" : (this.state.userMuted ? "text" : "idle"));
    this._applyIdleStatus();
    this._flushFinishCallback();
  }

  setVoiceCallMuted(active, reason = "") {
    const next = !!active;
    const isProtectedPlayback = this.state.source === "user_demo" || this.state.source === "essential_prompt";
    if (next === this.state.voiceCallMuted) {
      if (next && (this.speaking || this.audioEl) && !isProtectedPlayback) {
        this.token += 1;
        this._teardownAudio();
        this.setSpeaking(false);
      }
      return;
    }
    this.state.voiceCallMuted = next;
    if (this.railEl) this.railEl.dataset.voiceCallMuted = next ? "true" : "false";
    this._syncVoiceButton();
    console.info("[kids-island][voice-mute] subtitle", {
      voiceCallMuted: next,
      userMuted: this.state.userMuted,
      reason: String(reason || ""),
    });
    if (next) {
      if (!isProtectedPlayback) {
        this.token += 1;
        this._teardownAudio();
        this.setSpeaking(false);
      }
      this.state.pending = null;
      if (!this.speaking) {
        this.state.mode = "voice-call-muted";
        this.setStatus("语音通话中 · 防回声协调（常规旁白已静音）", true, true);
      }
    } else {
      this._clearDeferredPrompt();
      this.state.pending = null;
      this.state.mode = this.state.videoPlaying ? "video-muted" : (this.state.userMuted ? "text" : "idle");
      this._applyIdleStatus();
    }
  }

  setVideoPlaying(playing) {
    if (this.state.videoPlaying === playing) return;
    this.state.videoPlaying = playing;
    if (playing) {
      this.token += 1;
      this._teardownAudio();
      this.setSpeaking(false);
      this.state.pending = null;
      if (this.state.voiceCallMuted) {
        this.state.mode = "voice-call-muted";
        this.setStatus("语音通话中 · 已静音常规播报", true, true);
      } else {
        this.setStatus("视频声音播放中 · 旁白静音", true);
        this.state.mode = "video-muted";
      }
    } else {
      if (this.state.voiceCallMuted) {
        this.state.pending = null;
        this.state.mode = "voice-call-muted";
        this.setStatus("语音通话中 · 已静音常规播报", true, true);
        return;
      }
      if (this.state.userMuted) {
        this.state.pending = null;
        this.setStatus("语音已关闭", true);
        return;
      }
      if (this.state.pending) {
        const pending = this.state.pending;
        this.state.pending = null;
        this.token += 1;
        this._playNarration(pending, this.token);
      } else {
        this.state.mode = "idle";
        this.setStatus("准备就绪");
      }
    }
  }

  toggleVoice() {
    if (this.state.voiceCallMuted) {
      this._syncVoiceButton();
      this.setStatus("语音通话中 · 防回声协调（常规旁白已静音）", true, true);
      return { blockedByVoiceCall: true, userMuted: this.state.userMuted };
    }
    this.state.userMuted = !this.state.userMuted;
    this._syncVoiceButton();
    if (this.state.userMuted) {
      this.token += 1;
      this._teardownAudio();
      this.setSpeaking(false);
      this.state.mode = "text";
      this.setStatus("语音已关闭", true);
    } else if (this.state.last && !this.state.videoPlaying) {
      this.speak(this.state.last);
    } else if (this.state.videoPlaying) {
      this.setStatus("视频声音播放中 · 旁白静音", true);
    } else {
      this.setStatus("准备就绪");
    }
    return { blockedByVoiceCall: false, userMuted: this.state.userMuted };
  }

  replay({ onStart, onEnd } = {}) {
    if (!this.state.last || this.state.videoPlaying) return false;
    if (this.state.voiceCallMuted) {
      return this.speakUserDemo(this.state.last, { userInitiated: true, onStart, onEnd });
    }
    if (!this.state.userMuted) {
      this.speak(this.state.last);
      return true;
    }
    return false;
  }

  getState() {
    return {
      text: this.state.text,
      mood: this.state.mood,
      speaking: this.speaking,
      mode: this.state.mode,
      videoPlaying: this.state.videoPlaying,
      userMuted: this.state.userMuted,
      voiceCallMuted: this.state.voiceCallMuted,
      assistantSpeaking: this._assistantSpeaking,
      hasDeferredPrompt: !!this._deferredPrompt,
      suppressedCalls: this.state.suppressedCalls,
      demoCalls: this.state.demoCalls,
      essentialCalls: this.state.essentialCalls,
      deferredCalls: this.state.deferredCalls,
      ttsCalls: this.state.ttsCalls,
      audioPlays: this.state.audioPlays,
      source: this.state.source,
    };
  }
}
