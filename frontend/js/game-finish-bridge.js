/**
 * 游戏结束统一通知与 HTML 沙箱小游戏标准 postMessage 协议（目标 #713）。
 *
 * 设计原则（严格遵循用户原话确认的克制推送原则）：
 * 1. 只在「整局游戏结束 / 通关」等极少数必须助手立即响应的重要节点，向同路常驻站点助手
 *    触发唯一一条极简结构化通知（sdk.pushState({ notifyAgent: true, summary })）；
 * 2. 绝不向助手推送高频微事件（单步点击、每道小题中间进度 game_progress 仅限流静默更新本地状态，
 *    永不触发 notifyAgent: true），避免 token 与流量浪费；
 * 3. 安全校验完备：严格校验 event.source === activeIframe.contentWindow、协议标识/版本、
 *    可选舞台 nonce、payload 大小上限（<=4KB）、白名单字段与敏感词脱敏、同局幂等去重与刷屏限流。
 */

export const GAME_PROTOCOL = "kids-island-game";
export const GAME_PROTOCOL_VERSION = 1;
export const MAX_GAME_MESSAGE_BYTES = 4096;
export const PROGRESS_MIN_INTERVAL_MS = 1000;
export const FINISH_COOLDOWN_MS = 1200;
export const MAX_FINISHES_PER_STAGE = 20;

const ALLOWED_REASONS = new Set([
  "cleared",
  "completed",
  "win",
  "finished",
  "failed",
  "timeout",
  "quit",
  "stopped",
]);

const REASON_LABELS = {
  cleared: "已通关",
  completed: "已完成",
  win: "胜利通关",
  finished: "已结束",
  failed: "未通关",
  timeout: "时间到",
  quit: "提前结束",
  stopped: "已停止",
};

const SENSITIVE_TEXT_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/gi;

function utf8Bytes(str) {
  try {
    if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(str).length;
  } catch (e) { /* ignore */ }
  return String(str || "").length * 2;
}

function cleanText(val, maxLen = 60) {
  if (val == null) return "";
  const stripped = String(val)
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(SENSITIVE_TEXT_RE, "[已脱敏]")
    .replace(/\s+/g, " ")
    .trim();
  return stripped.slice(0, maxLen);
}

function cleanId(val, maxLen = 64) {
  if (typeof val !== "string") return "";
  const s = val.trim();
  if (!s) return "";
  return /^[A-Za-z0-9_.:-]{1,64}$/.test(s) ? s.slice(0, maxLen) : "";
}

function cleanInt(val, lo, hi) {
  if (val === null || val === undefined || val === "") return null;
  const n = Number(val);
  if (!Number.isFinite(n)) return null;
  return Math.max(lo, Math.min(hi, Math.round(n)));
}

function cleanBool(val) {
  if (typeof val === "boolean") return val;
  if (val === "true" || val === 1) return true;
  if (val === "false" || val === 0) return false;
  return null;
}

function inferStars(score, cleared) {
  if (score == null) return cleared ? 3 : 0;
  if (!cleared && score < 60) return 0;
  if (score >= 90) return 3;
  if (score >= 70) return 2;
  if (score > 0) return 1;
  return 0;
}

/**
 * 识别是否为游戏协议消息（game_finished / game_progress）。
 * 注意：此函数只识别事件类别，后续由 parseAndValidateGameMessage 做全部安全校验。
 */
export function detectGameProtocolEvent(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  if (raw.type === "kids-island:game_finished") return "game_finished";
  if (raw.type === "kids-island:game_progress") return "game_progress";
  if (raw.source === "kids-island-stage" && (raw.stage === "game_finished" || raw.stage === "game_progress")) {
    return raw.stage;
  }
  if (raw.protocol === GAME_PROTOCOL && (raw.event === "game_finished" || raw.event === "game_progress")) {
    return raw.event;
  }
  return null;
}

/**
 * 校验并清洗来自沙箱 iframe 的 game_finished / game_progress postMessage 负载。
 */
