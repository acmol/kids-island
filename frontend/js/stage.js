import { BoboView } from "./companion.js";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

let fontEmbedRetryAfter = 0;
let shellFontUriPromise = null;
let shellFontEmbedded = false;

// 按需模板 HTML 内存缓存（目标 #737）：同会话回切已进入课件 0 网络请求
const templateHtmlCache = new Map();
const stageCacheStats = {
  templateFetchCount: 0,
  templateCacheHits: 0,
};

export function getStageCacheStats() {
  return {
    templateFetchCount: stageCacheStats.templateFetchCount,
    templateCacheHits: stageCacheStats.templateCacheHits,
    cachedTemplates: Array.from(templateHtmlCache.keys()),
    shellFontEmbedded,
  };
}

function fontBlobToDataUri(url, signal) {
  return fetch(url, { cache: "force-cache", credentials: "same-origin", signal })
    .then((res) => (res.ok ? res.arrayBuffer() : null))
    .then((buf) => new Promise((resolve) => {
      if (!buf || !buf.byteLength) { resolve(null); return; }
      const mime = String(url || "").toLowerCase().endsWith(".woff2") ? "font/woff2" : "application/octet-stream";
      const blob = new Blob([buf], { type: mime });
      const reader = new FileReader();
      reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(blob);
    }));
}

async function embeddedFontUri() {
  if (fontEmbedRetryAfter && Date.now() < fontEmbedRetryAfter) return null;
  if (shellFontUriPromise) return shellFontUriPromise;
  shellFontUriPromise = (async () => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 2500);
    try {
      // 仅内联首页已缓存的 ~27KB kids-shell.woff2，严禁在切关时重新拉取 1.5MB 全量 TTF
      const uri = await fontBlobToDataUri("/fonts/kids-shell.woff2", ctrl.signal);
      clearTimeout(timer);
      if (!uri) {
        fontEmbedRetryAfter = Date.now() + 15000;
        shellFontUriPromise = null;
        console.info("[kids-island] sandbox shell woff2 embed unavailable; fallback to system font");
        return null;
      }
      fontEmbedRetryAfter = 0;
      shellFontEmbedded = true;
      return uri;
    } catch (e) {
      clearTimeout(timer);
      fontEmbedRetryAfter = Date.now() + 15000;
      shellFontUriPromise = null;
      console.info("[kids-island] sandbox shell woff2 embed aborted; fallback to system font");
      return null;
    }
  })();
  return shellFontUriPromise;
}

function fontStyle(fontUri) {
  if (!fontUri) return "";
  return `<style>@font-face{font-family:"KidsRound";src:url("${fontUri}") format("woff2");font-display:swap}</style>`;
}

function makeStageNonce() {
  try {
    if (window.crypto && window.crypto.getRandomValues) {
      const arr = new Uint8Array(8);
      window.crypto.getRandomValues(arr);
      return Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");
    }
  } catch (e) { /* ignore */ }
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
}

