import { Api } from "./js/api.js";
import { Sfx, SubtitleTrack, stripSayPrefix } from "./js/audio.js";
import { StageManager, getStageCacheStats } from "./js/stage.js";
import { BoboView } from "./js/companion.js";
import { Rewards } from "./js/rewards.js";
import { kindIcon, outfitIcon, starSvg, clamp } from "./js/icons.js";
import { VoiceCallClient } from "./js/voice-call-client.js";
import { StateBridgeClient } from "./js/bridge.js";
import { VoiceCompanion } from "./js/voice.js";
import { SupaiSdkBridge, UplinkGate } from "./js/supai-sdk-bridge.js";

const DEFAULT_GAME_FINISH_STATE = Object.freeze({
  notifiedCount: 0,
  sdkDeliveredCount: 0,
  dedupedCount: 0,
  rejectedCount: 0,
  throttledCount: 0,
  progressCount: 0,
  lastRejectReason: null,
  lastFinish: null,
  currentProgress: null,
  history: [],
});

const DEFAULT_VOICE_ROUTE_STATE = Object.freeze({
  active: false,
  lessonId: null,
  template: null,
  roundType: "say",
  roundIndex: 0,
  target: "",
  uplinkPaused: false,
  uplinkPauseMethod: "none",
  pauseReasons: [],
  pauseTransitions: 0,
  resumeTransitions: 0,
  demoPlaying: false,
  assistantSpeaking: false,
  asrSupported: false,
  asrActive: false,
  asrError: null,
  localLevelActive: false,
  localMatchedCount: 0,
  forwardedToAiCount: 0,
  dedupedCount: 0,
  throttledCount: 0,
});

function isGameProtocolEvent(raw) {
  if (!raw || typeof raw !== "object") return false;
  const t = typeof raw.type === "string" ? raw.type : "";
  return t === "kids-island:game_finished" || t === "kids-island:game_progress" || raw.protocol === "kids-island-game";
}

