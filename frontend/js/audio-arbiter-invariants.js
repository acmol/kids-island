/**
 * 小小AI启蒙岛 · 统一音频仲裁与字幕/唤醒状态机硬不变量校验器（目标 #1080 · 八期护栏）
 *
 * 设计定位：
 * - 独立按需 ESM 模块（不被 app.js 首屏静态 import，0 字节首屏回流，严守 V9 160 KB 红线）；
 * - 面向运行时自检、诊断探针与 Playwright E2E 压力回归，对 AudioArbiter + SubtitleTrack +
 *   切关/切麦转移强制校验 8 条不可违背的工程不变量（I1~I8）：
 *     I1_SINGLE_ACTIVE_SPEAKER               — 任意时刻人声并发数 <= 1 且 overlapViolations == 0
 *     I2_PRIORITY_DOMINANCE                  — 活跃声道严格服从 user > ai > local > none 优先级
 *     I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK — voiceCallActive=false 时严禁残留 ai/user/agentSayOnly/deferredPrompt
 *     I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED   — videoPlaying=true 时严禁本地播报或滞留延迟队列
 *     I5_AGENT_SAY_ONLY_CHANNEL_PURITY       — 通话 Agent Say 独占态下字幕来源仅限 none / agent_say
 *     I6_STAGE_SWITCH_ZERO_RESIDUAL          — 切关/回首页转移后严禁残留本地发声、延迟队列、pending 与跨关旧字幕
 *     I7_LOCAL_SPEECH_CONSISTENCY            — localSpeaking 与 localSpeech.speaking 严格同步，静默时 currentText 为空
 *     I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK  — 字幕与 localSpeech 严禁泄露认证令牌或残留 [say]/【say】协议前缀
 */

const SENSITIVE_LEAK_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+)/i;
const RAW_SAY_PREFIX_RE = /(?:^|\n)[ \t]*[\[【]\s*say\s*[\]】]/i;

export const AUDIO_ARBITER_INVARIANTS = Object.freeze([
  "I1_SINGLE_ACTIVE_SPEAKER",
  "I2_PRIORITY_DOMINANCE",
  "I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK",
  "I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED",
  "I5_AGENT_SAY_ONLY_CHANNEL_PURITY",
  "I6_STAGE_SWITCH_ZERO_RESIDUAL",
  "I7_LOCAL_SPEECH_CONSISTENCY",
  "I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK",
]);

function sanitizeSnippet(raw, maxLen = 64) {
  return String(raw || "")
    .replace(SENSITIVE_LEAK_RE, "[已脱敏]")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLen);
}

function expectedPriorityChannel(s) {
  if (s.userSpeaking) return "user";
  if (s.aiSpeaking) return "ai";
  if (s.localSpeaking) return "local";
  return "none";
}

/**
 * 校验给定 AudioArbiter 状态与 SubtitleTrack 状态快照是否满足全部 8 条不变量（I1~I8）。
 *
 * @param {object} arbiterState  AudioArbiter.getState() 返回对象
 * @param {object|null} subtitleState SubtitleTrack.getState() 返回对象（可选）
 * @param {object} ctx 转移上下文，如 { event: "stage_switch", previousLessonText: "..." }
 * @returns {{ ok: boolean, violations: Array<{id: string, message: string, details: object}>, checked: string[] }}
 */
