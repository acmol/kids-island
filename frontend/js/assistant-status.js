/** 助手与语音大白话状态机 + 防吞错诊断（#863）。 */

const SENSITIVE_RE = /(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s]+|x-supai-token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+|cookie\s*[:=]\s*\S+|secret[_\w-]*\s*[:=]\s*\S+)/gi;

const JARGON_PATTERNS = [
  /智能语音协调中/g,
  /协调中/g,
  /音频仲裁|仲裁器|仲裁/g,
  /同路平台\s*SDK/gi,
  /Permissions-Policy(?:\s*[:/]\s*[^\s）)]*)?/gi,
  /WebSocket/gi,
  /AudioContext/gi,
  /getUserMedia/gi,
  /NotAllowedError|PermissionDeniedError|NotFoundError|DevicesNotFoundError|NotReadableError|TrackStartError|SecurityError/gi,
  /待平台\s*#?699[^）)）]*/g,
  /目标\s*#?699/g,
  /（?\s*HTTP\s*403\s*）?/gi,
  /（?\s*403\s*）?/g,
  /（?\s*502\s*）?/g,
  /（?\s*0帧\s*）?/g,
  /\bSDK\b/gi,
  /\bWS\b/gi,
];

export function sanitizeDiagText(raw, maxLen = 180) {
  return String(raw == null ? "" : raw)
    .replace(SENSITIVE_RE, "[已脱敏]")
    .replace(/[<>]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, maxLen);
}

export function stripJargonForUser(raw, fallback = "小助手暂时没连上，点我重试") {
  let text = sanitizeDiagText(raw, 180);
  if (!text) return fallback;
  for (const re of JARGON_PATTERNS) {
    text = text.replace(re, "");
  }
  text = text
    .replace(/[（(]\s*[）)]/g, "")
    .replace(/\s{2,}/g, " ")
    .replace(/^[，,、。：:\s]+|[，,、：:\s]+$/g, "")
    .trim();
  if (!text || !/[\u4e00-\u9fff]/.test(text)) return fallback;
  return text;
}

export function toFriendlyVoiceReason(rawDetail = "", errorCode = "") {
  const code = String(errorCode || "").toLowerCase();
  const low = `${code} ${String(rawDetail || "")}`.toLowerCase();

  if (code === "policy-blocked" || low.includes("permissions policy") || low.includes("policy-blocked")) {
    return {
      shortLabel: "麦克风权限受限",
      reason: "站点麦克风权限还没打开，请检查站点权限后点我重试",
      tip: "也可以直接点右下角打字或点选课先玩哦",
    };
  }
  if (code === "permission-403" || code === "platform_http_403" || low.includes("403") || low.includes("forbidden") || low.includes("not_approved")) {
    return {
      shortLabel: "语音权限未开",
      reason: "站点语音权限还没生效，请检查权限设置后点我重试",
      tip: "选课小游戏和文字快捷对话现在就可以直接玩",
    };
  }
  if (code === "denied" || low.includes("notallowed") || low.includes("permission denied") || low.includes("拒绝") || low.includes("未授权")) {
    return {
      shortLabel: "需要允许麦克风",
      reason: "需要允许麦克风权限才能说话，请在浏览器点允许后重试",
      tip: "暂时不开 AI 通话也可以点右下角打字和波波聊",
    };
  }
  if (code === "no-device" || low.includes("notfound") || low.includes("no device") || low.includes("未检测到麦克风")) {
    return {
      shortLabel: "未找到麦克风",
      reason: "没有检测到可用麦克风，请检查耳机或设备后再试",
      tip: "现在可以直接打字或点快捷按钮和波波互动",
    };
  }
  if (code === "audio-suspended" || code === "audio_suspended" || low.includes("suspended") || low.includes("声音被浏览器暂停") || low.includes("声音已暂停")) {
    return {
      shortLabel: "声音已暂停",
      reason: "声音被浏览器暂停了，点一下就能恢复说话和收音",
      tip: "点「点我重试」或顶部橘色按钮马上恢复",
    };
  }
  if (code === "uplink-zero" || code === "uplink_zero_frames" || low.includes("未收到麦克风声音") || low.includes("无收音") || low.includes("0帧")) {
    return {
      shortLabel: "没收到声音",
      reason: "连上了但还没收到你的声音，试试靠近一点或点我重连",
      tip: "确认手机没静音、麦克风没被其他软件占用",
    };
  }
  if (code === "ws-connect-slow" || code === "ws_connect_slow" || low.includes("连接较慢") || low.includes("慢")) {
    return {
      shortLabel: "正在叫醒小助手…",
      reason: "正在等小助手起床（预计 5–15 秒），可以先点选课玩游戏",
      tip: "网络稍慢时可以点「点我重试」重新叫醒",
    };
  }
  if (code === "offline" || code === "network_offline" || low.includes("offline") || low.includes("离线")) {
    return {
      shortLabel: "当前没联网",
      reason: "现在没有网络，连上网后会自动重新叫醒小助手",
      tip: "离线也能正常选课玩游戏和攒星星",
    };
  }
  if (code === "mic-error" || low.includes("notreadable") || low.includes("trackstart") || low.includes("麦克风启动失败")) {
    return {
      shortLabel: "麦克风没打开",
      reason: "麦克风暂时没启动成功，请检查设备权限后点我重试",
      tip: "也可以先点右下角打字和波波说话",
    };
  }
  if (code === "timeout" || code === "ws_error" || code === "ws_closed" || code === "connect-failed" || low.includes("websocket") || low.includes("502") || low.includes("连接失败") || low.includes("断开")) {
    return {
      shortLabel: "没连上，点我重试",
      reason: "刚刚没连上小助手，点一下「重新叫醒」就能再试",
      tip: "不影响游玩，随时可以点右上角「选课」或右下角打字",
    };
  }
  return {
    shortLabel: "没连上，点我重试",
    reason: stripJargonForUser(rawDetail, "小助手暂时没连上，点我重试"),
    tip: "随时可以点右下角打字或点「选课」直接玩",
  };
}