function getClientId() {
  const key = "kids-island:client-id";
  try {
    const existing = window.sessionStorage.getItem(key);
    if (existing) return existing;
    const cid = `tab-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
    window.sessionStorage.setItem(key, cid);
    return cid;
  } catch (e) {
    return `tab-${Date.now().toString(36)}`;
  }
}

const $ = (id) => document.getElementById(id);

const dom = {
  app: $("app"),
  mainStage: $("main-stage"),
  stageView: $("stage-view"),
  stageTaintBadge: $("stage-taint-badge"),
  stageTaintText: $("stage-taint-text"),
  btnDemoRetry: $("btn-demo-retry"),
  childName: $("child-name"),
  starCount: $("star-count"),
  btnDress: $("btn-dress"),
  btnCall: $("btn-call"),
  callLabel: $("call-label"),
  btnLessons: $("btn-lessons"),
  btnParent: $("btn-parent"),
  subtitleRail: $("subtitle-rail"),
  subtitleText: $("subtitle-text"),
  subtitleMood: $("subtitle-mood"),
  audioStatus: $("audio-status"),
  btnBoboTalk: $("btn-bobo-talk"),
  talkModeDesc: $("talk-mode-desc"),
  talkVcallStatus: $("talk-vcall-status"),
  btnVcallToggle: $("btn-vcall-toggle"),
  talkQuick: $("talk-quick"),
  talkInput: $("talk-input"),
  btnTalkSend: $("btn-talk-send"),
  lessonControls: $("lesson-controls"),
  lessonList: $("lesson-list"),
  lessonPackSub: $("lesson-pack-sub"),
  dressPreview: $("dress-preview"),
  dressStarCount: $("dress-star-count"),
  dressCurrent: $("dress-current"),
  outfitList: $("outfit-list"),
  parentQuestion: $("parent-question"),
  parentAnswer: $("parent-answer"),
  parentError: $("parent-error"),
  parentKeypad: $("parent-keypad"),
  parentBody: $("parent-body"),
  parentSub: $("parent-sub"),
  parentRefresh: $("parent-refresh"),
  restLayer: $("rest-layer"),
  restBobo: $("rest-bobo"),
  restCountdown: $("rest-countdown"),
  restContinue: $("rest-continue"),
  rewardPop: $("reward-pop"),
  rewardPopupStars: $("reward-pop-stars"),
  rewardPopTitle: $("reward-pop-title"),
  rewardPopSub: $("reward-pop-sub"),
  confettiCanvas: $("confetti-canvas"),
  toast: $("toast"),
  bootOverlay: $("boot-overlay"),
  bootMessage: $("boot-message"),
  bootRetry: $("boot-retry"),
};

const LAYERS = ["lessons-layer", "dress-layer", "parent-lock-layer", "parent-layer", "talk-layer"];
const KIND_LABEL = { template: "互动小游戏", html: "互动微课", image: "绘本图片", video: "小视频", companion: "波波陪伴" };
const OUTFIT_FALLBACK_NAMES = {
  dino_hat: "恐龙帽",
  space_helmet: "太空盔",
  magic_hat: "魔法帽",
  doctor_glasses: "博士镜",
  crown: "小皇冠",
};

function h(tag, props, ...kids) {
  const node = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k === "html") node.innerHTML = v; // 仅用于静态 SVG 图标
      else if (k === "dataset") Object.assign(node.dataset, v);
      else if (k === "disabled" || k === "hidden") node[k] = !!v;
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
      else node.setAttribute(k, v === true ? "" : String(v));
    }
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    node.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

const state = {
  api: new Api(),
  sfx: new Sfx(),
  profile: null,
  profiles: [],
  packs: [],
  packsFetchedAt: 0,
  pack: null,
  catalog: null,
  catalogCache: new Map(),
  catalogFetchCount: 0,
  catalogCacheHits: 0,
  catalogLoading: null,
  selectedDomain: "all",
  selectedWeek: "all",
  drawerMode: "packs", // packs | hanzi_grades
  hanziIndex: null,
  hanziIndexFetchCount: 0,
  hanziGradeCache: new Map(),
  hanziGradeFetchCount: 0,
  hanziGradeCacheHits: 0,
  selectedHanziGrade: "kindergarten",
  selectedHanziStage: "",
  hanziLoading: false,
  switchingPack: false,
  progress: {},
  progressLoaded: false,
  loadedModules: new Set(),
  gameFinishMod: null,
  gameFinishPromise: null,
  voiceRouterPromise: null,
  speakQuestEpoch: 0,
  pendingSpeakQuestState: null,
  uplinkGate: null,
  outfits: [],
  unlocked: new Set(),
  selectedOutfit: null,
  domains: new Map(),
  lessonsById: new Map(),
  currentLesson: null,
  pendingLessonMeta: null,
  processedIds: new Set(),
  lastEventId: 0,
  sse: null,
  sseConnected: false,
  pollBackoffMs: 3000,
  pollCount: 0,
  parentToken: null,
  parentTokenExp: 0,
  parentChallenge: null,
  parentReport: null,
  parentMemoryTab: "overview",
  gameSession: {
    sessionId: null,
    sourceType: "builtin",
    playMode: "normal",
    taintedByAi: false,
    taintReason: "",
    jsInjected: false,
    startedAt: 0,
  },
  starQuota: null,
  ready: false,
  booting: false,
  openLayer: null,
  lastSubmittedToken: null,
  resultInFlight: false,
  dressBobo: null,
  restBobo: null,
  restOpen: false,
  restShown: false,
  restTimer: null,
  restRemaining: 0,
  playAccum: 0,
  playTimer: null,
  pollTimer: null,
  playtime: { used_seconds: 0, limit_seconds: 1200, remaining_seconds: 1200, reached: false },
  toastTimer: null,
  stage: null,
  subtitle: null,
  rewards: null,
  voiceCall: null,
  clientId: getClientId(),
  templateState: null,
  htmlSummary: null,
  stateReportTimer: null,
  stateReportCount: 0,
  stateReportDeduped: 0,
  lastStateReportSig: "",
  lastStateReportAt: 0,
  bridge: null,
  voice: null,
  voiceRouter: null,
  gameFinish: null,
  syncDebounce: null,
  demoEchoGuardUntil: 0,
  demoUnduckTimer: null,
  demoDuckingMic: false,
  micBargeStreak: 0,
  blindMode: { active: false, forbidden: [], safeText: "" },
  actionGuards: new Map(),
  parentTrendMode: "weekly",
  parentSelectedHanzi: null,
  parentSundayWeek: null,
};

function guardAction(key, cooldownMs = 260) {
  const now = Date.now();
  const prev = state.actionGuards.get(key) || 0;
  if (now - prev < cooldownMs) return false;
  state.actionGuards.set(key, now);
  return true;
}

/* ---------- 基础工具 ---------- */
function storageGet(key) {
  try { return window.localStorage.getItem(key); } catch (e) { return null; }
}
function storageSet(key, value) {
  try { window.localStorage.setItem(key, value); } catch (e) { /* ignore */ }
}

function toast(message, ms = 1700) {
  const clean = stripSayPrefix(String(message || ""));
  if (!clean) return;
  dom.toast.textContent = clean;
  dom.toast.hidden = false;
  if (state.toastTimer) clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    dom.toast.hidden = true;
    state.toastTimer = null;
  }, ms);
}

function showBoot(show, message, retry = false) {
  dom.bootOverlay.hidden = !show;
  if (message) dom.bootMessage.textContent = message;
  dom.bootRetry.hidden = !retry;
}

function kindLabel(kind) { return KIND_LABEL[kind] || kind; }
function domainName(id) {
  const d = state.domains.get(id);
  return d || id || "综合";
}
function outfitName(id) {
  if (!id) return "没有配饰";
  const found = state.outfits.find((o) => o.id === id);
  return found ? (found.name || OUTFIT_FALLBACK_NAMES[id] || id) : (OUTFIT_FALLBACK_NAMES[id] || id);
}

/* ---------- 账号 / 课程初始化 ---------- */
function buildCatalogMaps() {
  if (!state.catalog) return;
  for (const d of state.catalog.domains || []) state.domains.set(d.id, d.name || d.id);
  for (const w of state.catalog.weeks || []) {
    for (const l of w.lessons || []) {
      const lesson = { ...l, week: w.week, week_title: w.title || "", pack_id: state.catalog.pack_id };
      state.lessonsById.set(l.id, lesson);
    }
  }
}

async function ensureCatalogLoaded(packId = null, { force = false } = {}) {
  const targetId = packId || (state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : null));
  if (!targetId) return null;
  if (!force && state.catalogCache.has(targetId)) {
    const cached = state.catalogCache.get(targetId);
    state.catalogCacheHits += 1;
    state.catalog = cached;
    state.pack = state.packs.find((p) => p.pack_id === targetId) || { pack_id: cached.pack_id, title: cached.title };
    mergeOutfits(cached.outfits || []);
    buildCatalogMaps();
    refreshUnlocked();
    return cached;
  }
  if (!force && state.catalogLoading && state.catalogLoading.packId === targetId) {
    return state.catalogLoading.promise;
  }
  const promise = state.api.get(`/api/courses/${encodeURIComponent(targetId)}/catalog`, {}, { cache: "default" })
    .then((cat) => {
      state.catalogFetchCount += 1;
      state.catalogCache.set(targetId, cat);
      state.catalog = cat;
      state.pack = state.packs.find((p) => p.pack_id === targetId) || { pack_id: cat.pack_id, title: cat.title };
      mergeOutfits(cat.outfits || []);
      buildCatalogMaps();
      refreshUnlocked();
      return cat;
    })
    .finally(() => {
      if (state.catalogLoading && state.catalogLoading.packId === targetId) {
        state.catalogLoading = null;
      }
    });
  state.catalogLoading = { packId: targetId, promise };
  return promise;
}

function mergeOutfits(list) {
  const map = new Map();
  for (const o of state.outfits || []) map.set(o.id, o);
  for (const o of list || []) {
    if (o && o.id) map.set(o.id, o);
  }
  state.outfits = Array.from(map.values()).sort((a, b) => Number(a.stars_required) - Number(b.stars_required));
}

function visiblePacks() {
  const all = state.packs || [];
  const curId = state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : null);
  const nonSample = all.filter((p) => p.pack_id !== "sample" || p.pack_id === curId);
  return nonSample.length ? nonSample : all;
}

async function switchPack(packId, { silent = false } = {}) {
  if (!packId || state.switchingPack) return;
  state.switchingPack = true;
  try {
    await ensureCatalogLoaded(packId);
    state.selectedDomain = "all";
    state.selectedWeek = "all";
    if (!silent) {
      state.sfx.play("tap");
      renderLessonDrawer();
      if (dom.lessonList) dom.lessonList.scrollTop = 0;
    }
  } catch (e) {
    console.warn("[kids-island] switch pack failed", packId, e && e.message);
    if (!silent) toast("这个课程包暂时打不开，稍后再试吧", 1800);
  } finally {
    state.switchingPack = false;
  }
}

function refreshUnlocked() {
  if (!state.profile) return;
  const stars = Number(state.profile.stars || 0);
  const set = new Set(state.profile.unlocked_outfits || []);
  for (const o of state.outfits) {
    if (Number(o.stars_required) <= stars) set.add(o.id);
  }
  state.unlocked = set;
  if (state.selectedOutfit && !state.unlocked.has(state.selectedOutfit)) {
    state.selectedOutfit = null;
  }
}

function loadStoredOutfit() {
  const key = `kids-island:outfit:${state.profile.id}`;
  const serverEq = state.profile && typeof state.profile.equipped_outfit === "string" ? state.profile.equipped_outfit.trim() : "";
  const stored = storageGet(key);
  if (serverEq && state.unlocked.has(serverEq)) {
    state.selectedOutfit = serverEq;
    storageSet(key, serverEq);
    return;
  }
  const known = state.outfits.some((o) => o.id === stored);
  if (stored && known && state.unlocked.has(stored)) {
    state.selectedOutfit = stored;
  } else if (state.unlocked.has("dino_hat")) {
    state.selectedOutfit = "dino_hat";
  } else if (stored && state.unlocked.has(stored)) {
    state.selectedOutfit = stored;
  } else {
    state.selectedOutfit = null;
  }
}

function persistOutfit() {
  if (!state.profile) return;
  const val = state.selectedOutfit || "";
  storageSet(`kids-island:outfit:${state.profile.id}`, val);
  state.profile.equipped_outfit = val;
  state.api.patch(`/api/profiles/${state.profile.id}`, { equipped_outfit: val }).catch(() => {});
}

function applyOutfit() {
  if (state.stage) state.stage.setOutfit(state.selectedOutfit);
  if (state.dressBobo) state.dressBobo.setOutfit(state.selectedOutfit);
}

function updateHeader() {
  if (!state.profile) return;
  dom.childName.textContent = state.profile.nickname || "小探险家";
  state.rewards.setStars(state.profile.stars || 0);
}

async function loadProgress() {
  if (!state.profile) return;
  try {
    state.progress = (await state.api.get(`/api/profiles/${state.profile.id}/progress`)) || {};
    state.progressLoaded = true;
  } catch (e) {
    console.warn("[kids-island] load progress failed", e && e.message);
  }
}

async function refreshProfile() {
  if (!state.profile) return;
  try {
    const fresh = await state.api.get(`/api/profiles/${state.profile.id}`);
    state.profile = { ...state.profile, ...fresh };
    refreshUnlocked();
    if (typeof fresh.equipped_outfit === "string") {
      const eq = fresh.equipped_outfit.trim();
      if (eq && state.unlocked.has(eq)) state.selectedOutfit = eq;
      else if (eq === "" && state.selectedOutfit !== null && storageGet(`kids-island:outfit:${state.profile.id}`) === "") {
        state.selectedOutfit = null;
      }
    }
    updateHeader();
    if (state.selectedOutfit === null && state.unlocked.has("dino_hat") && !(fresh.equipped_outfit === "")) {
      state.selectedOutfit = "dino_hat";
    }
    applyOutfit();
  } catch (e) {
    console.warn("[kids-island] refresh profile failed", e && e.message);
  }
}

/* ---------- 舞台 / 字幕 / SSE ---------- */
function renderCallButton(vs) {
  if (!dom.btnCall || !vs) return;
  const isError = vs.status === "denied" || vs.status === "error" || vs.status === "standby_policy";
  const isWarn = vs.status === "no_audio" || vs.status === "audio_suspended" || vs.status === "slow_connect";
  const on = !!vs.enabled && !isError && !isWarn;
  dom.btnCall.classList.toggle("on", on);
  dom.btnCall.classList.toggle("off", !on && !isError && !isWarn);
  dom.btnCall.classList.toggle("error", isError);
  dom.btnCall.classList.toggle("warn", isWarn);
  dom.btnCall.classList.toggle("denied", vs.status === "denied" || vs.status === "standby_policy");
  dom.btnCall.classList.toggle("live", vs.status === "connected" || vs.status === "mic_only");
  dom.btnCall.setAttribute("aria-pressed", on ? "true" : "false");
  dom.btnCall.dataset.callStatus = vs.status || "standby";
  if (dom.callLabel) {
    if (vs.status === "denied" || vs.status === "standby_policy") dom.callLabel.textContent = "麦离线";
    else if (vs.status === "error") dom.callLabel.textContent = "已离线";
    else if (vs.status === "no_audio") dom.callLabel.textContent = "无收音";
    else if (vs.status === "audio_suspended") dom.callLabel.textContent = "点此恢复";
    else if (vs.status === "slow_connect") dom.callLabel.textContent = "连接慢";
    else if (vs.status === "connecting") dom.callLabel.textContent = "准备中";
    else if (!on) dom.callLabel.textContent = "已关麦";
    else if (vs.status === "connected") dom.callLabel.textContent = "通话中";
    else if (vs.status === "mic_only") dom.callLabel.textContent = "麦已开";
    else dom.callLabel.textContent = "通话开";
  }
  dom.btnCall.title = vs.reason || (on ? "语音通话已开启（点一下可关闭）" : "语音通话已关闭（点一下开启）");
}

function buildFrontendStatePayload() {
  const st = state.stage ? state.stage.getState() : {};
  const sub = state.subtitle ? state.subtitle.getState() : {};
  const vc = state.voiceCall ? state.voiceCall.getState() : { enabled: true, active: false, status: "standby" };
  return {
    client_id: state.clientId,
    visibility: document.visibilityState || "visible",
    call_active: !!vc.active,
    call_enabled: !!vc.enabled,
    viewport: { width: window.innerWidth, height: window.innerHeight },
    stage: {
      kind: st.kind || "companion",
      template: st.template || null,
      scene: st.scene || null,
      token: st.token || 0,
      hasIframe: !!st.hasIframe,
    },
    lesson: state.currentLesson ? {
      id: state.currentLesson.id,
      title: state.currentLesson.title || "",
      kind: state.currentLesson.kind || "",
      domain: state.currentLesson.domain || "",
      template: state.currentLesson.template || null,
      meta: state.currentLesson.meta ? {
        category: state.currentLesson.meta.category || "",
        difficulty: state.currentLesson.meta.difficulty || "L1",
        knowledge_points: Array.isArray(state.currentLesson.meta.knowledge_points)
          ? state.currentLesson.meta.knowledge_points.slice(0, 6)
          : [],
      } : null,
    } : null,
    template_state: state.templateState,
    html_summary: state.htmlSummary,
    subtitle: { text: stripSayPrefix(sub.text || ""), mood: sub.mood || "happy", speaking: !!sub.speaking },
    localSpeech: state.subtitle ? state.subtitle.getLocalSpeech() : { speaking: false, currentText: "", lastSpokenText: "", endedAt: null, source: "none" },
    open_layer: state.openLayer,
  };
}

function scheduleStateReport(immediate = false, { force = false } = {}) {
  if (!state.profile || !state.ready) return;
  const send = () => {
    state.stateReportTimer = null;
    if (!state.profile) return;
    const payload = buildFrontendStatePayload();
    const sig = JSON.stringify(payload);
    const now = Date.now();
    // 去重状态同步（#712 N-08）：相同状态 30s 内不重复 POST /frontend/state
    if (!force && sig === state.lastStateReportSig && (now - state.lastStateReportAt) < 30000) {
      state.stateReportDeduped += 1;
      return;
    }
    state.lastStateReportSig = sig;
    state.lastStateReportAt = now;
    state.stateReportCount += 1;
    state.api.post(`/api/profiles/${state.profile.id}/frontend/state`, payload).catch(() => {});
  };
  if (state.stateReportTimer) {
    clearTimeout(state.stateReportTimer);
    state.stateReportTimer = null;
  }
  if (immediate) send();
  else state.stateReportTimer = setTimeout(send, 220);
}

function scheduleSilentSync(reason = "stage_changed") {
  if (!state.bridge || !state.ready) return;
  if (state.syncDebounce) clearTimeout(state.syncDebounce);
  state.syncDebounce = setTimeout(() => {
    state.syncDebounce = null;
    if (state.bridge && state.ready) state.bridge.syncNow(reason);
  }, 180);
}

function updateVoiceUi(vstate) {
  if (!vstate) return;
  if (dom.btnBoboTalk) {
    dom.btnBoboTalk.dataset.voiceMode = vstate.mode || "probing";
  }
  if (dom.talkVcallStatus) {
    const labelMap = {
      tonglu_vcall: "同路常开语音通话：已连接（随时可说）",
      voice_degraded: vstate.fallbackReason === "audio_suspended"
        ? "音频引擎已暂停，请点击顶部「点此恢复」恢复声音与收音"
        : (vstate.fallbackReason === "ws_connect_slow"
          ? "同路语音连接较慢（网络延迟高），请稍候或点击重连"
          : "语音已连上但未收到麦克风声音（0帧），请点击顶部「无收音」重连"),
      voice_error: vstate.fallbackReason === "platform_http_403"
        ? "同路语音权限未生效（403），请检查站点权限配置与审批"
        : "同路语音暂未连上（请检查麦克风权限或稍后重试）",
      local_fallback: "本地语音伴随模式（人工点播与快捷对话均可用）",
      user_off: "常开通话已手动关闭（点右侧可随时重开）",
      offline: "离线人工游玩模式（课程与记分正常可用）",
      probing: "正在检测同路语音通话…",
    };
    dom.talkVcallStatus.textContent = labelMap[vstate.mode] || "本地语音伴随模式";
  }
  if (dom.btnVcallToggle) {
    if (vstate.platformSupported) {
      dom.btnVcallToggle.hidden = false;
      dom.btnVcallToggle.textContent = vstate.userDisabled ? "开启常开通话" : "关闭常开通话";
    } else if (vstate.mode === "user_off") {
      dom.btnVcallToggle.hidden = false;
      dom.btnVcallToggle.textContent = "开启常开通话";
    } else {
      dom.btnVcallToggle.hidden = true;
    }
  }
  if (vstate.offline && state.subtitle) {
    state.subtitle.setStatus("离线人工游玩模式", true);
  }
  if (state.bridge && state.ready) {
    scheduleSilentSync("voice_state");
  }
}

async function sendChildSpeak(transcript, { source = "ui", silentFallback = false } = {}) {
  const text = String(transcript || "").trim().slice(0, 500);
  if (!text || !state.profile) return null;
  if (state.bridge) state.bridge.pushAction("child_speak", { source, text: text.slice(0, 40) });
  const payload = {
    event: "child.speak",
    transcript: text,
    client_id: state.bridge ? state.bridge.getClientId() : null,
    snapshot: state.bridge ? state.bridge.buildSnapshot() : null,
    recent_actions: state.bridge ? state.bridge.recentActions.slice(-3) : null,
  };
  try {
    const resp = await state.api.post(`/api/profiles/${state.profile.id}/events`, payload);
    if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) {
      pollStageEvents();
    }
    return resp;
  } catch (e) {
    if (!silentFallback) {
      toast("当前离线或网络开小差，点「选课」一样能完整玩哦～", 2200);
    }
    return null;
  }
}

function formatApiActionError(e, fallback = "request_failed") {
  const status = e && e.status ? Number(e.status) : 0;
  const rawDetail = e && e.detail && typeof e.detail === "object" && e.detail.detail !== undefined
    ? e.detail.detail
    : (e && e.detail ? e.detail : null);
  const message = (rawDetail && typeof rawDetail === "object" && rawDetail.message)
    ? String(rawDetail.message)
    : ((e && e.message) ? String(e.message) : fallback);
  return {
    ok: false,
    status,
    error: (rawDetail && typeof rawDetail === "object" && rawDetail.error) ? String(rawDetail.error) : message,
    message,
    detail: rawDetail,
  };
}

function normalizeDynamicLessonId(raw) {
  const cleaned = String(raw || "").trim().replace(/[^A-Za-z0-9_-]/g, "-").replace(/^-+/, "").slice(0, 64);
  if (cleaned.length >= 2 && /^[A-Za-z0-9]/.test(cleaned)) return cleaned;
  return `dyn-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function normalizeDomain(raw) {
  const d = String(raw || "").trim().toLowerCase();
  if (!d || d === "logic") return "math";
  if (state.domains && state.domains.size > 0 && !state.domains.has(d)) {
    if (d === "language" || d === "reading" || d === "hanzi" || d === "chinese") return "literacy";
    if (d === "code" || d === "ai" || d === "programming") return "coding";
    if (d === "nature" || d === "habit") return "science";
  }
  return d;
}

function syncLessonMetaFromResponse(resp) {
  if (!resp || typeof resp !== "object") return null;
  const les = resp.lesson && typeof resp.lesson === "object" ? resp.lesson : null;
  const cmd = resp.command && typeof resp.command === "object" ? resp.command : (resp.stage && typeof resp.stage === "object" ? resp.stage : null);
  let meta = null;
  if (les && les.id) {
    meta = {
      id: les.id,
      title: les.title || les.id,
      kind: les.kind || (cmd && cmd.kind) || "template",
      domain: les.domain || "",
      template: les.template || (cmd && cmd.template) || null,
      pack_id: les.pack_id || (state.catalog ? state.catalog.pack_id : null),
    };
    state.lessonsById.set(meta.id, { ...(state.lessonsById.get(meta.id) || {}), ...meta });
  }
  const evId = Array.isArray(resp.event_ids) && resp.event_ids.length ? resp.event_ids[0] : null;
  if (cmd && cmd.op === "stage.show") {
    applyCommand(cmd, evId, meta);
  }
  return meta;
}

const SUPPORTED_LOCAL_STAGE_OPS = new Set([
  "stage.show",
  "subtitle.speak",
  "stage.act",
  "stage.eval",
  "stage.capture",
  "stars.sync",
  "stage.demo_mode",
]);

function renderStageTaintBadge({ showRetry = false, customText = "" } = {}) {
  if (!dom.stageTaintBadge || !dom.stageTaintText) return;
  const gs = state.gameSession;
  const shouldShow = !!(gs && (gs.playMode === "demo" || gs.jsInjected));
  dom.stageTaintBadge.hidden = !shouldShow;
  dom.stageTaintBadge.classList.toggle("js-injected", !!(gs && gs.jsInjected && gs.playMode !== "demo"));
  if (shouldShow) {
    dom.stageTaintText.textContent = customText || (
      gs.playMode === "demo"
        ? "波波示范中 · 本局不计星"
        : "波波协助/注入中 · 本局默认不计星"
    );
  }
  if (dom.btnDemoRetry) {
    dom.btnDemoRetry.hidden = !(shouldShow && showRetry);
  }
}

function setGameSessionState(next = {}) {
  state.gameSession = {
    sessionId: next.sessionId !== undefined ? next.sessionId : null,
    sourceType: next.sourceType || "builtin",
    playMode: next.playMode || "normal",
    taintedByAi: !!next.taintedByAi,
    taintReason: next.taintReason || "",
    jsInjected: !!next.jsInjected,
    startedAt: next.startedAt || Date.now(),
  };
  renderStageTaintBadge({ showRetry: false });
}

async function restartCleanChallenge() {
  const cur = state.currentLesson;
  setGameSessionState({ playMode: "normal", taintedByAi: false, taintReason: "", jsInjected: false, startedAt: Date.now() });
  if (cur && cur.id) {
    await navigateToLesson(cur);
    toast("轮到你来独立挑战啦，加油赢星星！", 1800);
  } else {
    showWelcomeCompanion();
    toast("已切回独立挑战模式！", 1600);
  }
}

async function reportHostJsInjected(detailObj = {}) {
  const gs = state.gameSession;
  const isDemo = gs.playMode === "demo";
  gs.taintedByAi = true;
  gs.jsInjected = true;
  gs.taintReason = isDemo ? "ai_demo" : "host_js_injected";
  renderStageTaintBadge({ customText: isDemo ? "波波示范中 · 本局不计星" : "波波协助/注入中 · 本局默认不计星" });
  if (!state.profile) return;
  try {
    const resp = await state.api.post(`/api/profiles/${state.profile.id}/game-sessions/taint`, {
      session_id: gs.sessionId || null,
      taint_reason: "host_js_injected",
      detail: typeof detailObj === "string" ? detailObj.slice(0, 180) : JSON.stringify(detailObj || {}).slice(0, 180),
    });
    if (resp && resp.session && resp.session.session_id) {
      gs.sessionId = resp.session.session_id;
    }
  } catch (e) {
    console.warn("[kids-island] reportHostJsInjected failed", e && e.message);
  }
}

async function handleSupaiSdkAction(name, params = {}) {
  if (!state.profile) return { ok: false, error: "profile_not_ready" };
  const p = params && typeof params === "object" ? params : {};
  if (name === "open_lesson" || name === "open_level") {
    const lid = String(p.lesson_id || p.id || "").trim();
    if (!lid) return { ok: false, error: "missing_lesson_id" };
    const found = state.lessonsById && state.lessonsById.get(lid);
    if (found) {
      await navigateToLesson(found);
      if (p.subtitle || p.speak) {
        state.subtitle.speak({ text: String(p.subtitle || p.speak), mood: "happy" });
      }
      return { ok: true, lesson_id: lid, title: found.title || lid, lesson: { id: found.id, title: found.title, kind: found.kind, domain: found.domain, template: found.template || null } };
    }
    try {
      const resp = await state.api.post("/api/agent/navigate", {
        profile_id: state.profile.id,
        lesson_id: lid,
        pack_id: p.pack_id || null,
        subtitle: p.subtitle || p.speak || null,
      });
      const meta = syncLessonMetaFromResponse(resp);
      if (!state.sseConnected && !(resp && resp.command)) await pollStageEvents();
      return {
        ok: true,
        lesson_id: (meta && meta.id) || lid,
        title: (meta && meta.title) || lid,
        lesson: meta,
        navigated: resp,
      };
    } catch (e) {
      return formatApiActionError(e, "open_lesson_failed");
    }
  }
  if (name === "navigate_stage") {
    try {
      const resp = await state.api.post("/api/agent/navigate", {
        profile_id: state.profile.id,
        lesson_id: p.lesson_id || null,
        pack_id: p.pack_id || null,
        kind: p.kind || null,
        query: p.query || p.q || null,
        template: p.template || null,
        args: p.args && typeof p.args === "object" ? p.args : null,
        scene: p.scene || null,
        media_id: p.media_id || null,
        subtitle: p.subtitle || p.speak || null,
      });
      const meta = syncLessonMetaFromResponse(resp);
      if (!state.sseConnected && !(resp && resp.command)) await pollStageEvents();
      return { ok: true, lesson: meta, navigated: resp };
    } catch (e) {
      return formatApiActionError(e, "navigate_stage_failed");
    }
  }
  if (name === "stage_command") {
    if (p.op && typeof p.op === "string") {
      if (!SUPPORTED_LOCAL_STAGE_OPS.has(p.op)) {
        return {
          ok: false,
          error: "unsupported_op",
          op: p.op,
          message: `不支持通过 stage_command 执行 op=${p.op}；发星请调用受控工具 award_stars 或 keep_score_after_js_inject`,
        };
      }
      if (p.op === "stage.show" && p.kind === "html") {
        setGameSessionState({
          sessionId: null,
          sourceType: "ai_custom_game",
          playMode: "normal",
          taintedByAi: true,
          taintReason: "ai_custom_game",
          jsInjected: false,
          startedAt: Date.now(),
        });
        state.api.post(`/api/profiles/${state.profile.id}/game-sessions/start`, {
          source_type: "ai_custom_game",
          lesson_id: p.lesson_id || "",
          title: p.lesson_title || p.caption || "AI 现场小游戏",
          domain: p.domain || "math",
          template: "html",
        }).then((s) => {
          if (s && s.session_id) state.gameSession.sessionId = s.session_id;
        }).catch(() => {});
      }
      applyCommand(p, null, null);
      return { ok: true, applied: p.op };
    }
    try {
      const resp = await state.api.post("/api/agent/command", {
        profile_id: state.profile.id,
        commands: Array.isArray(p.commands) ? p.commands : [p],
      });
      if (!state.sseConnected) await pollStageEvents();
      return { ok: true, queued: resp };
    } catch (e) {
      return formatApiActionError(e, "stage_command_failed");
    }
  }
  if (name === "voice_answer") {
    if (state.stage) {
      state.stage.act("voice_answer", p);
      return { ok: true, forwarded: true };
    }
    return { ok: false, error: "no_stage" };
  }
  if (name === "remix_lesson") {
    try {
      const resp = await state.api.post("/api/agent/remix", {
        profile_id: state.profile.id,
        theme: p.theme || null,
        target: p.target != null ? Number(p.target) : null,
        difficulty: p.difficulty || "normal",
        template: p.template || null,
        args_patch: p.args_patch || p.args || null,
        html: p.html || null,
        subtitle: p.subtitle || p.speak || null,
      });
      if (!state.sseConnected) await pollStageEvents();
      return { ok: true, remixed: resp };
    } catch (e) {
      return formatApiActionError(e, "remix_lesson_failed");
    }
  }
  if (name === "add_level") {
    const lessonId = normalizeDynamicLessonId(p.lesson_id || p.id);
    const navNow = p.navigate_now !== undefined ? !!p.navigate_now : (p.open_now !== undefined ? !!p.open_now : true);
    try {
      const resp = await state.api.post("/api/courses/dynamic/lessons", {
        lesson_id: lessonId,
        pack_id: p.pack_id || (state.catalog ? state.catalog.pack_id : "island"),
        week: p.week != null ? Number(p.week) : 99,
        profile_id: state.profile.id,
        title: String(p.title || "波波新关卡").slice(0, 80),
        kind: p.kind || (p.html ? "html" : "template"),
        domain: normalizeDomain(p.domain),
        template: p.template || null,
        args: p.args && typeof p.args === "object" ? p.args : {},
        html: p.html || null,
        subtitle: p.subtitle || p.speak || null,
        hanzi: Array.isArray(p.hanzi) ? p.hanzi : [],
        navigate_now: navNow,
      });
      if (resp && resp.lesson) {
        state.lessonsById.set(resp.lesson.id, { ...(state.lessonsById.get(resp.lesson.id) || {}), ...resp.lesson });
      }
      if (navNow) {
        syncLessonMetaFromResponse(resp);
        if (!state.sseConnected && !(resp && resp.stage)) await pollStageEvents();
      }
      return { ok: true, lesson_id: resp.lesson_id || lessonId, navigate_now: navNow, created: resp };
    } catch (e) {
      return formatApiActionError(e, "add_level_failed");
    }
  }
  return { ok: false, error: `unknown_action:${name}` };
}

async function handleSupaiSdkNavigate(url) {
  const u = String(url || "").trim();
  if (u.startsWith("#lesson:")) {
    const lid = u.slice("#lesson:".length).trim();
    return await handleSupaiSdkAction("open_lesson", { lesson_id: lid });
  }
  if (u === "/" || u === "#home" || u === "#companion") {
    showWelcomeCompanion();
    return { ok: true, scene: "island" };
  }
  return { ok: true, url: u };
}

const ACTIVE_SDK_VOICE_STATES = new Set(["connecting", "connected", "listening", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);

function isVoiceCallSuppressing() {
  const sdk = state.supaiSdk ? state.supaiSdk.getState() : null;
  if (sdk) {
    if (sdk.voiceActive) return true;
    const vs = String(sdk.voiceState || "").toLowerCase();
    if (!sdk.voiceExplicitOff && ACTIVE_SDK_VOICE_STATES.has(vs)) return true;
  }
  const voice = state.voice ? state.voice.getState() : null;
  if (voice && (voice.callActive || voice.mode === "tonglu_vcall")) return true;
  const vc = state.voiceCall ? state.voiceCall.getState() : null;
  if (vc && vc.enabled && (vc.status === "connected" || vc.wsConnected)) return true;
  return false;
}

function syncVoiceCallAudioSuppression(reason = "voice_state") {
  const active = isVoiceCallSuppressing();
  if (state.subtitle) state.subtitle.setVoiceCallActive(active, reason);
  if (state.stage) state.stage.setVoiceMuted(active);
  if (state.sfx) state.sfx.setMixDuck({ voiceCall: active });
  return active;
}

function applyUnifiedUplinkPause(paused, reason) {
  let method = "none";
  let ok = false;
  let sdkApplied = false;
  const sdkSt = state.supaiSdk ? state.supaiSdk.getState() : null;
  if (state.supaiSdk && (sdkSt.available || state.supaiSdk.sdk)) {
    const res = state.supaiSdk.setUplinkPaused(paused, reason);
    if (res && res.ok) {
      ok = true;
      sdkApplied = !!res.sdkApplied;
      method = res.method || "setUplinkPaused";
    }
  }
  if (state.voiceCall) {
    const vcRes = state.voiceCall.setUplinkPaused(paused, reason);
    if (!ok && vcRes && vcRes.ok) {
      ok = true;
      method = vcRes.method || "voiceCallClient";
    }
  }
  if (state.voice) state.voice.setUplinkPaused(paused);
  // 若平台 SDK 即将接管或可用但尚未真正应用到 SDK，明确标记 sdkApplied=false，待 SDK 连上后由 reconcile 补齐
  const expectSdk = !!(state.supaiSdk && (sdkSt.available || sdkSt.status === "loading" || sdkSt.status === "connected" || window.SupaiSiteSDK));
  return { ok, method, sdkApplied: expectSdk ? sdkApplied : ok };
}

function isUnifiedUplinkActuallyPaused() {
  if (state.supaiSdk && (state.supaiSdk.sdk || state.supaiSdk.getState().available)) {
    return state.supaiSdk.isUplinkActuallyPaused();
  }
  return null;
}

function ensureSpeakVoiceRouter() {
  if (state.voiceRouter) return Promise.resolve(state.voiceRouter);
  if (state.voiceRouterPromise) return state.voiceRouterPromise;
  state.voiceRouterPromise = import("./js/speak-voice-router.js")
    .then(({ SpeakVoiceRouter }) => {
      state.loadedModules.add("speak-voice-router");
      state.voiceRouter = new SpeakVoiceRouter({
        isVoiceCallActive: () => isVoiceCallSuppressing(),
        applyUplinkPause: applyUnifiedUplinkPause,
        isActuallyPaused: isUnifiedUplinkActuallyPaused,
        uplinkGate: state.uplinkGate,
        needsLocalLevel: () => !(state.voiceCall && state.voiceCall.micActive),
        onDispatchTranscript: (payload) => {
          if (state.stage) state.stage.act("voice.transcript", payload);
        },
        onLocalLevel: (lv) => {
          if (state.stage) state.stage.act("voice.level", lv);
        },
        onForwardToAi: async ({ summary }) => {
          if (state.supaiSdk && state.supaiSdk.getState().status === "connected") {
            const res = await state.supaiSdk.pushState({ notifyAgent: true, summary });
            return { delivered: !!res, channel: "supai_sdk", reason: res ? "ok" : "push_failed" };
          }
          const fallback = await sendChildSpeak(summary, { source: "speak_quest_fallback", silentFallback: true });
          return { delivered: !!fallback, channel: "backend_events", reason: fallback ? "ok" : "fallback_failed" };
        },
        onRouteStateChange: (vr) => {
          if (state.stage && state.voiceCall) {
            state.stage.act("voice.call_state", {
              ...state.voiceCall.getState(),
              voiceCallMuted: isVoiceCallSuppressing(),
              uplinkPaused: !!(vr.uplinkPaused || (state.uplinkGate && state.uplinkGate.paused)),
              asrActive: !!vr.asrActive,
            });
          }
        },
      });
      if (window.__kidsIsland) window.__kidsIsland.voiceRouter = state.voiceRouter;
      return state.voiceRouter;
    })
    .catch((e) => {
      state.voiceRouterPromise = null;
      console.warn("[kids-island] lazy load speak-voice-router failed", e && e.message);
      return null;
    });
  return state.voiceRouterPromise;
}

function ensureGameFinishBridge() {
  if (state.gameFinish && state.gameFinishMod) {
    return Promise.resolve({ bridge: state.gameFinish, mod: state.gameFinishMod });
  }
  if (state.gameFinishPromise) return state.gameFinishPromise;
  state.gameFinishPromise = import("./js/game-finish-bridge.js")
    .then((mod) => {
      state.loadedModules.add("game-finish-bridge");
      state.gameFinishMod = mod;
      state.gameFinish = new mod.GameFinishBridge({
        onNotifySdk: async ({ summary }) => {
          if (!state.supaiSdk) return { delivered: false, reason: "sdk_unavailable" };
          const sdkSt = state.supaiSdk.getState();
          if (sdkSt.status !== "connected") {
            return { delivered: false, reason: sdkSt.status || "not_connected" };
          }
          const res = await state.supaiSdk.pushState({ notifyAgent: true, summary });
          return { delivered: !!res, reason: res ? "ok" : "push_failed" };
        },
        onStateUpdated: (eventKind, payload) => {
          if (eventKind === "game_finished" && payload) {
            if (state.bridge) {
              state.bridge.pushAction("game_finished", {
                source_type: payload.source_type,
                game_name: payload.game_name,
                cleared: payload.cleared,
                score: payload.score,
                stars: payload.stars,
              });
            }
            scheduleStateReport(true);
            scheduleSilentSync("game_finished");
          }
        },
      });
      if (window.__kidsIsland) window.__kidsIsland.gameFinish = state.gameFinish;
      return { bridge: state.gameFinish, mod };
    })
    .catch((e) => {
      state.gameFinishPromise = null;
      console.warn("[kids-island] lazy load game-finish-bridge failed", e && e.message);
      return null;
    });
  return state.gameFinishPromise;
}

function setupStageAndSubtitles() {
  state.sfx.unlock = state.sfx.unlock.bind(state.sfx);
  state.uplinkGate = new UplinkGate({
    isVoiceCallActive: () => isVoiceCallSuppressing(),
    applyUplinkPause: applyUnifiedUplinkPause,
    isActuallyPaused: isUnifiedUplinkActuallyPaused,
    onStateChange: (gs) => {
      if (state.stage && state.voiceCall) {
        const vr = state.voiceRouter ? state.voiceRouter.getState() : null;
        state.stage.act("voice.call_state", {
          ...state.voiceCall.getState(),
          voiceCallMuted: isVoiceCallSuppressing(),
          uplinkPaused: !!gs.paused,
          asrActive: !!(vr && vr.asrActive),
        });
      }
    },
  });
  state.voiceCall = new VoiceCallClient({
    clientId: state.clientId,
    getProfileId: () => (state.profile ? state.profile.id : null),
    onStateChange: (vs) => {
      renderCallButton(vs);
      const muted = syncVoiceCallAudioSuppression("voice_call_client");
      if (state.uplinkGate) state.uplinkGate.reconcile("voice_call_client");
      if (state.voiceRouter) state.voiceRouter.syncVoiceCallConnection("voice_call_client");
      if (state.stage) {
        const vr = state.voiceRouter ? state.voiceRouter.getState() : null;
        state.stage.act("voice.call_state", {
          ...vs,
          voiceCallMuted: muted,
          uplinkPaused: !!(vr && vr.uplinkPaused) || !!(state.uplinkGate && state.uplinkGate.paused),
          asrActive: !!(vr && vr.asrActive),
        });
      }
      scheduleStateReport();
    },
    onLevel: (lv) => {
      if (state.stage) state.stage.act("voice.level", lv);
      // 本地麦克风检测到正常音量人声且未处于播报防回声避让期时，连续 3 帧触发用户开口打断本地非 AI 播报
      const rms = lv && typeof lv.rms === "number" ? lv.rms : 0;
      const uplinkPaused = !!(state.demoDuckingMic || (state.uplinkGate && state.uplinkGate.paused));
      if (state.subtitle && state.subtitle.speaking && !uplinkPaused && rms >= 0.075) {
        state.micBargeStreak += 1;
        if (state.micBargeStreak >= 3) {
          state.micBargeStreak = 0;
          state.subtitle.interruptLocalSpeech("local_mic_barge_in", { pulseUserMs: 1200 });
        }
      } else {
        state.micBargeStreak = 0;
      }
    },
    onTranscript: (text, meta) => {
      if (Date.now() < state.demoEchoGuardUntil) return;
      if (state.subtitle && text) {
        state.subtitle.interruptLocalSpeech("voice_call_user_transcript", { pulseUserMs: 1200 });
      }
      if (state.voiceRouter && state.voiceRouter.shouldIgnorePassiveTranscript()) return;
      if (state.profile && text) {
        state.api.post(`/api/profiles/${state.profile.id}/events`, { event: "child.speak", transcript: text.slice(0, 500) }).catch(() => {});
      }
      if (state.stage) state.stage.act("voice.transcript", { transcript: text, isFinal: meta ? meta.is_final !== false : true, source: "voice_call" });
    },
    onAgentSay: (text) => {
      syncVoiceCallAudioSuppression("voice_call_agent_say");
      const clean = stripSayPrefix(text);
      if (state.subtitle) {
        state.subtitle.interruptLocalSpeech("voice_call_agent_say");
        if (clean) state.subtitle.speak({ text: clean, mood: "happy" }, { local: true, silent: true });
      }
    },
  });
  // speak-voice-router.js 与 game-finish-bridge.js 按需动态懒加载，首屏 0 字节开销
  renderCallButton(state.voiceCall.getState());
  state.stage = new StageManager(dom.stageView, {
    getOutfit: () => state.selectedOutfit,
    onVideoChange: (playing) => {
      state.subtitle.setVideoPlaying(playing);
      if (state.sfx) state.sfx.setMixDuck({ video: !!playing });
    },
    onCompanionTap: () => {
      if (!guardAction("companion_tap", 300)) return;
      state.sfx.play("happy");
      if (state.bridge) state.bridge.pushAction("companion_tap", { scene: state.stage ? state.stage.getState().scene : "island" });
      if (state.ready && (!state.voice || !state.voice.getState().offline)) {
        sendChildSpeak("点一点波波", { source: "companion_tap", silentFallback: true });
      }
    },
    onTap: () => {
      state.sfx.play("tap");
      if (state.bridge) state.bridge.touchActivity();
    },
  });
  state.subtitle = new SubtitleTrack({
    textEl: dom.subtitleText,
    railEl: dom.subtitleRail,
    moodEl: dom.subtitleMood,
    statusEl: dom.audioStatus,
    onAudioDiag: (ev) => {
      if (!ev || ev.kind !== "tts_unavailable") return;
      const now = Date.now();
      if (!state.lastTtsDiagToastAt || (now - state.lastTtsDiagToastAt) >= 15000) {
        state.lastTtsDiagToastAt = now;
        toast(ev.detail || "当前环境暂不支持语音朗读，请看字幕提示", 2800);
      }
    },
    onSpeakingChange: (speaking) => {
      if (state.stage) state.stage.setCompanionTalking(speaking);
      if (state.sfx) state.sfx.setMixDuck({ narration: !!speaking });
    },
    onLocalSpeechLifecycle: (phase, localSpeech, meta) => {
      handleLocalSpeechLifecycle(phase, localSpeech, meta);
    },
    onStopExternalLocalAudio: (reason) => {
      if (state.stage) state.stage.stopTemplateSpeech(reason);
    },
    onMixDuckChange: (duckPatch) => {
      if (state.sfx) state.sfx.setMixDuck(duckPatch);
    },
  });
  state.rewards = new Rewards({
    jarBtn: dom.btnDress,
    countEl: dom.starCount,
    canvas: dom.confettiCanvas,
    popEl: dom.rewardPop,
    popStars: dom.rewardPopupStars,
    popTitle: dom.rewardPopTitle,
    popSub: dom.rewardPopSub,
    sfx: state.sfx,
  });
  state.bridge = new StateBridgeClient({
    api: state.api,
    getProfile: () => state.profile,
    getStageState: () => (state.stage ? state.stage.getState() : {}),
    getCurrentLesson: () => state.currentLesson,
    getSubtitleState: () => (state.subtitle ? state.subtitle.getState() : {}),
    getLocalSpeech: () => (state.subtitle ? state.subtitle.getLocalSpeech() : null),
    getPlaytime: () => state.playtime,
    getOpenLayer: () => state.openLayer,
    isRestOpen: () => state.restOpen,
    getVoiceActive: () => isVoiceCallSuppressing(),
    getVoiceRouteSnapshot: () => (state.voiceRouter ? state.voiceRouter.getSnapshotSummary() : null),
    getGameFinishSnapshot: () => (state.gameFinish ? state.gameFinish.getSnapshotFields() : {}),
    stageViewEl: dom.stageView,
    onIdleTriggered: () => { if (!state.sseConnected) pollStageEvents(); },
  });
  state.voice = new VoiceCompanion({
    getClientId: () => (state.bridge ? state.bridge.getClientId() : "cli-local"),
    onStateChange: (vs) => {
      updateVoiceUi(vs);
      syncVoiceCallAudioSuppression("voice_companion");
    },
    onTranscript: (text, src) => sendChildSpeak(text, { source: src }),
    onCommand: (cmd) => applyCommand(cmd, null, null),
  });
  state.supaiSdk = new SupaiSdkBridge({
    getSnapshot: () => (state.bridge ? state.bridge.buildSnapshot() : {}),
    captureCanvasDataUrl: (opts) => (state.bridge ? state.bridge.renderSanitizedScreenshot(opts) : { ok: false, error: "no_bridge" }),
    onAction: (name, params) => handleSupaiSdkAction(name, params),
    onNavigate: (url) => handleSupaiSdkNavigate(url),
    onVoiceState: (vs) => {
      const sdkStateName = String((vs && vs.state) || "").toLowerCase();
      const isSdkError = sdkStateName === "error" || !!(vs && vs.micError);
      const isDegraded = !isSdkError && !!(vs && (vs.uplinkStalled || vs.audioSuspended || vs.slowConnect));
      const aiSpeaking = !isSdkError && !!(vs && (vs.aiSpeaking || sdkStateName === "speaking"));
      const userSpeaking = !isSdkError && !!(vs && (vs.userSpeaking || sdkStateName === "user_speaking" || sdkStateName === "user-speaking"));
      if (vs && vs.voiceOwned && state.voice) {
        state.voice.state.platformSupported = true;
        state.voice.state.userDisabled = !!vs.explicitOff;
        state.voice.state.callActive = !isSdkError && !isDegraded && !!vs.active;
        state.voice.state.mode = vs.explicitOff
          ? "user_off"
          : (isSdkError
            ? "voice_error"
            : (isDegraded
              ? "voice_degraded"
              : (vs.active ? "tonglu_vcall" : "local_fallback")));
        state.voice.state.fallbackReason = isSdkError
          ? (vs.errorCode || "sdk_voice_error")
          : (isDegraded ? (vs.diagReason || "voice_degraded") : null);
        updateVoiceUi(state.voice.getState());
      }
      if (vs && vs.voiceOwned && state.voiceCall) {
        const prevStatus = state.voiceCall.status;
        const nextVc = state.voiceCall.applySdkVoiceState(vs, { requestedEnabled: !vs.explicitOff });
        if (
          (nextVc.status === "no_audio" || nextVc.status === "audio_suspended" || nextVc.status === "slow_connect")
          && prevStatus !== nextVc.status
        ) {
          toast(nextVc.reason || "语音连接异常，请点击顶部按钮重试", 3400);
        }
      }
      syncVoiceCallAudioSuppression(`sdk_voice:${sdkStateName || "unknown"}`);
      if (state.subtitle) {
        state.subtitle.setUserSpeaking(userSpeaking, `sdk_voice:${sdkStateName || "user"}`);
        state.subtitle.setAssistantSpeaking(aiSpeaking, `sdk_voice:${sdkStateName || "ai"}`);
      }
      if (state.uplinkGate) {
        state.uplinkGate.reconcile(`sdk_voice:${sdkStateName || "unknown"}`);
      }
      if (state.voiceRouter) {
        state.voiceRouter.setAssistantSpeaking(aiSpeaking);
        state.voiceRouter.syncVoiceCallConnection(`sdk_voice:${sdkStateName || "unknown"}`);
      }
    },
    onLocalSpeechInterrupt: (info) => {
      const reason = String((info && info.reason) || "sdk_local_speech_interrupt");
      if (state.subtitle) {
        state.subtitle.interruptLocalSpeech(reason, { pulseUserMs: 1200 });
      }
    },
    onTranscript: (tr) => {
      if (!tr || !tr.text) return;
      if (tr.role === "assistant") {
        syncVoiceCallAudioSuppression("sdk_assistant_transcript");
        const clean = stripSayPrefix(tr.text);
        if (state.subtitle) {
          state.subtitle.interruptLocalSpeech("sdk_assistant_transcript");
          if (clean) state.subtitle.speak({ text: clean, mood: "happy" }, { local: true, silent: true });
        }
      } else {
        if (Date.now() < state.demoEchoGuardUntil) {
          console.info("[kids-island][voice-demo] ignored echoed transcript during demo playback");
          return;
        }
        if (state.subtitle) {
          state.subtitle.interruptLocalSpeech("sdk_user_transcript", { pulseUserMs: 1200 });
        }
        if (tr.final !== false) {
          if (state.voiceRouter && state.voiceRouter.shouldIgnorePassiveTranscript()) {
            console.info("[kids-island][voice-route] ignored passive sdk transcript in single-channel mode");
            return;
          }
          if (state.stage) state.stage.act("voice.transcript", { transcript: tr.text, isFinal: true, source: "sdk_voice" });
        }
      }
    },
  });
  window.addEventListener("resize", () => {
    if (state.rewards) state.rewards._resize();
  });
}

function showWelcomeCompanion() {
  state.stage.show({ op: "stage.show", kind: "companion", scene: "island" }, { local: true, title: "波波" });
  state.subtitle.speak({
    text: "你好呀，我是波波！点一点右上角的「选课」，挑一个喜欢的冒险吧！",
    mood: "happy",
  }, { local: true, silent: true });
}

async function restoreStageState() {
  try {
    const st = await state.api.get(`/api/profiles/${state.profile.id}/stage/state`);
    state.lastEventId = Math.max(state.lastEventId, Number(st.last_event_id) || 0);
    if (st.stage && st.stage.op) {
      applyCommand(st.stage, null, null);
      if (st.subtitle && st.subtitle.op) applyCommand(st.subtitle, null, null);
    }
  } catch (e) {
    console.warn("[kids-island] restore stage state failed", e && e.message);
  }
}

function stopEventPolling() {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function scheduleFallbackPoll(delayMs = null) {
  stopEventPolling();
  // SSE 已连通时彻底停止短轮询（#712 N-08）
  if (state.sseConnected || !state.profile || !state.ready) return;
  // 后台标签页暂停轮询，回到可见态后再恢复
  if (document.visibilityState === "hidden") return;
  const wait = delayMs != null ? delayMs : state.pollBackoffMs;
  state.pollTimer = setTimeout(async () => {
    state.pollTimer = null;
    if (state.sseConnected || document.visibilityState === "hidden") return;
    const got = await pollStageEvents();
    if (got > 0) {
      state.pollBackoffMs = 3000;
    } else {
      state.pollBackoffMs = Math.min(5000, state.pollBackoffMs + 1000);
    }
    scheduleFallbackPoll();
  }, wait);
}

function connectSSE() {
  if (state.sse) {
    try { state.sse.close(); } catch (e) { /* ignore */ }
  }
  state.sseConnected = false;
  const url = `/api/profiles/${state.profile.id}/stage/stream?after=${encodeURIComponent(state.lastEventId)}`;
  let es;
  try {
    es = new EventSource(url);
  } catch (e) {
    console.warn("[kids-island] EventSource unavailable", e && e.message);
    document.body.dataset.sse = "unsupported";
    scheduleFallbackPoll(3000);
    return;
  }
  state.sse = es;
  es.onopen = () => {
    state.sseConnected = true;
    state.pollBackoffMs = 3000;
    document.body.dataset.sse = "connected";
    stopEventPolling();
  };
  es.onerror = () => {
    state.sseConnected = false;
    document.body.dataset.sse = "reconnecting";
    // 不重置已在倒计时的降级轮询定时器，避免 EventSource 反复重试时饿死降级轮询
    if (!state.pollTimer && !pollBusy) {
      scheduleFallbackPoll(3000);
    }
  };
  es.onmessage = (ev) => {
    if (!state.sseConnected) {
      state.sseConnected = true;
      document.body.dataset.sse = "connected";
      stopEventPolling();
    }
    let cmd;
    try { cmd = JSON.parse(ev.data); } catch (e) { return; }
    const id = Number(ev.lastEventId) || 0;
    applyCommand(cmd, id || null, null);
  };
}

let pollBusy = false;

async function pollStageEvents() {
  if (pollBusy || !state.profile || !state.ready) return 0;
  pollBusy = true;
  state.pollCount += 1;
  // 平台代理偶发单次请求长时间不返回；5 秒中断，避免误杀正常代理往返又防止卡住后续轮询
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 5000);
  let delivered = 0;
  try {
    const res = await fetch(`/api/profiles/${state.profile.id}/stage/events?after=${encodeURIComponent(state.lastEventId)}`, {
      credentials: "same-origin", cache: "no-store", signal: ctrl.signal,
    });
    if (res.ok) {
      const r = await res.json();
      const events = (r && r.events) || [];
      for (const ev of events) {
        if (!ev) continue;
        delivered += 1;
        if (ev.command) applyCommand(ev.command, ev.id || null, null, ev.target_client_id || null);
        else if (ev.id && ev.id > state.lastEventId) state.lastEventId = ev.id;
      }
    }
  } catch (e) {
    /* 轮询失败/超时静默等待下一轮，SSE 可用时不受影响 */
  } finally {
    clearTimeout(timer);
    pollBusy = false;
  }
  return delivered;
}

function startEventPolling() {
  // 仅当 SSE 未连通（如平台代理缓冲 SSE 或断开）时启动 3–5s 退避轮询；SSE 连通后彻底停止短轮询（#712 N-08）
  state.pollBackoffMs = 3000;
  if (!state.sseConnected) {
    scheduleFallbackPoll(3000);
  }
}

function applyCommand(cmd, eventId, metaOverride, targetClientId = null) {
  if (!cmd || typeof cmd !== "object" || typeof cmd.op !== "string") return;
  if (eventId != null && eventId > 0) {
    if (state.processedIds.has(eventId)) return;
    state.processedIds.add(eventId);
    if (eventId > state.lastEventId) state.lastEventId = eventId;
  }
  const myCid = state.bridge ? state.bridge.getClientId() : null;
  if (cmd.op === "stage.act" && cmd.action === "capture_snapshot") {
    if (targetClientId && myCid && targetClientId !== myCid) return;
    if (state.bridge) state.bridge.captureOnDemandSnapshot(cmd.payload || {});
    return;
  }
  if (cmd.op === "stage.show") {
    let meta = metaOverride;
    if (!meta && cmd.lesson_id) {
      const known = state.lessonsById && state.lessonsById.get(cmd.lesson_id);
      meta = known ? {
        ...known,
        title: cmd.lesson_title || known.title || cmd.lesson_id,
        domain: cmd.domain || known.domain || "",
        pack_id: cmd.pack_id || known.pack_id || null,
      } : {
        id: cmd.lesson_id,
        title: cmd.lesson_title || cmd.caption || cmd.lesson_id,
        kind: cmd.kind,
        domain: cmd.domain || "",
        template: cmd.template || null,
        pack_id: cmd.pack_id || null,
      };
      state.lessonsById.set(cmd.lesson_id, meta);
    }
    if (!meta && state.pendingLessonMeta) {
      const p = state.pendingLessonMeta;
      const matchesTemplate = cmd.kind === "template" && p.kind === "template" && p.template === cmd.template;
      const matchesKind = cmd.kind === p.kind && cmd.kind !== "template";
      if (matchesTemplate || matchesKind) meta = p;
    }
    if (meta) {
      state.currentLesson = meta;
      if (state.pendingLessonMeta === meta) state.pendingLessonMeta = null;
    } else if (!metaOverride && cmd.kind === "html") {
      state.currentLesson = {
        id: null,
        title: cmd.caption || "互动微课",
        kind: "html",
        domain: cmd.domain || "math",
        template: "ai_remix_html",
        pack_id: null,
      };
    } else if (!metaOverride && cmd.kind === "companion") {
      state.currentLesson = null;
    } else if (!metaOverride) {
      // 无 lesson_id 的通用模板/媒体舞台切换：绝不沿用上一关旧 lesson_id/title，杜绝错记账
      state.currentLesson = {
        id: null,
        title: cmd.lesson_title || cmd.caption || cmd.template || kindLabel(cmd.kind),
        kind: cmd.kind,
        domain: cmd.domain || "",
        template: cmd.template || null,
        pack_id: null,
      };
    }
    if (cmd.kind === "html") {
      setGameSessionState({
        sessionId: state.gameSession.taintReason === "ai_custom_game" ? state.gameSession.sessionId : null,
        sourceType: "ai_custom_game",
        playMode: "normal",
        taintedByAi: true,
        taintReason: "ai_custom_game",
        jsInjected: false,
        startedAt: Date.now(),
      });
    } else if (cmd.kind === "companion") {
      setGameSessionState({
        sessionId: null,
        sourceType: "builtin",
        playMode: "normal",
        taintedByAi: false,
        taintReason: "",
        jsInjected: false,
        startedAt: Date.now(),
      });
    }
    state.templateState = null;
    state.htmlSummary = null;
    state.blindMode = { active: false, forbidden: [], safeText: "" };
    if (state.gameFinish) state.gameFinish.onStageReset();
    if (cmd.kind === "template" || cmd.kind === "html") {
      ensureGameFinishBridge();
    }
    state.speakQuestEpoch += 1;
    const sqEpoch = state.speakQuestEpoch;
    state.pendingSpeakQuestState = null;
    if (cmd.kind === "template" && cmd.template === "speak_quest") {
      // 0ms 零空窗：切入 speak_quest 立即同步暂停外部 AI 语音上行，绝不等 speak-voice-router.js 懒加载完成
      if (state.uplinkGate) state.uplinkGate.acquire("speak_quest", "stage_show");
      const rounds = cmd.args && Array.isArray(cmd.args.rounds) ? cmd.args.rounds : [];
      const firstRound = rounds[0] && typeof rounds[0] === "object" ? rounds[0] : {};
      const sqInfo = {
        lessonId: (meta && meta.id) || (state.currentLesson && state.currentLesson.id) || null,
        title: (cmd.args && cmd.args.title) || (meta && meta.title) || "开口魔法屋",
        template: cmd.template,
        roundType: firstRound.type === "energy" ? "energy" : "say",
        target: firstRound.target || "",
        pinyin: firstRound.pinyin || "",
        meaning: firstRound.meaning || "",
        prompt: firstRound.prompt || "",
        roundIndex: 0,
      };
      ensureSpeakVoiceRouter().then((vr) => {
        if (!vr || state.speakQuestEpoch !== sqEpoch) return;
        const alreadySpeaking = !!(state.subtitle && state.subtitle.speaking);
        vr.enterSpeakQuest({ ...sqInfo, demoPlaying: alreadySpeaking });
        if (state.pendingSpeakQuestState) {
          vr.updateStageState(state.pendingSpeakQuestState);
        }
      });
    } else {
      if (state.voiceRouter) state.voiceRouter.exitSpeakQuest("stage_changed");
      if (state.uplinkGate) state.uplinkGate.release("speak_quest", "stage_changed");
    }
    state.stage.show(cmd, meta || {});
    if (cmd.kind === "companion") {
      state.stage.setCompanionTalking(state.subtitle.getState().speaking);
      if (cmd.scene === "sleepy") openRestScreen("sleepy");
    }
    scheduleStateReport(true);
    if (state.bridge && state.ready) {
      state.bridge.pushAction("stage_show", { kind: cmd.kind, template: cmd.template || "", scene: cmd.scene || "" });
      scheduleSilentSync("stage_changed");
    }
    return;
  }
  if (cmd.op === "subtitle.speak") {
    let speakCmd = cmd;
    if (state.blindMode && state.blindMode.active && typeof cmd.text === "string") {
      const low = cmd.text.toLowerCase();
      const leaked = (state.blindMode.forbidden || []).some((tok) => tok && low.includes(String(tok).toLowerCase()));
      if (leaked) {
        speakCmd = { ...cmd, text: state.blindMode.safeText || "竖起小耳朵仔细听，点出对应的汉字吧！" };
      }
    }
    state.subtitle.speak(speakCmd);
    scheduleStateReport();
    return;
  }
  if (cmd.op === "stage.act") {
    if (cmd.target_client_id && cmd.target_client_id !== state.clientId) return;
    const ok = state.stage.act(cmd.action || "", cmd.payload || {});
    if (!ok) console.info("[kids-island] stage.act ignored", cmd.action);
    return;
  }
  if (cmd.op === "stage.eval") {
    if (cmd.target_client_id && cmd.target_client_id !== state.clientId) return;
    state.gameSession.taintedByAi = true;
    state.gameSession.jsInjected = true;
    if (state.gameSession.playMode !== "demo") {
      state.gameSession.taintReason = "sandbox_js_injected";
    }
    renderStageTaintBadge({ customText: "波波协助/注入中 · 本局默认不计星" });
    const res = state.stage.evalInSandbox(cmd.request_id || "", cmd.code || "");
    if (!res.sent && state.profile) {
      state.api.post(`/api/profiles/${state.profile.id}/frontend/eval/result`, {
        request_id: String(cmd.request_id || ""),
        client_id: state.clientId,
        ok: false,
        result: null,
        error: res.error || "沙箱不可用",
      }).catch(() => {});
    }
    return;
  }
  if (cmd.op === "stage.demo_mode") {
    const enabled = cmd.enabled !== false;
    state.gameSession.playMode = cmd.play_mode || (enabled ? "demo" : "normal");
    state.gameSession.taintedByAi = cmd.tainted_by_ai !== undefined ? !!cmd.tainted_by_ai : enabled;
    state.gameSession.taintReason = cmd.taint_reason || (enabled ? "ai_demo" : "");
    if (cmd.taint_reason === "host_js_injected" || cmd.taint_reason === "sandbox_js_injected") {
      state.gameSession.jsInjected = true;
    }
    if (cmd.session_id) state.gameSession.sessionId = cmd.session_id;
    renderStageTaintBadge({ customText: cmd.label || "" });
    scheduleStateReport(true);
    return;
  }
  if (cmd.op === "stars.sync") {
    if (!state.profile) return;
    const prevUnlocked = new Set(state.unlocked);
    const totalStars = Math.max(0, Number(cmd.total_stars) || 0);
    const awarded = Number(cmd.awarded) || 0;
    const backendNew = (Array.isArray(cmd.new_outfits) ? cmd.new_outfits : []).filter(Boolean);
    state.profile.stars = totalStars;
    const owned = new Set(state.profile.unlocked_outfits || []);
    for (const id of backendNew) owned.add(id);
    state.profile.unlocked_outfits = Array.from(owned);
    state.starQuota = {
      daily_earned: Number(cmd.daily_earned) || 0,
      daily_limit: Number(cmd.daily_limit) || 15,
      ai_daily_earned: Number(cmd.ai_daily_earned) || 0,
      ai_daily_limit: Number(cmd.ai_daily_limit) || 8,
    };
    refreshUnlocked();
    updateHeader();
    applyOutfit();
    const newlyVisible = backendNew.filter((id) => !prevUnlocked.has(id) && state.outfits.some((o) => o.id === id));
    if (awarded > 0) {
      state.rewards.celebrate({
        stars: Math.min(3, awarded),
        starsAwarded: awarded,
        totalStars,
        newOutfits: newlyVisible,
        stageRect: dom.stageView.getBoundingClientRect(),
      });
      toast(`太棒啦！获得 ${awarded} 颗新星星`, 2000);
    }
    if (newlyVisible.length) {
      const names = newlyVisible.map((id) => outfitName(id)).join("、");
      toast(`解锁新配饰：${names}！去换装间看看吧`, 2600);
    }
    scheduleStateReport(true);
    return;
  }
  if (cmd.op === "stage.capture") {
    if (cmd.target_client_id && cmd.target_client_id !== state.clientId) return;
    const cap = state.stage.captureStage(cmd.request_id || "", cmd.reason || "");
    if (cap && cap.mode === "local" && cap.dataUrl && state.profile) {
      state.api.post(`/api/profiles/${state.profile.id}/frontend/screenshot`, {
        request_id: String(cmd.request_id || ""),
        client_id: state.clientId,
        data_url: cap.dataUrl,
        meta: cap.meta || {},
      }).catch(() => {});
    }
    return;
  }
  console.info("[kids-island] unknown op ignored", cmd.op);
}

function handleStageEvent(name, data) {
  if (!name) return;
  if (state.bridge) state.bridge.touchActivity();
  if (name === "lesson.result") {
    submitLessonResult(data && typeof data === "object" ? data : {});
  } else if (name === "stage.wrong") {
    postWrongSignal(data && typeof data === "object" ? data : {});
  } else if (name === "child.speak") {
    const transcript = typeof data.transcript === "string" ? data.transcript.slice(0, 500) : "";
    if (transcript) {
      sendChildSpeak(transcript, { source: "stage_iframe", silentFallback: true });
    }
  } else if (name === "stage.state") {
    if (data && typeof data === "object") {
      const { _html_summary: inlineSummary, ...rest } = data;
      state.templateState = rest;
      if (rest.template === "speak_quest") {
        state.pendingSpeakQuestState = rest;
        if (rest.finished === true && state.uplinkGate) {
          state.uplinkGate.release("speak_quest", "lesson_finished");
        }
        if (state.voiceRouter) {
          state.voiceRouter.updateStageState(rest);
        }
      } else if (rest.template === "pinyin_magic") {
        const enterPinyinVoice = (
          rest.mode === "confusable_lab"
          && rest.phase === "quiz"
          && rest.allow_voice !== false
          && rest.finished !== true
        );
        if (enterPinyinVoice) {
          state.pendingSpeakQuestState = rest;
          if (state.uplinkGate) state.uplinkGate.acquire("speak_quest", "pinyin_quiz");
          const curEpoch = state.speakQuestEpoch;
          const pyInfo = {
            lessonId: (state.currentLesson && state.currentLesson.id) || null,
            title: rest.title || (state.currentLesson && state.currentLesson.title) || "拼音辨析跟读",
            template: "pinyin_magic",
            roundType: "say",
            target: rest.target || "",
            pinyin: rest.pinyin || "",
            meaning: "",
            prompt: rest.prompt || "",
            roundIndex: Number(rest.round_index) || 0,
          };
          ensureSpeakVoiceRouter().then((vr) => {
            if (!vr || state.speakQuestEpoch !== curEpoch) return;
            if (!vr.active) vr.enterSpeakQuest(pyInfo);
            vr.updateStageState(state.pendingSpeakQuestState || rest);
          });
        } else {
          if (state.voiceRouter && state.voiceRouter.active && state.voiceRouter.template === "pinyin_magic") {
            state.voiceRouter.exitSpeakQuest(rest.finished === true ? "lesson_finished" : "pinyin_phase_exit");
          }
          if (state.uplinkGate) {
            state.uplinkGate.release("speak_quest", rest.finished === true ? "lesson_finished" : "pinyin_phase_exit");
          }
        }
      } else if (rest.template === "english_phonics_lab") {
        const enterPhonicsVoice = (
          rest.mode === "sight_words"
          && rest.allow_voice !== false
          && rest.finished !== true
        );
        if (enterPhonicsVoice) {
          state.pendingSpeakQuestState = rest;
          if (state.uplinkGate) state.uplinkGate.acquire("speak_quest", "phonics_sight_words");
          const curEpoch = state.speakQuestEpoch;
          const enInfo = {
            lessonId: (state.currentLesson && state.currentLesson.id) || null,
            title: rest.title || (state.currentLesson && state.currentLesson.title) || "英语自然拼读跟读",
            template: "english_phonics_lab",
            roundType: "say",
            target: rest.target || "",
            pinyin: "",
            meaning: "",
            prompt: rest.prompt || "",
            roundIndex: Number(rest.round_index) || 0,
          };
          ensureSpeakVoiceRouter().then((vr) => {
            if (!vr || state.speakQuestEpoch !== curEpoch) return;
            if (!vr.active) vr.enterSpeakQuest(enInfo);
            vr.updateStageState(state.pendingSpeakQuestState || rest);
          });
        } else {
          if (state.voiceRouter && state.voiceRouter.active && state.voiceRouter.template === "english_phonics_lab") {
            state.voiceRouter.exitSpeakQuest(rest.finished === true ? "lesson_finished" : "phonics_phase_exit");
          }
          if (state.uplinkGate) {
            state.uplinkGate.release("speak_quest", rest.finished === true ? "lesson_finished" : "phonics_phase_exit");
          }
        }
      } else if (rest.template === "english_reader") {
        const enterReaderVoice = (
          rest.phase === "tasks"
          && rest.task_type === "speak_echo"
          && rest.allow_voice !== false
          && rest.finished !== true
        );
        if (enterReaderVoice) {
          state.pendingSpeakQuestState = rest;
          if (state.uplinkGate) state.uplinkGate.acquire("speak_quest", "english_reader_speak_echo");
          const curEpoch = state.speakQuestEpoch;
          const erInfo = {
            lessonId: (state.currentLesson && state.currentLesson.id) || null,
            title: rest.title || (state.currentLesson && state.currentLesson.title) || "分级英语绘本跟读",
            template: "english_reader",
            roundType: "say",
            target: rest.target || "",
            pinyin: "",
            meaning: "",
            prompt: rest.prompt || "",
            roundIndex: Number(rest.task_index) || 0,
          };
          ensureSpeakVoiceRouter().then((vr) => {
            if (!vr || state.speakQuestEpoch !== curEpoch) return;
            if (!vr.active) vr.enterSpeakQuest(erInfo);
            vr.updateStageState(state.pendingSpeakQuestState || rest);
          });
        } else {
          if (state.voiceRouter && state.voiceRouter.active && state.voiceRouter.template === "english_reader") {
            state.voiceRouter.exitSpeakQuest(rest.finished === true ? "lesson_finished" : "reader_phase_exit");
          }
          if (state.uplinkGate) {
            state.uplinkGate.release("speak_quest", rest.finished === true ? "lesson_finished" : "reader_phase_exit");
          }
        }
      }
      if (inlineSummary && typeof inlineSummary === "object") state.htmlSummary = inlineSummary;
      else if (state.stage) state.stage.requestHtmlSummary();
    } else {
      state.templateState = null;
    }
    scheduleStateReport();
  } else if (name === "stage.voice_judge") {
    if (state.voiceRouter) state.voiceRouter.handleStageJudge(data && typeof data === "object" ? data : {});
  } else if (name === "stage.html_summary") {
    state.htmlSummary = data && typeof data === "object" ? data : null;
    scheduleStateReport();
  } else if (name === "stage.eval_result") {
    if (state.profile && data && data.request_id) {
      state.api.post(`/api/profiles/${state.profile.id}/frontend/eval/result`, {
        request_id: String(data.request_id),
        client_id: state.clientId,
        ok: !!data.ok,
        result: data.result === undefined ? null : data.result,
        error: data.error || null,
      }).catch(() => {});
    }
  } else if (name === "stage.capture_result") {
    if (state.profile && data && data.request_id && data.data_url) {
      state.api.post(`/api/profiles/${state.profile.id}/frontend/screenshot`, {
        request_id: String(data.request_id),
        client_id: state.clientId,
        data_url: String(data.data_url),
        meta: data.meta && typeof data.meta === "object" ? data.meta : {},
      }).catch(() => {});
    }
  } else if (name === "stage.demo_speak") {
    handleUserDemoSpeak(data && typeof data === "object" ? data : {});
  } else if (name === "stage.blind_mode") {
    const active = !!(data && data.active);
    const forbidden = active && Array.isArray(data.forbidden)
      ? data.forbidden.map((x) => String(x || "").trim()).filter(Boolean).slice(0, 24)
      : [];
    const safeText = active && typeof data.safe_subtitle === "string" && data.safe_subtitle.trim()
      ? data.safe_subtitle.trim().slice(0, 80)
      : "仔细辨别声音，点出波波念的魔法字！";
    state.blindMode = { active, forbidden, safeText };
    if (active && state.subtitle) {
      // 立即静默覆盖主舞台底部字幕，避免课前包含汉字清单的 subtitle 留在屏幕上泄题
      state.subtitle.speak({ text: safeText, mood: "curious" }, { local: true, silent: true });
    }
    scheduleStateReport();
  } else if (name === "voice.probe") {
    if (state.stage && state.voiceCall) {
      const muted = isVoiceCallSuppressing();
      const vr = state.voiceRouter ? state.voiceRouter.getState() : null;
      state.stage.act("voice.call_state", {
        ...state.voiceCall.getState(),
        voiceCallMuted: muted,
        uplinkPaused: !!(vr && vr.uplinkPaused),
        asrActive: !!(vr && vr.asrActive),
      });
      state.stage.act("voice.tts_mute", { muted, cancel: muted });
    }
  } else if (name === "voice.request_call") {
    if (state.voiceCall && !state.voiceCall.enabled) {
      state.voiceCall.setEnabled(true);
    } else if (state.voiceCall) {
      state.voiceCall.resumeAudio();
      if (!state.voiceCall.micActive && !state.voiceCall.policyBlocked) {
        state.voiceCall.connect({ auto: false });
      }
    }
  } else if (name === "stage.ready") {
    document.body.dataset.stageReady = "1";
    const muted = isVoiceCallSuppressing();
    if (state.stage && state.voiceCall) {
      const vr = state.voiceRouter ? state.voiceRouter.getState() : null;
      state.stage.act("voice.call_state", {
        ...state.voiceCall.getState(),
        voiceCallMuted: muted,
        uplinkPaused: !!(vr && vr.uplinkPaused),
        asrActive: !!(vr && vr.asrActive),
      });
    }
    if (state.stage) state.stage.act("voice.tts_mute", { muted, cancel: muted });
    if (state.stage) state.stage.requestHtmlSummary();
    scheduleStateReport(true);
    scheduleSilentSync("stage_ready");
  }
}

function handleLocalSpeechLifecycle(phase, localSpeech, meta = {}) {
  const reason = String((meta && meta.reason) || phase || "");
  if (phase === "start") {
    if (state.demoUnduckTimer) {
      clearTimeout(state.demoUnduckTimer);
      state.demoUnduckTimer = null;
    }
    state.demoEchoGuardUntil = Date.now() + 9000;
    if (state.uplinkGate) {
      state.uplinkGate.acquire("web_tts", `local_speech_start:${(meta && meta.source) || "local"}`);
      state.demoDuckingMic = state.uplinkGate.paused;
    }
    if (state.voiceRouter) {
      state.voiceRouter.beginDemoSpeak(9000);
      state.demoDuckingMic = state.voiceRouter.uplinkPaused || state.demoDuckingMic;
    }
    if (state.supaiSdk) {
      state.supaiSdk.reportLocalSpeechStart(localSpeech);
    }
    scheduleStateReport(true);
    console.info("[kids-island][audio-arbiter] local speech start", {
      source: localSpeech && localSpeech.source,
      textLen: localSpeech && localSpeech.currentText ? localSpeech.currentText.length : 0,
      inVoiceCall: isVoiceCallSuppressing(),
      micDucking: state.demoDuckingMic,
      uplinkMethod: state.uplinkGate ? state.uplinkGate.method : "none",
    });
    return;
  }

  if (phase === "end") {
    const immediateRelease = !!(meta && (meta.interrupted || reason === "watchdog_timeout" || reason === "tts_unavailable"));
    if (state.demoUnduckTimer) {
      clearTimeout(state.demoUnduckTimer);
      state.demoUnduckTimer = null;
    }
    const releaseNow = () => {
      state.demoDuckingMic = false;
      if (state.uplinkGate) {
        state.uplinkGate.release("web_tts", immediateRelease ? `web_tts_${reason}` : "web_tts_end");
      }
      if (state.voiceRouter) {
        state.voiceRouter.syncVoiceCallConnection("web_tts_end");
      }
    };
    if (immediateRelease) {
      state.demoEchoGuardUntil = 0;
      if (state.voiceRouter) state.voiceRouter.endDemoSpeak(120);
      releaseNow();
    } else {
      const tailMs = state.voiceRouter && state.voiceRouter.active ? 240 : 180;
      state.demoEchoGuardUntil = Date.now() + tailMs + 60;
      if (state.voiceRouter) state.voiceRouter.endDemoSpeak(tailMs);
      state.demoUnduckTimer = setTimeout(() => {
        state.demoUnduckTimer = null;
        releaseNow();
      }, tailMs);
    }
    if (state.supaiSdk) {
      state.supaiSdk.reportLocalSpeechEnd(localSpeech);
    }
    scheduleStateReport(true);
    console.info("[kids-island][audio-arbiter] local speech end", {
      reason,
      interrupted: !!(meta && meta.interrupted),
      lastTextLen: localSpeech && localSpeech.lastSpokenText ? localSpeech.lastSpokenText.length : 0,
    });
  }
}

function handleUserDemoSpeak(data) {
  if (!state.subtitle) return;
  const text = String((data && data.text) || "").trim().slice(0, 140);
  if (!text) return;
  const isAuto = !!(data && data.auto);
  const userInitiated = isAuto
    ? false
    : (data && data.userInitiated !== undefined ? !!data.userInitiated : true);
  const essentialPrompt = !!(data && data.essentialPrompt);
  // 开口答题单通道收音活跃期（speak_quest）：自动切题提示让路给孩子开口，不打断本地 ASR；点击「听波波示范」正常放行
  if (isAuto && !userInitiated && !essentialPrompt && state.voiceRouter && state.voiceRouter.active) {
    return;
  }
  const blindActive = !!(
    (data && data.keepSubtitle)
    || (state.blindMode && state.blindMode.active)
  );
  // 模板自动播报保持底部主字幕不被短词覆盖，同时非盲听场景仍向 AI 同步真实 localSpeech.currentText
  const keepSubtitle = blindActive || isAuto;
  const lang = typeof (data && data.lang) === "string" && data.lang.trim() ? data.lang.trim().slice(0, 16) : "zh-CN";
  state.subtitle.speakUserDemo(
    { text, mood: "happy", lang },
    {
      lang,
      userInitiated,
      essentialPrompt,
      keepSubtitle,
      redactSpeech: blindActive,
    }
  );
}

function postWrongSignal(data) {
  if (!state.profile) return;
  const meta = state.currentLesson || {};
  const payload = {
    event: "stage.wrong",
    lesson_id: data.lesson_id || meta.id || "adhoc",
    consecutive_wrong: clamp(Math.round(Number(data.consecutive_wrong) || 0), 0, 99),
    selected: data.selected === undefined ? null : data.selected,
    expected: data.expected === undefined ? null : data.expected,
    client_id: state.bridge ? state.bridge.getClientId() : null,
    snapshot: state.bridge ? state.bridge.buildSnapshot() : null,
    recent_actions: state.bridge ? state.bridge.recentActions.slice(-3) : null,
  };
  if (state.bridge) {
    state.bridge.pushAction("stage_wrong", { lesson_id: payload.lesson_id, consecutive_wrong: payload.consecutive_wrong });
  }
  state.api.post(`/api/profiles/${state.profile.id}/events`, payload).then((resp) => {
    if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) pollStageEvents();
  }).catch((e) => {
    console.warn("[kids-island] stage.wrong report failed", e && e.message);
  });
}

function resolveCurrentGameName(explicitName = "") {
  const cleanExplicit = typeof explicitName === "string" ? explicitName.trim() : "";
  if (cleanExplicit) return cleanExplicit.slice(0, 60);
  const meta = state.currentLesson || {};
  if (meta.title && meta.title !== "AI 现场改题") return String(meta.title).slice(0, 60);
  const st = state.stage ? state.stage.getState() : {};
  if (st.caption) return String(st.caption).slice(0, 60);
  if (state.htmlSummary && state.htmlSummary.title) return String(state.htmlSummary.title).slice(0, 60);
  if (state.stage && state.stage.iframe) {
    const ftitle = (state.stage.iframe.getAttribute("title") || "").trim();
    if (ftitle && ftitle !== "互动小舞台" && ftitle !== "互动小游戏") return ftitle.slice(0, 60);
  }
  if (meta.title) return String(meta.title).slice(0, 60);
  return st.kind === "html" ? "AI 现场小游戏" : "互动小游戏";
}

async function handleSandboxGameMessage(ev, raw) {
  const srcWin = ev.source;
  const loaded = await ensureGameFinishBridge();
  if (!loaded || !state.gameFinish) return;
  if (!state.stage || !state.stage.isActiveFrame(srcWin)) {
    state.gameFinish.recordRejection("source_mismatch", `sourceNull=${srcWin == null}`);
    return;
  }
  const checked = loaded.mod.validateGameMessage(raw, { expectedNonce: state.stage.getStageNonce() });
  if (!checked.ok) {
    state.gameFinish.recordRejection(checked.reason, raw && raw.type ? String(raw.type) : "");
    return;
  }
  const st = state.stage.getState();
  if (state.bridge) state.bridge.touchActivity();
  if (checked.kind === "game_progress") {
    state.gameFinish.handleProgress(checked.data, {
      stageToken: st.token,
      fallbackGameName: resolveCurrentGameName(""),
    });
    return;
  }
  if (checked.kind === "game_finished") {
    const meta = state.currentLesson || {};
    const isHtmlSandbox = st.kind === "html" && (!meta.id || meta.template === "ai_remix_html");
    const d = checked.data;
    if (isHtmlSandbox && state.profile) {
      const hostDur = state.gameSession.startedAt > 0
        ? Math.max(0, Math.round((Date.now() - state.gameSession.startedAt) / 1000))
        : (d.duration_sec || 0);
      const qTotal = d.total_count ?? d.attempts ?? d.correct_count ?? 0;
      const cTotal = d.correct_count ?? (d.cleared ? qTotal : 0);
      state.api.post(`/api/profiles/${state.profile.id}/game-sessions/finish`, {
        session_id: state.gameSession.sessionId || null,
        game_name: resolveCurrentGameName(d.game_name),
        lesson_id: d.lesson_id || meta.id || "",
        domain: meta.domain || "math",
        cleared: !!d.cleared,
        score: d.score,
        valid_questions: Number(qTotal) || 0,
        correct_count: Number(cTotal) || 0,
        wrong_count: Number(d.wrong_count) || 0,
        host_duration_sec: hostDur,
        evidence: { source: "postMessage:game_finished", run_id: d.run_id || "" },
      }).then((res) => {
        if (res && res.session && res.session.session_id) {
          state.gameSession.sessionId = res.session.session_id;
        }
      }).catch(() => {});
    }
    state.gameFinish.notifyFinish({
      sourceType: isHtmlSandbox ? "html_sandbox" : "builtin",
      gameName: resolveCurrentGameName(d.game_name),
      lessonId: d.lesson_id || meta.id || "",
      template: st.template || (isHtmlSandbox ? "html_sandbox" : (meta.template || null)),
      stageToken: st.token,
      runId: d.run_id || "",
      cleared: d.cleared,
      reason: d.reason,
      score: d.score,
      stars: d.stars,
      totalStars: state.profile ? state.profile.stars : null,
      correctCount: d.correct_count,
      totalCount: d.total_count,
      attempts: d.attempts,
      wrongCount: d.wrong_count,
      hintsUsed: d.hints_used,
      durationSec: d.duration_sec,
      note: d.note || "",
    });
  }
}

async function submitLessonResult(data) {
  if (!state.profile) return;
  const st = state.stage.getState();
  const token = st.token;
  if (state.resultInFlight || state.lastSubmittedToken === token) {
    if (state.gameFinish) state.gameFinish.dedupedCount += 1;
    console.info("[kids-island] lesson.result ignored (duplicate/in-flight)", { token, inFlight: state.resultInFlight, lastToken: state.lastSubmittedToken });
    return;
  }
  state.resultInFlight = true;
  state.lastSubmittedToken = token;
  const meta = state.currentLesson || {};
  const isRemix = data.template === "ai_remix_html" || String(data.lesson_id || "").startsWith("remix-") || (!meta.id && meta.template === "ai_remix_html");
  const isHtmlSandbox = isRemix || (st.kind === "html" && !meta.id);
  const gs = state.gameSession;
  const payload = {
    // 封堵 remix-${Date.now()} 无限刷星漏洞：自定义/改写游戏不再凭时间戳伪造新 lesson_id 直刷星星，统一由后端标记 ai_custom_game 默认 0 分
    lesson_id: isRemix ? (meta.id || "ai-custom-html") : (meta.id || data.lesson_id || "adhoc-lesson"),
    pack_id: isRemix ? null : (meta.id ? (meta.pack_id || (state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : ""))) : ""),
    domain: isRemix ? (data.domain || "math") : (meta.domain || data.domain || "math"),
    template: isRemix ? (data.template || "ai_remix_html") : (meta.template || meta.kind || "template"),
    score: clamp(Math.round(Number(data.score) || 0), 0, 100),
    attempts: clamp(Math.round(Number(data.attempts) || 1), 0, 1000),
    wrong_count: clamp(Math.round(Number(data.wrong_count) || 0), 0, 1000),
    hints_used: clamp(Math.round(Number(data.hints_used) || 0), 0, 1000),
    duration_sec: clamp(Math.round(Number(data.duration_sec) || 1), 0, 10800),
    wrong_details: Array.isArray(data.wrong_details) ? data.wrong_details.slice(0, 50) : [],
    game_session_id: gs.sessionId || null,
    play_mode: gs.playMode || "normal",
    tainted_by_ai: !!(gs.taintedByAi || isHtmlSandbox),
    taint_reason: gs.taintReason || (isHtmlSandbox ? "ai_custom_game" : null),
  };
  if (Array.isArray(data.learned_chars)) payload.learned_chars = data.learned_chars.slice(0, 64);
  if (state.bridge) state.bridge.pushAction("lesson_result", { lesson_id: payload.lesson_id, score: payload.score });
  try {
    const resp = await state.api.post(`/api/profiles/${state.profile.id}/lesson-result`, payload);
    const prevUnlocked = new Set(state.unlocked);
    const backendNew = (resp.new_outfits || []).map((o) => (typeof o === "string" ? o : o.id)).filter(Boolean);
    state.profile.stars = resp.total_stars;
    const owned = new Set(state.profile.unlocked_outfits || []);
    for (const id of backendNew) owned.add(id);
    state.profile.unlocked_outfits = Array.from(owned);
    if (resp.daily_limit != null) {
      state.starQuota = {
        daily_earned: Number(resp.daily_earned) || 0,
        daily_limit: Number(resp.daily_limit) || 15,
        ai_daily_earned: Number(resp.ai_daily_earned) || 0,
        ai_daily_limit: Number(resp.ai_daily_limit) || 8,
      };
    }
    refreshUnlocked();
    if (!state.selectedOutfit && state.unlocked.has("dino_hat")) state.selectedOutfit = "dino_hat";
    updateHeader();
    applyOutfit();
    const newlyVisible = backendNew.filter((id) => !prevUnlocked.has(id) && state.outfits.some((o) => o.id === id));
    if (resp.play_mode === "demo" || resp.decision_status === "skipped_demo_mode") {
      renderStageTaintBadge({ showRetry: true, customText: "波波示范完成啦 · 本局不计星" });
      toast("波波示范完成啦！点「轮到我来试试！」自己闯关赢星星吧", 2600);
    } else if (resp.tainted_by_ai && Number(resp.stars_awarded || 0) === 0) {
      if (resp.decision_status === "default_zero_js_injected") {
        renderStageTaintBadge({ showRetry: true, customText: "本局含 JS 注入 · 默认 0 颗星" });
        toast("本局含协助注入，默认不计星", 2200);
      } else {
        toast("小游戏完成啦！波波正在看看你的表现～", 1800);
      }
    } else {
      state.rewards.celebrate({
        stars: resp.stars,
        starsAwarded: resp.stars_awarded,
        totalStars: resp.total_stars,
        newOutfits: newlyVisible,
        stageRect: dom.stageView.getBoundingClientRect(),
      });
      if (newlyVisible.length) {
        const names = newlyVisible.map((id) => outfitName(id)).join("、");
        toast(`解锁新配饰：${names}！去换装间看看吧`, 2600);
      } else if (resp.decision_status === "capped_daily") {
        toast("今天的星星罐子已经装满啦，继续开心玩吧！", 2400);
      } else if (resp.first_clear) {
        toast(`闯关成功！获得 ${resp.stars_awarded} 颗星星`, 1700);
      }
    }
    if (!state.gameFinish) await ensureGameFinishBridge();
    if (state.gameFinish) {
      const totalCount = data.total_count ?? data.rounds ?? data.keywords_total ?? null;
      const correctCount = data.correct_count != null
        ? data.correct_count
        : Math.max(0, payload.attempts - payload.wrong_count);
      state.gameFinish.notifyFinish({
        sourceType: isHtmlSandbox ? "html_sandbox" : "builtin",
        gameName: resolveCurrentGameName(data.game_name || data.title || ""),
        lessonId: payload.lesson_id,
        template: payload.template,
        stageToken: token,
        runId: typeof data.run_id === "string" ? data.run_id : "",
        cleared: data.cleared !== false,
        reason: typeof data.reason === "string" ? data.reason : "cleared",
        score: payload.score,
        stars: resp.stars,
        totalStars: resp.total_stars,
        correctCount,
        totalCount,
        attempts: payload.attempts,
        wrongCount: payload.wrong_count,
        hintsUsed: payload.hints_used,
        durationSec: payload.duration_sec,
        note: typeof data.ending === "string" && data.ending ? `结局:${data.ending}` : "",
      });
    }
    if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) pollStageEvents();
    loadProgress();
    if (payload.pack_id === "hanzi-curriculum" || String(payload.lesson_id || "").startsWith("hanzi-")) {
      state.hanziIndex = null;
      state.hanziGradeCache.clear();
    }
  } catch (e) {
    console.error("[kids-island] lesson-result failed", e);
    state.lastSubmittedToken = null;
    toast("没记住这次成绩，我们再试一次吧", 2200);
  } finally {
    state.resultInFlight = false;
  }
}

