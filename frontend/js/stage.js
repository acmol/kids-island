import { BoboView } from "./companion.js";
import { PLAY_ICON, PAUSE_ICON, clamp } from "./icons.js";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function safeMediaSrc(src) {
  if (typeof src !== "string" || !src.trim()) return null;
  const u = src.trim();
  if (u.startsWith("/") && !u.startsWith("//")) return u;
  if (u.startsWith("data:image/")) return u;
  try {
    const parsed = new URL(u, window.location.origin);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.href;
  } catch (e) { /* ignore */ }
  return null;
}

let fontEmbedDisabled = false;

function fontBlobToDataUri(signal) {
  return fetch("/fonts/ZCOOLKuaiLe-Regular.ttf", { cache: "force-cache", credentials: "same-origin", signal })
    .then((res) => (res.ok ? res.blob() : null))
    .then((blob) => new Promise((resolve) => {
      if (!blob) { resolve(null); return; }
      const reader = new FileReader();
      reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(blob);
    }));
}

async function embeddedFontUri() {
  if (fontEmbedDisabled) return null;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 700);
  try {
    const uri = await fontBlobToDataUri(ctrl.signal);
    clearTimeout(timer);
    if (!uri) {
      fontEmbedDisabled = true;
      console.info("[kids-island] sandbox font embed unavailable; fallback to system font");
      return null;
    }
    return uri;
  } catch (e) {
    clearTimeout(timer);
    fontEmbedDisabled = true;
    console.info("[kids-island] sandbox font embed aborted; fallback to system font");
    return null;
  }
}

function fontStyle(fontUri) {
  const src = fontUri || "/fonts/ZCOOLKuaiLe-Regular.ttf";
  return `<style>@font-face{font-family:"KidsRound";src:url("${src}") format("truetype");font-display:swap}</style>`;
}

function bridgeBootstrap(args, fontUri) {
  let argsJson = "{}";
  try {
    argsJson = JSON.stringify(args && typeof args === "object" ? args : {});
  } catch (e) { argsJson = "{}"; }
  argsJson = argsJson.replace(/</g, "\\u003c").replace(/[\u2028\u2029]/g, " ");
  return `${fontStyle(fontUri)}<script>(function(){
  try { window.supai = window.supai || {}; window.supai.args = ${argsJson}; } catch (e) {}
  function post(name, data) {
    try { window.parent.postMessage({ source: "kids-island-stage", stage: String(name || ""), data: data == null ? null : data }, "*"); } catch (e) {}
  }
  if (!window.StageBridge || typeof window.StageBridge !== "object") {
    window.StageBridge = { init: function () {}, onAct: function () {}, emit: post };
  } else if (typeof window.StageBridge.emit !== "function") {
    window.StageBridge.emit = post;
  }
  window.addEventListener("message", function (ev) {
    var d = ev.data;
    if (!d || d.type !== "kids-island:act") return;
    try {
      if (window.StageBridge && typeof window.StageBridge.onAct === "function") {
        window.StageBridge.onAct(String(d.action || ""), d.payload && typeof d.payload === "object" ? d.payload : {});
      }
    } catch (e) {}
  });
})();<\/script>`;
}

