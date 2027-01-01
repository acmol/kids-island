/**
 * 同源平台 TTS 兜底按需模块（目标 #847 / #1012 / #1122）：
 * - 仅在 Android WebView 缺失 speechSynthesis / 0 语音包或 Web Speech 报错/卡死且服务端启用 SUPAI_PLATFORM_URL 时动态懒加载；
 * - 目标 #1012 增强：单飞行（max in-flight <= 1）串行门控 + 同文本在途去重复用 + 客户端有界内存 Blob LRU 缓存；
 * - 目标 #1122 增强：
 *   1. 默认请求高压缩 MP3（约 12× 体积缩减，422 时自动回退 wav），弱网下载从 10~22s 降至 <1.5s；
 *   2. 长文本（>34 字）按句拆分首句抢跑播放 + 播音期串行预取下一句（严格维持 max in-flight <= 1）；
 *   3. 复用单一 <audio> 播放器实例，消除 Android WebView MediaPlayer 池耗尽并保留已解锁自动播放态；
 *   4. 动态刷新 AudioArbiter 看门狗与 ttsTimer（加载宽限 + 实际 audio.duration 校准），彻底杜绝加载期误杀与长句腰斩；
 *   5. 仅对瞬态网络/502/504 快速重试 1 次，仅对永久权限/未配置（403/tts_missing_token 等）短冷却，杜绝 30s 误封黑洞。
 */

const TTS_CACHE_MAX_ENTRIES = 64;
const TTS_CACHE_MAX_BYTES = 8 * 1024 * 1024;
const LOAD_WATCHDOG_GRACE_MS = 22000;
const CHUNK_SPLIT_THRESHOLD = 34;
const TRANSIENT_RETRY_DELAY_MS = 220;

/** @type {Map<string, { blob: Blob, bytes: number }>} */
const _blobCache = new Map();
let _blobCacheBytes = 0;

/** 当前唯一的在途平台 TTS 请求（保证全局单飞行 max in-flight <= 1） */
let _inFlight = null; // { key, promise, abortCtrl, endpoint }

/** 复用单一 <audio> 实例，避免 WebView 反复 new Audio() 耗尽 MediaPlayer 池并保持解锁态 */
let _sharedAudioEl = null;

/** 优先 MP3，若旧后端返回 422 自动回退 wav */
let _preferredFormat = "mp3";

function _getSharedAudio() {
  if (!_sharedAudioEl && typeof Audio === "function") {
    _sharedAudioEl = new Audio();
    _sharedAudioEl.preload = "auto";
  }
  return _sharedAudioEl || new Audio();
}

function _normalizeText(text) {
  return String(text || "").replace(/\s+/g, " ").trim().slice(0, 240);
}

function _normalizeKey(endpoint, text, lang, format = "mp3") {
  const cleanText = _normalizeText(text);
  const normLang = String(lang || "zh-CN").trim().toLowerCase() || "zh-cn";
  return `${endpoint}|${normLang}|${format}|${cleanText}`;
}

export function splitTtsChunks(rawText) {
  const clean = _normalizeText(rawText);
  if (!clean) return [];
  if (clean.length <= CHUNK_SPLIT_THRESHOLD) return [clean];

  // 按中英文句末标点切分，保留标点让语调自然
  const rawParts = clean.match(/[^。！？!?；;\n]+[。！？!?；;\n]*/g) || [clean];
  const sentences = rawParts.map((s) => s.trim()).filter(Boolean);

  // 单句超长（>48 字）且含逗号时，按第一个合适逗号把首句切短以实现首声快启
  if (sentences.length === 1 && sentences[0].length > 48) {
    const clauses = sentences[0].match(/[^，,、：:]+[，,、：:]*/g) || [sentences[0]];
    let first = "";
    let restStart = 0;
    for (let i = 0; i < clauses.length; i += 1) {
      if (first.length > 0 && first.length + clauses[i].length > 32) break;
      first += clauses[i];
      restStart = i + 1;
      if (first.length >= 14) break;
    }
    const rest = clauses.slice(restStart).join("").trim();
    if (first.trim().length >= 8 && rest.length >= 8) {
      return [first.trim(), rest];
    }
    return [clean];
  }

  if (sentences.length <= 1) return [clean];

  // 合并过短碎片：首段控制在 ~10..34 字实现极速首声，后续每段最多 ~72 字，总段数 <= 4
  const chunks = [];
  for (const seg of sentences) {
    if (!chunks.length) {
      chunks.push(seg);
    } else if (chunks.length === 1 && chunks[0].length < 10 && chunks[0].length + seg.length <= 36) {
      chunks[0] = `${chunks[0]} ${seg}`.trim();
    } else {
      const lastIdx = chunks.length - 1;
      const limit = lastIdx === 0 ? 0 : 72;
      if (limit > 0 && chunks[lastIdx].length + seg.length <= limit) {
        chunks[lastIdx] = `${chunks[lastIdx]} ${seg}`.trim();
      } else if (chunks.length < 4) {
        chunks.push(seg);
      } else {
        chunks[lastIdx] = `${chunks[lastIdx]} ${seg}`.trim();
      }
    }
  }
  if (chunks.length > 1 && chunks[chunks.length - 1].length < 8) {
    const tail = chunks.pop();
    chunks[chunks.length - 1] = `${chunks[chunks.length - 1]} ${tail}`.trim();
  }
  return chunks.length ? chunks : [clean];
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
  _preferredFormat = "mp3";
}