/* ---------- 选课抽屉 ---------- */
function renderStarsRow(best) {
  const row = h("span", { class: "star-row", "aria-hidden": "true" });
  for (let i = 0; i < 3; i++) {
    const tpl = document.createElement("template");
    tpl.innerHTML = starSvg(i < best ? "on" : "off");
    row.appendChild(tpl.content.firstElementChild);
  }
  return row;
}

async function ensureHanziIndexLoaded({ force = false } = {}) {
  if (!force && state.hanziIndex) return state.hanziIndex;
  const pidQ = state.profile ? `?profile_id=${encodeURIComponent(state.profile.id)}` : "";
  const data = await state.api.get(`/api/hanzi/index${pidQ}`, {}, { cache: "default" });
  state.hanziIndexFetchCount += 1;
  state.hanziIndex = data;
  return data;
}

async function ensureHanziGradeLoaded(gradeId, { force = false } = {}) {
  const gid = gradeId || state.selectedHanziGrade || "kindergarten";
  if (!force && state.hanziGradeCache.has(gid)) {
    state.hanziGradeCacheHits += 1;
    return state.hanziGradeCache.get(gid);
  }
  const pidQ = state.profile ? `?profile_id=${encodeURIComponent(state.profile.id)}` : "";
  const data = await state.api.get(`/api/hanzi/grades/${encodeURIComponent(gid)}${pidQ}`, {}, { cache: "default" });
  state.hanziGradeFetchCount += 1;
  state.hanziGradeCache.set(gid, data);
  return data;
}

