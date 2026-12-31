/** 按需懒加载图片与视频舞台渲染器（目标 #737/#925 弱网首屏零额外字节）。 */
import { PLAY_ICON, PAUSE_ICON, clamp } from "./icons.js";

const _LAZY_CSS_KIDS_STAGE_MEDIA_CSS = "/* ---------- 图片舞台 ---------- */\n.image-stage {\n  position: absolute;\n  inset: 0;\n  background: #cdefff;\n  overflow: hidden;\n  display: flex;\n  align-items: center;\n  justify-content: center;\n  touch-action: none;\n}\n.stage-image {\n  width: 100%;\n  height: 100%;\n  object-fit: contain;\n  display: block;\n  user-select: none;\n  -webkit-user-drag: none;\n  transform-origin: center center;\n  transition: transform .24s cubic-bezier(.2, .9, .3, 1.1);\n  cursor: zoom-in;\n  will-change: transform;\n}\n.stage-image.zoomed { cursor: grab; transition: transform .06s linear; }\n.stage-image.dragging { cursor: grabbing; }\n.stage-caption {\n  position: absolute;\n  left: 14px;\n  bottom: 12px;\n  max-width: 68%;\n  padding: 9px 16px;\n  border-radius: 18px;\n  background: rgba(255, 253, 244, .9);\n  color: #6b4428;\n  font-size: clamp(16px, 2.2vw, 21px);\n  box-shadow: 0 4px 0 rgba(174, 121, 66, .25);\n  pointer-events: none;\n  white-space: nowrap;\n  overflow: hidden;\n  text-overflow: ellipsis;\n}\n.stage-zoom { position: absolute; right: 12px; bottom: 12px; display: flex; align-items: center; gap: 8px; z-index: 3; max-width: calc(100% - 24px); }\n.media-complete-btn {\n  height: 48px;\n  padding: 0 16px;\n  border: 0;\n  border-radius: 18px;\n  background: linear-gradient(180deg, #7be08a, #41b85c);\n  color: #fff;\n  font-size: 16px;\n  font-weight: 700;\n  letter-spacing: .5px;\n  white-space: nowrap;\n  box-shadow: 0 4px 0 #2b8a41;\n  cursor: pointer;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  flex: 0 0 auto;\n}\n.media-complete-btn:active:not(:disabled) { transform: translateY(3px); box-shadow: 0 1px 0 #2b8a41; }\n.media-complete-btn:disabled { opacity: .72; cursor: default; background: linear-gradient(180deg, #98d8a2, #6fb97f); }\n.companion-complete-btn { position: absolute; left: 50%; bottom: 18px; transform: translateX(-50%); z-index: 4; background: linear-gradient(180deg, #7be08a, #41b85c); color: #fff; box-shadow: 0 4px 0 #2b8a41; padding: 8px 22px; }\n.companion-complete-btn:active:not(:disabled) { transform: translate(-50%, 2px); box-shadow: 0 1px 0 #2b8a41; }\n.companion-complete-btn:disabled { opacity: .72; cursor: default; }\n@media (max-width: 440px) {\n  .stage-caption { top: 10px; bottom: auto; max-width: calc(100% - 28px); font-size: 14px; padding: 7px 12px; }\n  .zoom-btn { width: 44px; height: 44px; font-size: 24px; }\n  .media-complete-btn { height: 42px; padding: 0 12px; font-size: 14px; border-radius: 15px; }\n  .video-controls { gap: 6px; padding: 6px 8px; left: 8px; right: 8px; }\n  .video-play-btn { width: 44px; height: 44px; }\n  .video-time { font-size: 12px; min-width: 66px; }\n}\n.zoom-btn {\n  width: 56px;\n  height: 56px;\n  border: 0;\n  border-radius: 18px;\n  background: linear-gradient(180deg, #fffef9, #ffeecb);\n  color: #6b4428;\n  font-size: 30px;\n  line-height: 1;\n  box-shadow: 0 4px 0 #ddb473;\n  cursor: pointer;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n}\n.zoom-btn:active { transform: translateY(3px); box-shadow: 0 1px 0 #ddb473; }\n\n/* ---------- 视频舞台 ---------- */\n.video-stage {\n  position: absolute;\n  inset: 0;\n  background: #122a2b;\n  display: flex;\n  align-items: center;\n  justify-content: center;\n  overflow: hidden;\n}\n.video-stage video { width: 100%; height: 100%; object-fit: contain; display: block; background: #122a2b; }\n.video-chip {\n  position: absolute;\n  left: 14px;\n  top: 12px;\n  padding: 7px 14px;\n  border-radius: 999px;\n  background: rgba(255, 253, 244, .9);\n  color: #6b4428;\n  font-size: clamp(14px, 1.9vw, 18px);\n  pointer-events: none;\n  z-index: 2;\n}\n.video-bigplay {\n  position: absolute;\n  left: 50%;\n  top: 50%;\n  transform: translate(-50%, -50%);\n  width: 96px;\n  height: 96px;\n  border-radius: 50%;\n  border: 5px solid rgba(255, 255, 255, .9);\n  background: linear-gradient(180deg, #ffd166, #ffa83b);\n  box-shadow: 0 8px 0 #c97e1f, 0 14px 28px rgba(0, 0, 0, .28);\n  cursor: pointer;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  z-index: 3;\n  transition: transform .1s ease, opacity .16s ease;\n}\n.video-bigplay svg { width: 42px; height: 42px; margin-left: 5px; }\n.video-bigplay:active { transform: translate(-50%, calc(-50% + 5px)); }\n.video-stage.playing .video-bigplay { opacity: 0; pointer-events: none; transform: translate(-50%, -50%) scale(.8); }\n.video-controls {\n  position: absolute;\n  left: 14px;\n  right: 14px;\n  bottom: 12px;\n  display: flex;\n  align-items: center;\n  gap: 10px;\n  padding: 8px 12px;\n  border-radius: 22px;\n  background: rgba(18, 42, 43, .62);\n  backdrop-filter: blur(5px);\n  z-index: 4;\n  color: #fff;\n}\n.video-play-btn {\n  width: 56px;\n  height: 56px;\n  flex: 0 0 auto;\n  border: 0;\n  border-radius: 18px;\n  background: linear-gradient(180deg, #ffd166, #ffa83b);\n  box-shadow: 0 4px 0 #c97e1f;\n  cursor: pointer;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  color: #6b3b12;\n}\n.video-play-btn svg { width: 24px; height: 24px; }\n.video-progress-hit {\n  flex: 1 1 auto;\n  min-height: 48px;\n  display: flex;\n  align-items: center;\n  cursor: pointer;\n}\n.video-progress { width: 100%; height: 14px; border-radius: 999px; background: rgba(255, 255, 255, .28); overflow: hidden; pointer-events: none; }\n.video-progress i { display: block; height: 100%; width: 0; border-radius: 999px; background: linear-gradient(90deg, #ffd166, #ff9b45); }\n.video-time { font-size: 15px; min-width: 88px; text-align: center; letter-spacing: .5px; white-space: nowrap; }\n.video-fallback {\n  position: absolute;\n  inset: 0;\n  display: flex;\n  flex-direction: column;\n  align-items: center;\n  justify-content: center;\n  gap: 8px;\n  padding: 20px;\n  text-align: center;\n  background: linear-gradient(160deg, #e8f6ff, #fff3d6);\n  color: #6b4428;\n  z-index: 5;\n}\n.video-fallback svg { width: 120px; height: 120px; }\n.video-fallback h3 { margin: 0; font-size: clamp(22px, 3.2vw, 30px); }\n.video-fallback p { margin: 0; font-size: clamp(16px, 2.1vw, 20px); color: var(--ink-soft); }\n\n";
function _ensureStyle_kids_stage_media_css() {
  if (typeof document === "undefined" || document.getElementById("kids-stage-media-css")) return;
  const st = document.createElement("style");
  st.id = "kids-stage-media-css";
  st.textContent = _LAZY_CSS_KIDS_STAGE_MEDIA_CSS;
  const ref = document.head.querySelector('link[rel="stylesheet"]');
  document.head.insertBefore(st, ref || null);
}
_ensureStyle_kids_stage_media_css();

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