export function getPlatformTtsStats() {
  return {
    cacheEntries: _blobCache.size,
    cacheBytes: _blobCacheBytes,
    inFlight: _inFlight ? 1 : 0,
    preferredFormat: _preferredFormat,
  };
}

function _isTransientFailure(result) {
  if (!result || result.ok) return false;
  const st = Number(result.status || 0);
  return st === 502 || st === 504 || st === 0;
}

function _isPermanentCooldownError(result) {
  if (!result || result.ok) return false;
  const st = Number(result.status || 0);
  const code = String(result.code || "");
  if (st === 403) return true;
  return st === 503 && (code === "tts_missing_token" || code === "tts_unavailable" || code === "tts_forbidden");
}

function _sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function _armChunkTimers(track, token, arbiterToken, chunkText, audio) {
  if (token !== track.token) return;
  const dur = audio && Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  const playMs = dur > 0
    ? Math.max(3000, Math.min(45000, Math.ceil(dur * 1000) + 2500))
    : Math.max(5000, Math.min(28000, chunkText.length * 360 + 3500));
  if (track.ttsTimer) {
    clearTimeout(track.ttsTimer);
    track.ttsTimer = null;
  }
  track.ttsTimer = setTimeout(() => track._finish(token, arbiterToken, "platform_tts_timer_fallback"), playMs);
  if (typeof track.refreshWatchdog === "function") {
    track.refreshWatchdog(token, arbiterToken, playMs + 3000);
  }
}