export function validateGameMessage(raw, { expectedNonce = null } = {}) {
  const kind = detectGameProtocolEvent(raw);
  if (!kind) return { ok: false, reason: "not_game_protocol" };

  let serialized = "";
  try {
    serialized = JSON.stringify(raw);
  } catch (e) {
    return { ok: false, reason: "unserializable_payload" };
  }
  if (utf8Bytes(serialized) > MAX_GAME_MESSAGE_BYTES) {
    return { ok: false, reason: "payload_too_large" };
  }

  if (raw.protocol !== undefined && raw.protocol !== GAME_PROTOCOL) {
    return { ok: false, reason: "invalid_protocol" };
  }
  if (raw.version !== undefined && Number(raw.version) !== GAME_PROTOCOL_VERSION) {
    return { ok: false, reason: "invalid_version" };
  }
  if (raw.nonce !== undefined && raw.nonce !== null && raw.nonce !== "") {
    if (!expectedNonce || String(raw.nonce) !== String(expectedNonce)) {
      return { ok: false, reason: "invalid_nonce" };
    }
  }

  let body = raw;
  if (raw.data !== undefined) {
    if (!raw.data || typeof raw.data !== "object" || Array.isArray(raw.data)) {
      return { ok: false, reason: "invalid_data_object" };
    }
    body = raw.data;
  }

  if (kind === "game_progress") {
    const step = cleanInt(body.step ?? body.current ?? body.round, 0, 1000);
    const totalSteps = cleanInt(body.total_steps ?? body.total ?? body.total_count ?? body.rounds, 0, 1000);
    const correctCount = cleanInt(body.correct_count ?? body.correct, 0, 1000);
    const score = cleanInt(body.score, 0, 100);
    const progress = {
      game_name: cleanText(body.game_name ?? body.title ?? body.name, 60),
      run_id: cleanId(body.run_id),
      step,
      total_steps: totalSteps,
      correct_count: correctCount,
      score,
      note: cleanText(body.note ?? body.status, 80),
    };
    return { ok: true, kind, data: progress };
  }

  // game_finished 白名单字段解析与规范化
  const rawReason = cleanText(body.reason ?? body.status, 24).toLowerCase();
  const reason = ALLOWED_REASONS.has(rawReason) ? rawReason : "";
  let cleared = cleanBool(body.cleared ?? body.passed ?? body.won ?? body.success);
  if (cleared === null) {
    if (reason === "failed" || reason === "timeout" || reason === "quit" || reason === "stopped") {
      cleared = false;
    } else {
      cleared = true;
    }
  }
  const finalReason = reason || (cleared ? "cleared" : "finished");

  const score = cleanInt(body.score, 0, 100);
  const stars = cleanInt(body.stars, 0, 3);
  const attempts = cleanInt(body.attempts, 0, 1000);
  const wrongCount = cleanInt(body.wrong_count ?? body.wrong ?? body.mistakes, 0, 1000);
  const hintsUsed = cleanInt(body.hints_used ?? body.hints, 0, 1000);
  let correctCount = cleanInt(body.correct_count ?? body.correct, 0, 1000);
  const totalCount = cleanInt(body.total_count ?? body.total ?? body.rounds ?? body.total_steps, 0, 1000);
  if (correctCount === null && attempts !== null && wrongCount !== null) {
    correctCount = Math.max(0, attempts - wrongCount);
  }
  let durationSec = cleanInt(body.duration_sec ?? body.elapsed_sec, 0, 10800);
  if (durationSec === null && body.duration_ms != null) {
    const ms = Number(body.duration_ms);
    if (Number.isFinite(ms) && ms >= 0) {
      durationSec = Math.max(0, Math.min(10800, Math.round(ms / 1000)));
    }
  }

  return {
    ok: true,
    kind,
    data: {
      game_name: cleanText(body.game_name ?? body.title ?? body.name, 60),
      lesson_id: cleanId(body.lesson_id),
      run_id: cleanId(body.run_id),
      cleared,
      reason: finalReason,
      score,
      stars,
      correct_count: correctCount,
      total_count: totalCount,
      attempts,
      wrong_count: wrongCount,
      hints_used: hintsUsed,
      duration_sec: durationSec,
      note: cleanText(body.note ?? body.summary, 80),
    },
  };
}