export class AssistantStatusStore {
  constructor({ onChange } = {}) {
    this.onChange = typeof onChange === "function" ? onChange : (() => {});
    this.state = {
      assistantState: "waking", // waking | ready | standby | disconnected | offline
      assistantLabel: "正在叫醒小助手…",
      assistantDetail: "正在等小助手起床（一般几秒就好），现在就能先点选课玩！",
      assistantTip: "点右上角「选课」马上可以玩游戏，不用干等哦",
      canRetry: false,
      taskNo: null,
      wakingSince: Date.now(),
      wakeAttempts: 0,
      lastWakeAt: null,
      micState: "standby", // listening | call_off | muted | denied | no_audio | audio_suspended | slow_connect | error | standby
      micLabel: "AI 通话准备中",
      micActive: false,
      micLevel: 0,
      micRms: 0,
      micBars: [0, 0, 0, 0, 0],
      lastHeardAt: null,
      userEcho: "",
      userEchoAt: null,
      userEchoSource: "",
      assistantEcho: "",
      assistantEchoAt: null,
      lastError: "",
      lastErrorCode: "",
      lastErrorStage: "",
      lastErrorAt: null,
      events: [],
    };
  }

  _emit() {
    try {
      this.onChange(this.getState());
    } catch (e) {
      console.warn("[kids-island][assistant-diag] status_listener_error", sanitizeDiagText(e && e.message));
    }
  }

  _pushEvent(kind, stage, message, rawCode = "") {
    const entry = {
      at: Date.now(),
      kind: String(kind || "info"),
      stage: String(stage || "system"),
      message: stripJargonForUser(message, "状态已更新"),
      code: sanitizeDiagText(rawCode, 40),
    };
    this.state.events.push(entry);
    if (this.state.events.length > 12) {
      this.state.events = this.state.events.slice(-12);
    }
    return entry;
  }

  markWaking(reason = "正在叫醒小助手…", { incrementAttempt = true } = {}) {
    if (incrementAttempt) this.state.wakeAttempts += 1;
    this.state.assistantState = "waking";
    this.state.assistantLabel = "正在叫醒小助手…";
    this.state.assistantDetail = stripJargonForUser(
      reason,
      "正在等小助手起床（预计 5–15 秒），现在就可以先点选课玩游戏"
    );
    this.state.assistantTip = "不需要等它醒来，右上角「选课」现在就能点";
    this.state.canRetry = true;
    if (!this.state.wakingSince) this.state.wakingSince = Date.now();
    this._pushEvent("info", "wake", this.state.assistantDetail, "waking");
    console.info("[kids-island][assistant-diag] assistant_waking", {
      attempts: this.state.wakeAttempts,
      reason: this.state.assistantDetail,
    });
    this._emit();
  }

