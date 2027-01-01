import { Api } from "./js/api.js";
import { Sfx, SubtitleTrack, stripSayPrefix } from "./js/audio.js";
import { StageManager, getStageCacheStats } from "./js/stage.js";
import { BoboView } from "./js/companion.js";
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
import { VoiceCallClient } from "./js/voice-call-client.js";
import { StateBridgeClient } from "./js/bridge.js";
import { VoiceCompanion } from "./js/voice.js";
import { SupaiSdkBridge, UplinkGate } from "./js/supai-sdk-bridge.js";
import { AssistantStatusStore, stripJargonForUser } from "./js/assistant-status.js";
import { renderDailyQuestPanel } from "./js/daily-quest.js";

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

function getTabTok(key, pfx) {
  try {
    const e = window.sessionStorage.getItem(key);
    if (e) return e;
    const v = `${pfx}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
    window.sessionStorage.setItem(key, v);
    return v;
  } catch (e) { return `${pfx}-${Date.now().toString(36)}`; }
}
const getClientId = () => getTabTok("kids-island:client-id", "tab");
const getClientSecret = () => getTabTok("kids-island:client-sec", "sec");

const $ = (id) => document.getElementById(id);

const dom = {
  app: $("app"),
  mainStage: $("main-stage"),
  stageView: $("stage-view"),
  stageTaintBadge: $("stage-taint-badge"),
  stageTaintText: $("stage-taint-text"),
  btnDemoRetry: $("btn-demo-retry"),
  btnHome: $("btn-home"),
  brandHomeChip: $("brand-home-chip"),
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
  assistantStatusPill: $("assistant-status-pill"),
  assistantStatusLabel: $("assistant-status-label"),
  micLevelMeter: $("mic-level-meter"),
  btnQuickWake: $("btn-quick-wake"),
  userEchoChip: $("user-echo-chip"),
  assistantDiagPanel: $("assistant-diag-panel"),
  diagDot: $("diag-dot"),
  diagTitle: $("diag-title"),
  diagDetail: $("diag-detail"),
  diagTip: $("diag-tip"),
  diagMicLabel: $("diag-mic-label"),
  diagMicBar: $("diag-mic-bar"),
  diagUserEcho: $("diag-user-echo"),
  diagAssistantEcho: $("diag-assistant-echo"),
  diagEvents: $("diag-events"),
  btnDiagClose: $("btn-diag-close"),
  btnDiagWake: $("btn-diag-wake"),
  btnDiagTalk: $("btn-diag-talk"),
  btnBoboTalk: $("btn-bobo-talk"),
  talkModeDesc: $("talk-mode-desc"),
  talkVcallStatus: $("talk-vcall-status"),
  btnTalkWake: $("btn-talk-wake"),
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
  restGoHome: $("rest-go-home"),
  rewardPop: $("reward-pop"),
  rewardPopupStars: $("reward-pop-stars"),
  rewardPopTitle: $("reward-pop-title"),
  rewardPopSub: $("reward-pop-sub"),
  confettiCanvas: $("confetti-canvas"),
  questNextBanner: $("quest-next-banner"),
  toast: $("toast"),
  authExpiredBanner: $("auth-expired-banner"),
  authExpiredText: $("auth-expired-text"),
  btnAuthRefresh: $("btn-auth-refresh"),
  bootOverlay: $("boot-overlay"),
  bootMessage: $("boot-message"),
  bootRetry: $("boot-retry"),
};

const LAYERS = ["lessons-layer", "dress-layer", "parent-lock-layer", "parent-layer", "talk-layer", "chest-layer"];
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
  selectedDifficulty: "all",
  lessonSearch: "",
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
  dailyQuest: null,
  loadedModules: new Set(),
  gameFinishMod: null,
  gameFinishPromise: null,
  lessonDrawerCtrl: null,
  lessonDrawerPromise: null,
  lessonDrawerOpening: false,
  lessonDrawerOpenPromise: null,
  pendingOpenLessons: false,
  authExpired: false,
  authExpiredCount: 0,
  authExpiredAt: null,
  authExpiredSource: "",
  reloadHandler: null,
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
  lastSubtitleEventId: 0,
  blockedPassiveStageSwitches: 0,
  lastBlockedStageSwitch: null,
  pendingEyecareReminder: false,
  lastVoiceExplicitOff: false,
  sse: null,
  sseConnected: false,
  pollBackoffMs: 3000,
  pollCount: 0,
  parentToken: null,
  parentTokenExp: 0,
  parentChallenge: null,
  parentReport: null,
  parentMemoryTab: "overview",
  profileSwitchSeq: 0,
  dailyQuestLoading: false,
  profileOpBusy: null,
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
  postClearChoices: null,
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
  playtimeBooted: false,
  playtimeSessionActiveSec: 0,
  playtimeLastActiveAt: Date.now(),
  playtimeIdlePaused: false,
  playtimeLeaseOwner: true,
  playtimeReportSeq: 0,
  playtimeIdleTimeoutMs: 60000,
  playtimeContinuousRemindSec: 900,
  pollTimer: null,
  playtime: { used_seconds: 0, limit_seconds: 1200, remaining_seconds: 1200, reached: false },
  toastTimer: null,
  stage: null,
  subtitle: null,
  rewards: null,
  voiceCall: null,
  clientId: getClientId(),
  clientSecret: getClientSecret(),
  templateState: null,
  htmlSummary: null,
  stageActions: [],
  stageContext: null,
  stateReportTimer: null,
  stateReportDueAt: 0,
  stateReportInFlight: false,
  stateReportPending: false,
  stateReportPendingForce: false,
  stateReportCount: 0,
  stateReportDeduped: 0,
  stateReportCoalesced: 0,
  lastStateReportSig: "",
  lastStateReportAt: 0,
  agentCommandsInFlight: 0,
  agentCommandsMaxInFlight: 0,
  agentCommandsDeduped: 0,
  _prefetchedStageState: null,
  bridge: null,
  voice: null,
  voiceRouter: null,
  gameFinish: null,
  assistantStatus: null,
  assistantWakePromise: null,
  bootWakeSpoken: false,
  bootWakeSpeechAttempts: 0,
  wakeSpeechCleanup: null,
  diagOpen: false,
  syncDebounce: null,
  assistantOutboundBlocked: 0,
  lastVoiceSuppressActive: false,
  demoEchoGuardUntil: 0,
  demoUnduckTimer: null,
  demoDuckingMic: false,
  lastReadPrompt: "",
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
  if (retry) ensureOverlayStylesLoaded();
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

function touchCachedLessonRecord(packId, lessonId, patch = {}) {
  if (!lessonId) return;
  const cats = new Set();
  if (packId && state.catalogCache.has(packId)) cats.add(state.catalogCache.get(packId));
  if (state.catalog && (!packId || state.catalog.pack_id === packId)) cats.add(state.catalog);
  for (const cat of cats) {
    for (const w of (cat && cat.weeks) || []) {
      for (const l of w.lessons || []) {
        if (l.id !== lessonId) continue;
        const lr = l.learning_record && typeof l.learning_record === "object"
          ? { ...l.learning_record }
          : { status: "unplayed", played: false, passed: false, completed: false, play_count: 0, best_score: null, best_stars: 0, last_score: null, last_played_at: null };
        if (patch.played) lr.played = true;
        if (!patch.isResult && patch.played) lr.play_count = Number(lr.play_count || 0) + 1;
        if (patch.isResult) {
          lr.play_count = Math.max(1, Number(lr.play_count || 0));
          if (patch.score != null) {
            lr.last_score = patch.score;
            lr.best_score = lr.best_score == null ? patch.score : Math.max(Number(lr.best_score), patch.score);
          }
          if (patch.stars != null) lr.best_stars = Math.max(Number(lr.best_stars || 0), Number(patch.stars || 0));
        }
        if (patch.passed || Number(lr.best_stars || 0) >= 1) {
          lr.passed = true;
          lr.completed = true;
          lr.status = "passed";
        } else if (lr.played) {
          lr.status = "played_not_passed";
        }
        l.learning_record = lr;
      }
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
  const p = state.profile ? `?profile_id=${state.profile.id}` : "";
  const promise = state.api.get(`/api/courses/${encodeURIComponent(targetId)}/catalog${p}`, {}, { cache: state.prefsDirtyCache ? "no-cache" : "default" })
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
  const base = nonSample.length ? nonSample : all;
  const ok = base.filter((p) => Number(p.lessons || 0) > 0);
  return ok.length ? ok : base;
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

const isSameProfileSeq = (pid, seq) => !!(state.profile && Number(state.profile.id) === pid && Number(state.profileSwitchSeq || 0) === seq);

async function loadProgress(opts = {}) {
  if (!state.profile) return;
  const pid = Number(state.profile.id), seq = opts.seq != null ? Number(opts.seq) : Number(state.profileSwitchSeq || 0);
  try {
    const data = (await state.api.get(`/api/profiles/${pid}/progress`)) || {};
    if (!isSameProfileSeq(pid, seq)) return;
    state.progress = data;
    state.progressLoaded = true;
  } catch (e) { console.warn("[kids-island] load progress failed", e && e.message); }
}

async function refreshProfile() {
  if (!state.profile) return;
  const pid = Number(state.profile.id), seq = Number(state.profileSwitchSeq || 0);
  try {
    const fresh = await state.api.get(`/api/profiles/${pid}`);
    if (!isSameProfileSeq(pid, seq)) return;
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

function renderCallButton(vs) {
  if (!dom.btnCall || !vs) return;
  const status = String(vs.status || "standby");
  const isError = status === "denied" || status === "error" || status === "standby_policy";
  const isWarn = status === "no_audio" || status === "audio_suspended" || status === "slow_connect";
  const isConnected = status === "connected";
  const isWaking = status === "waking";
  const isAwaiting = status === "awaiting_gesture";
  const isStandby = status === "standby" || status === "connecting" || status === "mic_only" || isWaking || isAwaiting;
  const isOff = status === "disabled" || (!isConnected && !isError && !isWarn && !isStandby);
  const on = isConnected && !!vs.enabled;
  dom.btnCall.classList.toggle("on", on);
  dom.btnCall.classList.toggle("live", isConnected);
  dom.btnCall.classList.toggle("waking", isWaking);
  dom.btnCall.classList.toggle("awaiting", isAwaiting);
  dom.btnCall.classList.toggle("standby", isStandby && !isError && !isWarn && !isWaking && !isAwaiting);
  dom.btnCall.classList.toggle("off", isOff);
  dom.btnCall.classList.toggle("error", isError);
  dom.btnCall.classList.toggle("warn", isWarn);
  dom.btnCall.classList.toggle("denied", status === "denied" || status === "standby_policy");
  dom.btnCall.setAttribute("aria-pressed", on ? "true" : "false");
  dom.btnCall.setAttribute("aria-disabled", isWaking ? "true" : "false");
  dom.btnCall.dataset.callStatus = status;
  dom.btnCall.dataset.callUnavailable = isWaking ? "true" : "false";
  if (dom.callLabel) {
    if (status === "denied" || status === "standby_policy") dom.callLabel.textContent = "麦离线";
    else if (status === "error") dom.callLabel.textContent = "已离线";
    else if (status === "no_audio") dom.callLabel.textContent = "无收音";
    else if (status === "audio_suspended") dom.callLabel.textContent = "点此恢复";
    else if (status === "slow_connect") dom.callLabel.textContent = "连接慢";
    else if (isWaking) dom.callLabel.textContent = "唤醒中";
    else if (isAwaiting) dom.callLabel.textContent = "轻触开麦";
    else if (status === "connecting" || status === "standby") dom.callLabel.textContent = "准备中";
    else if (status === "mic_only") dom.callLabel.textContent = "麦已开";
    else if (isConnected) dom.callLabel.textContent = "通话中";
    else dom.callLabel.textContent = "已关麦";
  }
  dom.btnCall.title = vs.reason || (on ? "语音通话已开启（点一下可关闭）" : (isWaking ? "站点正在启动中，波波唤醒完成后自动开启通话" : (isAwaiting ? "轻触页面任意处或点此即可自动开启通话" : (isStandby ? "小助手准备中，点一下开启实时通话" : "语音通话已关闭（点一下开启）"))));
}

const AI_HOSTED_INTRO_TEMPLATES = new Set(["ai_theater", "ai_roleplay_world", "ai_magic_studio"]);
const extractShadowProtectTerms = (t = "") => {
  if (state.openLayer === "parent-lock-layer" || state.openLayer === "parent-layer") return [];
  if (_actMod && _actMod.extractShadowProtectTerms) return _actMod.extractShadowProtectTerms(state, t);
  if (state.blindMode && state.blindMode.active) return [];
  const ts = state.templateState || {};
  return [...new Set([ts.pinyin, ts.target, ts.word, ts.char, state.currentLesson && state.currentLesson.title, state.lastReadPrompt, t].map((v) => (typeof v === "string" ? v.trim().slice(0, 24) : "")).filter((v) => v && !/Bearer\s|supai_session=|token|cookie/i.test(v)))].slice(0, 12);
};

function buildFrontendStatePayload() {
  const st = state.stage ? state.stage.getState() : {};
  const sub = state.subtitle ? state.subtitle.getState() : {};
  const vc = state.voiceCall ? state.voiceCall.getState() : { enabled: true, active: false, status: "standby" };
  const isPriv = state.openLayer === "parent-lock-layer" || state.openLayer === "parent-layer";
  return {
    client_id: state.clientId,
    visibility: document.visibilityState || "visible",
    call_active: isVoiceCallSuppressing() || !!vc.active,
    call_enabled: !!vc.enabled,
    voice_explicit_off: isVoiceCallExplicitlyOff(),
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
    interactive_actions: isPriv ? [] : state.stageActions,
    stage_context: isPriv ? { open_layer: "parent_private" } : state.stageContext,
    subtitle: { text: stripSayPrefix(sub.text || ""), mood: sub.mood || "happy", speaking: !!sub.speaking },
    localSpeech: state.subtitle ? state.subtitle.getLocalSpeech() : { speaking: false, text: "", ts: null, currentText: "", lastSpokenText: "", endedAt: null, source: "none" },
    shadowProtectTerms: isPriv ? [] : extractShadowProtectTerms(),
    last_read_prompt: isPriv || (state.blindMode && state.blindMode.active) ? "" : String(state.lastReadPrompt || "").slice(0, 80),
    open_layer: isPriv ? "parent_private" : state.openLayer,
  };
}

const STATE_REPORT_IMMEDIATE_COALESCE_MS = 120;
const STATE_REPORT_DEBOUNCE_MS = 220;

function flushStateReport({ force = false } = {}) {
  state.stateReportTimer = null;
  state.stateReportDueAt = 0;
  if (state.authExpired || !state.profile || !state.ready) return;
  if (state.stateReportInFlight) {
    state.stateReportPending = true;
    if (force) state.stateReportPendingForce = true;
    state.stateReportCoalesced += 1;
    state.stateReportDeduped += 1;
    return;
  }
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
  state.stateReportInFlight = true;
  if (state.bridge && state.bridge.nextSeq) payload.client_seq = state.bridge.nextSeq();
  state.api.post(`/api/profiles/${state.profile.id}/frontend/state`, payload).catch(() => {}).finally(() => {
    state.stateReportInFlight = false;
    if (state.stateReportPending && !state.authExpired && state.profile && state.ready) {
      const pendingForce = state.stateReportPendingForce;
      state.stateReportPending = false;
      state.stateReportPendingForce = false;
      scheduleStateReport(true, { force: pendingForce });
    }
  });
}

function scheduleStateReport(immediate = false, { force = false, sync = false } = {}) {
  if (state.authExpired || !state.profile || !state.ready) return;
  const immMs = (typeof window !== "undefined" && Number.isFinite(Number(window.__kidsStateReportImmediateMs)))
    ? Math.max(0, Number(window.__kidsStateReportImmediateMs))
    : STATE_REPORT_IMMEDIATE_COALESCE_MS;
  const now = Date.now();
  const elapsed = now - (state.lastStateReportAt || 0);
    if (sync || (immediate && (immMs === 0 || (!state.stateReportInFlight && !state.stateReportTimer && elapsed >= immMs)))) {
    if (state.stateReportTimer) {
      clearTimeout(state.stateReportTimer);
      state.stateReportTimer = null;
      state.stateReportDueAt = 0;
    }
    flushStateReport({ force });
    return;
  }
  const delay = immediate ? Math.max(20, immMs - Math.min(elapsed, immMs)) : STATE_REPORT_DEBOUNCE_MS;
  const targetAt = now + delay;
  if (state.stateReportTimer) {
    state.stateReportCoalesced += 1;
    state.stateReportDeduped += 1;
    if (force) state.stateReportPendingForce = true;
        if (state.stateReportDueAt && state.stateReportDueAt <= targetAt) return;
    clearTimeout(state.stateReportTimer);
    state.stateReportTimer = null;
  }
  state.stateReportDueAt = targetAt;
  state.stateReportTimer = setTimeout(() => {
    const useForce = force || state.stateReportPendingForce;
    state.stateReportPendingForce = false;
    flushStateReport({ force: useForce });
  }, delay);
}

let _actMod = null;
const loadActMod = () => (_actMod ? Promise.resolve(_actMod) : import("./js/action-sync.js").then((m) => (_actMod = m)).catch(() => null));
const getCompactPageContext = () => (_actMod ? _actMod.extractCompactPageContext(state) : null);

function recordUserAction(action, info = {}, { immediate = false, syncSdk = true, syncBackend = true } = {}) {
  const isP = state.openLayer === "parent-lock-layer" || state.openLayer === "parent-layer";
  const raw = _actMod ? _actMod.sanitizeUserActionInput(state, info).raw : (isP ? { target: "parent_private" } : (info || {}));
  const entry = state.bridge ? state.bridge.pushAction(action, raw) : { ts: Math.round(Date.now() / 1000), action, ...raw };
  if (syncBackend && state.ready) scheduleSilentSync("act");
  if (syncSdk && state.supaiSdk && isVoiceCallSuppressing()) {
    loadActMod().then((m) => m && m.syncActionToSdk(state, entry, { immediate, isVoiceActive: isVoiceCallSuppressing }));
  }
  return entry;
}

function scheduleSilentSync(reason = "stage_changed") {
  if (state.authExpired || !state.bridge || !state.ready) return;
  if (state.syncDebounce) clearTimeout(state.syncDebounce);
  state.syncDebounce = setTimeout(() => {
    state.syncDebounce = null;
    if (!state.authExpired && state.bridge && state.ready) state.bridge.syncNow(reason);
  }, 180);
}

const AUTH_BACKGROUND_POLL_RE = /^\/(?:_supai\/(?:agent|voice-call)\/|api\/profiles\/[^/]+\/(?:stage\/events|bridge\/sync|playtime|frontend\/state))/;
const AGENT_OUTBOUND_RE = /^\/_supai\/agent\/(?:state|message|events|notify)(?:\/|$)/;
const AGENT_COMMANDS_RE = /^\/_supai\/agent\/commands\/?$/;
const AGENT_COMMANDS_STALE_MS = 20000;

function sanitizePathForDiag(rawUrl) {
  try {
    const u = new URL(String(rawUrl || ""), window.location.origin);
    return u.pathname;
  } catch (e) {
    return String(rawUrl || "").slice(0, 80);
  }
}

function handleAuthExpired({ source = "api", url = "", status = 401 } = {}) {
  const first = !state.authExpired;
  state.authExpired = true;
  state.authExpiredCount += 1;
  if (!state.authExpiredAt) state.authExpiredAt = Date.now();
  if (!state.authExpiredSource) state.authExpiredSource = String(source || "api");

  const path = sanitizePathForDiag(url);
  if (first || state.authExpiredCount <= 3) {
    console.warn("[kids-island][auth] session_expired_401", {
      source: String(source || "api"),
      path,
      status: Number(status) || 401,
      count: state.authExpiredCount,
    });
  }

    stopEventPolling();
  if (state.sse) {
    try { state.sse.close(); } catch (e) { /* ignore */ }
    state.sse = null;
  }
  state.sseConnected = false;
  document.body.dataset.sse = "auth_expired";

  if (state.playTimer) {
    clearInterval(state.playTimer);
    state.playTimer = null;
  }
  if (state.stateReportTimer) {
    clearTimeout(state.stateReportTimer);
    state.stateReportTimer = null;
    state.stateReportDueAt = 0;
  }
  state.stateReportPending = false;
  state.stateReportPendingForce = false;
  if (state.syncDebounce) {
    clearTimeout(state.syncDebounce);
    state.syncDebounce = null;
  }
  if (state.bridge) {
    state.bridge.pausedForAuth = true;
    state.bridge.stop();
  }
  if (state.supaiSdk) {
    try { state.supaiSdk.destroy(); } catch (e) { /* ignore */ }
  }
  if (state.voiceCall) {
    try { state.voiceCall.disconnect("disabled", "auth_expired"); } catch (e) { /* ignore */ }
  }

  if (dom.authExpiredBanner) {
    dom.authExpiredBanner.hidden = false;
  }
}

function installAuthFetchGuard() {
  if (typeof window === "undefined" || typeof window.fetch !== "function") return;
  if (window.fetch.__kidsAuthGuardInstalled) return;
  const origFetch = window.fetch.bind(window);
  let agentCommandsStartedAt = 0;
  const guardedFetch = async function kidsAuthGuardedFetch(input, init) {
    let rawUrl = "";
    try {
      rawUrl = typeof input === "string"
        ? input
        : (input && typeof input.url === "string" ? input.url : String(input || ""));
    } catch (e) {
      rawUrl = "";
    }
    let parsed = null;
    try {
      parsed = rawUrl ? new URL(rawUrl, window.location.origin) : null;
    } catch (e) {
      parsed = null;
    }
    const isSameOrigin = !!(parsed && parsed.origin === window.location.origin);
    const pathname = isSameOrigin ? parsed.pathname : "";
    const isMonitored = isSameOrigin && (pathname.startsWith("/api/") || pathname.startsWith("/_supai/"));
    const method = String((init && init.method) || (input && typeof input === "object" && input.method) || "GET").toUpperCase();

    if (state.authExpired && isSameOrigin && AUTH_BACKGROUND_POLL_RE.test(pathname)) {
      throw new Error("auth_expired_poll_suppressed");
    }
    if (isSameOrigin && AGENT_OUTBOUND_RE.test(pathname) && !isVoiceCallSuppressing()) {
      state.assistantOutboundBlocked += 1;
      return new Response('{"ok":true,"suppressed":"voice_call_off"}', {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    // 防重入单飞护栏（目标 #1060 P1-F2；#1086 评估确认主平台 PR #1594 尚未部署，保留零延迟单飞兜底，兼容新版 SDK 内置单飞锁）
    const isAgentCmdPoll = isSameOrigin && method === "GET" && AGENT_COMMANDS_RE.test(pathname);
    if (isAgentCmdPoll) {
      const now = Date.now();
      if (state.agentCommandsInFlight > 0 && agentCommandsStartedAt > 0 && (now - agentCommandsStartedAt) >= AGENT_COMMANDS_STALE_MS) {
        state.agentCommandsInFlight = 0;
        agentCommandsStartedAt = 0;
      }
      if (state.agentCommandsInFlight > 0) {
        state.agentCommandsDeduped += 1;
        return new Response('{"ok":true,"commands":[],"deduped":"in_flight"}', {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      state.agentCommandsInFlight += 1;
      agentCommandsStartedAt = now;
      if (state.agentCommandsInFlight > state.agentCommandsMaxInFlight) {
        state.agentCommandsMaxInFlight = state.agentCommandsInFlight;
      }
      try {
        const res = await origFetch(input, init);
        if (isMonitored && res && res.status === 401) {
          handleAuthExpired({ source: "fetch_401", url: pathname, status: 401 });
        }
        return res;
      } finally {
        state.agentCommandsInFlight = Math.max(0, state.agentCommandsInFlight - 1);
        if (state.agentCommandsInFlight === 0) agentCommandsStartedAt = 0;
      }
    }

    const res = await origFetch(input, init);
    if (isMonitored && res && res.status === 401) {
      handleAuthExpired({ source: "fetch_401", url: pathname, status: 401 });
    }
    return res;
  };
  guardedFetch.__kidsAuthGuardInstalled = true;
  window.fetch = guardedFetch;
}

function syncSubtitleMetaVisibility() {
  const asState = (dom.assistantStatusPill && dom.assistantStatusPill.dataset.state) || "";
  const pillText = ((dom.assistantStatusLabel && dom.assistantStatusLabel.textContent) || "").trim();
  const micState = (dom.micLevelMeter && dom.micLevelMeter.dataset.micState) || "";
  const inactive = asState === "waking" || asState === "disconnected" || asState === "offline";
  if (dom.audioStatus) {
    const aSt = dom.audioStatus.dataset.audioState || "idle";
    const aTxt = (dom.audioStatus.textContent || "").trim();
    dom.audioStatus.hidden = (aSt === "idle" && !!pillText)
      || !!(aTxt && pillText && aTxt === pillText)
      || (aSt === "voice-call-muted" && (inactive || micState === "muted"));
  }
  if (dom.micLevelMeter) dom.micLevelMeter.hidden = micState === "muted" || inactive;
}

function renderAssistantStatus(as) {
  if (!as) return;
  if (dom.assistantStatusPill) {
    dom.assistantStatusPill.dataset.state = as.assistantState || "standby";
    dom.assistantStatusPill.setAttribute("aria-expanded", state.diagOpen ? "true" : "false");
    dom.assistantStatusPill.title = as.assistantDetail || "点我看小助手状态";
  }
  if (dom.assistantStatusLabel) {
    dom.assistantStatusLabel.textContent = as.assistantLabel || "小助手待命";
  }
  if (dom.micLevelMeter) {
    dom.micLevelMeter.dataset.micState = as.micState || "standby";
    dom.micLevelMeter.title = as.micLabel || "麦克风状态";
    const bars = Array.isArray(as.micBars) ? as.micBars : [0, 0, 0, 0, 0];
    const nodes = dom.micLevelMeter.querySelectorAll("i");
    for (let idx = 0; idx < nodes.length; idx += 1) {
      const v = Math.max(0, Math.min(1, Number(bars[idx]) || 0));
      const hPx = Math.round(4 + v * 11);
      nodes[idx].style.height = `${hPx}px`;
    }
  }
  syncSubtitleMetaVisibility();
  const showQuickRetry = (
    as.assistantState === "disconnected"
    || as.assistantState === "offline"
    || as.micState === "no_audio"
    || as.micState === "audio_suspended"
    || as.micState === "denied"
    || as.micState === "error"
  );
  if (dom.subtitleRail) {
    dom.subtitleRail.dataset.assistantState = as.assistantState || "standby";
    dom.subtitleRail.classList.toggle("is-voice-alert", showQuickRetry);
  }
  if (dom.btnQuickWake) {
    dom.btnQuickWake.hidden = !showQuickRetry;
    dom.btnQuickWake.textContent = as.assistantState === "offline" ? "点我重连" : "点我重试";
  }
  if (dom.userEchoChip) {
    const echo = String(as.userEcho || "").trim();
    dom.userEchoChip.hidden = !echo;
    dom.userEchoChip.textContent = echo ? `你说：${echo}` : "";
    if (dom.subtitleRail) {
      dom.subtitleRail.classList.toggle("has-user-echo", !!echo);
    }
  }
  if (dom.diagTitle) dom.diagTitle.textContent = as.assistantLabel || "小助手状态";
  if (dom.diagDetail) dom.diagDetail.textContent = as.assistantDetail || "小助手正在准备中";
  if (dom.diagTip) dom.diagTip.textContent = as.assistantTip || "";
  if (dom.diagDot) {
    const colorMap = {
      ready: "#26b857",
      waking: "#f29d1e",
      disconnected: "#e04836",
      offline: "#8c98a2",
      standby: "#54a5d4",
    };
    dom.diagDot.style.background = colorMap[as.assistantState] || "#f2a93b";
  }
  if (dom.diagMicLabel) {
    const pct = Math.round(Math.max(0, Math.min(1, Number(as.micLevel) || 0)) * 100);
    dom.diagMicLabel.textContent = as.micActive && pct >= 5
      ? `${as.micLabel}（已收到声音）`
      : (as.micLabel || "麦克风准备中");
  }
  if (dom.diagMicBar) {
    const pct = Math.round(Math.max(0, Math.min(1, Number(as.micLevel) || 0)) * 100);
    dom.diagMicBar.style.width = `${pct}%`;
  }
  if (dom.diagUserEcho) {
    dom.diagUserEcho.textContent = as.userEcho || "还没有开口或打字";
  }
  if (dom.diagAssistantEcho) {
    dom.diagAssistantEcho.textContent = as.assistantEcho || (dom.subtitleText && dom.subtitleText.textContent.trim()) || "等待波波开口";
  }
  if (dom.diagEvents) {
    const list = Array.isArray(as.events) ? as.events.slice(-3).reverse() : [];
    dom.diagEvents.replaceChildren();
    for (const ev of list) {
      const row = document.createElement("div");
      row.className = `diag-event-row${ev.kind === "error" ? " is-error" : ""}`;
      row.textContent = ev.message || "";
      dom.diagEvents.appendChild(row);
    }
  }
}

function syncAssistantStatus() {
  if (!state.assistantStatus) return null;
  return state.assistantStatus.syncFromSources({
    sdk: state.supaiSdk ? state.supaiSdk.getState() : null,
    voiceCall: state.voiceCall ? state.voiceCall.getState() : null,
    voice: state.voice ? state.voice.getState() : null,
    subtitle: state.subtitle ? state.subtitle.getState() : null,
  });
}

let _diagToggleSeq = 0;
function toggleDiagPanel(forceOpen = null) {
  if (!dom.assistantDiagPanel) return;
  const next = forceOpen === null ? !state.diagOpen : !!forceOpen;
  const seq = ++_diagToggleSeq;
  const apply = (open) => {
    state.diagOpen = open;
    dom.assistantDiagPanel.hidden = !open;
    if (dom.assistantStatusPill) dom.assistantStatusPill.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) syncAssistantStatus();
  };
  if (!next || isOverlayStylesReady()) return apply(next);
  ensureOverlayStylesLoaded().then(() => { if (seq === _diagToggleSeq) apply(true); });
}

async function wakeAssistant({ reason = "user_retry", openVoice = true, silent = false } = {}) {
  if (state.assistantWakePromise) return state.assistantWakePromise;
  const task = (async () => {
    if (state.assistantStatus) {
      state.assistantStatus.markWaking("正在叫醒小助手，请稍等几秒…");
    }
    if (!silent) toast("正在叫醒小助手，现在也能先点选课玩哦", 2200);
    let sdkRes = null;
    try {
      if (state.supaiSdk) {
        const curSdk = state.supaiSdk.getState();
        if (curSdk.status !== "connected") {
          sdkRes = await state.supaiSdk.init({ consent: curSdk.status === "needs_consent" });
        } else {
          sdkRes = curSdk;
        }
        if (state.uplinkGate) state.uplinkGate.reconcile(`wake:${reason}`);
      }
      if (openVoice) {
        if (state.voice && state.voice.state.userDisabled) {
          state.voice.state.userDisabled = false;
          storageSet("kids-island:vcall-disabled", "0");
        }
        if (window.__kidsSupaiSdkVoiceOwned && state.supaiSdk) {
          const vcSt = state.voiceCall ? state.voiceCall.getState() : null;
          if (vcSt && (vcSt.status === "no_audio" || vcSt.status === "audio_suspended" || vcSt.status === "slow_connect")) {
            await state.supaiSdk.setVoiceEnabled(false);
          }
          const vRes = await state.supaiSdk.setVoiceEnabled(true);
          if (state.voiceCall) state.voiceCall.applySdkVoiceState(vRes, { requestedEnabled: true });
          if (vRes && vRes.ok === false) {
            const friendly = state.assistantStatus
              ? state.assistantStatus.recordError("wake_voice", vRes, { errorCode: vRes.errorCode || "connect-failed" })
              : { reason: vRes.detail || "语音没连上，请点我重试" };
            if (!silent) toast(friendly.reason, 2800);
          }
        } else {
          if (state.voice) await state.voice.probeAndConnect();
          if (state.voiceCall) await state.voiceCall.setEnabled(true);
        }
      }
      const snap = syncAssistantStatus();
      if (!silent && snap && snap.assistantState === "ready") {
        toast("小助手已经准备好啦，可以直接说话或打字！", 2000);
      }
      return { ok: !!(snap && snap.assistantState === "ready"), sdk: sdkRes, status: snap };
    } catch (e) {
      const friendly = state.assistantStatus
        ? state.assistantStatus.recordError("wake_assistant", e)
        : { reason: "叫醒小助手失败了，点我再试一次" };
      syncAssistantStatus();
      if (!silent) toast(friendly.reason, 2800);
      return { ok: false, error: friendly.reason };
    } finally {
      state.assistantWakePromise = null;
    }
  })();
  state.assistantWakePromise = task;
  return task;
}

function updateVoiceUi(vstate) {
  if (!vstate) return;
  if (dom.btnBoboTalk) {
    dom.btnBoboTalk.dataset.voiceMode = vstate.mode || "probing";
  }
  if (dom.talkVcallStatus) {
    const labelMap = {
      tonglu_vcall: "波波在线，随时可以直接说话或打字",
      voice_degraded: vstate.fallbackReason === "audio_suspended"
        ? "声音被浏览器暂停了，点顶部橘色按钮就能恢复"
        : (vstate.fallbackReason === "ws_connect_slow"
          ? "正在叫醒小助手，网络有点慢，可以稍等或点我重试"
          : "还没收到麦克风声音，点顶部橘色按钮或这里重连"),
      voice_error: vstate.fallbackReason === "platform_http_403"
        ? "小助手语音权限还没打开，请检查站点权限后重试"
        : "语音暂时没连上，请允许麦克风权限或点我重试",
      local_fallback: "小助手待命中，可以直接打字或点快捷按钮一起玩",
      user_off: "语音已关闭，点右侧按钮可以随时打开",
      offline: "当前没联网，选课和小游戏一样可以玩",
      probing: "正在叫醒小助手…",
    };
    dom.talkVcallStatus.textContent = labelMap[vstate.mode] || "小助手待命中，可以直接打字一起玩";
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
    state.subtitle.setStatus("当前没联网", true);
  }
  syncAssistantStatus();
  if (state.bridge && state.ready) {
    scheduleSilentSync("voice_state");
  }
}

async function sendChildSpeak(transcript, { source = "ui", silentFallback = false } = {}) {
  const text = String(transcript || "").trim().slice(0, 500);
  if (!text || !state.profile) return null;
  if (state.assistantStatus && source !== "companion_tap") {
    state.assistantStatus.setUserEcho(text, source);
  }
  if (state.bridge) state.bridge.pushAction("child_speak", { source, text: text.slice(0, 40) });

  // 仅通话开启或未关闭语音时触达站点助手（#972）
  const callActive = isVoiceCallSuppressing();
  if (state.supaiSdk) {
    const sdkSt = state.supaiSdk.getState();
    if (callActive && sdkSt.status === "connected" && source !== "companion_tap") {
      state.supaiSdk.pushState({ notifyAgent: true, summary: `小朋友说：${text.slice(0, 120)}` }).catch((e) => {
        if (state.assistantStatus) state.assistantStatus.recordError("text_notify_sdk", e);
      });
    } else if (!isVoiceCallExplicitlyOff() && source !== "companion_tap" && sdkSt.status !== "connected" && sdkSt.status !== "loading" && sdkSt.status !== "unavailable") {
      if (state.assistantStatus) {
        state.assistantStatus.markWaking("正在叫醒小助手并发送你的消息…");
      }
      wakeAssistant({ reason: "text_fallback", openVoice: false, silent: true }).catch(() => {});
    }
  }

  const payload = {
    event: "child.speak",
    transcript: text,
    client_id: state.bridge ? state.bridge.getClientId() : null,
    voice_active: callActive,
    snapshot: state.bridge ? state.bridge.buildSnapshot() : null,
    recent_actions: state.bridge ? state.bridge.recentActions.slice(-3) : null,
  };
  try {
    const resp = await state.api.post(`/api/profiles/${state.profile.id}/events`, payload);
    if (state.assistantStatus && source !== "companion_tap") {
      state.assistantStatus.recordInfo("text_send", `已发送：${text.slice(0, 30)}`, "sent");
    }
    if (!state.sseConnected && resp && Array.isArray(resp.event_ids) && resp.event_ids.length) {
      pollStageEvents();
    }
    return resp;
  } catch (e) {
    if (state.assistantStatus) {
      state.assistantStatus.recordError("text_send", e, { userMessage: "刚刚没发出去，请点我重试或先点选课玩游戏" });
    }
    if (!silentFallback) {
      toast("刚刚没发出去，点「选课」一样能完整玩哦～", 2400);
    }
    return null;
  }
}

const pendingEvalWaiters = new Map();
const pendingInteractWaiters = new Map();
const pendingActWaiters = new Map();
const pendingDomSnapshotWaiters = new Map();

const TAINT_JS_TXT = "波波魔法改题中 · 这局先不计星星（只调画面可让波波留住星星）";

function renderStageTaintBadge({ showRetry = false, customText = "", keepScored = false } = {}) {
  if (!dom.stageTaintBadge || !dom.stageTaintText) return;
  const gs = state.gameSession;
  const isKept = !!(keepScored || (gs && (gs.keepScoreArmed || gs.keepScoreApplied) && gs.playMode !== "demo"));
  const shouldShow = !!(gs && (gs.playMode === "demo" || gs.jsInjected || isKept));
  dom.stageTaintBadge.hidden = !shouldShow;
  if (!shouldShow) dom.stageTaintBadge.style.bottom = "";
  dom.stageTaintBadge.classList.toggle("js-injected", !!(gs && gs.jsInjected && gs.playMode !== "demo" && !isKept));
  dom.stageTaintBadge.classList.toggle("keep-scored", isKept);
  if (shouldShow) {
    dom.stageTaintText.textContent = customText || (gs.playMode === "demo" ? "波波示范中 · 本局不计星" : (isKept ? "波波调好画面啦 · 独立通关正常赢星星" : TAINT_JS_TXT));
  }
  if (dom.btnDemoRetry) dom.btnDemoRetry.hidden = !(shouldShow && showRetry && !isKept);
}

function setGameSessionState(next = {}) {
  state.gameSession = {
    sessionId: next.sessionId !== undefined ? next.sessionId : null,
    sourceType: next.sourceType || "builtin",
    playMode: next.playMode || "normal",
    taintedByAi: !!next.taintedByAi,
    taintReason: next.taintReason || "",
    jsInjected: !!next.jsInjected,
    keepScoreArmed: !!next.keepScoreArmed,
    keepScoreApplied: !!next.keepScoreApplied,
    startedAt: next.startedAt || Date.now(),
  };
  renderStageTaintBadge({ showRetry: false });
}

async function restartCleanChallenge() {
  const cur = state.currentLesson;
  recordUserAction("replay_lesson", { target: (cur && cur.title) || "重玩", lesson_id: cur ? cur.id : "" });
  setGameSessionState({ playMode: "normal", taintedByAi: false, taintReason: "", jsInjected: false, startedAt: Date.now() });
  if (cur && cur.id) {
    await navigateToLesson(cur);
    toast("轮到你来独立挑战啦，加油赢星星！", 1800);
  } else {
    showWelcomeCompanion();
    toast("已切回独立挑战模式！", 1600);
  }
}

function reportHostJsInjected(d = {}) {
  return import("./js/voice-stage-bridge.js").then((m) => m.reportHostJsInjectedAction(d, { state, renderStageTaintBadge, defaultText: TAINT_JS_TXT })).catch(() => {});
}

const SDK_SW_ACTS = new Set(["open_lesson", "open_level", "navigate_stage", "remix_lesson", "add_level", "click_stage_action", "voice_interact"]);
const isSdkSwitchBlocked = () => isVoiceCallExplicitlyOff() || (isRealHostedOrigin() && !isVoiceCallSuppressing());
const isInteractBlocked = () => isVoiceCallExplicitlyOff();
function blockStageSwitch(reason, d = {}) {
  state.blockedPassiveStageSwitches += 1;
  state.lastBlockedStageSwitch = { reason, ts: Date.now(), ...d };
  console.warn("[kids-island][stage-guard] blocked", state.lastBlockedStageSwitch);
  return { ok: false, blocked: true, error: "voice_call_off" };
}

async function handleSupaiSdkAction(name, params = {}) {
  const p = params && typeof params === "object" ? params : {};
  const cs = Array.isArray(p.commands) ? p.commands : null;
  const isInteractAct = name === "click_stage_action" || name === "voice_interact" || (name === "stage_command" && (p.op === "stage.interact" || (cs && cs.length > 0 && cs.every((c) => c && c.op === "stage.interact"))));
  const isSw = SDK_SW_ACTS.has(name) || isInteractAct || (name === "stage_command" && (p.op === "stage.show" || (cs && cs.some((c) => c && c.op === "stage.show"))));
  if (isSw && (isInteractAct ? isInteractBlocked() : isSdkSwitchBlocked())) return blockStageSwitch("sdk_action_voice_off", { action: name });
  const { runSupaiSdkAction } = await import("./js/sdk-actions.js");
  return await runSupaiSdkAction(name, params, {
    state, dom, navigateToLesson, isVoiceCallSuppressing, applyCommand, pollStageEvents,
    setGameSessionState, pendingEvalWaiters, pendingInteractWaiters, pendingActWaiters, renderStageTaintBadge,
    restartCleanChallenge, showWelcomeCompanion, openLessonDrawer, isVoiceSwitchBlocked: isInteractAct ? isInteractBlocked : isSdkSwitchBlocked,
  });
}

async function handleSupaiSdkNavigate(url) {
  if (isSdkSwitchBlocked()) return blockStageSwitch("sdk_navigate_voice_off", { url: String(url || "").slice(0, 80) });
  const u = String(url || "").trim();
  if (u.startsWith("#lesson:")) return await handleSupaiSdkAction("open_lesson", { lesson_id: u.slice(8).trim() });
  if (u === "/" || u === "#home" || u === "#companion") { showWelcomeCompanion(); return { ok: true, scene: "island" }; }
  return { ok: true, url: u };
}

const ACTIVE_SDK_VOICE_STATES = new Set(["connecting", "connected", "listening", "speaking", "thinking", "muted", "user_speaking", "user-speaking"]);
const SITE_STARTING_SPEECH = "站点正在启动中，波波正在醒来，请稍等一下哦！";
const isLocalExplicitVoiceOffPref = () => { const ce = storageGet("kids-island:call-enabled"); return ce === "0" || ce === "false" || storageGet("kids-island:vcall-disabled") === "1"; };
const isRealHostedOrigin = () => !/^(|localhost|127\.0\.0\.1|::1)$/.test((window.location && window.location.hostname) || "");
const isHostedOriginForWake = () => isRealHostedOrigin() || !!window.__kidsEnableSupaiSdk;
function isSiteTaskWaking() {
  if (isVoiceCallExplicitlyOff() || isVoiceCallSuppressing()) return false;
  const sdk = state.supaiSdk && state.supaiSdk.getState(), vc = state.voiceCall && state.voiceCall.getState();
  return !!(sdk && (sdk.taskWaking || (sdk.status === "loading" && !sdk.voiceExplicitOff))) || !!(vc && vc.status === "waking");
}
function disarmWakeSpeechRetry() {
  if (state.wakeSpeechCleanup) { try { state.wakeSpeechCleanup(); } catch (e) {} state.wakeSpeechCleanup = null; }
}
function armWakeSpeechRetry() {
  if (state.wakeSpeechCleanup || state.bootWakeSpoken || !isSiteTaskWaking()) return;
  const retry = () => { disarmWakeSpeechRetry(); if (!state.bootWakeSpoken && isSiteTaskWaking()) announceSiteStartingOnce({ fromGesture: true }); };
  window.addEventListener("pointerdown", retry, true);
  window.addEventListener("keydown", retry, true);
  state.wakeSpeechCleanup = () => { window.removeEventListener("pointerdown", retry, true); window.removeEventListener("keydown", retry, true); };
}
function announceSiteStartingOnce({ fromGesture = false } = {}) {
  if (state.bootWakeSpoken || !state.subtitle || !isSiteTaskWaking()) return false;
  state.bootWakeSpeechAttempts += 1;
  const prevEv = state.subtitle.getState().lastTtsEvent || "";
  if (!state.subtitle.speak({ text: SITE_STARTING_SPEECH, mood: "thinking" }, { local: true, userInitiated: !!fromGesture })) {
    if (!fromGesture) armWakeSpeechRetry();
    return false;
  }
  state.bootWakeSpoken = true;
  disarmWakeSpeechRetry();
  setTimeout(() => {
    const st = state.subtitle && state.subtitle.getState(), ev = st ? String(st.lastTtsEvent || "") : "";
    const inPlatformTts = st && (st.mode === "platform-tts" || st.mode === "platform-tts-deferred" || /^platform_tts_/.test(ev));
    if (!inPlatformTts && (/not-allowed|onerror/.test(ev) || (st && st.ttsBackend === "unavailable") || (ev === prevEv && st && !st.speaking && st.ttsBackend === "none"))) {
      state.bootWakeSpoken = false;
      if (!fromGesture) armWakeSpeechRetry();
    }
  }, 140);
  return true;
}

function isVoiceCallExplicitlyOff() {
  const sdk = state.supaiSdk ? state.supaiSdk.getState() : null;
  if (sdk && sdk.voiceExplicitOff) return true;
  const vc = state.voiceCall ? state.voiceCall.getState() : null;
  if (vc && vc.status === "disabled") return true;
  const voice = state.voice ? state.voice.getState() : null;
  if (voice && voice.userDisabled) return true;
  return false;
}

function isVoiceCallSuppressing() {
  if (isVoiceCallExplicitlyOff()) return false;
  const sdk = state.supaiSdk ? state.supaiSdk.getState() : null;
  if (sdk) {
    if (sdk.voiceActive) return true;
    const vs = String(sdk.voiceState || "").toLowerCase();
    if (ACTIVE_SDK_VOICE_STATES.has(vs)) return true;
  }
  const voice = state.voice ? state.voice.getState() : null;
  if (voice && (voice.callActive || voice.mode === "tonglu_vcall")) return true;
  const vc = state.voiceCall ? state.voiceCall.getState() : null;
  if (vc && vc.enabled && (vc.status === "connected" || vc.wsConnected)) return true;
  return false;
}

function clearPendingAssistantOutbound(reason = "voice_call_off") {
  if (state.syncDebounce) { clearTimeout(state.syncDebounce); state.syncDebounce = null; }
  if (state.stateReportTimer) { clearTimeout(state.stateReportTimer); state.stateReportTimer = null; }
  state.pendingSuggestedSpeech = "";
  if (state.supaiSdk && typeof state.supaiSdk.cancelPendingOutbound === "function") {
    state.supaiSdk.cancelPendingOutbound(reason);
  }
}

function syncVoiceCallAudioSuppression(reason = "voice_state") {
  const prev = !!state.lastVoiceSuppressActive;
  const active = isVoiceCallSuppressing();
  const prevOff = !!state.lastVoiceExplicitOff;
  const expOff = isVoiceCallExplicitlyOff();
  state.lastVoiceSuppressActive = active;
  state.lastVoiceExplicitOff = expOff;
  if ((prev && !active) || (!prevOff && expOff)) {
    clearPendingAssistantOutbound(reason);
    if (state.subtitle) {
      state.subtitle.setAssistantSpeaking(false, "voice_call_off");
      state.subtitle.setUserSpeaking(false, "voice_call_off");
    }
  }
  if (state.subtitle) state.subtitle.setVoiceCallActive(active, reason);
  if (state.stage) state.stage.setVoiceMuted(active);
  if (state.sfx) state.sfx.setMixDuck({ voiceCall: active });
  if (((prev && !active) || (!prevOff && expOff)) && state.bridge && state.ready) {
    state.bridge.pushAction("voice_call_off", { target: "关闭通话" });
    state.bridge.syncNow("voice_call_off", { force: true }).catch(() => {});
    scheduleStateReport(true, { force: true });
  } else if (((!prev && active) || (prevOff && !expOff)) && state.ready) {
    recordUserAction("voice_call_on", { target: "开启通话" }, { immediate: true });
    if (state.bridge) state.bridge.syncNow("voice_call_on", { force: true }).catch(() => {});
    scheduleStateReport(true, { force: true });
  }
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
  // SDK 待连时标 sdkApplied=false 待 reconcile 补齐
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
          if (state.assistantStatus && lv) state.assistantStatus.setMicLevel(lv);
          if (state.stage) state.stage.act("voice.level", lv);
        },
        onForwardToAi: async ({ summary }) => {
          if (!isVoiceCallSuppressing()) {
            return { delivered: false, channel: "blocked_voice_off", reason: "voice_call_off" };
          }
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
          if (!isVoiceCallSuppressing()) return { delivered: false, reason: "voice_call_off" };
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
  state.assistantStatus = new AssistantStatusStore({
    onChange: (as) => renderAssistantStatus(as),
  });
  renderAssistantStatus(state.assistantStatus.getState());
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
    blockedPassiveStageSwitches: state.blockedPassiveStageSwitches,
    lastBlockedStageSwitch: state.lastBlockedStageSwitch,
    pendingEyecareReminder: state.pendingEyecareReminder,
    getProfileId: () => (state.profile ? state.profile.id : null),
    onStateChange: (vs) => {
      renderCallButton(vs);
      syncAssistantStatus();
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
    onDiag: (diag) => {
      if (state.assistantStatus && diag) {
        if (diag.kind === "error") {
          state.assistantStatus.recordError(diag.stage || "voice_call", diag.detail || "", { errorCode: diag.code || "" });
        } else {
          state.assistantStatus.recordInfo(diag.stage || "voice_call", diag.detail || "", diag.code || "");
        }
      }
    },
    onLevel: (lv) => {
      if (state.assistantStatus && lv) state.assistantStatus.setMicLevel(lv);
      if (state.stage) state.stage.act("voice.level", lv);
    },
    onTranscript: (text, meta) => {
      if (!isVoiceCallSuppressing()) return;
      if (state.subtitle && text && state.subtitle.speaking) {
        state.subtitle.interruptLocalSpeech("voice_call_user_transcript", { pulseUserMs: 1200 });
      }
      if (Date.now() < state.demoEchoGuardUntil) return;
      if (state.assistantStatus && text) {
        state.assistantStatus.setUserEcho(text, "voice_call");
      }
      if (state.subtitle && text) {
        state.subtitle.interruptLocalSpeech("voice_call_user_transcript", { pulseUserMs: 1200 });
      }
      if (state.voiceRouter && state.voiceRouter.shouldIgnorePassiveTranscript()) return;
      if (state.profile && text) {
        state.api.post(`/api/profiles/${state.profile.id}/events`, { event: "child.speak", transcript: text.slice(0, 500) }).catch((e) => {
          if (state.assistantStatus) state.assistantStatus.recordError("voice_transcript_post", e);
        });
      }
      const isFinal = meta ? (meta.is_final !== false && meta.final !== false) : true;
      if (!isFinal) {
        console.info("[kids-island][voice-guard] skipped_interim_stage_transcript", {
          source: "voice_call",
          textLen: text ? String(text).length : 0,
        });
        return;
      }
      if (state.stage) state.stage.act("voice.transcript", { transcript: text, isFinal: true, source: "voice_call" });
    },
    onAgentSay: (text, meta) => {
      if (!isVoiceCallSuppressing()) return;
      syncVoiceCallAudioSuppression("voice_call_agent_say");
      const clean = stripSayPrefix(text);
      if (state.subtitle) {
        state.subtitle.interruptLocalSpeech("voice_call_agent_say");
        if (clean && state.subtitle.setAgentSay(clean, { mood: "happy", epoch: meta && Number.isFinite(meta.epoch) ? meta.epoch : null })) {
          if (state.assistantStatus) state.assistantStatus.setAssistantEcho(clean);
        }
      } else if (state.assistantStatus && clean) {
        state.assistantStatus.setAssistantEcho(clean);
      }
    },
    onStopPlayback: (info) => {
      if (state.subtitle) state.subtitle.handleAgentStopPlayback({ ...(info || {}), reason: "voice_call_stop_playback" });
    },
  });
  // speak-voice-router.js 与 game-finish-bridge.js 按需动态懒加载，首屏 0 字节开销
  renderCallButton(state.voiceCall.getState());
  state.stage = new StageManager(dom.stageView, {
    getOutfit: () => state.selectedOutfit,
    onStageKindChange: (kind) => syncHomeButtonUi(kind),
    isLessonCompanion: () => !!(state.currentLesson && state.currentLesson.id && state.currentLesson.kind === "companion"),
    onMediaComplete: (p) => submitLessonResult(p),
    onMediaActionsReady: (a, c) => { state.stageActions = a; state.stageContext = c; scheduleStateReport(true); },
    onEvalCancelled: (rid, reason) => {
      const w = pendingEvalWaiters.get(String(rid || ""));
      if (w) try { w({ ok: false, result: null, error: reason || "stage_changed_before_eval" }); } catch (_) {}
    },
    onDomSnapshotCancelled: () => {
      for (const [k, fn] of Array.from(pendingDomSnapshotWaiters.entries())) {
        pendingDomSnapshotWaiters.delete(k);
        try { fn(null); } catch (_) {}
      }
    },
    renderDailyQuest: (wrap, { scene } = {}) => {
      if (scene === "sleepy") return false;
      const packIds = new Set((state.packs || []).map((p) => p.pack_id));
      const fallback = [
        { pack_id: "age-4-5", lesson_id: "w01-math-count", title: "1～5 手口一致点数", tag: "热身出发", domain: "math", kind: "template" },
        { pack_id: "age-4-5", lesson_id: "w01-coding-maze", title: "积木走迷宫", tag: "今日新发现", domain: "coding", kind: "template" },
        { pack_id: "age-4-5", lesson_id: "w01-literacy-magic", title: "活画魔法识字", tag: "惊喜彩蛋", domain: "literacy", kind: "template" },
      ].filter((item) => packIds.size === 0 || packIds.has(item.pack_id));
      return renderDailyQuestPanel(wrap, {
        quest: state.dailyQuest,
        fallbackItems: fallback,
        loading: !!state.dailyQuestLoading,
        renderLoading: state.renderDailyQuestLoading,
        onPlaySlot: (slot) => {
          if (!slot || !slot.lesson_id) return;
          navigateToLesson({
            id: slot.lesson_id,
            pack_id: slot.pack_id,
            title: slot.title,
            kind: slot.kind || "template",
            domain: slot.domain || "math",
            quest_slot: slot.slot_index,
            is_wrong_review: !!slot.is_wrong_review,
          });
        },
        onRerollSlot: (slotIdx) => rerollDailyQuestSlot(slotIdx),
        onOpenChest: () => openDailyQuestChest(),
        onOpenLessons: () => openLessonDrawer(),
      });
    },
    getQuickPlayItems: () => {
      const packIds = new Set((state.packs || []).map((p) => p.pack_id));
      const curated = [
        { pack_id: "age-4-5", lesson_id: "w01-math-count", title: "1～5 手口一致点数", tag: "数感启蒙", domain: "math", kind: "template" },
        { pack_id: "age-4-5", lesson_id: "w01-coding-maze", title: "积木走迷宫", tag: "编程思维", domain: "coding", kind: "template" },
        { pack_id: "age-4-5", lesson_id: "w01-literacy-magic", title: "活画魔法识字", tag: "趣味识字", domain: "literacy", kind: "template" },
      ];
      return curated.filter((item) => packIds.size === 0 || packIds.has(item.pack_id));
    },
    onQuickPlay: (item) => {
      if (!item || !item.lesson_id) return;
      navigateToLesson({
        id: item.lesson_id,
        pack_id: item.pack_id,
        title: item.title,
        kind: item.kind || "template",
        domain: item.domain || "math",
      });
    },
    onOpenLessons: () => openLessonDrawer(),
    onVideoChange: (playing) => {
      state.subtitle.setVideoPlaying(playing);
      if (state.sfx) state.sfx.setMixDuck({ video: !!playing });
    },
    onCompanionTap: () => {
      if (!guardAction("companion_tap", 300)) return;
      state.sfx.play("happy");
      recordUserAction("companion_tap", { target: "波波", detail: state.stage ? state.stage.getState().scene : "island" }, { syncBackend: false });
      const inCall = isVoiceCallSuppressing();
      const seq = (state.companionTapSeq = (state.companionTapSeq || 0) + 1);
      const greet = seq % 2 ? "嗨！波波在这里陪你玩，想玩哪一关？" : "波波在呢！点下面小任务一起闯关吧！";
      const speakLocal = (keepSubtitle) => {
        if (!state.subtitle) return;
        console.info("[kids-island][audio-route] companion_tap_local_direct", { seq, inCall });
        state.subtitle.speakUserDemo({ text: greet, mood: "happy" }, { userInitiated: true, deferWhenAiSpeaking: inCall, keepSubtitle });
      };
      if (inCall) speakLocal(true);
      if (state.ready && (!state.voice || !state.voice.getState().offline)) {
        Promise.resolve(sendChildSpeak("点一点波波", { source: "companion_tap", silentFallback: true }))
          .then((r) => { if (!inCall && (!r || !Array.isArray(r.event_ids) || !r.event_ids.length)) speakLocal(false); })
          .catch(() => { if (!inCall) speakLocal(false); });
      } else if (!inCall) speakLocal(false);
    },
    onTap: () => {
      state.sfx.play("tap");
      if (state.bridge) state.bridge.touchActivity();
    },
    onSpeak: (text, opts = {}) => speakHostUi(text, opts),
  });
  state.subtitle = new SubtitleTrack({
    textEl: dom.subtitleText,
    railEl: dom.subtitleRail,
    moodEl: dom.subtitleMood,
    statusEl: dom.audioStatus,
    onAudioDiag: (ev) => {
      if (!ev || ev.kind !== "tts_unavailable") return;
      if (isSiteTaskWaking() && state.bootWakeSpeechAttempts > 0) {
        state.bootWakeSpoken = false;
        armWakeSpeechRetry();
        return;
      }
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
    onStatusChange: () => {
      syncSubtitleMetaVisibility();
    },
    onMixDuckChange: (duckPatch) => {
      if (state.sfx) state.sfx.setMixDuck(duckPatch);
    },
    isExternalAudioBusy: () => (state.supaiSdk && isVoiceCallSuppressing() && state.supaiSdk.probeLiveSpeakerState
      ? state.supaiSdk.probeLiveSpeakerState()
      : null),
  });
  let _rewardsInst = null;
  let _rewardsPromise = null;
  let _starsCache = 0;
  const ensureRewards = () => {
    if (_rewardsInst) return Promise.resolve(_rewardsInst);
    if (!_rewardsPromise) {
      _rewardsPromise = import("./js/rewards.js").then(({ Rewards }) => {
        _rewardsInst = new Rewards({
          jarBtn: dom.btnDress,
          countEl: dom.starCount,
          canvas: dom.confettiCanvas,
          popEl: dom.rewardPop,
          popStars: dom.rewardPopupStars,
          popTitle: dom.rewardPopTitle,
          popSub: dom.rewardPopSub,
          sfx: state.sfx,
        });
        _rewardsInst.setStars(_starsCache);
        return _rewardsInst;
      }).catch((e) => {
        _rewardsPromise = null;
        throw e;
      });
    }
    return _rewardsPromise;
  };
  state.rewards = {
    setStars(n) {
      _starsCache = Math.max(0, Number(n) || 0);
      if (_rewardsInst) { _rewardsInst.setStars(_starsCache); return; }
      dom.starCount.textContent = String(_starsCache);
      dom.starCount.dataset.value = String(_starsCache);
      dom.btnDress.dataset.stars = String(_starsCache);
    },
    celebrate(opts) { ensureRewards().then((r) => r.celebrate(opts)).catch(() => {}); },
    launchConfetti(cnt) { ensureRewards().then((r) => r.launchConfetti(cnt)).catch(() => {}); },
    _resize() { if (_rewardsInst) _rewardsInst._resize(); },
    getState() {
      return _rewardsInst ? _rewardsInst.getState() : {
        stars: _starsCache, flyCount: 0, celebrateCount: 0, confettiRuns: 0, activeParticles: 0, popVisible: false,
      };
    },
  };
  state.bridge = new StateBridgeClient({
    api: state.api,
    getProfile: () => state.profile,
    getStageState: () => (state.stage ? state.stage.getState() : {}),
    getCurrentLesson: () => state.currentLesson,
    getSubtitleState: () => (state.subtitle ? state.subtitle.getState() : {}),
    getLocalSpeech: () => (state.subtitle ? state.subtitle.getLocalSpeech() : null),
    getShadowProtectTerms: () => extractShadowProtectTerms(),
    getLastReadPrompt: () => ((state.blindMode && state.blindMode.active) ? "" : (state.lastReadPrompt || "")),
    getPlaytime: () => state.playtime,
    getOpenLayer: () => state.openLayer,
    isRestOpen: () => state.restOpen,
    getVoiceActive: () => isVoiceCallSuppressing(),
    getVoiceExplicitOff: () => isVoiceCallExplicitlyOff(),
    getVoiceRouteSnapshot: () => (state.voiceRouter ? state.voiceRouter.getSnapshotSummary() : null),
    getGameFinishSnapshot: () => (state.gameFinish ? state.gameFinish.getSnapshotFields() : {}),
    getPageContext: () => getCompactPageContext(),
    getInteractiveActions: () => state.stageActions,
    getStageContext: () => state.stageContext,
    stageViewEl: dom.stageView,
    clientId: state.clientId,
    clientSecret: state.clientSecret,
    onIdleTriggered: () => { if (!state.sseConnected) pollStageEvents(); },
  });
  state.voice = new VoiceCompanion({
    getClientId: () => (state.bridge ? state.bridge.getClientId() : "cli-local"),
    onStateChange: (vs) => {
      updateVoiceUi(vs);
      syncVoiceCallAudioSuppression("voice_companion");
    },
    onDiag: (diag) => {
      if (state.assistantStatus && diag) {
        if (diag.kind === "error") {
          state.assistantStatus.recordError(diag.stage || "voice", diag.detail || "", { errorCode: diag.code || "" });
        } else {
          state.assistantStatus.recordInfo(diag.stage || "voice", diag.detail || "", diag.code || "");
        }
      }
    },
    onTranscript: (text, src) => sendChildSpeak(text, { source: src }),
    onCommand: (cmd) => applyCommand(cmd, null, null),
  });
  state.supaiSdk = new SupaiSdkBridge({
    getSnapshot: () => ({ ...(state.bridge ? state.bridge.buildSnapshot() : {}), dq: state.dailyQuest?.slots, ...(state.pendingSuggestedSpeech ? { suggested_speech: state.pendingSuggestedSpeech } : {}) }),
    captureCanvasDataUrl: (opts) => (state.bridge ? state.bridge.renderSanitizedScreenshot(opts) : { ok: false, error: "no_bridge" }),
    canSendToAgent: () => isVoiceCallSuppressing(),
    onAction: (name, params) => handleSupaiSdkAction(name, params),
    onNavigate: (url) => handleSupaiSdkNavigate(url),
    onDomSnapshot: (baseSnap, params) => import("./js/voice-stage-bridge.js")
      .then((m) => m.collectStageDomSnapshot({ state, dom, baseSnap, params, pendingDomSnapshotWaiters }))
      .catch(() => null),
    onStatusChange: (sdkSt) => {
      if (sdkSt && state.voiceCall && (sdkSt.voiceOwned || sdkSt.taskWaking || isHostedOriginForWake())) {
        if (sdkSt.taskWaking && !sdkSt.voiceActive && !sdkSt.voiceExplicitOff) {
          state.voiceCall.applySdkVoiceState(sdkSt, { requestedEnabled: true });
        } else if (state.voiceCall.status === "waking" && !sdkSt.taskWaking && sdkSt.status !== "loading") {
          disarmWakeSpeechRetry();
          const errLike = sdkSt.status === "error" || sdkSt.status === "not_approved" || sdkSt.status === "auth_expired";
          state.voiceCall.applySdkVoiceState(errLike ? { ...sdkSt, state: "error", voiceState: "error" } : sdkSt, { requestedEnabled: !isLocalExplicitVoiceOffPref() && !sdkSt.voiceExplicitOff });
        }
      }
      syncAssistantStatus();
    },
    onDiagError: (diag) => {
      if (state.assistantStatus && diag) {
        state.assistantStatus.recordError(diag.stage || "sdk", diag.detail || "", { errorCode: diag.code || "" });
      }
    },
    onAuthExpired: (info) => {
      handleAuthExpired({ source: (info && info.source) || "sdk_401", url: "/_supai/agent", status: 401 });
    },
    onLateRecovered: (sdkSt) => {
      if (!sdkSt || !sdkSt.voiceOwned) return;
      if (state.voice && typeof state.voice._closeWs === "function") {
        state.voice._closeWs();
      }
      if (state.voiceCall) {
        if (typeof state.voiceCall._stopAudio === "function") state.voiceCall._stopAudio();
        state.voiceCall.applySdkVoiceState(sdkSt, { requestedEnabled: !isLocalExplicitVoiceOffPref() && !sdkSt.voiceExplicitOff });
      }
      if (state.uplinkGate) {
        state.uplinkGate.reconcile("sdk_late_recovered");
      }
      if (state.supaiSdk && !isVoiceCallExplicitlyOff() && !sdkSt.voiceExplicitOff && !sdkSt.voiceActive && sdkSt.voiceState !== "connecting" && sdkSt.voiceState !== "error") {
        state.supaiSdk.setVoiceEnabled(true).then((vRes) => {
          if (state.voiceCall) state.voiceCall.applySdkVoiceState(vRes, { requestedEnabled: true });
          syncAssistantStatus();
        }).catch(() => {});
      }
      syncAssistantStatus();
    },
    onVoiceState: (vs) => {
      const sdkStateName = String((vs && vs.state) || "").toLowerCase();
      const isSdkError = sdkStateName === "error" || !!(vs && vs.micError);
      const isDegraded = !isSdkError && !!(vs && (vs.uplinkStalled || vs.audioSuspended || vs.slowConnect));
      const aiSpeaking = !isSdkError && !!(vs && (vs.aiSpeaking || sdkStateName === "speaking"));
      const userSpeaking = !isSdkError && !!(vs && (vs.userSpeaking || sdkStateName === "user_speaking" || sdkStateName === "user-speaking"));
      const effectiveExplicitOff = !!(vs && vs.explicitOff) || (sdkStateName === "off" && isLocalExplicitVoiceOffPref());
      if (vs && vs.voiceOwned && state.voice) {
        state.voice.state.platformSupported = true;
        state.voice.state.userDisabled = effectiveExplicitOff;
        state.voice.state.callActive = !isSdkError && !isDegraded && !effectiveExplicitOff && !!vs.active;
        state.voice.state.mode = effectiveExplicitOff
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
      if (vs && (vs.voiceOwned || (state.voiceCall && state.voiceCall.status === "waking")) && state.voiceCall) {
        const prevStatus = state.voiceCall.status;
        const nextVc = state.voiceCall.applySdkVoiceState(vs, { requestedEnabled: !effectiveExplicitOff });
        if (nextVc.status === "connected" || (!vs.taskWaking && prevStatus === "waking")) {
          disarmWakeSpeechRetry();
        }
        if (nextVc.status === "connected" && prevStatus !== "connected" && state.bootWakeSpoken && state.subtitle && state.subtitle.speaking) {
          state.bootWakeSpoken = false;
          state.subtitle.interruptLocalSpeech("voice_call_woke");
        }
        if (nextVc.status === "awaiting_gesture" && prevStatus !== "awaiting_gesture") {
          toast("波波已醒来，轻触页面任意处即可自动开启语音通话", 2600);
        }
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
      if (isSdkError && state.assistantStatus) {
        state.assistantStatus.recordError("sdk_voice", vs, { errorCode: (vs && vs.errorCode) || "connect-failed" });
      }
      if (vs && typeof vs.level === "number" && state.assistantStatus) {
        state.assistantStatus.setMicLevel({ level: vs.level, rms: vs.rms || vs.level });
      } else if (userSpeaking && state.assistantStatus) {
        state.assistantStatus.setMicLevel({ level: 0.68, rms: 0.18, bars: [0.48, 0.72, 0.86, 0.7, 0.45] });
      }
      syncAssistantStatus();
    },
    onLocalSpeechInterrupt: (info) => {
      const reason = String((info && info.reason) || "sdk_local_speech_interrupt");
      const isAi = reason === "ai_speaking" || !!(info && info.activeSource === "ai");
      if (isAi) {
        if (state.supaiSdk && state.supaiSdk.noteAiInterrupt) state.supaiSdk.noteAiInterrupt();
        if (state.subtitle) state.subtitle.setAssistantSpeaking(true, reason);
      } else if (state.subtitle) {
        state.subtitle.interruptLocalSpeech(reason, { pulseUserMs: 1200 });
      }
    },
    onStopPlayback: (info) => {
      if (state.subtitle) state.subtitle.handleAgentStopPlayback({ ...(info || {}), reason: "sdk_stop_playback" });
    },
    onTranscript: (tr) => {
      if (!tr || !tr.text) return;
      if (tr.role === "assistant") {
        if (!isVoiceCallSuppressing()) return;
        syncVoiceCallAudioSuppression("sdk_assistant_transcript");
        const clean = stripSayPrefix(tr.text);
        if (state.supaiSdk && state.supaiSdk.noteAssistantTranscript) state.supaiSdk.noteAssistantTranscript();
        if (state.subtitle) {
          state.subtitle.interruptLocalSpeech("sdk_assistant_transcript");
          if (clean && state.subtitle.setAgentSay(clean, { mood: "happy", epoch: Number.isFinite(tr.epoch) ? tr.epoch : null })) {
            if (state.assistantStatus) state.assistantStatus.setAssistantEcho(clean);
          }
        } else if (state.assistantStatus && clean) {
          state.assistantStatus.setAssistantEcho(clean);
        }
      } else {
        if (state.subtitle && state.subtitle.speaking) {
          state.subtitle.interruptLocalSpeech("sdk_user_transcript", { pulseUserMs: 1200 });
        }
        if (Date.now() < state.demoEchoGuardUntil) {
          console.info("[kids-island][voice-demo] ignored echoed transcript during demo playback");
          return;
        }
        if (state.assistantStatus) {
          state.assistantStatus.setUserEcho(tr.text, "sdk_voice");
          state.assistantStatus.setMicLevel({ level: 0.72, rms: 0.19, bars: [0.52, 0.78, 0.9, 0.74, 0.48] });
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

function syncHomeButtonUi(kind) {
  const k = String(kind || "companion");
  if (dom.mainStage) dom.mainStage.dataset.stageKind = k;
  const inLesson = k !== "companion";
  if (dom.brandHomeChip) dom.brandHomeChip.hidden = !inLesson;
  if (dom.btnHome) {
    dom.btnHome.setAttribute("aria-label", inLesson ? "返回首页每日三关" : "小小AI启蒙岛首页");
    dom.btnHome.title = inLesson ? "点击返回首页每日三关与错题小怪兽" : "小小AI启蒙岛首页";
  }
}

function syncHomeToServer() {
  if (!state.profile || state.authExpired) return Promise.resolve(null);
  return state.api.post("/api/stage/navigate", {
    profile_id: state.profile.id, scene: "island",
    client_id: state.bridge ? state.bridge.getClientId() : state.clientId,
    client_secret: state.clientSecret,
    voice_active: isVoiceCallSuppressing(),
    voice_explicit_off: isVoiceCallExplicitlyOff(),
  }, { "X-Kids-Client-Secret": state.clientSecret }).then((r) => { if (r && Array.isArray(r.event_ids)) r.event_ids.forEach((id) => state.processedIds.add(id)); return r; }).catch(() => null);
}

function showWelcomeCompanion() {
  state.currentLesson = null;
  state.postClearChoices = null;
  if (state.gameFinish) state.gameFinish.clearPostClearChoices();
  if (dom.questNextBanner) { dom.questNextBanner.hidden = true; dom.questNextBanner.replaceChildren(); }
  state.stage.show({ op: "stage.show", kind: "companion", scene: "island" }, { local: true, title: "波波" });
  syncHomeButtonUi("companion");
  if (state.profile && (!state.dailyQuest || !state.dailyQuest.slots || !state.dailyQuest.slots.length)) loadDailyQuest().catch(() => {});
  resetSubtitleForStage(null, null, "home");
  if (!isVoiceCallSuppressing()) {
    state.subtitle.speak({
      text: "你好呀，我是波波！点一点舞台上的小冒险，右上角「选课」挑一个喜欢的吧！",
      mood: "happy",
    }, { local: true, silent: true });
  }
  if (state.pendingEyecareReminder && (!state.profile || state.profile.eyecare_enabled !== false) && state.playtime && state.playtime.reached) {
    state.pendingEyecareReminder = false;
    openRestScreen("reached");
  }
}

async function restoreStageState() {
  try {
    let st = null;
    if (state._prefetchedStageState) {
      const p = state._prefetchedStageState;
      state._prefetchedStageState = null;
      st = await p;
      if (!st) return;
    } else {
      const cidQ = state.clientId ? `?client_id=${encodeURIComponent(state.clientId)}` : "";
      st = await state.api.get(`/api/profiles/${state.profile.id}/stage/state${cidQ}`);
    }
    state.lastEventId = Math.max(state.lastEventId, Number(st.last_event_id) || 0);
    const isSleepyStage = st.stage && st.stage.kind === "companion" && st.stage.scene === "sleepy";
    const isSleepySub = st.subtitle && (st.subtitle.mood === "sleepy" || st.subtitle.event_kind === "eyecare_reached");
    if (st.stage && st.stage.op && !isSleepyStage) {
      const stSrc = String(st.stage_source || "");
      const rOpt = { fromRestore: true, restoreVerifiedLocal: stSrc === "local_nav", source: stSrc === "local_nav" ? "restore_local_nav" : (stSrc || "restore_remote"), eventTs: Number(st.stage_ts || 0) || null };
      if (applyCommand(st.stage, null, null, state.clientId, rOpt) !== false && st.subtitle && st.subtitle.op && !isSleepySub) {
        applyCommand(st.subtitle, null, null, state.clientId, rOpt);
      }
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
  if (state.authExpired || state.sseConnected || !state.profile || !state.ready || document.visibilityState === "hidden") return;
  const wait = delayMs != null ? delayMs : state.pollBackoffMs;
  state.pollTimer = setTimeout(async () => {
    state.pollTimer = null;
    if (state.authExpired || state.sseConnected || document.visibilityState === "hidden") return;
    const got = await pollStageEvents();
    if (state.authExpired) return;
    const fastPoll = isVoiceCallSuppressing();
    if (got > 0) {
      state.pollBackoffMs = fastPoll ? 800 : 3000;
    } else {
      state.pollBackoffMs = fastPoll ? Math.min(1500, Math.max(800, state.pollBackoffMs + 350)) : Math.min(5000, state.pollBackoffMs + 1000);
    }
    scheduleFallbackPoll();
  }, wait);
}

function connectSSE() {
  if (state.authExpired) return;
  if (state.sse) {
    try { state.sse.close(); } catch (e) { /* ignore */ }
  }
  state.sseConnected = false;
  const cidParam = state.clientId ? `&client_id=${encodeURIComponent(state.clientId)}` : "";
  const url = `/api/profiles/${state.profile.id}/stage/stream?after=${encodeURIComponent(state.lastEventId)}${cidParam}`;
  let es;
  try {
    es = new EventSource(url);
  } catch (e) {
    console.warn("[kids-island] EventSource unavailable", e && e.message);
    document.body.dataset.sse = "unsupported";
    scheduleFallbackPoll(isVoiceCallSuppressing() ? 800 : 3000);
    return;
  }
  state.sse = es;
  es.onopen = () => {
    state.sseConnected = true;
    state.pollBackoffMs = isVoiceCallSuppressing() ? 800 : 3000;
    document.body.dataset.sse = "connected";
    stopEventPolling();
  };
  es.onerror = () => {
    state.sseConnected = false;
    if (state.authExpired) {
      try { es.close(); } catch (e) { /* ignore */ }
      if (state.sse === es) state.sse = null;
      document.body.dataset.sse = "auth_expired";
      return;
    }
    document.body.dataset.sse = "reconnecting";
    if (!state.pollTimer && !pollBusy) scheduleFallbackPoll(isVoiceCallSuppressing() ? 800 : 3000);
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
    applyCommand(cmd, id || null, null, cmd.target_client_id || null, { source: cmd._source || "sse", eventTs: cmd._event_ts || null });
  };
}

let pollBusy = false;

async function pollStageEvents() {
  if (state.authExpired || pollBusy || !state.profile || !state.ready) return 0;
  pollBusy = true;
  state.pollCount += 1;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 5000);
  let delivered = 0;
  try {
    const cidParam = state.clientId ? `&client_id=${encodeURIComponent(state.clientId)}` : "";
    const eventsUrl = `/api/profiles/${state.profile.id}/stage/events?after=${encodeURIComponent(state.lastEventId)}${cidParam}`;
    const res = await fetch(eventsUrl, {
      credentials: "same-origin", cache: "no-store", signal: ctrl.signal,
    });
    if (res.status === 401) {
      handleAuthExpired({ source: "stage_events_poll", url: eventsUrl, status: 401 });
      return 0;
    }
    if (res.ok) {
      const r = await res.json();
      const events = (r && r.events) || [];
      for (const ev of events) {
        if (!ev) continue;
        delivered += 1;
        if (ev.command) applyCommand(ev.command, ev.id || null, null, ev.target_client_id || null, { source: ev.source || "poll", eventTs: ev.ts || null });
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
  state.pollBackoffMs = 3000;
  if (!state.sseConnected) scheduleFallbackPoll(3000);
}

const STAGE_SHOW_PASSIVE_TTL_MS = 30000;
const inLessonNow = () => !!(state.stage && state.stage.getState().kind && state.stage.getState().kind !== "companion");
function deferEyecareInLesson(reason = "reached") {
  if (inLessonNow()) {
    state.pendingEyecareReminder = true;
    toast("已经玩了一会儿啦，玩完这一关让小眼睛休息一下吧～", 2600);
    return true;
  }
  openRestScreen(reason);
  return false;
}

function speakHostUi(text, { userInitiated = true, essentialPrompt = false, keepSubtitle = true } = {}) {
  const clean = String(text || "").trim().slice(0, 140);
  if (!clean || !state.subtitle) return false;
  handleUserDemoSpeak({ text: clean, lang: "zh-CN", userInitiated: !!userInitiated, essentialPrompt: !!essentialPrompt, keepSubtitle: !!keepSubtitle, auto: !(userInitiated || essentialPrompt) });
  return true;
}

function resetSubtitleForStage(cmd, meta, r = "stage") {
  if (state.stage) state.stage.stopTemplateSpeech(r);
  if (!state.subtitle) return;
  const s = state.subtitle.getState();
  state.subtitle.stopSpeech(null, r);
  if (isVoiceCallSuppressing() || s.agentSayOnly) { if (s.source !== "agent_say") state.subtitle.clearSubtitle(r); return; }
  state.subtitle.clearSubtitle(r);
  if (!cmd) return;
  const a = cmd.args, g = String((meta && meta.subtitle) || (a && (a.intro || a.prompt)) || cmd.caption || (meta && meta.title) || cmd.lesson_title || "").trim().slice(0, 120);
  if (g) state.subtitle.speak({ text: g, mood: "happy" }, { local: true, silent: true });
}

function applyCommand(cmd, eventId, metaOverride, targetClientId = null, opts = {}) {
  if (!cmd || typeof cmd !== "object" || typeof cmd.op !== "string") return;
  const localInit = !!(opts && opts.localUserInitiated);
  if (!localInit && eventId != null && eventId > 0 && state.processedIds.has(eventId)) return;
  const markDone = () => {
    if (eventId != null && eventId > 0) {
      state.processedIds.add(eventId);
      if (eventId > state.lastEventId) state.lastEventId = eventId;
    }
  };
  const myCid = state.bridge ? state.bridge.getClientId() : state.clientId;
  if (cmd.op === "stage.act" && cmd.action === "capture_snapshot") {
    if (targetClientId && myCid && targetClientId !== myCid) return;
    markDone();
    if (state.bridge) state.bridge.captureOnDemandSnapshot(cmd.payload || {});
    return;
  }
  if (cmd.op === "stage.show") {
    const effTarget = targetClientId || cmd.target_client_id || null;
    const okRestore = !!(opts && opts.restoreVerifiedLocal && opts.source === "restore_local_nav");
    if (!localInit) {
      if (!effTarget || (myCid && effTarget !== myCid)) { blockStageSwitch("cross_client", { eventId, target: effTarget, self: myCid }); return false; }
      if (!okRestore) {
        const src = (opts && opts.source) || cmd._source || "";
        if (opts && opts.fromRestore) { blockStageSwitch("unverified_restore", { eventId, source: src }); return false; }
        if (src === "remote_nav" || src === "local_nav" || src === "user_nav") { blockStageSwitch("remote_nav_via_stream", { eventId, source: src }); return false; }
        if (isSdkSwitchBlocked()) { blockStageSwitch("voice_call_off", { eventId, source: src }); return false; }
        const evTs = Number((opts && opts.eventTs) || cmd._event_ts || 0);
        if (evTs > 0 && (Date.now() - evTs * 1000) > STAGE_SHOW_PASSIVE_TTL_MS) { blockStageSwitch("stale_replay", { eventId, source: src }); return false; }
      }
    }
    markDone();
    if (cmd.kind === "companion" && cmd.scene === "sleepy") {
      if (state.profile && state.profile.eyecare_enabled === false) return;
      if (!deferEyecareInLesson("sleepy")) scheduleStateReport(true);
      return;
    }
    if (state.openLayer && state.openLayer !== "parent-layer" && state.openLayer !== "parent-lock-layer") {
      closeLayer(state.openLayer);
    }
    state.postClearChoices = null;
    if (dom.questNextBanner) { dom.questNextBanner.hidden = true; dom.questNextBanner.replaceChildren(); }
    let meta = metaOverride;
    if (!meta && cmd.lesson_id) {
      const known = state.lessonsById && state.lessonsById.get(cmd.lesson_id);
      meta = known
        ? { ...known, title: cmd.lesson_title || known.title || cmd.lesson_id, domain: cmd.domain || known.domain || "", pack_id: cmd.pack_id || known.pack_id || null }
        : { id: cmd.lesson_id, title: cmd.lesson_title || cmd.caption || cmd.lesson_id, kind: cmd.kind, domain: cmd.domain || "", template: cmd.template || null, pack_id: cmd.pack_id || null };
      state.lessonsById.set(cmd.lesson_id, meta);
    }
    if (!meta && state.pendingLessonMeta) {
      const p = state.pendingLessonMeta;
      if ((cmd.kind === "template" && p.kind === "template" && p.template === cmd.template) || (cmd.kind === p.kind && cmd.kind !== "template")) meta = p;
    }
    if (meta) {
      state.currentLesson = meta;
      if (state.pendingLessonMeta === meta) state.pendingLessonMeta = null;
    } else if (!metaOverride && cmd.kind === "html") {
      state.currentLesson = { id: null, title: cmd.caption || "互动微课", kind: "html", domain: cmd.domain || "math", template: "ai_remix_html", pack_id: null };
    } else if (!metaOverride && cmd.kind === "companion") {
      state.currentLesson = null;
    } else if (!metaOverride) {
      state.currentLesson = { id: null, title: cmd.lesson_title || cmd.caption || cmd.template || kindLabel(cmd.kind), kind: cmd.kind, domain: cmd.domain || "", template: cmd.template || null, pack_id: null };
    }
    const isHtml = cmd.kind === "html";
    const gs = state.gameSession;
    const keepCleanSid = (!isHtml && !cmd.game_session_id && cmd.kind === "template" && gs.sessionId && !gs.taintedByAi && !gs.jsInjected && gs.playMode === "normal") ? gs.sessionId : null;
    setGameSessionState({
      sessionId: isHtml ? (gs.taintReason === "ai_custom_game" ? gs.sessionId : null) : (cmd.game_session_id || keepCleanSid),
      sourceType: isHtml ? "ai_custom_game" : "builtin",
      playMode: "normal",
      taintedByAi: isHtml,
      taintReason: isHtml ? "ai_custom_game" : "",
      jsInjected: false,
      startedAt: Date.now(),
    });
    state.templateState = null;
    state.htmlSummary = null;
    state.stageActions = [];
    state.stageContext = null;
    if (pendingActWaiters.size) { for (const fn of pendingActWaiters.values()) { try { fn({ ok: false, error: "stage_changed" }); } catch (e) {} } pendingActWaiters.clear(); }
    if (!(state.pendingSuggestedSpeechEvId && eventId && state.pendingSuggestedSpeechEvId > eventId)) state.pendingSuggestedSpeech = "";
    state.lastReadPrompt = "";
    state.blindMode = { active: false, forbidden: [], safeText: "" };
    if (state.gameFinish) state.gameFinish.onStageReset();
    if (!(eventId > 0 && state.lastSubtitleEventId > eventId)) resetSubtitleForStage(cmd, meta || state.currentLesson, "stage_show");
    if (cmd.kind === "template" || cmd.kind === "html") {
      ensureGameFinishBridge();
    }
    state.speakQuestEpoch += 1;
    const sqEpoch = state.speakQuestEpoch;
    state.pendingSpeakQuestState = null;
    if (cmd.kind === "template" && cmd.template === "speak_quest") {
      // 0ms 暂停外部 AI 上行，不等懒加载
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
    }
    scheduleStateReport(true);
    if (state.bridge && state.ready) {
      state.bridge.pushAction("stage_show", { kind: cmd.kind, template: cmd.template || "", scene: cmd.scene || "" });
      scheduleSilentSync("stage_changed");
    }
    return;
  }
  markDone();
  if (cmd.op === "subtitle.speak") {
    if (eventId != null && eventId > state.lastSubtitleEventId) {
      state.lastSubtitleEventId = eventId;
    }
    let speakCmd = cmd;
    const blindForbidden = (state.blindMode && state.blindMode.active && Array.isArray(state.blindMode.forbidden)) ? state.blindMode.forbidden : [];
    if (blindForbidden.length && typeof cmd.text === "string") {
      const low = cmd.text.toLowerCase();
      if (blindForbidden.some((t) => t && low.includes(String(t).toLowerCase()))) {
        speakCmd = { ...cmd, text: state.blindMode.safeText || "竖起小耳朵仔细听，点出对应的汉字吧！" };
      }
    }
    if (isVoiceCallSuppressing()) {
      if (speakCmd.user_initiated === true && state.subtitle) {
        state.subtitle.speakUserDemo(speakCmd, { userInitiated: true, keepSubtitle: true });
      } else if (!speakCmd.advisory && typeof speakCmd.audio_url === "string" && speakCmd.audio_url.trim()) {
        state.subtitle.speak(speakCmd);
      } else {
        if (state.subtitle) { state.subtitle.state.suppressedCalls += 1; state.subtitle.state.blockedMachineWrites += 1; }
        const evKind = String(speakCmd.event_kind || "advisory_hint");
        const skipDup = (evKind === "lesson_completed" && state.gameFinish && state.gameFinish.lastFinishAt && (Date.now() - state.gameFinish.lastFinishAt) < 5000)
          || (evKind === "stage_wrong" && state.voiceRouter && state.voiceRouter.active);
        if (state.supaiSdk && state.supaiSdk.getState().status === "connected" && typeof state.supaiSdk.notifyMajorEvent === "function" && !skipDup && typeof speakCmd.text === "string" && speakCmd.text.trim()) {
          if (evKind === "lesson_intro") { state.pendingSuggestedSpeech = String(speakCmd.text || "").slice(0, 60); state.pendingSuggestedSpeechEvId = eventId || 0; }
          state.supaiSdk.notifyMajorEvent({
            eventKind: evKind,
            title: (state.currentLesson && state.currentLesson.title) || "",
            suggestedSpeech: String(speakCmd.text || ""),
            allowSilence: true,
            wakeAgent: !!(speakCmd.advisory && evKind !== "lesson_intro"),
            blindForbidden,
          }).catch(() => {});
        }
      }
    } else {
      state.subtitle.speak(speakCmd);
    }
    if (speakCmd.event_kind === "eyecare_reached" && (!state.profile || state.profile.eyecare_enabled !== false)) {
      deferEyecareInLesson("reached");
    }
    scheduleStateReport();
    return;
  }
  if (cmd.op === "stage.act") {
    if (cmd.target_client_id && cmd.target_client_id !== state.clientId) return;
    const ok = state.stage.act(cmd.action || "", cmd.payload || {});
    if (!ok) console.info("[kids-island] stage.act ignored", cmd.action);
    return;
  }
  if (cmd.op === "stage.interact") {
    const interactTarget = cmd.target_client_id || targetClientId;
    if (!interactTarget || (myCid && interactTarget !== myCid)) { blockStageSwitch("interact_cross_client", { eventId, target: interactTarget }); return; }
    if (isInteractBlocked()) {
      blockStageSwitch("interact_voice_off", { eventId, action: cmd.action_id || cmd.label || "" });
      import("./js/voice-stage-bridge.js").then((m) => m.reportInteractBlocked(state, cmd.request_id)).catch(() => {});
      return;
    }
    import("./js/voice-stage-bridge.js").then((m) => m.dispatchStageInteractCommand(cmd, { state, dom, pendingInteractWaiters, restartCleanChallenge, showWelcomeCompanion, openLessonDrawer, isVoiceSwitchBlocked: isInteractBlocked })).catch(() => {});
    return;
  }
  if (cmd.op === "stage.eval") {
    const evalTarget = cmd.target_client_id || targetClientId;
    if (evalTarget && evalTarget !== state.clientId) return;
    import("./js/voice-stage-bridge.js").then((m) => m.dispatchStageEvalCommand(cmd, { state, renderStageTaintBadge })).catch(() => {});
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
    if (cmd.keep_score_armed !== undefined) state.gameSession.keepScoreArmed = !!cmd.keep_score_armed;
    if (cmd.session_id) state.gameSession.sessionId = cmd.session_id;
    renderStageTaintBadge({ customText: cmd.label || "", keepScored: !!cmd.keep_score_armed });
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
      const isKeep = cmd.source_type === "js_inject_keep_score";
      if (isKeep) {
        state.gameSession.keepScoreApplied = true;
        state.gameSession.keepScoreArmed = false;
        import("./js/daily-quest-overlay.js").then((m) => m.markKeepScored(dom.questNextBanner, awarded, renderStageTaintBadge)).catch(() => {});
      }
      state.rewards.celebrate({
        stars: Math.min(3, awarded),
        starsAwarded: awarded,
        totalStars,
        newOutfits: newlyVisible,
        stageRect: dom.stageView.getBoundingClientRect(),
      });
      toast(`太棒啦！${isKeep ? "这局星星留住啦，" : ""}获得 ${awarded} 颗新星星`, 2200);
    } else if (cmd.source_type === "js_inject_keep_score" && cmd.rejected_reason) {
      state.gameSession.keepScoreArmed = false;
      import("./js/daily-quest-overlay.js").then((m) => m.markKeepScoreRejected(dom.questNextBanner, { code: cmd.decision_status || "", text: cmd.rejected_reason, badge: cmd.rejected_badge || "" }, renderStageTaintBadge)).catch(() => {});
      toast(String(cmd.rejected_reason), 3600);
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
      if (state.supaiSdk && isVoiceCallSuppressing() && (rest.prompt || rest.question)) {
        loadActMod().then((m) => m && m.syncActionToSdk(state, { action: "stage_state_update", target: rest.template || "", lesson_id: (state.currentLesson && state.currentLesson.id) || "", detail: String(rest.prompt || rest.question || "").slice(0, 32) }, { isVoiceActive: isVoiceCallSuppressing }));
      }
    } else {
      state.templateState = null;
    }
    scheduleStateReport();
  } else if (name === "stage.user_action") {
    loadActMod().then((m) => m && m.handleStageUserActionEvent(state, data, { recordUserAction, isVoiceActive: isVoiceCallSuppressing }));
  } else if (name === "stage.voice_judge") {
    if (state.voiceRouter) state.voiceRouter.handleStageJudge(data && typeof data === "object" ? data : {});
  } else if (name === "stage.actions_sync") {
    state.stageActions = Array.isArray(data.actions) ? data.actions.slice(0, 24) : [];
    state.stageContext = data.context && typeof data.context === "object" ? data.context : null;
    scheduleStateReport();
    scheduleSilentSync("actions_changed");
  } else if (name === "stage.interact_result") {
    if (data && data.request_id) {
      if (Array.isArray(data.next_actions)) state.stageActions = data.next_actions.slice(0, 24);
      if (data.stage_context) state.stageContext = data.stage_context;
      const w = pendingInteractWaiters.get(String(data.request_id));
      if (w) try { w(data); } catch (_) {}
      scheduleStateReport();
    }
  } else if (name === "stage.html_summary") {
    state.htmlSummary = data && typeof data === "object" ? data : null;
    scheduleStateReport();
  } else if (name === "stage.eval_result") {
    import("./js/voice-stage-bridge.js").then((m) => m.handleStageEvalResultEvent(data, { state, pendingEvalWaiters, renderStageTaintBadge })).catch(() => {});
  } else if (name === "stage.dom_snapshot_result") {
    const rid = data && data.request_id ? String(data.request_id) : "";
    if (rid && pendingDomSnapshotWaiters.has(rid)) { const fn = pendingDomSnapshotWaiters.get(rid); pendingDomSnapshotWaiters.delete(rid); try { fn(data); } catch (e) {} }
  } else if (name === "stage.act_result") {
    const rid = data && data.request_id ? String(data.request_id) : "";
    if (rid && pendingActWaiters.has(rid)) { const fn = pendingActWaiters.get(rid); pendingActWaiters.delete(rid); try { fn(data); } catch (e) {} }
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
  } else if (name === "stage.stop_speech") {
    if (state.subtitle) state.subtitle.stopSpeech(null, String((data && data.reason) || "stage_stop_speech"));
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
      if (isVoiceCallSuppressing()) {
        const curLow = String(state.subtitle.state.text || "").toLowerCase();
        if (forbidden.some((t) => t && curLow.includes(String(t).toLowerCase()))) state.subtitle.clearSubtitle("blind_mode_redact");
      } else {
        state.subtitle.speak({ text: safeText, mood: "curious" }, { local: true, silent: true });
      }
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
    storageSet("kids-island:call-enabled", "1");
    storageSet("kids-island:vcall-disabled", "0");
    if (state.voice) state.voice.state.userDisabled = false;
    if (state.voiceCall && (!state.voiceCall.enabled || state.voiceCall.status === "disabled")) {
      state.voiceCall.setEnabled(true).then(() => {
        syncVoiceCallAudioSuppression("template_request_call");
        syncAssistantStatus();
      }).catch(() => {});
    } else if (state.voiceCall) {
      state.voiceCall.resumeAudio();
      if (!state.voiceCall.micActive && !state.voiceCall.policyBlocked) {
        state.voiceCall.connect({ auto: false });
      }
    }
  } else if (name === "stage.ready") {
    document.body.dataset.stageReady = "1";
    if (state.stage && typeof state.stage.markIframeReady === "function") state.stage.markIframeReady();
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
    const protectTerms = extractShadowProtectTerms((localSpeech && (localSpeech.text || localSpeech.currentText)) || "");
    if (state.supaiSdk && isVoiceCallSuppressing()) {
      state.supaiSdk.reportLocalSpeechStart(localSpeech, protectTerms);
      if (state.supaiSdk.setLocalSpeechMonitor) state.supaiSdk.setLocalSpeechMonitor(true);
    }
    scheduleStateReport(true);
    scheduleSilentSync("local_speech_start");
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
    const endProtectTerms = extractShadowProtectTerms((localSpeech && localSpeech.lastSpokenText) || "");
    if (state.supaiSdk && isVoiceCallSuppressing()) {
      if (state.supaiSdk.setLocalSpeechMonitor) state.supaiSdk.setLocalSpeechMonitor(false);
      state.supaiSdk.reportLocalSpeechEnd(localSpeech, endProtectTerms);
    }
    scheduleStateReport(true);
    scheduleSilentSync("local_speech_end");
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
  const userInitiated = isAuto ? false : (data && data.userInitiated !== undefined ? !!data.userInitiated : true);
  const essentialPrompt = !!(data && data.essentialPrompt);
  const localDirect = !!(data && data.localDirect);
  const audioUrl = typeof (data && data.audioUrl) === "string" ? data.audioUrl.trim().slice(0, 240) : "";
  const blindActive = !!((data && data.keepSubtitle) || (state.blindMode && state.blindMode.active));
  const lang = typeof (data && data.lang) === "string" && data.lang.trim() ? data.lang.trim().slice(0, 16) : "zh-CN";
  const inCall = isVoiceCallSuppressing();
  const curTpl = String((state.currentLesson && state.currentLesson.template) || (state.stage && state.stage.getState().template) || "").trim();
  const isAiHostedIntro = AI_HOSTED_INTRO_TEMPLATES.has(curTpl);
  if (inCall && !userInitiated && !localDirect && isAiHostedIntro) {
    const entry = { text, lang, blindActive, isAuto, essentialPrompt, userInitiated, lessonId: (state.currentLesson && state.currentLesson.id) || "", ts: Date.now() };
    state.lastForwardedSpeech = entry;
    state.forwardedSpeechCount = Number(state.forwardedSpeechCount || 0) + 1;
    state.subtitle.state.suppressedCalls += 1;
    state.subtitle.state.demoDecisionSeq = (state.subtitle.state.demoDecisionSeq || 0) + 1;
    state.subtitle.state.lastDemoDecision = { allowed: false, deferred: false, routedToAgent: true, reason: "routed_to_agent", source: essentialPrompt ? "essential_prompt" : "template_auto", seq: state.subtitle.state.demoDecisionSeq, ts: entry.ts };
    loadActMod().then((m) => m && m.forwardTemplateSpeechToAgent(state, { text, lang, blindActive, isAuto, essentialPrompt, userInitiated, isVoiceActive: isVoiceCallSuppressing, recordUserAction }));
    return;
  }
  if (!blindActive) state.lastReadPrompt = text.slice(0, 80);
  if (inCall && state.supaiSdk && state.supaiSdk.probeLiveSpeakerState && state.subtitle.arbiter) {
    const liveSpk = state.supaiSdk.probeLiveSpeakerState({ includeTranscriptHold: !userInitiated && !localDirect });
    if (liveSpk && liveSpk.aiSpeaking && !state.subtitle.arbiter.aiSpeaking) {
      state.subtitle.setAssistantSpeaking(true, liveSpk.reason || "live_probe_ai");
    }
  }
  let deferWhenAi = false;
  if (inCall && (userInitiated || localDirect) && state.subtitle.arbiter && state.subtitle.arbiter.aiSpeaking) {
    const yr = state.supaiSdk && state.supaiSdk.requestAiYieldForLocalSpeech
      ? state.supaiSdk.requestAiYieldForLocalSpeech(userInitiated ? "user_explicit_click" : "local_direct_priority")
      : null;
    if (yr && yr.called) state.subtitle.setAssistantSpeaking(false, "local_priority_yield");
    else deferWhenAi = true;
  }
  if (inCall) console.info("[kids-island][audio-route] local_direct_in_call", { reason: userInitiated ? "user" : (localDirect ? "direct" : "layer1_auto"), template: curTpl, lessonId: (state.currentLesson && state.currentLesson.id) || "", deferWhenAi });
  if (isAuto && !userInitiated && !essentialPrompt && !localDirect && state.voiceRouter && state.voiceRouter.active) return;
  const keepSubtitle = inCall || blindActive || !userInitiated;
  state.subtitle.speakUserDemo(
    { text, mood: "happy", lang, audio_url: audioUrl || null },
    { lang, userInitiated, essentialPrompt: essentialPrompt || localDirect || (inCall && isAuto), deferWhenAiSpeaking: deferWhenAi || (inCall && essentialPrompt), keepSubtitle, redactSpeech: blindActive }
  );
  if (inCall) { scheduleStateReport(); scheduleSilentSync("read_aloud"); }
}

let _lessonResultPromise = null;
function ensureLessonResult() {
  if (!_lessonResultPromise) {
    _lessonResultPromise = import("./js/lesson-result.js").then(({ createLessonResultHandlers }) => createLessonResultHandlers({
      state, dom, clamp, isVoiceCallSuppressing, pollStageEvents,
      ensureGameFinishBridge, refreshUnlocked, updateHeader, applyOutfit,
      renderStageTaintBadge, toast, outfitName, loadProgress,
      touchCachedLessonRecord, loadDailyQuest, navigateToLesson,
      showWelcomeCompanion, openDailyQuestChest, recordUserAction, syncHomeToServer, scheduleSilentSync,
      onSpeak: speakHostUi,
    })).catch((e) => { _lessonResultPromise = null; throw e; });
  }
  return _lessonResultPromise;
}
function postWrongSignal(data) { ensureLessonResult().then((m) => m.postWrongSignal(data)).catch(() => {}); }
async function handleSandboxGameMessage(ev, raw) { const m = await ensureLessonResult(); return m.handleSandboxGameMessage(ev, raw); }
async function submitLessonResult(data) { const m = await ensureLessonResult(); return m.submitLessonResult(data); }

function setLessonsButtonLoading(loading) {
  if (!dom.btnLessons) return;
  const active = !!loading;
  dom.btnLessons.classList.toggle("is-loading", active);
  dom.btnLessons.setAttribute("aria-busy", active ? "true" : "false");
  const lbl = dom.btnLessons.querySelector(".btn-label");
  if (lbl) lbl.textContent = active ? "加载中" : "选课";
}

async function ensureLessonDrawer() {
  if (state.lessonDrawerCtrl) {
    if (!isOverlayStylesReady()) await ensureOverlayStylesLoaded();
    return state.lessonDrawerCtrl;
  }
  if (!state.lessonDrawerPromise) {
    state.lessonDrawerPromise = Promise.all([
      import("./js/lesson-drawer.js"),
      ensureOverlayStylesLoaded(),
    ]).then(([mod]) => {
      state.lessonDrawerCtrl = mod.createLessonDrawerController({
        state, dom, h, visiblePacks, ensureCatalogLoaded, toast, navigateToLesson, kindLabel, domainName, onSpeak: speakHostUi,
      });
      return state.lessonDrawerCtrl;
    }).catch((err) => {
      state.lessonDrawerPromise = null;
      throw err;
    });
  }
  return state.lessonDrawerPromise;
}

function renderLessonDrawer() {
  if (state.lessonDrawerCtrl) state.lessonDrawerCtrl.renderLessonDrawer();
}

async function openLessonDrawer() {
  if (!state.ready || !state.pack) {
    state.pendingOpenLessons = true;
    setLessonsButtonLoading(true);
    toast("小岛正在准备课程，马上为你打开～", 1800);
    return;
  }
  if (state.lessonDrawerOpenPromise) {
    toast("正在加载课程目录…", 1400);
    return state.lessonDrawerOpenPromise;
  }
  state.sfx.play("open");
  state.lessonDrawerOpening = true;

  const needsAsyncLoad = !state.lessonDrawerCtrl || !state.catalog;
  if (needsAsyncLoad) {
    setLessonsButtonLoading(true);
    toast("正在加载课程目录…", 1800);
  }

  const run = (async () => {
    let ctrl;
    try {
      ctrl = await ensureLessonDrawer();
      await ctrl.syncBeforeOpen();
    } catch (e) {
      showLayer("lessons-layer");
      dom.lessonPackSub.textContent = "课程目录加载失败";
      dom.lessonList.replaceChildren(h("div", { class: "empty-tip", text: "课程目录暂时打不开，请再点一次试试" }));
      return;
    } finally {
      state.lessonDrawerOpening = false;
      state.lessonDrawerOpenPromise = null;
      setLessonsButtonLoading(false);
    }

    if (state.drawerMode === "hanzi_grades" && (!state.hanziIndex || !state.hanziGradeCache.has(state.selectedHanziGrade))) {
      showLayer("lessons-layer");
      await ctrl.openHanziGradesView(state.selectedHanziGrade);
    } else {
      ctrl.renderLessonDrawer();
      showLayer("lessons-layer");
      requestAnimationFrame(() => ctrl.scrollActivePackTabIntoView());
    }
    loadProgress();
    ctrl.refreshPacksSilently();
  })();

  state.lessonDrawerOpenPromise = run;
  return run;
}

// 每日 3 关小探险主线与宝箱（目标 #925）
function refreshCompanionQuestView() {
  if (!state.stage || !dom.stageView) return;
  const st = state.stage.getState();
  if (st.kind !== "companion" || st.scene === "sleepy") return;
  const wrap = dom.stageView.querySelector('[data-testid="companion-stage"]');
  if (wrap && state.stage.options && state.stage.options.renderDailyQuest && state.stage.options.renderDailyQuest(wrap, { scene: st.scene || "island" })) {
    wrap.classList.add("has-quickplay");
  }
}

async function loadDailyQuest(opts = {}) {
  if (!state.profile) return null;
  const pid = Number(state.profile.id), seq = opts.seq != null ? Number(opts.seq) : Number(state.profileSwitchSeq || 0);
  try {
    const q = await state.api.get(`/api/profiles/${pid}/daily-quest`);
    if (!isSameProfileSeq(pid, seq)) return null;
    state.dailyQuestLoading = false;
    if (q && Array.isArray(q.slots)) { state.dailyQuest = q; state.learningPrefs = q.learning_preferences || null; refreshCompanionQuestView(); return q; }
    refreshCompanionQuestView();
  } catch (e) {
    console.warn("[kids-island] loadDailyQuest failed", e && e.message);
    if (isSameProfileSeq(pid, seq) && state.dailyQuestLoading) { state.dailyQuestLoading = false; refreshCompanionQuestView(); }
  }
  return null;
}

async function rerollDailyQuestSlot(slotIndex) {
  if (!state.profile) return null;
  const mod = await import("./js/daily-quest-overlay.js");
  return mod.rerollDailyQuestSlotAction(slotIndex, { state, refreshCompanionQuestView, recordUserAction, toast });
}

async function openDailyQuestChest() {
  if (!state.profile) return null;
  const [mod] = await Promise.all([import("./js/daily-quest-overlay.js"), ensureOverlayStylesLoaded()]);
  return mod.openDailyQuestChestAction({ state, closeLayer, refreshCompanionQuestView, recordUserAction, toast });
}

async function navigateToLesson(lesson, navOpts = {}) {
  if (!lesson || !state.profile) return;
  if (!(navOpts && navOpts.bypassGuard) && !guardAction(`nav:${lesson.id}`, 280)) return;
  state.postClearChoices = null;
  if (dom.questNextBanner) {
    dom.questNextBanner.hidden = true;
    dom.questNextBanner.replaceChildren();
  }
  if (state.stage) {
    state.stage.showLoading(lesson.kind === "template" ? "小游戏正在打开…" : "小舞台正在打开…");
  }
  resetSubtitleForStage({ kind: lesson.kind || "template", lesson_title: lesson.title || "" }, lesson, "lesson_navigate");
  closeLayer("lessons-layer");
  closeLayer("parent-layer");
  state.sfx.play("tap");
  state.pendingLessonMeta = lesson;
  recordUserAction("open_lesson", { target: lesson.title || lesson.id, lesson_id: lesson.id, detail: lesson.domain || "" });
  const reqPackId = lesson.pack_id === "" ? null : (lesson.pack_id || (state.catalog ? state.catalog.pack_id : (state.pack ? state.pack.pack_id : null)));
  try {
    const navBody = {
      profile_id: state.profile.id,
      lesson_id: lesson.id,
      pack_id: reqPackId,
      client_id: state.bridge ? state.bridge.getClientId() : state.clientId,
      client_secret: state.clientSecret,
      voice_active: isVoiceCallSuppressing(),
      voice_explicit_off: isVoiceCallExplicitlyOff(),
    };
    if (typeof lesson.quest_slot === "number") navBody.quest_slot = lesson.quest_slot;
    const resp = await state.api.post("/api/stage/navigate", navBody, { "X-Kids-Client-Secret": state.clientSecret });
    if (resp.warnings && resp.warnings.length) console.info("[kids-island] navigate warnings", resp.warnings);
    if (resp.game_session) {
      const g = resp.game_session;
      setGameSessionState({ sessionId: g.session_id, sourceType: g.source_type || "builtin", playMode: g.play_mode || "normal", taintedByAi: !!g.tainted_by_ai, taintReason: g.taint_reason || "", jsInjected: !!g.js_injected, startedAt: Date.now() });
    } else setGameSessionState({ sessionId: null, sourceType: "builtin", playMode: "normal", taintedByAi: false, taintReason: "", jsInjected: false, startedAt: Date.now() });
    const id = Array.isArray(resp.event_ids) && resp.event_ids.length ? resp.event_ids[0] : null;
    const questMeta = resp.quest || null;
    const mergedMeta = {
      ...lesson,
      ...(resp.lesson || {}),
      pack_id: (resp.lesson && resp.lesson.pack_id) || reqPackId,
      quest_slot: questMeta && typeof questMeta.slot_index === "number" ? questMeta.slot_index : lesson.quest_slot,
      is_wrong_review: questMeta ? !!questMeta.is_wrong_review : !!lesson.is_wrong_review,
    };
    if (resp.command) applyCommand(resp.command, id, mergedMeta, state.clientId, { localUserInitiated: true, source: "user_nav" });
    if (!resp.game_session || resp.game_session.play_mode !== "demo") {
      touchCachedLessonRecord(mergedMeta.pack_id, lesson.id, { played: true });
    }
    if (state.pendingLessonMeta === lesson) state.pendingLessonMeta = null;
  } catch (e) {
    state.pendingLessonMeta = null;
    console.error("[kids-island] navigate failed", e);
    const det = e && e.detail && e.detail.detail;
    const isBlk = e && e.status === 403 && det && det.error === "category_blocked";
    toast(isBlk ? (det.message || "爸爸妈妈暂时没有开放这类课程哦") : "舞台暂时打不开，再试一次吧", isBlk ? 2500 : 2000);
    if (isBlk) showWelcomeCompanion();
    state.sfx.play("wrong");
  }
}

// 换装间与家长锁/看板（按需懒加载 frontend/js/secondary-panels.js）
let _secondaryPanelsPromise = null;
function ensureSecondaryPanels() {
  if (!_secondaryPanelsPromise) {
    _secondaryPanelsPromise = Promise.all([
      import("./js/secondary-panels.js"),
      ensureOverlayStylesLoaded(),
    ]).then(([{ createSecondaryPanels }]) => createSecondaryPanels({
      state, dom, h, BoboView, toast, showLayer, closeLayer, refreshUnlocked, outfitName,
      persistOutfit, applyOutfit, refreshProfile, domainName, updateHeader,
      navigateToLesson, pollStageEvents, loadDailyQuest, loadProgress,
      loadStoredOutfit, connectSSE, startPlaytime, visiblePacks, scheduleStateReport,
      refreshCompanionQuestView,
    })).catch((e) => {
      _secondaryPanelsPromise = null;
      throw e;
    });
  }
  return _secondaryPanelsPromise;
}

function openDressPanel() { ensureSecondaryPanels().then((p) => p.openDressPanel()).catch(() => {}); }
function openParentEntry() { ensureSecondaryPanels().then((p) => p.openParentEntry()).catch(() => {}); }
function submitParentAnswer() { ensureSecondaryPanels().then((p) => p.submitParentAnswer()).catch(() => {}); }
function loadParentReport() { return ensureSecondaryPanels().then((p) => p.loadParentReport()).catch(() => {}); }

// 护眼计时与懒加载休息层（冷启动不拦门 + 活跃门控 + 多Tab互斥）
let _restModPromise = null;
function ensureRestMod() {
  if (!_restModPromise) {
    _restModPromise = import("/js/eyecare-rest.js").then((m) => m.createEyecareRest({
      state, dom, BoboView, closeAllLayers, showWelcomeCompanion, updatePlaytimeState,
      markPlaytimeActivity, isVoiceCallSuppressing, toast,
    })).catch((e) => { _restModPromise = null; throw e; });
  }
  return _restModPromise;
}

function markPlaytimeActivity() { state.playtimeLastActiveAt = Date.now(); state.playtimeIdlePaused = false; }

function claimPlaytimeLease() {
  if (typeof localStorage === "undefined" || !state.profile) return (state.playtimeLeaseOwner = true);
  const now = Date.now(), key = `kids_island_pt_lease_${state.profile.id}`;
  try {
    const cur = JSON.parse(localStorage.getItem(key) || "null");
    if (cur && cur.tab && cur.tab !== state.clientId && Number(cur.exp) > now) return (state.playtimeLeaseOwner = false);
    localStorage.setItem(key, JSON.stringify({ tab: state.clientId, exp: now + 8000 }));
  } catch (e) { /* ignore */ }
  return (state.playtimeLeaseOwner = true);
}

function releasePlaytimeLease() {
  if (typeof localStorage !== "undefined" && state.profile) {
    const key = `kids_island_pt_lease_${state.profile.id}`;
    try {
      const cur = JSON.parse(localStorage.getItem(key) || "null");
      if (cur && cur.tab === state.clientId) localStorage.removeItem(key);
    } catch (e) { /* ignore */ }
  }
  state.playtimeLeaseOwner = false;
}

function isPlaytimeActiveNow() {
  if (state.authExpired || !state.ready || state.restOpen || document.visibilityState !== "visible") return false;
  const stg = state.stage ? state.stage.getState() : null;
  if ((stg && stg.videoPlaying) || isVoiceCallSuppressing()) return !(state.playtimeIdlePaused = false);
  if (Date.now() - state.playtimeLastActiveAt > state.playtimeIdleTimeoutMs) return !(state.playtimeIdlePaused = true);
  return !(state.playtimeIdlePaused = false);
}

function updatePlaytimeState(st) {
  if (!st) return;
  const prevDay = state.playtime && state.playtime.day;
  if (prevDay && st.day && prevDay !== st.day) {
    state.restShown = false;
    state.playAccum = 0;
    state.playtimeSessionActiveSec = 0;
    if (state.restOpen && !st.reached) closeRestScreen({ silent: true });
  }
  state.playtime = { ...state.playtime, ...st };
}

async function syncPlaytimeAndProfile() {
  if (state.authExpired || !state.profile || !state.ready) return null;
  try {
    const [st] = await Promise.all([
      state.api.get(`/api/profiles/${state.profile.id}/playtime`),
      refreshProfile(),
      loadProgress(),
    ]);
    updatePlaytimeState(st);
    return st;
  } catch (e) { return null; }
}

async function sendPlaytime(seconds = 5) {
  if (state.authExpired || !state.profile) return null;
  const prevReached = !!(state.playtime && state.playtime.reached);
  const reportId = `${state.clientId}-${++state.playtimeReportSeq}-${Date.now()}`;
  try {
    const st = await state.api.post(`/api/profiles/${state.profile.id}/playtime`, {
      seconds: clamp(seconds, 1, 300),
      client_id: state.bridge ? state.bridge.getClientId() : null,
      voice_active: isVoiceCallSuppressing(),
      report_id: reportId,
    });
    updatePlaytimeState(st);
    if (!state.sseConnected && st && Array.isArray(st.event_ids) && st.event_ids.length) pollStageEvents();
    if ((!state.profile || state.profile.eyecare_enabled !== false) && st) {
      const crossed = !!(st.just_reached || (!prevReached && st.reached));
      const cont = !!(st.reached && state.playtimeSessionActiveSec >= state.playtimeContinuousRemindSec);
      if (crossed || cont) {
        state.playtimeSessionActiveSec = 0;
        deferEyecareInLesson(cont ? "continuous" : "reached");
      }
    }
    return st;
  } catch (e) {
    if (e && Number(e.status) === 401) handleAuthExpired({ source: "playtime", url: `/api/profiles/${state.profile.id}/playtime`, status: 401 });
    return null;
  }
}

function startPlaytime() {
  if (state.playTimer) clearInterval(state.playTimer);
  if (state.authExpired) return;
  state.playAccum = 0;
  state.playtimeBooted = false;
  state.playtimeSessionActiveSec = 0;
  markPlaytimeActivity();
  const pid = Number(state.profile.id), seq = Number(state.profileSwitchSeq || 0);
  state.api.get(`/api/profiles/${pid}/playtime`).then((st) => { if (isSameProfileSeq(pid, seq)) updatePlaytimeState(st); }).catch(() => {}).finally(() => { if (isSameProfileSeq(pid, seq)) state.playtimeBooted = true; });
  state.playTimer = setInterval(() => {
    if (!state.playtimeBooted || !isPlaytimeActiveNow() || !claimPlaytimeLease()) return;
    state.playAccum += 1;
    state.playtimeSessionActiveSec += 1;
    if (state.playAccum >= 5) {
      const sec = state.playAccum;
      state.playAccum = 0;
      sendPlaytime(sec);
    }
  }, 1000);
}

function openRestScreen(reason = "reached") {
  if (state.restOpen) return;
  if (reason !== "force" && state.profile && state.profile.eyecare_enabled === false) return;
  if (state.restShown && reason !== "force" && reason !== "continuous") return;
  recordUserAction("eyecare_open", { target: "护眼休息" }, { syncSdk: false });
  ensureRestMod().then((m) => m.openRestScreen(reason)).catch(() => {});
}

function closeRestScreen(opts) {
  if (!state.restOpen) return;
  recordUserAction("eyecare_close", { target: "结束休息" });
  ensureRestMod().then((m) => m.closeRestScreen(opts)).catch(() => {});
}

// 图层与事件绑定
function syncOpenLayerBodyAttrs() {
  const id = state.openLayer || "";
  document.body.dataset.openLayer = id;
  document.body.classList.toggle("parent-open", id === "parent-layer" || id === "parent-lock-layer");
}

let _overlayStylesPromise = null;
let _layerOpenSeq = 0;
const isOverlayStylesReady = () => typeof document !== "undefined" && !!document.getElementById("kids-overlay-css");
function ensureOverlayStylesLoaded() {
  if (isOverlayStylesReady()) return Promise.resolve();
  if (!_overlayStylesPromise) {
    _overlayStylesPromise = import("./js/overlay-styles.js")
      .then((m) => { if (m && m.ensureOverlayStyles) m.ensureOverlayStyles(); })
      .catch(() => { _overlayStylesPromise = null; });
  }
  return _overlayStylesPromise;
}

function showLayer(id) {
  const seq = ++_layerOpenSeq;
  const commit = () => {
    for (const lid of LAYERS) { const n = $(lid); if (n) n.hidden = lid !== id; }
    state.openLayer = id;
    syncOpenLayerBodyAttrs();
    recordUserAction("layer_open", { target: (id === "parent-lock-layer" || id === "parent-layer") ? "parent_private" : String(id || "").replace(/-layer$/, "") });
    scheduleStateReport();
  };
  if (isOverlayStylesReady()) { commit(); return Promise.resolve(true); }
  return ensureOverlayStylesLoaded().then(() => { if (seq !== _layerOpenSeq) return false; commit(); return true; });
}

function closeLayer(id) {
  _layerOpenSeq += 1;
  const node = $(id);
  if (!node || node.hidden) return;
  node.hidden = true;
  if (state.openLayer === id) state.openLayer = null;
  syncOpenLayerBodyAttrs();
  recordUserAction("layer_close", { target: (id === "parent-lock-layer" || id === "parent-layer") ? "parent_private" : String(id || "").replace(/-layer$/, "") });
  scheduleStateReport();
}

function closeAllLayers() {
  _layerOpenSeq += 1;
  for (const lid of LAYERS) {
    const node = $(lid);
    if (node) node.hidden = true;
  }
  state.openLayer = null;
  syncOpenLayerBodyAttrs();
}

function bindUi() {
  document.addEventListener("pointerdown", () => {
    markPlaytimeActivity();
    state.sfx.unlock();
    if (state.voiceCall) state.voiceCall.resumeAudio();
  }, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (state.authExpired) return;
    scheduleStateReport(true, { sync: document.visibilityState === "hidden" });
    if (document.visibilityState === "hidden") {
      releasePlaytimeLease();
      stopEventPolling();
    } else if (state.ready) {
      markPlaytimeActivity();
      syncPlaytimeAndProfile();
      if (!state.sseConnected) {
        state.pollBackoffMs = 3000;
        pollStageEvents().then(() => scheduleFallbackPoll());
      }
    }
  });
  document.addEventListener("keydown", (ev) => {
    markPlaytimeActivity();
    if (ev.key === "Escape" && state.diagOpen) {
      toggleDiagPanel(false);
      state.sfx.play("close");
      return;
    }
    if (ev.key === "Escape" && state.restOpen) {
      closeRestScreen();
      return;
    }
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
  if (dom.btnHome) {
    dom.btnHome.addEventListener("click", async () => {
      if (!guardAction("go_home", 220)) return;
      state.sfx.play("tap");
      closeAllLayers();
      toggleDiagPanel(false);
      if (state.subtitle) state.subtitle.stopSpeech("", "go_home");
      await loadDailyQuest();
      showWelcomeCompanion();
      recordUserAction("go_home", { target: "首页" });
      syncHomeToServer();
      scheduleStateReport(true);
    });
  }
  if (dom.btnCall) {
    let callClickSeq = 0;
    dom.btnCall.addEventListener("click", async () => {
      const mySeq = ++callClickSeq;
      state.sfx.play("tap");
      if (!state.voiceCall) return;
      const curVc = state.voiceCall.getState();
      if (curVc.status === "waking" && isSiteTaskWaking()) {
        announceSiteStartingOnce({ fromGesture: true });
        toast("站点正在启动中，波波醒来后会自动开启语音通话", 2200);
        return;
      }
      const wantEnable = (
        !curVc.enabled
        || curVc.status === "disabled"
        || curVc.status === "standby"
        || curVc.status === "awaiting_gesture"
        || curVc.status === "error"
        || curVc.status === "denied"
        || curVc.status === "standby_policy"
        || curVc.status === "no_audio"
        || curVc.status === "audio_suspended"
        || curVc.status === "slow_connect"
        || curVc.status === "mic_only"
      );
      if (wantEnable) {
        storageSet("kids-island:call-enabled", "1");
        storageSet("kids-island:vcall-disabled", "0");
        if (state.voice) state.voice.state.userDisabled = false;
      }
      const vs = await state.voiceCall.toggle();
      if (mySeq !== callClickSeq) return;
      if (!wantEnable && state.voice) {
        state.voice.setUserCallEnabled(false);
      } else if (wantEnable) {
        storageSet("kids-island:vcall-disabled", "0");
        if (state.voice) state.voice.state.userDisabled = false;
      }
      syncVoiceCallAudioSuppression(wantEnable && vs.enabled ? "btn_call_on" : "btn_call_off");
      syncAssistantStatus();
      if (vs.status === "denied" || vs.status === "error") {
        toast(vs.reason || "语音连接失败，请检查麦克风权限后重试", 2800);
      } else {
        toast(wantEnable ? (vs.reason || "波波语音通话已开启") : "波波语音通话已关闭", 1800);
      }
    });
  }
  if (dom.assistantStatusPill) {
    const onPillAct = () => {
      state.sfx.play("tap");
      toggleDiagPanel();
    };
    dom.assistantStatusPill.addEventListener("click", onPillAct);
    dom.assistantStatusPill.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onPillAct(); }
    });
  }
  if (dom.btnDiagClose) {
    dom.btnDiagClose.addEventListener("click", () => {
      state.sfx.play("close");
      toggleDiagPanel(false);
    });
  }
  if (dom.btnQuickWake) {
    const onQuickWake = () => {
      state.sfx.play("tap");
      wakeAssistant({ reason: "quick_retry_btn", openVoice: true });
    };
    dom.btnQuickWake.addEventListener("click", onQuickWake);
    dom.btnQuickWake.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onQuickWake(); }
    });
  }
  if (dom.btnDiagWake) {
    dom.btnDiagWake.addEventListener("click", () => {
      state.sfx.play("tap");
      wakeAssistant({ reason: "diag_panel_retry", openVoice: true });
    });
  }
  if (dom.btnDiagTalk) {
    dom.btnDiagTalk.addEventListener("click", () => {
      state.sfx.play("open");
      toggleDiagPanel(false);
      showLayer("talk-layer");
      if (state.voice) updateVoiceUi(state.voice.getState());
      if (dom.talkInput) setTimeout(() => { try { dom.talkInput.focus(); } catch (e) { /* ignore */ } }, 40);
    });
  }
  if (dom.btnTalkWake) {
    dom.btnTalkWake.addEventListener("click", () => {
      state.sfx.play("tap");
      wakeAssistant({ reason: "talk_layer_wake", openVoice: true });
    });
  }
  if (dom.btnBoboTalk) {
    dom.btnBoboTalk.addEventListener("click", () => {
      state.sfx.play("open");
      toggleDiagPanel(false);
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
      if (state.voiceCall) {
        const res = await state.voiceCall.setEnabled(nextEnabled);
        if (nextEnabled && res && (res.status === "denied" || res.status === "error")) {
          toast(stripJargonForUser(res.reason || res.errorCode, "语音没连上，请允许麦克风权限后重试"), 2800);
          return;
        }
      } else if (window.__kidsSupaiSdkVoiceOwned && state.supaiSdk) {
        const res = await state.supaiSdk.setVoiceEnabled(nextEnabled);
        if (nextEnabled && res && res.ok === false) {
          toast(stripJargonForUser(res.detail || res.error, "语音没连上，请允许麦克风权限后重试"), 2800);
          return;
        }
      }
      state.voice.setUserCallEnabled(nextEnabled);
      syncVoiceCallAudioSuppression(nextEnabled ? "vcall_toggle_on" : "vcall_toggle_off");
    });
  }
  if (dom.talkQuick) {
    dom.talkQuick.addEventListener("click", (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-say], [data-local-action]") : null;
      if (!btn) return;
      const localAction = btn.getAttribute("data-local-action") || "";
      const sayText = btn.getAttribute("data-say") || "";
      state.sfx.play("tap");
      if (localAction === "wake_assistant") {
        wakeAssistant({ reason: "quick_pill_wake", openVoice: true });
        return;
      }
      closeLayer("talk-layer");
      if (localAction === "read_again" && state.subtitle) {
        state.subtitle.replay();
      }
      if (sayText) {
        sendChildSpeak(sayText, { source: "quick_pill" });
      }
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
  // 监听平台 #716 JS 注入（#987 纯只读不标污）
  window.addEventListener("supai:agent-js-injected", (ev) => {
    const det = ev?.detail && typeof ev.detail === "object" ? ev.detail : { event: "supai:agent-js-injected" };
    import("./js/voice-stage-bridge.js").then((m) => {
      if (!m.isReadonlyHostInjectEvent(det)) m.reportHostJsInjectedAction(det, { state, renderStageTaintBadge, defaultText: TAINT_JS_TXT });
    }).catch(() => {});
  });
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
  if (dom.btnAuthRefresh) {
    dom.btnAuthRefresh.addEventListener("click", () => {
      if (typeof state.reloadHandler === "function") {
        state.reloadHandler();
      } else {
        window.location.reload();
      }
    });
  }

  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (!d || typeof d !== "object") return;
    if (isGameProtocolEvent(d)) {
      markPlaytimeActivity();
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
    markPlaytimeActivity();
    handleStageEvent(name, data);
  });

  window.addEventListener("pagehide", () => {
    if (state.voiceRouter) state.voiceRouter.exitSpeakQuest("pagehide");
    if (state.uplinkGate) {
      state.uplinkGate.release("speak_quest", "pagehide");
      state.uplinkGate.release("web_tts", "pagehide");
    }
    if (state.voiceCall) state.voiceCall.disconnect("disabled", "pagehide");
    const canBeacon = state.profile && state.playAccum >= 1 && state.playtimeLeaseOwner && !state.playtimeIdlePaused && document.visibilityState === "visible";
    releasePlaytimeLease();
    if (canBeacon) {
      const sec = state.playAccum;
      state.playAccum = 0;
      try {
        const rid = `${state.clientId}-hide-${++state.playtimeReportSeq}-${Date.now()}`;
        const blob = new Blob([JSON.stringify({ seconds: sec, client_id: state.clientId, report_id: rid })], { type: "application/json" });
        if (navigator.sendBeacon) navigator.sendBeacon(`/api/profiles/${state.profile.id}/playtime`, blob);
      } catch (e) { /* ignore */ }
    }
  });
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  const doRegister = () => {
    navigator.serviceWorker.register("/sw.js").then((reg) => {
      document.body.dataset.sw = "registered";
      if (reg && reg.active) document.body.dataset.swActive = "1";
    }).catch((e) => {
      console.info("[kids-island] sw register skipped", e && e.message);
    });
  };
  if (document.readyState === "complete") {
    doRegister();
  } else {
    window.addEventListener("load", doRegister, { once: true });
  }
}

function startAssistantWarmup(earlySdkPromise = null) {
  // 后台非阻塞预热语音连接（#863/#992）
  if (state.assistantStatus) {
    if (isVoiceCallExplicitlyOff()) {
      syncAssistantStatus();
    } else if (!state.supaiSdk || state.supaiSdk.getState().status !== "connected" || isSiteTaskWaking()) {
      state.assistantStatus.markWaking("站点正在启动中，正在叫醒小助手，现在就可以先点右上角「选课」玩游戏！", { incrementAttempt: true });
    } else {
      syncAssistantStatus();
    }
  }
  (async () => {
    try {
      if (earlySdkPromise) {
        await earlySdkPromise;
      } else if (state.supaiSdk) {
        await state.supaiSdk.init();
      }
    } catch (e) {
      if (state.assistantStatus) state.assistantStatus.recordError("warmup_sdk", e);
    }
    if (state.uplinkGate) state.uplinkGate.reconcile("post_sdk_init");
    if (state.voice) {
      state.voice.start().catch((e) => {
        if (state.assistantStatus) state.assistantStatus.recordError("warmup_voice", e);
      });
    }
    if (state.voiceCall) {
      state.voiceCall.init().then(() => {
        const vcs = state.voiceCall ? state.voiceCall.getState() : null;
        if (vcs && (vcs.errorCode === "policy-blocked" || vcs.errorCode === "permission-403")) {
          toast(vcs.reason || "站点语音权限还没生效，请检查权限设置后重试", 3200);
        }
        syncAssistantStatus();
      }).catch((e) => {
        if (state.assistantStatus) state.assistantStatus.recordError("warmup_voice_call", e);
        syncAssistantStatus();
      });
    }
    syncAssistantStatus();
  })();
}

// 启动
async function boot() {
  if (state.booting) return;
  state.booting = true;
  state.ready = false;
  document.body.dataset.ready = "false";
  const bootStartedAt = Date.now();
  state.bootWakeSpoken = false;
  state.bootWakeSpeechAttempts = 0;
  disarmWakeSpeechRetry();
  const useBootWakeWait = !!(state.supaiSdk && isHostedOriginForWake() && !isLocalExplicitVoiceOffPref());
  let earlySdkPromise = null;
  showBoot(true, useBootWakeWait ? "站点正在启动中，正在叫醒波波…" : "正在加载你的冒险地图");
  if (useBootWakeWait) {
    earlySdkPromise = state.supaiSdk.init().catch((e) => {
      if (state.assistantStatus) state.assistantStatus.recordError("warmup_sdk", e);
      return null;
    });
    if (state.voiceCall) {
      state.voiceCall.applySdkVoiceState(state.supaiSdk.getState(), { requestedEnabled: true });
    }
  }
  try {
    // 冷启动仅拉精简课程包摘要与档案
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
      || state.packs.find((p) => p.pack_id === "age-4-5")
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
    const sp = storageGet("kids-island:pid");
    state.profiles = profiles;
    state.profile = (sp && profiles.find((p) => String(p.id) === sp)) || profiles[0];
    storageSet("kids-island:pid", String(state.profile.id));
    refreshUnlocked();
    loadStoredOutfit();
    updateHeader();
    applyOutfit();
    const bootCidQ = state.clientId ? `?client_id=${encodeURIComponent(state.clientId)}` : "";
    const bootStagePromise = state.api.get(`/api/profiles/${state.profile.id}/stage/state${bootCidQ}`).catch((e) => {
      console.warn("[kids-island] restore stage state prefetch failed", e && e.message);
      return null;
    });
    state._prefetchedStageState = bootStagePromise;
    await Promise.all([loadDailyQuest(), bootStagePromise]);
    showWelcomeCompanion();
    await restoreStageState();
    connectSSE();
    startPlaytime();
    if (state.bridge) state.bridge.start();
    // 短等待直达，慢唤醒解除遮罩（#992）
    if (useBootWakeWait && earlySdkPromise && isSiteTaskWaking()) {
      const waitBudgetMs = window.__kidsBootWakeWaitMs !== undefined
        ? Math.max(0, Number(window.__kidsBootWakeWaitMs) || 0)
        : 950;
      const remainMs = Math.max(0, waitBudgetMs - (Date.now() - bootStartedAt));
      if (remainMs > 0) {
        showBoot(true, "站点正在启动中，波波正在醒来…");
        await Promise.race([earlySdkPromise, new Promise((r) => setTimeout(r, remainMs))]);
      }
    }
    // 解除启动遮罩（#863/#864/#992）
    showBoot(false);
    state.ready = true;
    document.body.dataset.ready = "true";
    if (state.pendingOpenLessons) {
      state.pendingOpenLessons = false;
      openLessonDrawer();
    }
    startEventPolling();
    startAssistantWarmup(earlySdkPromise);
    if (useBootWakeWait && isSiteTaskWaking()) {
      announceSiteStartingOnce({ fromGesture: false });
    }
    scheduleStateReport(true);
    window.dispatchEvent(new CustomEvent("kids-ready"));
  } catch (e) {
    console.error("[kids-island] boot failed", e);
    if (state.assistantStatus) state.assistantStatus.recordError("boot", e);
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
    sdkSnapshot: state.supaiSdk && typeof state.supaiSdk.getCompactSnapshot === "function"
      ? state.supaiSdk.getCompactSnapshot()
      : null,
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
    dailyQuest: state.dailyQuest,
    restOpen: state.restOpen,
    playtime: { ...state.playtime },
    playtimeTracker: {
      booted: state.playtimeBooted,
      sessionActiveSec: state.playtimeSessionActiveSec,
      idlePaused: state.playtimeIdlePaused,
      leaseOwner: state.playtimeLeaseOwner,
      eyecareEnabled: !state.profile || state.profile.eyecare_enabled !== false,
    },
    sse: document.body.dataset.sse || null,
    sseConnected: state.sseConnected,
    pollCount: state.pollCount,
    pollBackoffMs: state.pollBackoffMs,
    stateReportCount: state.stateReportCount,
    stateReportDeduped: state.stateReportDeduped,
    stateReportCoalesced: state.stateReportCoalesced,
    agentCommandsInFlight: state.agentCommandsInFlight,
    agentCommandsMaxInFlight: state.agentCommandsMaxInFlight,
    agentCommandsDeduped: state.agentCommandsDeduped,
    authExpired: state.authExpired,
    authExpiredCount: state.authExpiredCount,
    authExpiredSource: state.authExpiredSource,
    pendingOpenLessons: state.pendingOpenLessons,
    lessonDrawerOpening: state.lessonDrawerOpening,
    sfxPlays: state.sfx.plays,
    sfxMix: state.sfx.getMixState(),
    openLayer: state.openLayer,
    clientId: state.clientId,
    blockedPassiveStageSwitches: state.blockedPassiveStageSwitches,
    lastBlockedStageSwitch: state.lastBlockedStageSwitch,
    pendingEyecareReminder: state.pendingEyecareReminder,
    bootWakeSpoken: !!state.bootWakeSpoken,
    bootWakeSpeechAttempts: state.bootWakeSpeechAttempts || 0,
    siteTaskWaking: isSiteTaskWaking(),
    voiceCallActive: isVoiceCallSuppressing(),
    assistantOutboundBlocked: state.assistantOutboundBlocked,
    voiceCall: state.voiceCall ? state.voiceCall.getState() : null,
    assistantStatus: state.assistantStatus ? state.assistantStatus.getState() : null,
    diagOpen: state.diagOpen,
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
      trackReadyState: state.supaiSdk ? state.supaiSdk.getState().voiceTrackReadyState : "",
      lastStopReason: state.supaiSdk ? state.supaiSdk.getState().voiceLastStopReason : "",
      nativeResumeCount: state.supaiSdk ? Number(state.supaiSdk.getState().voiceNativeResumeCount || 0) : 0,
      framesPlayed: state.supaiSdk ? Number(state.supaiSdk.getState().voiceFramesPlayed || 0) : 0,
      sdkScriptPending: state.supaiSdk ? !!state.supaiSdk.getState().sdkScriptPending : false,
      sdkLateRecovered: state.supaiSdk ? !!state.supaiSdk.getState().sdkLateRecovered : false,
      sdkLoadMs: state.supaiSdk ? state.supaiSdk.getState().sdkLoadMs : null,
    },
    templateState: state.templateState,
    htmlSummary: state.htmlSummary,
    gameSession: { ...state.gameSession },
    postClearChoices: state.postClearChoices,
    stateReportCount: state.stateReportCount,
    stateReportDeduped: state.stateReportDeduped,
    profileSwitchSeq: Number(state.profileSwitchSeq || 0),
    dailyQuestLoading: !!state.dailyQuestLoading,
    profileOpBusy: state.profileOpBusy ? { ...state.profileOpBusy } : null,
    forwardedSpeechCount: Number(state.forwardedSpeechCount || 0),
    lastForwardedSpeech: state.lastForwardedSpeech ? { ...state.lastForwardedSpeech } : null,
    lastReadPrompt: (state.blindMode && state.blindMode.active) ? "" : (state.lastReadPrompt || ""),
    shadowProtectTerms: extractShadowProtectTerms(),
  };
}

installAuthFetchGuard();
state.api.setUnauthorizedHandler(({ path, status }) => {
  handleAuthExpired({ source: "api_client", url: path || "", status: status || 401 });
});
setupStageAndSubtitles();
bindUi();
registerServiceWorker();
window.__kidsIsland = {
  getState: publicState,
  navigateLocal: async (opts = {}) => {
    if (opts && opts.lesson_id) {
      const lid = String(opts.lesson_id);
      const known = (state.lessonsById && state.lessonsById.get(lid)) || { id: lid, pack_id: opts.pack_id ?? "", title: opts.title || lid, kind: opts.kind || "template" };
      await navigateToLesson(opts.pack_id ? { ...known, pack_id: opts.pack_id } : known, { bypassGuard: true });
      return { ok: true, status: 200, lesson_id: lid };
    }
    showWelcomeCompanion();
    await syncHomeToServer();
    return { ok: true, status: 200, scene: (opts && opts.scene) || "island" };
  },
  sendPlaytime,
  refreshPlaytime: () => sendPlaytime(1),
  syncNow: syncPlaytimeAndProfile,
  sendChildSpeak,
  subtitle: state.subtitle,
  audioArbiter: state.subtitle ? state.subtitle.arbiter : null,
  sfx: state.sfx,
  bridge: state.bridge,
  voice: state.voice,
  voiceCall: state.voiceCall,
  voiceRouter: state.voiceRouter,
  uplinkGate: state.uplinkGate,
  supaiSdk: state.supaiSdk,
  gameFinish: state.gameFinish,
  assistantStatus: state.assistantStatus,
  wakeAssistant,
  toggleDiagPanel,
  recordUserAction,
  setReloadHandler: (fn) => { state.reloadHandler = typeof fn === "function" ? fn : null; },
  setPlaytimeTestConfig: (cfg = {}) => {
    if (Number.isFinite(cfg.idleTimeoutMs)) state.playtimeIdleTimeoutMs = Math.max(500, Number(cfg.idleTimeoutMs));
    if (Number.isFinite(cfg.continuousRemindSec)) state.playtimeContinuousRemindSec = Math.max(1, Number(cfg.continuousRemindSec));
    if (Number.isFinite(cfg.lastActiveAt)) state.playtimeLastActiveAt = Number(cfg.lastActiveAt);
  },
};
boot();
