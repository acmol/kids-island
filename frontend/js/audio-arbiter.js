export const BLIND_SAFE_SPEECH_LABEL = "（盲听题目播报中）";

const SENSITIVE_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/gi;

export function sanitizeLocalSpeechText(raw, maxLen = 120) {
  if (raw == null) return "";
  return String(raw)
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(SENSITIVE_RE, "[已脱敏]")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLen);
}

export class AudioArbiter {
  constructor({ defaultWatchdogMs = 24000, ...opts } = {}) {
    const f = () => {};
    Object.assign(this, {
      onStopLocalPlayback: opts.onStopLocalPlayback || f,
      onExecuteDeferred: opts.onExecuteDeferred || f,
      onLocalSpeechChange: opts.onLocalSpeechChange || f,
      onMixDuckChange: opts.onMixDuckChange || f,
      onStateChange: opts.onStateChange || f,
      isExternalBusy: typeof opts.isExternalBusy === "function" ? opts.isExternalBusy : null,
      nowFn: typeof opts.nowFn === "function" ? opts.nowFn : () => Date.now(),
      defaultWatchdogMs: Math.max(120, Number(defaultWatchdogMs) || 24000),
      minWatchdogMs: Math.max(80, Number(opts.minWatchdogMs) || 2200),
      deferredTtlMs: Math.max(500, Number(opts.deferredTtlMs) || 8000),
      deferredDelayMs: Math.max(0, Number(opts.deferredDelayMs) || 240),
      userPulseTtlMs: Math.max(200, Number(opts.userPulseTtlMs) || 3500),
      voiceCallActive: false, videoPlaying: false, aiSpeaking: false, userSpeaking: false,
      _token: 0, _localActive: false, _localToken: 0, _watchdogTimer: null, _deferredPrompt: null, _deferredTimer: null, _userPulseTimer: null,
      localSpeech: { speaking: false, text: "", ts: null, currentText: "", lastSpokenText: "", endedAt: null, source: "none" },
      metrics: { allowedCount: 0, yieldedToAiCount: 0, yieldedToUserCount: 0, yieldedToVideoCount: 0, deferredCount: 0, deferredClearedCount: 0, interruptCount: 0, watchdogRescues: 0, lastInterruptReason: "", maxConcurrentSpeakers: 0, overlapViolations: 0 },
    });
  }

  _activeSpeakersList() {
    const list = [];
    if (this.userSpeaking) list.push("user");
    if (this.aiSpeaking) list.push("ai");
    if (this._localActive) list.push("local");
    return list;
  }

  getActiveChannel() {
    if (this.userSpeaking) return "user";
    if (this.aiSpeaking) return "ai";
    if (this._localActive) return "local";
    return "none";
  }

  _auditConcurrency() {
    const count = this._activeSpeakersList().length;
    if (count > this.metrics.maxConcurrentSpeakers) {
      this.metrics.maxConcurrentSpeakers = count;
    }
    if (count > 1) {
      this.metrics.overlapViolations += 1;
    }
    return count;
  }

  _emitMixDuck() {
    try {
      this.onMixDuckChange({
        video: this.videoPlaying,
        voiceCall: this.voiceCallActive,
        aiSpeaking: this.aiSpeaking,
        userSpeaking: this.userSpeaking,
        narration: this._localActive,
      });
    } catch (e) { /* ignore */ }
  }

  _emitState(reason = "") {
    this._auditConcurrency();
    this._emitMixDuck();
    try {
      this.onStateChange(this.getState(), reason);
    } catch (e) { /* ignore */ }
  }

  _clearWatchdog() {
    if (this._watchdogTimer) {
      clearTimeout(this._watchdogTimer);
      this._watchdogTimer = null;
    }
  }

  _clearDeferred(reason = "") {
    const had = !!this._deferredPrompt;
    this._deferredPrompt = null;
    if (this._deferredTimer) {
      clearTimeout(this._deferredTimer);
      this._deferredTimer = null;
    }
    if (had) {
      this.metrics.deferredClearedCount += 1;
      console.info("[kids-island][audio-arbiter] cleared deferred queue", { reason });
    }
    return had;
  }

  _clearUserPulseTimer() {
    if (this._userPulseTimer) {
      clearTimeout(this._userPulseTimer);
      this._userPulseTimer = null;
    }
  }