export function evaluateAudioArbiterInvariants(arbiterState, subtitleState = null, ctx = {}) {
  const violations = [];
  const a = arbiterState && typeof arbiterState === "object" ? arbiterState : {};
  const sub = subtitleState && typeof subtitleState === "object" ? subtitleState : null;
  const context = ctx && typeof ctx === "object" ? ctx : {};

  const activeSpeakers = [];
  if (a.userSpeaking) activeSpeakers.push("user");
  if (a.aiSpeaking) activeSpeakers.push("ai");
  if (a.localSpeaking) activeSpeakers.push("local");

  const reportedCount = typeof a.activeSpeakerCount === "number" ? a.activeSpeakerCount : activeSpeakers.length;
  const overlapCount = Number((a.metrics && a.metrics.overlapViolations) || 0);

  // I1: 单一活跃人声源 & 零重叠违例
  if (activeSpeakers.length > 1 || reportedCount > 1 || overlapCount > 0) {
    violations.push({
      id: "I1_SINGLE_ACTIVE_SPEAKER",
      message: `同刻出现多个活跃人声源或历史重叠违例 (active=[${activeSpeakers.join(",")}], reportedCount=${reportedCount}, overlapViolations=${overlapCount})`,
      details: { activeSpeakers, reportedCount, overlapCount },
    });
  }

  // I2: 严格优先级 user > ai > local > none
  const expectedCh = expectedPriorityChannel(a);
  const actualCh = String(a.activeChannel || "none");
  if (actualCh !== expectedCh) {
    violations.push({
      id: "I2_PRIORITY_DOMINANCE",
      message: `活跃声道违背 user > ai > local > none 优先级 (expected=${expectedCh}, actual=${actualCh})`,
      details: { expected: expectedCh, actual: actualCh, activeSpeakers },
    });
  }

  // I3: 通话关闭态严禁残留 AI/用户说话态、Agent Say 锁定或延迟队列
  if (a.voiceCallActive === false) {
    const ghostIssues = [];
    if (a.aiSpeaking) ghostIssues.push("aiSpeaking=true");
    if (a.userSpeaking) ghostIssues.push("userSpeaking=true");
    if (a.hasDeferredPrompt) ghostIssues.push("hasDeferredPrompt=true");
    if (sub && sub.agentSayOnly) ghostIssues.push("subtitle.agentSayOnly=true");
    if (sub && sub.voiceCallActive) ghostIssues.push("subtitle.voiceCallActive=true");
    if (ghostIssues.length > 0) {
      violations.push({
        id: "I3_VOICE_OFF_NO_GHOST_AI_OR_AGENT_LOCK",
        message: `通话关闭态残留幽灵通话状态: ${ghostIssues.join(", ")}`,
        details: { ghostIssues },
      });
    }
  }

  // I4: 视频播放抢占本地人声与延迟队列
  if (a.videoPlaying === true && (a.localSpeaking || a.hasDeferredPrompt)) {
    violations.push({
      id: "I4_VIDEO_PREEMPTS_LOCAL_AND_DEFERRED",
      message: `视频播放期间未彻底压制本地播报或延迟队列 (localSpeaking=${!!a.localSpeaking}, hasDeferredPrompt=${!!a.hasDeferredPrompt})`,
      details: { localSpeaking: !!a.localSpeaking, hasDeferredPrompt: !!a.hasDeferredPrompt },
    });
  }

  // I5: 通话 Agent Say 独占态下字幕通道纯度（防 #950 复发）
  if (sub && (sub.agentSayOnly || (a.voiceCallActive === true && sub.voiceCallActive === true))) {
    const src = String(sub.source || "none");
    if (src !== "none" && src !== "agent_say") {
      violations.push({
        id: "I5_AGENT_SAY_ONLY_CHANNEL_PURITY",
        message: `通话 Agent Say 独占态下出现非法的本地/机器字幕来源 source=${src}`,
        details: { source: src, textPreview: sanitizeSnippet(sub.text) },
      });
    }
  }

  // I6: 切关 / 回首页原子清理不变量（防 #1061 字幕残留与跨关 deferredPrompt 诈尸播报）
  if (context.event === "stage_switch" || context.stageSwitch === true) {
    const residual = [];
    if (a.localSpeaking) residual.push("localSpeaking=true");
    if (a.hasDeferredPrompt) residual.push("hasDeferredPrompt=true");
    if (sub && sub.pending) residual.push("subtitle.pending!=null");
    if (sub && sub.speaking) residual.push("subtitle.speaking=true");
    const prevText = typeof context.previousLessonText === "string" ? context.previousLessonText.trim() : "";
    if (sub && prevText && !sub.agentSayOnly && String(sub.text || "").trim() === prevText) {
      residual.push("subtitle.text==previousLessonText");
    }
    if (residual.length > 0) {
      violations.push({
        id: "I6_STAGE_SWITCH_ZERO_RESIDUAL",
        message: `切关/切舞台后残留旧关音频或字幕状态: ${residual.join(", ")}`,
        details: { residual, textPreview: sub ? sanitizeSnippet(sub.text) : "" },
      });
    }
  }

  // I7: localSpeaking 与 localSpeech 结构体自洽
  const ls = a.localSpeech && typeof a.localSpeech === "object" ? a.localSpeech : null;
  if (ls) {
    if (Boolean(a.localSpeaking) !== Boolean(ls.speaking)) {
      violations.push({
        id: "I7_LOCAL_SPEECH_CONSISTENCY",
        message: `localSpeaking(${!!a.localSpeaking}) 与 localSpeech.speaking(${!!ls.speaking}) 不一致`,
        details: { localSpeaking: !!a.localSpeaking, localSpeechSpeaking: !!ls.speaking },
      });
    } else if (!a.localSpeaking && String(ls.currentText || "").trim() !== "") {
      violations.push({
        id: "I7_LOCAL_SPEECH_CONSISTENCY",
        message: `非播报态下 localSpeech.currentText 未清空`,
        details: { currentTextPreview: sanitizeSnippet(ls.currentText) },
      });
    }
  }

  // I8: 敏感令牌与 [say] 协议前缀零泄露
  const fieldsToInspect = [];
  if (ls) {
    fieldsToInspect.push(["localSpeech.currentText", String(ls.currentText || "")]);
    fieldsToInspect.push(["localSpeech.lastSpokenText", String(ls.lastSpokenText || "")]);
  }
  if (sub) {
    fieldsToInspect.push(["subtitle.text", String(sub.text || "")]);
  }
  const leaks = [];
  for (const [field, val] of fieldsToInspect) {
    if (!val) continue;
    if (SENSITIVE_LEAK_RE.test(val)) {
      leaks.push(`${field}:sensitive_token`);
    }
    if (RAW_SAY_PREFIX_RE.test(val)) {
      leaks.push(`${field}:raw_say_prefix`);
    }
  }
  if (leaks.length > 0) {
    violations.push({
      id: "I8_NO_SENSITIVE_TOKEN_OR_SAY_TAG_LEAK",
      message: `音频/字幕文本检测到敏感凭证或未清洗的 [say] 前缀: ${leaks.join(", ")}`,
      details: { leaks },
    });
  }

  return {
    ok: violations.length === 0,
    violations,
    checked: [...AUDIO_ARBITER_INVARIANTS],
  };
}