async function openHanziGradesView(gradeId = null) {
  state.drawerMode = "hanzi_grades";
  if (gradeId) {
    state.selectedHanziGrade = gradeId;
    state.selectedHanziStage = "";
  }
  state.hanziLoading = true;
  renderLessonControls();
  dom.lessonPackSub.textContent = "正在按需加载分年级识字大纲…";
  dom.lessonList.replaceChildren(h("div", { class: "empty-tip", text: "正在按需加载该年级识字单元…" }));
  try {
    const idx = await ensureHanziIndexLoaded();
    const validGrade = (idx.grades || []).find((g) => g.grade_id === state.selectedHanziGrade) || (idx.grades || [])[0];
    if (validGrade) state.selectedHanziGrade = validGrade.grade_id;
    const gradeData = await ensureHanziGradeLoaded(state.selectedHanziGrade);
    if (gradeData && Array.isArray(gradeData.stages) && gradeData.stages.length) {
      if (!gradeData.stages.some((s) => s.stage_id === state.selectedHanziStage)) {
        state.selectedHanziStage = gradeData.stages[0].stage_id;
      }
    }
    state.hanziLoading = false;
    renderLessonDrawer();
    if (dom.lessonList) dom.lessonList.scrollTop = 0;
  } catch (e) {
    state.hanziLoading = false;
    console.warn("[kids-island] load hanzi grades failed", e && e.message);
    dom.lessonPackSub.textContent = "分年级识字大纲加载失败";
    dom.lessonList.replaceChildren(h("div", { class: "empty-tip", text: "识字大纲暂时打不开，请点重试" }));
  }
}

