/** 按需懒加载（首屏 0 字节开销）：
 * 1. 全站壳层可交互动作扫描与合并（严格脱敏家长私密层）；
 * 2. 纯语音游玩通用点击路由器（沙箱模板内按钮 + 壳层导航/通关 3 选 1 推荐关，绝不触发 tainted_by_ai）；
 * 3. 与后端 eval_safety.py 对齐的严格保守只读 JS 判定（防 supai:agent-js-injected / stage_eval 只读误伤计分）。
 */

const JS_TOKEN_RE = /(\/\/[^\n]*|\/\*[\s\S]*?\*\/|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)/g;
const FORBIDDEN_JS_RES = [
  /\.\s*(?:appendChild|append|prepend|insertBefore|insertAdjacentHTML|insertAdjacentElement|insertAdjacentText|replaceChild|replaceChildren|replaceWith|removeChild|remove|setAttribute|setAttributeNS|removeAttribute|toggleAttribute|setProperty|removeProperty|animate|scrollIntoView|write|writeln)\s*\(/,
  /\.\s*(?:createElement|createElementNS|createTextNode|createDocumentFragment|importNode|adoptNode)\s*\(/,
  /\bclassList\s*\.\s*(?:add|remove|toggle|replace)\s*\(/,
  /\.\s*(?:click|dispatchEvent|submit|reset|focus|blur|select|showModal|close)\s*\(/,
  /\b(?:KidsGame|StageBridge\s*\.\s*(?:emit|onAct|init)|Kit\s*\.\s*(?:emit|say|flash|confetti|speak|bobo|progress|theme|chrome|sfx|tone|later|clearTimers))\b/,
  /\b(?:postMessage|fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|open)\s*\(/,
  /\b(?:eval|Function|setTimeout|setInterval|requestAnimationFrame|queueMicrotask|importScripts)\s*\(/,
  /\b(?:localStorage|sessionStorage|indexedDB|cookie|history|location)\b/,
  /\b(?:Object\s*\.\s*(?:assign|defineProperty|defineProperties|setPrototypeOf)|Reflect\s*\.\s*(?:set|deleteProperty|defineProperty)|delete\s+[A-Za-z_$])/,
  /\.\s*(?:push|pop|splice|shift|unshift|sort|reverse|fill|copyWithin|set|clear)\s*\(/,
  /\]\s*\(/,
  /\+\+|--/,
  /(?:\+=|-=|\*=|\/=|%=|\*\*=|<<=|>>=|>>>=|&=|\^=|\|=|&&=|\|\|=|\?\?=)/,
];
const LOCAL_DECL_ASSIGN_RE = /\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=(?!=)/g;
const BARE_ASSIGN_RE = /(?<![=!<>])=(?![=>])/;

export function isReadonlyJsSnippet(code) {
  const raw = typeof code === "string" ? code.trim() : "";
  if (!raw) return false;
  const stripped = raw.replace(JS_TOKEN_RE, (m) => {
    if (m.startsWith("//") || m.startsWith("/*")) return " ";
    if (m.startsWith("`")) return m.includes("${") ? m : '""';
    return '""';
  });
  for (const re of FORBIDDEN_JS_RES) {
    if (re.test(stripped)) return false;
  }
  const withoutLocalDecl = stripped.replace(LOCAL_DECL_ASSIGN_RE, "var __decl__ ");
  if (BARE_ASSIGN_RE.test(withoutLocalDecl)) return false;
  return true;
}

export function isReadonlyHostInjectEvent(detail) {
  if (!detail || typeof detail !== "object") return false;
  const code = typeof detail.code === "string"
    ? detail.code
    : (typeof detail.script === "string" ? detail.script : "");
  if (detail.readonly === true || detail.mode === "readonly") {
    return code ? isReadonlyJsSnippet(code) : true;
  }
  if (code) {
    return isReadonlyJsSnippet(code);
  }
  return false;
}

function normText(raw) {
  return String(raw || "")
    .toLowerCase()
    .replace(/[０-９]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xFEE0))
    .replace(/[\s，。！？、,.!?;:：；"'“”‘’（）()\[\]【】~～\-—_+]/g, "");
}

function isParentPrivate(state) {
  const layer = state && state.openLayer;
  return layer === "parent-lock-layer" || layer === "parent-layer" || layer === "parent_private";
}

function isVisibleNode(el) {
  if (!el || el.hidden) return false;
  const r = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
  return !!(r && r.width > 1 && r.height > 1);
}

export function collectShellActions(dom, state) {
  if (isParentPrivate(state)) return [];
  const actions = [];
  const push = (item, el = null) => {
    if (actions.length >= 14) return;
    actions.push({ item: { ...item, scope: "shell", disabled: !!(el && el.disabled) }, el });
  };

  // 1. 护眼休息继续按钮
  if (dom && dom.restLayer && !dom.restLayer.hidden && isVisibleNode(dom.restContinue)) {
    push({
      action_id: "shell:rest_continue",
      label: "休息好了继续玩",
      role: "primary",
      keywords: ["继续玩", "休息好了", "继续", "返回游戏"],
      testid: "rest-continue",
    }, dom.restContinue);
    return actions;
  }

  // 2. 通关后 3 选 1 推荐面板
  if (dom && dom.questNextBanner && !dom.questNextBanner.hidden) {
    const cards = dom.questNextBanner.querySelectorAll("button,[role=button]");
    let cardIdx = 0;
    cards.forEach((btn) => {
      if (!isVisibleNode(btn)) return;
      const lbl = (btn.innerText || btn.textContent || btn.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 36);
      if (!lbl) return;
      const tid = btn.getAttribute("data-testid") || "";
      const kws = [];
      if (tid.includes("next") || lbl.includes("下一关") || cardIdx === 0) kws.push("下一关", "下一个游戏", "继续挑战");
      kws.push(`第${cardIdx + 1}个`, `选第${cardIdx + 1}个`);
      push({
        action_id: tid ? `shell:${tid}` : `shell:post_clear_${cardIdx}`,
        label: lbl,
        role: cardIdx < 3 ? "option" : "nav",
        keywords: kws,
        testid: tid || undefined,
      }, btn);
      cardIdx += 1;
    });
  }

  // 3. 首页伙伴态快捷卡 / 每日任务卡
  const stageKind = state && state.stage ? state.stage.getState().kind : "companion";
  if (stageKind === "companion" && dom && dom.stageView) {
    const quickCards = dom.stageView.querySelectorAll('[data-testid="quick-play-card"],[data-testid="daily-quest-card"],[data-testid="quick-open-lessons"]');
    let qIdx = 0;
    quickCards.forEach((btn) => {
      if (!isVisibleNode(btn)) return;
      const lbl = (btn.innerText || btn.textContent || "").replace(/\s+/g, " ").trim().slice(0, 36);
      if (!lbl) return;
      const tid = btn.getAttribute("data-testid") || "";
      const lid = btn.dataset ? (btn.dataset.lessonId || "") : "";
      push({
        action_id: lid ? `shell:lesson:${lid}` : `shell:${tid || "quick"}:${qIdx}`,
        label: lbl,
        role: tid === "quick-open-lessons" ? "nav" : "option",
        keywords: tid === "quick-open-lessons" ? ["全部课程", "选课", "看课程"] : [`第${qIdx + 1}个`, "开始玩"],
        testid: tid || undefined,
      }, btn);
      qIdx += 1;
    });
  }

  // 4. 高频全局导航动作（重玩 / 回首页 / 选课）
  if (stageKind === "template" && state && state.currentLesson && state.currentLesson.id) {
    push({
      action_id: "shell:replay",
      label: "再玩一次",
      role: "nav",
      keywords: ["重玩", "再玩一遍", "重新开始", "再来一局"],
    }, null);
  }
  if (dom && dom.btnHome && isVisibleNode(dom.btnHome)) {
    push({
      action_id: "shell:home",
      label: "回首页",
      role: "nav",
      keywords: ["返回首页", "回家", "回到首页", "回主界面"],
      testid: "btn-home",
    }, dom.btnHome);
  }
  if (dom && dom.btnLessons && isVisibleNode(dom.btnLessons)) {
    push({
      action_id: "shell:lessons",
      label: "选课",
      role: "nav",
      keywords: ["打开选课", "换个游戏", "挑游戏", "课程列表"],
      testid: "open-lessons",
    }, dom.btnLessons);
  }
  return actions;
}

export function mergeInteractiveActions(stageActions, dom, state) {
  if (isParentPrivate(state)) return [];
  const sList = Array.isArray(stageActions) ? stageActions.slice(0, 22) : [];
  const shellEntries = collectShellActions(dom, state).map((e) => e.item);
  const out = [...sList];
  const seen = new Set(out.map((a) => String(a && a.action_id || "")));
  for (const sh of shellEntries) {
    if (out.length >= 28) break;
    if (!seen.has(sh.action_id)) {
      seen.add(sh.action_id);
      out.push(sh);
    }
  }
  return out;
}

function matchShellEntry(shellEntries, params) {
  const aid = typeof params.action_id === "string" ? params.action_id.trim().toLowerCase() : "";
  if (aid) {
    const exact = shellEntries.find((e) => e.item.action_id.toLowerCase() === aid || (e.item.testid && e.item.testid.toLowerCase() === aid));
    if (exact) return { entry: exact, score: 100 };
  }
  const qRaw = String(params.label || params.query || "").trim();
  if (!qRaw) return null;
  const nq = normText(qRaw);
  if (!nq) return null;
  let best = null;
  for (const e of shellEntries) {
    if (e.item.disabled) continue;
    const nl = normText(e.item.label);
    let score = 0;
    if (nl && nq === nl) score = 100;
    else if ((e.item.keywords || []).some((k) => normText(k) === nq)) score = 96;
    else if (nl && nq.length >= 2 && (nl.includes(nq) || nq.includes(nl))) score = 86;
    else if ((e.item.keywords || []).some((k) => { const nk = normText(k); return nk.length >= 2 && nq.length >= 2 && (nk.includes(nq) || nq.includes(nk)); })) score = 82;
    if (score >= 82 && (!best || score > best.score)) {
      best = { entry: e, score };
    }
  }
  return best;
}

async function execShellEntry(entry, helpers) {
  const { item, el } = entry;
  try {
    if (item.action_id === "shell:replay") {
      if (helpers.restartCleanChallenge) await helpers.restartCleanChallenge();
    } else if (el && typeof el.click === "function") {
      el.click();
    } else if (item.action_id === "shell:home" && helpers.showWelcomeCompanion) {
      helpers.showWelcomeCompanion();
    } else if (item.action_id === "shell:lessons" && helpers.openLessonDrawer) {
      helpers.openLessonDrawer();
    } else {
      return { ok: false, matched: false, scope: "shell", error: "shell_target_unavailable" };
    }
    return {
      ok: true,
      ack: true,
      matched: true,
      ambiguous: false,
      scope: "shell",
      matched_action: item,
      clicked_label: item.label,
    };
  } catch (err) {
    return { ok: false, matched: false, scope: "shell", error: String((err && err.message) || err) };
  }
}

export async function runStageInteract({
  state,
  dom,
  params = {},
  pendingInteractWaiters,
  restartCleanChallenge,
  showWelcomeCompanion,
  openLessonDrawer,
  requestId = "",
}) {
  if (isParentPrivate(state)) {
    return { ok: false, ack: false, matched: false, error: "parent_private_blocked", message: "家长私密页面禁止语音代点" };
  }
  const p = params && typeof params === "object" ? params : {};
  const aid = typeof p.action_id === "string" ? p.action_id.trim() : "";
  const label = typeof p.label === "string" ? p.label.trim() : "";
  const query = typeof p.query === "string" ? p.query.trim() : "";
  const index = p.index != null ? Number(p.index) : null;
  if (!aid && !label && !query && !(Number.isFinite(index) && index >= 1)) {
    return { ok: false, ack: false, matched: false, error: "missing_interact_target" };
  }

  const shellEntries = collectShellActions(dom, state);
  const helpers = { restartCleanChallenge, showWelcomeCompanion, openLessonDrawer };

  // 1. 显式指定 shell:* 或当前无互动沙箱 iframe（如首页/通关 3 选 1/休息页）直接走壳层执行
  const hasSandbox = !!(state && state.stage && state.stage.iframe && state.stage.iframe.contentWindow);
  const explicitShell = aid.toLowerCase().startsWith("shell:");
  if (explicitShell || !hasSandbox) {
    const shellHit = matchShellEntry(shellEntries, p);
    if (shellHit) {
      const res = await execShellEntry(shellHit.entry, helpers);
      const nextActions = mergeInteractiveActions(state.stageActions, dom, state);
      return { ...res, request_id: requestId || undefined, next_actions: nextActions, stage_context: state.stageContext || {} };
    }
    if (!hasSandbox) {
      return {
        ok: false,
        ack: false,
        matched: false,
        ambiguous: false,
        scope: "shell",
        candidates: shellEntries.slice(0, 6).map((e) => e.item),
        error: "no_matching_action",
      };
    }
  }

  // 2. 优先把交互交给沙箱舞台内引擎（保留全部真实按钮动效、音效、判分与零污染记分）
  const reqId = requestId || `act-sdk-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
  const waitMs = Math.max(300, Math.min(5000, Number(p.wait_ms || p.timeout_ms || 2500) || 2500));
  const sandboxResult = await new Promise((resolve) => {
    const timer = setTimeout(() => {
      pendingInteractWaiters.delete(reqId);
      resolve({ ok: false, matched: false, timed_out: true, error: "interact_timeout" });
    }, waitMs);
    pendingInteractWaiters.set(reqId, (ev) => {
      clearTimeout(timer);
      pendingInteractWaiters.delete(reqId);
      resolve(ev || { ok: false, matched: false, error: "empty_result" });
    });
    const sent = state.stage.interactInSandbox(reqId, { action_id: aid || null, label: label || null, query: query || null, index });
    if (!sent.sent) {
      const fn = pendingInteractWaiters.get(reqId);
      if (fn) fn({ ok: false, matched: false, error: sent.error || "sandbox_unavailable" });
    }
  });

  if (sandboxResult && sandboxResult.matched) {
    const mergedNext = mergeInteractiveActions(sandboxResult.next_actions || state.stageActions, dom, state);
    return {
      ok: !!sandboxResult.ok,
      ack: !!(sandboxResult.ok && sandboxResult.matched),
      matched: true,
      ambiguous: false,
      scope: "stage",
      request_id: reqId,
      matched_action: sandboxResult.matched_action || null,
      clicked_label: sandboxResult.clicked_label || (sandboxResult.matched_action && sandboxResult.matched_action.label) || null,
      next_actions: mergedNext,
      stage_context: sandboxResult.stage_context || state.stageContext || {},
      tainted_by_ai: !!(state.gameSession && state.gameSession.taintedByAi),
    };
  }

  // 3. 若沙箱内未歧义且未命中，回退检查壳层高频按钮（例如在游戏内口头说「回首页」「再玩一次」「下一关」）
  if (!sandboxResult || !sandboxResult.ambiguous) {
    const shellHit = matchShellEntry(shellEntries, p);
    if (shellHit) {
      const res = await execShellEntry(shellHit.entry, helpers);
      const nextActions = mergeInteractiveActions(state.stageActions, dom, state);
      return { ...res, request_id: reqId, next_actions: nextActions, stage_context: state.stageContext || {}, tainted_by_ai: !!(state.gameSession && state.gameSession.taintedByAi) };
    }
  }

  const allCandidates = [
    ...((sandboxResult && Array.isArray(sandboxResult.candidates)) ? sandboxResult.candidates : []),
    ...shellEntries.slice(0, 3).map((e) => e.item),
  ].slice(0, 8);
  return {
    ok: false,
    ack: false,
    matched: false,
    ambiguous: !!(sandboxResult && sandboxResult.ambiguous),
    scope: (sandboxResult && sandboxResult.scope) || "stage",
    request_id: reqId,
    candidates: allCandidates,
    next_actions: mergeInteractiveActions((sandboxResult && sandboxResult.next_actions) || state.stageActions, dom, state),
    stage_context: (sandboxResult && sandboxResult.stage_context) || state.stageContext || {},
    error: (sandboxResult && sandboxResult.error) || "no_matching_action",
    tainted_by_ai: !!(state.gameSession && state.gameSession.taintedByAi),
  };
}