/**
 * 严格断言版本：任意一条不变量违例即抛出带结构化 violations 的 Error。
 */
export function assertAudioArbiterInvariants(arbiterState, subtitleState = null, ctx = {}) {
  const res = evaluateAudioArbiterInvariants(arbiterState, subtitleState, ctx);
  if (!res.ok) {
    const summary = res.violations.map((v) => `${v.id}: ${v.message}`).join(" | ");
    const err = new Error(`[audio-arbiter-invariants] ${summary}`);
    err.violations = res.violations;
    throw err;
  }
  return res;
}

/**
 * 轻量级状态机转移审计探针：可无侵入挂载到现有 AudioArbiter / SubtitleTrack，
 * 每次状态转移自动校验 I1~I8 并留痕脱敏诊断轨迹（供线上排查与 E2E 断言 violations===0）。
 */
export function createArbiterTransitionProbe(arbiter, subtitle = null, { maxHistory = 120, onViolation = null } = {}) {
  const history = [];
  const allViolations = [];
  let stepSeq = 0;

  function sample(event = "state_change", ctx = {}) {
    stepSeq += 1;
    const arbState = arbiter && typeof arbiter.getState === "function" ? arbiter.getState() : (arbiter || {});
    const subState = subtitle && typeof subtitle.getState === "function" ? subtitle.getState() : (subtitle || null);
    const res = evaluateAudioArbiterInvariants(arbState, subState, { ...ctx, event });
    const entry = {
      seq: stepSeq,
      event: String(event || "state_change"),
      activeChannel: arbState.activeChannel || "none",
      voiceCallActive: !!arbState.voiceCallActive,
      aiSpeaking: !!arbState.aiSpeaking,
      userSpeaking: !!arbState.userSpeaking,
      localSpeaking: !!arbState.localSpeaking,
      hasDeferredPrompt: !!arbState.hasDeferredPrompt,
      subtitleSource: subState ? String(subState.source || "none") : null,
      ok: res.ok,
      violationIds: res.violations.map((v) => v.id),
    };
    history.push(entry);
    if (history.length > maxHistory) history.shift();
    if (!res.ok) {
      for (const v of res.violations) {
        const rec = { seq: stepSeq, event: entry.event, ...v };
        allViolations.push(rec);
        if (typeof onViolation === "function") {
          try { onViolation(rec, entry); } catch (e) { /* ignore */ }
        }
      }
      console.warn("[kids-island][audio-invariant-violation]", {
        seq: stepSeq,
        event: entry.event,
        violationIds: entry.violationIds,
      });
    }
    return res;
  }

  let wrappedPrevOnStateChange = null;
  if (arbiter && typeof arbiter === "object" && typeof arbiter.onStateChange === "function") {
    wrappedPrevOnStateChange = arbiter.onStateChange;
    arbiter.onStateChange = (st, reason) => {
      try { wrappedPrevOnStateChange(st, reason); } finally { sample(reason || "arbiter_state_change"); }
    };
  }

  return {
    sample,
    assertClean() {
      if (allViolations.length > 0) {
        const summary = allViolations.map((v) => `#${v.seq}(${v.event}) ${v.id}`).join("; ");
        const err = new Error(`[audio-arbiter-probe] detected ${allViolations.length} invariant violation(s): ${summary}`);
        err.violations = [...allViolations];
        throw err;
      }
      return true;
    },
    getSummary() {
      return {
        steps: stepSeq,
        ok: allViolations.length === 0,
        violationCount: allViolations.length,
        violations: [...allViolations],
        history: [...history],
      };
    },
    detach() {
      if (wrappedPrevOnStateChange && arbiter) {
        arbiter.onStateChange = wrappedPrevOnStateChange;
        wrappedPrevOnStateChange = null;
      }
    },
  };
}