function renderHanziGradesDrawer() {
  renderLessonControls();
  const idx = state.hanziIndex;
  const gData = state.hanziGradeCache.get(state.selectedHanziGrade);
  if (!idx || !gData) {
    dom.lessonPackSub.textContent = "分年级识字大纲 · 按需加载中";
    dom.lessonList.replaceChildren(h("div", { class: "empty-tip", text: "正在加载当前年级识字单元…" }));
    return;
  }
  const activeStage = (gData.stages || []).find((s) => s.stage_id === state.selectedHanziStage) || (gData.stages || [])[0];
  if (!activeStage) {
    dom.lessonList.replaceChildren(h("div", { class: "empty-tip", text: "该年级暂无识字单元" }));
    return;
  }
  const tierTip = activeStage.play_tier === "upper"
    ? "形近字辨析 · 多音字辨音 · 组词填空 · 语境选字"
    : "绘本识字卡 · 听音辨字 · 组词配对 · 开口跟读";
  dom.lessonPackSub.textContent = `幼儿园至五年级全量 ${idx.total_unique_chars || 3000} 大纲字 · 当前：${activeStage.short_name}（${activeStage.char_count}字 / ${activeStage.unit_count}关）`;

  const frag = document.createDocumentFragment();
  const pct = activeStage.unit_count > 0 ? Math.round((activeStage.cleared_units / activeStage.unit_count) * 100) : 0;
  const banner = h("div", { class: "hz-stage-banner", "data-testid": `hz-stage-banner-${activeStage.stage_id}` },
    h("div", { class: "hz-banner-top" },
      h("div", { class: "hz-banner-title" },
        h("strong", { text: activeStage.name }),
        h("span", { class: `hz-tier-pill ${activeStage.play_tier}`, text: activeStage.play_tier === "upper" ? "中高年级进阶玩法" : "低龄启蒙玩法" })
      ),
      h("span", { class: "hz-banner-stat", "data-testid": "hz-stage-stat", text: `已通关 ${activeStage.cleared_units}/${activeStage.unit_count} 关 · 已认 ${activeStage.known_chars}/${activeStage.char_count} 字` })
    ),
    h("div", { class: "hz-banner-sub", text: `玩法：${tierTip} · 会写字 ${activeStage.write_count} · 多音字 ${activeStage.polyphone_count}` }),
    h("div", { class: "hz-progress-track", "aria-label": `本学期进度 ${pct}%` },
      h("i", { style: `width:${clamp(pct, 0, 100)}%` })
    )
  );
  frag.appendChild(banner);

  const grid = h("div", { class: "hz-unit-grid", "data-testid": "hz-unit-grid" });
  for (const u of activeStage.units || []) {
    const key = `hanzi-curriculum/${u.unit_id}`;
    const best = Math.max(Number(u.best_stars || 0), Number((state.progress[key] && state.progress[key].best_stars) || 0));
    const current = state.currentLesson && state.currentLesson.id === u.unit_id && state.stage.getState().kind !== "companion";
    const card = h("button", {
      type: "button",
      class: `lesson-card hz-unit-card${current ? " current" : ""}`,
      "data-testid": `hanzi-unit-${u.unit_id}`,
      "data-unit-id": u.unit_id,
      "data-grade-id": u.grade_id,
      "data-stage-id": u.stage_id,
      "data-play-tier": u.play_tier,
      "aria-label": `${u.title}，共${u.char_count}字`,
    },
      h("div", { class: "hz-unit-head" },
        h("span", { class: "hz-unit-no", text: `第 ${u.unit_no} 关` }),
        h("span", { class: "hz-unit-theme", text: u.theme }),
        h("span", { class: `diff-chip diff-${String(u.difficulty || "L1").toLowerCase()}`, text: u.difficulty || "L1" })
      ),
      h("div", { class: "hz-unit-chars" },
        ...(u.chars || []).map((ch) => h("span", { class: "hanzi-chip", text: ch }))
      ),
      h("div", { class: "hz-unit-foot" },
        h("span", { class: "hz-unit-meta", text: `${u.char_count}字${u.write_count ? ` · 会写${u.write_count}` : ""}${u.polyphone_count ? ` · 多音${u.polyphone_count}` : ""}` }),
        h("span", { class: "lesson-best" }, renderStarsRow(best), h("span", { text: best > 0 ? `${best}星` : "去闯关" }))
      )
    );
    card.addEventListener("click", () => {
      navigateToLesson({
        id: u.unit_id,
        pack_id: "hanzi-curriculum",
        title: u.title,
        domain: "literacy",
        kind: "template",
        template: "hanzi_grade",
        meta: u.meta || null,
      });
    });
    grid.appendChild(card);
  }
  frag.appendChild(grid);
  dom.lessonList.replaceChildren(frag);
}

function renderLessonControls() {
  if (!dom.lessonControls) return;
  if (state.drawerMode !== "hanzi_grades" && !state.catalog) return;
  const frag = document.createDocumentFragment();
  const packs = visiblePacks();
  const switcher = h("div", { class: "pack-switcher", role: "tablist", "aria-label": "切换课程包与识字大纲", "data-testid": "pack-switcher" });
  for (const p of packs) {
    const active = state.drawerMode === "packs" && state.catalog && p.pack_id === state.catalog.pack_id;
    const shortTitle = (p.title || p.pack_id).replace(/^小小AI启蒙岛\s*[·・]\s*/, "");
    const btn = h("button", {
      type: "button",
      role: "tab",
      class: `pack-tab${active ? " active" : ""}`,
      "aria-selected": active ? "true" : "false",
      "data-testid": `pack-tab-${p.pack_id}`,
      "data-pack-id": p.pack_id,
    },
      h("span", { class: "pack-tab-title", text: shortTitle }),
      h("span", { class: "pack-tab-meta", text: `${p.weeks || 0}周 · ${p.lessons || 0}课` })
    );
    btn.addEventListener("click", () => {
      const wasHanzi = state.drawerMode === "hanzi_grades";
      state.drawerMode = "packs";
      if (wasHanzi && state.catalog && p.pack_id === state.catalog.pack_id) {
        state.sfx.play("tap");
        renderLessonDrawer();
      } else {
        switchPack(p.pack_id);
      }
    });
    switcher.appendChild(btn);
  }
  const hzActive = state.drawerMode === "hanzi_grades";
  const hzTab = h("button", {
    type: "button",
    role: "tab",
    class: `pack-tab hz-curriculum-tab${hzActive ? " active" : ""}`,
    "aria-selected": hzActive ? "true" : "false",
    "data-testid": "pack-tab-hanzi-curriculum",
    "data-pack-id": "hanzi-curriculum",
  },
    h("span", { class: "pack-tab-title", text: "分年级识字大纲" }),
    h("span", { class: "pack-tab-meta", text: "幼儿园~五年级 · 3000字" })
  );
  hzTab.addEventListener("click", () => {
    state.sfx.play("tap");
    openHanziGradesView();
  });
  switcher.appendChild(hzTab);
  frag.appendChild(switcher);

  if (state.drawerMode === "hanzi_grades") {
    const idx = state.hanziIndex;
    if (idx && Array.isArray(idx.grades) && idx.grades.length) {
      const gRow = h("div", { class: "filter-row hz-grade-row", role: "tablist", "aria-label": "选择年级", "data-testid": "hanzi-grade-switcher" });
      for (const g of idx.grades) {
        const active = g.grade_id === state.selectedHanziGrade;
        const gBtn = h("button", {
          type: "button",
          role: "tab",
          class: `filter-pill hz-grade-pill${active ? " active" : ""}`,
          "aria-selected": active ? "true" : "false",
          "data-testid": `hanzi-grade-${g.grade_id}`,
          "data-grade-id": g.grade_id,
          text: `${g.grade_name} (${g.total_chars}字)`,
        });
        gBtn.addEventListener("click", () => {
          state.sfx.play("tap");
          openHanziGradesView(g.grade_id);
        });
        gRow.appendChild(gBtn);
      }
      frag.appendChild(gRow);

      const gData = state.hanziGradeCache.get(state.selectedHanziGrade);
      if (gData && Array.isArray(gData.stages) && gData.stages.length > 1) {
        const sRow = h("div", { class: "filter-row hz-stage-row", role: "group", "aria-label": "选择学期与分级", "data-testid": "hanzi-stage-switcher" });
        for (const st of gData.stages) {
          const active = st.stage_id === state.selectedHanziStage;
          const sBtn = h("button", {
            type: "button",
            class: `filter-pill week-pill${active ? " active" : ""}`,
            "data-testid": `hanzi-stage-${st.stage_id}`,
            "data-stage-id": st.stage_id,
            text: `${st.term} · ${st.char_count}字 (${st.unit_count}关)`,
          });
          sBtn.addEventListener("click", () => {
            state.selectedHanziStage = st.stage_id;
            state.sfx.play("tap");
            renderHanziGradesDrawer();
          });
          sRow.appendChild(sBtn);
        }
        frag.appendChild(sRow);
      }
    }
    dom.lessonControls.replaceChildren(frag);
    return;
  }

  const domains = state.catalog.domains || [];
  if (domains.length > 1) {
    const domRow = h("div", { class: "filter-row", role: "group", "aria-label": "按领域筛选", "data-testid": "domain-filters" });
    const allBtn = h("button", {
      type: "button",
      class: `filter-pill${state.selectedDomain === "all" ? " active" : ""}`,
      "data-testid": "filter-domain-all",
      text: "全部领域",
    });
    allBtn.addEventListener("click", () => {
      state.selectedDomain = "all";
      state.sfx.play("tap");
      renderLessonDrawer();
    });
    domRow.appendChild(allBtn);
    for (const d of domains) {
      const active = state.selectedDomain === d.id;
      const btn = h("button", {
        type: "button",
        class: `filter-pill${active ? " active" : ""}`,
        "data-domain": d.id,
        "data-testid": `filter-domain-${d.id}`,
        text: d.name || d.id,
      });
      btn.addEventListener("click", () => {
        state.selectedDomain = d.id;
        state.sfx.play("tap");
        renderLessonDrawer();
      });
      domRow.appendChild(btn);
    }
    frag.appendChild(domRow);
  }

  const weeks = state.catalog.weeks || [];
  if (weeks.length > 2) {
    const weekRow = h("div", { class: "filter-row week-filter-row", role: "group", "aria-label": "按周次筛选", "data-testid": "week-filters" });
    const allW = h("button", {
      type: "button",
      class: `filter-pill week-pill${state.selectedWeek === "all" ? " active" : ""}`,
      "data-testid": "filter-week-all",
      text: "全部周次",
    });
    allW.addEventListener("click", () => {
      state.selectedWeek = "all";
      state.sfx.play("tap");
      renderLessonDrawer();
    });
    weekRow.appendChild(allW);
    for (const w of weeks) {
      const wKey = String(w.week);
      const active = state.selectedWeek === wKey;
      const label = w.stage ? `第${w.week}周 ${w.stage}` : `第${w.week}周`;
      const btn = h("button", {
        type: "button",
        class: `filter-pill week-pill${active ? " active" : ""}`,
        "data-week": wKey,
        "data-testid": `filter-week-${w.week}`,
        text: label,
      });
      btn.addEventListener("click", () => {
        state.selectedWeek = wKey;
        state.sfx.play("tap");
        renderLessonDrawer();
      });
      weekRow.appendChild(btn);
    }
    frag.appendChild(weekRow);
  }

  dom.lessonControls.replaceChildren(frag);
}

function renderLessonDrawer() {
  if (state.drawerMode === "hanzi_grades") {
    renderHanziGradesDrawer();
    return;
  }
  if (!state.catalog) return;
  renderLessonControls();
  const totalLessons = (state.catalog.weeks || []).reduce((acc, w) => acc + (w.lessons || []).length, 0);
  dom.lessonPackSub.textContent = `${state.catalog.title || "课程目录"} · 共 ${totalLessons} 课，点一下就能开始`;
  const frag = document.createDocumentFragment();
  let shownCount = 0;
  for (const week of state.catalog.weeks || []) {
    if (state.selectedWeek !== "all" && String(week.week) !== state.selectedWeek) continue;
    const filteredLessons = (week.lessons || []).filter((l) => state.selectedDomain === "all" || l.domain === state.selectedDomain);
    if (!filteredLessons.length) continue;

    const block = h("div", { class: "week-block", "data-testid": `week-block-${week.week}` });
    const head = h("div", { class: "week-head" },
      week.stage ? h("span", { class: `stage-badge stage-${String(week.stage).toLowerCase()}`, text: week.stage }) : null,
      h("span", { class: "week-head-title", text: week.title || `第 ${week.week} 周` })
    );
    block.append(head);

    if (Array.isArray(week.hanzi) && week.hanzi.length) {
      block.append(h("div", { class: "week-hanzi-bar", "data-testid": `week-hanzi-${week.week}` },
        h("span", { class: "week-hanzi-label", text: "本周新字：" }),
        ...week.hanzi.slice(0, 12).map((ch) => h("span", { class: "hanzi-chip", text: ch }))
      ));
    }

    if (Array.isArray(week.parent_tips) && week.parent_tips.length) {
      const tipsDetails = h("details", { class: "parent-tip-card", "data-testid": `parent-tips-w${week.week}` },
        h("summary", { class: "parent-tip-summary", text: `每日亲子 1 分钟延伸卡（${week.parent_tips.length} 条）` }),
        h("ul", { class: "parent-tip-list" },
          ...week.parent_tips.map((pt) => h("li", null,
            h("strong", { text: `${pt.day || ""}${pt.activity ? "·" + pt.activity : ""}：` }),
            h("span", { text: pt.tip || "" })
          ))
        )
      );
      block.append(tipsDetails);
    }

    for (const l of filteredLessons) {
      shownCount += 1;
      const key = `${state.catalog.pack_id}/${l.id}`;
      const best = (state.progress[key] && state.progress[key].best_stars) || 0;
      const current = state.currentLesson && state.currentLesson.id === l.id && state.stage.getState().kind !== "companion";
      const meta = l.meta && typeof l.meta === "object" ? l.meta : null;
      const kpIds = meta && Array.isArray(meta.knowledge_points) ? meta.knowledge_points : [];
      const kpNames = meta && Array.isArray(meta.knowledge_point_names) && meta.knowledge_point_names.length
        ? meta.knowledge_point_names
        : kpIds;
      const diff = meta && meta.difficulty ? meta.difficulty : "";
      const metaRowKids = [
        h("span", { class: "kind-chip", "data-kind": l.kind, text: kindLabel(l.kind) }),
        h("span", { text: (meta && meta.category_name) || domainName(l.domain) }),
      ];
      if (diff) {
        metaRowKids.push(h("span", { class: `diff-chip diff-${diff.toLowerCase()}`, text: diff }));
      }
      if (kpIds.length) {
        metaRowKids.push(h("span", {
          class: "kp-chip",
          "data-testid": `lesson-kp-${l.id}`,
          title: `知识点：${kpNames.join("、")}`,
          text: `${kpIds.length}个知识点`,
        }));
      }
      const btn = h("button", {
        type: "button",
        class: `lesson-card${current ? " current" : ""}`,
        "data-testid": `lesson-${l.id}`,
        "data-kind": l.kind,
        "data-domain": l.domain,
        "data-lesson-id": l.id,
        "data-category": (meta && meta.category) || "",
        "data-difficulty": diff,
        "data-kp-count": String(kpIds.length),
        title: kpNames.length ? `${l.title} · 知识点：${kpNames.join("、")}` : (l.title || l.id),
        "aria-label": `${l.title}（${kindLabel(l.kind)}${kpIds.length ? `，含${kpIds.length}个知识点` : ""}）`,
      },
        h("span", { class: "lesson-icon", "data-domain": l.domain, html: kindIcon(l.kind) }),
        h("span", { class: "lesson-info" },
          h("span", { class: "lesson-title", text: l.title || l.id }),
          h("span", { class: "lesson-meta" }, ...metaRowKids)
        ),
        h("span", { class: "lesson-best" },
          renderStarsRow(best),
          h("span", { text: best > 0 ? `最佳 ${best} 星` : "还没玩过" })
        )
      );
      btn.addEventListener("click", () => navigateToLesson(l));
      block.appendChild(btn);
    }
    frag.appendChild(block);
  }
  if (!shownCount) {
    frag.appendChild(h("div", { class: "empty-tip", "data-testid": "lesson-empty", text: "当前筛选下暂时没有课程，换个周次或领域看看吧～" }));
  }
  dom.lessonList.replaceChildren(frag);
}

async function refreshPacksSilently() {
  if (Date.now() - state.packsFetchedAt < 60000 && state.packs.length > 0) return;
  try {
    const courses = await state.api.get("/api/courses");
    state.packsFetchedAt = Date.now();
    const next = courses.packs || [];
    const oldSig = (state.packs || []).map((p) => `${p.pack_id}:${p.lessons}`).join(",");
    const newSig = next.map((p) => `${p.pack_id}:${p.lessons}`).join(",");
    if (oldSig !== newSig) {
      state.packs = next;
      state.catalogCache.clear();
      if (state.openLayer === "lessons-layer") renderLessonControls();
    }
  } catch (e) { /* ignore */ }
}

async function openLessonDrawer() {
  // 课程目录按需首次拉取并缓存；就绪后再展开抽屉，避免出现空列表闪烁或瞬间点击未渲染完成
  state.sfx.play("open");
  if (!state.catalog) {
    try {
      await ensureCatalogLoaded();
    } catch (e) {
      showLayer("lessons-layer");
      dom.lessonPackSub.textContent = "课程目录加载失败";
      dom.lessonList.replaceChildren(h("div", { class: "empty-tip", text: "课程目录暂时打不开，请再点一次试试" }));
      return;
    }
  }
  if (state.drawerMode === "hanzi_grades" && (!state.hanziIndex || !state.hanziGradeCache.has(state.selectedHanziGrade))) {
    showLayer("lessons-layer");
    await openHanziGradesView(state.selectedHanziGrade);
  } else {
    renderLessonDrawer();
    showLayer("lessons-layer");
  }
  loadProgress();
  refreshPacksSilently();
}

async function navigateToLesson(lesson) {
  if (!lesson || !state.profile) return;
  if (!guardAction(`nav:${lesson.id}`, 280)) return;
  if (state.stage) {
    state.stage.showLoading(lesson.kind === "template" ? "小游戏正在打开…" : "小舞台正在打开…");
  }
  closeLayer("lessons-layer");
  closeLayer("parent-layer");
  state.sfx.play("tap");
  state.pendingLessonMeta = lesson;
  const reqPackId = lesson.pack_id || (state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : null));
  try {
    const resp = await state.api.post("/api/stage/navigate", {
      profile_id: state.profile.id,
      lesson_id: lesson.id,
      pack_id: reqPackId,
      client_id: state.bridge ? state.bridge.getClientId() : null,
    });
    if (resp.warnings && resp.warnings.length) console.info("[kids-island] navigate warnings", resp.warnings);
    if (resp.game_session) {
      setGameSessionState({
        sessionId: resp.game_session.session_id,
        sourceType: resp.game_session.source_type || "builtin",
        playMode: resp.game_session.play_mode || "normal",
        taintedByAi: !!resp.game_session.tainted_by_ai,
        taintReason: resp.game_session.taint_reason || "",
        jsInjected: !!resp.game_session.js_injected,
        startedAt: Date.now(),
      });
    } else {
      setGameSessionState({ sessionId: null, sourceType: "builtin", playMode: "normal", taintedByAi: false, taintReason: "", jsInjected: false, startedAt: Date.now() });
    }
    const id = Array.isArray(resp.event_ids) && resp.event_ids.length ? resp.event_ids[0] : null;
    if (resp.command) applyCommand(resp.command, id, { ...lesson, pack_id: (resp.lesson && resp.lesson.pack_id) || reqPackId });
    if (state.pendingLessonMeta === lesson) state.pendingLessonMeta = null;
  } catch (e) {
    state.pendingLessonMeta = null;
    console.error("[kids-island] navigate failed", e);
    toast("舞台暂时打不开，再试一次吧", 2000);
    state.sfx.play("wrong");
  }
}

/* ---------- 换装间 ---------- */
function openDressPanel() {
  showLayer("dress-layer");
  state.sfx.play("open");
  renderDressPanel();
  refreshProfile();
}

function renderDressPanel() {
  if (!state.profile) return;
  refreshUnlocked();
  dom.dressStarCount.textContent = String(state.profile.stars || 0);
  if (!state.dressBobo) {
    state.dressBobo = new BoboView(dom.dressPreview, { outfit: state.selectedOutfit, baseState: "idle" });
  } else {
    state.dressBobo.setOutfit(state.selectedOutfit);
  }
  dom.dressCurrent.textContent = `现在戴着：${state.selectedOutfit ? outfitName(state.selectedOutfit) : "没有配饰"}`;
  dom.dressCurrent.dataset.outfit = state.selectedOutfit || "none";
  const options = [{ id: null, name: "不戴配饰", stars_required: 0 }].concat(
    [...state.outfits].sort((a, b) => Number(a.stars_required) - Number(b.stars_required))
  );
  const frag = document.createDocumentFragment();
  for (const o of options) {
    const isNone = !o.id;
    const unlocked = isNone || state.unlocked.has(o.id) || Number(o.stars_required) <= Number(state.profile.stars || 0);
    const equipped = state.selectedOutfit === (isNone ? null : o.id);
    const need = Math.max(0, Number(o.stars_required || 0) - Number(state.profile.stars || 0));
    const stateText = isNone ? (equipped ? "已脱下" : "不戴") : (!unlocked ? `还差 ${need} 颗星` : (equipped ? "已穿戴" : "穿上"));
    const btn = h("button", {
      type: "button",
      class: `outfit-card${equipped ? " equipped" : ""}`,
      "data-testid": `outfit-${isNone ? "none" : o.id}`,
      "data-outfit-id": isNone ? "none" : o.id,
      "data-unlocked": unlocked ? "true" : "false",
      "data-equipped": equipped ? "true" : "false",
      disabled: !unlocked,
      "aria-label": `${isNone ? "不戴配饰" : (o.name || outfitName(o.id))}，${stateText}`,
    },
      h("span", { class: "outfit-thumb", html: outfitIcon(isNone ? "none" : o.id) }),
      h("span", { class: "outfit-info" },
        h("span", { class: "outfit-name", text: isNone ? "不戴配饰" : (o.name || outfitName(o.id)) }),
        h("span", { class: "outfit-req", text: isNone ? "轻松自在一整天" : `需要 ${o.stars_required} 颗星星` })
      ),
      h("span", { class: "outfit-state", text: stateText })
    );
    btn.addEventListener("click", () => {
      if (!unlocked) return;
      state.selectedOutfit = isNone ? null : o.id;
      persistOutfit();
      applyOutfit();
      state.sfx.play("tap");
      renderDressPanel();
      toast(isNone ? "波波把配饰收好啦" : `波波戴上了${o.name || outfitName(o.id)}！`, 1400);
    });
    frag.appendChild(btn);
  }
  dom.outfitList.replaceChildren(frag);
}

/* ---------- 家长算术锁与看板 ---------- */
async function openParentEntry() {
  if (state.parentToken && Date.now() < state.parentTokenExp) {
    openParentPanel();
    return;
  }
  state.parentToken = null;
  await openParentLock();
}

async function openParentLock() {
  showLayer("parent-lock-layer");
  closeLayer("parent-layer");
  state.sfx.play("open");
  dom.parentQuestion.textContent = "正在出题…";
  dom.parentQuestion.dataset.challenge = "";
  dom.parentAnswer.value = "";
  dom.parentError.textContent = "";
  state.parentChallenge = null;
  try {
    const ch = await state.api.post("/api/parent/challenge");
    state.parentChallenge = ch;
    dom.parentQuestion.textContent = ch.question || "题目准备中";
    dom.parentQuestion.dataset.challenge = ch.challenge || "";
    setTimeout(() => { try { dom.parentAnswer.focus(); } catch (e) { /* ignore */ } }, 40);
  } catch (e) {
    dom.parentQuestion.textContent = "题目跑丢了";
    dom.parentError.textContent = "网络有点慢，请关掉再试一次";
  }
}

async function submitParentAnswer() {
  const raw = dom.parentAnswer.value.trim();
  const lockSheet = dom.parentQuestion.closest(".lock-sheet");
  if (!/^\d{1,6}$/.test(raw)) {
    dom.parentError.textContent = "请输入数字答案哦";
    shake(lockSheet);
    return;
  }
  if (!state.parentChallenge) {
    dom.parentError.textContent = "题目失效了，请关掉再打开";
    return;
  }
  try {
    const resp = await state.api.post("/api/parent/unlock", {
      challenge: state.parentChallenge.challenge,
      answer: Number(raw),
    });
    state.parentToken = resp.parent_token;
    state.parentTokenExp = Date.now() + (Number(resp.expires_in) || 600) * 1000;
    closeLayer("parent-lock-layer");
    state.sfx.play("unlock");
    openParentPanel();
  } catch (e) {
    dom.parentError.textContent = e && e.status === 403 ? "答案不对哦，再算一算吧" : "连不上小岛，请稍后再试";
    dom.parentAnswer.value = "";
    shake(lockSheet);
    state.sfx.play("wrong");
    setTimeout(() => { try { dom.parentAnswer.focus(); } catch (err) { /* ignore */ } }, 40);
  }
}