  setVoiceCallActive(active, reason = "voice_state") {
    const next = !!active;
    if (this.voiceCallActive === next) return this.getState();
    this.voiceCallActive = next;
    if (!next) {
      this.aiSpeaking = false;
      this.userSpeaking = false;
      this._clearUserPulseTimer();
      this._clearDeferred("voice_call_off");
    }
    this._emitState(reason);
    return this.getState();
  }

  setVideoPlaying(playing, reason = "video_state") {
    const next = !!playing;
    if (this.videoPlaying === next) return this.getState();
    this.videoPlaying = next;
    if (next) {
      this._clearDeferred("video_playing");
      if (this._localActive) {
        this.stopLocalSpeech("video_playing");
      }
    }
    this._emitState(reason);
    return this.getState();
  }

  _syncExternalBusy() {
    if (!this.isExternalBusy || !this.voiceCallActive) return null;
    try {
      const ext = this.isExternalBusy();
      if (!ext || typeof ext !== "object") return null;
      if (ext.userSpeaking && !this.userSpeaking) {
        this.setUserSpeaking(true, ext.reason || "external_probe_user");
      }
      if (ext.aiSpeaking && !this.aiSpeaking) {
        this.setAiSpeaking(true, ext.reason || "external_probe_ai");
      }
      return ext;
    } catch (e) {
      return null;
    }
  }

  setAiSpeaking(speaking, reason = "sdk_ai_speaking") {
    const next = !!speaking;
    const entering = next && !this.aiSpeaking;
    if (next) {
      if (this._localActive) {
        this.stopLocalSpeech(reason || "ai_speaking", { isInterrupt: true });
      }
      if (entering) {
        this._clearDeferred("ai_speaking_preempt");
      }
    }
    if (this.aiSpeaking === next) {
      this._auditConcurrency();
      return this.getState();
    }
    this.aiSpeaking = next;
    if (!next && !this.userSpeaking && !this.videoPlaying && this._deferredPrompt) {
      this._scheduleDeferredFlush();
    }
    this._emitState(next ? "ai_speaking_start" : "ai_speaking_end");
    return this.getState();
  }

  setUserSpeaking(speaking, reason = "user_speaking", { autoResetMs = 0 } = {}) {
    const next = !!speaking;
    this._clearUserPulseTimer();
    if (next) {
      if (this._localActive) {
        this.stopLocalSpeech(reason || "user_speaking", { isInterrupt: true });
      }
      this._clearDeferred("user_speaking_interrupt");
      const ttl = Number(autoResetMs) > 0 ? Number(autoResetMs) : 0;
      if (ttl > 0) {
        this._userPulseTimer = setTimeout(() => {
          this._userPulseTimer = null;
          if (this.userSpeaking) {
            this.userSpeaking = false;
            this._emitState("user_pulse_timeout");
          }
        }, ttl);
      }
    }
    if (this.userSpeaking === next) {
      this._auditConcurrency();
      return this.getState();
    }
    this.userSpeaking = next;
    this._emitState(next ? "user_speaking_start" : "user_speaking_end");
    return this.getState();
  }

  interruptLocalSpeech(reason = "external_interrupt", { pulseUserMs = 0 } = {}) {
    const wasSpeaking = this._localActive;
    const hadDeferred = this._clearDeferred(reason);
    if (wasSpeaking) {
      this.stopLocalSpeech(reason, { isInterrupt: true });
    } else if (hadDeferred) {
      this.metrics.interruptCount += 1;
      this.metrics.lastInterruptReason = String(reason || "external_interrupt");
    }
    if (Number(pulseUserMs) > 0) {
      this.setUserSpeaking(true, reason, { autoResetMs: Math.min(this.userPulseTtlMs, Number(pulseUserMs)) });
    } else {
      this._emitState(reason);
    }
    return { interrupted: wasSpeaking || hadDeferred, wasSpeaking, hadDeferred, reason: String(reason || "") };
  }