export function buildTemplateDocument(html, args, fontUri = null) {
  const snippet = bridgeBootstrap(args, fontUri);
  if (typeof html !== "string") html = "";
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

function fmtTime(sec) {
  if (!isFinite(sec) || sec < 0) return "0:00";
  const s = Math.floor(sec);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export class StageManager {
  constructor(root, options = {}) {
    this.root = root;
    this.options = options;
    this.token = 0;
    this.current = null;
    this.iframe = null;
    this.videoEl = null;
    this.videoPlaying = false;
    this.bobo = null;
    this.imageState = null;
    this.frameErrors = 0;
  }

  _cleanup() {
    if (this.videoEl) {
      try { this.videoEl.pause(); } catch (e) { /* ignore */ }
      this.videoEl = null;
    }
    if (this.videoPlaying) {
      this.videoPlaying = false;
      if (this.options.onVideoChange) this.options.onVideoChange(false);
    }
    this.iframe = null;
    this.bobo = null;
    this.imageState = null;
    this.root.replaceChildren();
  }

  show(cmd, meta = {}) {
    this.token += 1;
    const token = this.token;
    this._cleanup();
    const kind = cmd && cmd.kind ? cmd.kind : "companion";
    this.root.dataset.stageKind = kind;
    this.current = { kind, cmd, meta, token };
    this.root.dataset.stageToken = String(token);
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
      try {
        const res = await fetch(`/templates/${encodeURIComponent(name)}.html`, { cache: "no-store", credentials: "same-origin" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        html = await res.text();
      } catch (e) {
        console.warn("[kids-island] template load failed", name, e && e.message);
        if (token === this.token) this._mountError("这个小游戏还在赶来的路上，先和波波玩一会儿吧。", token);
        return;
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
    iframe.setAttribute("allow", "autoplay");
    iframe.setAttribute("title", meta.title || (kind === "template" ? "互动小游戏" : "互动小舞台"));
    iframe.setAttribute("data-testid", "stage-iframe");
    iframe.dataset.kind = kind;
    iframe.dataset.template = cmd.template || "";
    iframe.srcdoc = buildTemplateDocument(html, args, fontUri);
    this.iframe = iframe;
    this.root.replaceChildren(iframe);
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

  _mountImage(cmd, meta, token) {
    const src = safeMediaSrc(cmd.src);
    if (!src) {
      this._mountError("这张图片暂时找不到，先看看别的吧。", token);
      return;
    }
    const wrap = el("div", "image-stage");
    wrap.dataset.testid = "image-stage";
    wrap.dataset.zoom = "1.00";
    const img = document.createElement("img");
    img.className = "stage-image";
    img.alt = typeof cmd.caption === "string" && cmd.caption ? cmd.caption : (meta.title || "绘本插画");
    img.src = src;
    img.draggable = false;
    img.dataset.testid = "stage-image";
    const state = { scale: 1, tx: 0, ty: 0, dragging: false, moved: false, startX: 0, startY: 0, baseTx: 0, baseTy: 0 };
    this.imageState = state;
    const apply = () => {
      img.style.transform = `translate(${state.tx}px, ${state.ty}px) scale(${state.scale})`;
      img.classList.toggle("zoomed", state.scale > 1.01);
      wrap.dataset.zoom = state.scale.toFixed(2);
    };
    const clampPan = () => {
      const rect = wrap.getBoundingClientRect();
      const maxX = Math.max(0, (rect.width * (state.scale - 1)) / 2);
      const maxY = Math.max(0, (rect.height * (state.scale - 1)) / 2);
      state.tx = clamp(state.tx, -maxX, maxX);
      state.ty = clamp(state.ty, -maxY, maxY);
    };
    const setZoom = (next) => {
      state.scale = clamp(Number(next.toFixed(2)), 1, 2.6);
      if (state.scale <= 1.01) { state.scale = 1; state.tx = 0; state.ty = 0; }
      clampPan();
      apply();
    };
    img.addEventListener("error", () => {
      if (token === this.token) this._mountError("这张图片暂时打不开，先看看别的吧。", token);
    });
    wrap.addEventListener("click", (ev) => {
      if (ev.target.closest(".zoom-btn")) return;
      if (state.moved) { state.moved = false; return; }
      if (state.scale > 1.01) setZoom(1);
      else setZoom(1.6);
      if (this.options.onTap) this.options.onTap();
    });
    wrap.addEventListener("dblclick", (ev) => ev.preventDefault());
    img.addEventListener("pointerdown", (ev) => {
      if (state.scale <= 1.01) return;
      state.dragging = true;
      state.moved = false;
      state.startX = ev.clientX;
      state.startY = ev.clientY;
      state.baseTx = state.tx;
      state.baseTy = state.ty;
      img.classList.add("dragging");
      try { img.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    });
    img.addEventListener("pointermove", (ev) => {
      if (!state.dragging) return;
      const dx = ev.clientX - state.startX;
      const dy = ev.clientY - state.startY;
      if (Math.abs(dx) + Math.abs(dy) > 4) state.moved = true;
      state.tx = state.baseTx + dx;
      state.ty = state.baseTy + dy;
      clampPan();
      apply();
    });
    const endDrag = () => {
      if (!state.dragging) return;
      state.dragging = false;
      img.classList.remove("dragging");
    };
    img.addEventListener("pointerup", endDrag);
    img.addEventListener("pointercancel", endDrag);
    wrap.addEventListener("dragstart", (ev) => ev.preventDefault());

    const caption = el("div", "stage-caption", typeof cmd.caption === "string" ? cmd.caption : (meta.title || ""));
    caption.dataset.testid = "stage-caption";
    if (!caption.textContent) caption.hidden = true;
    const zoomBox = el("div", "stage-zoom");
    const zoomOutBtn = el("button", "zoom-btn", "−");
    zoomOutBtn.type = "button";
    zoomOutBtn.dataset.testid = "zoom-out";
    zoomOutBtn.setAttribute("aria-label", "缩小图片");
    zoomOutBtn.addEventListener("click", () => setZoom(state.scale - 0.4));
    const zoomInBtn = el("button", "zoom-btn", "+");
    zoomInBtn.type = "button";
    zoomInBtn.dataset.testid = "zoom-in";
    zoomInBtn.setAttribute("aria-label", "放大图片");
    zoomInBtn.addEventListener("click", () => setZoom(state.scale + 0.4));
    zoomBox.append(zoomOutBtn, zoomInBtn);
    wrap.append(img, caption, zoomBox);
    this.root.replaceChildren(wrap);
    apply();
  }

  _mountVideo(cmd, meta, token) {
    const src = safeMediaSrc(cmd.src);
    if (!src) {
      this._mountError("这个小视频暂时找不到，先看看别的吧。", token);
      return;
    }
    const wrap = el("div", "video-stage");
    wrap.dataset.testid = "video-stage";
    const video = document.createElement("video");
    video.setAttribute("playsinline", "");
    video.setAttribute("webkit-playsinline", "");
    video.preload = "metadata";
    video.dataset.testid = "stage-video";
    const addSource = (url, type) => {
      const s = document.createElement("source");
      s.src = url;
      if (type) s.type = type;
      video.appendChild(s);
      return s;
    };
    const sourceEls = [];
    if (/\.mp4(\?.*)?$/i.test(src)) {
      sourceEls.push(addSource(src, "video/mp4"));
      sourceEls.push(addSource(src.replace(/\.mp4(\?.*)?$/i, ".webm$1"), "video/webm"));
    } else {
      sourceEls.push(addSource(src, ""));
    }

    const chip = el("div", "video-chip", meta.title || "科普小短片");
    const bigPlay = el("button", "video-bigplay");
    bigPlay.type = "button";
    bigPlay.dataset.testid = "video-bigplay";
    bigPlay.setAttribute("aria-label", "播放视频");
    bigPlay.innerHTML = PLAY_ICON;
    const controls = el("div", "video-controls");
    const playBtn = el("button", "video-play-btn");
    playBtn.type = "button";
    playBtn.dataset.testid = "video-toggle";
    playBtn.setAttribute("aria-label", "播放或暂停");
    playBtn.innerHTML = PLAY_ICON;
    const progress = el("div", "video-progress");
    progress.dataset.testid = "video-progress";
    const fill = document.createElement("i");
    progress.appendChild(fill);
    const timeEl = el("span", "video-time", "0:00 / 0:00");
    timeEl.dataset.testid = "video-time";
    controls.append(playBtn, progress, timeEl);

    let failed = false;
    const showFallback = () => {
      if (failed || token !== this.token) return;
      failed = true;
      try { video.pause(); } catch (e) { /* ignore */ }
      const fb = el("div", "video-fallback");
      fb.dataset.testid = "video-fallback";
      fb.innerHTML = `<svg viewBox="0 0 120 120" aria-hidden="true"><rect x="14" y="26" width="92" height="64" rx="16" fill="#d8f3ff" stroke="#6bb6d8" stroke-width="5"/><path d="M48 45l26 18-26 18V45z" fill="#ff9b45"/><circle cx="42" cy="18" r="8" fill="#ffd166"/><circle cx="78" cy="18" r="8" fill="#ff8fa3"/></svg>`;
      fb.append(el("h3", null, "小短片还在路上"), el("p", null, "先和波波玩一会儿，等等它吧～"));
      wrap.appendChild(fb);
      if (this.videoPlaying) {
        this.videoPlaying = false;
        if (this.options.onVideoChange) this.options.onVideoChange(false);
      }
    };
    video.addEventListener("error", showFallback);
    sourceEls.forEach((s, i) => {
      s.addEventListener("error", () => { if (i === sourceEls.length - 1) showFallback(); });
    });

    const updatePlayIcon = () => {
      const paused = video.paused || video.ended;
      playBtn.innerHTML = paused ? PLAY_ICON : PAUSE_ICON;
      playBtn.setAttribute("aria-label", paused ? "播放视频" : "暂停视频");
    };
    const updateTime = () => {
      fill.style.width = `${video.duration && isFinite(video.duration) ? clamp((video.currentTime / video.duration) * 100, 0, 100) : 0}%`;
      timeEl.textContent = `${fmtTime(video.currentTime)} / ${fmtTime(video.duration)}`;
    };
    video.addEventListener("play", () => {
      wrap.classList.add("playing");
      this.videoPlaying = true;
      updatePlayIcon();
      if (this.options.onVideoChange) this.options.onVideoChange(true);
    });
    video.addEventListener("pause", () => {
      wrap.classList.remove("playing");
      this.videoPlaying = false;
      updatePlayIcon();
      if (this.options.onVideoChange) this.options.onVideoChange(false);
    });
    video.addEventListener("ended", () => {
      wrap.classList.remove("playing");
      this.videoPlaying = false;
      updatePlayIcon();
      updateTime();
      if (this.options.onVideoChange) this.options.onVideoChange(false);
    });
    video.addEventListener("timeupdate", updateTime);
    video.addEventListener("loadedmetadata", updateTime);
    const togglePlay = () => {
      if (failed) return;
      if (video.paused || video.ended) {
        if (video.ended) video.currentTime = 0;
        const p = video.play();
        if (p && p.catch) p.catch(() => {});
      } else {
        video.pause();
      }
    };
    bigPlay.addEventListener("click", togglePlay);
    playBtn.addEventListener("click", togglePlay);
    video.addEventListener("click", togglePlay);
    progress.addEventListener("click", (ev) => {
      if (!isFinite(video.duration) || video.duration <= 0) return;
      const rect = progress.getBoundingClientRect();
      const ratio = clamp((ev.clientX - rect.left) / rect.width, 0, 1);
      try { video.currentTime = ratio * video.duration; } catch (e) { /* ignore */ }
    });

    wrap.append(video, chip, bigPlay, controls);
    this.videoEl = video;
    this.root.replaceChildren(wrap);
    updatePlayIcon();
    if (cmd.autoplay) {
      let tried = false;
      const attempt = () => {
        if (tried || failed) return;
        tried = true;
        const p = video.play();
        if (p && p.catch) p.catch(() => {});
      };
      video.addEventListener("loadeddata", attempt, { once: true });
      setTimeout(attempt, 120);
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

  isActiveFrame(source) {
    return !!(this.iframe && source && source === this.iframe.contentWindow);
  }

  getState() {
    return {
      kind: this.current ? this.current.kind : "none",
      token: this.token,
      scene: this.current && this.current.cmd ? (this.current.cmd.scene || null) : null,
      template: this.current && this.current.cmd ? (this.current.cmd.template || null) : null,
      videoPlaying: this.videoPlaying,
      hasIframe: !!this.iframe,
      bobo: this.bobo ? this.bobo.getState() : null,
      zoom: this.imageState ? this.imageState.scale : null,
    };
  }
}
