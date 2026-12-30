/** 按需懒加载：处理站点助手经 site_agent_control(kind="action", action="stage_eval") 发起的沙箱 JS 查看/改画请求。
 * 目标 #987：严格区分只读探查（绝不污染计分）与写操作改画（温和角标 + 默认清零安全阀）。
 */
import { inspectReadonlyJsSnippet } from "./voice-stage-bridge.js";

const KEEP_SCORE_HINT_TEXT =
  "【计星安全阀提醒】本次 stage_eval 写操作已默认暂停本局计星（tainted_by_ai=true）。"
  + "①若本次仅为纯样式/排版/可读性修复或未降难、未替答的无损辅助且由孩子独立答题，"
  + "无需等孩子开口请求，请立即在当前关通关或切关前主动调用 keep_score_after_js_inject（传 keep_score=1..3、reason 与 JS 注入专属 ack）"
  + "恢复孩子获得星星的资格并温和告知用户（通关前调用可预开启保分资格，通关自动结星；通关后切关前调用立即补发）；"
  + "②若本次属于改题/降难/替答，严禁保分，请立即提前告知孩子和家长本局不计星。";

const AUTO_PURE_STYLE_HINT_TEXT =
  "本次仅为纯画面样式/排版调整，系统已自动预开启本局保分资格（无需孩子开口请求），"
  + "待孩子独立通关时将按真实成绩与防刷星规则自动发放星星。";

const DEMO_NO_KEEP_HINT_TEXT =
  "当前为 AI 演示/代玩模式（play_mode=demo），本局单向锁定不计星，严禁保分；示范后请引导点「轮到我来试试！」重新挑战赢星星。";

const TAINT_BADGE_UNKEPT_TEXT = "波波魔法改题中 · 这局先不计星星（只调画面可让波波留住星星）";
const TAINT_BADGE_PURE_STYLE_TEXT = "波波调好画面啦 · 独立通关正常赢星星";