function compactChoicesList(raw) {
  const arr = raw && Array.isArray(raw.items) ? raw.items : (Array.isArray(raw) ? raw : []);
  const out = [];
  for (let i = 0; i < Math.min(3, arr.length); i += 1) {
    const it = arr[i];
    if (!it || typeof it !== "object") continue;
    const lid = cleanId(it.lesson_id);
    if (!lid) continue;
    out.push({
      slot: i + 1,
      kind: cleanText(it.kind || (i === 0 ? "next_level" : "recommend"), 16),
      lesson_id: lid,
      title: cleanText(it.title || lid, 24),
    });
  }
  return out;
}

/**
 * 构造极简、清晰的中文结构化通知摘要（<=200字），供常驻站点助手第一时间获知战绩与通关推荐三关。
 */
export function formatGameFinishSummary(record) {
  const typeLabel = record.source_type === "html_sandbox" ? "AI现场小游戏" : "内置小游戏";
  const name = cleanText(record.game_name, 28) || (record.source_type === "html_sandbox" ? "互动小游戏" : "闯关小游戏");
  let outcome = record.cleared ? "已通关" : (REASON_LABELS[record.reason] || "未通关");
  if (!record.cleared && record.reason && record.reason !== "failed" && REASON_LABELS[record.reason]) {
    outcome = `未通关(${REASON_LABELS[record.reason]})`;
  }
  const parts = [`【游戏结束】${name}（${typeLabel}）`, outcome];
  if (record.score != null) parts.push(`得分${record.score}分`);
  if (record.stars != null) parts.push(`获${record.stars}颗星`);
  if (record.correct_count != null && record.total_count != null && record.total_count > 0) {
    parts.push(`答对${record.correct_count}/${record.total_count}题`);
  } else if (record.correct_count != null) {
    parts.push(`答对${record.correct_count}题`);
  }
  if (record.wrong_count != null && record.wrong_count > 0) {
    parts.push(`错${record.wrong_count}次`);
  }
  if (record.duration_sec != null && record.duration_sec > 0) {
    parts.push(`耗时${record.duration_sec}秒`);
  }
  if (record.note) {
    parts.push(cleanText(record.note, 28));
  }
  const base = parts.join("｜").slice(0, 120);
  const choices = Array.isArray(record.next_choices) ? record.next_choices.slice(0, 3) : [];
  if (!choices.length) return base;
  const nums = ["①", "②", "③"];
  const slots = choices.map((c, idx) => `${nums[idx] || `${idx + 1}.`}${cleanText(c.title || c.lesson_id, 12)}(${c.lesson_id})`).join(" ");
  return `${base}｜推荐3关:${slots}`.slice(0, 200);
}

/**
 * 统一游戏结束通知器：负责幂等去重、刷屏限流、静默进度记录、状态快照同步与 SDK 主动通知。
 */
export class GameFinishBridge {
  constructor({
    onNotifySdk,
    onStateUpdated,
    nowFn = () => Date.now(),
    finishCooldownMs = FINISH_COOLDOWN_MS,
    progressMinIntervalMs = PROGRESS_MIN_INTERVAL_MS,
  } = {}) {
    this.onNotifySdk = onNotifySdk || (async () => ({ delivered: false, reason: "no_sdk" }));
    this.onStateUpdated = onStateUpdated || (() => {});
    this.nowFn = nowFn;
    this.finishCooldownMs = finishCooldownMs;
    this.progressMinIntervalMs = progressMinIntervalMs;

    this.sentRunKeys = new Set();
    this.stageFinishCounts = new Map();
    this.lastFinishAt = 0;
    this.lastProgressAt = 0;

    this.lastFinish = null;
    this.activePostClearChoices = null;
    this.currentProgress = null;
    this.notifiedCount = 0;
    this.sdkDeliveredCount = 0;
    this.dedupedCount = 0;
    this.rejectedCount = 0;
    this.throttledCount = 0;
    this.progressCount = 0;
    this.lastRejectReason = null;
    this.history = [];
  }

  onStageReset() {
    this.currentProgress = null;
    this.activePostClearChoices = null;
  }

  setPostClearChoices(nextChoices) {
    const items = compactChoicesList(nextChoices);
    this.activePostClearChoices = items.length ? {
      current_lesson_id: (nextChoices && nextChoices.current_lesson_id) ? cleanId(nextChoices.current_lesson_id) : null,
      items,
    } : null;
  }

