/** 状态注入桥前端模块（Program -> AI，负责 <8KB 后端 Pull 快照与按需脱敏截图）。 */

import { stripSayPrefix } from "./audio.js";

const CLIENT_ID_KEY = "kids-island:client-id";
const MAX_RECENT_ACTIONS = 18;

function getOrCreateClientId() {
  try {
    const existing = window.sessionStorage.getItem(CLIENT_ID_KEY);
    if (existing && /^[A-Za-z0-9_.-]{4,64}$/.test(existing)) return existing;
    const cid = `cli-${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
    window.sessionStorage.setItem(CLIENT_ID_KEY, cid);
    return cid;
  } catch (e) {
    return `cli-${Math.random().toString(36).slice(2, 10)}`;
  }
}

export class StateBridgeClient {
  constructor({
    api,
    getProfile,
    getStageState,
    getCurrentLesson,
    getSubtitleState,
    getLocalSpeech,
    getShadowProtectTerms,
    getLastReadPrompt,
    getPlaytime,
    getOpenLayer,
    isRestOpen,
    getVoiceActive,
    getVoiceExplicitOff,
    getVoiceRouteSnapshot,
    getGameFinishSnapshot,
    getPageContext,
    getInteractiveActions,
    getStageContext,
    stageViewEl,
    onIdleTriggered,
    clientId = null,
    clientSecret = null,
    syncIntervalMs = 120000,
    idleThresholdSec = 20,
  }) {
    this.api = api;
    this.getProfile = getProfile;
    this.getStageState = getStageState;
    this.getCurrentLesson = getCurrentLesson;
    this.getSubtitleState = getSubtitleState;
    this.getLocalSpeech = getLocalSpeech || null;
    this.getShadowProtectTerms = typeof getShadowProtectTerms === "function" ? getShadowProtectTerms : null;
    this.getLastReadPrompt = typeof getLastReadPrompt === "function" ? getLastReadPrompt : null;
    this.getPlaytime = getPlaytime;
    this.getOpenLayer = getOpenLayer;
    this.isRestOpen = isRestOpen;
    this.getVoiceActive = getVoiceActive || (() => false);
    this.getVoiceExplicitOff = getVoiceExplicitOff || (() => false);
    this.getVoiceRouteSnapshot = getVoiceRouteSnapshot || null;
    this.getGameFinishSnapshot = getGameFinishSnapshot || (() => ({}));
    this.getPageContext = typeof getPageContext === "function" ? getPageContext : null;
    this.getInteractiveActions = getInteractiveActions || null;
    this.getStageContext = getStageContext || null;
    this.stageViewEl = stageViewEl;
    this.onIdleTriggered = onIdleTriggered || (() => {});
    this.syncIntervalMs = syncIntervalMs;
    this.idleThresholdSec = idleThresholdSec;

    this.clientId = clientId || getOrCreateClientId();
    this.clientSecret = clientSecret || null;
    this.recentActions = [];
    this.syncTimer = null;
    this.idleTimer = null;
    this.lastActivityAt = Date.now();
    this.lastIdleSentAt = 0;
    this.syncCount = 0;
    this.dedupedSyncCount = 0;
    this._lastSyncSig = "";
    this.lastSyncAt = 0;
    this.lastSyncOk = null;
    this.lastSnapshotBytes = 0;
    this.activeClientId = null;
    this.isActive = true;
    this.screenshotCount = 0;
    this.lastScreenshotId = null;
    this.idleTriggerCount = 0;
    this._syncInFlight = false;
    this._syncSeq = 0;
    this._pendingSync = null;
    this._retryTimer = null;
    this.pausedForAuth = false;
    this._boundVis = () => {
      if (this.pausedForAuth) return;
      this.syncNow(document.visibilityState === "visible" ? "visibility_visible" : "visibility_hidden");
    };
    this._boundActivity = () => this.touchActivity();
  }

  getClientId() {
    return this.clientId;
  }

  nextSeq() { return ++this._syncSeq; }

  touchActivity() {
    this.lastActivityAt = Date.now();
  }

  pushAction(action, detail = {}) {
    this.touchActivity();
    const now = Date.now(), cur = this.getCurrentLesson ? this.getCurrentLesson() : null;
    const clean = { action: String(action || "unknown").slice(0, 32), ts: Math.round(now / 1000) };
    if (cur && cur.id) clean.lesson_id = String(cur.id).slice(0, 48);
    if (detail && typeof detail === "object") {
      for (const [k, v] of Object.entries(detail)) {
        if (/cookie|token|secret|password|challenge|answer/i.test(k)) continue;
        if (typeof v === "string" && v) clean[k] = v.slice(0, 48);
        else if (typeof v === "number" || typeof v === "boolean") clean[k] = v;
      }
    }
    const p = this.recentActions[this.recentActions.length - 1];
    if (p && p.action === clean.action && (p.target || "") === (clean.target || "") && (now - (this._laMs || 0)) <= 300) {
      p.ts = clean.ts; p.repeat = Math.min(99, (p.repeat || 1) + 1); this._laMs = now; return p;
    }
    this._laMs = now; this.recentActions.push(clean);
    if (this.recentActions.length > MAX_RECENT_ACTIONS) this.recentActions.shift();
    return clean;
  }

  _extractStageHtmlSummary() {
    const layer = this.getOpenLayer ? this.getOpenLayer() : null;
    if (layer === "parent-lock-layer" || layer === "parent-layer") {
      // 严禁向 AI 暴露家长算术锁题目/答案或家长敏感层细节
      return "[parent_private_layer]";
    }
    if (!this.stageViewEl) return "";
    const parts = [];
    const kind = this.stageViewEl.dataset.stageKind || "companion";
    parts.push(`stage=${kind}`);
    const caption = this.stageViewEl.querySelector('[data-testid="stage-caption"]');
    if (caption && caption.textContent) parts.push(`caption=${caption.textContent.trim().slice(0, 80)}`);
    const hint = this.stageViewEl.querySelector('[data-testid="companion-hint"]');
    if (hint && hint.textContent) parts.push(`hint=${hint.textContent.trim().slice(0, 80)}`);
    const iframe = this.stageViewEl.querySelector('iframe[data-testid="stage-iframe"]');
    if (iframe) {
      parts.push(`frame_title=${(iframe.getAttribute("title") || "").slice(0, 60)}`);
      if (iframe.dataset.template) parts.push(`tpl=${iframe.dataset.template.slice(0, 40)}`);
    }
    return parts.join(" | ").slice(0, 360);
  }

  buildSnapshot() {
    const profile = this.getProfile ? this.getProfile() : null;
    const stage = this.getStageState ? this.getStageState() : {};
    const lesson = this.getCurrentLesson ? this.getCurrentLesson() : null;
    const sub = this.getSubtitleState ? this.getSubtitleState() : {};
    const localSpeech = this.getLocalSpeech
      ? this.getLocalSpeech()
      : (sub && sub.localSpeech ? sub.localSpeech : { speaking: !!sub.speaking, currentText: "", lastSpokenText: "", endedAt: null, source: "none" });
    const pt = this.getPlaytime ? this.getPlaytime() : {};
    const layer = this.getOpenLayer ? this.getOpenLayer() : null;

    const snap = {
      stage_kind: stage.kind || "companion",
      stage_token: stage.token || 0,
      template: stage.template || (lesson && lesson.template) || null,
      scene: stage.scene || null,
      video_playing: !!stage.videoPlaying,
      lesson_id: lesson ? lesson.id : null,
      lesson_title: lesson ? String(lesson.title || "").slice(0, 80) : null,
      domain: lesson ? lesson.domain : null,
      pack_id: lesson ? lesson.pack_id : null,
      stars: profile ? Number(profile.stars || 0) : 0,
      subtitle_text: stripSayPrefix(String(sub.text || "")).slice(0, 160),
      subtitle_mood: sub.mood || "happy",
      localSpeech: {
        speaking: !!localSpeech.speaking,
        text: localSpeech.speaking ? String(localSpeech.text || localSpeech.currentText || "").slice(0, 120) : "",
        ts: localSpeech.ts != null ? Number(localSpeech.ts) : (localSpeech.endedAt != null ? Number(localSpeech.endedAt) : null),
        currentText: String(localSpeech.currentText || "").slice(0, 120),
        lastSpokenText: String(localSpeech.lastSpokenText || "").slice(0, 120),
        endedAt: localSpeech.endedAt != null ? Number(localSpeech.endedAt) : null,
        source: String(localSpeech.source || "none").slice(0, 32),
      },
      open_layer: layer === "parent-lock-layer" || layer === "parent-layer" ? "parent_private" : layer,
      rest_open: !!(this.isRestOpen && this.isRestOpen()),
      playtime: {
        used_seconds: Number(pt.used_seconds || 0),
        limit_seconds: Number(pt.limit_seconds || 1200),
        reached: !!pt.reached,
      },
      viewport: { width: window.innerWidth || 0, height: window.innerHeight || 0 },
      stage_html_summary: this._extractStageHtmlSummary(),
      recent_actions: this.recentActions.slice(-MAX_RECENT_ACTIONS),
      ...(this.recentActions.length ? { last_user_action: `${this.recentActions[this.recentActions.length - 1].action}:${this.recentActions[this.recentActions.length - 1].target || ""}`.slice(0, 24) } : {}),
      ...(layer !== "parent-lock-layer" && layer !== "parent-layer" && this.getPageContext ? { page_context: this.getPageContext() } : {}),
      ...(this.getVoiceRouteSnapshot ? { voice_route: this.getVoiceRouteSnapshot() } : {}),
      ...(this.getGameFinishSnapshot ? this.getGameFinishSnapshot() : {}),
    };
    if (snap.open_layer !== "parent_private") {
      const a = this.getInteractiveActions ? this.getInteractiveActions() : null;
      if (Array.isArray(a) && a.length) snap.interactive_actions = a.slice(0, 20);
      const c = this.getStageContext ? this.getStageContext() : null;
      if (c && typeof c === "object") snap.stage_context = c;
      const ptTerms = this.getShadowProtectTerms ? this.getShadowProtectTerms() : null;
      if (Array.isArray(ptTerms) && ptTerms.length) snap.shadowProtectTerms = ptTerms.slice(0, 12);
      const lrp = this.getLastReadPrompt ? String(this.getLastReadPrompt() || "").trim().slice(0, 80) : "";
      if (lrp) snap.last_read_prompt = lrp;
    }
    const over = () => {
      try { return new TextEncoder().encode(JSON.stringify(snap)).length > 6800; } catch { return JSON.stringify(snap).length * 2 > 6800; }
    };
    if (over() && Array.isArray(snap.interactive_actions)) snap.interactive_actions = snap.interactive_actions.map((x) => (x && typeof x === "object" ? (({ keywords, ...r }) => r)(x) : x));
    if (over() && Array.isArray(snap.recent_actions) && snap.recent_actions.length > 6) snap.recent_actions = snap.recent_actions.slice(-6);
    if (over() && Array.isArray(snap.interactive_actions) && snap.interactive_actions.length > 10) snap.interactive_actions = snap.interactive_actions.slice(0, 10);
    if (over() && Array.isArray(snap.recent_actions) && snap.recent_actions.length > 3) snap.recent_actions = snap.recent_actions.slice(-3);
    if (over() && typeof snap.stage_html_summary === "string" && snap.stage_html_summary.length > 120) snap.stage_html_summary = snap.stage_html_summary.slice(0, 120);
    if (over() && snap.page_context) delete snap.page_context;
    if (over() && snap.localSpeech) {
      for (const k of ["text", "currentText", "lastSpokenText"]) snap.localSpeech[k] = String(snap.localSpeech[k] || "").slice(0, 48);
    }
    if (over() && Array.isArray(snap.shadowProtectTerms)) snap.shadowProtectTerms = snap.shadowProtectTerms.slice(0, 4);
    if (over() && snap.stage_context) delete snap.stage_context;
    if (over() && Array.isArray(snap.interactive_actions)) snap.interactive_actions = snap.interactive_actions.slice(0, 4);
    return snap;
  }

  async syncNow(reason = "periodic", { force = false, _retried = false } = {}) {
    if (this.pausedForAuth) return null;
    const profile = this.getProfile ? this.getProfile() : null;
    if (!profile) return null;
    const isKey = /^(voice_call_|profile_switch|layer_)/.test(String(reason || ""));
    if (this._syncInFlight) {
      const p = this._pendingSync;
      this._pendingSync = { reason: (!p || isKey || force) ? reason : p.reason, force: !!(force || (p && p.force)) };
      return { queued: true, reason };
    }
    const snapshot = this.buildSnapshot();
    const visibility = document.visibilityState === "hidden" ? "hidden" : "visible";
    const voiceActive = !!(this.getVoiceActive && this.getVoiceActive());
    const voiceExplicitOff = !!(this.getVoiceExplicitOff && this.getVoiceExplicitOff());
    const sig = JSON.stringify({ visibility, voiceActive, voiceExplicitOff, snapshot });
    const now = Date.now();
    if (!force && reason !== "boot" && this.lastSyncOk === true && sig === this._lastSyncSig && (now - this.lastSyncAt) < 60000) {
      this.dedupedSyncCount += 1;
      return { deduped: true, active_client_id: this.activeClientId || this.clientId, is_active: this.isActive };
    }
    this._syncInFlight = true;
    const payload = {
      client_id: this.clientId,
      client_secret: this.clientSecret || undefined,
      visibility,
      voice_active: voiceActive,
      voice_explicit_off: voiceExplicitOff,
      client_seq: this.nextSeq(),
      reason: String(reason || "periodic").slice(0, 32),
      snapshot,
      recent_actions: this.recentActions.slice(-MAX_RECENT_ACTIONS),
    };
    try {
      const resp = await this.api.post(`/api/profiles/${profile.id}/bridge/sync`, payload, this.clientSecret ? { "X-Kids-Client-Secret": this.clientSecret } : {});
      this.syncCount += 1; this.lastSyncAt = Date.now(); this.lastSyncOk = true; this._lastSyncSig = sig;
      this.lastSnapshotBytes = Number((resp && resp.snapshot_bytes) || 0);
      this.activeClientId = (resp && resp.active_client_id) || this.clientId;
      this.isActive = resp ? !!resp.is_active : true;
      return resp;
    } catch (e) {
      this.lastSyncOk = false;
      if (e && Number(e.status) === 401) { this.pausedForAuth = true; this.stop(); }
      else if (!_retried && !this.pausedForAuth && isKey) {
        if (this._retryTimer) clearTimeout(this._retryTimer);
        this._retryTimer = setTimeout(() => { this._retryTimer = null; if (!this.pausedForAuth) this.syncNow(reason, { force: true, _retried: true }).catch(() => {}); }, 500);
      }
      return null;
    } finally {
      this._syncInFlight = false;
      if (this._pendingSync && !this.pausedForAuth) {
        const n = this._pendingSync; this._pendingSync = null;
        Promise.resolve().then(() => this.syncNow(n.reason, { force: n.force })).catch(() => {});
      }
    }
  }

  async triggerIdle(idleSecOverride = null) {
    const profile = this.getProfile ? this.getProfile() : null;
    if (!profile) return null;
    const lesson = this.getCurrentLesson ? this.getCurrentLesson() : null;
    const sec = idleSecOverride != null ? Math.max(1, Math.round(Number(idleSecOverride))) : Math.floor((Date.now() - this.lastActivityAt) / 1000);
    if (sec < this.idleThresholdSec) return null;
    this.lastIdleSentAt = Date.now();
    this.idleTriggerCount += 1;
    const payload = {
      event: "stage.idle",
      lesson_id: lesson ? lesson.id : null,
      idle_sec: sec,
      client_id: this.clientId,
      voice_active: !!(this.getVoiceActive && this.getVoiceActive()),
      snapshot: this.buildSnapshot(),
      recent_actions: this.recentActions.slice(-MAX_RECENT_ACTIONS),
    };
    try {
      const resp = await this.api.post(`/api/profiles/${profile.id}/events`, payload);
      this.onIdleTriggered(sec, resp);
      return resp;
    } catch (e) {
      return null;
    }
  }

  renderSanitizedScreenshot({ maxWidth = 640, quality = 0.72, maxBytes = 200 * 1024 } = {}) {
    const snap = this.buildSnapshot();
    const w = Math.max(160, Math.min(800, Number(maxWidth) || 640)), h = Math.round(w * 0.625);
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return { ok: false, error: "canvas_unavailable" };
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, "#cdeeff"); grad.addColorStop(1, "#fff6dc");
    ctx.fillStyle = grad; ctx.fillRect(0, 0, w, h);
    let drewImage = false;
    if (snap.stage_kind === "image" && this.stageViewEl) {
      const img = this.stageViewEl.querySelector('img[data-testid="stage-image"]');
      if (img && img.complete && img.naturalWidth > 0) {
        try {
          const r = Math.min((w - 56) / img.naturalWidth, (h - 120) / img.naturalHeight);
          const dw = img.naturalWidth * r, dh = img.naturalHeight * r;
          ctx.drawImage(img, (w - dw) / 2, 56 + (h - 120 - dh) / 2, dw, dh);
          drewImage = true;
        } catch (e) {}
      }
    }
    const text = (c, f, s, x, y) => { ctx.fillStyle = c; ctx.font = f; ctx.fillText(s, x, y); };
    ctx.fillStyle = "rgba(255,253,246,0.92)"; ctx.fillRect(16, 14, w - 32, 38);
    text("#7a4a24", "bold 18px sans-serif", `小小AI启蒙岛 · 舞台=${snap.stage_kind} · 星星=${snap.stars}`, 28, 39);
    if (!drewImage) {
      ctx.fillStyle = "rgba(255,255,255,0.88)"; ctx.fillRect(28, 68, w - 56, 224);
      ctx.strokeStyle = "#e4bc7a"; ctx.lineWidth = 3; ctx.strokeRect(28, 68, w - 56, 224);
      text("#4a3423", "bold 22px sans-serif", `当前内容：${snap.lesson_title || snap.template || snap.scene || "波波陪伴"}`, 48, 114);
      text("#6e4e34", "16px sans-serif", `摘要：${String(snap.stage_html_summary || "").slice(0, 56)}`, 48, 156);
      ctx.fillText(`活跃端：${this.clientId} · 可见性：${document.visibilityState}`, 48, 192);
      ctx.fillText(`最近操作：${this.recentActions.map((a) => a.action).join(" -> ") || "无"}`, 48, 228);
      if (snap.open_layer === "parent_private") text("#b05030", "16px sans-serif", "[家长私密页面已自动脱敏遮蔽]", 48, 266);
    }
    ctx.fillStyle = "rgba(255,248,231,0.95)"; ctx.fillRect(16, h - 78, w - 32, 62);
    text("#5c3c22", "17px sans-serif", `字幕：${String(snap.subtitle_text || "").slice(0, 38)}`, 28, h - 41);
    const q = Math.max(0.2, Math.min(0.9, Number(quality) || 0.72));
    let dataUrl = canvas.toDataURL("image/jpeg", q);
    if (dataUrl.length > maxBytes * 1.35) dataUrl = canvas.toDataURL("image/jpeg", 0.45);
    return { ok: true, mime_type: "image/jpeg", width: w, height: h, bytes: dataUrl.length, data_url: dataUrl };
  }

  async captureOnDemandSnapshot(payload = {}) {
    const profile = this.getProfile ? this.getProfile() : null;
    const requestId = payload && payload.request_id ? String(payload.request_id) : "";
    if (!profile || !requestId) return null;
    const maxBytes = Number(payload.max_bytes || 200 * 1024);
    const rendered = this.renderSanitizedScreenshot({ maxWidth: 640, quality: 0.72, maxBytes });
    if (!rendered || !rendered.ok) return null;
    try {
      const resp = await this.api.post(`/api/profiles/${profile.id}/bridge/screenshot`, {
        request_id: requestId,
        client_id: this.clientId,
        data_url: rendered.data_url,
        width: rendered.width,
        height: rendered.height,
      });
      this.screenshotCount += 1;
      this.lastScreenshotId = requestId;
      return resp;
    } catch (e) {
      console.warn("[kids-island] on-demand screenshot upload failed", e && e.message);
      return null;
    }
  }

  start() {
    this.stop();
    document.addEventListener("visibilitychange", this._boundVis);
    window.addEventListener("pointerdown", this._boundActivity, { passive: true });
    window.addEventListener("keydown", this._boundActivity, { passive: true });
    this.syncNow("boot");
    this.syncTimer = setInterval(() => {
      this.syncNow("periodic");
    }, this.syncIntervalMs);
    this.idleTimer = null;
  }

  stop() {
    if (this.syncTimer) { clearInterval(this.syncTimer); this.syncTimer = null; }
    if (this.idleTimer) { clearInterval(this.idleTimer); this.idleTimer = null; }
    if (this._retryTimer) { clearTimeout(this._retryTimer); this._retryTimer = null; }
    this._pendingSync = null;
    document.removeEventListener("visibilitychange", this._boundVis);
    window.removeEventListener("pointerdown", this._boundActivity);
    window.removeEventListener("keydown", this._boundActivity);
  }

  getState() {
    return {
      clientId: this.clientId,
      activeClientId: this.activeClientId,
      isActive: this.isActive,
      syncCount: this.syncCount,
      lastSyncAt: this.lastSyncAt,
      lastSyncOk: this.lastSyncOk,
      lastSnapshotBytes: this.lastSnapshotBytes,
      recentActions: this.recentActions.slice(-MAX_RECENT_ACTIONS),
      screenshotCount: this.screenshotCount,
      lastScreenshotId: this.lastScreenshotId,
      idleTriggerCount: this.idleTriggerCount,
    };
  }
}
