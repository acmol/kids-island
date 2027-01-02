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
    var delay = Number(ms) || 0;
    if (Kit.VoiceActions && Kit.VoiceActions._inInteractClick && delay >= 500 && delay <= 2600) {
      delay = Math.min(delay, 220);
      if (typeof Kit.VoiceActions.markTransition === "function") Kit.VoiceActions.markTransition(delay + 50);
    }
    var t = setTimeout(function () { var i = timers.indexOf(t); if (i >= 0) timers.splice(i, 1); fn(); }, delay);
    timers.push(t);
    return t;
  };
  Kit.clearTimers = function () { timers.forEach(clearTimeout); timers.length = 0; };
  Kit.CN = ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十"];
  Kit.cn = function (n) { return Kit.CN[n] !== undefined ? Kit.CN[n] : String(n); };

  /* ---------- 上报 ---------- */
  Kit.emit = function (name, data) {
    if (name === "stage.blind_mode") Kit._blindActive = !!(data && data.active);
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
  Kit._lastSpoken = null;
  Kit._readAloudFn = null;
  Kit._blindActive = false;
  Kit._actUserInitiatedDepth = 0;
  Kit.voiceOn = true;
  Kit.voiceCallMuted = !!window.__kidsVoiceCallMuted;
  Kit.SPEAKER_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 9v6h4l5 4V5L7 9H3z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.2 6a8.5 8.5 0 0 1 0 12" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>';

  Kit.cleanSpeechText = function (raw) {
    if (raw === null || raw === undefined) return "";
    var s = String(raw);
    s = s.replace(/[🔊💡🔒🔓↺✓✔➜→←★☆▶🎉✨🎙📢🌈]/gu, " ").replace(/[\uFE0F\uD800-\uDFFF]/g, "");
    s = s.replace(/①/g, "第一步，").replace(/②/g, "第二步，").replace(/③/g, "第三步，").replace(/④/g, "第四步，").replace(/⑤/g, "第五步，").replace(/⑥/g, "第六步，");
    s = s.replace(/(\d+)\s*\+\s*(\d+)/g, "$1 加 $2")
      .replace(/(\d+)\s*[−–-]\s*(\d+)/g, "$1 减 $2")
      .replace(/(\d+)\s*×\s*(\d+)/g, "$1 乘 $2")
      .replace(/(\d+)\s*÷\s*(\d+)/g, "$1 除以 $2")
      .replace(/(\d+)\s*=\s*(\d+|\?)/g, "$1 等于 $2");
    return s.replace(/\s+/g, " ").trim();
  };

  Kit.setReadAloud = function (fn) {
    Kit._readAloudFn = typeof fn === "function" ? fn : null;
  };

  Kit.readCurrent = function (opts) {
    var o = Object.assign({ userInitiated: true }, Kit.isObj(opts) ? opts : {});
    if (Kit._readAloudFn) {
      try { Kit._readAloudFn(o); return true; } catch (e) { /* fallback */ }
    }
    return fallbackReadAloud(o.userInitiated !== false);
  };

  Kit.makeSpeakBtn = function (getText, opts) {
    opts = Kit.isObj(opts) ? opts : {};
    var isNested = opts.insideButton !== false;
    var tag = isNested ? "span" : "button";
    var attrs = {
      class: "ki-spk-btn" + (opts.corner ? " ki-spk-corner" : "") + (opts.small ? " ki-spk-sm" : ""),
      "data-voice-ignore": "1",
      "aria-label": opts.ariaLabel || "点我听语音",
      title: opts.title || "点我听语音"
    };
    if (isNested) { attrs.role = "button"; attrs.tabindex = "0"; } else { attrs.type = "button"; }
    if (opts.testid) attrs.testid = opts.testid;
    var btn = Kit.h(tag, attrs);
    btn.innerHTML = Kit.SPEAKER_SVG;
    var fire = function (ev) {
      if (ev) { ev.preventDefault(); ev.stopPropagation(); }
      var raw = typeof getText === "function" ? getText() : getText;
      var txt = Kit.cleanSpeechText(raw);
      if (!txt) return;
      Kit.sfx.tap();
      btn.classList.add("speaking");
      setTimeout(function () { btn.classList.remove("speaking"); }, 650);
      Kit.speak(txt, opts.lang || "zh-CN", {
        userInitiated: true,
        keepSubtitle: !!opts.keepSubtitle || Kit._blindActive
      });
    };
    btn.addEventListener("pointerdown", function (ev) { ev.stopPropagation(); });
    btn.addEventListener("click", fire);
    btn.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") fire(ev); });
    return btn;
  };

  Kit.attachSpeakBtn = function (hostEl, getText, opts) {
    if (!hostEl) return null;
    if (hostEl.querySelector && hostEl.querySelector(":scope > .ki-spk-btn")) return hostEl.querySelector(":scope > .ki-spk-btn");
    opts = Object.assign({ insideButton: hostEl.tagName === "BUTTON", corner: true }, Kit.isObj(opts) ? opts : {});
    if (opts.corner) hostEl.classList.add("has-ki-spk");
    if (opts.padRight) hostEl.classList.add("has-ki-spk-pad");
    var btn = Kit.makeSpeakBtn(getText, opts);
    hostEl.appendChild(btn);
    return btn;
  };

  Kit.stopSpeech = function (reason, opts) {
    try {
      var s = window.speechSynthesis;
      if (s) s.cancel();
    } catch (e) { /* ignore */ }
    if (!(opts && opts.localOnly) && isHostedFrame()) {
      Kit.emit("stage.stop_speech", { reason: Kit.str(reason, "template_stop", 40) });
    }
  };
  Kit.speak = function (text, lang, opts) {
    if (!text) return;
    if (lang && typeof lang === "object") { opts = lang; lang = undefined; }
    opts = opts || {};
    var userInitiated = !!opts.userInitiated || Kit._actUserInitiatedDepth > 0;
    var essentialPrompt = !!opts.essentialPrompt;
    var localDirect = !!opts.localDirect;
    var keepSubtitle = !!opts.keepSubtitle;
    var audioUrl = Kit.str(opts.audioUrl || opts.audio_url, "", 240);
    var spoken = opts.raw ? String(text).trim() : Kit.cleanSpeechText(text);
    if (!spoken) return;
    window.__kitSpeech.push(spoken);
    Kit._lastSpoken = {
      text: keepSubtitle ? "（盲听题目播报中）" : spoken.slice(0, 120),
      lang: lang || "zh-CN",
      keepSubtitle: keepSubtitle,
      essentialPrompt: essentialPrompt,
      localDirect: localDirect,
      userInitiated: userInitiated,
      ts: Date.now()
    };
    var bobo = document.querySelector(".bobo");
    if (bobo) { bobo.classList.add("talk"); setTimeout(function () { bobo.classList.remove("talk"); }, Math.min(2600, 500 + spoken.length * 140)); }
    if (!userInitiated && !Kit.voiceOn) return;
    // 目标 #821/#1094：托管于父窗口时，所有非 AI 播报统一委托给顶层父窗口 AudioArbiter 仲裁（用户主动点播与拼音标准发音由父窗口本地直放）
    if (isHostedFrame()) {
      Kit.emit("stage.demo_speak", {
        text: spoken,
        target: Kit.str(opts.target, "", 40),
        lang: lang || "zh-CN",
        userInitiated: userInitiated,
        essentialPrompt: essentialPrompt,
        localDirect: localDirect,
        audioUrl: audioUrl,
        keepSubtitle: keepSubtitle,
        auto: !(userInitiated || essentialPrompt || localDirect)
      });
      return;
    }
    if (!userInitiated && !essentialPrompt && (Kit.voiceCallMuted || window.__kidsVoiceCallMuted)) return;
    try {
      var s = window.speechSynthesis;
      if (!s || typeof window.SpeechSynthesisUtterance !== "function") return;
      if (s.paused && typeof s.resume === "function") s.resume();
      if (s.speaking || s.pending) s.cancel();
      var u = new SpeechSynthesisUtterance(spoken);
      u.lang = lang || "zh-CN"; u.rate = 0.88; u.pitch = 1.2;
      var isEn = /^en/i.test(u.lang);
      if (isEn) { u.pitch = 1.08; }
      try {
        var voices = s.getVoices ? (s.getVoices() || []) : [];
        var picked = isEn
          ? (voices.find(function (v) { return /^en[-_]?US/i.test(v.lang); }) || voices.find(function (v) { return /^en/i.test(v.lang) || /English/i.test(v.name || ""); }))
          : voices.find(function (v) { return /^zh/i.test(v.lang) || /Chinese|中文|普通话/i.test(v.name || ""); });
        if (picked) u.voice = picked;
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
    el.setAttribute("data-speakable", "1");
    if (opts.speak) {
      var spOpts = {};
      if (opts.userInitiated) spOpts.userInitiated = true;
      if (opts.essentialPrompt) spOpts.essentialPrompt = true;
      if (opts.keepSubtitle) spOpts.keepSubtitle = true;
      if (opts.target) spOpts.target = opts.target;
      Kit.speak(opts.speak === true ? el.textContent : opts.speak, opts.lang, spOpts);
    }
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
      '<div class="top"><div class="top-left"><div class="badge"><span class="dot"></span><span id="badge-text" data-testid="badge"></span></div><button type="button" class="kit-read-btn" id="kit-read-aloud" data-testid="kit-read-aloud" aria-label="再听一遍题目">🔊 读题</button></div><div class="progress" id="progress" data-testid="progress" aria-hidden="true"></div></div>');
    app.insertAdjacentHTML("beforeend",
      '<div class="dock"><div class="bobo" role="button" tabindex="0" aria-label="点波波重读题目" data-voice-ignore="1"><i></i></div><div class="hint" id="hint" data-testid="hint" data-speakable="1" role="status" tabindex="0" title="点我再听一遍提示"></div></div><div class="feedback" id="feedback" data-testid="feedback" role="status"></div>');
    Kit.$("badge-text").textContent = title;
    var triggerRead = function () {
      Kit.sfx.tap();
      if (window.StageBridge && typeof window.StageBridge.onAct === "function") {
        window.StageBridge.onAct("read_aloud", { userInitiated: true });
      }
    };
    var readBtn = Kit.$("kit-read-aloud");
    if (readBtn) readBtn.addEventListener("click", triggerRead);
    var boboEl = app.querySelector(".bobo");
    if (boboEl) {
      boboEl.style.cursor = "pointer";
      boboEl.addEventListener("click", triggerRead);
    }
    var hintEl = Kit.$("hint");
    if (hintEl) {
      hintEl.addEventListener("click", function () {
        var txt = (hintEl.textContent || "").replace(/\s+/g, " ").trim();
        if (!txt) return;
        Kit.sfx.tap();
        Kit.speak(txt, "zh-CN", { userInitiated: true, keepSubtitle: Kit._blindActive });
      });
    }
  };

  /* ---------- SVG 图形 token ---------- */
  var COLORS = {
    red: ["#ff6b6b", "#c94444"], orange: ["#ffa04a", "#d97734"], yellow: ["#ffd75e", "#d4a017"], green: ["#7fd47a", "#4ba557"],
    blue: ["#6cc4ee", "#3f93c4"], purple: ["#b794f6", "#7f5ccc"], pink: ["#ff9fc0", "#d9647f"], brown: ["#c98b4e", "#8f5d2c"],
    gray: ["#b8c0cc", "#7d8794"], cream: ["#fff0cf", "#d6a356"], white: ["#ffffff", "#b9b9b9"], black: ["#4a4a55", "#22222a"]
  };
  var DEFAULT_COLOR = { circle: "red", square: "blue", triangle: "green", star: "yellow", heart: "pink", drop: "blue", moon: "yellow",
    diamond: "purple", flower: "pink", egg: "cream", apple: "red", fish: "orange", leaf: "green", cloud: "white", sun: "yellow", bone: "cream",
    rainbow: "red", bubble: "blue", mountain: "green", bear: "brown", bird: "blue", eagle: "brown", duck: "yellow", cat: "orange", dog: "brown",
    rabbit: "white", bat: "purple", sheep: "white", butterfly: "pink", elephant: "gray", penguin: "blue", peach: "pink", orange: "orange",
    pear: "yellow", strawberry: "red", grape: "purple", banana_peel: "yellow", apple_core: "red", box: "brown", bottle: "blue",
    newspaper: "white", recycle: "blue", rocket: "blue", toothbrush: "blue", paw: "brown", wing: "blue" };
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
    },
    rainbow: function () {
      var cols = ["#ff6b6b", "#ffa04a", "#ffd75e", "#7fd47a", "#6cc4ee", "#7b93f7", "#b794f6"];
      var arcs = "";
      for (var i = 0; i < cols.length; i++) {
        var r = 42 - i * 4.5;
        arcs += '<path d="M' + (50 - r).toFixed(1) + ' 76 A' + r.toFixed(1) + ' ' + r.toFixed(1) + ' 0 0 1 ' + (50 + r).toFixed(1) + ' 76" fill="none" stroke="' + cols[i] + '" stroke-width="4.4" stroke-linecap="round"/>';
      }
      return arcs +
        '<ellipse cx="16" cy="78" rx="13" ry="8" fill="#ffffff" stroke="#bfe3f5" stroke-width="2.5"/>' +
        '<ellipse cx="84" cy="78" rx="13" ry="8" fill="#ffffff" stroke="#bfe3f5" stroke-width="2.5"/>';
    },
    bubble: function (f, s) {
      return '<circle cx="48" cy="52" r="34" fill="' + f + '" fill-opacity="0.32" stroke="' + s + '" stroke-width="4.5"/>' +
        '<circle cx="48" cy="52" r="28" fill="none" stroke="#ff9fc0" stroke-width="2.2" stroke-opacity="0.65" stroke-dasharray="16 26"/>' +
        '<ellipse cx="36" cy="38" rx="9" ry="5.5" fill="#ffffff" opacity="0.92" transform="rotate(-32 36 38)"/>' +
        '<circle cx="29" cy="48" r="3" fill="#ffffff" opacity="0.85"/>' +
        '<circle cx="82" cy="24" r="10" fill="' + f + '" fill-opacity="0.35" stroke="' + s + '" stroke-width="3"/>' +
        '<circle cx="79" cy="21" r="2.6" fill="#ffffff" opacity="0.9"/>';
    },
    mountain: function (f, s) {
      return '<path d="M8 84 L30 34 L48 64 L52 54 L70 30 L92 84 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>' +
        '<path d="M24 84 L50 18 L76 84 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5.5" stroke-linejoin="round"/>' +
        '<path d="M41 40 L50 18 L59 40 L53 35 L50 40 L47 35 Z" fill="#ffffff" opacity="0.88"/>';
    },
    bear: function (f, s) {
      return '<circle cx="26" cy="28" r="14" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/><circle cx="26" cy="28" r="7" fill="#ffd1a9"/>' +
        '<circle cx="74" cy="28" r="14" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/><circle cx="74" cy="28" r="7" fill="#ffd1a9"/>' +
        '<circle cx="50" cy="56" r="34" fill="' + f + '" stroke="' + s + '" stroke-width="5"/>' +
        '<ellipse cx="50" cy="64" rx="16" ry="12" fill="#ffe6c7"/>' +
        '<ellipse cx="50" cy="58" rx="6" ry="4.2" fill="#4a3423"/>' +
        '<circle cx="38" cy="48" r="4.2" fill="#3a281c"/><circle cx="62" cy="48" r="4.2" fill="#3a281c"/>' +
        '<path d="M44 67 Q50 73 56 67" fill="none" stroke="#4a3423" stroke-width="3" stroke-linecap="round"/>';
    },
    bird: function (f, s) {
      return '<path d="M18 58 L6 46 L14 66 Z" fill="' + s + '"/>' +
        '<ellipse cx="48" cy="58" rx="28" ry="22" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<circle cx="68" cy="40" r="16" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<path d="M32 54 Q46 38 60 56 Q46 66 32 54 Z" fill="#ffffff" fill-opacity="0.38" stroke="' + s + '" stroke-width="3"/>' +
        '<polygon points="82,36 96,42 82,47" fill="#ff9f43" stroke="#c96b18" stroke-width="2.5" stroke-linejoin="round"/>' +
        '<circle cx="71" cy="37" r="3.5" fill="#2c2420"/><circle cx="72" cy="36" r="1.1" fill="#ffffff"/>' +
        '<path d="M42 79 L40 90 M54 79 L56 90" stroke="#d97734" stroke-width="4" stroke-linecap="round"/>';
    },
    eagle: function (f, s) {
      return '<path d="M8 42 Q26 16 48 44 Q72 16 92 42 Q76 58 62 56 L50 78 L38 56 Q24 58 8 42 Z" fill="' + f + '" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<circle cx="50" cy="42" r="13" fill="#fffdf6" stroke="' + s + '" stroke-width="4"/>' +
        '<path d="M45 45 L55 45 L50 56 Z" fill="#ffd75e" stroke="#c98b16" stroke-width="2.5" stroke-linejoin="round"/>' +
        '<circle cx="45" cy="40" r="2.6" fill="#2c2420"/><circle cx="55" cy="40" r="2.6" fill="#2c2420"/>';
    },
    duck: function (f, s) {
      return '<ellipse cx="46" cy="64" rx="30" ry="20" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<circle cx="66" cy="36" r="17" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<path d="M80 34 C92 34 94 44 80 46 Z" fill="#ff8a3d" stroke="#c95b16" stroke-width="3" stroke-linejoin="round"/>' +
        '<path d="M32 62 Q46 52 58 64 Q45 72 32 62 Z" fill="#fff3b0" stroke="' + s + '" stroke-width="3"/>' +
        '<circle cx="70" cy="32" r="3.5" fill="#2c2420"/>' +
        '<path d="M12 84 Q28 78 44 84 T76 84 T92 84" fill="none" stroke="#6cc4ee" stroke-width="4.5" stroke-linecap="round"/>';
    },
    cat: function (f, s) {
      return '<path d="M22 44 L24 14 L44 30 L56 30 L76 14 L78 44 C84 68 72 86 50 86 C28 86 16 68 22 44 Z" fill="' + f + '" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<polygon points="27,36 28,22 39,31" fill="#ffb8c9"/><polygon points="73,36 72,22 61,31" fill="#ffb8c9"/>' +
        '<circle cx="38" cy="52" r="4.5" fill="#2c2420"/><circle cx="62" cy="52" r="4.5" fill="#2c2420"/>' +
        '<polygon points="46,60 54,60 50,65" fill="#ff7c98"/>' +
        '<path d="M43 69 Q50 74 57 69" fill="none" stroke="#4a3423" stroke-width="3" stroke-linecap="round"/>' +
        '<path d="M12 56 L28 58 M12 65 L28 64 M88 56 L72 58 M88 65 L72 64" stroke="#6b4b2a" stroke-width="3" stroke-linecap="round"/>';
    },
    dog: function (f, s) {
      return '<ellipse cx="20" cy="54" rx="12" ry="22" fill="' + s + '" transform="rotate(14 20 54)"/>' +
        '<ellipse cx="80" cy="54" rx="12" ry="22" fill="' + s + '" transform="rotate(-14 80 54)"/>' +
        '<circle cx="50" cy="52" r="30" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<ellipse cx="50" cy="64" rx="15" ry="12" fill="#fff3db"/>' +
        '<ellipse cx="50" cy="58" rx="6.5" ry="4.5" fill="#3a281c"/>' +
        '<circle cx="38" cy="45" r="4.2" fill="#2c2420"/><circle cx="62" cy="45" r="4.2" fill="#2c2420"/>' +
        '<path d="M44 68 Q50 76 56 68" fill="#ff8fa3" stroke="#4a3423" stroke-width="2.8"/>';
    },
    rabbit: function (f, s) {
      return '<ellipse cx="38" cy="24" rx="9" ry="20" fill="' + f + '" stroke="' + s + '" stroke-width="4"/><ellipse cx="38" cy="25" rx="4.5" ry="12" fill="#ffb8c9"/>' +
        '<ellipse cx="62" cy="24" rx="9" ry="20" fill="' + f + '" stroke="' + s + '" stroke-width="4"/><ellipse cx="62" cy="25" rx="4.5" ry="12" fill="#ffb8c9"/>' +
        '<circle cx="50" cy="62" r="28" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<circle cx="40" cy="58" r="4" fill="#d94862"/><circle cx="60" cy="58" r="4" fill="#d94862"/>' +
        '<polygon points="46,66 54,66 50,70" fill="#ff8fa3"/>' +
        '<path d="M44 74 Q50 78 56 74" fill="none" stroke="#6b4b2a" stroke-width="2.8" stroke-linecap="round"/>';
    },
    bat: function (f, s) {
      return '<path d="M6 46 Q20 26 36 44 L38 30 L45 38 L55 38 L62 30 L64 44 Q80 26 94 46 Q82 64 72 56 Q64 68 58 60 L50 74 L42 60 Q36 68 28 56 Q18 64 6 46 Z" fill="' + f + '" stroke="' + s + '" stroke-width="4" stroke-linejoin="round"/>' +
        '<circle cx="44" cy="48" r="3.5" fill="#ffd75e"/><circle cx="56" cy="48" r="3.5" fill="#ffd75e"/>' +
        '<path d="M46 56 L48 60 L50 56 L52 60 L54 56" fill="#ffffff"/>';
    },
    sheep: function (f, s) {
      return '<g fill="' + f + '" stroke="' + s + '" stroke-width="3.5">' +
        '<circle cx="34" cy="40" r="16"/><circle cx="54" cy="34" r="18"/><circle cx="72" cy="44" r="16"/>' +
        '<circle cx="30" cy="58" r="16"/><circle cx="52" cy="62" r="18"/><circle cx="72" cy="60" r="15"/></g>' +
        '<circle cx="28" cy="50" r="14" fill="#ffe6c7" stroke="#8f5d2c" stroke-width="3.5"/>' +
        '<circle cx="24" cy="48" r="2.8" fill="#2c2420"/><circle cx="33" cy="48" r="2.8" fill="#2c2420"/>' +
        '<path d="M36 78 L36 90 M64 78 L64 90" stroke="#6b4b2a" stroke-width="5" stroke-linecap="round"/>';
    },
    butterfly: function (f, s) {
      return '<ellipse cx="30" cy="38" rx="22" ry="18" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>' +
        '<ellipse cx="70" cy="38" rx="22" ry="18" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>' +
        '<ellipse cx="34" cy="64" rx="16" ry="14" fill="#ffd75e" stroke="#d4a017" stroke-width="3.5"/>' +
        '<ellipse cx="66" cy="64" rx="16" ry="14" fill="#ffd75e" stroke="#d4a017" stroke-width="3.5"/>' +
        '<circle cx="28" cy="38" r="6" fill="#ffffff" opacity="0.7"/><circle cx="72" cy="38" r="6" fill="#ffffff" opacity="0.7"/>' +
        '<rect x="45" y="28" width="10" height="48" rx="5" fill="#5c3820"/>' +
        '<path d="M47 28 Q40 14 34 16 M53 28 Q60 14 66 16" fill="none" stroke="#5c3820" stroke-width="3" stroke-linecap="round"/>';
    },
    elephant: function (f, s) {
      return '<ellipse cx="24" cy="46" rx="16" ry="22" fill="' + f + '" stroke="' + s + '" stroke-width="4"/><ellipse cx="24" cy="48" rx="8" ry="12" fill="#ffc4d4"/>' +
        '<ellipse cx="76" cy="46" rx="16" ry="22" fill="' + f + '" stroke="' + s + '" stroke-width="4"/><ellipse cx="76" cy="48" rx="8" ry="12" fill="#ffc4d4"/>' +
        '<circle cx="50" cy="48" r="26" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<path d="M45 54 Q44 76 58 84 Q66 86 64 78 Q56 74 56 54" fill="' + f + '" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<circle cx="40" cy="44" r="3.6" fill="#2c2420"/><circle cx="60" cy="44" r="3.6" fill="#2c2420"/>';
    },
    penguin: function (f, s) {
      return '<ellipse cx="50" cy="54" rx="28" ry="34" fill="#3a4559" stroke="#222a38" stroke-width="4.5"/>' +
        '<ellipse cx="50" cy="60" rx="18" ry="24" fill="#ffffff"/>' +
        '<path d="M22 48 Q12 62 24 68 M78 48 Q88 62 76 68" fill="#3a4559" stroke="#222a38" stroke-width="4" stroke-linecap="round"/>' +
        '<circle cx="41" cy="36" r="3.6" fill="#ffffff"/><circle cx="41" cy="36" r="1.8" fill="#1a1f28"/>' +
        '<circle cx="59" cy="36" r="3.6" fill="#ffffff"/><circle cx="59" cy="36" r="1.8" fill="#1a1f28"/>' +
        '<polygon points="44,44 56,44 50,52" fill="#ff9f43" stroke="#c96b18" stroke-width="2.5" stroke-linejoin="round"/>' +
        '<ellipse cx="38" cy="88" rx="9" ry="5" fill="#ff9f43"/><ellipse cx="62" cy="88" rx="9" ry="5" fill="#ff9f43"/>';
    },
    peach: function (f, s) {
      return '<path d="M50 18 C74 18 86 42 82 64 C78 82 60 90 50 90 C40 90 22 82 18 64 C14 42 26 18 50 18 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5"/>' +
        '<path d="M50 20 C42 40 44 68 50 88" fill="none" stroke="' + s + '" stroke-width="3.5" opacity="0.55"/>' +
        '<path d="M50 20 C62 8 78 10 80 20 C68 24 58 24 50 20 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="3.5"/>';
    },
    orange: function (f, s) {
      return '<circle cx="50" cy="54" r="34" fill="' + f + '" stroke="' + s + '" stroke-width="5"/>' +
        '<circle cx="36" cy="46" r="2.4" fill="' + s + '" opacity="0.45"/><circle cx="64" cy="48" r="2.4" fill="' + s + '" opacity="0.45"/>' +
        '<circle cx="48" cy="68" r="2.4" fill="' + s + '" opacity="0.45"/><circle cx="60" cy="64" r="2.4" fill="' + s + '" opacity="0.45"/>' +
        '<path d="M50 20 L50 10" stroke="#7c4e24" stroke-width="5" stroke-linecap="round"/>' +
        '<path d="M52 14 C64 8 76 12 76 20 C66 23 56 20 52 14 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="3"/>';
    },
    pear: function (f, s) {
      return '<path d="M50 22 C60 22 64 36 68 48 C76 62 76 88 50 88 C24 88 24 62 32 48 C36 36 40 22 50 22 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>' +
        '<path d="M50 22 C50 14 55 10 60 8" fill="none" stroke="#8f5d2c" stroke-width="5" stroke-linecap="round"/>' +
        '<path d="M54 14 C64 10 74 14 74 21 C64 23 58 19 54 14 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="3"/>';
    },
    strawberry: function (f, s) {
      return '<path d="M50 90 C24 82 14 54 20 34 C24 22 38 20 50 24 C62 20 76 22 80 34 C86 54 76 82 50 90 Z" fill="' + f + '" stroke="' + s + '" stroke-width="5" stroke-linejoin="round"/>' +
        '<path d="M30 26 L42 12 L50 22 L58 12 L70 26 L58 30 L50 24 L42 30 Z" fill="#6fd06b" stroke="#3f9a4b" stroke-width="3.5" stroke-linejoin="round"/>' +
        '<circle cx="36" cy="46" r="3" fill="#ffe799"/><circle cx="52" cy="42" r="3" fill="#ffe799"/><circle cx="64" cy="50" r="3" fill="#ffe799"/>' +
        '<circle cx="42" cy="64" r="3" fill="#ffe799"/><circle cx="58" cy="68" r="3" fill="#ffe799"/><circle cx="48" cy="78" r="2.8" fill="#ffe799"/>';
    },
    grape: function (f, s) {
      return '<path d="M50 22 L50 10 M52 14 C64 8 74 12 72 20 C62 22 56 19 52 14 Z" fill="#7fd47a" stroke="#4ba557" stroke-width="3.5" stroke-linecap="round"/>' +
        '<g fill="' + f + '" stroke="' + s + '" stroke-width="3.5">' +
        '<circle cx="36" cy="36" r="12"/><circle cx="50" cy="36" r="12"/><circle cx="64" cy="36" r="12"/>' +
        '<circle cx="42" cy="54" r="12"/><circle cx="58" cy="54" r="12"/><circle cx="50" cy="72" r="12"/></g>';
    },
    banana_peel: function (f, s) {
      return '<path d="M46 18 L54 18 L56 36 C72 42 84 60 86 78 C72 78 60 68 54 54 L50 84 C44 82 42 66 44 54 C38 68 26 78 14 78 C16 60 28 42 44 36 Z" fill="' + f + '" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<rect x="46" y="12" width="8" height="9" rx="3" fill="#8f5d2c"/>';
    },
    apple_core: function (f, s) {
      return '<path d="M24 22 C36 16 64 16 76 22 C74 34 62 38 56 38 L56 64 C62 64 74 68 76 80 C64 86 36 86 24 80 C26 68 38 64 44 64 L44 38 C38 38 26 34 24 22 Z" fill="#fff2cc" stroke="#c99544" stroke-width="4" stroke-linejoin="round"/>' +
        '<path d="M24 22 C36 15 64 15 76 22 C72 28 28 28 24 22 Z M24 80 C36 87 64 87 76 80 C72 74 28 74 24 80 Z" fill="' + f + '" stroke="' + s + '" stroke-width="3"/>' +
        '<ellipse cx="47" cy="48" rx="2.5" ry="4" fill="#5c3820"/><ellipse cx="53" cy="54" rx="2.5" ry="4" fill="#5c3820"/>' +
        '<path d="M50 18 L54 8" stroke="#7c4e24" stroke-width="4.5" stroke-linecap="round"/>';
    },
    box: function (f, s) {
      return '<rect x="16" y="34" width="68" height="52" rx="8" fill="' + f + '" stroke="' + s + '" stroke-width="5"/>' +
        '<path d="M16 34 L28 18 L50 18 L50 34 Z M84 34 L72 18 L50 18 L50 34 Z" fill="#e6b77e" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<rect x="42" y="34" width="16" height="20" fill="#fff0cf" stroke="' + s + '" stroke-width="3"/>';
    },
    bottle: function (f, s) {
      return '<rect x="40" y="10" width="20" height="10" rx="3" fill="' + s + '"/>' +
        '<path d="M42 20 L58 20 L66 36 L66 84 C66 88 62 90 58 90 L42 90 C38 90 34 88 34 84 L34 36 Z" fill="' + f + '" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<rect x="36" y="48" width="28" height="22" rx="4" fill="#ffffff" fill-opacity="0.82" stroke="' + s + '" stroke-width="2.5"/>';
    },
    newspaper: function (f, s) {
      return '<rect x="16" y="18" width="68" height="66" rx="8" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<rect x="26" y="28" width="48" height="12" rx="3" fill="#6cc4ee"/>' +
        '<rect x="26" y="46" width="22" height="26" rx="3" fill="#ffd75e"/>' +
        '<path d="M54 50 H74 M54 58 H74 M54 66 H70" stroke="#7d8794" stroke-width="4" stroke-linecap="round"/>';
    },
    recycle: function (f, s) {
      return '<circle cx="50" cy="50" r="38" fill="' + f + '" fill-opacity="0.22" stroke="' + s + '" stroke-width="5"/>' +
        '<path d="M34 36 L50 22 L66 36 M70 52 L60 72 L40 72 M30 56 L36 38" fill="none" stroke="' + s + '" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>' +
        '<polygon points="68,38 66,26 56,34" fill="' + s + '"/><polygon points="38,72 48,79 48,65" fill="' + s + '"/><polygon points="27,54 37,59 31,45" fill="' + s + '"/>';
    },
    rocket: function (f, s) {
      return '<path d="M50 10 C66 22 70 46 66 68 L34 68 C30 46 34 22 50 10 Z" fill="#ffffff" stroke="' + s + '" stroke-width="4.5"/>' +
        '<path d="M50 10 C59 17 63 24 64 30 L36 30 C37 24 41 17 50 10 Z" fill="#ff6b6b"/>' +
        '<circle cx="50" cy="46" r="10" fill="' + f + '" stroke="' + s + '" stroke-width="3.5"/>' +
        '<path d="M34 54 L18 70 L34 68 Z M66 54 L82 70 L66 68 Z" fill="#ff9f45" stroke="#c96b18" stroke-width="3"/>' +
        '<path d="M41 70 Q50 92 59 70 Z" fill="#ffd75e"/>';
    },
    toothbrush: function (f, s) {
      return '<rect x="14" y="54" width="72" height="14" rx="7" fill="' + f + '" stroke="' + s + '" stroke-width="4" transform="rotate(-18 50 61)"/>' +
        '<rect x="60" y="34" width="24" height="15" rx="4" fill="#ffffff" stroke="#b9d8ea" stroke-width="3.5" transform="rotate(-18 72 41)"/>' +
        '<circle cx="72" cy="24" r="6" fill="#a8e8ff"/><circle cx="82" cy="28" r="4.5" fill="#d9f4ff"/>';
    },
    paw: function (f, s) {
      return '<ellipse cx="50" cy="64" rx="22" ry="18" fill="' + f + '" stroke="' + s + '" stroke-width="4.5"/>' +
        '<circle cx="26" cy="44" r="9" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>' +
        '<circle cx="42" cy="30" r="9.5" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>' +
        '<circle cx="58" cy="30" r="9.5" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>' +
        '<circle cx="74" cy="44" r="9" fill="' + f + '" stroke="' + s + '" stroke-width="4"/>';
    },
    wing: function (f, s) {
      return '<path d="M16 74 C18 36 46 16 86 18 C78 36 68 46 58 50 C70 50 76 58 66 66 C56 72 44 68 38 66 C34 74 24 80 16 74 Z" fill="' + f + '" stroke="' + s + '" stroke-width="4.5" stroke-linejoin="round"/>' +
        '<path d="M26 64 Q46 42 74 28 M32 64 Q48 52 64 46" fill="none" stroke="#ffffff" stroke-width="3.5" stroke-linecap="round" opacity="0.7"/>';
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
    "四": 4, "寺": 4, "死": 4, "似": 4, "思": 4, "斯": 4, "私": 4,
    "五": 5, "午": 5, "舞": 5, "武": 5, "屋": 5, "乌": 5, "呜": 5, "捂": 5, "吴": 5,
    "六": 6, "溜": 6, "流": 6, "柳": 6, "留": 6, "刘": 6, "陆": 6,
    "七": 7, "奇": 7, "期": 7, "妻": 7, "漆": 7, "齐": 7, "骑": 7,
    "八": 8, "爸": 8, "拔": 8, "芭": 8, "巴": 8, "趴": 8,
    "九": 9, "久": 9, "酒": 9, "救": 9, "旧": 9, "舅": 9, "究": 9,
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
    bone: ["骨头", "小骨头"],
    rainbow: ["彩虹", "七色彩虹"],
    bubble: ["泡泡", "彩虹泡泡"],
    mountain: ["山", "大山"],
    bear: ["小熊", "熊"],
    bird: ["小鸟", "鸟", "麻雀", "燕子"],
    eagle: ["老鹰", "鹰"],
    duck: ["小鸭子", "鸭子"],
    cat: ["小猫", "猫", "小花猫"],
    dog: ["小狗", "狗"],
    rabbit: ["小兔子", "兔子"],
    bat: ["蝙蝠", "小蝙蝠"],
    sheep: ["小绵羊", "绵羊", "羊"],
    butterfly: ["蝴蝶", "小蝴蝶"],
    elephant: ["大象", "象"],
    penguin: ["企鹅", "小企鹅"],
    peach: ["水蜜桃", "桃子"],
    orange: ["橘子", "大橘子"],
    pear: ["香梨", "梨"],
    strawberry: ["草莓", "甜草莓"],
    grape: ["葡萄", "紫葡萄"],
    banana_peel: ["香蕉皮", "香蕉"],
    apple_core: ["苹果核"],
    box: ["纸箱", "纸箱子"],
    bottle: ["饮料瓶", "瓶子"],
    newspaper: ["报纸", "旧报纸"],
    recycle: ["可回收", "回收"],
    rocket: ["火箭", "小火箭"],
    toothbrush: ["牙刷"],
    paw: ["爪子", "小动物"],
    wing: ["翅膀", "会飞"]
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
  VM.isFormulaOrNonAnswer = function (text) {
    if (text === null || text === undefined) return true;
    var orig = String(text).trim();
    if (!orig) return true;
    // 含运算符号、算式口语词（加/减/乘/除）或等号/问号/疑问词（几/多少/什么/怎么/不知道）一律视为念题或念算式
    if (/[+＋\-－−×÷\/=＝?？]/.test(orig)) return true;
    if (/(?:加|减|乘|除|几|多少|什么|哪个|怎么|为什么|不知道|念了|放了|往里|不对|不行)/.test(orig)) return true;
    // 检测多个独立数字（如「已有3颗变成5颗」「一二三四五」「3和5」）；先剔除「一共有/一共/一样」固定词头防误伤「一共有两只」
    var origHalf = orig
      .replace(/[０-９]/g, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xFEE0); })
      .replace(/一共有|一共|一样/g, "");
    var numTokens = origHalf.match(/\d+|[零〇洞一幺二两俩三四五六七八九十百]+/g) || [];
    if (numTokens.length >= 2) return true;
    // 检测连续念数串（如「一二三」「一二三四五」等无十/百位值的多字数串）
    if (numTokens.length === 1 && !/^\d+$/.test(numTokens[0]) && parseCnExact(numTokens[0]) === null) return true;
    return false;
  };
  VM.parseNumber = function (text) {
    if (VM.isFormulaOrNonAnswer(text)) return null;
    var raw = VM.normalize(text);
    if (!raw || raw.length > 14) return null;
    var c = VM.clean(raw);
    if (!c) return null;
    // 仅当剥离常见口语前后缀后整体为纯数字表达时才接受，杜绝从长对话/吐槽句中硬抠数字
    if (/^\d{1,3}$/.test(c)) {
      var n = parseInt(c, 10);
      if (isFinite(n) && n >= 0 && n <= 999) return n;
    }
    var exact = parseCnExact(c);
    if (exact !== null) return exact;
    if (c.length === 1 && raw.length <= 4 && FUZZY_DIGIT[c] !== undefined) return FUZZY_DIGIT[c];
    if (c.length === 2 && raw.length <= 5) {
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

  /* ---------- 语音通话与关卡本地收音事件通道（接收父窗口推送；独立打开支持本地 WebAudio 音量回退） ---------- */
  var MIC_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>';
  var vcState = { enabled: true, status: "standby", active: false, micActive: false, policyBlocked: false, localCaptureActive: false, asrActive: false, localLevelActive: false, localMicError: "" };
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
    on: function (kind, fn, opts) {
      var list = vcListeners[kind];
      if (!list || typeof fn !== "function") return;
      var key = opts && opts.key ? String(opts.key) : "";
      if (key) {
        fn.__vcKey = key;
        for (var i = list.length - 1; i >= 0; i--) {
          if (list[i] === fn || (list[i] && list[i].__vcKey === key)) list.splice(i, 1);
        }
      } else if (list.indexOf(fn) >= 0) {
        return;
      }
      list.push(fn);
    },
    _listenerCount: function (kind) { return vcListeners[kind] ? vcListeners[kind].length : 0; },
    matchExactCommand: function (raw, re) {
      var norm = String(raw || "").trim().replace(/^[\s，,。\.！？!?:：；;“”"'（）()]+|[\s，,。\.！？!?:：；;“”"'（）()啊呀吧呢啦哦哈]+$/g, "");
      if (!norm || norm.length > 10) return false;
      return !!(re && re.test(norm));
    },
    clearListeners: function () { vcListeners.state = []; vcListeners.level = []; vcListeners.transcript = []; stopLocalMic(); },
    requestLocalCapture: function () {
      if (isHostedFrame()) { Kit.emit("voice.request_local_capture", {}); return; }
      Kit.VoiceCall.requestStart();
    },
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
      if (action === "voice.tts_stop") {
        Kit.stopSpeech("parent_stop", { localOnly: true });
        return true;
      }
      if (action === "voice.tts_mute") {
        var muted = !!(payload && payload.muted);
        Kit.voiceCallMuted = muted;
        window.__kidsVoiceCallMuted = muted;
        if (muted || (payload && payload.cancel)) Kit.stopSpeech("parent_mute", { localOnly: true });
        return true;
      }
      if (action === "voice.call_state") {
        vcState = Object.assign({}, vcState, payload || {});
        if (payload && typeof payload.voiceCallMuted === "boolean") {
          Kit.voiceCallMuted = payload.voiceCallMuted;
          window.__kidsVoiceCallMuted = payload.voiceCallMuted;
          if (Kit.voiceCallMuted) Kit.stopSpeech("parent_call_mute", { localOnly: true });
        }
        vcListeners.state.forEach(function (fn) { try { fn(vcState); } catch (e) {} });
        return true;
      }
      if (action === "voice.level") {
        vcListeners.level.forEach(function (fn) { try { fn(payload || {}); } catch (e) {} });
        return true;
      }
      if (action === "voice.transcript") {
        if (payload && (payload.isFinal === false || payload.is_final === false || payload.final === false)) {
          try {
            console.info("[kids-island][voice-guard] kit_dropped_interim_transcript", {
              source: payload.source || "unknown",
              textLen: String(payload.transcript || "").length
            });
          } catch (e) {}
          return true;
        }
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

      var isLocal = opts.localCapture === true;
      function sync(st) {
        if (isLocal) {
          var liveLocal = !!(st && (st.localCaptureActive || st.asrActive || st.localLevelActive || st.micActive || st.active));
          var blocked = !liveLocal && !!(st && (st.localMicError === "denied" || st.status === "denied" || st.policyBlocked));
          btn.classList.toggle("off", blocked);
          txt.textContent = blocked ? "点我收音" : labelText;
          btn.title = blocked ? "需要允许麦克风权限，点此重试本地收音" : labelText;
          btn.setAttribute("aria-label", btn.title);
          return;
        }
        var on = st.enabled !== false;
        btn.classList.toggle("off", !on);
        txt.textContent = on ? labelText : "AI通话已关";
        btn.title = on ? labelText : "AI 通话已关闭，点此开启波波通话";
        btn.setAttribute("aria-label", on ? labelText : "AI 通话已关闭，点此开启波波通话");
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
        if (isLocal) {
          Kit.VoiceCall.requestLocalCapture();
          Kit.say(opts.hint || "直接大声读出来就可以，不用开 AI 通话也能收音哦！", { speak: true });
          return;
        }
        if (vcState.enabled === false) {
          Kit.VoiceCall.requestStart();
          Kit.flash("正在开启波波 AI 通话～");
        } else {
          Kit.say(opts.hint || "直接大声说出答案，波波听到就能帮你选上哦！", { speak: true });
        }
      });
      if (isHostedFrame()) Kit.emit("voice.probe", {});
      return btn;
    }
  };
  window.StageVoice = Kit.VoiceCall;

  /* ---------- 全站通用零污染语义控件感知与语音点击桥（目标 #987） ---------- */
  var ACTION_SYNONYMS = {
    agree: ["猜对啦", "猜对了", "对", "对了", "没错", "正确", "是的"],
    "start-test": ["考考小ai", "考考小AI", "考考它", "考一考", "开始测试", "下一步", "继续"],
    run: ["出发", "开始", "运行", "执行", "跑起来"],
    step: ["单步执行", "单步", "一步一步", "走一步"],
    clear: ["清空", "清除", "全部删掉"],
    undo: ["撤销", "退一步", "删掉最后一个"],
    hear: ["听一听", "再听一遍", "听一遍", "朗读", "读一遍"],
    read: ["读一读", "朗读", "念一遍", "听一听"],
    hint: ["提示", "给个提示", "帮帮我", "看提示"],
    next: ["下一题", "下一关", "下一个", "继续"],
    submit: ["确定", "提交", "检查", "确认", "好了"],
    replay: ["再玩一次", "重玩", "再来一局", "重新开始"]
  };
  var DIR_SYNONYMS = [
    [/^(?:fwd|forward|up|move_up|north)$|前进|向前|往前|向上|往上/i, ["向前走", "往前走", "前进", "向前", "向上", "往上"]],
    [/^(?:down|back|move_down|south)$|向下|往下|后退/i, ["向下走", "往下走", "向下", "往下"]],
    [/^(?:left|turn_left|move_left|west)$|左转|向左|往左/i, ["左转", "向左转", "向左", "往左"]],
    [/^(?:right|turn_right|move_right|east)$|右转|向右|往右/i, ["右转", "向右转", "向右", "往右"]],
    [/^(?:repeat|loop)$|重复|循环/i, ["重复", "循环"]]
  ];
  var POS_WORDS = [
    [/^(?:第一个|第1个|选第一个|点第一个|最左边|左边那个|左边)$/, 0],
    [/^(?:第二个|第2个|选第二个|点第二个|中间那个|中间)$/, 1],
    [/^(?:第三个|第3个|选第三个|点第三个)$/, 2],
    [/^(?:第四个|第4个|选第四个|点第四个)$/, 3],
    [/^(?:最后一个|最右边|右边那个|右边)$/, -1]
  ];

  function isVisibleEl(el) {
    if (!el || el.hidden || el.getAttribute("aria-hidden") === "true") return false;
    var cs;
    try { cs = window.getComputedStyle(el); } catch (e) { cs = null; }
    if (cs && (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0)) return false;
    var r = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
    return !!(r && r.width > 1 && r.height > 1);
  }
  function cleanBtnText(el) {
    var vLabel = el.getAttribute("data-voice-label");
    if (vLabel && vLabel.trim()) return vLabel.trim().slice(0, 32);
    var tid = el.getAttribute("data-testid") || "";
    var aria = (el.getAttribute("aria-label") || el.getAttribute("title") || "").trim();
    if (/^item-\d+$/.test(tid) && aria) return aria.slice(0, 32);
    var txt = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
    if (txt && txt.length <= 36) return txt;
    var dkey = el.getAttribute("data-key") || el.getAttribute("data-token") || "";
    if (dkey && VM && typeof VM.tokenLabel === "function") {
      var tl = VM.tokenLabel(dkey);
      if (tl) return tl;
    }
    if (aria) return aria.slice(0, 32);
    var dv = el.getAttribute("data-value") || el.getAttribute("data-char") || el.getAttribute("data-cat") || el.getAttribute("data-cmd") || "";
    return String(dv || txt || "").trim().slice(0, 32);
  }
  function inferRole(el, testid, label) {
    var explicit = el.getAttribute("data-voice-role");
    if (explicit) return explicit;
    var idl = (testid || "").toLowerCase();
    var cls = (el.className && typeof el.className === "string") ? el.className.toLowerCase() : "";
    if (/^(?:label-|choice-|opt-|geo-choice-|rd-opt-|wpa-choice-|mlg-choice-|shape-card-|obj-card-|bin-|letter-chip-|fthumb-|iva-meaning-|iva-rad-|iva-letter-|iva-syl-)/.test(idl)
      || /\b(?:cat|choice|opt|option|card-opt|word-btn|char-opt)\b/.test(cls)) return "option";
    if (/^(?:agree|start-test|run|step|next|lm-submit|sb-check-btn|dcl-next-btn|geo-next-btn|pg-next-btn|btn-start-|btn-next-)/.test(idl)
      || /(?:出发|下一题|下一关|猜对啦|考考|确定|提交|检查|开始)/.test(label)) return "primary";
    if (/^(?:hear|btn-hear|btn-say-|pg-read-btn|dcl-read-btn|sb-read-btn|sb-reset-btn|iva-read-btn|btn-replay|theater-replay|lab-replay|lm-replay)/.test(idl)
      || /(?:听一听|读一读|提示|重玩|再玩|清空|撤销)/.test(label)) return "tool";
    return "control";
  }
  function buildKeywords(el, testid, label, allDataKeys) {
    var out = [];
    function add(w) {
      var s = String(w || "").trim();
      if (!s || s.length > 24 || out.indexOf(s) >= 0 || out.length >= 8) return;
      out.push(s);
    }
    var custom = el.getAttribute("data-voice-keywords") || "";
    if (custom) custom.split(/[,，|｜]/).forEach(add);
    var dkey = el.getAttribute("data-key") || el.getAttribute("data-token") || "";
    if (dkey && VM && typeof VM.tokenAliases === "function") {
      VM.tokenAliases(dkey, allDataKeys).slice(0, 6).forEach(add);
    }
    var aria = (el.getAttribute("aria-label") || "").trim();
    if (aria && aria !== label) add(aria);
    var tidLow = (testid || "").toLowerCase();
    if (ACTION_SYNONYMS[tidLow]) ACTION_SYNONYMS[tidLow].forEach(add);
    Object.keys(ACTION_SYNONYMS).forEach(function (k) {
      if (tidLow.indexOf(k) >= 0 && tidLow !== k) ACTION_SYNONYMS[k].slice(0, 4).forEach(add);
    });
    var dcmd = (el.getAttribute("data-cmd") || el.getAttribute("data-block") || el.getAttribute("data-dir") || "").trim();
    var probe = [dcmd, tidLow, label].filter(Boolean).join(" ");
    DIR_SYNONYMS.forEach(function (pair) {
      if (pair[0].test(probe)) pair[1].forEach(add);
    });
    var numStr = (el.getAttribute("data-value") || label || "").trim();
    if (/^\d{1,2}$/.test(numStr)) {
      var n = parseInt(numStr, 10);
      add(String(n));
      if (n >= 0 && n <= 20) {
        add(Kit.cn(n));
        add("数字" + n);
        if (n === 2) add("两");
      }
    }
    return out;
  }

  var _vaLastSig = "";
  var _vaSyncTimer = null;
  var _vaObserver = null;
  var _vaContextProvider = null;

  function scanElements() {
    var nodes = Array.prototype.slice.call(document.querySelectorAll("button,[role=button],[data-voice-action],a[href],input[type=range],input[type=number],input[type=text],select"));
    var visible = nodes.filter(function (el) {
      if (el.classList && (el.classList.contains("voice-cue") || el.classList.contains("ki-spk-btn") || el.classList.contains("kit-read-btn"))) return false;
      if (el.getAttribute && el.getAttribute("data-voice-ignore") === "1") return false;
      return isVisibleEl(el);
    });
    var allDataKeys = visible.map(function (el) { return el.getAttribute("data-key") || el.getAttribute("data-token") || ""; }).filter(Boolean);
    var usedIds = {};
    var rawEntries = [];
    for (var i = 0; i < visible.length && rawEntries.length < 64; i++) {
      var el = visible[i];
      var tag = (el.tagName || "").toLowerCase();
      var testid = el.getAttribute("data-testid") || "";
      var label = cleanBtnText(el);
      if (!label && (tag === "input" || tag === "select")) {
        label = (el.getAttribute("aria-label") || el.getAttribute("placeholder") || testid || el.id || tag).slice(0, 32);
      }
      if (!label) continue;
      var rawId = el.getAttribute("data-voice-action") || el.getAttribute("data-action-id") || testid || el.id || ("btn-" + i);
      var aid = rawId;
      if (usedIds[aid]) aid = rawId + "-" + i;
      usedIds[aid] = true;
      var role = (tag === "input" || tag === "select") ? "input" : inferRole(el, testid, label);
      var kw = buildKeywords(el, testid, label, allDataKeys);
      var item = {
        action_id: aid,
        label: label,
        role: role,
        scope: "stage",
        disabled: !!(el.disabled || el.getAttribute("aria-disabled") === "true")
      };
      if (tag === "input" || tag === "select") {
        item.input_type = tag === "select" ? "select" : String(el.type || "text").toLowerCase();
        item.value = String(el.value != null ? el.value : "");
        if (el.min !== undefined && el.min !== "") item.min = String(el.min);
        if (el.max !== undefined && el.max !== "") item.max = String(el.max);
        if (el.step !== undefined && el.step !== "") item.step = String(el.step);
      }
      if (testid) item.testid = testid;
      if (kw.length) item.keywords = kw;
      var prio = 2;
      if (!item.disabled && (role === "primary" || role === "option" || role === "input" || /^(?:pal-|run$|submit$|next$|choice-|opt-|label-|lab-step-|hg-|btn-start-|zone-|spell-|brick-)/.test(testid) || /^(?:zone-|spell-|brick-)/.test(aid))) {
        prio = 0;
      } else if (role === "primary" || /^(?:run$|clear$|undo$|step$|toggle-live-mode$|submit$|next$)/.test(testid)) {
        prio = 1;
      } else if (/^(?:level-dot-|blk-)/.test(testid)) {
        prio = 3;
      }
      rawEntries.push({ el: el, item: item, prio: prio, idx: rawEntries.length });
    }
    rawEntries.sort(function (a, b) { return a.prio !== b.prio ? a.prio - b.prio : a.idx - b.idx; });
    var entries = [];
    var optCounter = 0;
    for (var j = 0; j < rawEntries.length && entries.length < 28; j++) {
      var cur = rawEntries[j];
      if (cur.item.role === "option") {
        optCounter += 1;
        cur.item.option_index = optCounter;
      }
      entries.push({ el: cur.el, item: cur.item });
    }
    return entries;
  }
  function collectContext() {
    var app = document.getElementById("app");
    var tpl = (app && app.getAttribute("data-testid")) || "";
    var badge = document.querySelector("[data-testid=badge]");
    var phaseNode = document.querySelector("[data-testid=phase]");
    var sampleNode = document.querySelector("[data-testid=sample-name]");
    var promptNode = document.querySelector("[data-testid=prompt],[data-testid=dcl-prompt],[data-testid=geo-prompt],[data-testid=bubble]");
    var hintNode = document.querySelector("[data-testid=hint]");
    var chips = [];
    document.querySelectorAll("[data-testid^='chip-']").forEach(function (c) {
      if (chips.length < 6 && isVisibleEl(c)) {
        var t = (c.textContent || "").trim();
        if (t) chips.push(t.slice(0, 16));
      }
    });
    var ctx = {};
    if (tpl) ctx.template = tpl;
    var title = (badge && badge.textContent ? badge.textContent.trim() : document.title || "").slice(0, 48);
    if (title) ctx.title = title;
    var phase = (app && app.dataset && app.dataset.phase) || (phaseNode && phaseNode.textContent ? phaseNode.textContent.trim() : "");
    if (phase) ctx.phase = String(phase).slice(0, 32);
    if (sampleNode && isVisibleEl(sampleNode) && sampleNode.textContent.trim()) ctx.sample_name = sampleNode.textContent.trim().slice(0, 32);
    if (chips.length) ctx.chips = chips;
    if (promptNode && isVisibleEl(promptNode) && promptNode.textContent.trim()) ctx.prompt = promptNode.textContent.replace(/\s+/g, " ").trim().slice(0, 120);
    if (hintNode && isVisibleEl(hintNode) && hintNode.textContent.trim()) ctx.hint = hintNode.textContent.replace(/\s+/g, " ").trim().slice(0, 80);
    if (typeof _vaContextProvider === "function") {
      try {
        var extra = _vaContextProvider();
        if (Kit.isObj(extra)) Object.keys(extra).forEach(function (k) { ctx[k] = extra[k]; });
      } catch (e) { /* ignore */ }
    }
    return ctx;
  }
  function scoreEntry(entry, rawQuery, cleanQuery) {
    var it = entry.item;
    var nLabel = VM.normalize(it.label);
    var cLabel = VM.clean(it.label) || nLabel;
    if (!nLabel && !(it.keywords && it.keywords.length)) return 0;
    if (rawQuery === nLabel || cleanQuery === nLabel || cleanQuery === cLabel) return 100;
    var kws = Array.isArray(it.keywords) ? it.keywords : [];
    for (var i = 0; i < kws.length; i++) {
      var nk = VM.normalize(kws[i]);
      if (nk && (rawQuery === nk || cleanQuery === nk)) return 96;
    }
    var qNum = VM.parseNumber(rawQuery);
    if (qNum !== null && (/^\d{1,2}$/.test(nLabel) && parseInt(nLabel, 10) === qNum)) return 95;
    if (cleanQuery.length >= 2 && nLabel.length >= 2) {
      if (nLabel.indexOf(cleanQuery) >= 0 || cleanQuery.indexOf(nLabel) >= 0) {
        return 88 + Math.min(6, Math.round((Math.min(cleanQuery.length, nLabel.length) / Math.max(cleanQuery.length, nLabel.length)) * 6));
      }
    }
    for (var j = 0; j < kws.length; j++) {
      var nk2 = VM.normalize(kws[j]);
      if (nk2.length >= 2 && cleanQuery.length >= 2 && (nk2.indexOf(cleanQuery) >= 0 || cleanQuery.indexOf(nk2) >= 0)) return 84;
    }
    var targets = [it.label].concat(kws);
    var m = VM.matchText(rawQuery, targets);
    if (m && m.matched) {
      if (m.mode === "exact") return 94;
      if (m.mode === "number") return 92;
      if (m.mode === "contains") return 82;
      if (m.mode === "homophone") return 78;
      return 74;
    }
    return 0;
  }
  function matchInteractive(entries, params) {
    var enabled = entries.filter(function (e) { return !e.item.disabled; });
    if (!enabled.length) return { matched: false, ambiguous: false, error: "no_enabled_actions", candidates: [] };
    var aid = typeof params.action_id === "string" ? params.action_id.trim() : "";
    if (aid) {
      var aidLow = aid.toLowerCase();
      var byId = enabled.find(function (e) {
        return e.item.action_id.toLowerCase() === aidLow || (e.item.testid && e.item.testid.toLowerCase() === aidLow);
      });
      if (byId) return { matched: true, entry: byId, score: 100, mode: "action_id" };
      var disabledHit = entries.find(function (e) {
        return e.item.action_id.toLowerCase() === aidLow || (e.item.testid && e.item.testid.toLowerCase() === aidLow);
      });
      if (disabledHit) return { matched: false, ambiguous: false, error: "action_disabled", candidates: enabled.slice(0, 6).map(function (e) { return e.item; }) };
    }
    var idx = params.index != null ? parseInt(params.index, 10) : NaN;
    if (isFinite(idx) && idx >= 1) {
      var optPool = enabled.filter(function (e) { return e.item.role === "option"; });
      var pool = optPool.length ? optPool : enabled;
      if (idx <= pool.length) return { matched: true, entry: pool[idx - 1], score: 95, mode: "index" };
    }
    var qRaw = String(params.label || params.query || "").trim();
    if (!qRaw) return { matched: false, ambiguous: false, error: "no_matching_action", candidates: enabled.slice(0, 6).map(function (e) { return e.item; }) };
    var nq = VM.normalize(qRaw);
    var cq = VM.clean(qRaw) || nq;
    for (var pi = 0; pi < POS_WORDS.length; pi++) {
      if (POS_WORDS[pi][0].test(nq)) {
        var opts = enabled.filter(function (e) { return e.item.role === "option"; });
        if (opts.length) {
          var pos = POS_WORDS[pi][1];
          var picked = pos < 0 ? opts[opts.length - 1] : opts[pos];
          if (picked) return { matched: true, entry: picked, score: 90, mode: "position" };
        }
      }
    }
    var scored = enabled.map(function (e) {
      return { entry: e, score: scoreEntry(e, nq, cq) };
    }).filter(function (s) { return s.score >= 72; }).sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      var ra = a.entry.item.role === "option" ? 1 : 0;
      var rb = b.entry.item.role === "option" ? 1 : 0;
      return rb - ra;
    });
    if (!scored.length) {
      return { matched: false, ambiguous: false, error: "no_matching_action", candidates: enabled.slice(0, 6).map(function (e) { return e.item; }) };
    }
    if (scored.length >= 2 && scored[0].score < 98 && (scored[0].score - scored[1].score) <= 4) {
      return {
        matched: false,
        ambiguous: true,
        error: "ambiguous_action",
        candidates: scored.slice(0, 4).map(function (s) { return s.entry.item; })
      };
    }
    return { matched: true, entry: scored[0].entry, score: scored[0].score, mode: scored[0].score >= 95 ? "exact" : "semantic" };
  }
  function syncActions(force) {
    try {
      var entries = scanElements();
      var actions = entries.map(function (e) { return e.item; });
      var context = collectContext();
      var sig = JSON.stringify({ actions: actions, context: context });
      if (!force && sig === _vaLastSig) return;
      _vaLastSig = sig;
      Kit.emit("stage.actions_sync", { actions: actions, context: context });
    } catch (e) { /* ignore */ }
  }
  function scheduleSync(delayMs) {
    if (_vaSyncTimer) clearTimeout(_vaSyncTimer);
    _vaSyncTimer = setTimeout(function () { _vaSyncTimer = null; syncActions(false); }, delayMs == null ? 120 : delayMs);
  }

  var _vaTransitionUntil = 0;
  var _vaTransitionResolvers = [];
  function flushTransitionResolvers() {
    if (!_vaTransitionResolvers.length) return;
    var list = _vaTransitionResolvers.splice(0);
    for (var i = 0; i < list.length; i++) {
      try { list[i](); } catch (e) {}
    }
  }

  Kit.VoiceActions = {
    setContextProvider: function (fn) {
      _vaContextProvider = typeof fn === "function" ? fn : null;
    },
    collect: function () {
      return { actions: scanElements().map(function (e) { return e.item; }), context: collectContext() };
    },
    syncNow: function (force) { syncActions(!!force); },
    markTransition: function (ms) {
      var dur = Math.max(120, Math.min(1800, Number(ms) || 600));
      _vaTransitionUntil = Math.max(_vaTransitionUntil, Date.now() + dur);
    },
    endTransition: function () {
      _vaTransitionUntil = 0;
      flushTransitionResolvers();
      scheduleSync(30);
    },
    startObserving: function () {
      if (_vaObserver || typeof MutationObserver !== "function") return;
      var root = document.getElementById("app") || document.body;
      if (!root) return;
      _vaObserver = new MutationObserver(function () { scheduleSync(120); });
      _vaObserver.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled", "hidden", "style", "class", "data-phase"] });
      scheduleSync(40);
    },
    handleInteract: function (payload) {
      var p = Kit.isObj(payload) ? payload : {};
      var rid = String(p.request_id || "");
      var entries = scanElements();
      var beforeActions = entries.map(function (e) { return e.item; });
      var beforeCtx = collectContext();
      var beforeSig = JSON.stringify({ actions: beforeActions, context: beforeCtx });
      var emittedBefore = emitted.length;
      var speechBefore = window.__kitSpeech.length;
      var fastRepeat = !!p.fast_repeat;
      var res = matchInteractive(entries, p);
      if (!res.matched || !res.entry) {
        Kit.emit("stage.interact_result", {
          request_id: rid,
          ok: false,
          matched: false,
          ambiguous: !!res.ambiguous,
          scope: "stage",
          candidates: res.candidates || [],
          next_actions: beforeActions,
          stage_context: beforeCtx,
          error: res.error || "no_matching_action"
        });
        return false;
      }
      var targetEl = res.entry.el;
      var matchedItem = res.entry.item;
      var elTag = (targetEl.tagName || "").toLowerCase();
      var hasVal = p.value !== undefined && p.value !== null && p.value !== "";
      try {
        if (targetEl.classList) {
          targetEl.classList.add("ki-voice-hit");
          setTimeout(function () { try { targetEl.classList.remove("ki-voice-hit"); } catch (e) {} }, 380);
        }
        if (typeof targetEl.focus === "function") targetEl.focus({ preventScroll: true });
        Kit.VoiceActions._inInteractClick = true;
        try {
          if (hasVal && (elTag === "input" || elTag === "select" || elTag === "textarea")) {
            var nextVal = String(p.value);
            if (elTag === "input" && (targetEl.type === "range" || targetEl.type === "number")) {
              var numV = Number(nextVal);
              if (isFinite(numV)) {
                if (targetEl.min !== "" && isFinite(Number(targetEl.min))) numV = Math.max(Number(targetEl.min), numV);
                if (targetEl.max !== "" && isFinite(Number(targetEl.max))) numV = Math.min(Number(targetEl.max), numV);
                nextVal = String(numV);
              }
            }
            targetEl.value = nextVal;
            targetEl.dispatchEvent(new Event("input", { bubbles: true }));
            targetEl.dispatchEvent(new Event("change", { bubbles: true }));
          } else if (typeof targetEl.click === "function") {
            targetEl.click();
          } else {
            targetEl.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
          }
        } finally {
          Kit.VoiceActions._inInteractClick = false;
        }
      } catch (err) {
        Kit.emit("stage.interact_result", {
          request_id: rid,
          ok: false,
          matched: false,
          ambiguous: false,
          scope: "stage",
          matched_action: matchedItem,
          error: String((err && err.message) || err)
        });
        return false;
      }
      var doneSent = false;
      var pollTimer = null;
      var tStart = Date.now();
      function hasLessonCleared() {
        for (var i = emittedBefore; i < emitted.length; i++) {
          if (emitted[i] && emitted[i][0] === "lesson.result") return true;
        }
        return false;
      }
      function finishInteract(clearedFlag) {
        if (doneSent) return;
        doneSent = true;
        if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
        var afterEntries = scanElements();
        var nextActions = afterEntries.map(function (e) { return e.item; });
        var nextCtx = collectContext();
        _vaLastSig = JSON.stringify({ actions: nextActions, context: nextCtx });
        var spokenText = (window.__kitSpeech.length > speechBefore && Kit._lastSpoken && Kit._lastSpoken.text)
          ? String(Kit._lastSpoken.text).slice(0, 120)
          : "";
        Kit.emit("stage.actions_sync", { actions: nextActions, context: nextCtx });
        Kit.emit("stage.interact_result", {
          request_id: rid,
          ok: true,
          matched: true,
          ambiguous: false,
          cleared: !!(clearedFlag || hasLessonCleared()),
          scope: "stage",
          matched_action: matchedItem,
          clicked_label: matchedItem.label,
          match_mode: res.mode,
          score: res.score,
          spoken_text: spokenText || undefined,
          next_actions: nextActions,
          stage_context: nextCtx
        });
      }
      if (fastRepeat) {
        setTimeout(function () { finishInteract(false); }, 15);
        return true;
      }
      var lastChangedAt = 0;
      var lastSeenSig = beforeSig;
      function checkSettled() {
        if (doneSent) return;
        var now = Date.now();
        var elapsed = now - tStart;
        if (hasLessonCleared()) { finishInteract(true); return; }
        var inTransition = _vaTransitionUntil > now;
        var curActions = scanElements().map(function (e) { return e.item; });
        var curCtx = collectContext();
        var curSig = JSON.stringify({ actions: curActions, context: curCtx });
        if (curSig !== lastSeenSig) {
          lastSeenSig = curSig;
          lastChangedAt = now;
        }
        if (!inTransition) {
          if (curSig !== beforeSig && lastChangedAt && (now - lastChangedAt) >= 30) {
            finishInteract(false);
            return;
          }
          if (curSig === beforeSig && elapsed >= 140) {
            finishInteract(false);
            return;
          }
        }
        if (elapsed >= 1250) {
          finishInteract(false);
          return;
        }
        pollTimer = setTimeout(checkSettled, 30);
      }
      _vaTransitionResolvers.push(function () {
        if (!doneSent) {
          if (pollTimer) clearTimeout(pollTimer);
          pollTimer = setTimeout(checkSettled, 25);
        }
      });
      pollTimer = setTimeout(checkSettled, 35);
      return true;
    }
  };

  function fallbackReadAloud(userInit) {
    var before = window.__kitSpeech.length;
    if (Kit._readAloudFn) {
      try {
        Kit._readAloudFn(userInit ? { userInitiated: true } : { essentialPrompt: true });
        if (window.__kitSpeech.length > before) return true;
      } catch (e) { /* fallback */ }
    }
    var readSelectors = [
      '[data-testid="phys-read"]',
      '[data-testid$="-read-btn"]',
      '[data-testid="hear"]',
      '[data-testid="replay"]',
      '[data-testid="hg-btn-speak"]',
      '[data-testid="sight-orb"]'
    ];
    for (var i = 0; i < readSelectors.length; i++) {
      var btn = document.querySelector(readSelectors[i]);
      if (btn && !btn.disabled && isVisibleEl(btn)) {
        try { btn.click(); } catch (e) { /* ignore */ }
        if (window.__kitSpeech.length > before) return true;
      }
    }
    var promptSelectors = [
      '[data-testid="phys-prompt"]',
      '[data-testid="prompt"]',
      '[data-testid="dcl-prompt"]',
      '[data-testid="geo-prompt"]',
      '[data-testid="hg-q-prompt"]',
      '[data-testid="bubble"]',
      '[data-testid="hint"]'
    ];
    for (var j = 0; j < promptSelectors.length; j++) {
      var node = document.querySelector(promptSelectors[j]);
      if (node && isVisibleEl(node)) {
        var txt = (node.textContent || "").replace(/\s+/g, " ").trim();
        if (txt) {
          Kit.speak(txt, "zh-CN", userInit ? { userInitiated: true } : { essentialPrompt: true });
          return window.__kitSpeech.length > before;
        }
      }
    }
    return false;
  }

  /* ---------- StageBridge ---------- */
  Kit.bridge = function (impl) {
    var B = window.StageBridge = {
      init: function (a) {
        Kit.stopSpeech("stage_init");
        Kit._readAloudFn = null;
        Kit._blindActive = false;
        Kit.VoiceCall.clearListeners();
        Kit.clearTimers();
        _vaLastSig = "";
        _vaContextProvider = null;
        impl.init(Kit.isObj(a) ? a : {});
        Kit.VoiceActions.startObserving();
        scheduleSync(60);
      },
      onAct: function (action, payload) {
        var actName = String(action || "");
        var data = Kit.isObj(payload) ? payload : {};
        if (actName === "voice.interact" || actName === "stage.interact") {
          Kit.VoiceActions.handleInteract(data);
          return;
        }
        if (actName === "voice.sync_actions") {
          Kit.VoiceActions.syncNow(true);
          return;
        }
        if (Kit.VoiceCall._onParent(actName, data)) return;
        var reqId = typeof data._request_id === "string" ? data._request_id : "";
        var beforeSpeech = window.__kitSpeech.length;
        var actErr = null;
        var isUserReadAct = actName === "read_aloud" && !!data.userInitiated;
        if (isUserReadAct) Kit._actUserInitiatedDepth += 1;
        try {
          if (typeof impl.act === "function") impl.act(actName, data);
          if (actName === "read_aloud" && window.__kitSpeech.length === beforeSpeech) {
            fallbackReadAloud(!!data.userInitiated);
          }
        } catch (e) {
          actErr = String((e && e.message) || e);
          console.warn("[kit] act failed", actName, actErr);
          if (actName === "read_aloud" && window.__kitSpeech.length === beforeSpeech) {
            try { fallbackReadAloud(!!data.userInitiated); } catch (e2) { /* ignore */ }
          }
        } finally {
          if (isUserReadAct) Kit._actUserInitiatedDepth = Math.max(0, Kit._actUserInitiatedDepth - 1);
        }
        if (reqId) {
          var spoke = window.__kitSpeech.length > beforeSpeech;
          var lastSp = spoke && Kit._lastSpoken ? Kit._lastSpoken : null;
          var ok = !actErr && (actName !== "read_aloud" || spoke);
          Kit.emit("stage.act_result", {
            request_id: reqId,
            ok: ok,
            action: actName,
            spoke: spoke,
            spoken_text: lastSp ? lastSp.text : "",
            lang: lastSp ? lastSp.lang : "",
            error: actErr || (!ok ? "no_readable_prompt" : null)
          });
        }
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