function shake(node) {
  if (!node) return;
  node.classList.remove("shake");
  void node.offsetWidth;
  node.classList.add("shake");
}

function buildKeypad() {
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "clear", "0", "ok"];
  for (const key of keys) {
    const label = key === "clear" ? "清空" : key === "ok" ? "确定" : key;
    const btn = h("button", {
      type: "button",
      "data-key": key,
      "data-testid": `keypad-${key}`,
      text: label,
      "aria-label": label,
    });
    btn.addEventListener("click", () => {
      if (key === "clear") {
        dom.parentAnswer.value = "";
        dom.parentError.textContent = "";
        state.sfx.play("tap");
      } else if (key === "ok") {
        submitParentAnswer();
      } else {
        if (dom.parentAnswer.value.length < 4) dom.parentAnswer.value += key;
        dom.parentError.textContent = "";
        state.sfx.play("tap");
      }
    });
    dom.parentKeypad.appendChild(btn);
  }
}

async function openParentPanel() {
  if (!state.parentToken) {
    await openParentLock();
    return;
  }
  showLayer("parent-layer");
  state.sfx.play("open");
  openParentPanel._lastReport = null;
  dom.parentBody.replaceChildren(h("div", { class: "empty-tip", text: "正在读取成长记录…" }));
  await loadParentReport();
}

async function loadParentReport() {
  if (!state.profile || !state.parentToken) return;
  try {
    // 弱网按需拉取：仅当打开家长看板时并发请求轻量覆盖度摘要，首屏绝不加载全量字库/知识点目录
    const [rep, cov] = await Promise.all([
      state.api.get(`/api/parent/profiles/${state.profile.id}/report?parent_token=${encodeURIComponent(state.parentToken)}`, {
        "X-Parent-Token": state.parentToken,
      }),
      state.api.get("/api/knowledge/coverage").catch(() => null),
    ]);
    state.parentReport = rep;
    state.knowledgeCoverage = cov;
    renderParentReport(rep, cov);
  } catch (e) {
    if (e && e.status === 403) {
      state.parentToken = null;
      closeLayer("parent-layer");
      await openParentLock();
    } else {
      dom.parentBody.replaceChildren(h("div", { class: "empty-tip", text: "读取失败，请点右上角「刷新」再试一次" }));
    }
  }
}

function buildKnowledgeCoverageCard(cov) {
  const s = (cov && cov.summary) || {};
  const hz = (cov && cov.hanzi_coverage) || {};
  const card = h("div", { class: "panel-card", "data-testid": "knowledge-coverage-card" },
    h("h3", null,
      "教学大纲与知识点覆盖度",
      h("span", {
        class: "hint-text",
        "data-testid": "coverage-summary-text",
        text: `${s.covered_knowledge_points || 0}/${s.total_knowledge_points || 0}（${s.coverage_pct || 0}%）· ${s.multi_kp_lessons || 0}关含多知识点`,
      })
    )
  );

  const catList = h("div", { class: "domain-list cov-cat-list" });
  for (const c of (cov.by_category || [])) {
    const pct = clamp(Math.round(Number(c.coverage_pct) || 0), 0, 100);
    const zeroCls = pct === 0 ? " cov-zero" : "";
    catList.appendChild(h("div", {
      class: `domain-row cov-row${zeroCls}`,
      "data-testid": `cov-cat-${c.category}`,
      "data-coverage-pct": String(c.coverage_pct || 0),
    },
      h("span", { class: "domain-name", text: c.name || c.category }),
      h("span", { class: "domain-bar" }, h("i", { style: `width:${pct}%` })),
      h("span", { class: "domain-value", text: `${c.covered}/${c.total} (${pct}%)` })
    ));
  }
  card.appendChild(catList);

  const hzStages = hz.stages || [];
  if (hzStages.length) {
    const g15Target = hz.grade1_5_unique_target || hz.all_grades_unique_target || 3000;
    const g15Cov = hz.grade1_5_unique_covered != null ? hz.grade1_5_unique_covered : (hz.grade1_2_unique_covered || 0);
    const g15Pct = hz.grade1_5_coverage_pct != null ? hz.grade1_5_coverage_pct : (hz.grade1_2_coverage_pct || 0);
    card.appendChild(h("div", { class: "cov-subhead" },
      h("span", { text: `权威分阶段识字覆盖（幼儿园~五年级 ${g15Cov}/${g15Target} 字，${g15Pct}%；一二年级 ${hz.grade1_2_unique_covered || 0}/${hz.grade1_2_unique_target || 1600}）` })
    ));
    const hzList = h("div", { class: "cov-hanzi-list", "data-testid": "cov-hanzi-list" });
    for (const st of hzStages) {
      const box = h("div", { class: "cov-hanzi-item", "data-testid": `cov-hanzi-${st.id}` });
      const row = h("div", { class: "cov-hanzi-row" },
        h("span", { class: "cov-hanzi-name", text: st.name }),
        h("span", { class: "cov-hanzi-stat", text: `${st.covered_count}/${st.target_count}（${st.coverage_pct}%）` })
      );
      const hasMissing = Number(st.missing_count || 0) > 0;
      const preview = h("div", { class: "cov-missing-chars", hidden: true, "data-testid": `cov-missing-chars-${st.id}` });
      const closedLabel = hasMissing ? `看缺字(${st.missing_count})` : `看字表(${st.target_count})`;
      const btn = h("button", {
        type: "button",
        class: "cov-missing-btn",
        "data-testid": `btn-load-missing-${st.id}`,
        text: closedLabel,
      });
      btn.addEventListener("click", async () => {
        if (!preview.hidden) {
          preview.hidden = true;
          btn.textContent = closedLabel;
          return;
        }
        preview.hidden = false;
        if (!preview.dataset.loaded) {
          preview.textContent = "按需加载中…";
          try {
            const qStatus = hasMissing ? "missing" : "all";
            const resp = await state.api.get(`/api/knowledge/hanzi?stage=${encodeURIComponent(st.id)}&status=${qStatus}&offset=0&limit=40`);
            const items = resp.items || [];
            const chars = items.map((it) => (it.pinyin ? `${it.char}(${it.pinyin})` : it.char)).join(" ");
            if (hasMissing) {
              const more = st.missing_count > 40 ? ` …等共 ${st.missing_count} 字` : "";
              preview.textContent = chars ? `待补识字（前40字）：${chars}${more}` : "已全部覆盖";
            } else {
              const more = st.target_count > 40 ? ` …等共 ${st.target_count} 字` : "";
              preview.textContent = chars ? `已全覆盖大纲字（前40字）：${chars}${more}` : "已全部覆盖";
            }
            preview.dataset.loaded = "1";
          } catch (e) {
            preview.textContent = "加载失败，请稍后重试";
          }
        }
        btn.textContent = "收起";
      });
      row.appendChild(btn);
      box.appendChild(row);
      box.appendChild(preview);
      hzList.appendChild(box);
    }
    card.appendChild(hzList);
  }

  const uncovered = (cov.gaps && cov.gaps.uncovered) || [];
  if (uncovered.length) {
    const gapList = h("ul", { class: "cov-gap-list" });
    for (const g of uncovered) {
      gapList.appendChild(h("li", null,
        h("strong", { text: g.name }),
        h("span", { class: "muted", text: `（${g.category} · ${g.stage} · ${g.difficulty}）` })
      ));
    }
    card.appendChild(h("details", { class: "cov-gap-details", "data-testid": "cov-gap-details" },
      h("summary", { text: `待补齐知识点缺口清单（共 ${uncovered.length} 项，按需展开）` }),
      gapList
    ));
  }
  return card;
}

