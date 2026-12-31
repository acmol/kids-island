/**
 * 同源平台 TTS 兜底按需模块（目标 #847 / #1012）：
 * - 仅在 Android WebView 缺失 speechSynthesis / 0 语音包或 Web Speech 报错且服务端启用 SUPAI_PLATFORM_URL 时动态懒加载；
 * - 目标 #1012 增强：
 *   1. 单飞行（max in-flight <= 1）串行门控 + 同文本在途去重复用，避免 1 Mbps 弱网下多笔大音频并发挤爆出口；
 *   2. 客户端有界内存 Blob LRU 缓存（上限 16 条 / 4 MB），重复播报同文本 0 次网络下载直接秒播；
 *   3. 新播报抢占时立即 abort 旧连接并等待槽位释放，确保并发度严格 <= 1。
 */

const TTS_CACHE_MAX_ENTRIES = 16;
const TTS_CACHE_MAX_BYTES = 4 * 1024 * 1024;

/** @type {Map<string, { blob: Blob, bytes: number }>} */
const _blobCache = new Map();
let _blobCacheBytes = 0;

/** 当前唯一的在途平台 TTS 请求（保证全局单飞行 max in-flight <= 1） */
let _inFlight = null; // { key, promise, abortCtrl, endpoint }

function _normalizeKey(endpoint, text, lang, format = "wav") {
  const cleanText = String(text || "").replace(/\s+/g, " ").trim().slice(0, 240);
  const normLang = String(lang || "zh-CN").trim().toLowerCase() || "zh-cn";
  return `${endpoint}|${normLang}|${format}|${cleanText}`;
}

function _cacheGet(key) {
  const entry = _blobCache.get(key);
  if (!entry) return null;
  _blobCache.delete(key);
  _blobCache.set(key, entry);
  return entry.blob;
}

function _cachePut(key, blob) {
  if (!blob || !blob.size || blob.size > TTS_CACHE_MAX_BYTES) return;
  const prev = _blobCache.get(key);
  if (prev) {
    _blobCacheBytes -= prev.bytes;
    _blobCache.delete(key);
  }
  const bytes = Number(blob.size) || 0;
  _blobCache.set(key, { blob, bytes });
  _blobCacheBytes += bytes;
  while (_blobCache.size > TTS_CACHE_MAX_ENTRIES || _blobCacheBytes > TTS_CACHE_MAX_BYTES) {
    const oldest = _blobCache.keys().next().value;
    if (!oldest) break;
    const removed = _blobCache.get(oldest);
    _blobCache.delete(oldest);
    if (removed) _blobCacheBytes -= removed.bytes;
  }
}

export function clearPlatformTtsCache() {
  _blobCache.clear();
  _blobCacheBytes = 0;
}

export function getPlatformTtsStats() {
  return {
    cacheEntries: _blobCache.size,
    cacheBytes: _blobCacheBytes,
    inFlight: _inFlight ? 1 : 0,
  };
}

function _playBlob(track, text, token, blob, opts, { fromCache = false } = {}) {
  const { statusLabel = null, lang = "zh-CN", arbiterToken = 0, fromError = "", retryCtx = null, userInitiated = false } = opts;
  const isEn = /^en/i.test(lang || "");
  if (token !== track.token) return;

  track._revokeObjectUrl();
  const objUrl = URL.createObjectURL(blob);
  track._activeObjectUrl = objUrl;

  const audio = new Audio();
  audio.preload = "auto";
  audio.src = objUrl;
  audio.volume = 0.9;
  track.audioEl = audio;
  const estimate = Math.max(4000, Math.min(15000, text.length * 320 + 3000));
  track.ttsTimer = setTimeout(() => track._finish(token, arbiterToken, "platform_tts_timer_fallback"), estimate);

  audio.onplaying = () => {
    if (token !== track.token) return;
    track.state.audioPlays += 1;
    track.state.platformTtsPlays += 1;
    track.state.mode = "audio";
    track.state.ttsBackend = "platform_tts";
    track.state.ttsError = "";
    track.state.lastTtsEvent = fromCache ? "platform_tts_cache_playing" : "platform_tts_playing";
    track.setStatus(statusLabel || (isEn ? "英语标准发音朗读" : "正在播报题目"), false, "local-speaking");
    track.setSpeaking(true);
    console.info("[kids-island][voice-diag] platform_tts_playing", {
      fromError: String(fromError || ""),
      source: track.state.source,
      bytes: blob.size,
      fromCache,
    });
  };
  audio.onended = () => {
    if (token !== track.token) return;
    track.state.lastTtsEvent = "platform_tts_ended";
    track._finish(token, arbiterToken, "platform_tts_ended");
  };
  audio.onerror = () => {
    if (token !== track.token) return;
    track.state.platformTtsErrors += 1;
    track._handleTtsUnavailable(token, arbiterToken, {
      code: "platform_tts_audio_error",
      detail: "语音播放失败，请点击屏幕后重试",
      fromError,
    });
  };

  const p = audio.play();
  if (p && typeof p.catch === "function") {
    p.catch((err) => {
      if (token !== track.token) return;
      track.state.platformTtsErrors += 1;
      track._handleTtsUnavailable(token, arbiterToken, {
        code: (err && err.name) ? `play_${err.name}` : "platform_tts_play_rejected",
        detail: "浏览器暂停了自动播放，点一下屏幕或小喇叭即可恢复声音",
        fromError,
        retryCtx,
        userInitiated,
      });
    });
  }
}