  _scheduleDeferredFlush() {
    if (!this._deferredPrompt) return;
    if (this._deferredTimer) {
      clearTimeout(this._deferredTimer);
      this._deferredTimer = null;
    }
    const queued = this._deferredPrompt;
    this._deferredPrompt = null;
    if ((this.nowFn() - queued.createdAt) > this.deferredTtlMs) {
      return;
    }
    this._deferredTimer = setTimeout(() => {
      this._deferredTimer = null;
      this._syncExternalBusy();
      if (this.aiSpeaking || this.userSpeaking || this.videoPlaying) {
        if (this.aiSpeaking && !this.userSpeaking && !this.videoPlaying) {
          this._deferredPrompt = queued;
        }
        return;
      }
      try {
        this.onExecuteDeferred(queued.payload);
      } catch (e) { /* ignore */ }
    }, this.deferredDelayMs);
  }

  requestLocalSpeech(req = {}) {
    const text = sanitizeLocalSpeechText(req.text || "", 160);
    const keepSubtitle = !!req.keepSubtitle;
    const redactSpeech = req.redactSpeech !== undefined ? !!req.redactSpeech : keepSubtitle;
    const essentialPrompt = !!req.essentialPrompt;
    const userInitiated = !!req.userInitiated;
    const source = String(req.source || (userInitiated ? "user_demo" : (essentialPrompt ? "essential_prompt" : "narration")));
    const safeVisibleText = redactSpeech ? BLIND_SAFE_SPEECH_LABEL : text;

    if (!text) {
      return { allowed: false, deferred: false, token: 0, reason: "empty_text", localSpeech: this.getLocalSpeech() };
    }
    this._syncExternalBusy();
    if (this.videoPlaying) {
      this.metrics.yieldedToVideoCount += 1;
      return { allowed: false, deferred: false, token: 0, reason: "video_playing", localSpeech: this.getLocalSpeech() };
    }
    if (this.userSpeaking) {
      this.metrics.yieldedToUserCount += 1;
      this._clearDeferred("user_speaking_block");
      return { allowed: false, deferred: false, token: 0, reason: "user_speaking", localSpeech: this.getLocalSpeech() };
    }
    if (this.aiSpeaking) {
      this.metrics.yieldedToAiCount += 1;
      if ((essentialPrompt && !userInitiated) || !!req.deferWhenAiSpeaking) {
        this._clearDeferred("replace_deferred");
        this._deferredPrompt = {
          payload: req.deferredPayload || { ...req, text },
          createdAt: this.nowFn(),
        };
        this.metrics.deferredCount += 1;
        console.info("[kids-island][audio-arbiter] deferred local speech while AI speaking", {
          textLen: text.length,
          source,
          userInitiated,
          deferredCount: this.metrics.deferredCount,
        });
        this._emitState("deferred_ai_speaking");
        return { allowed: false, deferred: true, token: 0, reason: "ai_speaking_deferred", localSpeech: this.getLocalSpeech() };
      }
      console.info("[kids-island][audio-arbiter] yielded local speech while AI speaking", {
        textLen: text.length,
        source,
        userInitiated,
      });
      this._emitState("yielded_ai_speaking");
      return { allowed: false, deferred: false, token: 0, reason: "ai_speaking", localSpeech: this.getLocalSpeech() };
    }

    this._clearDeferred("superseded_by_new_local_speech");
    if (this._localActive) {
      this.stopLocalSpeech("superseded", { isInterrupt: false, silentState: true });
    }

    this._token += 1;
    const token = this._token;
    this._localToken = token;
    this._localActive = true;
    this.metrics.allowedCount += 1;

    const startedAt = this.nowFn();
    this.localSpeech = {
      speaking: true,
      text: safeVisibleText,
      ts: startedAt,
      currentText: safeVisibleText,
      lastSpokenText: this.localSpeech.lastSpokenText || "",
      endedAt: null,
      source,
    };

    const rawWatchdog = Number(req.watchdogMs) > 0
      ? Number(req.watchdogMs)
      : Math.max(this.minWatchdogMs, Math.min(this.defaultWatchdogMs, text.length * 280 + 3200));

    this._armWatchdog(token, source, rawWatchdog);

    const snapshot = this.getLocalSpeech();
    try {
      this.onLocalSpeechChange("start", snapshot, { reason: "local_start", token, source });
    } catch (e) { /* ignore */ }
    this._emitState("local_speech_start");
    return {
      allowed: true,
      deferred: false,
      token,
      reason: "ok",
      watchdogMs: rawWatchdog,
      localSpeech: snapshot,
    };
  }

