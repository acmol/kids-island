/** 按需懒加载的平台 SDK 动作执行器（首屏 0 字节开销）。 */

const SUPPORTED_LOCAL_STAGE_OPS = new Set([
  "stage.show",
  "subtitle.speak",
  "stage.act",
  "stage.eval",
  "stage.capture",
  "stars.sync",
  "stage.demo_mode",
]);

function formatApiActionError(e, fallback = "request_failed") {
  const status = e && e.status ? Number(e.status) : 0;
  const rawDetail = e && e.detail && typeof e.detail === "object" && e.detail.detail !== undefined
    ? e.detail.detail
    : (e && e.detail ? e.detail : null);
  const message = (rawDetail && typeof rawDetail === "object" && rawDetail.message)
    ? String(rawDetail.message)
    : ((e && e.message) ? String(e.message) : fallback);
  return {
    ok: false,
    status,
    error: (rawDetail && typeof rawDetail === "object" && rawDetail.error) ? String(rawDetail.error) : message,
    message,
    detail: rawDetail,
  };
}

function normalizeDynamicLessonId(raw) {
  const cleaned = String(raw || "").trim().replace(/[^A-Za-z0-9_-]/g, "-").replace(/^-+/, "").slice(0, 64);
  if (cleaned.length >= 2 && /^[A-Za-z0-9]/.test(cleaned)) return cleaned;
  return `dyn-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function normalizeDomain(state, raw) {
  const d = String(raw || "").trim().toLowerCase();
  if (!d || d === "logic") return "math";
  if (state.domains && state.domains.size > 0 && !state.domains.has(d)) {
    if (d === "language" || d === "reading" || d === "hanzi" || d === "chinese") return "literacy";
    if (d === "code" || d === "ai" || d === "programming") return "coding";
    if (d === "nature" || d === "habit") return "science";
  }
  return d;
}

function syncLessonMetaFromResponse(state, applyCommand, setGameSessionState, resp) {
  if (!resp || typeof resp !== "object") return { meta: null, applied: false, blocked: false };
  const les = resp.lesson && typeof resp.lesson === "object" ? resp.lesson : null;
  const cmd = resp.command && typeof resp.command === "object" ? resp.command : (resp.stage && typeof resp.stage === "object" ? resp.stage : null);
  let meta = null;
  if (les && les.id) {
    meta = {
      id: les.id,
      title: les.title || les.id,
      kind: les.kind || (cmd && cmd.kind) || "template",
      domain: les.domain || "",
      template: les.template || (cmd && cmd.template) || null,
      pack_id: les.pack_id || (state.catalog ? state.catalog.pack_id : null),
    };
    state.lessonsById.set(meta.id, { ...(state.lessonsById.get(meta.id) || {}), ...meta });
  }
  if (setGameSessionState && resp.game_session && typeof resp.game_session === "object") {
    const gs = resp.game_session;
    setGameSessionState({
      sessionId: gs.session_id || null,
      sourceType: gs.source_type || "builtin",
      playMode: gs.play_mode || "normal",
      taintedByAi: !!gs.tainted_by_ai,
      taintReason: gs.taint_reason || "",
      jsInjected: !!gs.js_injected,
      startedAt: Date.now(),
    });
  }
  const evId = Array.isArray(resp.event_ids) && resp.event_ids.length ? resp.event_ids[0] : null;
  let applied = false;
  let blocked = false;
  if (cmd && cmd.op === "stage.show") {
    const res = applyCommand(cmd, evId, meta, state.clientId || null);
    if (res === false) {
      blocked = true;
    } else {
      applied = true;
    }
  }
  return { meta, applied, blocked, lastBlocked: blocked ? (state.lastBlockedStageSwitch || null) : null };
}

export async function runSupaiSdkAction(name, params = {}, ctx = {}) {
  const {
    state,
    dom,
    navigateToLesson,
    isVoiceCallSuppressing,
    applyCommand,
    pollStageEvents,
    setGameSessionState,
    pendingEvalWaiters,
    pendingInteractWaiters,
    renderStageTaintBadge,
    restartCleanChallenge,
    showWelcomeCompanion,
    openLessonDrawer,
    isVoiceSwitchBlocked,
  } = ctx;
  if (!state || !state.profile) return { ok: false, error: "profile_not_ready" };
  const p = params && typeof params === "object" ? params : {};
  const cid = state.clientId || (state.bridge ? state.bridge.getClientId() : null);
  if (name === "open_lesson" || name === "open_level") {
    const lid = String(p.lesson_id || p.id || "").trim();
    if (!lid) return { ok: false, error: "missing_lesson_id" };
    const found = state.lessonsById && state.lessonsById.get(lid);
    if (found) {
      await navigateToLesson(found);
      if ((p.subtitle || p.speak) && !isVoiceCallSuppressing()) {
        state.subtitle.speak({ text: String(p.subtitle || p.speak), mood: "happy" });
      }
      return { ok: true, lesson_id: lid, title: found.title || lid, lesson: { id: found.id, title: found.title, kind: found.kind, domain: found.domain, template: found.template || null } };
    }
    try {
      const resp = await state.api.post("/api/agent/navigate", {
        profile_id: state.profile.id,
        client_id: cid,
        lesson_id: lid,
        pack_id: p.pack_id || null,
        subtitle: p.subtitle || p.speak || null,
      });
      const synced = syncLessonMetaFromResponse(state, applyCommand, setGameSessionState, resp);
      const meta = synced.meta;
      if (synced.blocked) {
        return {
          ok: false,
          applied: false,
          blocked: true,
          error: (synced.lastBlocked && synced.lastBlocked.reason) || "stage_switch_blocked",
          last_blocked: synced.lastBlocked,
          lesson_id: (meta && meta.id) || lid,
          navigated: resp,
        };
      }
      if (!state.sseConnected && !(resp && resp.command)) await pollStageEvents();
      return {
        ok: true,
        applied: synced.applied || !!(resp && resp.event_ids && resp.event_ids.length),
        stage: state.stage ? state.stage.getState().kind : null,
        lesson_id: (meta && meta.id) || lid,
        title: (meta && meta.title) || lid,
        lesson: meta,
        navigated: resp,
      };
    } catch (e) {
      return formatApiActionError(e, "open_lesson_failed");
    }
  }
  if (name === "navigate_stage") {
    try {
      const resp = await state.api.post("/api/agent/navigate", {
        profile_id: state.profile.id,
        client_id: cid,
        lesson_id: p.lesson_id || null,
        pack_id: p.pack_id || null,
        kind: p.kind || null,
        query: p.query || p.q || null,
        template: p.template || null,
        args: p.args && typeof p.args === "object" ? p.args : null,
        scene: p.scene || null,
        media_id: p.media_id || null,
        subtitle: p.subtitle || p.speak || null,
      });
      const synced = syncLessonMetaFromResponse(state, applyCommand, setGameSessionState, resp);
      const meta = synced.meta;
      if (synced.blocked) {
        return {
          ok: false,
          applied: false,
          blocked: true,
          error: (synced.lastBlocked && synced.lastBlocked.reason) || "stage_switch_blocked",
          last_blocked: synced.lastBlocked,
          lesson: meta,
          navigated: resp,
        };
      }
      if (!state.sseConnected && !(resp && resp.command)) await pollStageEvents();
      return {
        ok: true,
        applied: synced.applied || !!(resp && resp.event_ids && resp.event_ids.length),
        stage: state.stage ? state.stage.getState().kind : null,
        lesson_id: (meta && meta.id) || null,
        lesson: meta,
        navigated: resp,
      };
    } catch (e) {
      return formatApiActionError(e, "navigate_stage_failed");
    }
  }
  if (name === "stage_command") {
    if (p.op && typeof p.op === "string") {
      if (!SUPPORTED_LOCAL_STAGE_OPS.has(p.op)) {
        return {
          ok: false,
          error: "unsupported_op",
          op: p.op,
          message: `不支持通过 stage_command 执行 op=${p.op}；发星请调用受控工具 award_stars 或 keep_score_after_js_inject`,
        };
      }
      if (p.op === "stage.show" && p.kind === "html") {
        setGameSessionState({
          sessionId: null,
          sourceType: "ai_custom_game",
          playMode: "normal",
          taintedByAi: true,
          taintReason: "ai_custom_game",
          jsInjected: false,
          startedAt: Date.now(),
        });
        state.api.post(`/api/profiles/${state.profile.id}/game-sessions/start`, {
          source_type: "ai_custom_game",
          lesson_id: p.lesson_id || "",
          title: p.lesson_title || p.caption || "AI 现场小游戏",
          domain: p.domain || "math",
          template: "html",
        }).then((s) => {
          if (s && s.session_id) state.gameSession.sessionId = s.session_id;
        }).catch(() => {});
      }
      applyCommand(p, null, null, cid);
      return { ok: true, applied: p.op };
    }
    try {
      const resp = await state.api.post("/api/agent/command", {
        profile_id: state.profile.id,
        client_id: cid,
        commands: Array.isArray(p.commands) ? p.commands : [p],
      });
      if (!state.sseConnected) await pollStageEvents();
      return { ok: true, queued: resp };
    } catch (e) {
      return formatApiActionError(e, "stage_command_failed");
    }
  }
  if (name === "click_stage_action" || name === "voice_interact") {
    const { runStageInteract } = await import("./voice-stage-bridge.js");
    return await runStageInteract({
      state,
      dom,
      params: p,
      pendingInteractWaiters,
      restartCleanChallenge,
      showWelcomeCompanion,
      openLessonDrawer,
      isVoiceSwitchBlocked,
    });
  }
  if (name === "get_stage_actions") {
    const { mergeInteractiveActions } = await import("./voice-stage-bridge.js");
    return {
      ok: true,
      tainted_by_ai: !!(state.gameSession && state.gameSession.taintedByAi),
      interactive_actions: mergeInteractiveActions(state.stageActions, dom, state),
      stage_context: state.stageContext || {},
    };
  }
  if (name === "stage_eval" || name === "frontend_eval") {
    const { runStageEvalAction } = await import("./stage-eval-action.js");
    return await runStageEvalAction({ state, params: p, pendingEvalWaiters, renderStageTaintBadge });
  }
  if (name === "voice_answer") {
    if (state.stage) {
      state.stage.act("voice_answer", p);
      return { ok: true, forwarded: true };
    }
    return { ok: false, error: "no_stage" };
  }
  if (name === "remix_lesson") {
    try {
      const resp = await state.api.post("/api/agent/remix", {
        profile_id: state.profile.id,
        client_id: cid,
        theme: p.theme || null,
        target: p.target != null ? Number(p.target) : null,
        difficulty: p.difficulty || "normal",
        template: p.template || null,
        args_patch: p.args_patch || p.args || null,
        html: p.html || null,
        subtitle: p.subtitle || p.speak || null,
      });
      if (!state.sseConnected) await pollStageEvents();
      return { ok: true, remixed: resp };
    } catch (e) {
      return formatApiActionError(e, "remix_lesson_failed");
    }
  }
  if (name === "add_level") {
    const lessonId = normalizeDynamicLessonId(p.lesson_id || p.id);
    const navNow = p.navigate_now !== undefined ? !!p.navigate_now : (p.open_now !== undefined ? !!p.open_now : true);
    try {
      const resp = await state.api.post("/api/courses/dynamic/lessons", {
        lesson_id: lessonId,
        pack_id: p.pack_id || (state.catalog ? state.catalog.pack_id : "island"),
        week: p.week != null ? Number(p.week) : 99,
        profile_id: state.profile.id,
        client_id: cid,
        title: String(p.title || "波波新关卡").slice(0, 80),
        kind: p.kind || (p.html ? "html" : "template"),
        domain: normalizeDomain(state, p.domain),
        template: p.template || null,
        args: p.args && typeof p.args === "object" ? p.args : {},
        html: p.html || null,
        subtitle: p.subtitle || p.speak || null,
        hanzi: Array.isArray(p.hanzi) ? p.hanzi : [],
        navigate_now: navNow,
      });
      if (resp && resp.lesson) {
        state.lessonsById.set(resp.lesson.id, { ...(state.lessonsById.get(resp.lesson.id) || {}), ...resp.lesson });
      }
      if (navNow) {
        syncLessonMetaFromResponse(state, applyCommand, setGameSessionState, resp);
        if (!state.sseConnected && !(resp && resp.stage)) await pollStageEvents();
      }
      return { ok: true, lesson_id: resp.lesson_id || lessonId, navigate_now: navNow, created: resp };
    } catch (e) {
      return formatApiActionError(e, "add_level_failed");
    }
  }
  return { ok: false, error: `unknown_action:${name}` };
}