function bridgeBootstrap(args, fontUri, voiceMuted = false, stageNonce = "") {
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
  var __kiLastActAt = 0;
  document.addEventListener("click", function (ev) {
    try {
      var t = ev.target && ev.target.closest ? ev.target.closest("button,[role=button],[data-testid],a,input,select") : null;
      if (!t || t.disabled) return;
      var now = Date.now();
      if (now - __kiLastActAt < 120) return;
      __kiLastActAt = now;
      var tid = t.getAttribute("data-testid") || "";
      var txt = (t.getAttribute("aria-label") || t.textContent || t.value || tid || "").replace(/\s+/g, " ").trim().slice(0, 24);
      if (!txt && !tid) return;
      var btns = [];
      document.querySelectorAll("button,[role=button]").forEach(function (b) {
        if (btns.length >= 8 || b.disabled) return;
        var r = b.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return;
        var l = (b.getAttribute("aria-label") || b.textContent || b.getAttribute("data-testid") || "").replace(/\s+/g, " ").trim().slice(0, 16);
        if (l) btns.push(l);
      });
      var pr = ((document.querySelector("[data-testid=prompt]") || {}).textContent || "").replace(/\s+/g, " ").trim().slice(0, 48);
      var ht = ((document.querySelector("[data-testid=hint]") || {}).textContent || "").replace(/\s+/g, " ").trim().slice(0, 60);
      var isHelp = /听提示|读一遍|再读|听读|听题|提示|求助|hear|hint|read_aloud|replay/i.test(txt + " " + tid);
      post("stage.user_action", {
        action: isHelp ? "request_hint" : ((t.tagName === "BUTTON" || t.getAttribute("role") === "button") ? "tap_option" : "click_control"),
        target: txt || tid.slice(0, 24),
        testid: tid.slice(0, 32),
        help: isHelp,
        hint: isHelp ? ht : "",
        prompt: pr,
        buttons: btns
      });
    } catch (e) {}
  }, true);
})();<\/script>`;
}

export function buildTemplateDocument(html, args, fontUri = null, voiceMuted = false, stageNonce = "") {
  const snippet = bridgeBootstrap(args, fontUri, voiceMuted, stageNonce);
  if (typeof html !== "string") html = "";
  // 沙箱 srcdoc iframe 运行在 opaque origin 'null' 下：无论内联字体是否成功，均移除指向远程 /fonts/ 的 @font-face，
  // 杜绝上游代理剥离 CORS 头时产生控制台 CORS 报错（内联成功则走 data:font/woff2，失败则平滑回退系统圆体）。
  html = html.replace(/@font-face\s*\{[^}]*\/fonts\/[^}]*\}/gi, "");
  const isFull = /<html[\s>]/i.test(html) || /<!doctype/i.test(html);
  if (!isFull) {
    return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">${snippet}</head><body style="margin:0;height:100dvh;overflow:hidden">${html}</body></html>`;
  }
  const headMatch = html.match(/<head[^>]*>/i);
  if (headMatch) {
    const idx = headMatch.index + headMatch[0].length;
    return html.slice(0, idx) + snippet + html.slice(idx);
  }
  const htmlMatch = html.match(/<html[^>]*>/i);
  if (htmlMatch) {
    const idx = htmlMatch.index + htmlMatch[0].length;
    return html.slice(0, idx) + `<head>${snippet}</head>` + html.slice(idx);
  }
  return snippet + html;
}

export class StageManager {
  constructor(root, options = {}) {
    this.root = root;
    this.options = options;
    this.token = 0;
    this.current = null;
    this.iframe = null;
    this.iframeReady = false;
    this._pendingEvals = [];
    this.stageNonce = null;
    this.videoEl = null;
    this.videoPlaying = false;
    this.bobo = null;
    this.imageState = null;
    this.frameErrors = 0;
    this.voiceMuted = false;
  }

  setVoiceMuted(muted) {
    const next = !!muted;
    const changed = this.voiceMuted !== next;
    this.voiceMuted = next;
    if (this.iframe && (changed || next)) {
      this.act("voice.tts_mute", { muted: next, cancel: next });
    }
  }

  stopTemplateSpeech(reason = "arbiter_stop") {
    if (this.iframe) {
      this.act("voice.tts_stop", { reason: String(reason || "arbiter_stop"), cancel: true });
    }
  }

  _cleanup() {
    if (this.videoEl) {
      try {
        this.videoEl.pause();
        this.videoEl.querySelectorAll("source").forEach((s) => s.remove());
        this.videoEl.removeAttribute("src");
        this.videoEl.load();
      } catch (e) { /* ignore */ }
      this.videoEl = null;
    }
    if (this.videoPlaying) {
      this.videoPlaying = false;
      if (this.options.onVideoChange) this.options.onVideoChange(false);
    }
    this.iframe = null;
    this.iframeReady = false;
    this._pendingEvals = [];
    this.stageNonce = null;
    this.bobo = null;
    this.imageState = null;
    this.root.replaceChildren();
  }

