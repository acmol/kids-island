/** 按需懒加载：处理站点助手经 site_agent_control(kind="action", action="stage_eval") 发起的沙箱 JS 查看/改画请求。 */
export async function runStageEvalAction({ state, params, pendingEvalWaiters, renderStageTaintBadge }) {
  const p = params && typeof params === "object" ? params : {};
  const code = typeof p.code === "string" ? p.code : "";
  if (!code.trim() || code.length > 16000) {
    return { ok: false, ack: false, error: "invalid_eval_code", message: "code 必须为 1~16000 字符的 JS 代码" };
  }
  if (!state.stage) {
    return { ok: false, ack: false, error: "no_stage" };
  }
  const reqId = `eval-sdk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  state.gameSession.taintedByAi = true;
  state.gameSession.jsInjected = true;
  if (state.gameSession.playMode !== "demo") {
    state.gameSession.taintReason = "sandbox_js_injected";
  }
  renderStageTaintBadge({ customText: "波波协助/注入中 · 本局默认不计星" });
  state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, {
    session_id: state.gameSession.sessionId || null,
    taint_reason: "sandbox_js_injected",
    detail: "stage.eval:sdk_action",
  }).then((s) => {
    if (s && s.session && s.session.session_id) state.gameSession.sessionId = s.session.session_id;
  }).catch(() => {});
  const waitMs = Math.max(300, Math.min(5000, Number(p.timeout_ms || p.wait_ms || 3000) || 3000));
  const waiter = new Promise((resolve) => {
    const timer = setTimeout(() => {
      pendingEvalWaiters.delete(reqId);
      resolve({ ok: false, ack: false, request_id: reqId, timed_out: true, error: "eval_timeout" });
    }, waitMs);
    pendingEvalWaiters.set(reqId, (ev) => {
      clearTimeout(timer);
      pendingEvalWaiters.delete(reqId);
      resolve({
        ok: !!ev.ok,
        ack: !!ev.ok,
        request_id: reqId,
        result: ev.result === undefined ? null : ev.result,
        error: ev.error || null,
      });
    });
  });
  const sent = state.stage.evalInSandbox(reqId, code);
  if (!sent.sent) {
    const fn = pendingEvalWaiters.get(reqId);
    if (fn) fn({ ok: false, result: null, error: sent.error || "沙箱不可用" });
  }
  return await waiter;
}
