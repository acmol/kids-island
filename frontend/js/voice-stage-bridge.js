/** 按需懒加载（首屏 0 字节开销）：
 * 1. 全站壳层可交互动作扫描与合并（严格脱敏家长私密层）；
 * 2. 纯语音游玩通用点击路由器（沙箱模板内按钮 + 壳层导航/通关 3 选 1 推荐关，绝不触发 tainted_by_ai）；
 * 3. 与后端 eval_safety.py 对齐的严格保守只读 JS 判定（防 supai:agent-js-injected / stage_eval 只读误伤计分）。
 */

const ASSIGN_OP_LOOKAHEAD = "(?:=(?![=>])|\\+\\+|--|(?:[+\\-*/%&|^]|<<|>>|>>>|\\*\\*|&&|\\|\\||\\?\\?)=)";
const FORBIDDEN_JS_RULES = [
  ["dom_mutation_method", /\.\s*(?:appendChild|append|prepend|insertBefore|insertAdjacentHTML|insertAdjacentElement|insertAdjacentText|replaceChild|replaceChildren|replaceWith|removeChild|remove|setAttribute|setAttributeNS|removeAttribute|toggleAttribute|setProperty|removeProperty|animate|scrollIntoView|write|writeln)\s*\(/g],
  ["dom_creation_method", /\.\s*(?:createElement|createElementNS|createTextNode|createDocumentFragment|importNode|adoptNode)\s*\(/g],
  ["classlist_mutation", /\bclassList\s*\.\s*(?:add|remove|toggle|replace)\s*\(/g],
  ["dom_event_trigger", /\.\s*(?:click|dispatchEvent|submit|reset|focus|blur|select|showModal|close)\s*\(/g],
  ["game_or_bridge_write", /\b(?:KidsGame|StageBridge\s*\.\s*(?:emit|onAct|init)|Kit\s*\.\s*(?:emit|say|flash|confetti|speak|bobo|progress|theme|chrome|sfx|tone|later|clearTimers))\b/g],
  ["storage_write", /\.\s*(?:setItem|removeItem|deleteDatabase)\s*\(|\bindexedDB(?:\s*\.\s*[\w$]+\s*\(?)?|(?:\bdocument\s*\.\s*)?\bcookie\b(?:\s*(?:=(?![=>])|[+\-*/%&|^]=))?/g],
  ["messaging_or_network", /\b(?:postMessage|fetch|sendBeacon|open)\s*\(|\b(?:XMLHttpRequest|WebSocket|EventSource)\b/g],
  ["dynamic_exec_or_timer", /\b(?:eval|Function|setTimeout|setInterval|requestAnimationFrame|queueMicrotask|importScripts)\s*\(/g],
  ["navigation_mutation", /\.\s*(?:pushState|replaceState|reload)\s*\(/g],
  ["object_or_collection_mutation", /\b(?:Object\s*\.\s*(?:assign|defineProperty|defineProperties|setPrototypeOf)|Reflect\s*\.\s*(?:set|deleteProperty|defineProperty)|delete\s+[A-Za-z_$])/g],
  ["array_or_map_mutator", /\.\s*(?:push|pop|splice|shift|unshift|sort|reverse|fill|copyWithin|set|clear)\s*\(/g],
  ["computed_member_call", /[\w$.\[\]"\s+]{0,24}\]\s*\(/g],
  ["increment_decrement", /(?:[\w$.]{0,24}\s*)?(?:\+\+|--)(?:\s*[\w$.]{0,24})?/g],
  ["compound_assignment", /(?:[\w$.]{0,32}\s*)?(?:\+=|-=|\*=|\/=|%=|\*\*=|<<=|>>=|>>>=|&=|\^=|\|=|&&=|\|\|=|\?\?=)/g],
];
const GUARDED_JS_OBJECTS = [
  [
    "navigation_mutation",
    /\blocation\b/g,
    new RegExp(`^\\s*(?:\\?\\.|\\.)\\s*(?:href|pathname|search|hash|origin|protocol|host|hostname|port)\\b(?!\\s*${ASSIGN_OP_LOOKAHEAD})`),
  ],
  [
    "navigation_mutation",
    /\bhistory\b/g,
    new RegExp(`^\\s*(?:\\?\\.|\\.)\\s*(?:length|state|scrollRestoration)\\b(?!\\s*${ASSIGN_OP_LOOKAHEAD})`),
  ],
  [
    "storage_write",
    /\b(?:localStorage|sessionStorage)\b/g,
    new RegExp(`^\\s*(?:\\?\\.|\\.)\\s*(?:(?:getItem|key)\\s*\\(|length\\b(?!\\s*${ASSIGN_OP_LOOKAHEAD}))`),
  ],
];
const GUARDED_SNIPPET_TAIL_RE = /^\s*(?:(?:\?\.|\.)\s*[\w$]+\s*(?:\(|=(?![=>])|(?:[+\-*/%&|^]|<<|>>|>>>|\*\*|&&|\|\||\?\?)=|\+\+|--)?|\[[^\]]{0,24}\]\s*(?:=(?![=>])|\()?|=(?![=>])|(?:[+\-*/%&|^]|<<|>>|>>>|\*\*|&&|\|\||\?\?)=)/;
const DOM_PROP_WRITE_RE = /(?:[\w$]+\s*(?:\?\.|\.)\s*)+(?:innerHTML|outerHTML|textContent|innerText|value|checked|disabled|selected|src|href|title|className|id|style(?:\s*\.\s*[\w$]+)*|dataset(?:\s*\.\s*[\w$]+)*)\s*(?<![=!<>])=(?![=>])/g;
const LOCAL_DECL_SIMPLE_RE = /\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=(?!=)/g;
const LOCAL_DECL_OBJ_DESTRUCT_RE = /\b(?:const|let|var)\s*\{\s*(?:\.\.\.\s*)?[A-Za-z_$][\w$]*(?:\s*:\s*[A-Za-z_$][\w$]*)?(?:\s*,\s*(?:\.\.\.\s*)?[A-Za-z_$][\w$]*(?:\s*:\s*[A-Za-z_$][\w$]*)?)*\s*,?\s*\}\s*=(?!=)/g;
const LOCAL_DECL_ARR_DESTRUCT_RE = /\b(?:const|let|var)\s*\[\s*(?:(?:\.\.\.\s*)?[A-Za-z_$][\w$]*)?(?:\s*,\s*(?:(?:\.\.\.\s*)?[A-Za-z_$][\w$]*)?)*\s*\]\s*=(?!=)/g;
const BARE_ASSIGN_RE = /(?<![=!<>])=(?![=>])/g;
const ASSIGN_SNIPPET_RE = /([^\s;{}(),?][^\n;{}(),?]{0,36}\s*)?(?<![=!<>])=(?![=>])/g;

export function buildSandboxHeadSnippet(args, fontUri, voiceMuted = false, stageNonce = "") {
  let argsJson = "{}";
  try { argsJson = JSON.stringify(args && typeof args === "object" ? args : {}); } catch (e) { argsJson = "{}"; }
  argsJson = argsJson.replace(/</g, "\\u003c").replace(/[\u2028\u2029]/g, " ");
  const safeNonce = JSON.stringify(String(stageNonce || "")).replace(/</g, "\\u003c");
  const fontTag = fontUri ? `<style>@font-face{font-family:"KidsRound";src:url("${fontUri}") format("woff2");font-display:swap}</style>` : "";
  return `${fontTag}<script>(function(){
  try { window.supai = window.supai || {}; window.supai.args = ${argsJson}; } catch (e) {}
  window.__kidsVoiceCallMuted = ${voiceMuted ? "true" : "false"};
  var __kiNonce = ${safeNonce};
  var __kiFinishedSent = {};
  function post(name, data) {
    try { window.parent.postMessage({ source: "kids-island-stage", stage: String(name || ""), data: data == null ? null : data }, "*"); } catch (e) {}
  }
  function postGame(type, data) {
    var payload = data && typeof data === "object" ? data : {};
    if (type === "kids-island:game_finished") {
      var rk = payload.run_id ? String(payload.run_id) : "__default__";
      if (__kiFinishedSent[rk]) return false;
      __kiFinishedSent[rk] = true;
    }
    try {
      window.parent.postMessage({ type: type, protocol: "kids-island-game", version: 1, nonce: __kiNonce, data: payload }, "*");
      return true;
    } catch (e) { return false; }
  }
  if (!window.KidsGame || typeof window.KidsGame !== "object") {
    window.KidsGame = {
      protocol: "kids-island-game",
      version: 1,
      finish: function (data) { return postGame("kids-island:game_finished", data); },
      progress: function (data) { return postGame("kids-island:game_progress", data); }
    };
  }
  if (!window.StageBridge || typeof window.StageBridge !== "object") {
    window.StageBridge = { init: function () {}, onAct: function () {}, emit: post };
  } else if (typeof window.StageBridge.emit !== "function") {
    window.StageBridge.emit = post;
  }
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (!d || typeof d !== "object") return;
    if (d.type === "kids-island:act") {
      if (d.action === "voice.tts_stop") { try { if ("speechSynthesis" in window) window.speechSynthesis.cancel(); } catch (e) {} }
      if (d.action === "voice.tts_mute") {
        var mutedFlag = !!(d.payload && d.payload.muted);
        window.__kidsVoiceCallMuted = mutedFlag;
        if (mutedFlag || (d.payload && d.payload.cancel)) { try { if ("speechSynthesis" in window) window.speechSynthesis.cancel(); } catch (e) {} }
      }
      try {
        if (window.StageBridge && typeof window.StageBridge.onAct === "function") {
          window.StageBridge.onAct(String(d.action || ""), d.payload && typeof d.payload === "object" ? d.payload : {});
        }
      } catch (e) {}
      return;
    }
  });
${sandboxVoiceBootstrapSnippet()}
})();<\/script>`;
}

export function sandboxVoiceBootstrapSnippet() {
  return `(function(){
  function post(n,d){try{window.parent.postMessage({source:"kids-island-stage",stage:n,data:d},"*")}catch(e){}}
  function cut(s,n){var r=String(s||"").slice(0,n);if(r.length){var c=r.charCodeAt(r.length-1);if(c>=0xD800&&c<=0xDBFF)r=r.slice(0,-1);}return r;}
  function collectFb(){
    var list=[];
    try{
      document.querySelectorAll("button,[role=button],[data-voice-action]").forEach(function(b,i){
        if(list.length>=24||b.hidden)return;
        var r=b.getBoundingClientRect();
        if(r.width<=1||r.height<=1)return;
        var tid=b.getAttribute("data-testid")||"";
        var lbl=cut((/^item-\\d+$/.test(tid)?(b.getAttribute("aria-label")||""):(b.textContent||b.getAttribute("aria-label")||"")).replace(/\\s+/g," ").trim(),32);
        if(!lbl)return;
        list.push({action_id:b.getAttribute("data-voice-action")||tid||b.id||("btn-"+i),label:lbl,role:/^(?:choice|opt|label)-/.test(tid)?"option":"control",scope:"stage",disabled:!!b.disabled,testid:tid||undefined});
      });
    }catch(e){}
    var ctx={title:cut(document.title||"",48)};
    try{
      var pr=(document.querySelector("[data-testid=prompt]")||{}).textContent||"";
      if(pr.trim())ctx.prompt=cut(pr.replace(/\\s+/g," ").trim(),64);
    }catch(e){}
    return {actions:list,context:ctx};
  }
  function syncFb(){
    if(window.Kit&&window.Kit.VoiceActions)return;
    var fb=collectFb();
    if(fb.actions.length)post("stage.actions_sync",fb);
  }
  window.addEventListener("message",function(ev){
    var d=ev.data;if(!d||typeof d!=="object")return;
    if(d.type==="kids-island:capture"){
      var cid=String(d.request_id||"");
      try{
        var w=Math.min(640,Math.max(320,Math.round(window.innerWidth*0.6))),h=Math.min(480,Math.max(240,Math.round(window.innerHeight*0.6)));
        var cv=document.createElement("canvas");cv.width=w;cv.height=h;var g=cv.getContext("2d");
        var grad=g.createLinearGradient(0,0,w,h);grad.addColorStop(0,"#fff6d9");grad.addColorStop(0.5,"#ffe9c2");grad.addColorStop(1,"#d8f3ff");
        g.fillStyle=grad;g.fillRect(0,0,w,h);g.fillStyle="#4a3423";g.font="bold 20px sans-serif";
        var badge=document.querySelector("[data-testid=badge]"),prompt=document.querySelector("[data-testid=prompt]"),hint=document.querySelector("[data-testid=hint]");
        g.fillText((badge?badge.textContent:document.title||"互动舞台").slice(0,32),20,36);g.font="18px sans-serif";
        if(prompt)g.fillText(prompt.textContent.trim().slice(0,42),20,74);
        var txt=(document.body&&document.body.innerText||"").replace(/\\s+/g," ").trim().slice(0,220);
        g.font="14px sans-serif";g.fillStyle="#7a5430";
        for(var li=0;li<5&&li*36<txt.length;li++)g.fillText(txt.slice(li*36,(li+1)*36),20,114+li*24);
        if(hint&&hint.textContent.trim()){g.fillStyle="#d97734";g.fillText(hint.textContent.trim().slice(0,46),20,h-22);}
        post("stage.capture_result",{request_id:cid,data_url:cv.toDataURL("image/png"),meta:{width:w,height:h,title:document.title||"",text_len:txt.length}});
      }catch(err){post("stage.capture_result",{request_id:cid,error:String((err&&err.message)||err)});}
      return;
    }
    if(d.type==="kids-island:eval"){
      var erid=String(d.request_id||""),ecode=typeof d.code==="string"?d.code:"",ero=!!d.readonly;
      var fp0=ero&&document.body?(document.body.childElementCount+":"+document.body.innerHTML.length):"";
      var edone=false;
      function finEv(ok,val,errMsg){
        if(edone)return;edone=true;var sv=null;
        if(ok){try{sv=val===undefined?null:JSON.parse(JSON.stringify(val));}catch(e2){sv=String(val);}}
        var mut=ero&&document.body?((document.body.childElementCount+":"+document.body.innerHTML.length)!==fp0):false;
        post("stage.eval_result",{request_id:erid,ok:!!ok,result:ok?sv:null,error:ok?null:String(errMsg||"eval failed"),dom_mutated:mut});
      }
      var cbk="__ki_eval_cb_"+erid.replace(/[^a-zA-Z0-9_]/g,"_");
      window[cbk]=finEv;
      var sc=document.createElement("script");
      sc.textContent=["(function(Kit,StageBridge,document,window){","var __cb=window["+JSON.stringify(cbk)+"];","try{delete window["+JSON.stringify(cbk)+"];}catch(e){}","try{var __res=(function(Kit,StageBridge,document,window){",ecode,"})(Kit,StageBridge,document,window);if(__res&&typeof __res.then==='function'){__res.then(function(v){__cb(true,v,null);},function(err){__cb(false,null,(err&&err.message)||String(err));});}else{__cb(true,__res,null);}}catch(err){__cb(false,null,(err&&err.message)||String(err));}","})(window.Kit||null,window.StageBridge||null,document,window);"].join("\\n");
      try{(document.head||document.documentElement).appendChild(sc);sc.remove();if(!edone&&window[cbk]){try{delete window[cbk];}catch(e3){}finEv(false,null,"SyntaxError: injected script failed to parse");}}catch(err){try{delete window[cbk];}catch(e4){}finEv(false,null,(err&&err.message)||String(err));}
      return;
    }
    if(d.type==="kids-island:inspect"){
      try{
        var bs=[];
        document.querySelectorAll("button,[role=button]").forEach(function(b){if(bs.length>=16)return;var r=b.getBoundingClientRect();if(r.width<=0||r.height<=0)return;bs.push({testid:b.getAttribute("data-testid")||null,text:cut((b.textContent||"").trim(),24),disabled:!!b.disabled});});
        post("stage.html_summary",{title:document.title||"",prompt:(document.querySelector("[data-testid=prompt]")||{}).textContent||"",hint:(document.querySelector("[data-testid=hint]")||{}).textContent||"",text_preview:cut(((document.body&&document.body.innerText)||"").replace(/\\s+/g," ").trim(),320),buttons:bs});
      }catch(e){}
      if(window.Kit&&window.Kit.VoiceActions)window.Kit.VoiceActions.syncNow(true);else syncFb();
      return;
    }
    if(d.type!=="kids-island:interact")return;
    if(window.Kit&&window.Kit.VoiceActions){window.Kit.VoiceActions.handleInteract(d);return;}
    var irid=String(d.request_id||""),q=String(d.label||d.query||"").trim().toLowerCase(),aid=String(d.action_id||"").trim().toLowerCase(),idx=d.index!=null?parseInt(d.index,10):NaN;
    var btns=Array.prototype.slice.call(document.querySelectorAll("button,[role=button],[data-voice-action]")).filter(function(b){var r=b.getBoundingClientRect();return !b.disabled&&!b.hidden&&r.width>1&&r.height>1;});
    var cn={"零":0,"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10};
    var qNum=/^\\d{1,2}$/.test(q)?parseInt(q,10):(cn[q]!==undefined?cn[q]:NaN);
    var ord=btns.slice().sort(function(a,b){return (/^(?:choice|opt|label)-/.test(a.getAttribute("data-testid")||"")?0:1)-(/^(?:choice|opt|label)-/.test(b.getAttribute("data-testid")||"")?0:1);});
    var hit=null;
    if(aid)hit=ord.find(function(b){return (b.getAttribute("data-voice-action")||b.getAttribute("data-testid")||b.id||"").toLowerCase()===aid;});
    if(!hit&&isFinite(idx)&&idx>=1&&idx<=ord.length)hit=ord[idx-1];
    if(!hit&&q)hit=ord.find(function(b){var tid=(b.getAttribute("data-testid")||"").toLowerCase();var t=(/^item-\\d+$/.test(tid)?(b.getAttribute("aria-label")||""):(b.textContent||b.getAttribute("aria-label")||"")).trim().toLowerCase();return t===q||(q.length>=2&&(t.indexOf(q)>=0||q.indexOf(t)>=0))||(isFinite(qNum)&&(t===String(qNum)||tid==="choice-"+qNum));});
    if(hit){var lbl=cut((hit.textContent||hit.getAttribute("aria-label")||"").trim(),32);var matchedAct={action_id:hit.getAttribute("data-voice-action")||hit.getAttribute("data-testid")||hit.id||lbl,label:lbl,scope:"stage"};var em0=(window.StageBridge&&Array.isArray(window.StageBridge._emitted))?window.StageBridge._emitted.length:0;try{hit.click();}catch(e0){}setTimeout(function(){var fb=collectFb();var clr=false;try{if(window.StageBridge&&Array.isArray(window.StageBridge._emitted)){for(var ei=em0;ei<window.StageBridge._emitted.length;ei++){if(window.StageBridge._emitted[ei]&&window.StageBridge._emitted[ei][0]==="lesson.result"){clr=true;break;}}}}catch(e1){}post("stage.actions_sync",fb);post("stage.interact_result",{request_id:irid,ok:true,matched:true,cleared:clr,scope:"stage",clicked_label:lbl,matched_action:matchedAct,next_actions:fb.actions,stage_context:fb.context});},60);}
    else{var fbMiss=collectFb();post("stage.interact_result",{request_id:irid,ok:false,matched:false,scope:"stage",error:"no_matching_action",next_actions:fbMiss.actions,stage_context:fbMiss.context,candidates:ord.slice(0,6).map(function(b,i){return {action_id:b.getAttribute("data-testid")||b.id||("btn-"+i),label:cut((b.textContent||"").trim(),28),scope:"stage"};})});}
  });
  var __at=0;
  document.addEventListener("click",function(ev){
    try{
      var t=ev.target&&ev.target.closest?ev.target.closest("button,[role=button],[data-testid],a"):null;
      if(!t||t.disabled||Date.now()-__at<120)return;
      __at=Date.now();
      var tid=t.getAttribute("data-testid")||"",txt=cut((t.getAttribute("aria-label")||t.textContent||tid).replace(/\\s+/g," ").trim(),24);
      if(!txt)return;
      var btns=[];
      document.querySelectorAll("button,[role=button]").forEach(function(b){
        if(btns.length<8&&!b.disabled&&b.getBoundingClientRect().width>0){
          var l=cut((b.getAttribute("aria-label")||b.textContent||"").replace(/\\s+/g," ").trim(),16);
          if(l)btns.push(l);
        }
      });
      post("stage.user_action",{action:"tap_option",target:txt,testid:cut(tid,32),hint:cut(((document.querySelector("[data-testid=hint]")||{}).textContent||"").trim(),60),prompt:cut(((document.querySelector("[data-testid=prompt]")||{}).textContent||"").trim(),48),buttons:btns});
    }catch(e){}
  },true);
  window.addEventListener("DOMContentLoaded",function(){setTimeout(syncFb,120);});
  window.addEventListener("load",function(){setTimeout(syncFb,180);});
})();`;
}

export async function reportHostJsInjectedAction(d, { state, renderStageTaintBadge, defaultText }) {
  const gs = state.gameSession;
  const isDemo = gs.playMode === "demo";
  gs.taintedByAi = true;
  gs.jsInjected = true;
  gs.keepScoreArmed = false;
  gs.autoPureStyleKeepScore = false;
  gs.taintReason = isDemo ? "ai_demo" : "host_js_injected";
  renderStageTaintBadge({ customText: isDemo ? "波波示范中 · 本局不计星" : defaultText });
  if (!state.profile) return;
  const rawCode = d && typeof d === "object"
    ? (typeof d.code === "string" ? d.code : (typeof d.script === "string" ? d.script : ""))
    : "";
  try {
    const body = {
      session_id: gs.sessionId || null,
      taint_reason: "host_js_injected",
      detail: (typeof d === "string" ? d : JSON.stringify(d || {})).slice(0, 180),
    };
    if (rawCode.trim()) body.code = rawCode.slice(0, 16000);
    const resp = await state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, body);
    if (resp && resp.session && resp.session.session_id) gs.sessionId = resp.session.session_id;
    if (resp && resp.keep_score_armed && !isDemo) {
      gs.keepScoreArmed = true;
      gs.autoPureStyleKeepScore = !!resp.auto_pure_style_keep_score;
      renderStageTaintBadge({ keepScored: true });
    }
  } catch (e) {
    console.warn("[kids-island] reportHostJsInjected failed", e && e.message);
  }
}

export function dispatchStageEvalCommand(cmd, { state, renderStageTaintBadge }) {
  const isReadonly = cmd.readonly === true;
  if (!isReadonly) {
    const isDemo = state.gameSession.playMode === "demo";
    state.gameSession.taintedByAi = true;
    state.gameSession.jsInjected = true;
    if (!isDemo) state.gameSession.taintReason = "sandbox_js_injected";
    const armed = !isDemo && (cmd.keep_score_armed === true || state.gameSession.keepScoreArmed === true);
    if (armed) {
      state.gameSession.keepScoreArmed = true;
      state.gameSession.autoPureStyleKeepScore = !!(cmd.auto_pure_style || state.gameSession.autoPureStyleKeepScore);
      renderStageTaintBadge({ keepScored: true, customText: "波波调好画面啦 · 独立通关正常赢星星" });
    } else {
      renderStageTaintBadge({ customText: "波波魔法改题中 · 这局先不计星星（只调画面可让波波留住星星）" });
    }
  }
  const res = state.stage.evalInSandbox(cmd.request_id || "", cmd.code || "", isReadonly);
  if (!res.sent && state.profile) {
    state.api.post(`/api/profiles/${state.profile.id}/frontend/eval/result`, {
      request_id: String(cmd.request_id || ""),
      client_id: state.clientId,
      ok: false,
      result: null,
      error: res.error || "沙箱不可用",
    }).catch(() => {});
  }
}

export function handleStageEvalResultEvent(data, { state, pendingEvalWaiters, renderStageTaintBadge }) {
  if (!data || !data.request_id) return;
  const rid = String(data.request_id);
  const mutated = !!data.dom_mutated;
  if (mutated) {
    state.gameSession.taintedByAi = true;
    state.gameSession.jsInjected = true;
    if (state.gameSession.playMode !== "demo") state.gameSession.taintReason = "sandbox_js_injected";
    renderStageTaintBadge({ customText: "波波魔法改题中 · 这局先不计星星（只调画面可让波波留住星星）" });
  }
  const waiter = pendingEvalWaiters.get(rid);
  if (waiter) { try { waiter(data); } catch (_) {} }
  if (state.profile) {
    state.api.post(`/api/profiles/${state.profile.id}/frontend/eval/result`, {
      request_id: rid,
      client_id: state.clientId,
      ok: !!data.ok,
      result: data.result === undefined ? null : data.result,
      error: data.error || null,
      dom_mutated: mutated,
    }).catch(() => {});
  }
}

export async function dispatchStageInteractCommand(cmd, helpers) {
  const { state } = helpers;
  try {
    const res = await runStageInteract({
      ...helpers,
      params: cmd,
      requestId: String(cmd.request_id || ""),
    });
    if (!state.profile || !cmd.request_id) return;
    await state.api.post(`/api/profiles/${state.profile.id}/frontend/interact/result`, {
      request_id: String(cmd.request_id),
      client_id: state.clientId,
      ok: !!(res && res.ok),
      matched: !!(res && res.matched),
      ambiguous: !!(res && res.ambiguous),
      scope: (res && res.scope) || null,
      matched_action: (res && res.matched_action) || null,
      clicked_label: (res && res.clicked_label) || null,
      candidates: (res && Array.isArray(res.candidates)) ? res.candidates : [],
      next_actions: (res && Array.isArray(res.next_actions)) ? res.next_actions : [],
      stage_context: (res && res.stage_context) || null,
      steps: (res && Array.isArray(res.steps)) ? res.steps : [],
      cleared: !!(res && res.cleared),
      stopped_reason: (res && res.stopped_reason) || null,
      error: (res && res.error) || null,
    }).catch(() => {});
  } catch (err) {
    if (!state.profile || !cmd.request_id) return;
    await state.api.post(`/api/profiles/${state.profile.id}/frontend/interact/result`, {
      request_id: String(cmd.request_id),
      client_id: state.clientId,
      ok: false,
      matched: false,
      error: String((err && err.message) || err),
    }).catch(() => {});
  }
}

function stripJsSegment(code, start, stopOnRbrace = false) {
  let out = "";
  let i = start;
  const n = code.length;
  let braceDepth = 0;
  while (i < n) {
    const ch = code[i];
    const nxt = i + 1 < n ? code[i + 1] : "";
    if (stopOnRbrace) {
      if (ch === "{") { braceDepth += 1; out += ch; i += 1; continue; }
      if (ch === "}") {
        if (braceDepth === 0) return { text: out, next: i + 1 };
        braceDepth -= 1; out += ch; i += 1; continue;
      }
    }
    if (ch === "/" && nxt === "/") {
      i += 2;
      while (i < n && code[i] !== "\n") i += 1;
      out += " ";
      continue;
    }
    if (ch === "/" && nxt === "*") {
      i += 2;
      while (i + 1 < n && !(code[i] === "*" && code[i + 1] === "/")) i += 1;
      i = Math.min(n, i + 2);
      out += " ";
      continue;
    }
    if (ch === "'" || ch === '"') {
      const q = ch;
      i += 1;
      while (i < n) {
        if (code[i] === "\\") { i += 2; continue; }
        if (code[i] === q) { i += 1; break; }
        i += 1;
      }
      out += '""';
      continue;
    }
    if (ch === "`") {
      i += 1;
      out += '""';
      while (i < n) {
        if (code[i] === "\\") { i += 2; continue; }
        if (code[i] === "`") { i += 1; break; }
        if (code[i] === "$" && i + 1 < n && code[i + 1] === "{") {
          const inner = stripJsSegment(code, i + 2, true);
          out += ` \${${inner.text}} `;
          i = inner.next;
          continue;
        }
        i += 1;
      }
      continue;
    }
    out += ch;
    i += 1;
  }
  return { text: out, next: i };
}

function normSafetyToken(raw) {
  return String(raw || "").trim().replace(/\s+/g, " ").slice(0, 60);
}

export function inspectReadonlyJsSnippet(code) {
  const raw = typeof code === "string" ? code.trim() : "";
  if (!raw) {
    return {
      readonly: false,
      reasons: ["empty_code"],
      matched_rule: "empty_code",
      matched_token: "",
      matches: [{ rule: "empty_code", token: "" }],
    };
  }
  const stripped = stripJsSegment(raw, 0, false).text;
  const matches = [];
  const seen = new Set();
  const coveredAssignPos = new Set();

  const recordMatch = (rule, token, spanStart = -1, spanEnd = -1) => {
    const tok = normSafetyToken(token) || rule;
    const key = `${rule}\0${tok}`;
    if (!seen.has(key)) {
      seen.add(key);
      matches.push({ rule, token: tok });
    }
    if (spanStart >= 0 && spanEnd > spanStart) {
      BARE_ASSIGN_RE.lastIndex = spanStart;
      let eq;
      while ((eq = BARE_ASSIGN_RE.exec(stripped)) && eq.index < spanEnd) {
        coveredAssignPos.add(eq.index);
      }
    }
  };

  for (const [rule, objRe, allowedRe] of GUARDED_JS_OBJECTS) {
    objRe.lastIndex = 0;
    let m;
    while ((m = objRe.exec(stripped))) {
      const tail = stripped.slice(m.index + m[0].length);
      if (allowedRe.test(tail)) continue;
      const tm = GUARDED_SNIPPET_TAIL_RE.exec(tail);
      const endPos = m.index + m[0].length + (tm ? tm[0].length : 0);
      recordMatch(rule, stripped.slice(m.index, endPos), m.index, endPos);
    }
  }

  for (const [rule, re] of FORBIDDEN_JS_RULES) {
    re.lastIndex = 0;
    let m;
    while ((m = re.exec(stripped))) {
      recordMatch(rule, m[0], m.index, m.index + m[0].length);
    }
  }

  const maskSpaces = (m) => " ".repeat(m.length);
  const withoutLocalDecl = stripped
    .replace(LOCAL_DECL_SIMPLE_RE, maskSpaces)
    .replace(LOCAL_DECL_OBJ_DESTRUCT_RE, maskSpaces)
    .replace(LOCAL_DECL_ARR_DESTRUCT_RE, maskSpaces);

  DOM_PROP_WRITE_RE.lastIndex = 0;
  let dm;
  while ((dm = DOM_PROP_WRITE_RE.exec(withoutLocalDecl))) {
    const eqPos = dm.index + dm[0].length - 1;
    if (coveredAssignPos.has(eqPos)) continue;
    recordMatch("dom_property_write", dm[0], dm.index, dm.index + dm[0].length);
  }

  ASSIGN_SNIPPET_RE.lastIndex = 0;
  let am;
  while ((am = ASSIGN_SNIPPET_RE.exec(withoutLocalDecl))) {
    const eqPos = am.index + am[0].length - 1;
    if (coveredAssignPos.has(eqPos)) continue;
    recordMatch("assignment_expression", am[0], am.index, am.index + am[0].length);
  }

  const reasons = [];
  for (const item of matches) {
    if (!reasons.includes(item.rule)) reasons.push(item.rule);
  }
  return {
    readonly: matches.length === 0,
    reasons,
    matched_rule: matches[0] ? matches[0].rule : null,
    matched_token: matches[0] ? matches[0].token : null,
    matches: matches.slice(0, 5),
  };
}

export function isReadonlyJsSnippet(code) {
  return inspectReadonlyJsSnippet(code).readonly;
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

  // 3. 媒体页与伙伴课程显式完成按钮（image / video / 课程态 companion）
  if (dom && dom.stageView) {
    const completeBtns = dom.stageView.querySelectorAll('[data-testid="stage-media-complete"]');
    for (const btn of completeBtns) {
      if (!isVisibleNode(btn)) continue;
      const lbl = (btn.innerText || btn.textContent || btn.getAttribute("aria-label") || "我看完啦").replace(/\s+/g, " ").trim().slice(0, 32);
      push({
        action_id: "shell:media_complete",
        label: lbl,
        role: "primary",
        keywords: ["看完啦", "看完了", "完成", "学完啦", "打完招呼", "打卡", "过关", "通关"],
        testid: "stage-media-complete",
      }, btn);
      break;
    }
  }

  // 4. 首页伙伴态快捷卡 / 每日任务卡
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
  if (helpers && helpers.isVoiceSwitchBlocked && helpers.isVoiceSwitchBlocked()) {
    return { ok: false, ack: false, matched: false, blocked: true, scope: "shell", error: "voice_call_off" };
  }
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

async function runSingleStageInteract({
  state,
  dom,
  params = {},
  pendingInteractWaiters,
  restartCleanChallenge,
  showWelcomeCompanion,
  openLessonDrawer,
  isVoiceSwitchBlocked = null,
  requestId = "",
}) {
  if (isVoiceSwitchBlocked && isVoiceSwitchBlocked()) {
    return { ok: false, ack: false, matched: false, blocked: true, error: "voice_call_off", message: "当前已关闭语音通话，禁止远端触发页面按钮或切屏" };
  }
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
  const helpers = { restartCleanChallenge, showWelcomeCompanion, openLessonDrawer, isVoiceSwitchBlocked };

  // 1. 显式指定 shell:* 或当前无互动沙箱 iframe（如首页/通关 3 选 1/休息页/媒体页）直接走壳层执行
  const hasSandbox = !!(state && state.stage && state.stage.iframe && state.stage.iframe.contentWindow);
  const explicitShell = aid.toLowerCase().startsWith("shell:");
  if (explicitShell || !hasSandbox) {
    const shellHit = matchShellEntry(shellEntries, p);
    if (shellHit) {
      const res = await execShellEntry(shellHit.entry, helpers);
      const isMediaDone = shellHit.entry.item.action_id === "shell:media_complete";
      if (isMediaDone) {
        await new Promise((r) => setTimeout(r, 80));
      }
      const nextActions = mergeInteractiveActions(state.stageActions, dom, state);
      return { ...res, cleared: isMediaDone || !!(dom && dom.questNextBanner && !dom.questNextBanner.hidden), request_id: requestId || undefined, next_actions: nextActions, stage_context: state.stageContext || {} };
    }
    if (!hasSandbox) {
      const stageKindNow = state && state.stage ? state.stage.getState().kind : "companion";
      return {
        ok: false,
        ack: false,
        matched: false,
        ambiguous: false,
        scope: "shell",
        candidates: shellEntries.slice(0, 6).map((e) => e.item),
        error: "no_matching_action",
        ...(stageKindNow === "companion"
          ? {
            correction_hint: "当前在首页（仅平铺今日3关与选课按钮）；若要按玩法或学科打开游戏（如编程游戏），请直接调用 navigate_stage(query='编程游戏') 秒切。",
          }
          : {}),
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
    try {
      state.stage.iframe.contentWindow.postMessage({
        source: "kids-island-parent",
        type: "kids-island:interact",
        request_id: reqId,
        action_id: aid || null,
        label: label || null,
        query: query || null,
        index,
      }, "*");
    } catch (e) {
      const fn = pendingInteractWaiters.get(reqId);
      if (fn) fn({ ok: false, matched: false, error: String((e && e.message) || e) });
    }
  });

  if (sandboxResult && sandboxResult.matched) {
    const mergedNext = mergeInteractiveActions(sandboxResult.next_actions || state.stageActions, dom, state);
    return {
      ok: !!sandboxResult.ok,
      ack: !!(sandboxResult.ok && sandboxResult.matched),
      matched: true,
      ambiguous: false,
      cleared: !!sandboxResult.cleared,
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

export async function runStageInteract(opts) {
  const { state, dom, params = {}, isVoiceSwitchBlocked = null, requestId = "" } = opts || {};
  if (isVoiceSwitchBlocked && isVoiceSwitchBlocked()) {
    return { ok: false, ack: false, matched: false, blocked: true, error: "voice_call_off", message: "当前已关闭语音通话，禁止远端触发页面按钮或切屏" };
  }
  if (isParentPrivate(state)) {
    return { ok: false, ack: false, matched: false, error: "parent_private_blocked", message: "家长私密页面禁止语音代点" };
  }
  const p = params && typeof params === "object" ? params : {};
  if (!Array.isArray(p.actions) || p.actions.length === 0) {
    return await runSingleStageInteract(opts);
  }
  const batch = p.actions.slice(0, 20);
  const stepDelayMs = Math.max(0, Math.min(1000, Number(p.step_delay_ms != null ? p.step_delay_ms : 120) || 0));
  const stopOnError = p.stop_on_error !== false;
  const stopOnClear = p.stop_on_clear !== false;
  const startToken = state && state.stage ? state.stage.getState().token : 0;
  const steps = [];
  let lastRes = null;
  let cleared = false;
  let stoppedReason = null;

  for (let i = 0; i < batch.length; i += 1) {
    const rawStep = batch[i];
    const stepParams = typeof rawStep === "string"
      ? ((rawStep.startsWith("shell:") || rawStep.startsWith("choice-") || rawStep.startsWith("iva-") || rawStep.startsWith("label-"))
        ? { action_id: rawStep }
        : { label: rawStep })
      : (rawStep && typeof rawStep === "object" ? { ...rawStep } : {});
    const subReqId = `${requestId || "act-batch"}-s${i + 1}-${Date.now().toString(36)}`;
    const res = await runSingleStageInteract({ ...opts, params: stepParams, requestId: subReqId });
    lastRes = res;
    const stepOk = !!(res && res.ok && res.matched);
    steps.push({
      step: i + 1,
      ok: stepOk,
      matched: !!(res && res.matched),
      scope: (res && res.scope) || null,
      clicked_label: (res && res.clicked_label) || null,
      error: stepOk ? null : ((res && res.error) || "step_failed"),
    });
    const curToken = state && state.stage ? state.stage.getState().token : startToken;
    const bannerShown = !!(dom && dom.questNextBanner && !dom.questNextBanner.hidden);
    const submittedThisToken = !!(startToken && state && state.lastSubmittedToken === startToken);
    if ((res && res.cleared) || bannerShown || submittedThisToken || (curToken !== startToken && !stepParams.action_id?.startsWith?.("shell:"))) {
      cleared = true;
      if (stopOnClear && i < batch.length - 1) {
        stoppedReason = "lesson_cleared";
        break;
      }
    }
    if (!stepOk && stopOnError) {
      stoppedReason = (res && res.ambiguous) ? "ambiguous_action" : ((res && res.error) || "step_failed");
      break;
    }
    if (i < batch.length - 1 && stepDelayMs > 0) {
      await new Promise((r) => setTimeout(r, stepDelayMs));
    }
  }

  const completedSteps = steps.filter((s) => s.ok).length;
  const allOk = completedSteps > 0 && (cleared || completedSteps === batch.length);
  return {
    ok: allOk,
    ack: allOk,
    matched: completedSteps > 0,
    ambiguous: !!(lastRes && lastRes.ambiguous),
    scope: (lastRes && lastRes.scope) || "stage",
    request_id: requestId || undefined,
    matched_action: (lastRes && lastRes.matched_action) || null,
    clicked_label: (lastRes && lastRes.clicked_label) || null,
    candidates: (lastRes && Array.isArray(lastRes.candidates)) ? lastRes.candidates : [],
    next_actions: mergeInteractiveActions((lastRes && lastRes.next_actions) || (state && state.stageActions) || [], dom, state),
    stage_context: (lastRes && lastRes.stage_context) || (state && state.stageContext) || {},
    steps,
    completed_steps: completedSteps,
    total_steps: batch.length,
    cleared,
    stopped_reason: stoppedReason,
    error: allOk ? null : ((lastRes && lastRes.error) || stoppedReason || "batch_partial_failed"),
    tainted_by_ai: !!(state && state.gameSession && state.gameSession.taintedByAi),
  };
}
