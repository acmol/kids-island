/**
 * 沙箱 iframe 内嵌引导脚本构造器（按需懒加载：仅在进入互动课件或 AI 现场 HTML 舞台时加载，首屏 0 字节开销）。
 * 包含 KidsGame 通用计分/通关桥、StageBridge、eval/capture/inspect 以及 #993 沙箱控件点击操作捕获。
 */

function fontStyle(fontUri) {
  if (!fontUri) return "";
  return `<style>@font-face{font-family:"KidsRound";src:url("${fontUri}") format("woff2");font-display:swap}</style>`;
}

export function bridgeBootstrap(args, fontUri, voiceMuted = false, stageNonce = "") {
  let argsJson = "{}";
  try {
    argsJson = JSON.stringify(args && typeof args === "object" ? args : {});
  } catch (e) { argsJson = "{}"; }
  argsJson = argsJson.replace(/</g, "\\u003c").replace(/[\u2028\u2029]/g, " ");
  const safeNonce = JSON.stringify(String(stageNonce || "")).replace(/</g, "\\u003c");
  return `${fontStyle(fontUri)}<script>(function(){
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
      window.parent.postMessage({
        type: type,
        protocol: "kids-island-game",
        version: 1,
        nonce: __kiNonce,
        data: payload
      }, "*");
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
      if (d.action === "voice.tts_stop") {
        try { if ("speechSynthesis" in window) window.speechSynthesis.cancel(); } catch (e) {}
      }
      if (d.action === "voice.tts_mute") {
        var mutedFlag = !!(d.payload && d.payload.muted);
        window.__kidsVoiceCallMuted = mutedFlag;
        if (mutedFlag || (d.payload && d.payload.cancel)) {
          try { if ("speechSynthesis" in window) window.speechSynthesis.cancel(); } catch (e) {}
        }
      }
      try {
        if (window.StageBridge && typeof window.StageBridge.onAct === "function") {
          window.StageBridge.onAct(String(d.action || ""), d.payload && typeof d.payload === "object" ? d.payload : {});
        }
      } catch (e) {}
      return;
    }
    if (d.type === "kids-island:eval") {
      var rid = String(d.request_id || "");
      var code = typeof d.code === "string" ? d.code : "";
      var done = false;
      function finishEval(ok, val, errMsg) {
        if (done) return;
        done = true;
        var safeVal = null;
        if (ok) {
          try { safeVal = val === undefined ? null : JSON.parse(JSON.stringify(val)); } catch (e2) { safeVal = String(val); }
        }
        post("stage.eval_result", { request_id: rid, ok: !!ok, result: ok ? safeVal : null, error: ok ? null : String(errMsg || "eval failed") });
      }
      var cbKey = "__ki_eval_cb_" + rid.replace(/[^a-zA-Z0-9_]/g, "_");
      window[cbKey] = finishEval;
      var sc = document.createElement("script");
      sc.textContent = [
        "(function(Kit, StageBridge, document, window){",
        "var __cb = window[" + JSON.stringify(cbKey) + "];",
        "try { delete window[" + JSON.stringify(cbKey) + "]; } catch (e) {}",
        "try {",
        "  var __res = (function(Kit, StageBridge, document, window){",
        code,
        "  })(Kit, StageBridge, document, window);",
        "  if (__res && typeof __res.then === 'function') {",
        "    __res.then(function(v){ __cb(true, v, null); }, function(err){ __cb(false, null, (err && err.message) || String(err)); });",
        "  } else {",
        "    __cb(true, __res, null);",
        "  }",
        "} catch (err) {",
        "  __cb(false, null, (err && err.message) || String(err));",
        "}",
        "})(window.Kit || null, window.StageBridge || null, document, window);"
      ].join("\\n");
      try {
        (document.head || document.documentElement).appendChild(sc);
        sc.remove();
        if (!done && window[cbKey]) {
          try { delete window[cbKey]; } catch (e3) {}
          finishEval(false, null, "SyntaxError: injected script failed to parse");
        }
      } catch (err) {
        try { delete window[cbKey]; } catch (e4) {}
        finishEval(false, null, (err && err.message) || String(err));
      }
      return;
    }
    if (d.type === "kids-island:capture") {
      var cid = String(d.request_id || "");
      try {
        var w = Math.min(640, Math.max(320, Math.round(window.innerWidth * 0.6)));
        var h = Math.min(480, Math.max(240, Math.round(window.innerHeight * 0.6)));
        var cv = document.createElement("canvas");
        cv.width = w; cv.height = h;
        var g = cv.getContext("2d");
        var grad = g.createLinearGradient(0, 0, w, h);
        grad.addColorStop(0, "#fff6d9"); grad.addColorStop(0.5, "#ffe9c2"); grad.addColorStop(1, "#d8f3ff");
        g.fillStyle = grad; g.fillRect(0, 0, w, h);
        g.fillStyle = "#4a3423"; g.font = "bold 20px sans-serif";
        var badge = document.querySelector("[data-testid=badge]");
        var prompt = document.querySelector("[data-testid=prompt]");
        var hint = document.querySelector("[data-testid=hint]");
        g.fillText((badge ? badge.textContent : document.title || "互动舞台").slice(0, 32), 20, 36);
        g.font = "18px sans-serif";
        if (prompt) g.fillText(prompt.textContent.trim().slice(0, 42), 20, 74);
        var txt = (document.body && document.body.innerText || "").replace(/\s+/g, " ").trim().slice(0, 220);
        g.font = "14px sans-serif"; g.fillStyle = "#7a5430";
        for (var li = 0; li < 5 && li * 36 < txt.length; li++) {
          g.fillText(txt.slice(li * 36, (li + 1) * 36), 20, 114 + li * 24);
        }
        if (hint && hint.textContent.trim()) {
          g.fillStyle = "#d97734";
          g.fillText(hint.textContent.trim().slice(0, 46), 20, h - 22);
        }
        var dataUrl = cv.toDataURL("image/png");
        post("stage.capture_result", { request_id: cid, data_url: dataUrl, meta: { width: w, height: h, title: document.title || "", text_len: txt.length } });
      } catch (err) {
        post("stage.capture_result", { request_id: cid, error: String((err && err.message) || err) });
      }
      return;
    }
    if (d.type === "kids-island:inspect") {
      try {
        var buttons = [];
        document.querySelectorAll("button,[role=button]").forEach(function (b) {
          if (buttons.length >= 16) return;
          var r = b.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0) return;
          buttons.push({
            testid: b.getAttribute("data-testid") || null,
            text: (b.textContent || "").trim().slice(0, 24),
            disabled: !!b.disabled
          });
        });
        post("stage.html_summary", {
          title: document.title || "",
          prompt: (document.querySelector("[data-testid=prompt]") || {}).textContent || "",
          hint: (document.querySelector("[data-testid=hint]") || {}).textContent || "",
          text_preview: ((document.body && document.body.innerText) || "").replace(/\s+/g, " ").trim().slice(0, 320),
          buttons: buttons
        });
      } catch (e) {}
    }
  });
  var __at = 0;
  document.addEventListener("click", function (ev) {
    try {
      var t = ev.target && ev.target.closest ? ev.target.closest("button,[role=button],[data-testid],a") : null;
      if (!t || t.disabled || Date.now() - __at < 120) return;
      __at = Date.now();
      var tid = t.getAttribute("data-testid") || "", txt = (t.getAttribute("aria-label") || t.textContent || tid).replace(/\s+/g, " ").trim().slice(0, 24);
      if (!txt) return;
      var btns = [];
      document.querySelectorAll("button,[role=button]").forEach(function (b) {
        if (btns.length < 8 && !b.disabled && b.getBoundingClientRect().width > 0) {
          var l = (b.getAttribute("aria-label") || b.textContent || "").replace(/\s+/g, " ").trim().slice(0, 16);
          if (l) btns.push(l);
        }
      });
      post("stage.user_action", {
        action: "tap_option", target: txt, testid: tid.slice(0, 32),
        hint: ((document.querySelector("[data-testid=hint]") || {}).textContent || "").trim().slice(0, 60),
        prompt: ((document.querySelector("[data-testid=prompt]") || {}).textContent || "").trim().slice(0, 48),
        buttons: btns
      });
    } catch (e) {}
  }, true);
})();<\/script>`;
}