  recordError(stage, errOrMsg, { errorCode = "", userMessage = "" } = {}) {
    const raw = typeof errOrMsg === "string"
      ? errOrMsg
      : ((errOrMsg && (errOrMsg.detail || errOrMsg.message || errOrMsg.error)) || String(errOrMsg || ""));
    const code = errorCode || (errOrMsg && (errOrMsg.errorCode || errOrMsg.code || errOrMsg.name)) || "";
    const friendly = toFriendlyVoiceReason(userMessage || raw, code);
    this.state.lastError = friendly.reason;
    this.state.lastErrorCode = sanitizeDiagText(code || "unknown", 48);
    this.state.lastErrorStage = sanitizeDiagText(stage || "unknown", 48);
    this.state.lastErrorAt = Date.now();
    this._pushEvent("error", stage, friendly.reason, this.state.lastErrorCode);
    console.warn("[kids-island][assistant-diag] error", {
      stage: this.state.lastErrorStage,
      code: this.state.lastErrorCode,
      reason: friendly.reason,
      raw: sanitizeDiagText(raw, 120),
    });
    this._emit();
    return friendly;
  }

  recordInfo(stage, message, code = "") {
    this._pushEvent("info", stage, message, code);
    console.info("[kids-island][assistant-diag] event", {
      stage: sanitizeDiagText(stage, 48),
      code: sanitizeDiagText(code, 48),
      message: stripJargonForUser(message, "状态更新"),
    });
    this._emit();
  }

  setUserEcho(text, source = "voice") {
    const clean = sanitizeDiagText(text, 120);
    if (!clean) return;
    this.state.userEcho = clean;
    this.state.userEchoAt = Date.now();
    this.state.userEchoSource = String(source || "voice");
    this._emit();
  }

  setAssistantEcho(text) {
    const clean = sanitizeDiagText(text, 160);
    if (!clean) return;
    this._echoFromAgentSay = true;
    this.state.assistantEcho = clean;
    this.state.assistantEchoAt = Date.now();
    this._emit();
  }

  setMicLevel({ level = 0, rms = 0, bars = null } = {}) {
    const lv = Math.max(0, Math.min(1, Number(level) || 0));
    const r = Math.max(0, Math.min(1, Number(rms) || 0));
    const nextBars = Array.isArray(bars) && bars.length === 5
      ? bars.map((v) => Math.max(0, Math.min(1, Number(v) || 0)))
      : [lv * 0.65, lv * 0.9, lv, lv * 0.85, lv * 0.6];
    this.state.micLevel = Number(lv.toFixed(3));
    this.state.micRms = Number(r.toFixed(4));
    this.state.micBars = nextBars.map((v) => Number(v.toFixed(2)));
    if (lv >= 0.05) {
      this.state.lastHeardAt = Date.now();
    }
    this._emit();
  }