  clearPostClearChoices() {
    this.activePostClearChoices = null;
  }

  recordRejection(reason, detail = "") {
    this.rejectedCount += 1;
    this.lastRejectReason = String(reason || "rejected");
    console.warn("[kids-island][game-finish] message rejected", {
      reason: this.lastRejectReason,
      detail: cleanText(detail, 120),
    });
    return { ok: false, rejected: true, reason: this.lastRejectReason };
  }

  /**
   * 处理来自沙箱 iframe 的 game_progress：严格限流并仅静默更新本地状态，绝不推送唤醒助手。
   */
  handleProgress(data, { stageToken = 0, fallbackGameName = "" } = {}) {
    const now = this.nowFn();
    if (now - this.lastProgressAt < this.progressMinIntervalMs) {
      this.throttledCount += 1;
      return { ok: false, throttled: true, reason: "progress_rate_limit" };
    }
    this.lastProgressAt = now;
    this.progressCount += 1;
    this.currentProgress = {
      game_name: cleanText(data.game_name || fallbackGameName, 60) || "互动小游戏",
      stage_token: Number(stageToken) || 0,
      run_id: data.run_id || `stage-${Number(stageToken) || 0}`,
      step: data.step,
      total_steps: data.total_steps,
      correct_count: data.correct_count,
      score: data.score,
      note: data.note || "",
      updated_at: Math.round(now / 1000),
    };
    this.onStateUpdated("game_progress", this.currentProgress);
    return { ok: true, silent: true, progress: this.currentProgress };
  }

