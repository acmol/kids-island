/** 按需懒加载：处理站点助手经 site_agent_control(kind="action", action="stage_eval") 发起的沙箱 JS 查看/改画请求。
 * 目标 #987：严格区分只读探查（绝不污染计分）与写操作改画（温和角标 + 默认清零安全阀）。
 */
import { isReadonlyJsSnippet } from "./voice-stage-bridge.js";

export async function runStageEvalAction({ state, params, pendingEvalWaiters, renderStageTaintBadge }) {
  const p = params && typeof params === "object" ? params : {};
  const code = typeof p.code === "string" ? p.code : "";
  if (!code.trim() || code.length > 16000) {
    return { ok: false, ack: false, error: "invalid_eval_code", message: "code 必须为 1~16000 字符的 JS 代码" };
  }
  if (!state.stage) {
    return { ok: false, ack: false, error: "no_stage" };
  }
  const reqReadonly = typeof p.readonly === "boolean" ? p.readonly : null;
  const staticReadonly = isReadonlyJsSnippet(code);
  if (reqReadonly === true && !staticReadonly) {
    return {
      ok: false,
      ack: false,
      error: "readonly_violation",
      message: "声明为只读探查的代码包含写操作或副作用；请改用 get_stage_state 看按钮或 click_stage_action 代点按钮",
    };
  }
  const isReadonly = reqReadonly === false ? false : staticReadonly;
  const reqId = `eval-sdk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

  if (!isReadonly) {
    state.gameSession.taintedByAi = true;
    state.gameSession.jsInjected = true;
    if (state.gameSession.playMode !== "demo") {
      state.gameSession.taintReason = "sandbox_js_injected";
    }
    renderStageTaintBadge({ customText: "波波魔法改题中 · 自由玩耍模式" });
    state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, {
      session_id: state.gameSession.sessionId || null,
      taint_reason: "sandbox_js_injected",
      detail: "stage.eval:sdk_action",
    }).then((s) => {
      if (s && s.session && s.session.session_id) state.gameSession.sessionId = s.session.session_id;
    }).catch(() => {});
  }

  const startedAt = Date.now();
  const stageSnap = typeof state.stage.getState === "function" ? state.stage.getState() : {};
  const diag = {
    client_id: state.clientId || null,
    stage_kind: stageSnap.kind || null,
    template: stageSnap.template || null,
    lesson_id: state.currentLesson ? state.currentLesson.id : null,
  };
  const waitMs = Math.max(300, Math.min(5000, Number(p.timeout_ms || p.wait_ms || 3000) || 3000));
  const waiter = new Promise((resolve) => {
    const timer = setTimeout(() => {
      pendingEvalWaiters.delete(reqId);
      resolve({
        ok: false,
        ack: false,
        request_id: reqId,
        readonly: isReadonly,
        timed_out: true,
        elapsed_ms: Date.now() - startedAt,
        failure_reason: "eval_timeout",
        error: "eval_timeout",
        ...diag,
      });
    }, waitMs);
    pendingEvalWaiters.set(reqId, (ev) => {
      clearTimeout(timer);
      pendingEvalWaiters.delete(reqId);
      if (isReadonly && ev && ev.dom_mutated) {
        state.gameSession.taintedByAi = true;
        state.gameSession.jsInjected = true;
        if (state.gameSession.playMode !== "demo") state.gameSession.taintReason = "sandbox_js_injected";
        renderStageTaintBadge({ customText: "波波魔法改题中 · 自由玩耍模式" });
        if (state.profile && state.api && typeof state.api.post === "function") {
          state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, {
            session_id: state.gameSession.sessionId || null,
            taint_reason: "sandbox_js_injected",
            detail: "stage.eval:readonly_dom_mutated",
          }).catch(() => {});
        }
      }
      const ok = !!(ev && ev.ok);
      const errText = (ev && ev.error) || null;
      const errStr = String(errText || "");
      const failureReason = ok
        ? null
        : (errStr.includes("stage_changed")
          ? "stage_changed"
          : (errStr.includes("沙箱") ? "sandbox_unavailable" : "eval_error"));
      resolve({
        ok,
        ack: ok,
        request_id: reqId,
        readonly: isReadonly && !(ev && ev.dom_mutated),
        timed_out: false,
        elapsed_ms: Date.now() - startedAt,
        failure_reason: failureReason,
        result: ev.result === undefined ? null : ev.result,
        error: errText,
        ...diag,
      });
    });
  });
  const sent = state.stage.evalInSandbox(reqId, code, isReadonly);
  if (!sent.sent) {
    const fn = pendingEvalWaiters.get(reqId);
    if (fn) fn({ ok: false, result: null, error: sent.error || "沙箱不可用" });
  }
  return await waiter;
}