  showLoading(message = "小游戏正在打开…") {
    this.token += 1;
    this._cleanup();
    this.root.dataset.stageKind = "loading";
    this.root.dataset.stageToken = String(this.token);
    if (this.options.onStageKindChange) this.options.onStageKindChange("loading");
    const loading = el("div", "stage-loading", message);
    loading.id = "stage-loading";
    this.root.replaceChildren(loading);
  }

  show(cmd, meta = {}) {
    this.token += 1;
    const token = this.token;
    this._cleanup();
    const kind = cmd && cmd.kind ? cmd.kind : "companion";
    this.root.dataset.stageKind = kind;
    this.current = { kind, cmd, meta, token };
    this.root.dataset.stageToken = String(token);
    if (this.options.onStageKindChange) this.options.onStageKindChange(kind);
    if (kind === "template" || kind === "html") {
      return this._mountFrameStage(kind, cmd, meta, token);
    }
    if (kind === "image") return this._mountImage(cmd, meta, token);
    if (kind === "video") return this._mountVideo(cmd, meta, token);
    return this._mountCompanion(cmd, meta, token);
  }

  async _mountFrameStage(kind, cmd, meta, token) {
    const loading = el("div", "stage-loading", kind === "template" ? "小游戏正在打开…" : "小舞台正在打开…");
    loading.id = "stage-loading";
    this.root.replaceChildren(loading);
    let html = "";
    let args = cmd.args && typeof cmd.args === "object" ? cmd.args : {};
    if (kind === "template") {
      const name = typeof cmd.template === "string" ? cmd.template : "";
      if (!/^[A-Za-z0-9_.-]{1,80}$/.test(name)) {
        this._mountError("模板名字不见了，先和波波玩一会儿吧。", token);
        return;
      }
      if (templateHtmlCache.has(name)) {
        html = templateHtmlCache.get(name);
        stageCacheStats.templateCacheHits += 1;
      } else {
        try {
          const res = await fetch(`/templates/${encodeURIComponent(name)}.html`, { cache: "default", credentials: "same-origin" });
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          html = await res.text();
          templateHtmlCache.set(name, html);
          stageCacheStats.templateFetchCount += 1;
        } catch (e) {
          console.warn("[kids-island] template load failed", name, e && e.message);
          if (token === this.token) this._mountError("这个小游戏还在赶来的路上，先和波波玩一会儿吧。", token);
          return;
        }
      }
    } else {
      html = typeof cmd.html === "string" ? cmd.html : "";
      if (!html.trim()) {
        this._mountError("这个小舞台还没有内容，先和波波玩一会儿吧。", token);
        return;
      }
    }
    if (token !== this.token) return;
    // 测试环境站点代理会剥离字体的 CORS 头，沙箱 iframe（opaque origin）直接取 /fonts 会被拦；
    // 因此把中文字体作为 data URI 注入 srcdoc（CSP font-src 允许 data:），离线也可用。
    const fontUri = await embeddedFontUri();
    if (token !== this.token) return;
    const iframe = document.createElement("iframe");
    iframe.className = "stage-frame";
    iframe.setAttribute("sandbox", "allow-scripts");
    // 最小权限原则：仅内置受信任的 speak_quest 模板声明 microphone 权限，AI 现场 HTML 沙箱保持仅 autoplay
    const allowMic = kind === "template" && cmd.template === "speak_quest";
    iframe.setAttribute("allow", allowMic ? "autoplay; microphone" : "autoplay");
    iframe.setAttribute("title", meta.title || (kind === "template" ? "互动小游戏" : "互动小舞台"));
    iframe.setAttribute("data-testid", "stage-iframe");
    const stageNonce = makeStageNonce();
    iframe.dataset.kind = kind;
    iframe.dataset.template = cmd.template || "";
    iframe.srcdoc = buildTemplateDocument(html, args, fontUri, this.voiceMuted, stageNonce);
    this.iframe = iframe;
    this.iframeReady = false;
    this.stageNonce = stageNonce;
    iframe.addEventListener("load", () => {
      if (token !== this.token || this.iframe !== iframe) return;
      this.iframeReady = true;
      this._flushPendingEvals();
    }, { once: true });
    this.root.replaceChildren(iframe);
  }

