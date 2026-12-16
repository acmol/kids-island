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
  Kit.speak = function (text, lang) {
    if (!text) return;
    window.__kitSpeech.push(String(text));
    var bobo = document.querySelector(".bobo");
    if (bobo) { bobo.classList.add("talk"); setTimeout(function () { bobo.classList.remove("talk"); }, Math.min(2600, 500 + String(text).length * 140)); }
    if (!Kit.voiceOn) return;
    try {
      var s = window.speechSynthesis;
      if (!s) return;
      var u = new SpeechSynthesisUtterance(String(text));
      u.lang = lang || "zh-CN"; u.rate = 0.88; u.pitch = 1.25;
      s.cancel(); s.speak(u);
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

  /* ---------- StageBridge ---------- */
  Kit.bridge = function (impl) {
    var B = window.StageBridge = {
      init: function (a) { Kit.clearTimers(); impl.init(Kit.isObj(a) ? a : {}); },
      onAct: function (action, payload) { try { impl.act(String(action || ""), Kit.isObj(payload) ? payload : {}); } catch (e) { console.warn("[kit] act failed", action, e && e.message); } },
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