  syncFromSources({ sdk = null, voiceCall = null, voice = null, subtitle = null, voiceRoute = null } = {}) {
    const offline = !!(
      (voice && voice.offline)
      || (typeof navigator !== "undefined" && navigator && navigator.onLine === false)
    );
    const sdkStatus = sdk ? String(sdk.status || "idle") : "idle";
    const sdkVoiceError = !!(sdk && (sdk.voiceState === "error" || sdk.voiceMicError));
    const vcStatus = voiceCall ? String(voiceCall.status || "standby") : "standby";
    const vcErrCode = voiceCall ? String(voiceCall.errorCode || "") : "";
    const vcReason = voiceCall ? String(voiceCall.reason || "") : "";

    if (sdk && sdk.taskNo != null) {
      this.state.taskNo = sdk.taskNo;
    }

    // 1. 助手连接/唤醒态判定
    const isExplicitVoiceOff = (
      vcStatus === "disabled"
      || !!(voice && voice.userDisabled)
      || !!(sdk && sdk.voiceExplicitOff)
    );
    if (offline) {
      this.state.assistantState = "offline";
      this.state.assistantLabel = "当前没联网";
      this.state.assistantDetail = "现在没有网络，小助手会在联网后自动醒来";
      this.state.assistantTip = "离线也能直接点「选课」玩小游戏";
      this.state.canRetry = true;
    } else if (isExplicitVoiceOff) {
      this.state.assistantState = "standby";
      this.state.assistantLabel = "自动语音播报";
      this.state.assistantDetail = "AI 语音通话已关闭，自动朗读与关卡本地收音仍正常工作";
      this.state.assistantTip = "想和波波实时语音聊天时，点顶部「通话已关」按钮即可开启";
      this.state.canRetry = false;
    } else if (
      sdkStatus === "loading"
      || (sdk && sdk.taskWaking)
      || vcStatus === "waking"
      || ((sdkStatus !== "error" && sdkStatus !== "not_approved") && (vcStatus === "connecting" || vcStatus === "slow_connect"))
    ) {
      const slow = vcStatus === "slow_connect" || !!(sdk && sdk.voiceSlowConnect);
      this.state.assistantState = "waking";
      this.state.assistantLabel = slow ? "叫醒有点慢…" : "正在叫醒小助手…";
      this.state.assistantDetail = slow
        ? "小助手起床有点慢（预计 5–15 秒），可以先点「选课」玩游戏或点我重试"
        : "站点正在启动中，波波正在醒来，唤醒完成后自动开启通话";
      this.state.assistantTip = "随时可以点右下角打字，或先点选课开始玩";
      this.state.canRetry = true;
    } else if (vcStatus === "awaiting_gesture" || (sdk && sdk.voiceAwaitingGesture)) {
      this.state.assistantState = "ready";
      this.state.assistantLabel = "轻触开启通话";
      this.state.assistantDetail = "波波已醒来，轻触页面任意处即可自动开启语音通话";
      this.state.assistantTip = "也可以点顶部「点开通话」按钮立即开启通话";
      this.state.canRetry = false;
      this.state.lastWakeAt = this.state.lastWakeAt || Date.now();
    } else if (
      sdkStatus === "not_approved"
      || sdkStatus === "error"
      || sdkVoiceError
      || vcStatus === "error"
      || vcStatus === "denied"
      || vcStatus === "standby_policy"
    ) {
      const errCode = (sdk && sdk.voiceErrorCode) || vcErrCode || (sdkStatus === "not_approved" ? "permission-403" : "connect-failed");
      const rawDetail = (sdk && (sdk.voiceDetail || sdk.voiceError || sdk.detail)) || vcReason || "";
      const friendly = toFriendlyVoiceReason(rawDetail, errCode);
      this.state.assistantState = "disconnected";
      this.state.assistantLabel = friendly.shortLabel;
      this.state.assistantDetail = friendly.reason;
      this.state.assistantTip = friendly.tip;
      this.state.canRetry = true;
      if (!this.state.lastErrorAt || this.state.lastError !== friendly.reason) {
        this.state.lastError = friendly.reason;
        this.state.lastErrorCode = sanitizeDiagText(errCode, 48);
      }
    } else if (vcStatus === "no_audio" || vcStatus === "audio_suspended") {
      const friendly = toFriendlyVoiceReason(vcReason, vcStatus === "no_audio" ? "uplink-zero" : "audio-suspended");
      this.state.assistantState = "disconnected";
      this.state.assistantLabel = friendly.shortLabel;
      this.state.assistantDetail = friendly.reason;
      this.state.assistantTip = friendly.tip;
      this.state.canRetry = true;
    } else if (sdkStatus === "connected" || vcStatus === "connected") {
      this.state.assistantState = "ready";
      this.state.assistantLabel = vcStatus === "connected" ? "小助手在线" : "小助手准备好了";
      this.state.assistantDetail = vcStatus === "connected"
        ? "波波已上线，直接开口说话或打字都能立刻回应"
        : "波波已就绪，点一下就能开口说话，也可以直接打字";
      this.state.assistantTip = "说啥都会实时显示在底部，不怕没反应";
      this.state.canRetry = false;
      this.state.lastWakeAt = this.state.lastWakeAt || Date.now();
    } else if (sdkStatus === "needs_consent") {
      this.state.assistantState = "standby";
      this.state.assistantLabel = "点我叫醒小助手";
      this.state.assistantDetail = "需要确认一下授权，点下面按钮就能叫醒小助手";
      this.state.assistantTip = "也可以先点「选课」直接玩";
      this.state.canRetry = true;
    } else {
      // unavailable / local / idle：本地模式同样清晰可读
      this.state.assistantState = "standby";
      this.state.assistantLabel = vcStatus === "mic_only" ? "小助手准备好了" : "小助手待命";
      this.state.assistantDetail = vcStatus === "mic_only"
        ? "麦克风已打开，可以直接说话或点右下角打字互动"
        : "点一下可叫醒小助手，或者直接打字 / 点选课开始玩";
      this.state.assistantTip = "点击右下角按钮随时打字或发快捷指令";
      this.state.canRetry = true;
    }

    // 2. 收音/通话态判定（AI 通话关闭不代表禁用设备麦克风，关卡本地收音优先反映真实状态）
    const localListening = !!(voiceRoute && voiceRoute.active && (voiceRoute.asrActive || voiceRoute.localLevelActive));
    if (localListening) {
      this.state.micState = "listening";
      this.state.micLabel = "关卡正在收音";
      this.state.micActive = true;
    } else if (vcStatus === "denied" || vcStatus === "standby_policy" || vcErrCode === "denied" || vcErrCode === "policy-blocked") {
      this.state.micState = "denied";
      this.state.micLabel = "需要允许麦克风";
      this.state.micActive = false;
    } else if (vcStatus === "no_audio") {
      this.state.micState = "no_audio";
      this.state.micLabel = "没收到声音";
      this.state.micActive = false;
    } else if (vcStatus === "audio_suspended") {
      this.state.micState = "audio_suspended";
      this.state.micLabel = "声音已暂停";
      this.state.micActive = false;
    } else if (vcStatus === "error") {
      this.state.micState = "error";
      this.state.micLabel = "AI 通话没连上";
      this.state.micActive = false;
    } else if (vcStatus === "disabled") {
      this.state.micState = "call_off";
      this.state.micLabel = "AI 通话已关（关卡可正常收音）";
      this.state.micActive = false;
      this.state.micLevel = 0;
      this.state.micBars = [0, 0, 0, 0, 0];
    } else if (vcStatus === "connected" || vcStatus === "mic_only" || (voiceCall && voiceCall.micActive)) {
      this.state.micState = "listening";
      this.state.micLabel = "正在听你说话";
      this.state.micActive = true;
    } else if (vcStatus === "waking" || (sdk && sdk.taskWaking)) {
      this.state.micState = "waking";
      this.state.micLabel = "站点启动中…";
      this.state.micActive = false;
    } else if (vcStatus === "awaiting_gesture" || (sdk && sdk.voiceAwaitingGesture)) {
      this.state.micState = "standby";
      this.state.micLabel = "轻触开启 AI 通话";
      this.state.micActive = false;
    } else if (vcStatus === "connecting" || vcStatus === "slow_connect") {
      this.state.micState = "slow_connect";
      this.state.micLabel = "正在连接 AI 通话…";
      this.state.micActive = false;
    } else {
      this.state.micState = "standby";
      this.state.micLabel = "点顶部按钮开启 AI 通话";
      this.state.micActive = false;
    }

    if (subtitle && subtitle.text && (!subtitle.agentSayOnly || subtitle.source === "agent_say")) {
      const subText = sanitizeDiagText(subtitle.text, 160);
      if (subText && subText !== "正在唤醒小岛…") {
        this._echoFromAgentSay = subtitle.source === "agent_say";
        this.state.assistantEcho = subText;
      }
    } else if (subtitle && subtitle.agentSayOnly && subtitle.source !== "agent_say" && !subtitle.text && !this._echoFromAgentSay) {
      this.state.assistantEcho = "";
    }

    this._emit();
    return this.getState();
  }

  getState() {
    return {
      ...this.state,
      micBars: this.state.micBars.slice(),
      events: this.state.events.slice(),
    };
  }
}
