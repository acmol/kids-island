/**
 * 同源平台 TTS 兜底按需模块（目标 #847）：
 * 仅在 Android WebView 缺失 speechSynthesis / 0 语音包或 Web Speech 报错且服务端启用 SUPAI_PLATFORM_URL 时动态懒加载，
 * 桌面端/iPad 首屏 0 字节开销。
 */
export async function playPlatformTtsAudio(track, text, token, opts = {}) {
  const { statusLabel = null, sourceTag = null, lang = "zh-CN", arbiterToken = 0, fromError = "" } = opts;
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

  const isEn = /^en/i.test(lang || "");
  track.state.mode = "platform-tts";
  track.state.source = sourceTag || track.state.source || "tts";
  track.state.lastTtsEvent = "platform_tts_request";
  track.setStatus("自动语音加载中…", false, "local-loading");

  track._abortPendingTts();
  let signal;
  if (typeof AbortController === "function") {
    track._ttsAbort = new AbortController();
    signal = track._ttsAbort.signal;
  }

  try {
    const res = await fetchImpl(track.ttsEndpoint, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: String(text || "").slice(0, 240),
        lang: lang || "zh-CN",
        format: "wav",
      }),
      signal,
    });
    if (token !== track.token) return;
    if (!res || !res.ok) {
      let code = `http_${(res && res.status) || 0}`;
      let detail = "平台语音朗读暂不可用，请看字幕提示";
      try {
        const errJson = await res.json();
        if (errJson && typeof errJson.code === "string" && errJson.code) code = errJson.code;
        if (errJson && typeof errJson.detail === "string" && errJson.detail) detail = errJson.detail;
      } catch (e) { /* ignore */ }
      track.state.platformTtsErrors += 1;
      if (res && (res.status === 503 || res.status === 403)) {
        track._platformTtsCooldownUntil = Date.now() + 30000;
      }
      track._handleTtsUnavailable(token, arbiterToken, {
        code,
        status: res ? res.status : null,
        detail,
        fromError,
      });
      return;
    }

    const blob = await res.blob();
    if (token !== track.token) return;
    if (!blob || !blob.size) {
      track.state.platformTtsErrors += 1;
      track._handleTtsUnavailable(token, arbiterToken, {
        code: "tts_empty_audio",
        status: res.status,
        detail: "语音合成返回空音频，请看字幕提示",
        fromError,
      });
      return;
    }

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
      track.state.lastTtsEvent = "platform_tts_playing";
      track.setStatus(statusLabel || (isEn ? "英语标准发音朗读" : "正在播报题目"), false, "local-speaking");
      track.setSpeaking(true);
      console.info("[kids-island][voice-diag] platform_tts_playing", {
        fromError: String(fromError || ""),
        source: track.state.source,
        bytes: blob.size,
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
        });
      });
    }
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