async function _fetchSingleFlightBlob(track, fetchImpl, text, lang, format, key) {
  // 1. 若有同 key 请求正在飞行，直接复用（零重复请求）
  if (_inFlight && _inFlight.key === key) {
    track.state.platformTtsDeduped = (track.state.platformTtsDeduped || 0) + 1;
    console.info("[kids-island][voice-diag] platform_tts_deduped", { reason: "same_in_flight" });
    return await _inFlight.promise;
  }

  // 2. 若有其他文本正在飞行，抢占 abort 旧请求并等待其退出槽位，严格维持 max in-flight <= 1
  if (_inFlight) {
    const prev = _inFlight;
    track.state.platformTtsDeduped = (track.state.platformTtsDeduped || 0) + 1;
    try { prev.abortCtrl && prev.abortCtrl.abort(); } catch (e) { /* ignore */ }
    try { await prev.promise; } catch (e) { /* ignore */ }
  }

  const abortCtrl = typeof AbortController === "function" ? new AbortController() : null;
  track._ttsAbort = abortCtrl;

  const currentCount = (_inFlight ? 1 : 0) + 1;
  track.state.platformTtsInFlight = currentCount;
  track.state.platformTtsMaxInFlight = Math.max(track.state.platformTtsMaxInFlight || 0, currentCount);

  const reqPromise = (async () => {
    const res = await fetchImpl(track.ttsEndpoint, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: String(text || "").slice(0, 240),
        lang: lang || "zh-CN",
        format,
      }),
      signal: abortCtrl ? abortCtrl.signal : undefined,
    });
    if (!res || !res.ok) {
      let code = `http_${(res && res.status) || 0}`;
      let detail = "平台语音朗读暂不可用，请看字幕提示";
      try {
        const errJson = await res.json();
        if (errJson && typeof errJson.code === "string" && errJson.code) code = errJson.code;
        if (errJson && typeof errJson.detail === "string" && errJson.detail) detail = errJson.detail;
      } catch (e) { /* ignore */ }
      return { ok: false, status: res ? res.status : null, code, detail };
    }
    const blob = await res.blob();
    if (!blob || !blob.size) {
      return { ok: false, status: res.status, code: "tts_empty_audio", detail: "语音合成返回空音频，请看字幕提示" };
    }
    _cachePut(key, blob);
    return { ok: true, status: res.status, blob };
  })();

  const slot = { key, promise: reqPromise, abortCtrl, endpoint: track.ttsEndpoint };
  _inFlight = slot;
  try {
    return await reqPromise;
  } finally {
    if (_inFlight === slot) _inFlight = null;
    if (track._ttsAbort === abortCtrl) track._ttsAbort = null;
    track.state.platformTtsInFlight = _inFlight ? 1 : 0;
  }
}

export async function playPlatformTtsAudio(track, text, token, opts = {}) {
  const { sourceTag = null, lang = "zh-CN", arbiterToken = 0, fromError = "" } = opts;
  if (token !== track.token) return;
  const fetchImpl = track.fetchFn || (typeof window !== "undefined" && typeof window.fetch === "function" ? window.fetch.bind(window) : null);
  if (!track.ttsEndpoint || !fetchImpl) {
    track._handleTtsUnavailable(token, arbiterToken, {
      code: "tts_endpoint_unavailable",
      detail: "当前环境暂不支持语音朗读，请看字幕提示",
      fromError,
    });
    return;
  }

  const format = "wav";
  const cacheKey = _normalizeKey(track.ttsEndpoint, text, lang, format);
  track.state.mode = "platform-tts";
  if (!track.state.agentSayOnly) {
    track.state.source = sourceTag || track.state.source || "tts";
  }

  // 优先命中客户端有界内存 Blob LRU 缓存（0 次网络请求）
  const cachedBlob = _cacheGet(cacheKey);
  if (cachedBlob) {
    track.state.platformTtsCacheHits = (track.state.platformTtsCacheHits || 0) + 1;
    track.state.lastTtsEvent = "platform_tts_cache_hit";
    console.info("[kids-island][voice-diag] platform_tts_cache_hit", {
      source: track.state.source,
      bytes: cachedBlob.size,
    });
    _playBlob(track, text, token, cachedBlob, opts, { fromCache: true });
    return;
  }

  track.state.lastTtsEvent = "platform_tts_request";
  track.setStatus("自动语音加载中…", false, "local-loading");

  try {
    const result = await _fetchSingleFlightBlob(track, fetchImpl, text, lang, format, cacheKey);
    if (token !== track.token) return;
    if (!result || !result.ok) {
      track.state.platformTtsErrors += 1;
      if (result && (result.status === 503 || result.status === 403)) {
        track._platformTtsCooldownUntil = Date.now() + 30000;
      }
      track._handleTtsUnavailable(token, arbiterToken, {
        code: (result && result.code) || "tts_unavailable",
        status: result ? result.status : null,
        detail: (result && result.detail) || "平台语音朗读暂不可用，请看字幕提示",
        fromError,
      });
      return;
    }
    _playBlob(track, text, token, result.blob, opts, { fromCache: false });
  } catch (err) {
    if (token !== track.token) return;
    if (err && err.name === "AbortError") return;
    track.state.platformTtsErrors += 1;
    track._handleTtsUnavailable(token, arbiterToken, {
      code: (err && err.name) ? `fetch_${err.name}` : "platform_tts_fetch_error",
      detail: "平台语音合成请求失败，请看字幕提示",
      fromError,
    });
  }
}