  /**
   * 统一游戏结束出口（内置游戏 & AI 现场 HTML 小游戏共用）：
   * 校验幂等/限流 -> 组装精简结构化记录与摘要 -> 通知状态快照更新 -> 触发常驻站点助手通知。
   */
  async notifyFinish(input = {}) {
    const now = this.nowFn();
    const stageToken = Number(input.stageToken || 0);
    const sourceType = input.sourceType === "html_sandbox" ? "html_sandbox" : "builtin";
    const explicitRunId = cleanId(input.runId);
    const dedupeKey = explicitRunId
      ? `${stageToken}:run:${explicitRunId}`
      : `${stageToken}:default`;

    // 同局严格幂等去重（例如同一局同时触发 lesson.result 和 game_finished，或双击/重渲染重复提交）
    const stageCount = this.stageFinishCounts.get(stageToken) || 0;
    const defaultStageKey = `${stageToken}:default`;
    if (
      this.sentRunKeys.has(dedupeKey)
      || (!explicitRunId && (this.sentRunKeys.has(defaultStageKey) || stageCount > 0))
    ) {
      this.dedupedCount += 1;
      console.info("[kids-island][game-finish] duplicate ignored", { dedupeKey, stageToken, sourceType });
      return { ok: false, deduped: true, reason: "duplicate_run", dedupeKey };
    }

    // 防高频刷屏：短冷却期内拒绝换着 run_id 连发；同一舞台超过上限也拒绝
    if (stageCount >= MAX_FINISHES_PER_STAGE) {
      this.throttledCount += 1;
      this.lastRejectReason = "stage_finish_quota_exceeded";
      return { ok: false, throttled: true, reason: "stage_finish_quota_exceeded" };
    }
    if (this.lastFinishAt > 0 && (now - this.lastFinishAt) < this.finishCooldownMs && stageCount > 0) {
      this.throttledCount += 1;
      this.lastRejectReason = "rate_limited";
      console.warn("[kids-island][game-finish] finish rate limited", { stageToken, deltaMs: now - this.lastFinishAt });
      return { ok: false, throttled: true, reason: "rate_limited" };
    }

    const cleared = input.cleared !== false;
    const reason = ALLOWED_REASONS.has(String(input.reason || "").toLowerCase())
      ? String(input.reason).toLowerCase()
      : (cleared ? "cleared" : "finished");
    const score = cleanInt(input.score, 0, 100);
    const stars = input.stars != null ? cleanInt(input.stars, 0, 3) : inferStars(score, cleared);
    const attempts = cleanInt(input.attempts, 0, 1000);
    const wrongCount = cleanInt(input.wrongCount, 0, 1000);
    let correctCount = cleanInt(input.correctCount, 0, 1000);
    if (correctCount === null && attempts !== null && wrongCount !== null) {
      correctCount = Math.max(0, attempts - wrongCount);
    }
    const totalCount = cleanInt(input.totalCount, 0, 1000);
    const durationSec = cleanInt(input.durationSec, 0, 10800);

    const record = {
      event: "game_finished",
      source_type: sourceType,
      game_name: cleanText(input.gameName, 60) || (sourceType === "html_sandbox" ? "AI 现场小游戏" : "互动小游戏"),
      lesson_id: cleanId(input.lessonId) || null,
      template: cleanId(input.template) || (sourceType === "html_sandbox" ? "html_sandbox" : null),
      stage_token: stageToken,
      run_id: explicitRunId || `stage-${stageToken}`,
      cleared,
      reason,
      score,
      stars,
      total_stars: cleanInt(input.totalStars, 0, 1000000),
      correct_count: correctCount,
      total_count: totalCount,
      attempts,
      wrong_count: wrongCount,
      hints_used: cleanInt(input.hintsUsed, 0, 1000),
      duration_sec: durationSec,
      note: cleanText(input.note, 80) || null,
      next_choices: compactChoicesList(input.nextChoices),
      finished_at: Math.round(now / 1000),
    };
    const summary = formatGameFinishSummary(record);

    // 先占用幂等锁，防止并发重复发射
    this.sentRunKeys.add(dedupeKey);
    if (this.sentRunKeys.size > 200) {
      const first = this.sentRunKeys.values().next().value;
      if (first) this.sentRunKeys.delete(first);
    }
    this.stageFinishCounts.set(stageToken, stageCount + 1);
    this.lastFinishAt = now;
    this.lastFinish = { ...record, summary };
    if (record.next_choices && record.next_choices.length) {
      this.setPostClearChoices(input.nextChoices || { items: record.next_choices });
    }
    this.currentProgress = null;
    this.notifiedCount += 1;

    // 同步更新前端状态，确保接下来的 sdk.pushState() 读取到的快照已包含本次最新战绩
    this.onStateUpdated("game_finished", this.lastFinish);

    let delivery = { delivered: false, reason: "sdk_not_connected" };
    try {
      const res = await this.onNotifySdk({ summary, record: this.lastFinish });
      if (res && res.delivered) {
        this.sdkDeliveredCount += 1;
        delivery = { delivered: true, reason: "ok" };
      } else if (res && res.reason) {
        delivery = { delivered: false, reason: String(res.reason) };
      }
    } catch (e) {
      delivery = { delivered: false, reason: "sdk_error" };
      console.warn("[kids-island][game-finish] sdk notify failed", e && e.message);
    }

    const histItem = {
      source_type: record.source_type,
      game_name: record.game_name,
      run_id: record.run_id,
      cleared: record.cleared,
      score: record.score,
      stars: record.stars,
      summary,
      delivered: delivery.delivered,
      delivery_reason: delivery.reason,
      ts: record.finished_at,
    };
    this.history.push(histItem);
    if (this.history.length > 10) this.history.shift();
    console.info("[kids-island][game-finish] notified", {
      source_type: record.source_type,
      game_name: record.game_name,
      run_id: record.run_id,
      delivered: delivery.delivered,
      reason: delivery.reason,
    });
    return { ok: true, summary, record: this.lastFinish, delivery };
  }

  getSnapshotFields() {
    const out = {};
    if (this.lastFinish) {
      const f = this.lastFinish;
      out.last_game_finish = {
        source_type: f.source_type,
        game_name: f.game_name,
        lesson_id: f.lesson_id,
        template: f.template,
        run_id: f.run_id,
        cleared: f.cleared,
        reason: f.reason,
        score: f.score,
        stars: f.stars,
        correct_count: f.correct_count,
        total_count: f.total_count,
        wrong_count: f.wrong_count,
        duration_sec: f.duration_sec,
        ...(Array.isArray(f.next_choices) && f.next_choices.length ? { next_choices: f.next_choices } : {}),
        finished_at: f.finished_at,
      };
    }
    if (this.currentProgress) {
      out.game_progress = { ...this.currentProgress };
    }
    return out;
  }