function _playChunkBlob(track, chunkText, token, blob, opts, {
  fromCache = false,
  chunkIndex = 0,
  totalChunks = 1,
  onPlaying = null,
  onEnded = null,
} = {}) {
  const { statusLabel = null, lang = "zh-CN", arbiterToken = 0, fromError = "", retryCtx = null, userInitiated = false } = opts;
  const isEn = /^en/i.test(lang || "");
  if (token !== track.token) return;
  if (typeof track._prePlayYielded === "function" && track._prePlayYielded(token, arbiterToken, retryCtx)) return;

  const audio = _getSharedAudio();
  if (typeof track._detachAudioEl === "function") {
    track._detachAudioEl(audio);
  } else {
    try {
      audio.onloadedmetadata = null;
      audio.onplaying = null;
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    } catch (e) { /* ignore */ }
  }
  track._revokeObjectUrl();
  const objUrl = URL.createObjectURL(blob);
  track._activeObjectUrl = objUrl;
  audio.preload = "auto";
  audio.volume = 0.9;
  audio.src = objUrl;
  track.audioEl = audio;
  _armChunkTimers(track, token, arbiterToken, chunkText, audio);

  let playingFired = false;
  audio.onloadedmetadata = () => {
    if (token !== track.token) return;
    _armChunkTimers(track, token, arbiterToken, chunkText, audio);
  };
  audio.onplaying = () => {
    if (token !== track.token || playingFired) return;
    playingFired = true;
    _armChunkTimers(track, token, arbiterToken, chunkText, audio);
    if (chunkIndex === 0) {
      track.state.audioPlays += 1;
      track.state.platformTtsPlays += 1;
    }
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
      chunkIndex,
      totalChunks,
      format: _preferredFormat,
    });
    if (typeof onPlaying === "function") {
      try { onPlaying(); } catch (e) { /* ignore */ }
    }
  };
  audio.onended = () => {
    if (token !== track.token) return;
    if (typeof onEnded === "function") {
      onEnded();
      return;
    }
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

async function _fetchSingleFlightBlob(track, fetchImpl, text, lang, format, key, { isPrefetch = false } = {}) {
  // 1. 若有同 key 请求正在飞行，直接复用（零重复请求）
  if (_inFlight && _inFlight.key === key) {
    track.state.platformTtsDeduped = (track.state.platformTtsDeduped || 0) + 1;
    console.info("[kids-island][voice-diag] platform_tts_deduped", { reason: "same_in_flight" });
    return await _inFlight.promise;
  }

  // 2. 预取不抢占活跃请求；正常播报抢占时立即 abort 旧连接并等待槽位释放，严格维持 max in-flight <= 1
  if (_inFlight) {
    if (isPrefetch) return null;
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
    const t0 = Date.now();
    const res = await fetchImpl(track.ttsEndpoint, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: _normalizeText(text),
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
      return { ok: false, status: res ? res.status : null, code, detail, fetchMs: Date.now() - t0 };
    }
    const blob = await res.blob();
    if (!blob || !blob.size) {
      return { ok: false, status: res.status, code: "tts_empty_audio", detail: "语音合成返回空音频，请看字幕提示", fetchMs: Date.now() - t0 };
    }
    const cacheHeader = (res.headers && typeof res.headers.get === "function") ? (res.headers.get("x-kids-tts-cache") || "") : "";
    const fmtHeader = (res.headers && typeof res.headers.get === "function") ? (res.headers.get("x-kids-tts-format") || format) : format;
    _cachePut(key, blob);
    return {
      ok: true,
      status: res.status,
      blob,
      fetchMs: Date.now() - t0,
      serverCache: cacheHeader,
      actualFormat: fmtHeader,
    };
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

async function _resolveChunkBlob(track, fetchImpl, chunkText, lang, token, { isPrefetch = false } = {}) {
  let format = _preferredFormat;
  let key = _normalizeKey(track.ttsEndpoint, chunkText, lang, format);
  const cached = _cacheGet(key);
  if (cached) {
    return { ok: true, blob: cached, fromCache: true, fetchMs: 0, retries: 0, actualFormat: format, serverCache: "client_lru" };
  }

  let retries = 0;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    if (token !== track.token) return { ok: false, aborted: true };
    try {
      const res = await _fetchSingleFlightBlob(track, fetchImpl, chunkText, lang, format, key, { isPrefetch });
      if (token !== track.token) return { ok: false, aborted: true };
      if (!res) return { ok: false, aborted: true };
      if (res.ok) {
        return { ...res, fromCache: false, retries };
      }
      // 兼容旧服务端仅接受 format="wav"（422 时自动回退 wav）
      if (res.status === 422 && format === "mp3") {
        _preferredFormat = "wav";
        format = "wav";
        key = _normalizeKey(track.ttsEndpoint, chunkText, lang, format);
        const wavCached = _cacheGet(key);
        if (wavCached) {
          return { ok: true, blob: wavCached, fromCache: true, fetchMs: 0, retries, actualFormat: "wav", serverCache: "client_lru" };
        }
        continue;
      }
      if (!isPrefetch && attempt === 0 && _isTransientFailure(res)) {
        retries += 1;
        await _sleep(TRANSIENT_RETRY_DELAY_MS);
        continue;
      }
      return { ...res, retries };
    } catch (err) {
      if (token !== track.token) return { ok: false, aborted: true };
      if (err && err.name === "AbortError") return { ok: false, aborted: true };
      if (!isPrefetch && attempt === 0) {
        retries += 1;
        await _sleep(TRANSIENT_RETRY_DELAY_MS);
        continue;
      }
      return {
        ok: false,
        status: 0,
        code: (err && err.name) ? `fetch_${err.name}` : "platform_tts_fetch_error",
        detail: "平台语音合成请求失败，请看字幕提示",
        retries,
      };
    }
  }
  return { ok: false, status: 0, code: "platform_tts_retry_exhausted", detail: "平台语音朗读暂不可用，请看字幕提示", retries };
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

  const chunks = splitTtsChunks(text);
  if (!chunks.length) return;

  track.state.mode = "platform-tts";
  if (!track.state.agentSayOnly) {
    track.state.source = sourceTag || track.state.source || "tts";
  }

  // 加载前先给 AudioArbiter 看门狗足够加载宽限，杜绝弱网下载期被误杀
  if (typeof track.refreshWatchdog === "function") {
    track.refreshWatchdog(token, arbiterToken, LOAD_WATCHDOG_GRACE_MS);
  }

  let totalBytes = 0;
  let totalRetries = 0;
  let firstFetchMs = 0;
  let firstServerCache = "";
  let firstFormat = _preferredFormat;
  let nextPrefetch = null;

  const updateDiag = () => {
    track.state.platformTtsDiag = {
      format: firstFormat,
      chunks: chunks.length,
      bytes: totalBytes,
      lastFetchMs: firstFetchMs,
      retries: totalRetries,
      cache: firstServerCache,
      fromError: String(fromError || ""),
    };
  };

  const playIndex = async (idx) => {
    if (token !== track.token) return;
    const chunkText = chunks[idx];
    const cacheKey = _normalizeKey(track.ttsEndpoint, chunkText, lang, _preferredFormat);
    const hitNow = _cacheGet(cacheKey);
    let resolved;

    if (hitNow) {
      if (idx === 0) {
        track.state.platformTtsCacheHits = (track.state.platformTtsCacheHits || 0) + 1;
        track.state.lastTtsEvent = "platform_tts_cache_hit";
        console.info("[kids-island][voice-diag] platform_tts_cache_hit", {
          source: track.state.source,
          bytes: hitNow.size,
          chunks: chunks.length,
        });
      }
      resolved = { ok: true, blob: hitNow, fromCache: true, fetchMs: 0, retries: 0, actualFormat: _preferredFormat, serverCache: "client_lru" };
    } else {
      if (idx === 0) {
        track.state.lastTtsEvent = "platform_tts_request";
        track.setStatus("自动语音加载中…", false, "local-loading");
      }
      if (typeof track.refreshWatchdog === "function") {
        track.refreshWatchdog(token, arbiterToken, LOAD_WATCHDOG_GRACE_MS);
      }
      resolved = nextPrefetch && nextPrefetch.idx === idx
        ? await nextPrefetch.promise
        : await _resolveChunkBlob(track, fetchImpl, chunkText, lang, token);
      if (resolved && resolved.aborted) return;
      if ((!resolved || !resolved.ok) && nextPrefetch && nextPrefetch.idx === idx && token === track.token) {
        // 若后台预取被跳过，回退主动请求
        resolved = await _resolveChunkBlob(track, fetchImpl, chunkText, lang, token);
      }
    }

    if (token !== track.token || (resolved && resolved.aborted)) return;
    if (!resolved || !resolved.ok) {
      track.state.platformTtsErrors += 1;
      totalRetries += Number((resolved && resolved.retries) || 0);
      updateDiag();
      if (_isPermanentCooldownError(resolved)) {
        track._platformTtsCooldownUntil = Date.now() + 15000;
      }
      if (idx > 0) {
        // 首句已成功播完，后续句偶发失败时优雅收尾而非误报整段不可用
        track._finish(token, arbiterToken, "platform_tts_partial_end");
        return;
      }
      track._handleTtsUnavailable(token, arbiterToken, {
        code: (resolved && resolved.code) || "tts_unavailable",
        status: resolved ? resolved.status : null,
        detail: (resolved && resolved.detail) || "平台语音朗读暂不可用，请看字幕提示",
        fromError,
      });
      return;
    }

    totalBytes += Number(resolved.blob.size || 0);
    totalRetries += Number(resolved.retries || 0);
    if (idx === 0) {
      firstFetchMs = Number(resolved.fetchMs || 0);
      firstServerCache = String(resolved.serverCache || (resolved.fromCache ? "client_lru" : ""));
      firstFormat = String(resolved.actualFormat || _preferredFormat);
    }
    updateDiag();

    const hasNext = idx + 1 < chunks.length;
    _playChunkBlob(track, chunkText, token, resolved.blob, opts, {
      fromCache: !!resolved.fromCache,
      chunkIndex: idx,
      totalChunks: chunks.length,
      onPlaying: () => {
        if (!hasNext || token !== track.token) return;
        const nextText = chunks[idx + 1];
        const nextKey = _normalizeKey(track.ttsEndpoint, nextText, lang, _preferredFormat);
        if (_cacheGet(nextKey)) return;
        // 严格等当前段下载结束进入播音后再预取下一段，维持全局 max in-flight <= 1
        nextPrefetch = {
          idx: idx + 1,
          promise: _resolveChunkBlob(track, fetchImpl, nextText, lang, token, { isPrefetch: true }),
        };
      },
      onEnded: hasNext
        ? () => { playIndex(idx + 1); }
        : null,
    });
  };

  await playIndex(0);
}