function buildTaintFields(state, didTaint, taintResp = null) {
  const gs = (state && state.gameSession) || {};
  const isDemo = gs.playMode === "demo" || gs.taintReason === "ai_demo";
  const tainted = didTaint || !!gs.taintedByAi;
  const keepAvailable = !isDemo && didTaint;
  const armed = !!(
    !isDemo
    && ((taintResp && taintResp.keep_score_armed) || gs.keepScoreArmed)
  );
  const autoPure = !!(
    !isDemo
    && ((taintResp && taintResp.auto_pure_style_keep_score) || gs.autoPureStyleKeepScore)
  );
  const serverHint = taintResp && typeof taintResp.keep_score_hint === "string" ? taintResp.keep_score_hint : null;
  return {
    tainted_by_ai: tainted,
    score_tainted: tainted && !gs.keepScoreApplied,
    taint_reason: gs.taintReason || (didTaint ? "sandbox_js_injected" : ""),
    game_session_id: gs.sessionId || null,
    keep_score_available: keepAvailable,
    keep_score_armed: armed,
    auto_pure_style_keep_score: autoPure,
    keep_score_tool: "keep_score_after_js_inject",
    keep_score_hint: didTaint
      ? (serverHint || (isDemo ? DEMO_NO_KEEP_HINT_TEXT : (autoPure ? AUTO_PURE_STYLE_HINT_TEXT : KEEP_SCORE_HINT_TEXT)))
      : null,
  };
}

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
  const safetyCheck = inspectReadonlyJsSnippet(code);
  const staticReadonly = safetyCheck.readonly;
  if (reqReadonly === true && !staticReadonly) {
    const hitParts = (safetyCheck.matches || []).slice(0, 3).map((m) => `${m.rule}: \`${m.token}\``);
    const hitHint = hitParts.length ? `（命中 ${hitParts.join("; ")}）` : "";
    return {
      ok: false,
      ack: false,
      error: "readonly_violation",
      matched_rule: safetyCheck.matched_rule,
      matched_token: safetyCheck.matched_token,
      reasons: safetyCheck.reasons,
      matches: safetyCheck.matches,
      message: `声明为只读探查的代码包含写操作或副作用${hitHint}；请根据命中片段修正，或改用 get_stage_state 看按钮 / click_stage_action 代点按钮`,
    };
  }
  const isReadonly = reqReadonly === false ? false : staticReadonly;
  const reqId = `eval-sdk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

  let taintPromise = null;
  let taintResp = null;
  if (!isReadonly) {
    state.gameSession.taintedByAi = true;
    state.gameSession.jsInjected = true;
    state.gameSession.keepScoreArmed = false;
    state.gameSession.autoPureStyleKeepScore = false;
    if (state.gameSession.playMode !== "demo") {
      state.gameSession.taintReason = "sandbox_js_injected";
    }
    const looksLikePureStyle = /\.style\b|classList\.(?:add|remove|toggle)|<style|createElement\s*\(\s*["']style["']\s*\)/.test(code)
      && !/\b(?:textContent|innerText|innerHTML|dataset|value|click|dispatchEvent|StageBridge|postMessage|remove\s*\()/.test(code);
    if (!looksLikePureStyle) {
      renderStageTaintBadge({ customText: TAINT_BADGE_UNKEPT_TEXT });
    }
    taintPromise = state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, {
      session_id: state.gameSession.sessionId || null,
      taint_reason: "sandbox_js_injected",
      detail: "stage.eval:sdk_action",
      code,
    }).then((s) => {
      taintResp = s || null;
      if (s && s.session && s.session.session_id) state.gameSession.sessionId = s.session.session_id;
      if (s && s.keep_score_armed && state.gameSession.playMode !== "demo") {
        state.gameSession.keepScoreArmed = true;
        state.gameSession.autoPureStyleKeepScore = !!s.auto_pure_style_keep_score;
        renderStageTaintBadge({ keepScored: true, customText: TAINT_BADGE_PURE_STYLE_TEXT });
      } else if (looksLikePureStyle) {
        renderStageTaintBadge({ customText: TAINT_BADGE_UNKEPT_TEXT });
      }
      return s;
    }).catch(() => {
      if (looksLikePureStyle) renderStageTaintBadge({ customText: TAINT_BADGE_UNKEPT_TEXT });
      return null;
    });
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
        ...buildTaintFields(state, !isReadonly, taintResp),
      });
    }, waitMs);
    pendingEvalWaiters.set(reqId, async (ev) => {
      clearTimeout(timer);
      pendingEvalWaiters.delete(reqId);
      const runtimeMutated = !!(isReadonly && ev && ev.dom_mutated);
      if (runtimeMutated) {
        state.gameSession.taintedByAi = true;
        state.gameSession.jsInjected = true;
        state.gameSession.keepScoreArmed = false;
        state.gameSession.autoPureStyleKeepScore = false;
        if (state.gameSession.playMode !== "demo") state.gameSession.taintReason = "sandbox_js_injected";
        renderStageTaintBadge({ customText: TAINT_BADGE_UNKEPT_TEXT });
        if (state.profile && state.api && typeof state.api.post === "function") {
          taintPromise = state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, {
            session_id: state.gameSession.sessionId || null,
            taint_reason: "sandbox_js_injected",
            detail: "stage.eval:readonly_dom_mutated",
          }).then((s) => {
            taintResp = s || null;
            if (s && s.session && s.session.session_id) state.gameSession.sessionId = s.session.session_id;
            return s;
          }).catch(() => null);
        }
      }
      if (taintPromise) {
        await Promise.race([taintPromise, new Promise((r) => setTimeout(r, 1200))]);
      }
      const didTaint = !isReadonly || runtimeMutated;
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
        ...buildTaintFields(state, didTaint, taintResp),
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
