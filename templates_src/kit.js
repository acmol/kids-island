/* 通用模板工具包 Kit：StageBridge 契约、Web Audio 音效、语音、记分与行为上报、SVG 图形。无外部依赖。 */
(function () {
  "use strict";
  var Kit = window.Kit = {};
  var emitted = [];
  var timers = [];
  var audioCtx = null;
  Kit.emitted = emitted;

  /* ---------- 基础工具 ---------- */
  Kit.clamp = function (n, lo, hi) { return Math.max(lo, Math.min(hi, n)); };
  Kit.int = function (v, def, lo, hi) {
    var n = parseInt(v, 10);
    if (!isFinite(n)) n = def;
    return Kit.clamp(n, lo, hi);
  };
  Kit.str = function (v, def, max) {
    if (typeof v !== "string") return def === undefined ? "" : def;
    return v.slice(0, max || 200);
  };
  Kit.isObj = function (v) { return v && typeof v === "object" && !Array.isArray(v); };
  Kit.arr = function (v, max) { return Array.isArray(v) ? v.slice(0, max || 50) : []; };
  Kit.rng = function (seed) {
    var a = (seed === undefined || seed === null || seed === "" ? Math.floor(Math.random() * 4294967296) : parseInt(seed, 10) || 1) >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };
  Kit.shuffle = function (list, rnd) {
    var a = list.slice();
    for (var i = a.length - 1; i > 0; i--) {
      var j = Math.floor((rnd || Math.random)() * (i + 1));
      var t = a[i]; a[i] = a[j]; a[j] = t;
    }
    return a;
  };
  Kit.h = function (tag, attrs, kids) {
    var el = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k === "html") el.innerHTML = v;
      else if (k === "testid") el.setAttribute("data-testid", v);
      else el.setAttribute(k, v === true ? "" : v);
    });
    (kids || []).forEach(function (c) { if (c) el.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return el;
  };
  Kit.$ = function (id) { return document.getElementById(id); };
  Kit.later = function (fn, ms) {
    var t = setTimeout(function () { var i = timers.indexOf(t); if (i >= 0) timers.splice(i, 1); fn(); }, ms);
    timers.push(t);
    return t;
  };
  Kit.clearTimers = function () { timers.forEach(clearTimeout); timers.length = 0; };
  Kit.CN = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十"];
  Kit.cn = function (n) { return Kit.CN[n] !== undefined ? Kit.CN[n] : String(n); };

  /* ---------- 上报 ---------- */
  Kit.emit = function (name, data) {
    emitted.push([name, data]);
    try { window.parent.postMessage({ source: "kids-island-stage", stage: name, data: data }, "*"); } catch (e) { /* ignore */ }
  };

  /* ---------- 音效（Web Audio）与语音 ---------- */
  function ctx() {
    try {
      if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (audioCtx.state === "suspended") audioCtx.resume();
    } catch (e) { audioCtx = null; }
    return audioCtx;
  }
  Kit.tone = function (freq, dur, delay, type, vol) {
    var c = ctx();
    if (!c) return;
    try {
      var t0 = c.currentTime + (delay || 0);
      var osc = c.createOscillator(), g = c.createGain();
      osc.type = type || "triangle"; osc.frequency.value = freq;
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(vol || 0.16, t0 + 0.015);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(g); g.connect(c.destination);
      osc.start(t0); osc.stop(t0 + dur + 0.02);
    } catch (e) { /* ignore */ }
  };
  var SCALE = [523.25, 587.33, 659.25, 783.99, 880, 1046.5, 1174.66, 1318.5];
  Kit.sfx = {
    tap: function () { Kit.tone(520 + Math.random() * 100, 0.08, 0, "sine", 0.12); },
    step: function (n) { Kit.tone(SCALE[(Math.max(1, n) - 1) % SCALE.length] * (n > 8 ? 2 : 1), 0.16, 0, "triangle"); },
    ok: function () { [523.25, 659.25, 783.99, 1046.5].forEach(function (f, i) { Kit.tone(f, i === 3 ? 0.4 : 0.2, i * 0.11, "triangle"); }); },
    soft: function () { Kit.tone(330, 0.16, 0, "sine", 0.12); Kit.tone(262, 0.2, 0.1, "sine", 0.1); },
    pop: function () { Kit.tone(700, 0.07, 0, "sine", 0.14); Kit.tone(980, 0.09, 0.05, "sine", 0.12); },
    whoosh: function () { Kit.tone(300, 0.14, 0, "sawtooth", 0.05); Kit.tone(520, 0.14, 0.05, "sawtooth", 0.04); }
  };
  window.__kitSpeech = [];
  Kit.voiceOn = true;
  Kit.voiceCallMuted = !!window.__kidsVoiceCallMuted;
  Kit.stopSpeech = function () {
    try {
      var s = window.speechSynthesis;
      if (s) s.cancel();
    } catch (e) { /* ignore */ }
  };
  Kit.speak = function (text, lang, opts) {
    if (!text) return;
    if (lang && typeof lang === "object") { opts = lang; lang = undefined; }
    opts = opts || {};
    var userInitiated = !!opts.userInitiated;
    var spoken = String(text);
    window.__kitSpeech.push(spoken);
    if (!userInitiated && (Kit.voiceCallMuted || window.__kidsVoiceCallMuted)) return;
    var bobo = document.querySelector(".bobo");
    if (bobo) { bobo.classList.add("talk"); setTimeout(function () { bobo.classList.remove("talk"); }, Math.min(2600, 500 + spoken.length * 140)); }
    if (!userInitiated && !Kit.voiceOn) return;
    // 用户主动点击的示范播报（如「听波波示范」）在沙箱 iframe 内托管时，委托顶层父窗口播报：
    // 1) 绕开 Chrome/Safari/iOS 沙箱 opaque-origin iframe 中 speechSynthesis 静默失效的问题；
    // 2) 由父窗口在通话期间联动 SupaiSiteSDK.setMuted(true/false) 做麦克风避让，防止自激识别。
    if (userInitiated && isHostedFrame()) {
      Kit.emit("stage.demo_speak", {
        text: spoken,
        target: Kit.str(opts.target, "", 40),
        lang: lang || "zh-CN",
        userInitiated: true
      });
      return;
    }
    try {
      var s = window.speechSynthesis;
      if (!s || typeof window.SpeechSynthesisUtterance !== "function") return;
      if (s.paused && typeof s.resume === "function") s.resume();
      if (s.speaking || s.pending) s.cancel();
      var u = new SpeechSynthesisUtterance(spoken);
      u.lang = lang || "zh-CN"; u.rate = 0.88; u.pitch = 1.2;
      try {
        var voices = s.getVoices ? (s.getVoices() || []) : [];
        var zh = voices.find(function (v) { return /^zh/i.test(v.lang) || /Chinese|中文|普通话/i.test(v.name || ""); });
        if (zh) u.voice = zh;
      } catch (e2) { /* ignore */ }
      window.__kitLastUtterance = u;
      s.speak(u);
    } catch (e) { /* ignore */ }
  };

  /* ---------- 动效 ---------- */
  Kit.confetti = function (n) {
    var colors = ["#ff8fa3", "#ffd166", "#8ce99a", "#7fd8f5", "#c4a1ff", "#ffb347"];
    for (var i = 0; i < (n || 26); i++) {
      var c = document.createElement("span");
      c.className = "confetti";
      c.style.left = (6 + Math.random() * 88) + "%";
      c.style.top = (-8 - Math.random() * 14) + "%";
      c.style.background = colors[i % colors.length];
      c.style.animationDuration = (0.9 + Math.random() * 0.8) + "s";
      c.style.animationDelay = (Math.random() * 0.25) + "s";
      document.body.appendChild(c);
      (function (node) { setTimeout(function () { node.remove(); }, 2200); })(c);
    }
  };
  Kit.restart = function (el, cls) { if (!el) return; el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); };
  Kit.shake = function (el) { Kit.restart(el, "shake"); };
  Kit.hop = function (el) { Kit.restart(el, "hopy"); };
  Kit.say = function (html, opts) {
    opts = opts || {};
    var el = Kit.$("hint");
    if (!el) return;
    if (opts.text !== undefined) el.textContent = opts.text; else el.innerHTML = html;
    el.classList.add("show");
    if (opts.speak) Kit.speak(opts.speak === true ? el.textContent : opts.speak);
  };
  Kit.flash = function (text, soft) {
    var el = Kit.$("feedback");
    if (!el) return;
    el.textContent = text;
    el.classList.toggle("soft", !!soft);
    el.classList.add("show");
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.classList.remove("show"); }, 1300);
  };
  Kit.bobo = function (cls, ms) {
    var b = document.querySelector(".bobo");
    if (!b) return;
    Kit.restart(b, cls);
    setTimeout(function () { b.classList.remove(cls); }, ms || 700);
  };
  Kit.progress = function (total, idx) {
    var p = Kit.$("progress");
    if (!p) return;
    p.innerHTML = "";
    for (var i = 0; i < total; i++) p.appendChild(Kit.h("i", { class: i < idx ? "done" : i === idx ? "on" : "" }));
  };
  Kit.theme = function (t) {
    var ok = ["meadow", "ocean", "forest", "night"];
    document.body.dataset.theme = ok.indexOf(t) >= 0 ? t : "meadow";
  };
  Kit.chrome = function (title) {
    document.body.insertAdjacentHTML("afterbegin",
      '<div class="deco" aria-hidden="true"><span class="cloud c1"></span><span class="cloud c2"></span><div class="meadow"></div></div>');
    var app = Kit.$("app");
    app.insertAdjacentHTML("afterbegin",
      '<div class="top"><div class="badge"><span class="dot"></span><span id="badge-text" data-testid="badge"></span></div><div class="progress" id="progress" data-testid="progress" aria-hidden="true"></div></div>');
    app.insertAdjacentHTML("beforeend",
      '<div class="dock"><div class="bobo" aria-hidden="true"><i></i></div><div class="hint" id="hint" data-testid="hint" role="status"></div></div><div class="feedback" id="feedback" data-testid="feedback" role="status"></div>');
    Kit.$("badge-text").textContent = title;
  };

  /* ---------- SVG 图形 token ---------- */
  var COLORS = {
    red: ["#ff6b6b", "#c94444"], orange: ["#ffa04a", "#d97734"], yellow: ["#ffd75e", "#d4a017"], green: ["#7fd47a", "#4ba557"],
    blue: ["#6cc4ee", "#3f93c4"], purple: ["#b794f6", "#7f5ccc"], pink: ["#ff9fc0", "#d9647f"], brown: ["#c98b4e", "#8f5d2c"],
    gray: ["#b8c0cc", "#7d8794"], cream: ["#fff0cf", "#d6a356"], white: ["#ffffff", "#b9b9b9"], black: ["#4a4a55", "#22222a"]
  };
  var DEFAULT_COLOR = { circle: "red", square: "blue", triangle: "green", star: "yellow", heart: "pink", drop: "blue", moon: "yellow",
    diamond: "purple", flower: "pink", egg: "cream", apple: "red", fish: "orange", leaf: "green", cloud: "white", sun: "yellow", bone: "cream" };
  var SHAPES = {
    circle: function (f, s) { return '<circle cx="50" cy="50" r="38" fill="' + f + '" stroke="' + s + '" stroke-width="6"/>'; },
    square: function (f, s) { return '<rect x="14" y="14" width="72" height="72" rx="14" fill="' + f + '" stroke="' + s + '" stroke-width="6"/>'; },
    triangle: function (f, s) { return '<path d="M50 12 L90 84 L10 84 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6" stroke-linejoin="round"/>'; },
    star: function (f, s) { return '<path d="M50 8 L62 36 L92 38 L69 58 L77 88 L50 71 L23 88 L31 58 L8 38 L38 36 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>'; },
    heart: function (f, s) { return '<path d="M50 86 C10 58 8 28 28 20 C40 16 48 24 50 32 C52 24 60 16 72 20 C92 28 90 58 50 86 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6" stroke-linejoin="round"/>'; },
    drop: function (f, s) { return '<path d="M50 8 C50 8 16 46 16 64 C16 82 31 92 50 92 C69 92 84 82 84 64 C84 46 50 8 50 8 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6" stroke-linejoin="round"/>'; },
    moon: function (f, s) { return '<path d="M66 10 C40 14 24 34 24 56 C24 78 42 92 64 90 C48 84 40 70 40 54 C40 38 50 22 66 10 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>'; },
    diamond: function (f, s) { return '<path d="M50 8 L90 50 L50 92 L10 50 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6" stroke-linejoin="round"/>'; },
    flower: function (f, s) {
      var p = "";
      for (var i = 0; i < 5; i++) { var a = (i * 72 - 90) * Math.PI / 180; p += '<circle cx="' + (50 + 26 * Math.cos(a)).toFixed(1) + '" cy="' + (50 + 26 * Math.sin(a)).toFixed(1) + '" r="19" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>'; }
      return p + '<circle cx="50" cy="50" r="13" fill="#ffd75e" stroke="#d4a017" stroke-width="4"/>';
    },
    egg: function (f, s) {
      return '<path d="M50 8 C72 8 86 40 86 62 C86 82 70 92 50 92 C30 92 14 82 14 62 C14 40 28 8 50 8 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6"/>' +
        '<circle cx="38" cy="46" r="7" fill="#9fe2b7"/><circle cx="60" cy="62" r="6" fill="#ffc0ab"/><circle cx="46" cy="72" r="4" fill="#9fe2b7"/>';
    },
    apple: function (f, s) {
      return '<path d="M50 28 C30 14 8 30 14 58 C19 82 36 94 50 88 C64 94 81 82 86 58 C92 30 70 14 50 28 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6" stroke-linejoin="round"/>' +
        '<path d="M50 28 C50 18 54 12 60 8" stroke="#8f5d2c" stroke-width="6" fill="none" stroke-linecap="round"/><path d="M56 14 C66 8 78 12 78 20 C68 24 60 20 56 14 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="3"/>';
    },
    fish: function (f, s) {
      return '<path d="M82 50 L98 32 L98 68 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>' +
        '<ellipse cx="46" cy="50" rx="38" ry="26" fill="' + f + '" stroke="' + s + '" stroke-width="6"/><circle cx="28" cy="44" r="5" fill="#33323a"/>';
    },
    leaf: function (f, s) {
      return '<path d="M14 86 C10 40 40 10 88 12 C90 60 60 90 14 86 Z" fill="' + f + '" stroke="' + s + '" stroke-width="6" stroke-linejoin="round"/><path d="M16 84 C36 60 54 40 76 24" stroke="' + s + '" stroke-width="4" fill="none" stroke-linecap="round"/>';
    },
    cloud: function (f, s) {
      return '<path d="M26 74 C8 74 6 50 24 48 C24 28 52 22 60 40 C74 32 92 46 84 62 C94 66 90 76 78 74 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>';
    },
    sun: function (f, s) {
      var r = "";
      for (var i = 0; i < 8; i++) { var a = i * 45 * Math.PI / 180; r += '<line x1="' + (50 + 34 * Math.cos(a)).toFixed(1) + '" y1="' + (50 + 34 * Math.sin(a)).toFixed(1) + '" x2="' + (50 + 46 * Math.cos(a)).toFixed(1) + '" y2="' + (50 + 46 * Math.sin(a)).toFixed(1) + '" stroke="' + s + '" stroke-width="6" stroke-linecap="round"/>'; }
      return r + '<circle cx="50" cy="50" r="26" fill="' + f + '" stroke="' + s + '" stroke-width="6"/>';
    },
    bone: function (f, s) {
      return '<path d="M26 34 C14 26 8 40 18 46 C8 52 14 68 28 62 L72 62 C86 68 92 52 82 46 C92 40 86 26 74 34 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>';
    }
  };
  Kit.SHAPES = Object.keys(SHAPES);
  Kit.COLORS = Object.keys(COLORS);
  function darken(hex) {
    var m = /^#([0-9a-f]{6})$/i.exec(hex);
    if (!m) return "#555";
    var n = parseInt(m[1], 16);
    var r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    return "rgb(" + Math.round(r * 0.7) + "," + Math.round(g * 0.7) + "," + Math.round(b * 0.7) + ")";
  }
  /* "star" / "star:red" / "apple:#ff0000" 画成 SVG；其他字符串当作文字/数字（textContent，不解析 HTML）。 */
  Kit.parseToken = function (spec) {
    spec = typeof spec === "string" ? spec : "";
    var parts = spec.split(":");
    var shape = parts[0].trim().toLowerCase();
    if (!SHAPES[shape] || parts.length > 2) return { shape: null, text: spec.slice(0, 12) };
    var col = (parts[1] || DEFAULT_COLOR[shape] || "gray").trim().toLowerCase();
    var pair = COLORS[col];
    if (!pair) pair = /^#[0-9a-f]{6}$/i.test(col) ? [col, darken(col)] : COLORS[DEFAULT_COLOR[shape] || "gray"];
    return { shape: shape, fill: pair[0], stroke: pair[1], key: shape + ":" + (COLORS[col] ? col : /^#[0-9a-f]{6}$/i.test(col) ? col : DEFAULT_COLOR[shape]) };
  };
  Kit.token = function (spec) {
    var t = Kit.parseToken(spec);
    var span = document.createElement("span");
    span.className = "tok";
    if (t.shape) span.innerHTML = '<svg viewBox="0 0 100 100" aria-hidden="true">' + SHAPES[t.shape](t.fill, t.stroke) + "</svg>";
    else { var s = document.createElement("span"); s.className = "txt"; s.textContent = t.text; span.appendChild(s); }
    span.dataset.key = t.key || t.text;
    return span;
  };
  Kit.tokenKey = function (spec) { var t = Kit.parseToken(spec); return t.key || t.text; };

  /* 安全 SVG：只保留白名单标签/属性，剔除脚本、事件、外链（args 可能来自 AI 现场生成）。 */
  var SVG_TAGS = { svg: 1, g: 1, path: 1, circle: 1, ellipse: 1, rect: 1, line: 1, polyline: 1, polygon: 1, text: 1, tspan: 1, defs: 1, lineargradient: 1, radialgradient: 1, stop: 1 };
  var SVG_ATTRS = { viewbox: 1, d: 1, cx: 1, cy: 1, r: 1, rx: 1, ry: 1, x: 1, y: 1, x1: 1, y1: 1, x2: 1, y2: 1, width: 1, height: 1, points: 1, fill: 1, stroke: 1,
    "stroke-width": 1, "stroke-linecap": 1, "stroke-linejoin": 1, "stroke-dasharray": 1, opacity: 1, transform: 1, "font-size": 1, "text-anchor": 1, "font-family": 1,
    offset: 1, "stop-color": 1, "stop-opacity": 1, id: 1, "fill-opacity": 1, "stroke-opacity": 1, "fill-rule": 1, dx: 1, dy: 1, gradientunits: 1, "xmlns": 1 };
  Kit.cleanSvg = function (markup) {
    if (typeof markup !== "string" || markup.length > 12000) return null;
    try {
      var doc = new DOMParser().parseFromString(markup, "image/svg+xml");
      var root = doc.documentElement;
      if (!root || root.nodeName.toLowerCase() !== "svg" || doc.getElementsByTagName("parsererror").length) return null;
      (function walk(node) {
        Array.prototype.slice.call(node.childNodes).forEach(function (ch) {
          if (ch.nodeType === 3) return;
          if (ch.nodeType !== 1 || !SVG_TAGS[ch.localName.toLowerCase()]) { node.removeChild(ch); return; }
          Array.prototype.slice.call(ch.attributes).forEach(function (a) {
            var n = a.name.toLowerCase(), v = a.value;
            if (!SVG_ATTRS[n] || /url\s*\(\s*['"]?\s*(?!#)/i.test(v) || /javascript:|data:/i.test(v)) ch.removeAttribute(a.name);
          });
          walk(ch);
        });
      })(root);
      Array.prototype.slice.call(root.attributes).forEach(function (a) { if (!SVG_ATTRS[a.name.toLowerCase()]) root.removeAttribute(a.name); });
      root.setAttribute("viewBox", root.getAttribute("viewBox") || "0 0 100 100");
      root.removeAttribute("width"); root.removeAttribute("height");
      return document.importNode(root, true);
    } catch (e) { return null; }
  };

  /* ---------- 记分与行为事件 ---------- */
  Kit.Run = function (template, opts) {
    opts = opts || {};
    this.template = template;
    this.startedAt = Date.now();
    this.attempts = 0; this.wrongCount = 0; this.hintsUsed = 0; this.consecutive = 0;
    this.details = []; this.finished = false;
    this.idleSec = Kit.int(opts.idleSec, 20, 1, 600);
    this.lastTouch = Date.now(); this.idleFired = false;
    var self = this;
    this._iv = setInterval(function () {
      if (self.finished) return;
      var idle = (Date.now() - self.lastTouch) / 1000;
      if (idle >= self.idleSec && !self.idleFired) {
        self.idleFired = true;
        Kit.emit("stage.idle", { template: template, idle_sec: Math.round(idle) });
      }
    }, 500);
  };
  Kit.Run.prototype.touch = function () { this.lastTouch = Date.now(); this.idleFired = false; };
  Kit.Run.prototype.right = function () { this.attempts += 1; this.consecutive = 0; this.touch(); };
  Kit.Run.prototype.wrong = function (detail, selected, expected) {
    this.attempts += 1; this.wrongCount += 1; this.consecutive += 1; this.touch();
    if (this.details.length < 50) this.details.push(detail || {});
    Kit.emit("stage.wrong", { template: this.template, selected: selected === undefined ? null : selected, expected: expected === undefined ? null : expected, consecutive_wrong: this.consecutive });
    return this.consecutive;
  };
  Kit.Run.prototype.hint = function () { this.hintsUsed += 1; this.touch(); };
  Kit.Run.prototype.score = function () { return Kit.clamp(100 - this.wrongCount * 12 - this.hintsUsed * 4, 40, 100); };
  Kit.Run.prototype.finish = function (extra) {
    if (this.finished) return null;
    this.finished = true;
    clearInterval(this._iv);
    var r = { template: this.template, score: this.score(), attempts: this.attempts, wrong_count: this.wrongCount, hints_used: this.hintsUsed,
      duration_sec: Math.max(1, Math.round((Date.now() - this.startedAt) / 1000)), wrong_details: this.details };
    Object.keys(extra || {}).forEach(function (k) { r[k] = extra[k]; });
    Kit.emit("lesson.result", r);
    return r;
  };
  Kit.Run.prototype.dispose = function () { clearInterval(this._iv); };

  /* ---------- 结构化状态上报（供常驻 Agent 实时查询，零截图流量） ---------- */
  Kit.reportState = function (stateObj) {
    if (!Kit.isObj(stateObj)) return;
    var summary = null;
    try {
      var btns = [];
      document.querySelectorAll("button,[role=button]").forEach(function (b) {
        if (btns.length >= 16) return;
        var r = b.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return;
        btns.push({ testid: b.getAttribute("data-testid") || null, text: (b.textContent || "").trim().slice(0, 24), disabled: !!b.disabled });
      });
      summary = {
        title: document.title || "",
        prompt: (document.querySelector("[data-testid=prompt]") || {}).textContent || "",
        hint: (document.querySelector("[data-testid=hint]") || {}).textContent || "",
        text_preview: ((document.body && document.body.innerText) || "").replace(/\s+/g, " ").trim().slice(0, 320),
        buttons: btns
      };
    } catch (e) {}
    Kit.emit("stage.state", Object.assign({}, stateObj, summary ? { _html_summary: summary } : {}));
  };

  /* ---------- 幼儿口语宽松匹配器（纯函数，数字/汉字/图形颜色容错） ---------- */
  var VM = Kit.voiceMatch = {};
  var FILLER_PRE = ["我选的是", "我觉得是", "应该是", "答案是", "一共有", "还剩下", "还剩", "这个是", "那个是", "等于", "这是", "那是", "它是", "我选", "一共", "还有", "选", "是", "有"];
  var FILLER_SUF = ["啊", "呀", "哦", "呢", "吧", "啦", "嘛", "嗯", "呃", "哈", "哒", "咯", "的", "个", "只", "颗", "朵", "块", "条", "张", "把", "根", "片", "份", "声"];
  var CN_DIGIT = { "零": 0, "〇": 0, "洞": 0, "一": 1, "幺": 1, "二": 2, "两": 2, "俩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9 };
  var FUZZY_DIGIT = {
    "零": 0, "林": 0, "铃": 0, "灵": 0, "领": 0,
    "一": 1, "衣": 1, "医": 1, "椅": 1, "依": 1, "姨": 1, "亿": 1, "易": 1,
    "二": 2, "两": 2, "俩": 2, "儿": 2, "耳": 2, "饿": 2, "尔": 2,
    "三": 3, "山": 3, "伞": 3, "散": 3, "杉": 3, "删": 3,
    "四": 4, "寺": 4, "死": 4, "似": 4, "思": 4, "斯": 4, "私": 4, "是": 4,
    "五": 5, "午": 5, "舞": 5, "武": 5, "屋": 5, "乌": 5, "呜": 5, "捂": 5, "吴": 5,
    "六": 6, "溜": 6, "流": 6, "柳": 6, "留": 6, "刘": 6, "陆": 6,
    "七": 7, "气": 7, "起": 7, "奇": 7, "期": 7, "妻": 7, "漆": 7, "齐": 7, "骑": 7,
    "八": 8, "吧": 8, "爸": 8, "拔": 8, "把": 8, "芭": 8, "巴": 8, "趴": 8,
    "九": 9, "久": 9, "酒": 9, "就": 9, "救": 9, "旧": 9, "舅": 9, "究": 9,
    "十": 10, "时": 10, "石": 10, "实": 10, "食": 10, "师": 10, "狮": 10, "拾": 10, "使": 10, "史": 10
  };
  var HOMOPHONE_GROUPS = [
    "日热入", "月乐越悦跃", "水睡谁税", "火活伙获", "山三衫杉伞散", "木目母牧幕",
    "大打搭达", "小笑晓校", "人仁忍任", "口扣抠", "手首守受", "天添甜田",
    "花划滑华", "鱼雨玉宇语羽", "星心兴新辛猩", "云匀运", "熊雄胸", "风峰丰封",
    "泡跑炮抱", "圆园元原源", "方房防芳", "红宏洪虹", "黄皇晃", "蓝兰篮栏",
    "绿律滤", "粉分芬", "紫子字仔", "白百柏", "黑嘿", "橙成城诚橘菊"
  ];
  var CHAR_CANON = {};
  HOMOPHONE_GROUPS.forEach(function (grp, idx) {
    Array.from(grp).forEach(function (ch) { if (!CHAR_CANON[ch]) CHAR_CANON[ch] = "G" + idx; });
  });
  var WORD_EQUIV = [
    ["苹果", "平果", "频果", "苹国"],
    ["香蕉", "香焦", "像焦"],
    ["西瓜", "稀瓜", "吸瓜"],
    ["太阳", "太羊", "日", "大太阳"],
    ["月亮", "越亮", "月", "弯弯月亮", "小月亮"],
    ["星星", "心心", "猩猩", "五角星", "小星星", "星"],
    ["小鱼", "小雨", "鱼", "金鱼"],
    ["花朵", "小花", "花", "红花", "粉花"],
    ["树叶", "树夜", "叶子", "绿叶", "小叶子"],
    ["小熊", "小雄", "熊", "大熊", "狗熊"],
    ["风车", "小风车", "大风车", "风扯"],
    ["泡泡", "大泡泡", "小泡泡", "抱抱"],
    ["彩虹", "小彩虹", "七色彩虹"],
    ["乌云", "小乌云", "黑云", "云朵", "白云", "云"],
    ["水滴", "小水滴", "雨滴", "水珠", "水"],
    ["爱心", "红心", "桃心", "心形", "心"],
    ["圆形", "圆圈", "圈圈", "圆球", "球", "圆"],
    ["正方形", "方形", "方块", "方框", "正方"],
    ["三角形", "三角"],
    ["菱形", "钻石", "宝石"],
    ["鸡蛋", "恐龙蛋", "蛋"],
    ["骨头", "小骨头"],
    ["红色", "红"], ["黄色", "黄"], ["蓝色", "蓝"], ["绿色", "绿"],
    ["粉色", "粉红", "粉"], ["紫色", "紫"], ["橙色", "橘色", "橙", "橘"],
    ["白色", "白"], ["黑色", "黑"], ["棕色", "咖啡色", "棕"]
  ];
  var COLOR_WORDS = {
    red: ["红", "红色"], orange: ["橙", "橙色", "橘", "橘色"], yellow: ["黄", "黄色"],
    green: ["绿", "绿色"], blue: ["蓝", "蓝色"], purple: ["紫", "紫色"],
    pink: ["粉", "粉色", "粉红"], brown: ["棕", "棕色", "咖啡色"], gray: ["灰", "灰色"],
    cream: ["米色", "奶油", "浅黄"], white: ["白", "白色"], black: ["黑", "黑色"]
  };
  var SHAPE_WORDS = {
    circle: ["圆形", "圆圈", "圈圈", "圆球", "圆", "球"],
    square: ["正方形", "方形", "方块", "方框", "方"],
    triangle: ["三角形", "三角"],
    star: ["五角星", "小星星", "星星", "星"],
    heart: ["爱心", "红心", "桃心", "心形", "心"],
    drop: ["水滴", "小水滴", "雨滴", "水珠", "水"],
    moon: ["月亮", "弯月", "月"],
    diamond: ["菱形", "钻石", "宝石"],
    flower: ["花朵", "小花", "花"],
    egg: ["鸡蛋", "恐龙蛋", "蛋"],
    apple: ["苹果", "平果"],
    fish: ["小鱼", "鱼"],
    leaf: ["树叶", "叶子", "绿叶", "叶"],
    cloud: ["白云", "云朵", "云"],
    sun: ["太阳", "日"],
    bone: ["骨头", "小骨头"]
  };

  VM.normalize = function (text) {
    if (text === null || text === undefined) return "";
    var s = String(text).toLowerCase();
    s = s.replace(/[０-９]/g, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xFEE0); });
    s = s.replace(/[\s，。！？、,.!?;:：；"'“”‘’（）()\[\]【】~～\-—_+]/g, "");
    return s;
  };
  VM.clean = function (text) {
    var s = VM.normalize(text);
    if (!s) return "";
    var changed = true;
    while (changed && s.length > 1) {
      changed = false;
      for (var i = 0; i < FILLER_PRE.length; i++) {
        var pre = FILLER_PRE[i];
        if (s.length > pre.length && s.indexOf(pre) === 0) { s = s.slice(pre.length); changed = true; break; }
      }
      if (changed) continue;
      for (var j = 0; j < FILLER_SUF.length; j++) {
        var suf = FILLER_SUF[j];
        if (s.length > suf.length && s.slice(-suf.length) === suf) { s = s.slice(0, -suf.length); changed = true; break; }
      }
    }
    return s;
  };
  function parseCnExact(s) {
    if (!s) return null;
    if (s === "十") return 10;
    if (s.length === 1 && CN_DIGIT[s] !== undefined) return CN_DIGIT[s];
    var idx = s.indexOf("十");
    if (idx >= 0) {
      var left = s.slice(0, idx), right = s.slice(idx + 1);
      var tens = 1;
      if (left) { if (left.length !== 1 || CN_DIGIT[left] === undefined) return null; tens = CN_DIGIT[left]; }
      var ones = 0;
      if (right) { if (right.length !== 1 || CN_DIGIT[right] === undefined) return null; ones = CN_DIGIT[right]; }
      return tens * 10 + ones;
    }
    if (s === "一百" || s === "百") return 100;
    return null;
  }
  VM.parseNumber = function (text) {
    var raw = VM.normalize(text);
    if (!raw) return null;
    var m = raw.match(/\d{1,3}/);
    if (m) {
      var n = parseInt(m[0], 10);
      if (isFinite(n) && n >= 0 && n <= 999) return n;
    }
    var c = VM.clean(raw);
    var exact = parseCnExact(c);
    if (exact !== null) return exact;
    var cnChunk = raw.match(/[零〇洞一幺二两俩三四五六七八九十]{1,3}/g);
    if (cnChunk) {
      for (var k = cnChunk.length - 1; k >= 0; k--) {
        var v = parseCnExact(cnChunk[k]);
        if (v !== null) return v;
      }
    }
    if (c.length === 1 && FUZZY_DIGIT[c] !== undefined) return FUZZY_DIGIT[c];
    if (c.length === 2) {
      if (c[0] === "十" && FUZZY_DIGIT[c[1]] !== undefined && FUZZY_DIGIT[c[1]] < 10) return 10 + FUZZY_DIGIT[c[1]];
      if (c[1] === "十" && FUZZY_DIGIT[c[0]] !== undefined && FUZZY_DIGIT[c[0]] < 10) return FUZZY_DIGIT[c[0]] * 10;
      if (FUZZY_DIGIT[c[0]] !== undefined && c[0] === c[1]) return FUZZY_DIGIT[c[0]];
    }
    if (raw.length === 1 && FUZZY_DIGIT[raw] !== undefined) return FUZZY_DIGIT[raw];
    return null;
  };
  VM.matchNumber = function (input, expected, alternatives) {
    var target = Number(expected);
    var list = [input].concat(Array.isArray(alternatives) ? alternatives : []);
    var firstParsed = null;
    for (var i = 0; i < list.length; i++) {
      var p = VM.parseNumber(list[i]);
      if (firstParsed === null && p !== null) firstParsed = p;
      if (p !== null && p === target) return { matched: true, parsed: p, raw: String(list[i] || "") };
    }
    return { matched: false, parsed: firstParsed, raw: String(input || "") };
  };
  function canonStr(s) { return Array.from(s).map(function (ch) { return CHAR_CANON[ch] || ch; }).join("|"); }
  function expandTargets(targets) {
    var base = Array.isArray(targets) ? targets : [targets];
    var out = [];
    function add(w) { var nw = VM.normalize(w); if (nw && out.indexOf(nw) < 0) out.push(nw); }
    base.forEach(function (t) {
      if (t === null || t === undefined) return;
      var s = VM.normalize(t);
      if (!s) return;
      add(s);
      var num = parseCnExact(s);
      if (num === null && /^\d{1,2}$/.test(s)) num = parseInt(s, 10);
      if (num !== null && num >= 0 && num <= 20) { add(String(num)); add(Kit.cn(num)); if (num === 2) add("两"); }
      WORD_EQUIV.forEach(function (grp) { if (grp.indexOf(s) >= 0) grp.forEach(add); });
    });
    return out;
  }
  function charOverlap(a, b) {
    var ca = Array.from(a).map(function (ch) { return CHAR_CANON[ch] || ch; });
    var cb = Array.from(b).map(function (ch) { return CHAR_CANON[ch] || ch; });
    if (!cb.length) return 0;
    var hit = 0, used = {};
    cb.forEach(function (tok) {
      for (var i = 0; i < ca.length; i++) {
        if (!used[i] && ca[i] === tok) { used[i] = true; hit += 1; break; }
      }
    });
    return hit / cb.length;
  }
  VM.matchText = function (input, targets, opts) {
    opts = opts || {};
    var alts = [input].concat(Array.isArray(opts.alternatives) ? opts.alternatives : []);
    var expanded = expandTargets(targets);
    if (!expanded.length) return { matched: false, raw: String(input || "") };
    for (var i = 0; i < alts.length; i++) {
      var raw = VM.normalize(alts[i]);
      if (!raw) continue;
      var cl = VM.clean(raw) || raw;
      for (var j = 0; j < expanded.length; j++) {
        var tg = expanded[j];
        if (raw === tg || cl === tg) return { matched: true, matchedTarget: tg, mode: "exact", raw: String(alts[i]) };
        if (tg.length >= 2 && (raw.indexOf(tg) >= 0 || cl.indexOf(tg) >= 0)) return { matched: true, matchedTarget: tg, mode: "contains", raw: String(alts[i]) };
        if (tg.length === 1 && cl.length <= 4 && cl.indexOf(tg) >= 0) return { matched: true, matchedTarget: tg, mode: "contains", raw: String(alts[i]) };
      }
      var rawC = canonStr(raw), clC = canonStr(cl);
      for (var k = 0; k < expanded.length; k++) {
        var tg2 = expanded[k], tgC = canonStr(tg2);
        if (rawC === tgC || clC === tgC) return { matched: true, matchedTarget: tg2, mode: "homophone", raw: String(alts[i]) };
        if (tg2.length >= 2 && (rawC.indexOf(tgC) >= 0 || clC.indexOf(tgC) >= 0)) return { matched: true, matchedTarget: tg2, mode: "homophone", raw: String(alts[i]) };
        if (tg2.length === 1 && cl.length <= 2 && clC.indexOf(tgC) >= 0) return { matched: true, matchedTarget: tg2, mode: "homophone", raw: String(alts[i]) };
        if (tg2.length >= 3 && charOverlap(cl, tg2) >= 0.7) return { matched: true, matchedTarget: tg2, mode: "phrase", raw: String(alts[i]) };
      }
      var numStr = expanded.find(function (x) { return /^\d{1,2}$/.test(x); });
      if (numStr !== undefined) {
        var numTarget = Number(numStr);
        if (isFinite(numTarget) && VM.parseNumber(raw) === numTarget) return { matched: true, matchedTarget: String(numTarget), mode: "number", raw: String(alts[i]) };
      }
    }
    return { matched: false, raw: String(input || "") };
  };
  VM.tokenAliases = function (spec, allSpecs) {
    var t = Kit.parseToken(spec);
    if (!t.shape) return t.text ? [t.text] : [];
    var colKey = (t.key || "").split(":")[1] || "";
    var cw = COLOR_WORDS[colKey] || [];
    var sw = SHAPE_WORDS[t.shape] || [t.shape];
    var out = [];
    cw.forEach(function (c) { sw.forEach(function (s) { out.push(c + s); out.push(c + "的" + s); }); });
    var peers = Array.isArray(allSpecs) ? allSpecs.map(Kit.parseToken) : [];
    var sameShape = peers.filter(function (p) { return p.shape === t.shape; });
    var sameColor = peers.filter(function (p) { return ((p.key || "").split(":")[1] || "") === colKey; });
    if (sameShape.length <= 1) sw.forEach(function (s) { out.push(s); });
    if (cw.length && sameColor.length <= 1) cw.forEach(function (c) { out.push(c); });
    return out;
  };
  VM.tokenLabel = function (spec) {
    var t = Kit.parseToken(spec);
    if (!t.shape) return t.text || "";
    var colKey = (t.key || "").split(":")[1] || "";
    var c = (COLOR_WORDS[colKey] && COLOR_WORDS[colKey][0]) || "";
    var s = (SHAPE_WORDS[t.shape] && SHAPE_WORDS[t.shape][0]) || t.shape;
    return c + s;
  };

  /* ---------- 常开通话事件通道（接收父窗口 VoiceCallClient 推送；独立打开支持本地 WebAudio 音量回退） ---------- */
  var MIC_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>';
  var vcState = { enabled: true, status: "standby", active: false, micActive: false, policyBlocked: false };
  var vcListeners = { state: [], level: [], transcript: [] };
  var localStream = null, localAudioCtx = null, localTimer = null;

  function isHostedFrame() {
    try { return !!(window.supai && Kit.isObj(window.supai.args) && window.parent && window.parent !== window); } catch (e) { return false; }
  }
  function stopLocalMic() {
    if (localTimer) { clearInterval(localTimer); localTimer = null; }
    if (localStream) { try { localStream.getTracks().forEach(function (t) { t.stop(); }); } catch (e) {} localStream = null; }
    if (localAudioCtx) { try { localAudioCtx.close(); } catch (e) {} localAudioCtx = null; }
  }

  Kit.VoiceCall = {
    MIC_SVG: MIC_SVG,
    isHosted: isHostedFrame,
    getState: function () { return Object.assign({}, vcState); },
    on: function (kind, fn) { if (vcListeners[kind] && typeof fn === "function") vcListeners[kind].push(fn); },
    clearListeners: function () { vcListeners.state = []; vcListeners.level = []; vcListeners.transcript = []; stopLocalMic(); },
    requestStart: function () {
      if (isHostedFrame()) { Kit.emit("voice.request_call", {}); return; }
      if (localStream || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
        localStream = stream;
        var AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        localAudioCtx = new AC();
        if (localAudioCtx.state === "suspended") localAudioCtx.resume().catch(function () {});
        var src = localAudioCtx.createMediaStreamSource(stream);
        var an = localAudioCtx.createAnalyser();
        an.fftSize = 256;
        src.connect(an);
        var buf = new Float32Array(an.fftSize);
        vcState = Object.assign({}, vcState, { enabled: true, active: true, micActive: true, status: "mic_only" });
        vcListeners.state.forEach(function (fn) { try { fn(vcState); } catch (e) {} });
        localTimer = setInterval(function () {
          an.getFloatTimeDomainData(buf);
          var sum = 0;
          for (var i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
          var rms = Math.sqrt(sum / buf.length);
          var lv = Math.min(1, Number((rms * 3.8).toFixed(3)));
          var payload = { level: lv, rms: rms, bars: [lv * 0.7, lv, Math.min(1, lv * 1.15), lv * 0.85, lv * 0.6] };
          vcListeners.level.forEach(function (fn) { try { fn(payload); } catch (e) {} });
        }, 55);
      }).catch(function () {
        vcState = Object.assign({}, vcState, { active: false, micActive: false, status: "denied" });
        vcListeners.state.forEach(function (fn) { try { fn(vcState); } catch (e) {} });
      });
    },
    _onParent: function (action, payload) {
      if (action === "voice.tts_mute") {
        var muted = !!(payload && payload.muted);
        Kit.voiceCallMuted = muted;
        window.__kidsVoiceCallMuted = muted;
        if (muted || (payload && payload.cancel)) Kit.stopSpeech();
        return true;
      }
      if (action === "voice.call_state") {
        vcState = Object.assign({}, vcState, payload || {});
        if (payload && typeof payload.voiceCallMuted === "boolean") {
          Kit.voiceCallMuted = payload.voiceCallMuted;
          window.__kidsVoiceCallMuted = payload.voiceCallMuted;
          if (Kit.voiceCallMuted) Kit.stopSpeech();
        }
        vcListeners.state.forEach(function (fn) { try { fn(vcState); } catch (e) {} });
        return true;
      }
      if (action === "voice.level") {
        vcListeners.level.forEach(function (fn) { try { fn(payload || {}); } catch (e) {} });
        return true;
      }
      if (action === "voice.transcript") {
        vcListeners.transcript.forEach(function (fn) { try { fn(payload || {}); } catch (e) {} });
        return true;
      }
      return false;
    },
    /* 现有关卡嵌入的轻量语音答题提示胶囊（不占额外行高） */
    mountCue: function (opts) {
      opts = opts || {};
      var labelText = opts.label || "可直接说答案";
      var btn = Kit.h("button", { type: "button", class: "voice-cue", testid: opts.testid || "voice-cue", "aria-label": labelText });
      var txt = Kit.h("span", { class: "vc-txt", text: labelText });
      var bars = Kit.h("span", { class: "vc-bars", "aria-hidden": "true" }, [Kit.h("i"), Kit.h("i"), Kit.h("i")]);
      btn.innerHTML = MIC_SVG;
      btn.append(txt, bars);

      function sync(st) {
        var on = st.enabled !== false;
        btn.classList.toggle("off", !on);
        txt.textContent = on ? labelText : "通话已关·点此重开";
      }
      sync(vcState);
      Kit.VoiceCall.on("state", sync);
      Kit.VoiceCall.on("level", function (ev) {
        var bArr = ev && ev.bars;
        var lv = (ev && ev.level) || 0;
        var nodes = bars.querySelectorAll("i");
        for (var i = 0; i < nodes.length; i++) {
          var v = (bArr && bArr[i + 1]) || lv || 0;
          nodes[i].style.height = Math.max(4, Math.min(14, Math.round(4 + v * 10))) + "px";
        }
      });
      btn.addEventListener("click", function () {
        Kit.sfx.tap();
        if (vcState.enabled === false) {
          Kit.VoiceCall.requestStart();
          Kit.flash("正在重新开启通话～");
        } else {
          Kit.say(opts.hint || "直接大声说出答案，波波听到就能帮你选上哦！", { speak: true });
        }
      });
      if (isHostedFrame()) Kit.emit("voice.probe", {});
      return btn;
    }
  };
  window.StageVoice = Kit.VoiceCall;

  /* ---------- StageBridge ---------- */
  Kit.bridge = function (impl) {
    var B = window.StageBridge = {
      init: function (a) { Kit.VoiceCall.clearListeners(); Kit.clearTimers(); impl.init(Kit.isObj(a) ? a : {}); },
      onAct: function (action, payload) {
        var actName = String(action || "");
        var data = Kit.isObj(payload) ? payload : {};
        if (Kit.VoiceCall._onParent(actName, data)) return;
        try { impl.act(actName, data); } catch (e) { console.warn("[kit] act failed", actName, e && e.message); }
      },
      emit: Kit.emit,
      _emitted: emitted
    };
    document.addEventListener("pointerdown", function () { if (impl.touch) impl.touch(); try { ctx(); } catch (e) { /* ignore */ } }, true);
    var hosted = !!(window.supai && Kit.isObj(window.supai.args));
    if (!hosted) {
      window.addEventListener("message", function (ev) {
        var d = ev.data;
        if (d && d.type === "kids-island:act") B.onAct(d.action, d.payload);
      });
    }
    B.init(hosted ? window.supai.args : {});
    return B;
  };
})();
