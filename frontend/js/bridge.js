/** 状态注入桥前端模块（Program -> AI，负责 <8KB 后端 Pull 快照与按需脱敏截图）。 */

import { stripSayPrefix } from "./audio.js";

const CLIENT_ID_KEY = "kids-island:client-id";
export const MAX_RECENT_ACTIONS = 18;
const SENSITIVE_ACTION_VAL_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+)/gi;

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
    getPlaytime,
    getOpenLayer,
    isRestOpen,
    getVoiceActive,
    getVoiceRouteSnapshot,
    getGameFinishSnapshot,
    getPageContext,
    stageViewEl,
    onIdleTriggered,
    clientId = null,
    syncIntervalMs = 120000,
    idleThresholdSec = 20,
  }) {
    this.api = api;
    this.getProfile = getProfile;
    this.getStageState = getStageState;
    this.getCurrentLesson = getCurrentLesson;
    this.getSubtitleState = getSubtitleState;
    this.getLocalSpeech = getLocalSpeech || null;
    this.getPlaytime = getPlaytime;
    this.getOpenLayer = getOpenLayer;
    this.isRestOpen = isRestOpen;
    this.getVoiceActive = getVoiceActive || (() => false);
    this.getVoiceRouteSnapshot = getVoiceRouteSnapshot || null;
    this.getGameFinishSnapshot = getGameFinishSnapshot || (() => ({}));
    this.getPageContext = typeof getPageContext === "function" ? getPageContext : null;
    this.stageViewEl = stageViewEl;
    this.onIdleTriggered = onIdleTriggered || (() => {});
    this.syncIntervalMs = syncIntervalMs;
    this.idleThresholdSec = idleThresholdSec;

    this.clientId = clientId || getOrCreateClientId();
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

  touchActivity() {
    this.lastActivityAt = Date.now();
  }

  pushAction(action, detail = {}) {
    this.touchActivity();
    const now = Date.now(), cur = this.getCurrentLesson ? this.getCurrentLesson() : null;
    const cs = (v, n) => String(v == null ? "" : v).replace(SENSITIVE_ACTION_VAL_RE, "[已脱敏]").replace(/\s+/g, " ").trim().slice(0, n);
    const e = { ts: Math.round(now / 1000), action: String(action || "unknown").trim().slice(0, 32) || "unknown" };
    if (detail && typeof detail === "object") {
      const tg = detail.target != null ? cs(detail.target, 32) : ""; if (tg) e.target = tg;
      const lid = detail.lesson_id != null ? cs(detail.lesson_id, 48) : (cur && cur.id ? cs(cur.id, 48) : ""); if (lid) e.lesson_id = lid;
      if (detail.detail != null) { const d0 = cs(detail.detail, 48); if (d0) e.detail = d0; }
      for (const [k, v] of Object.entries(detail)) {
        if (k === "target" || k === "lesson_id" || k === "detail" || k === "ts" || k === "action" || /cookie|token|secret|password|challenge|answer|parent_lock/i.test(k)) continue;
        if (typeof v === "string") { const sv = cs(v, 48); if (sv) { e[k] = sv; if (!e.target && (k === "template" || k === "scene" || k === "kind")) e.target = sv.slice(0, 32); } }
        else if (typeof v === "number" || typeof v === "boolean") { e[k] = v; if (!e.detail && (k === "score" || k === "consecutive_wrong")) e.detail = `${k}:${v}`; }
      }
    } else if (cur && cur.id) e.lesson_id = cs(cur.id, 48);
    const p = this.recentActions[this.recentActions.length - 1];
    if (p && p.action === e.action && (p.target || "") === (e.target || "") && (p.lesson_id || "") === (e.lesson_id || "") && this._lastActionAtMs && (now - this._lastActionAtMs) <= 300) {
      p.ts = e.ts; p.repeat = Math.min(99, (p.repeat || 1) + 1); if (e.detail) p.detail = e.detail; this._lastActionAtMs = now; return p;
    }
    this._lastActionAtMs = now; this.recentActions.push(e);
    if (this.recentActions.length > MAX_RECENT_ACTIONS) this.recentActions.shift();
    return e;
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
      ...(this.recentActions.length
        ? {
          last_user_action: (() => {
            const la = this.recentActions[this.recentActions.length - 1];
            return la.target ? `${la.action}:${la.target}`.slice(0, 24) : String(la.action || "").slice(0, 24);
          })(),
        }
        : {}),
      ...(layer !== "parent-lock-layer" && layer !== "parent-layer" && this.getPageContext
        ? { page_context: this.getPageContext() }
        : {}),
      ...(this.getVoiceRouteSnapshot ? { voice_route: this.getVoiceRouteSnapshot() } : {}),
      ...(this.getGameFinishSnapshot ? this.getGameFinishSnapshot() : {}),
    };
    return snap;
  }

  async syncNow(reason = "periodic", { force = false } = {}) {
    if (this.pausedForAuth) return null;
    const profile = this.getProfile ? this.getProfile() : null;
    if (!profile || this._syncInFlight) return null;
    const snapshot = this.buildSnapshot();
    const visibility = document.visibilityState === "hidden" ? "hidden" : "visible";
    const voiceActive = !!(this.getVoiceActive && this.getVoiceActive());
    const sig = JSON.stringify({ visibility, voiceActive, snapshot });
    const now = Date.now();
    // 去重状态同步（#712 N-08）：内容未变化且距离上次成功同步不足 60 秒时跳过无谓 POST
    if (!force && reason !== "boot" && this.lastSyncOk === true && sig === this._lastSyncSig && (now - this.lastSyncAt) < 60000) {
      this.dedupedSyncCount += 1;
      return { deduped: true, active_client_id: this.activeClientId || this.clientId, is_active: this.isActive };
    }
    this._syncInFlight = true;
    const payload = {
      client_id: this.clientId,
      visibility,
      voice_active: voiceActive,
      reason: String(reason || "periodic").slice(0, 32),
      snapshot,
      recent_actions: this.recentActions.slice(-MAX_RECENT_ACTIONS),
    };
    try {
      const resp = await this.api.post(`/api/profiles/${profile.id}/bridge/sync`, payload);
      this.syncCount += 1;
      this.lastSyncAt = Date.now();
      this.lastSyncOk = true;
      this._lastSyncSig = sig;
      this.lastSnapshotBytes = Number((resp && resp.snapshot_bytes) || 0);
      this.activeClientId = (resp && resp.active_client_id) || this.clientId;
      this.isActive = resp ? !!resp.is_active : true;
      return resp;
    } catch (e) {
      this.lastSyncOk = false;
      if (e && Number(e.status) === 401) {
        this.pausedForAuth = true;
        this.stop();
      }
      return null;
    } finally {
      this._syncInFlight = false;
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
    const w = Math.max(160, Math.min(800, Number(maxWidth) || 640));
    const h = Math.round(w * 0.625);
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return { ok: false, error: "canvas_unavailable" };

    // 暖色绘本背景（绝不绘制家长锁/家长看板内容，天然脱敏）
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, "#cdeeff");
    grad.addColorStop(1, "#fff6dc");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    // 尝试同源绘制图片舞台真实图
    let drewImage = false;
    if (snap.stage_kind === "image" && this.stageViewEl) {
      const img = this.stageViewEl.querySelector('img[data-testid="stage-image"]');
      if (img && img.complete && img.naturalWidth > 0) {
        try {
          const pad = 28;
          const maxW = w - pad * 2;
          const maxH = h - 120;
          const ratio = Math.min(maxW / img.naturalWidth, maxH / img.naturalHeight);
          const dw = img.naturalWidth * ratio;
          const dh = img.naturalHeight * ratio;
          ctx.drawImage(img, (w - dw) / 2, 56 + (maxH - dh) / 2, dw, dh);
          drewImage = true;
        } catch (e) {
          drewImage = false;
        }
      }
    }

    // 顶部信息栏
    ctx.fillStyle = "rgba(255,253,246,0.92)";
    ctx.fillRect(16, 14, w - 32, 38);
    ctx.fillStyle = "#7a4a24";
    ctx.font = "bold 18px sans-serif";
    ctx.fillText(`小小AI启蒙岛 · 舞台=${snap.stage_kind} · 星星=${snap.stars}`, 28, 39);

    if (!drewImage) {
      ctx.fillStyle = "rgba(255,255,255,0.88)";
      ctx.fillRect(28, 68, w - 56, 224);
      ctx.strokeStyle = "#e4bc7a";
      ctx.lineWidth = 3;
      ctx.strokeRect(28, 68, w - 56, 224);
      ctx.fillStyle = "#4a3423";
      ctx.font = "bold 22px sans-serif";
      ctx.fillText(`当前内容：${snap.lesson_title || snap.template || snap.scene || "波波陪伴"}`, 48, 114);
      ctx.font = "16px sans-serif";
      ctx.fillStyle = "#6e4e34";
      ctx.fillText(`摘要：${String(snap.stage_html_summary || "").slice(0, 56)}`, 48, 156);
      ctx.fillText(`活跃端：${this.clientId} · 可见性：${document.visibilityState}`, 48, 192);
      ctx.fillText(`最近操作：${this.recentActions.map((a) => a.action).join(" -> ") || "无"}`, 48, 228);
      if (snap.open_layer === "parent_private") {
        ctx.fillStyle = "#b05030";
        ctx.fillText("[家长私密页面已自动脱敏遮蔽]", 48, 266);
      }
    }

    // 底部字幕条
    ctx.fillStyle = "rgba(255,248,231,0.95)";
    ctx.fillRect(16, h - 78, w - 32, 62);
    ctx.fillStyle = "#5c3c22";
    ctx.font = "17px sans-serif";
    ctx.fillText(`字幕：${String(snap.subtitle_text || "").slice(0, 38)}`, 28, h - 41);

    const q = Math.max(0.2, Math.min(0.9, Number(quality) || 0.72));
    let dataUrl = canvas.toDataURL("image/jpeg", q);
    if (dataUrl.length > maxBytes * 1.35) {
      dataUrl = canvas.toDataURL("image/jpeg", 0.45);
    }
    return {
      ok: true,
      mime_type: "image/jpeg",
      width: w,
      height: h,
      bytes: dataUrl.length,
      data_url: dataUrl,
    };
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
    // 目标 #745：彻底去掉无意义的定时循环催促播报（不再每 20s/30s 自动发送 stage.idle 喊“是不是在认真思考呀”）；
    // 保留显式 triggerIdle(sec) 接口供按需/测试触发，且前端对 idle_nag 始终保持静默文字与视觉高亮。
    this.idleTimer = null;
  }

  stop() {
    if (this.syncTimer) { clearInterval(this.syncTimer); this.syncTimer = null; }
    if (this.idleTimer) { clearInterval(this.idleTimer); this.idleTimer = null; }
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