  markIframeReady() {
    if (!this.iframe) return;
    this.iframeReady = true;
    this._flushPendingEvals();
  }

  _flushPendingEvals() {
    if (!this.iframe || !this.iframe.contentWindow || !this._pendingEvals.length) return;
    const queued = this._pendingEvals.splice(0);
    for (const item of queued) {
      try {
        this.iframe.contentWindow.postMessage({
          source: "kids-island-parent",
          type: "kids-island:eval",
          request_id: item.requestId,
          code: item.code,
        }, "*");
      } catch (e) { /* ignore */ }
    }
  }

  _mountError(message, token) {
    if (token !== this.token) return;
    this.frameErrors += 1;
    const wrap = el("div", "stage-error");
    wrap.dataset.testid = "stage-error";
    const boboWrap = el("div", "stage-error-bobo");
    const bobo = new BoboView(boboWrap, { outfit: this.options.getOutfit ? this.options.getOutfit() : null, baseState: "curious" });
    const title = el("h3", null, "哎呀，这里卡住啦");
    const p = el("p", null, message || "我们换个舞台试试吧。");
    wrap.append(boboWrap, title, p);
    wrap.addEventListener("click", () => {
      bobo.react("happy", 900);
      if (this.options.onCompanionTap) this.options.onCompanionTap();
    });
    this.bobo = bobo;
    this.root.replaceChildren(wrap);
  }

  async _mountImage(cmd, meta, token) {
    try {
      const mod = await import("./stage-media.js");
      mod.mountImageStage(this, cmd, meta, token);
    } catch (e) {
      if (token === this.token) this._mountError("这张图片暂时打不开，先看看别的吧。", token);
    }
  }

  async _mountVideo(cmd, meta, token) {
    try {
      const mod = await import("./stage-media.js");
      mod.mountVideoStage(this, cmd, meta, token);
    } catch (e) {
      if (token === this.token) this._mountError("这个小短片暂时打不开，先看看别的吧。", token);
    }
  }

