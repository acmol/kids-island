/** 按需懒加载图片与视频舞台渲染器（目标 #737/#925 弱网首屏零额外字节）。 */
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

function fmtTime(sec) {
  if (!isFinite(sec) || sec < 0) return "0:00";
  const s = Math.floor(sec);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function mountImageStage(mgr, cmd, meta, token) {
  if (token !== mgr.token) return;
  const src = safeMediaSrc(cmd.src);
  if (!src) {
    mgr._mountError("这张图片暂时找不到，先看看别的吧。", token);
    return;
  }
  const wrap = el("div", "image-stage");
  wrap.dataset.testid = "image-stage";
  wrap.dataset.zoom = "1.00";
  const img = document.createElement("img");
  img.className = "stage-image";
  img.alt = typeof cmd.caption === "string" && cmd.caption ? cmd.caption : (meta.title || "绘本插画");
  img.decoding = "async";
  img.loading = "lazy";
  img.src = src;
  img.draggable = false;
  img.dataset.testid = "stage-image";
  const state = { scale: 1, tx: 0, ty: 0, dragging: false, moved: false, startX: 0, startY: 0, baseTx: 0, baseTy: 0 };
  mgr.imageState = state;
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
    if (token === mgr.token) mgr._mountError("这张图片暂时打不开，先看看别的吧。", token);
  });
  wrap.addEventListener("click", (ev) => {
    if (ev.target.closest(".zoom-btn")) return;
    if (state.moved) { state.moved = false; return; }
    if (state.scale > 1.01) setZoom(1);
    else setZoom(1.6);
    if (mgr.options.onTap) mgr.options.onTap();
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
  mgr.root.replaceChildren(wrap);
  apply();
}

export function mountVideoStage(mgr, cmd, meta, token) {
  if (token !== mgr.token) return;
  const src = safeMediaSrc(cmd.src);
  if (!src) {
    mgr._mountError("这个小视频暂时找不到，先看看别的吧。", token);
    return;
  }
  const wrap = el("div", "video-stage");
  wrap.dataset.testid = "video-stage";
  const video = document.createElement("video");
  video.setAttribute("playsinline", "");
  video.setAttribute("webkit-playsinline", "");
  video.preload = cmd.autoplay ? "metadata" : "none";
  video.dataset.testid = "stage-video";
  video.dataset.preload = video.preload;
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
  const progressHit = el("div", "video-progress-hit");
  progressHit.dataset.testid = "video-progress-hit";
  const progress = el("div", "video-progress");
  progress.dataset.testid = "video-progress";
  const fill = document.createElement("i");
  progress.appendChild(fill);
  progressHit.appendChild(progress);
  const timeEl = el("span", "video-time", "0:00 / 0:00");
  timeEl.dataset.testid = "video-time";
  controls.append(playBtn, progressHit, timeEl);

  let failed = false;
  const showFallback = () => {
    if (failed || token !== mgr.token) return;
    failed = true;
    try { video.pause(); } catch (e) { /* ignore */ }
    const fb = el("div", "video-fallback");
    fb.dataset.testid = "video-fallback";
    fb.innerHTML = `<svg viewBox="0 0 120 120" aria-hidden="true"><rect x="14" y="26" width="92" height="64" rx="16" fill="#d8f3ff" stroke="#6bb6d8" stroke-width="5"/><path d="M48 45l26 18-26 18V45z" fill="#ff9b45"/><circle cx="42" cy="18" r="8" fill="#ffd166"/><circle cx="78" cy="18" r="8" fill="#ff8fa3"/></svg>`;
    fb.append(el("h3", null, "小短片还在路上"), el("p", null, "先和波波玩一会儿，等等它吧～"));
    wrap.appendChild(fb);
    if (mgr.videoPlaying) {
      mgr.videoPlaying = false;
      if (mgr.options.onVideoChange) mgr.options.onVideoChange(false);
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
    mgr.videoPlaying = true;
    updatePlayIcon();
    if (mgr.options.onVideoChange) mgr.options.onVideoChange(true);
  });
  video.addEventListener("pause", () => {
    wrap.classList.remove("playing");
    mgr.videoPlaying = false;
    updatePlayIcon();
    if (mgr.options.onVideoChange) mgr.options.onVideoChange(false);
  });
  video.addEventListener("ended", () => {
    wrap.classList.remove("playing");
    mgr.videoPlaying = false;
    updatePlayIcon();
    updateTime();
    if (mgr.options.onVideoChange) mgr.options.onVideoChange(false);
  });
  video.addEventListener("timeupdate", updateTime);
  video.addEventListener("loadedmetadata", updateTime);
  let lastToggleTs = 0;
  const togglePlay = () => {
    if (failed) return;
    const now = Date.now();
    if (now - lastToggleTs < 240) return;
    lastToggleTs = now;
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
  progressHit.addEventListener("click", (ev) => {
    if (!isFinite(video.duration) || video.duration <= 0) return;
    const rect = progress.getBoundingClientRect();
    const ratio = clamp((ev.clientX - rect.left) / rect.width, 0, 1);
    try { video.currentTime = ratio * video.duration; } catch (e) { /* ignore */ }
  });

  wrap.append(video, chip, bigPlay, controls);
  mgr.videoEl = video;
  mgr.root.replaceChildren(wrap);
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