  _armWatchdog(token, source, ms) {
    this._clearWatchdog();
    this._watchdogTimer = setTimeout(() => {
      if (this._localActive && this._localToken === token) {
        this.metrics.watchdogRescues += 1;
        console.warn("[kids-island][audio-arbiter] watchdog rescued stuck local speech", {
          token,
          source,
          watchdogMs: ms,
          watchdogRescues: this.metrics.watchdogRescues,
        });
        this._finalizeLocalSpeech(token, "watchdog_timeout", { callStopHook: true, isInterrupt: false });
      }
    }, ms);
  }

  refreshWatchdog(token, ms) {
    if (!this._localActive || (token != null && token !== this._localToken)) return false;
    const d = Math.max(this.minWatchdogMs, Math.min(60000, Number(ms) || this.defaultWatchdogMs));
    this._armWatchdog(this._localToken, this.localSpeech.source || "local", d);
    return true;
  }

  finishLocalSpeech(token, reason = "ended") {
    if (!this._localActive) return false;
    if (token != null && token !== this._localToken) return false;
    return this._finalizeLocalSpeech(this._localToken, reason, { callStopHook: false, isInterrupt: false });
  }

  stopLocalSpeech(reason = "stopped", { isInterrupt = false, silentState = false } = {}) {
    if (!this._localActive) {
      try { this.onStopLocalPlayback(reason); } catch (e) { /* ignore */ }
      return false;
    }
    return this._finalizeLocalSpeech(this._localToken, reason, {
      callStopHook: true,
      isInterrupt,
      silentState,
    });
  }

  _finalizeLocalSpeech(token, reason, { callStopHook = false, isInterrupt = false, silentState = false } = {}) {
    if (token !== this._localToken) return false;
    this._clearWatchdog();
    const prevText = this.localSpeech.currentText || this.localSpeech.lastSpokenText || "";
    const prevSource = this.localSpeech.source || "none";
    this._localActive = false;
    this._localToken = 0;

    if (isInterrupt) {
      this.metrics.interruptCount += 1;
      this.metrics.lastInterruptReason = String(reason || "interrupted");
      console.info("[kids-island][audio-arbiter] interrupted local speech", {
        reason: this.metrics.lastInterruptReason,
        source: prevSource,
        textLen: prevText.length,
        interruptCount: this.metrics.interruptCount,
      });
    }

    const endedAt = this.nowFn();
    this.localSpeech = {
      speaking: false,
      text: "",
      ts: endedAt,
      currentText: "",
      lastSpokenText: prevText,
      endedAt,
      source: prevSource,
    };

    if (callStopHook) {
      try { this.onStopLocalPlayback(reason); } catch (e) { /* ignore */ }
    }

    const snapshot = this.getLocalSpeech();
    try {
      this.onLocalSpeechChange("end", snapshot, { reason, token, interrupted: !!isInterrupt });
    } catch (e) { /* ignore */ }

    if (!silentState) {
      this._emitState(isInterrupt ? `local_interrupted:${reason}` : `local_ended:${reason}`);
    }
    return true;
  }

  getLocalSpeech() {
    const speaking = !!this.localSpeech.speaking;
    const currentText = this.localSpeech.currentText || "";
    const endedAt = this.localSpeech.endedAt;
    const ts = this.localSpeech.ts != null ? this.localSpeech.ts : endedAt;
    return {
      speaking,
      text: speaking ? (this.localSpeech.text || currentText) : "",
      ts,
      currentText,
      lastSpokenText: this.localSpeech.lastSpokenText || "",
      endedAt,
      source: this.localSpeech.source || "none",
    };
  }

  getState() {
    const activeSpeakers = this._activeSpeakersList();
    return {
      activeChannel: this.getActiveChannel(),
      activeSpeakers,
      activeSpeakerCount: activeSpeakers.length,
      voiceCallActive: this.voiceCallActive,
      videoPlaying: this.videoPlaying,
      aiSpeaking: this.aiSpeaking,
      userSpeaking: this.userSpeaking,
      localSpeaking: this._localActive,
      hasDeferredPrompt: !!this._deferredPrompt,
      localSpeech: this.getLocalSpeech(),
      metrics: { ...this.metrics },
    };
  }

  destroy() {
    this._clearWatchdog();
    this._clearDeferred("destroy");
    this._clearUserPulseTimer();
    if (this._localActive) {
      this._finalizeLocalSpeech(this._localToken, "destroy", { callStopHook: true, silentState: true });
    }
  }
}