  _mountCompanion(cmd, meta, token) {
    const scene = typeof cmd.scene === "string" && /^[a-z0-9_]+$/i.test(cmd.scene) ? cmd.scene : "default";
    const wrap = el("div", "companion-scene");
    wrap.dataset.testid = "companion-stage";
    wrap.dataset.scene = scene;
    wrap.classList.add(`scene-${scene}`);
    const img = document.createElement("img");
    img.className = "scene-img";
    img.alt = "";
    img.src = "/assets/companion-valley.svg";
    img.draggable = false;
    const hint = el("div", "companion-hint", scene === "sleepy" ? "波波困啦，和波波一起休息一下吧" : "点一点波波，和我打招呼");
    hint.dataset.testid = "companion-hint";
    for (let i = 1; i <= 5; i++) wrap.appendChild(el("span", `companion-spark s${i}`));
    const boboWrap = el("div", "companion-bobo");
    boboWrap.dataset.testid = "companion-bobo";
    boboWrap.setAttribute("role", "button");
    boboWrap.setAttribute("tabindex", "0");
    boboWrap.setAttribute("aria-label", "点一点波波");
    const bobo = new BoboView(boboWrap, {
      outfit: this.options.getOutfit ? this.options.getOutfit() : null,
      baseState: scene === "sleepy" ? "sleepy" : "idle",
    });
    this.bobo = bobo;
    const engage = () => {
      bobo.react("happy", 1000);
      if (this.options.onCompanionTap) this.options.onCompanionTap();
    };
    boboWrap.addEventListener("click", engage);
    boboWrap.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); engage(); }
    });
    wrap.append(img, hint, boboWrap);
    if (scene === "sleepy" && typeof this.options.onOpenLessons === "function") {
      const wakeBtn = el("button", "quickplay-more", "休息好啦 · 去选课 →");
      wakeBtn.type = "button";
      wakeBtn.dataset.testid = "sleepy-wake-btn";
      wakeBtn.addEventListener("click", () => this.options.onOpenLessons());
      wrap.appendChild(wakeBtn);
    }
    let renderedQuest = false;
    if (scene !== "sleepy" && typeof this.options.renderDailyQuest === "function") {
      try {
        renderedQuest = !!this.options.renderDailyQuest(wrap, { scene });
        if (renderedQuest) wrap.classList.add("has-quickplay");
      } catch (e) {
        console.warn("[kids-island] renderDailyQuest failed, fallback to quickplay", e && e.message);
      }
    }
    const quickItems = (!renderedQuest && scene !== "sleepy" && typeof this.options.getQuickPlayItems === "function")
      ? (this.options.getQuickPlayItems() || [])
      : [];
    if (Array.isArray(quickItems) && quickItems.length) {
      wrap.classList.add("has-quickplay");
      const qp = el("div", "companion-quickplay");
      qp.dataset.testid = "companion-quickplay";
      const qHead = el("div", "quickplay-head");
      const qTitle = el("span", "quickplay-title", "今日推荐 · 点一下马上开玩");
      const moreBtn = el("button", "quickplay-more", "全部课程 →");
      moreBtn.type = "button";
      moreBtn.dataset.testid = "quick-open-lessons";
      moreBtn.addEventListener("click", () => {
        if (typeof this.options.onOpenLessons === "function") this.options.onOpenLessons();
      });
      qHead.append(qTitle, moreBtn);
      const grid = el("div", "quickplay-grid");
      for (const item of quickItems.slice(0, 3)) {
        const card = el("button", "quick-play-card");
        card.type = "button";
        card.dataset.testid = "quick-play-card";
        card.dataset.lessonId = String(item.lesson_id || "");
        card.dataset.packId = String(item.pack_id || "");
        if (item.domain) card.dataset.domain = String(item.domain);
        const tag = el("span", "quick-play-tag", item.tag || "今日推荐");
        const name = el("span", "quick-play-name", item.title || item.lesson_id || "开始冒险");
        card.append(name, tag);
        card.addEventListener("click", () => {
          if (typeof this.options.onQuickPlay === "function") this.options.onQuickPlay(item);
        });
        grid.appendChild(card);
      }
      qp.append(qHead, grid);
      wrap.appendChild(qp);
    }
    this.root.replaceChildren(wrap);
  }

  act(action, payload) {
    if (!this.current) return false;
    if (this.iframe) {
      try {
        this.iframe.contentWindow.postMessage({ source: "kids-island-parent", type: "kids-island:act", action, payload: payload || {} }, "*");
        return true;
      } catch (e) {
        console.warn("[kids-island] stage.act postMessage failed", e && e.message);
        return false;
      }
    }
    if (this.bobo) {
      if (action === "celebrate" || action === "happy") this.bobo.react("happy", 1200);
      else if (action === "show_hint" || action === "think") this.bobo.react("think", 1800);
      else if (action === "sleepy") this.bobo.react("sleepy", 3000);
      else return false;
      return true;
    }
    if (this.imageState) {
      if (action === "celebrate" || action === "show_hint") {
        const img = this.root.querySelector(".stage-image");
        if (img && img.animate) {
          img.animate([
            { transform: img.style.transform || "none" },
            { transform: `${img.style.transform || ""} scale(1.05)` },
            { transform: img.style.transform || "none" },
          ], { duration: 700, easing: "ease-in-out" });
        }
        return true;
      }
    }
    return false;
  }

  setOutfit(id) {
    if (this.bobo) this.bobo.setOutfit(id);
  }

  setCompanionTalking(on) {
    if (this.bobo) this.bobo.setTalking(on);
  }

  setCompanionState(state) {
    if (this.bobo) this.bobo.setState(state);
  }

  reaction(state, ms) {
    if (this.bobo) this.bobo.react(state, ms);
  }

  evalInSandbox(requestId, code) {
    const kind = this.current ? this.current.kind : "";
    const isFrameKind = kind === "template" || kind === "html";
    if (!this.iframe || !this.iframe.contentWindow) {
      if (isFrameKind) {
        this._pendingEvals.push({ requestId: String(requestId || ""), code: String(code || "") });
        return { sent: true, queued: true };
      }
      return { sent: false, error: "当前舞台不是模板隔离沙箱，拒绝在主窗口执行 JS" };
    }
    if (!this.iframeReady) {
      this._pendingEvals.push({ requestId: String(requestId || ""), code: String(code || "") });
      return { sent: true, queued: true };
    }
    try {
      this.iframe.contentWindow.postMessage({
        source: "kids-island-parent",
        type: "kids-island:eval",
        request_id: String(requestId || ""),
        code: String(code || ""),
      }, "*");
      return { sent: true };
    } catch (e) {
      return { sent: false, error: String((e && e.message) || e) };
    }
  }

  requestHtmlSummary() {
    if (!this.iframe || !this.iframe.contentWindow) return false;
    try {
      this.iframe.contentWindow.postMessage({ source: "kids-island-parent", type: "kids-island:inspect" }, "*");
      return true;
    } catch (e) { return false; }
  }

  captureStage(requestId, reason = "") {
    if (this.iframe && this.iframe.contentWindow) {
      try {
        this.iframe.contentWindow.postMessage({
          source: "kids-island-parent",
          type: "kids-island:capture",
          request_id: String(requestId || ""),
          reason: String(reason || ""),
        }, "*");
        return { mode: "iframe", sent: true };
      } catch (e) { /* fall through */ }
    }
    // 非 iframe 舞台（伙伴态 / 图片 / 视频）按需合成轻量 PNG 快照
    const cv = document.createElement("canvas");
    cv.width = 480;
    cv.height = 320;
    const g = cv.getContext("2d");
    const grad = g.createLinearGradient(0, 0, 480, 320);
    grad.addColorStop(0, "#fff8e7");
    grad.addColorStop(1, "#d8f3ff");
    g.fillStyle = grad;
    g.fillRect(0, 0, 480, 320);
    g.fillStyle = "#4a3423";
    g.font = "bold 20px sans-serif";
    const kind = this.current ? this.current.kind : "companion";
    g.fillText(`小小AI启蒙岛 · ${kind}`, 24, 42);
    const caption = this.root.innerText.replace(/\s+/g, " ").trim().slice(0, 120);
    g.font = "15px sans-serif";
    g.fillStyle = "#7a5430";
    g.fillText(caption || "波波正在主舞台陪伴中", 24, 92);
    return { mode: "local", dataUrl: cv.toDataURL("image/png"), meta: { width: 480, height: 320, kind } };
  }

  isActiveFrame(source) {
    return !!(this.iframe && source && source === this.iframe.contentWindow);
  }

  getStageNonce() {
    return this.stageNonce || null;
  }

  getState() {
    return {
      kind: this.current ? this.current.kind : "none",
      token: this.token,
      scene: this.current && this.current.cmd ? (this.current.cmd.scene || null) : null,
      template: this.current && this.current.cmd ? (this.current.cmd.template || null) : null,
      caption: this.current && this.current.cmd && typeof this.current.cmd.caption === "string" ? this.current.cmd.caption : null,
      videoPlaying: this.videoPlaying,
      hasIframe: !!this.iframe,
      bobo: this.bobo ? this.bobo.getState() : null,
      zoom: this.imageState ? this.imageState.scale : null,
    };
  }
}