  getState() {
    return {
      notifiedCount: this.notifiedCount,
      sdkDeliveredCount: this.sdkDeliveredCount,
      dedupedCount: this.dedupedCount,
      rejectedCount: this.rejectedCount,
      throttledCount: this.throttledCount,
      progressCount: this.progressCount,
      lastRejectReason: this.lastRejectReason,
      lastFinish: this.lastFinish ? { ...this.lastFinish } : null,
      currentProgress: this.currentProgress ? { ...this.currentProgress } : null,
      history: this.history.slice(-5),
    };
  }
}

export async function dispatchSandboxGameMessage(raw, ctx) {
  const { state, resolveCurrentGameName, showPostClearPanel, recordUserAction } = ctx;
  const checked = validateGameMessage(raw, { expectedNonce: state.stage.getStageNonce() });
  if (!checked.ok) {
    state.gameFinish.recordRejection(checked.reason, raw && raw.type ? String(raw.type) : "");
    return;
  }
  const st = state.stage.getState();
  if (state.bridge) state.bridge.touchActivity();
  if (checked.kind === "game_progress") {
    state.gameFinish.handleProgress(checked.data, {
      stageToken: st.token,
      fallbackGameName: resolveCurrentGameName(""),
    });
    if (typeof recordUserAction === "function") {
      recordUserAction("game_progress", {
        target: resolveCurrentGameName(checked.data && checked.data.game_name),
        lesson_id: (state.currentLesson && state.currentLesson.id) || "",
        detail: checked.data && checked.data.step != null ? `步骤${checked.data.step}` : "",
      }, { syncBackend: false });
    }
    return;
  }
  if (checked.kind !== "game_finished") return;
  const meta = state.currentLesson || {};
  const isHtmlSandbox = st.kind === "html" && (!meta.id || meta.template === "ai_remix_html");
  const d = checked.data;
  let sandboxChoices = null;
  if (isHtmlSandbox && state.profile) {
    const hostDur = state.gameSession.startedAt > 0
      ? Math.max(0, Math.round((Date.now() - state.gameSession.startedAt) / 1000))
      : (d.duration_sec || 0);
    const qTotal = d.total_count ?? d.attempts ?? d.correct_count ?? 0;
    const cTotal = d.correct_count ?? (d.cleared ? qTotal : 0);
    try {
      const res = await state.api.post(`/api/profiles/${state.profile.id}/game-sessions/finish`, {
        session_id: state.gameSession.sessionId || null,
        game_name: resolveCurrentGameName(d.game_name),
        lesson_id: d.lesson_id || meta.id || "",
        domain: meta.domain || "math",
        cleared: !!d.cleared,
        score: d.score,
        valid_questions: Number(qTotal) || 0,
        correct_count: Number(cTotal) || 0,
        wrong_count: Number(d.wrong_count) || 0,
        host_duration_sec: hostDur,
        evidence: { source: "postMessage:game_finished", run_id: d.run_id || "" },
      });
      if (res && res.session && res.session.session_id) {
        state.gameSession.sessionId = res.session.session_id;
      }
      if (res && res.next_choices && Array.isArray(res.next_choices.items) && res.next_choices.items.length) {
        sandboxChoices = res.next_choices;
        showPostClearPanel(sandboxChoices, null, d.stars);
      }
    } catch (e) { /* ignore */ }
  }
  state.gameFinish.notifyFinish({
    sourceType: isHtmlSandbox ? "html_sandbox" : "builtin",
    gameName: resolveCurrentGameName(d.game_name),
    lessonId: d.lesson_id || meta.id || "",
    template: st.template || (isHtmlSandbox ? "html_sandbox" : (meta.template || null)),
    stageToken: st.token,
    runId: d.run_id || "",
    cleared: d.cleared,
    reason: d.reason,
    score: d.score,
    stars: d.stars,
    totalStars: state.profile ? state.profile.stars : null,
    correctCount: d.correct_count,
    totalCount: d.total_count,
    attempts: d.attempts,
    wrongCount: d.wrong_count,
    hintsUsed: d.hints_used,
    durationSec: d.duration_sec,
    note: d.note || "",
    nextChoices: sandboxChoices,
  });
}