function emitMediaDone(options, kind, title) {
  if (options && typeof options.onMediaComplete === "function") {
    options.onMediaComplete({ score: 100, attempts: 1, wrong_count: 0, hints_used: 0, duration_sec: 15, title: title || "", ending: `media_${kind}_done` });
  }
}

function emitMediaReady(options, kind, title, actionLabel) {
  if (options && typeof options.onMediaActionsReady === "function") {
    options.onMediaActionsReady(
      [{ action_id: "shell:media_complete", label: actionLabel || "我看完啦 ✓", role: "primary", scope: "shell", disabled: false, keywords: ["看完啦", "看完了", "完成", "学完啦", "打完招呼", "打卡", "过关", "通关"], testid: "stage-media-complete" }],
      { kind: kind || "media", title: title || "" },
    );
  }
}

export function mountCompanionComplete(wrap, bobo, meta, options) {
  const doneBtn = el("button", "quickplay-more companion-complete-btn", "打完招呼啦 ✓");
  doneBtn.type = "button";
  doneBtn.dataset.testid = "stage-media-complete";
  doneBtn.setAttribute("aria-label", "打完招呼啦，完成这一课");
  doneBtn.addEventListener("click", () => {
    if (doneBtn.disabled) return;
    doneBtn.disabled = true;
    doneBtn.textContent = "已完成 ✓";
    if (bobo && typeof bobo.react === "function") bobo.react("happy", 1000);
    emitMediaDone(options, "companion", (meta && meta.title) || "和波波打招呼");
  });
  wrap.appendChild(doneBtn);
  emitMediaReady(options, "companion", (meta && meta.title) || "和波波打招呼", "打完招呼啦 ✓");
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
    if (ev.target.closest(".zoom-btn") || ev.target.closest(".media-complete-btn")) return;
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

  const captionText = typeof cmd.caption === "string" && cmd.caption ? cmd.caption : (meta.title || "");
  const caption = el("div", "stage-caption", captionText);
  caption.dataset.testid = "stage-caption";
  if (!caption.textContent) caption.hidden = true;
  const zoomBox = el("div", "stage-zoom");
  if (captionText && typeof mgr.options.onSpeak === "function") {
    const readBtn = el("button", "zoom-btn");
    readBtn.type = "button";
    readBtn.dataset.testid = "image-read-btn";
    readBtn.setAttribute("aria-label", "听图片介绍");
    readBtn.innerHTML = '<svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><path d="M3 9v6h4l5 4V5L7 9H3z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.2 6a8.5 8.5 0 0 1 0 12" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>';
    readBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      mgr.options.onSpeak(captionText, { userInitiated: true, keepSubtitle: true });
    });
    zoomBox.append(readBtn);
  }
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
  const completeBtn = el("button", "media-complete-btn", "我看完啦 ✓");
  completeBtn.type = "button";
  completeBtn.dataset.testid = "stage-media-complete";
  completeBtn.setAttribute("aria-label", "我看完啦，完成这一课");
  completeBtn.addEventListener("click", (ev) => {
    ev.stopPropagation();
    if (completeBtn.disabled) return;
    completeBtn.disabled = true;
    completeBtn.textContent = "已完成 ✓";
    emitMediaDone(mgr.options, "image", meta.title || "");
  });
  zoomBox.append(zoomOutBtn, zoomInBtn, completeBtn);
  wrap.append(img, caption, zoomBox);
  mgr.root.replaceChildren(wrap);
  apply();
  emitMediaReady(mgr.options, "image", meta.title || cmd.caption || "绘本插画", "我看完啦 ✓");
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
  const completeBtn = el("button", "media-complete-btn", "看完啦 ✓");
  completeBtn.type = "button";
  completeBtn.dataset.testid = "stage-media-complete";
  completeBtn.setAttribute("aria-label", "我看完啦，完成这一课");
  const triggerVideoDone = () => {
    if (completeBtn.disabled) return;
    completeBtn.disabled = true;
    completeBtn.textContent = "已完成 ✓";
    emitMediaDone(mgr.options, "video", meta.title || "");
  };
  completeBtn.addEventListener("click", (ev) => {
    ev.stopPropagation();
    triggerVideoDone();
  });
  controls.append(playBtn, progressHit, timeEl, completeBtn);

  let failed = false;
  const showFallback = () => {
    if (failed || token !== mgr.token) return;
    failed = true;
    try { video.pause(); } catch (e) { /* ignore */ }
    const fb = el("div", "video-fallback");
    fb.dataset.testid = "video-fallback";
    fb.innerHTML = `<svg viewBox="0 0 120 120" aria-hidden="true"><rect x="14" y="26" width="92" height="64" rx="16" fill="#d8f3ff" stroke="#6bb6d8" stroke-width="5"/><path d="M48 45l26 18-26 18V45z" fill="#ff9b45"/><circle cx="42" cy="18" r="8" fill="#ffd166"/><circle cx="78" cy="18" r="8" fill="#ff8fa3"/></svg>`;
    const fbBtn = el("button", "media-complete-btn", "先打卡完成 ✓");
    fbBtn.type = "button";
    fbBtn.dataset.testid = "stage-media-complete";
    fbBtn.addEventListener("click", () => {
      if (fbBtn.disabled) return;
      fbBtn.disabled = true;
      fbBtn.textContent = "已完成 ✓";
      triggerVideoDone();
    });
    fb.append(el("h3", null, "小短片还在路上"), el("p", null, "先和波波玩一会儿，也可以直接打卡完成哦～"), fbBtn);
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
  emitMediaReady(mgr.options, "video", meta.title || "科普小短片", "看完啦 ✓");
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