function buildWeeklyTrendSvg(weekly) {
  const ns = "http://www.w3.org/2000/svg";
  const w = 520;
  const hgt = 168;
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${hgt}`);
  svg.setAttribute("class", "trend-svg");
  svg.setAttribute("data-testid", "weekly-trend-svg");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "近 4 周学习时长与闯关次数趋势图");

  const padL = 36;
  const padR = 26;
  const padT = 22;
  const padB = 34;
  const plotW = w - padL - padR;
  const plotH = hgt - padT - padB;
  const items = Array.isArray(weekly) && weekly.length ? weekly : [];
  const maxMin = Math.max(5, ...items.map((x) => Number(x.play_minutes) || 0));
  const maxRes = Math.max(2, ...items.map((x) => Number(x.results) || 0));

  // 背景水平网格线
  for (let i = 0; i <= 2; i++) {
    const y = padT + (plotH * i) / 2;
    const ln = document.createElementNS(ns, "line");
    ln.setAttribute("x1", String(padL));
    ln.setAttribute("x2", String(w - padR));
    ln.setAttribute("y1", String(y));
    ln.setAttribute("y2", String(y));
    ln.setAttribute("stroke", "#f0e1c6");
    ln.setAttribute("stroke-dasharray", i === 2 ? "" : "4 4");
    svg.appendChild(ln);
  }

  const count = Math.max(1, items.length);
  const stepX = plotW / count;
  const linePts = [];

  items.forEach((wk, idx) => {
    const cx = padL + stepX * idx + stepX / 2;
    const mins = Number(wk.play_minutes) || 0;
    const resN = Number(wk.results) || 0;
    const barH = Math.max(6, Math.round((mins / maxMin) * (plotH - 10)));
    const barW = Math.min(44, stepX * 0.42);
    const bx = cx - barW / 2;
    const by = padT + plotH - barH;

    const rect = document.createElementNS(ns, "rect");
    rect.setAttribute("x", String(bx));
    rect.setAttribute("y", String(by));
    rect.setAttribute("width", String(barW));
    rect.setAttribute("height", String(barH));
    rect.setAttribute("rx", "8");
    rect.setAttribute("fill", wk.is_current ? "#ff9f43" : "#ffd27a");
    rect.setAttribute("data-testid", `weekly-bar-${wk.iso_week || idx}`);
    svg.appendChild(rect);

    const valTxt = document.createElementNS(ns, "text");
    valTxt.setAttribute("x", String(cx));
    valTxt.setAttribute("y", String(Math.max(14, by - 6)));
    valTxt.setAttribute("text-anchor", "middle");
    valTxt.setAttribute("font-size", "12");
    valTxt.setAttribute("fill", "#8a5a2b");
    valTxt.textContent = `${mins}分`;
    svg.appendChild(valTxt);

    const lblTxt = document.createElementNS(ns, "text");
    lblTxt.setAttribute("x", String(cx));
    lblTxt.setAttribute("y", String(hgt - 10));
    lblTxt.setAttribute("text-anchor", "middle");
    lblTxt.setAttribute("font-size", "12");
    lblTxt.setAttribute("fill", wk.is_current ? "#c9661f" : "#9c7e5b");
    lblTxt.textContent = wk.is_current ? `本周(${wk.week_label})` : (wk.week_label || wk.iso_week || "");
    svg.appendChild(lblTxt);

    const ly = padT + plotH - Math.round((resN / maxRes) * (plotH - 22)) - 8;
    linePts.push([cx, ly, resN, by]);
  });

  if (linePts.length > 1) {
    const poly = document.createElementNS(ns, "polyline");
    poly.setAttribute("fill", "none");
    poly.setAttribute("stroke", "#3f93c4");
    poly.setAttribute("stroke-width", "3");
    poly.setAttribute("stroke-linecap", "round");
    poly.setAttribute("stroke-linejoin", "round");
    poly.setAttribute("points", linePts.map((p) => `${p[0]},${p[1]}`).join(" "));
    svg.appendChild(poly);
  }
  for (const [cx, ly, resN, by] of linePts) {
    const c = document.createElementNS(ns, "circle");
    c.setAttribute("cx", String(cx));
    c.setAttribute("cy", String(ly));
    c.setAttribute("r", "5");
    c.setAttribute("fill", "#ffffff");
    c.setAttribute("stroke", "#3f93c4");
    c.setAttribute("stroke-width", "3");
    svg.appendChild(c);

    // 错开柱顶时长标签，防止 0分 与 0关 在底线附近重叠
    const nearBarLabel = Math.abs(ly - (by - 6)) < 16;
    const rt = document.createElementNS(ns, "text");
    rt.setAttribute("x", String(cx + (nearBarLabel ? 14 : 10)));
    rt.setAttribute("y", String(Math.max(14, nearBarLabel ? ly - 14 : ly - 5)));
    rt.setAttribute("font-size", "11");
    rt.setAttribute("fill", "#276e96");
    rt.textContent = `${resN}关`;
    svg.appendChild(rt);
  }
  return svg;
}

function renderParentReport(rep, cov = state.knowledgeCoverage) {
  if (!rep) return;
  const prof = rep.profile || state.profile;
  const stats = rep.stats || {};
  const summary = stats.summary || {};
  const playtime = rep.playtime || {};
  dom.parentSub.textContent = `${prof.nickname || "小探险家"} · 真实答题数据来自本站数据库`;
  const frag = document.createDocumentFragment();

  const usedMin = Math.round((Number(playtime.used_seconds) || 0) / 6) / 10;
  const limitMin = Math.round((Number(playtime.limit_seconds) || 0) / 60);
  const kpis = [
    ["kpi-stars", String(summary.total_stars != null ? summary.total_stars : (prof.stars || 0)), "总星星"],
    ["kpi-results", String(summary.results != null ? summary.results : 0), "闯关次数"],
    ["kpi-cleared", String(summary.lessons_cleared != null ? summary.lessons_cleared : 0), "已完成课程"],
    ["kpi-hanzi", String(summary.known_hanzi != null ? summary.known_hanzi : 0), "已认汉字"],
    ["kpi-wrong", String(summary.wrong_book_open != null ? summary.wrong_book_open : 0), "待攻克错题"],
    ["kpi-playtime", `${usedMin}/${limitMin}`, "今日游玩（分钟）"],
  ];
  const kpiGrid = h("div", { class: "kpi-grid" });
  for (const [testid, value, label] of kpis) {
    kpiGrid.appendChild(h("div", { class: "kpi", "data-testid": testid },
      h("b", { text: value }),
      h("span", { text: label })
    ));
  }
  frag.appendChild(kpiGrid);

  /* ---------- #714 今日星星罐子与配额卡 ---------- */
  const sq = rep.star_quota || {};
  const scfg = rep.star_settings || {};
  const totEarned = Number(sq.today_total_earned) || 0;
  const totLimit = Number(sq.daily_total_limit || scfg.daily_total_limit || 15);
  const aiEarned = Number(sq.today_ai_earned) || 0;
  const aiLimit = Number(sq.daily_ai_limit ?? scfg.daily_ai_limit ?? 8);
  const blockedCnt = Number(sq.today_blocked_or_decayed_count) || 0;
  const totPct = clamp(totLimit > 0 ? Math.round((totEarned / totLimit) * 100) : 0, 0, 100);
  const aiPct = clamp(aiLimit > 0 ? Math.round((aiEarned / aiLimit) * 100) : 0, 0, 100);
  const quotaCard = h("div", { class: "panel-card", "data-testid": "parent-star-quota" },
    h("h3", null, "今日星星罐子与配额", h("span", { class: "hint-text", text: scfg.ai_award_paused ? "AI 发星已暂停" : "双池硬限额保护中" })),
    h("div", { class: "quota-bars" },
      h("div", { class: "quota-row" },
        h("div", { class: "quota-row-head" },
          h("span", { text: "今日总星星上限" }),
          h("span", { "data-testid": "quota-total-text", text: `${totEarned} / ${totLimit} 颗` })
        ),
        h("div", { class: "quota-bar-track" }, h("div", { class: "quota-bar-fill", style: `width:${totPct}%` }))
      ),
      h("div", { class: "quota-row" },
        h("div", { class: "quota-row-head" },
          h("span", { text: "其中 AI 自主奖励子上限" }),
          h("span", { "data-testid": "quota-ai-text", text: scfg.ai_award_paused ? "已暂停（0 颗）" : `${aiEarned} / ${aiLimit} 颗` })
        ),
        h("div", { class: "quota-bar-track" }, h("div", { class: "quota-bar-fill ai", style: `width:${aiPct}%` }))
      )
    ),
    h("div", { class: "quota-meta-line" },
      h("span", { "data-testid": "quota-blocked-text", text: `今日触发衰减/拦截/演示不计星：${blockedCnt} 次` }),
      h("span", { text: `重复递减：${scfg.repeat_decay_enabled !== false ? "已开启 (100%→50%→0%)" : "已关闭"}` })
    )
  );
  frag.appendChild(quotaCard);

  /* ---------- #714 星星发放审计明细（最近 20 条） ---------- */
  const ledger = Array.isArray(rep.star_ledger) ? rep.star_ledger : [];
  const ledgerCard = h("div", { class: "panel-card", "data-testid": "parent-star-ledger" },
    h("h3", null, "星星发放审计明细", h("span", { class: "hint-text", text: `最近 ${ledger.length} 条` }))
  );
  if (ledger.length) {
    const listEl = h("div", { class: "ledger-list" });
    const srcMap = {
      builtin_lesson: ["内置课", "badge-builtin"],
      ai_custom_game: ["AI 现场游戏", "badge-ai"],
      js_inject_keep_score: ["JS 注入保留", "badge-js"],
      voice_interaction: ["语音突破", "badge-ai"],
      parent_adjust: ["家长微调", "badge-parent"],
    };
    for (const item of ledger) {
      const [srcLabel, srcCls] = srcMap[item.source_type] || [item.source_type || "其他", "badge-decay"];
      const badges = [];
      if (item.source_type === "js_inject_keep_score") {
        badges.push(h("span", {
          class: "ledger-badge badge-js",
          "data-testid": "ledger-js-flag",
          text: "含 JS 注入 · keep_score 保留",
        }));
      } else {
        badges.push(h("span", { class: `ledger-badge ${srcCls}`, text: srcLabel }));
        if (item.js_injected) {
          badges.push(h("span", {
            class: "ledger-badge badge-js",
            "data-testid": "ledger-js-flag",
            text: "含 JS 注入",
          }));
        }
      }
      if (item.play_mode === "demo" || item.decision_status === "skipped_demo_mode" || item.decision_status === "rejected_demo_mode") {
        badges.push(h("span", { class: "ledger-badge badge-demo", text: "演示代玩 · 0星" }));
      }
      if (item.decision_status === "decayed_to_zero") {
        badges.push(h("span", { class: "ledger-badge badge-decay", text: "重复衰减归零" }));
      } else if (item.decision_status === "rejected_ack_mismatch") {
        badges.push(h("span", { class: "ledger-badge badge-js", text: "ack 校验拦截" }));
      } else if (item.decision_status === "rejected_trivial") {
        badges.push(h("span", { class: "ledger-badge badge-decay", text: "反水局拦截" }));
      } else if (item.decision_status === "capped_daily" || item.decision_status === "capped_ai_daily") {
        badges.push(h("span", { class: "ledger-badge badge-decay", text: "已达今日上限" }));
      }
      const deltaNum = Number(item.awarded_stars) || 0;
      const starText = deltaNum > 0 ? `+${deltaNum} ★` : (deltaNum < 0 ? `${deltaNum} ★` : "0 ★");
      listEl.appendChild(h("div", {
        class: `ledger-row${item.js_injected ? " flagged-js" : ""}`,
        "data-testid": `ledger-item-${item.id}`,
        "data-decision": item.decision_status || "",
      },
        h("div", { class: "ledger-top" },
          h("div", { class: "ledger-badges" }, ...badges, h("strong", { text: item.title || item.game_or_lesson_id || "记录" })),
          h("span", { class: `ledger-stars${deltaNum === 0 ? " zero" : ""}`, text: starText })
        ),
        h("div", { class: "ledger-reason", text: item.reason || item.decision_status || "" }),
        h("div", { class: "ledger-time", text: `${item.created_at || item.day || ""}${item.difficulty_tier ? " · " + item.difficulty_tier : ""} · 余额 ${item.balance_after} 颗` })
      ));
    }
    ledgerCard.appendChild(listEl);
  } else {
    ledgerCard.appendChild(h("div", { class: "empty-tip", text: "暂无星星发放审计记录" }));
  }
  frag.appendChild(ledgerCard);

  /* ---------- #714 星星激励规则与家长手动微调 ---------- */
  const starRulesCard = h("div", { class: "panel-card", "data-testid": "parent-star-rules" },
    h("h3", null, "星星激励规则设置", h("span", { class: "hint-text", text: "随时可调上限或一键暂停 AI 发星" }))
  );
  const dailyTotalInput = h("input", {
    type: "number", id: "parent-star-total-limit", min: 5, max: 30, step: 1,
    value: String(totLimit), inputmode: "numeric", "data-testid": "parent-star-total-limit",
  });
  const dailyAiInput = h("input", {
    type: "number", id: "parent-star-ai-limit", min: 0, max: 15, step: 1,
    value: String(aiLimit), inputmode: "numeric", "data-testid": "parent-star-ai-limit",
  });
  const pauseAiCb = h("input", { type: "checkbox", id: "parent-pause-ai", "data-testid": "parent-pause-ai" });
  pauseAiCb.checked = !!scfg.ai_award_paused;
  const decayCb = h("input", { type: "checkbox", id: "parent-decay-enabled", "data-testid": "parent-decay-enabled" });
  decayCb.checked = scfg.repeat_decay_enabled !== false;
  const starRuleStatus = h("span", { class: "save-status", "data-testid": "parent-star-rule-status" });
  const saveStarRuleBtn = h("button", { type: "button", class: "primary-btn", "data-testid": "parent-save-star-rules", text: "保存星星规则" });
  saveStarRuleBtn.addEventListener("click", async () => {
    const dt = Number(dailyTotalInput.value);
    const da = Number(dailyAiInput.value);
    if (!Number.isInteger(dt) || dt < 5 || dt > 30 || !Number.isInteger(da) || da < 0 || da > 15) {
      starRuleStatus.textContent = "总上限需 5~30，AI 子上限需 0~15";
      starRuleStatus.classList.add("err");
      return;
    }
    starRuleStatus.classList.remove("err");
    starRuleStatus.textContent = "保存中…";
    try {
      await state.api.patch(`/api/parent/profiles/${state.profile.id}/star-settings?parent_token=${encodeURIComponent(state.parentToken)}`, {
        daily_total_limit: dt,
        daily_ai_limit: da,
        ai_award_paused: pauseAiCb.checked,
        repeat_decay_enabled: decayCb.checked,
      }, { "X-Parent-Token": state.parentToken });
      starRuleStatus.textContent = `已保存：总上限 ${dt} / AI ${pauseAiCb.checked ? "已暂停" : da}`;
      toast("星星规则已更新", 1600);
      loadParentReport();
    } catch (e) {
      starRuleStatus.textContent = "保存失败，请重试";
      starRuleStatus.classList.add("err");
    }
  });
  const adjDeltaInput = h("input", { type: "number", min: -30, max: 30, value: "1", "data-testid": "parent-adjust-delta", "aria-label": "手动调整星数" });
  const adjReasonInput = h("input", { type: "text", maxlength: 120, placeholder: "填写微调理由（必填，记入审计流水）", "data-testid": "parent-adjust-reason" });
  const adjBtn = h("button", { type: "button", class: "mini-btn", "data-testid": "parent-adjust-btn", text: "微调星星" });
  adjBtn.addEventListener("click", async () => {
    const delta = Number(adjDeltaInput.value);
    const reason = adjReasonInput.value.trim();
    if (!Number.isInteger(delta) || delta === 0 || reason.length < 2) {
      starRuleStatus.textContent = "请填写非零星数与至少 2 字理由";
      starRuleStatus.classList.add("err");
      return;
    }
    try {
      const resp = await state.api.post(`/api/parent/profiles/${state.profile.id}/stars/adjust?parent_token=${encodeURIComponent(state.parentToken)}`, {
        delta, reason,
      }, { "X-Parent-Token": state.parentToken });
      state.profile.stars = resp.total_stars;
      updateHeader();
      adjReasonInput.value = "";
      toast(`已调整 ${delta > 0 ? "+" + delta : delta} 颗星`, 1600);
      loadParentReport();
    } catch (e) {
      starRuleStatus.textContent = "微调失败，请重试";
      starRuleStatus.classList.add("err");
    }
  });
  starRulesCard.appendChild(h("div", { class: "settings-grid" },
    h("div", { class: "field" }, h("label", { for: "parent-star-total-limit", text: "每日总星星上限（5~30 颗）" }), dailyTotalInput),
    h("div", { class: "field" }, h("label", { for: "parent-star-ai-limit", text: "AI 自主发星每日子上限（0~15 颗，设 0 即暂停）" }), dailyAiInput),
    h("label", { class: "checkbox-row" }, pauseAiCb, h("span", { text: "一键暂停 AI 自主发星（仅保留内置课程得星）" })),
    h("label", { class: "checkbox-row" }, decayCb, h("span", { text: "开启同知识点重复游玩衰减（100% → 50% → 0%）" })),
    h("div", { class: "save-row" }, saveStarRuleBtn, starRuleStatus),
    h("div", { class: "inline-adjust-row" }, adjDeltaInput, adjReasonInput, adjBtn)
  ));
  frag.appendChild(starRulesCard);

  /* ---------- #714 孩子细颗粒度学习记忆档案（查看 / 校正 / 回滚） ---------- */
  const mem = rep.learning_memory || {};
  const memSkills = Array.isArray(mem.skills) ? mem.skills : [];
  const memRevs = Array.isArray(mem.revisions) ? mem.revisions : [];
  const memCard = h("div", { class: "panel-card", "data-testid": "parent-learning-memory" },
    h("h3", null, "孩子细颗粒度学习记忆档案", h("span", { class: "hint-text", text: `${mem.file_name || "profile.md"} · v${mem.version || 1}` }))
  );
  const memTabs = [
    ["overview", "总览"],
    ["math", "数学"],
    ["literacy", "识字"],
    ["pinyin", "拼音"],
    ["other", "编程/科普"],
    ["revisions", `快照回滚(${memRevs.length})`],
  ];
  const tabBar = h("div", { class: "memory-tabs" });
  const memContent = h("div", { class: "memory-box", "data-testid": "parent-memory-content" });
  const statusMap = { mastered: "【已熟练】", learning: "【学习中】", needs_review: "【需巩固】", unstarted: "【未接触】" };

  function renderMemTab() {
    const active = state.parentMemoryTab || "overview";
    for (const btn of tabBar.querySelectorAll("button")) {
      btn.classList.toggle("active", btn.dataset.tab === active);
    }
    const box = document.createDocumentFragment();
    if (active === "overview") {
      const ov = (mem.summary && mem.summary.domain_overview) || {};
      for (const [k, label] of [["math", "数学"], ["literacy", "识字"], ["pinyin", "拼音"], ["coding", "编程"], ["science", "科普"]]) {
        box.appendChild(h("div", { class: "list-row" },
          h("span", { text: label }),
          h("span", { class: "muted", text: ov[k] || "尚未记录" })
        ));
      }
      const ms = Array.isArray(mem.milestones) ? mem.milestones : [];
      if (ms.length) {
        for (const m of ms.slice(0, 3)) {
          box.appendChild(h("div", { class: "memory-skill-row" },
            h("div", { class: "memory-skill-main" },
              h("strong", { text: `${m.day || ""} · 【${m.category || "成长"}】` }),
              h("span", { class: "memory-skill-note", text: m.text || "" })
            )
          ));
        }
      }
    } else if (active === "revisions") {
      if (!memRevs.length) {
        box.appendChild(h("div", { class: "empty-tip", text: "暂无历史快照，档案发生更新时会自动备份" }));
      } else {
        for (const rv of memRevs.slice(0, 8)) {
          const rbBtn = h("button", { type: "button", class: "mini-btn", "data-testid": `rollback-rev-${rv.id}`, text: "回滚到此版" });
          rbBtn.addEventListener("click", async () => {
            try {
              await state.api.post(`/api/parent/profiles/${state.profile.id}/learning-memory/rollback?parent_token=${encodeURIComponent(state.parentToken)}`, {
                revision_id: rv.id,
              }, { "X-Parent-Token": state.parentToken });
              toast(`已回滚至 v${rv.version}`, 1800);
              loadParentReport();
            } catch (e) {
              toast("回滚失败，请重试", 1800);
            }
          });
          box.appendChild(h("div", { class: "memory-skill-row" },
            h("div", { class: "memory-skill-main" },
              h("strong", { text: `v${rv.version} · ${rv.summary || rv.actor}` }),
              h("span", { class: "ledger-time", text: rv.created_at || "" })
            ),
            rbBtn
          ));
        }
      }
    } else {
      const doms = active === "other" ? ["coding", "english", "science"] : [active];
      const filtered = memSkills.filter((s) => doms.includes(s.domain));
      if (!filtered.length) {
        box.appendChild(h("div", { class: "empty-tip", text: "该学科暂无细颗粒度记录，可在下方手动添加或等波波互动后写入" }));
      } else {
        for (const s of filtered) {
          const delBtn = h("button", { type: "button", class: "mini-btn", "data-testid": `del-skill-${s.skill_tag}`, text: "删除" });
          delBtn.addEventListener("click", async () => {
            try {
              await state.api.post(`/api/parent/profiles/${state.profile.id}/learning-memory/edit?parent_token=${encodeURIComponent(state.parentToken)}`, {
                ops: [{ op: "delete_skill", domain: s.domain, skill_tag: s.skill_tag }],
                summary: `家长删除知识点 ${s.skill_tag}`,
              }, { "X-Parent-Token": state.parentToken });
              toast("已删除并自动留存快照", 1600);
              loadParentReport();
            } catch (e) {
              toast("删除失败", 1600);
            }
          });
          box.appendChild(h("div", { class: "memory-skill-row", "data-testid": `mem-skill-${s.skill_tag}` },
            h("div", { class: "memory-skill-main" },
              h("strong", { text: `${statusMap[s.status] || s.status} ${s.label || s.skill_tag} (${s.skill_tag})` }),
              h("span", { class: "memory-skill-note", text: s.boundary_note || "—" }),
              s.stuck_point ? h("span", { class: "ledger-time", text: `卡壳点：${s.stuck_point}` }) : null
            ),
            delBtn
          ));
        }
      }
    }
    memContent.replaceChildren(box);
  }

  for (const [tid, label] of memTabs) {
    const b = h("button", { type: "button", class: "memory-tab", "data-tab": tid, "data-testid": `mem-tab-${tid}`, text: label });
    b.addEventListener("click", () => {
      state.parentMemoryTab = tid;
      renderMemTab();
    });
    tabBar.appendChild(b);
  }
  memCard.appendChild(tabBar);
  memCard.appendChild(memContent);
  renderMemTab();

  // 家长快捷校正知识点表单
  const editDom = h("select", { "data-testid": "mem-edit-domain" },
    ...[["math", "数学"], ["literacy", "识字"], ["pinyin", "拼音"], ["coding", "编程"], ["english", "英语"], ["science", "科普"]].map(([v, l]) => h("option", { value: v, text: l }))
  );
  const editStatus = h("select", { "data-testid": "mem-edit-status" },
    ...[["mastered", "已熟练"], ["learning", "学习中"], ["needs_review", "需巩固"], ["unstarted", "未接触"]].map(([v, l]) => h("option", { value: v, text: l }))
  );
  const editTag = h("input", { type: "text", placeholder: "skill_tag（如 add_within_10）", "data-testid": "mem-edit-tag" });
  const editNote = h("input", { type: "text", placeholder: "掌握边界说明（如 10以内加减已熟练）", "data-testid": "mem-edit-note" });
  const editBtn = h("button", { type: "button", class: "mini-btn", "data-testid": "mem-edit-save", text: "保存校正" });
  editBtn.addEventListener("click", async () => {
    const tag = editTag.value.trim().toLowerCase();
    const note = editNote.value.trim();
    if (!/^[a-z0-9][a-z0-9_.-]{1,63}$/.test(tag)) {
      toast("skill_tag 需 2~64 位小写字母/数字/下划线", 2000);
      return;
    }
    try {
      await state.api.post(`/api/parent/profiles/${state.profile.id}/learning-memory/edit?parent_token=${encodeURIComponent(state.parentToken)}`, {
        ops: [{ op: "upsert_skill", domain: editDom.value, skill_tag: tag, status: editStatus.value, boundary_note: note }],
        summary: `家长校正 ${tag}`,
      }, { "X-Parent-Token": state.parentToken });
      editTag.value = "";
      editNote.value = "";
      toast("学习档案已更新并保存快照", 1600);
      loadParentReport();
    } catch (e) {
      toast("校正失败，请检查输入", 1800);
    }
  });
  memCard.appendChild(h("div", { class: "memory-edit-form" },
    h("div", { class: "memory-edit-row" }, editDom, editStatus),
    h("div", { class: "memory-edit-row" }, editTag, editNote, editBtn)
  ));
  frag.appendChild(memCard);

  const domainCard = h("div", { class: "panel-card" },
    h("h3", null, "四大领域正确率", h("span", { class: "hint-text", text: "按答题记录计算" }))
  );
  const domainList = h("div", { class: "domain-list" });
  for (const d of stats.domains || []) {
    const acc = d.accuracy == null ? 0 : Math.round(Number(d.accuracy) * 100);
    const scoreText = d.accuracy == null ? "还没练习" : `${acc}%`;
    const row = h("div", { class: "domain-row", "data-testid": `domain-${d.domain}`, "data-accuracy": d.accuracy == null ? "" : String(d.accuracy) },
      h("span", { class: "domain-name", text: domainName(d.domain) }),
      h("span", { class: "domain-bar" }, h("i", { style: `width:${clamp(acc, 0, 100)}%` })),
      h("span", { class: "domain-value", text: scoreText })
    );
    domainList.appendChild(row);
  }
  domainCard.appendChild(domainList);
  frag.appendChild(domainCard);

  if (cov && cov.summary) {
    frag.appendChild(buildKnowledgeCoverageCard(cov));
  }

  // ① 周度学习趋势图 + 最近 7 天护眼时长（默认同屏双视图，兼容既有 7 日视图并可按 tab 聚焦）
  const weekly = Array.isArray(rep.weekly_trend) ? rep.weekly_trend : [];
  const daily = stats.daily || [];
  const trendCard = h("div", { class: "panel-card", "data-testid": "trend-card" });
  const tabWeekly = h("button", {
    type: "button",
    class: `trend-tab${state.parentTrendMode !== "daily" ? " active" : ""}`,
    "data-testid": "trend-tab-weekly",
    text: "近 4 周趋势",
  });
  const tabDaily = h("button", {
    type: "button",
    class: `trend-tab${state.parentTrendMode === "daily" ? " active" : ""}`,
    "data-testid": "trend-tab-daily",
    text: "最近 7 天",
  });
  tabWeekly.addEventListener("click", () => { state.parentTrendMode = "weekly"; state.sfx.play("tap"); renderParentReport(rep); });
  tabDaily.addEventListener("click", () => { state.parentTrendMode = "daily"; state.sfx.play("tap"); renderParentReport(rep); });
  trendCard.appendChild(h("div", { class: "card-head-row" },
    h("h3", null, "学习趋势图", h("span", { class: "hint-text", text: "时长柱 + 闯关折线" })),
    h("div", { class: "trend-tabs" }, tabWeekly, tabDaily)
  ));

  if (weekly.length) {
    const weeklyBox = h("div", { "data-testid": "weekly-trend-box", hidden: state.parentTrendMode === "daily" });
    const svgWrap = h("div", { class: "trend-svg-wrap" });
    svgWrap.appendChild(buildWeeklyTrendSvg(weekly));
    weeklyBox.appendChild(svgWrap);
    const curW = weekly[weekly.length - 1] || {};
    const prevW = weekly.length > 1 ? weekly[weekly.length - 2] : null;
    const diffRes = prevW ? (Number(curW.results || 0) - Number(prevW.results || 0)) : 0;
    const diffLabel = prevW ? (diffRes >= 0 ? `较上周 +${diffRes} 关` : `较上周 ${diffRes} 关`) : "本周首周记录";
    weeklyBox.appendChild(h("div", { class: "trend-summary-row", "data-testid": "weekly-trend-summary" },
      h("span", { class: "trend-pill trend-num", text: `本周游玩 ${curW.play_minutes || 0} 分钟` }),
      h("span", { class: "trend-pill trend-num", text: `本周闯关 ${curW.results || 0} 次` }),
      h("span", { class: "trend-pill trend-num", text: `本周获星 ${curW.stars_awarded || 0} 颗` }),
      h("span", { class: "trend-pill", text: `活跃 ${curW.active_days || 0} 天 · ${diffLabel}` })
    ));
    trendCard.appendChild(weeklyBox);
  }

  const maxPlay = Math.max(1, ...daily.map((d) => Number(d.play_seconds) || 0));
  const dailyBox = h("div", { style: "margin-top:10px" });
  const chart = h("div", { class: "daily-chart", "data-testid": "daily-chart" });
  for (const d of daily) {
    const play = Number(d.play_seconds) || 0;
    const height = Math.round(clamp(play / maxPlay, 0, 1) * 80) + 4;
    const mins = Math.round((play / 60) * 10) / 10;
    const col = h("div", {
      class: "day-col", "data-testid": `daily-${d.day}`, "data-play-seconds": String(play), "data-results": String(d.results || 0),
      title: `${d.day}：${mins} 分钟，闯关 ${d.results || 0} 次`,
    },
      h("span", { class: "day-val", text: `${mins}分` }),
      h("div", { class: "day-bar-wrap" }, h("div", { class: "day-bar", style: `height:${height}px` })),
      h("span", { class: "day-label", text: String(d.day || "").slice(5) })
    );
    chart.appendChild(col);
  }
  dailyBox.appendChild(chart);
  trendCard.appendChild(dailyBox);
  frag.appendChild(trendCard);

  // ② 64 字掌握热力图（与数据库 known_hanzi / results 100% 一致）
  const hm = rep.hanzi_heatmap || { total: 0, known: 0, mastered: 0, learning: 0, by_stage: {}, items: [] };
  const hanziCard = h("div", { class: "panel-card", "data-testid": "hanzi-heatmap-card" },
    h("h3", null, "64 字掌握热力图", h("span", { class: "hint-text trend-num", "data-testid": "hanzi-heatmap-count", text: `已认 ${hm.known || 0}/${hm.total || 64} · 熟练 ${hm.mastered || 0}` }))
  );
  const bySt = hm.by_stage || {};
  hanziCard.appendChild(h("div", { class: "hanzi-stage-bar" },
    ...["L1", "L2", "L3"].map((st) => {
      const info = bySt[st] || { total: 0, known: 0, mastered: 0 };
      return h("span", { class: "hanzi-stage-chip", "data-testid": `hanzi-stage-${st}` },
        `${st} `, h("b", { text: `${info.known}/${info.total}` })
      );
    })
  ));
  hanziCard.appendChild(h("div", { class: "hanzi-legend" },
    h("span", null, h("i", { style: "background:#f8f3e8;border:1px solid #eadcc0" }), "未接触"),
    h("span", null, h("i", { style: "background:#fff1cc;border:1px solid #f3cc73" }), "学习中"),
    h("span", null, h("i", { style: "background:#d6f2ff;border:1px solid #7ac7ec" }), "已认识"),
    h("span", null, h("i", { style: "background:#c8f3cf;border:1px solid #5bc26e" }), "熟练掌握")
  ));
  const hGrid = h("div", { class: "hanzi-grid", "data-testid": "hanzi-heatmap-grid" });
  const levelLabel = ["未接触", "学习中", "已认识", "熟练掌握"];
  let selectedItem = null;
  for (const item of hm.items || []) {
    const isSel = state.parentSelectedHanzi === item.glyph;
    if (isSel) selectedItem = item;
    const cell = h("button", {
      type: "button",
      class: `hanzi-cell lv-${item.level || 0}${isSel ? " selected" : ""}`,
      "data-testid": `hanzi-cell-${item.glyph}`,
      "data-level": String(item.level || 0),
      "data-known": item.known ? "true" : "false",
      title: `${item.glyph}（${item.pinyin || ""} ${item.meaning || ""}）· ${levelLabel[item.level || 0]}`,
      text: item.glyph,
    });
    cell.addEventListener("click", () => {
      state.parentSelectedHanzi = item.glyph;
      state.sfx.play("tap");
      renderParentReport(rep);
    });
    hGrid.appendChild(cell);
  }
  hanziCard.appendChild(hGrid);
  if (selectedItem) {
    const goBtn = selectedItem.lesson_id ? h("button", {
      type: "button",
      class: "retry-btn",
      "data-testid": `hanzi-practice-${selectedItem.glyph}`,
      text: "去练这一关",
    }) : null;
    if (goBtn) {
      goBtn.addEventListener("click", () => {
        navigateToLesson({
          id: selectedItem.lesson_id,
          pack_id: selectedItem.pack_id || "age-4-5",
          title: `象形识字：${selectedItem.glyph}`,
          kind: "template",
          domain: "literacy",
          template: "flash_card",
        });
      });
    }
    hanziCard.appendChild(h("div", { class: "hanzi-detail", "data-testid": "hanzi-detail" },
      h("span", {
        text: `「${selectedItem.glyph}」${selectedItem.pinyin ? `(${selectedItem.pinyin})` : ""} · ${selectedItem.meaning || ""} · ${selectedItem.stage}第${selectedItem.week}周 · ${levelLabel[selectedItem.level || 0]}（练习 ${selectedItem.plays || 0} 次）`,
      }),
      goBtn
    ));
  }
  frag.appendChild(hanziCard);

  // ③ 错题小本本 + 错题一键复练入口
  const wrongCard = h("div", { class: "panel-card", "data-testid": "wrong-book-card" },
    h("h3", null, "错题小本本 · 一键复练", h("span", { class: "hint-text", text: `待攻克 ${summary.wrong_book_open || 0} 道` }))
  );
  const openRetryLesson = (lessonId, packId, title, domain) => {
    const known = state.lessonsById.get(lessonId);
    const targetLesson = known
      ? { ...known, pack_id: packId || known.pack_id }
      : { id: lessonId, pack_id: packId || null, title: title || lessonId, domain: domain || "math", kind: "template" };
    navigateToLesson(targetLesson);
  };
  const weak = stats.weak_points || [];
  if (weak.length) {
    for (const w of weak) {
      const title = (state.lessonsById.get(w.lesson_id) || {}).title || w.lesson_id;
      const btn = h("button", {
        type: "button",
        class: "retry-btn",
        "data-testid": `retry-weak-${w.lesson_id}`,
        text: "一键复练",
      });
      btn.addEventListener("click", () => openRetryLesson(w.lesson_id, w.pack_id, title, w.domain));
      wrongCard.appendChild(h("div", { class: "list-row", "data-testid": `weak-${w.lesson_id}` },
        h("div", { class: "wrong-item-main" },
          h("span", { text: title }),
          h("span", { class: "muted", text: `平均 ${w.avg_score} 分 · 错 ${w.wrong_total} 次` })
        ),
        btn
      ));
    }
  }
  const wb = rep.wrong_book || [];
  for (const item of wb.slice(0, 6)) {
    const title = (state.lessonsById.get(item.lesson_id) || {}).title || item.lesson_id || "小练习";
    const d = item.detail || {};
    const desc = d.selected != null && d.expected != null ? `选了 ${d.selected}，正确是 ${d.expected}` : "点右侧直接回到原关卡复练";
    const btn = h("button", {
      type: "button",
      class: "retry-btn",
      "data-testid": `retry-wrong-${item.lesson_id}`,
      text: "一键复练",
    });
    btn.addEventListener("click", () => openRetryLesson(item.lesson_id, item.pack_id, title, item.domain));
    wrongCard.appendChild(h("div", { class: "list-row", "data-testid": `wrong-row-${item.id}` },
      h("div", { class: "wrong-item-main" },
        h("span", { text: `错题：${title}` }),
        h("span", { class: "muted", text: desc })
      ),
      btn
    ));
  }
  if (!weak.length && !wb.length) {
    wrongCard.appendChild(h("div", { class: "empty-tip", "data-testid": "wrong-empty", text: "暂时没有薄弱点，真棒！" }));
  }
  frag.appendChild(wrongCard);

  // ④ 每周日无屏幕亲子实操任务卡（支持持久化打卡）
  const sun = rep.sunday_tasks || { total: 0, completed_count: 0, recommended_week: 1, items: [] };
  if (Array.isArray(sun.items) && sun.items.length) {
    const activeWk = state.parentSundayWeek || sun.recommended_week || sun.items[0].week;
    const curTask = sun.items.find((x) => x.week === activeWk) || sun.items[0];
    const sundayCard = h("div", { class: "panel-card", "data-testid": "sunday-tasks-card" },
      h("h3", null, "每周日无屏幕亲子实操卡", h("span", { class: "hint-text trend-num", "data-testid": "sunday-progress", text: `已打卡 ${sun.completed_count}/${sun.total} 周` }))
    );
    const navRow = h("div", { class: "sunday-nav", role: "tablist", "aria-label": "选择周次亲子任务" });
    for (const it of sun.items) {
      const btn = h("button", {
        type: "button",
        class: `sunday-wk-btn${it.completed ? " done" : ""}${it.week === curTask.week ? " active" : ""}`,
        "data-testid": `sunday-wk-${it.week}`,
        text: it.completed ? `W${it.week}✓` : `W${it.week}`,
      });
      btn.addEventListener("click", () => {
        state.parentSundayWeek = it.week;
        state.sfx.play("tap");
        renderParentReport(rep);
      });
      navRow.appendChild(btn);
    }
    sundayCard.appendChild(navRow);

    const checkBtn = h("button", {
      type: "button",
      class: `sunday-check-btn${curTask.completed ? " done" : ""}`,
      "data-testid": "sunday-toggle-btn",
      "data-completed": curTask.completed ? "true" : "false",
      text: curTask.completed ? "已完成本周无屏幕打卡 ✓（点此可取消）" : "完成本周无屏幕亲子打卡",
    });
    checkBtn.addEventListener("click", async () => {
      checkBtn.disabled = true;
      try {
        const res = await state.api.post(
          `/api/parent/profiles/${state.profile.id}/sunday-tasks/${curTask.week}?parent_token=${encodeURIComponent(state.parentToken)}`,
          { completed: !curTask.completed, note: "" },
          { "X-Parent-Token": state.parentToken }
        );
        if (res && res.sunday_tasks) {
          rep.sunday_tasks = res.sunday_tasks;
          state.parentReport = rep;
        }
        state.sfx.play(res && res.completed ? "correct" : "tap");
        toast(res && res.completed ? `第 ${curTask.week} 周无屏幕亲子日打卡成功！` : "已取消本周打卡", 1600);
        renderParentReport(rep);
      } catch (e) {
        toast("打卡保存失败，请稍后再试", 1800);
      } finally {
        checkBtn.disabled = false;
      }
    });

    sundayCard.appendChild(h("div", { class: "sunday-card", "data-testid": `sunday-detail-w${curTask.week}` },
      h("div", { class: "sunday-card-title", text: `第 ${curTask.week} 周（${curTask.stage}）· ${curTask.activity}` }),
      h("div", { class: "sunday-meta" },
        h("span", { text: `预计 ${curTask.duration_min || 15} 分钟 · 0 屏幕护眼` }),
        h("span", { text: `准备物品：${(curTask.materials || []).join("、")}` })
      ),
      h("ol", { class: "sunday-steps" }, ...(curTask.steps || []).map((s) => h("li", { text: s }))),
      checkBtn
    ));
    frag.appendChild(sundayCard);
  }

  // ⑤ 护眼小约定 + 家长叮嘱直达 AI 导演
  const noteSync = rep.parent_note_sync || {};
  const settingsCard = h("div", { class: "panel-card", "data-testid": "parent-settings-card" },
    h("h3", null, "护眼小约定 · 叮嘱直达 AI 导演", h("span", { class: "hint-text", text: "保存后立即同步波波" }))
  );
  const limitInput = h("input", {
    type: "number", id: "parent-limit", min: 1, max: 180, step: 1,
    value: String(prof.daily_limit_minutes || 20), inputmode: "numeric",
    "data-testid": "parent-limit", "aria-label": "每日护眼时长（分钟）",
  });
  const difficultySelect = h("select", { id: "parent-difficulty", "data-testid": "parent-difficulty", "aria-label": "难度模式" });
  for (const [val, label] of [["easy", "轻松模式"], ["normal", "标准模式"], ["hard", "挑战模式"]]) {
    const opt = h("option", { value: val, text: label });
    if ((prof.difficulty || "normal") === val) opt.selected = true;
    difficultySelect.appendChild(opt);
  }
  const noteArea = h("textarea", {
    id: "parent-note", maxlength: 500, "data-testid": "parent-note",
    placeholder: "比如：今天记得多喝水，玩完和妈妈一起分享新学的字～（保存后自动直达波波 AI 导演）",
    "aria-label": "家长叮嘱",
  });
  noteArea.value = prof.parent_note || "";
  const syncLabel = h("span", {
    "data-testid": "director-sync-status",
    text: noteSync.synced_to_director
      ? `已直达波波 AI 导演（${noteSync.week || "本周"}生效 · 过关/聊天/护眼自然融入）`
      : "填写并保存叮嘱后，波波 AI 导演会在陪玩中温柔传达给孩子",
  });
  const deliverBtn = h("button", {
    type: "button",
    class: "deliver-note-btn",
    "data-testid": "deliver-note-btn",
    disabled: !((prof.parent_note || "").trim()),
    text: "让波波轻声转达",
  });
  deliverBtn.addEventListener("click", async () => {
    deliverBtn.disabled = true;
    try {
      const resp = await state.api.post(
        `/api/parent/profiles/${state.profile.id}/note/deliver?parent_token=${encodeURIComponent(state.parentToken)}`,
        {},
        { "X-Parent-Token": state.parentToken }
      );
      if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) {
        await pollStageEvents();
      }
      state.sfx.play("happy");
      toast("波波已收到并轻声转达爸爸妈妈的叮嘱啦！", 2000);
    } catch (e) {
      toast("请先保存叮嘱后再试", 1800);
    } finally {
      deliverBtn.disabled = !((state.profile && state.profile.parent_note || "").trim());
    }
  });
  const syncRow = h("div", { class: "director-sync-row" }, syncLabel, deliverBtn);
  const saveStatus = h("span", { class: "save-status", id: "parent-save-status", "data-testid": "parent-save-status" });
  const saveBtn = h("button", {
    type: "button", class: "primary-btn", id: "parent-save", "data-testid": "parent-save", text: "保存约定",
  });
  saveBtn.addEventListener("click", async () => {
    const limit = Number(limitInput.value);
    if (!Number.isInteger(limit) || limit < 1 || limit > 180) {
      saveStatus.textContent = "护眼时长请填 1～180 的整数";
      saveStatus.classList.add("err");
      shake(settingsCard);
      return;
    }
    saveStatus.classList.remove("err");
    saveStatus.textContent = "正在保存…";
    saveBtn.disabled = true;
    try {
      const patch = {
        daily_limit_minutes: limit,
        difficulty: difficultySelect.value,
        parent_note: noteArea.value.trim(),
      };
      const updated = await state.api.patch(`/api/parent/profiles/${state.profile.id}/settings?parent_token=${encodeURIComponent(state.parentToken)}`, patch, {
        "X-Parent-Token": state.parentToken,
      });
      state.profile = { ...state.profile, ...updated };
      state.playtime.limit_seconds = limit * 60;
      const hasNote = !!(updated.parent_note || "").trim();
      deliverBtn.disabled = !hasNote;
      syncLabel.textContent = hasNote
        ? `已直达波波 AI 导演（${updated.parent_note_week || "本周"}生效 · 过关/聊天/护眼自然融入）`
        : "已清空本周叮嘱";
      if (state.supaiSdk && state.supaiSdk.getState().status === "connected" && hasNote) {
        state.supaiSdk.pushState({ notifyAgent: false, summary: `家长本周叮嘱更新：${updated.parent_note.slice(0, 80)}` }).catch(() => {});
      }
      state.sfx.play("correct");
      saveStatus.textContent = hasNote ? `已保存并直达 AI 导演（每日 ${limit} 分钟）` : `已保存：每天最多玩 ${limit} 分钟`;
      saveStatus.classList.remove("err");
      toast(hasNote ? "护眼约定与叮嘱已同步波波 AI 导演" : "护眼约定已保存", 1600);
    } catch (e) {
      if (e && e.status === 403) {
        state.parentToken = null;
        closeLayer("parent-layer");
        await openParentLock();
      } else {
        saveStatus.textContent = "保存失败，请稍后再试";
        saveStatus.classList.add("err");
      }
    } finally {
      saveBtn.disabled = false;
    }
  });
  settingsCard.appendChild(h("div", { class: "settings-grid" },
    h("div", { class: "field" }, h("label", { for: "parent-limit", text: "每天最多玩多久（分钟，1～180）" }), limitInput),
    h("div", { class: "field" }, h("label", { for: "parent-difficulty", text: "难度模式" }), difficultySelect),
    h("div", { class: "field" }, h("label", { for: "parent-note", text: "爸爸妈妈的叮嘱（直达波波 AI 导演）" }), noteArea),
    syncRow,
    h("div", { class: "save-row" }, saveBtn, saveStatus)
  ));
  frag.appendChild(settingsCard);

  dom.parentBody.replaceChildren(frag);
}

/* ---------- 护眼计时与休息界面（支持跨自然日自动归零与多端同步） ---------- */
function updatePlaytimeState(st) {
  if (!st) return;
  const prevDay = state.playtime && state.playtime.day;
  const nextDay = st.day;
  if (prevDay && nextDay && prevDay !== nextDay) {
    state.restShown = false;
    state.playAccum = 0;
    if (state.restOpen && !st.reached) {
      closeRestScreen();
    }
  }
  state.playtime = { ...state.playtime, ...st };
}

async function syncPlaytimeAndProfile() {
  if (!state.profile || !state.ready) return null;
  try {
    const [st] = await Promise.all([
      state.api.get(`/api/profiles/${state.profile.id}/playtime`),
      refreshProfile(),
      loadProgress(),
    ]);
    updatePlaytimeState(st);
    if (st && st.reached) openRestScreen("reached");
    return st;
  } catch (e) {
    return null;
  }
}

async function sendPlaytime(seconds = 5) {
  if (!state.profile) return null;
  try {
    const st = await state.api.post(`/api/profiles/${state.profile.id}/playtime`, {
      seconds: clamp(seconds, 1, 300),
      client_id: state.bridge ? state.bridge.getClientId() : null,
    });
    updatePlaytimeState(st);
    if (!state.sseConnected && st && Array.isArray(st.event_ids) && st.event_ids.length) pollStageEvents();
    if (st && st.reached) openRestScreen("reached");
    return st;
  } catch (e) {
    console.warn("[kids-island] playtime heartbeat failed", e && e.message);
    return null;
  }
}

function startPlaytime() {
  if (state.playTimer) clearInterval(state.playTimer);
  state.playAccum = 0;
  state.api.get(`/api/profiles/${state.profile.id}/playtime`).then((st) => {
    updatePlaytimeState(st);
    if (st && st.reached) openRestScreen("reached");
  }).catch(() => {});
  state.playTimer = setInterval(() => {
    if (!state.ready || state.restOpen || document.visibilityState !== "visible") return;
    state.playAccum += 1;
    if (state.playAccum >= 5) {
      const sec = state.playAccum;
      state.playAccum = 0;
      sendPlaytime(sec);
    }
  }, 1000);
}

function openRestScreen(reason = "reached") {
  if (state.restOpen) return;
  if (state.restShown && reason !== "force") return;
  state.restOpen = true;
  state.restShown = true;
  closeAllLayers();
  dom.restLayer.hidden = false;
  if (!state.restBobo || state.restBobo.container !== dom.restBobo) {
    state.restBobo = new BoboView(dom.restBobo, { outfit: state.selectedOutfit, baseState: "sleepy" });
  } else {
    state.restBobo.setOutfit(state.selectedOutfit);
    state.restBobo.setState("sleepy");
  }
  state.restRemaining = 20;
  dom.restContinue.disabled = true;
  dom.restContinue.textContent = "我休息好啦";
  dom.restCountdown.textContent = `休息倒计时 ${state.restRemaining} 秒`;
  state.sfx.play("rest");
  if (state.restTimer) clearInterval(state.restTimer);
  state.restTimer = setInterval(() => {
    state.restRemaining -= 1;
    if (state.restRemaining <= 0) {
      clearInterval(state.restTimer);
      state.restTimer = null;
      dom.restCountdown.textContent = "休息好啦，慢慢睁开眼睛吧";
      dom.restContinue.disabled = false;
    } else {
      dom.restCountdown.textContent = `休息倒计时 ${state.restRemaining} 秒`;
    }
  }, 1000);
}

function closeRestScreen() {
  if (!state.restOpen) return;
  state.restOpen = false;
  if (state.restTimer) { clearInterval(state.restTimer); state.restTimer = null; }
  dom.restLayer.hidden = true;
  state.restBobo = null;
  state.playAccum = 0;
  state.sfx.play("tap");
  toast("欢迎回来，小眼睛休息好啦～", 1600);
}

/* ---------- 图层与事件绑定 ---------- */
function showLayer(id) {
  for (const lid of LAYERS) {
    const node = $(lid);
    if (node) node.hidden = lid !== id;
  }
  state.openLayer = id;
  scheduleStateReport();
}

function closeLayer(id) {
  const node = $(id);
  if (!node || node.hidden) return;
  node.hidden = true;
  if (state.openLayer === id) state.openLayer = null;
  scheduleStateReport();
}

function closeAllLayers() {
  for (const lid of LAYERS) {
    const node = $(lid);
    if (node) node.hidden = true;
  }
  state.openLayer = null;
}

function bindUi() {
  document.addEventListener("pointerdown", () => {
    state.sfx.unlock();
    if (state.voiceCall) state.voiceCall.resumeAudio();
  }, { passive: true });
  document.addEventListener("visibilitychange", () => {
    scheduleStateReport(true);
    if (document.visibilityState === "hidden") {
      stopEventPolling();
    } else if (state.ready) {
      syncPlaytimeAndProfile();
      if (!state.sseConnected) {
        state.pollBackoffMs = 3000;
        pollStageEvents().then(() => scheduleFallbackPoll());
      }
    }
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !state.restOpen && state.openLayer) {
      closeLayer(state.openLayer);
      state.sfx.play("close");
    }
  });
  document.addEventListener("dblclick", (ev) => ev.preventDefault(), { passive: false });
  document.addEventListener("contextmenu", (ev) => ev.preventDefault());
  try { document.addEventListener("gesturestart", (ev) => ev.preventDefault()); } catch (e) { /* ignore */ }

  for (const node of document.querySelectorAll("[data-close]")) {
    node.addEventListener("click", () => {
      const id = node.getAttribute("data-close");
      closeLayer(id);
      state.sfx.play("close");
    });
  }

  if (dom.subtitleText) {
    dom.subtitleText.addEventListener("click", () => {
      if (state.blindMode && state.blindMode.active) return;
      state.sfx.play("tap");
      if (state.subtitle) state.subtitle.replay();
    });
  }
  if (dom.btnCall) {
    dom.btnCall.addEventListener("click", async () => {
      state.sfx.play("tap");
      if (!state.voiceCall) return;
      const vs = await state.voiceCall.toggle();
      if (vs.status === "denied" || vs.status === "error") {
        toast(vs.reason || "语音连接失败，请检查麦克风权限后重试", 2800);
      } else {
        toast(vs.enabled ? (vs.reason || "波波语音通话已开启") : "波波语音通话已关闭", 1800);
      }
    });
  }
  if (dom.btnBoboTalk) {
    dom.btnBoboTalk.addEventListener("click", () => {
      state.sfx.play("open");
      showLayer("talk-layer");
      if (state.voice) updateVoiceUi(state.voice.getState());
      if (dom.talkInput) setTimeout(() => { try { dom.talkInput.focus(); } catch (e) { /* ignore */ } }, 40);
    });
  }
  if (dom.btnVcallToggle) {
    dom.btnVcallToggle.addEventListener("click", async () => {
      state.sfx.play("tap");
      if (!state.voice) return;
      const cur = state.voice.getState();
      const nextEnabled = cur.userDisabled || cur.mode === "voice_error";
      if (window.__kidsSupaiSdkVoiceOwned && state.supaiSdk) {
        const res = await state.supaiSdk.setVoiceEnabled(nextEnabled);
        if (nextEnabled && res && res.ok === false) {
          toast(res.detail || res.error || "语音连接失败，请检查麦克风权限后重试", 2800);
          return;
        }
      }
      state.voice.setUserCallEnabled(nextEnabled);
    });
  }
  if (dom.talkQuick) {
    dom.talkQuick.addEventListener("click", (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-say]") : null;
      if (!btn) return;
      const sayText = btn.getAttribute("data-say") || "";
      state.sfx.play("tap");
      closeLayer("talk-layer");
      sendChildSpeak(sayText, { source: "quick_pill" });
    });
  }
  const submitTalkInput = () => {
    const text = dom.talkInput ? dom.talkInput.value.trim() : "";
    if (!text) return;
    if (dom.talkInput) dom.talkInput.value = "";
    state.sfx.play("tap");
    closeLayer("talk-layer");
    sendChildSpeak(text, { source: "talk_input" });
  };
  if (dom.btnTalkSend) dom.btnTalkSend.addEventListener("click", submitTalkInput);
  if (dom.talkInput) {
    dom.talkInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); submitTalkInput(); }
    });
  }
  dom.btnLessons.addEventListener("click", () => { if (guardAction("open_lessons", 220)) openLessonDrawer(); });
  dom.btnDress.addEventListener("click", () => { if (guardAction("open_dress", 220)) openDressPanel(); });
  dom.btnParent.addEventListener("click", () => { if (guardAction("open_parent", 220)) openParentEntry(); });
  dom.parentRefresh.addEventListener("click", () => {
    state.sfx.play("tap");
    loadParentReport();
  });
  if (dom.btnDemoRetry) {
    dom.btnDemoRetry.addEventListener("click", () => {
      state.sfx.play("tap");
      restartCleanChallenge();
    });
  }
  // 监听平台 #716 通用 JS 注入事件（supai 零业务耦合）：一旦触发立即将本局置为默认清 0
  window.addEventListener("supai:agent-js-injected", (ev) => {
    reportHostJsInjected((ev && ev.detail) || { event: "supai:agent-js-injected" });
  });
  dom.restContinue.addEventListener("click", () => closeRestScreen());
  dom.parentAnswer.addEventListener("input", () => {
    dom.parentAnswer.value = dom.parentAnswer.value.replace(/\D/g, "").slice(0, 4);
  });
  dom.parentAnswer.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      submitParentAnswer();
    }
  });
  dom.bootRetry.addEventListener("click", () => { if (!state.booting) boot(); });

  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (!d || typeof d !== "object") return;
    if (isGameProtocolEvent(d)) {
      handleSandboxGameMessage(ev, d);
      return;
    }
    let name = "";
    if (typeof d.stage === "string") name = d.stage;
    else if (typeof d.event === "string") name = d.event;
    else if (typeof d.type === "string" && d.type.startsWith("kids-island:")) name = d.type.slice("kids-island:".length);
    if (!name) return;
    if (!state.stage || !state.stage.isActiveFrame(ev.source)) {
      if (name === "lesson.result" || name === "stage.wrong") {
        if (state.gameFinish && name === "lesson.result") {
          state.gameFinish.recordRejection("source_mismatch", `lesson.result sourceNull=${ev.source == null}`);
        }
        console.warn("[kids-island] bridge message ignored: source mismatch", name, "sourceNull=" + (ev.source == null));
      }
      return;
    }
    const data = d.data && typeof d.data === "object" ? d.data : (d.data == null ? {} : { value: d.data });
    handleStageEvent(name, data);
  });

  window.addEventListener("pagehide", () => {
    if (state.voiceRouter) state.voiceRouter.exitSpeakQuest("pagehide");
    if (state.uplinkGate) {
      state.uplinkGate.release("speak_quest", "pagehide");
      state.uplinkGate.release("web_tts", "pagehide");
    }
    if (state.voiceCall) state.voiceCall.disconnect("disabled", "pagehide");
    if (state.playAccum >= 1) {
      const sec = state.playAccum;
      state.playAccum = 0;
      try {
        const blob = new Blob([JSON.stringify({ seconds: sec })], { type: "application/json" });
        if (navigator.sendBeacon) navigator.sendBeacon(`/api/profiles/${state.profile.id}/playtime`, blob);
      } catch (e) { /* ignore */ }
    }
  });
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").then((reg) => {
      document.body.dataset.sw = "registered";
      if (reg && reg.active) document.body.dataset.swActive = "1";
    }).catch((e) => {
      console.info("[kids-island] sw register skipped", e && e.message);
    });
  });
}

/* ---------- 启动 ---------- */
async function boot() {
  if (state.booting) return;
  state.booting = true;
  state.ready = false;
  document.body.dataset.ready = "false";
  showBoot(true, "正在加载你的冒险地图");
  try {
    // 首页冷启动仅并行拉取最精简的课程包摘要与孩子档案，绝不提前拉取完整课程目录或任何课件素材
    const [courses, initialProfiles] = await Promise.all([
      state.api.get("/api/courses"),
      state.api.get("/api/profiles"),
    ]);
    state.packs = courses.packs || [];
    state.packsFetchedAt = Date.now();
    if (state.subtitle && typeof courses.platform_tts_configured === "boolean") {
      state.subtitle.setPlatformTtsEnabled(courses.platform_tts_configured);
    }
    const reqPack = new URLSearchParams(window.location.search).get("pack");
    state.pack = (reqPack && state.packs.find((p) => p.pack_id === reqPack))
      || state.packs.find((p) => p.pack_id === "island")
      || state.packs[0];
    if (!state.pack) throw new Error("还没有可玩的课程包");
    state.outfits = [];
    mergeOutfits(state.pack.outfits || []);
    for (const d of state.pack.domains || []) state.domains.set(d.id, d.name || d.id);
    let profiles = initialProfiles;
    if (!Array.isArray(profiles) || !profiles.length) {
      const created = await state.api.post("/api/profiles", { nickname: "小探险家", theme: "island" });
      profiles = [created];
    }
    state.profiles = profiles;
    state.profile = profiles[0];
    refreshUnlocked();
    loadStoredOutfit();
    updateHeader();
    applyOutfit();
    showWelcomeCompanion();
    await restoreStageState();
    connectSSE();
    startPlaytime();
    if (state.bridge) state.bridge.start();
    if (state.supaiSdk) await state.supaiSdk.init();
    if (state.uplinkGate) state.uplinkGate.reconcile("post_sdk_init");
    if (state.voice) state.voice.start();
    showBoot(false);
    state.ready = true;
    document.body.dataset.ready = "true";
    startEventPolling();
    if (state.voiceCall) {
      state.voiceCall.init().then(() => {
        const vcs = state.voiceCall ? state.voiceCall.getState() : null;
        if (vcs && (vcs.errorCode === "policy-blocked" || vcs.errorCode === "permission-403")) {
          toast(vcs.reason || "站点语音/麦克风权限未生效（403），请检查站点权限配置", 3200);
        }
      }).catch(() => {});
    }
    scheduleStateReport(true);
    window.dispatchEvent(new CustomEvent("kids-ready"));
  } catch (e) {
    console.error("[kids-island] boot failed", e);
    showBoot(true, (e && e.message) || "小岛暂时连不上，请稍后再试", true);
  } finally {
    state.booting = false;
  }
}

function publicState() {
  return {
    ready: state.ready,
    profileId: state.profile ? state.profile.id : null,
    nickname: state.profile ? state.profile.nickname : null,
    stars: state.profile ? state.profile.stars : null,
    packId: state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : null),
    availablePacks: (state.packs || []).map((p) => p.pack_id),
    selectedDomain: state.selectedDomain,
    selectedWeek: state.selectedWeek,
    stage: state.stage ? state.stage.getState() : null,
    subtitle: state.subtitle ? state.subtitle.getState() : null,
    localSpeech: state.subtitle ? state.subtitle.getLocalSpeech() : null,
    audioArbiter: state.subtitle && state.subtitle.arbiter ? state.subtitle.arbiter.getState() : null,
    rewards: state.rewards ? state.rewards.getState() : null,
    bridge: state.bridge ? state.bridge.getState() : null,
    voice: state.voice ? state.voice.getState() : null,
    voiceRoute: state.voiceRouter ? state.voiceRouter.getState() : { ...DEFAULT_VOICE_ROUTE_STATE },
    uplinkGate: state.uplinkGate ? state.uplinkGate.getState() : null,
    supaiSdk: state.supaiSdk ? state.supaiSdk.getState() : null,
    gameFinish: state.gameFinish ? state.gameFinish.getState() : { ...DEFAULT_GAME_FINISH_STATE },
    lazyLoad: {
      catalogLoaded: !!state.catalog,
      catalogFetchCount: state.catalogFetchCount,
      catalogCacheHits: state.catalogCacheHits,
      hanziIndexFetchCount: state.hanziIndexFetchCount,
      hanziGradeFetchCount: state.hanziGradeFetchCount,
      hanziGradeCacheHits: state.hanziGradeCacheHits,
      loadedHanziGrades: Array.from(state.hanziGradeCache.keys()),
      loadedModules: Array.from(state.loadedModules),
      ...getStageCacheStats(),
    },
    selectedOutfit: state.selectedOutfit,
    unlockedOutfits: Array.from(state.unlocked),
    currentLesson: state.currentLesson ? { id: state.currentLesson.id, title: state.currentLesson.title, kind: state.currentLesson.kind } : null,
    parentUnlocked: !!(state.parentToken && Date.now() < state.parentTokenExp),
    gameSession: { ...state.gameSession },
    starQuota: state.starQuota ? { ...state.starQuota } : null,
    restOpen: state.restOpen,
    playtime: { ...state.playtime },
    sse: document.body.dataset.sse || null,
    sseConnected: state.sseConnected,
    pollCount: state.pollCount,
    pollBackoffMs: state.pollBackoffMs,
    sfxPlays: state.sfx.plays,
    sfxMix: state.sfx.getMixState(),
    openLayer: state.openLayer,
    clientId: state.clientId,
    voiceCall: state.voiceCall ? state.voiceCall.getState() : null,
    voiceDiag: {
      sdkStatus: state.supaiSdk ? state.supaiSdk.getState().status : "none",
      sdkHttpStatus: state.supaiSdk ? state.supaiSdk.getState().httpStatus : null,
      voiceOwned: state.supaiSdk ? !!state.supaiSdk.getState().voiceOwned : false,
      voiceCallStatus: state.voiceCall ? state.voiceCall.getState().status : "none",
      voiceCallErrorCode: state.voiceCall ? state.voiceCall.getState().errorCode : "",
      voiceInfoHttpStatus: (state.voice && state.voice.getState().platformStatus != null)
        ? state.voice.getState().platformStatus
        : (state.voiceCall ? state.voiceCall.getState().httpStatus : null),
      policyBlocked: state.voiceCall ? !!state.voiceCall.getState().policyBlocked : false,
      micActive: state.voiceCall ? !!state.voiceCall.getState().micActive : false,
      ttsSupported: state.subtitle ? !!state.subtitle.getState().ttsSupported : false,
      ttsVoicesCount: state.subtitle ? Number(state.subtitle.getState().ttsVoicesCount || 0) : 0,
      lastTtsEvent: state.subtitle ? state.subtitle.getState().lastTtsEvent : "none",
      ttsBackend: state.subtitle ? state.subtitle.getState().ttsBackend : "none",
      platformTtsPlays: state.subtitle ? Number(state.subtitle.getState().platformTtsPlays || 0) : 0,
      platformTtsErrors: state.subtitle ? Number(state.subtitle.getState().platformTtsErrors || 0) : 0,
      ttsError: state.subtitle ? state.subtitle.getState().ttsError : "",
      androidWebView: state.supaiSdk ? !!state.supaiSdk.getState().androidWebView : false,
      wsConnectMs: state.supaiSdk ? state.supaiSdk.getState().voiceConnectMs : null,
      slowConnect: state.supaiSdk ? !!state.supaiSdk.getState().voiceSlowConnect : false,
      uplinkStalled: state.supaiSdk ? !!state.supaiSdk.getState().voiceUplinkStalled : false,
      audioSuspended: state.supaiSdk ? !!state.supaiSdk.getState().voiceAudioSuspended : false,
      uplinkFrames: state.supaiSdk ? state.supaiSdk.getState().voiceUplinkFrames : null,
      ctxState: state.supaiSdk ? state.supaiSdk.getState().voiceCtxState : "",
      diagReason: state.supaiSdk ? state.supaiSdk.getState().voiceDiagReason : "",
    },
    templateState: state.templateState,
    htmlSummary: state.htmlSummary,
    stateReportCount: state.stateReportCount,
    stateReportDeduped: state.stateReportDeduped,
  };
}

setupStageAndSubtitles();
bindUi();
buildKeypad();
registerServiceWorker();
window.__kidsIsland = {
  getState: publicState,
  sendPlaytime,
  refreshPlaytime: () => sendPlaytime(1),
  syncNow: syncPlaytimeAndProfile,
  sendChildSpeak,
  subtitle: state.subtitle,
  audioArbiter: state.subtitle ? state.subtitle.arbiter : null,
  sfx: state.sfx,
  bridge: state.bridge,
  voice: state.voice,
  voiceRouter: state.voiceRouter,
  uplinkGate: state.uplinkGate,
  supaiSdk: state.supaiSdk,
  gameFinish: state.gameFinish,
};
boot();
