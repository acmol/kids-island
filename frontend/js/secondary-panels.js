/** 换装间与家长算术锁/看板入口（按需懒加载，减轻 1Mbps 首屏传输压力；BoboView 由入口注入，零回流已打包 companion.js）。 */
import { outfitIcon } from "./icons.js";

const _LAZY_CSS_KIDS_SECONDARY_PANELS_CSS = "/* ---------- 换装间 ---------- */\n#dress-layer .dress-sheet { width: min(94vw, 780px); height: min(88dvh, 640px); }\n.dress-body {\n  flex: 1 1 auto;\n  min-height: 0;\n  display: grid;\n  grid-template-columns: minmax(0, .92fr) minmax(0, 1.08fr);\n  gap: 14px;\n  padding: 2px 18px 18px 22px;\n}\n.dress-preview {\n  min-height: 0;\n  display: flex;\n  flex-direction: column;\n  align-items: center;\n  gap: 6px;\n  padding: 10px 12px 14px;\n  border-radius: 26px;\n  background: radial-gradient(circle at 50% 38%, #fff8dc 0%, #e4f8ff 58%, #d8f4e7 100%);\n  box-shadow: inset 0 0 0 2px rgba(226, 186, 126, .35);\n  overflow: hidden;\n}\n.dress-spotlight { flex: 1 1 auto; min-height: 0; width: 100%; display: flex; align-items: center; justify-content: center; }\n.dress-spotlight .bobo { height: 100%; width: auto; max-width: 100%; }\n.dress-stars { font-size: 19px; color: #7a4a24; }\n.dress-stars b { font-size: 26px; color: #e97b25; }\n.dress-current { font-size: 15px; color: #8a6a48; }\n.outfit-list { min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding: 2px 4px 4px 2px; }\n.outfit-card {\n  width: 100%;\n  min-height: 76px;\n  display: flex;\n  align-items: center;\n  gap: 12px;\n  padding: 10px 14px;\n  border: 3px solid transparent;\n  border-radius: 22px;\n  background: #fffef9;\n  box-shadow: 0 4px 0 #e7c894;\n  color: var(--ink);\n  cursor: pointer;\n  text-align: left;\n  transition: transform .08s ease, box-shadow .08s ease;\n}\n.outfit-card:active:not(:disabled) { transform: translateY(3px); box-shadow: 0 1px 0 #e7c894; }\n.outfit-card.equipped { border-color: #ffb03b; box-shadow: 0 4px 0 #e2a33d, 0 0 0 4px rgba(255, 211, 92, .32); }\n.outfit-card:disabled { background: #f7f1e4; opacity: .78; cursor: not-allowed; box-shadow: 0 4px 0 #e6dcc8; }\n.outfit-thumb {\n  width: 48px;\n  height: 48px;\n  border-radius: 16px;\n  flex: 0 0 auto;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  background: #fff2cf;\n  color: #c27a25;\n}\n.outfit-thumb svg { width: 30px; height: 30px; }\n.outfit-info { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px; }\n.outfit-name { font-size: 20px; }\n.outfit-req { font-size: 14px; color: #9a7a55; }\n.outfit-state { flex: 0 0 auto; font-size: 14px; padding: 4px 10px; border-radius: 999px; background: #ffe9bd; color: #9a5a1d; }\n.outfit-card.equipped .outfit-state { background: #ffb03b; color: #fff; }\n.outfit-card:disabled .outfit-state { background: #e9e1d2; color: #8d7f6d; }\n\n/* ---------- 家长算术锁 ---------- */\n#parent-lock-layer .lock-sheet { width: min(94vw, 470px); }\n.lock-body { padding: 4px 22px 24px; display: flex; flex-direction: column; align-items: center; gap: 10px; }\n.lock-question {\n  width: 100%;\n  text-align: center;\n  font-size: clamp(32px, 5vw, 42px);\n  color: #6b4428;\n  background: #fff;\n  border-radius: 22px;\n  padding: 12px 8px;\n  box-shadow: 0 4px 0 #e7c894;\n  letter-spacing: 2px;\n}\n.lock-input {\n  width: 100%;\n  height: 64px;\n  border: 3px solid #e7c894;\n  border-radius: 20px;\n  text-align: center;\n  font-size: 32px;\n  color: #4a3423;\n  background: #fff;\n  outline: none;\n  user-select: text;\n  -webkit-user-select: text;\n}\n.lock-input:focus { border-color: #ffb03b; box-shadow: 0 0 0 4px rgba(255, 179, 71, .25); }\n.lock-error { min-height: 24px; font-size: 16px; color: #c96a3a; }\n.lock-sheet.shake { animation: lockShake .4s ease; }\n@keyframes lockShake { 0%, 100% { transform: translateX(0); } 25% { transform: translateX(-9px); } 50% { transform: translateX(9px); } 75% { transform: translateX(-6px); } }\n.keypad { width: 100%; display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }\n.keypad button {\n  min-height: 58px;\n  border: 0;\n  border-radius: 18px;\n  background: linear-gradient(180deg, #fffef9, #ffefcf);\n  box-shadow: 0 4px 0 #ddb473;\n  font-size: 26px;\n  color: #5b3f24;\n  cursor: pointer;\n}\n.keypad button:active { transform: translateY(3px); box-shadow: 0 1px 0 #ddb473; }\n.keypad button[data-key=\"clear\"] { background: linear-gradient(180deg, #fff3ea, #ffdcc4); color: #b45a20; font-size: 21px; }\n.keypad button[data-key=\"ok\"] { background: linear-gradient(180deg, #a7e6a6, #6fd077); box-shadow: 0 4px 0 #4ba85c; color: #fff; font-size: 22px; }\n.keypad button[data-key=\"ok\"]:active { box-shadow: 0 1px 0 #4ba85c; }\n@media (max-width: 820px) {\n  .dress-body { grid-template-columns: 1fr; grid-template-rows: minmax(180px, 42%) minmax(0, 1fr); padding: 2px 14px 14px; }\n  .dress-stars { font-size: 16px; }\n}\n.dq-loading-banner{display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:14px;background:#fff7e1;border:1.5px dashed #e6b85c;color:#8a5116;font-size:13px;font-weight:800}\n.dq-loading-dot{width:10px;height:10px;border-radius:50%;background:#ff9c3b;flex:0 0 10px;animation:dqPulse 1s ease-in-out infinite}\n@keyframes dqPulse{0%,100%{opacity:.35;transform:scale(.85)}50%{opacity:1;transform:scale(1.15)}}\n.dq-skel-card{min-height:92px;border-radius:16px;border:2px dashed #edd3a0;background:linear-gradient(180deg,#fffdf8,#fff5de);padding:10px;display:flex;flex-direction:column;justify-content:center;gap:6px}\n.dq-skel-line{height:12px;border-radius:999px;background:#f3dfc0}\n.dq-skel-line.short{width:56%}\n@media (max-width:640px){.dq-skel-card{min-height:56px;padding:8px 10px}}\n\n";
function _ensureStyle_kids_secondary_panels_css() {
  if (typeof document === "undefined" || document.getElementById("kids-secondary-panels-css")) return;
  const st = document.createElement("style");
  st.id = "kids-secondary-panels-css";
  st.textContent = _LAZY_CSS_KIDS_SECONDARY_PANELS_CSS;
  const ref = document.head.querySelector('link[rel="stylesheet"]');
  document.head.insertBefore(st, ref || null);
}
_ensureStyle_kids_secondary_panels_css();

export function createSecondaryPanels({
  state,
  dom,
  h,
  BoboView,
  toast,
  showLayer,
  closeLayer,
  refreshUnlocked,
  outfitName,
  persistOutfit,
  applyOutfit,
  refreshProfile,
  domainName,
  updateHeader,
  navigateToLesson,
  pollStageEvents,
  loadDailyQuest,
  loadProgress,
  loadStoredOutfit,
  connectSSE,
  startPlaytime,
  visiblePacks,
  scheduleStateReport,
  refreshCompanionQuestView,
}) {
  const ACTIVE_PROFILE_KEY = "kids-island:pid";
  const saveActivePid = (id) => { try { localStorage.setItem(ACTIVE_PROFILE_KEY, String(id)); } catch (e) { /* ignore */ } };

  state.renderDailyQuestLoading = (container, existing, onOpenLessons) => {
    const childName = state.profile ? (state.profile.nickname || "") : "";
    const panel = h("section", {
      class: "companion-quickplay dq-panel dq-panel-loading",
      "data-testid": "companion-quickplay",
      "data-loading": "1",
      "data-completed": "0",
      "data-total": "3",
      "data-pending-wrong": "0",
      "aria-label": "正在加载今日 3 关小探险",
      "aria-busy": "true",
    });
    const moreBtn = h("button", {
      type: "button",
      class: "quickplay-more dq-more-btn",
      "data-testid": "quick-open-lessons",
      text: "全部课程 →",
    });
    moreBtn.addEventListener("click", () => { if (onOpenLessons) onOpenLessons(); });
    const head = h("div", { class: "quickplay-head dq-head" },
      h("div", { class: "dq-head-left" },
        h("span", { class: "quickplay-title dq-title", text: "今日 3 关小探险" }),
        h("span", { class: "dq-progress-pill", "data-testid": "dq-loading-chip", text: "加载中…" })
      ),
      moreBtn
    );
    const notice = h("div", { class: "dq-loading-banner", "data-testid": "dq-loading" },
      h("span", { class: "dq-loading-dot" }),
      h("span", { text: `正在加载${childName ? `「${childName}」` : "新宝贝"}的今日探险…` })
    );
    const grid = h("div", { class: "quickplay-grid dq-track", "data-testid": "dq-track" });
    for (let i = 0; i < 3; i += 1) {
      grid.appendChild(h("div", { class: "dq-skel-card", "aria-hidden": "true" },
        h("span", { class: "dq-skel-line short" }),
        h("span", { class: "dq-skel-line" })
      ));
    }
    panel.append(head, notice, grid);
    if (existing && existing.parentNode === container) existing.replaceWith(panel);
    else container.appendChild(panel);
    return true;
  };

  async function refreshProfilesList() {
    const list = await state.api.get("/api/profiles");
    if (Array.isArray(list) && list.length) {
      state.profiles = list;
      if (state.profile) {
        const cur = list.find((p) => Number(p.id) === Number(state.profile.id));
        if (cur) state.profile = { ...state.profile, ...cur };
      }
    }
    return state.profiles || [];
  }

  async function switchProfile(targetId, { reloadParent = false, skipProfilesRefresh = false } = {}) {
    const seq = (Number(state.profileSwitchSeq || 0) + 1);
    state.profileSwitchSeq = seq;
    const isLatest = (pid) => (
      Number(state.profileSwitchSeq || 0) === seq
      && state.profile
      && Number(state.profile.id) === Number(pid)
    );
    let list = Array.isArray(state.profiles) ? state.profiles : [];
    let target = list.find((p) => Number(p.id) === Number(targetId));
    if (!target) {
      list = await refreshProfilesList();
      if (Number(state.profileSwitchSeq || 0) !== seq) return null;
      target = list.find((p) => Number(p.id) === Number(targetId));
    }
    if (!target) throw new Error("找不到要切换的孩子档案");
    state.profile = target;
    saveActivePid(target.id);
    state.progress = {};
    state.progressLoaded = false;
    state.parentReport = null;
    state.parentSelectedHanzi = null;
    state.catalogCache.clear();
    state.catalog = null;
    state.hanziIndex = null;
    state.hanziGradeCache.clear();
    state.packsDirty = true;
    state.prefsDirtyCache = true;
    state.dailyQuest = null;
    state.dailyQuestLoading = true;
    state.learningPrefs = null;
    state.postClearChoices = null;
    state.lastEventId = 0;
    state.restShown = false;
    refreshUnlocked();
    loadStoredOutfit();
    updateHeader();
    applyOutfit();
    if (typeof refreshCompanionQuestView === "function") refreshCompanionQuestView();
    connectSSE();
    startPlaytime();
    if (state.bridge) state.bridge.syncNow("profile_switch", { force: true }).catch(() => {});
    scheduleStateReport(true, { force: true });

    // 后台并发预热进度与课程列表，严格带请求序号防过期响应覆写，不再串行阻塞切档与看板落定
    const progressJob = typeof loadProgress === "function"
      ? loadProgress({ seq }).catch(() => {})
      : Promise.resolve();
    const coursesJob = state.api.get(`/api/courses?profile_id=${target.id}`).then((c) => {
      if (!isLatest(target.id)) return;
      state.packs = c.packs || [];
      state.packsFetchedAt = Date.now();
      state.packsProfileId = target.id;
      state.packsDirty = false;
      if (c.learning_preferences) state.learningPrefs = c.learning_preferences;
      const ok = visiblePacks();
      if (ok.length && (!state.pack || !ok.some((p) => p.pack_id === state.pack.pack_id))) {
        state.pack = ok[0];
      }
    }).catch(() => {});

    const questJob = typeof loadDailyQuest === "function"
      ? loadDailyQuest({ seq })
      : Promise.resolve();
    const wantParent = !!(reloadParent && state.openLayer === "parent-layer");
    const parentJob = wantParent
      ? loadParentReport({ seq, skipCoverageIfCached: true, skipProfilesRefresh: true })
      : Promise.resolve();

    if (wantParent) {
      // 看板打开时：并行等待首页每日三关与新档案家长看板落定（从 2 轮串行压为 1 轮并发）
      await Promise.all([questJob, parentJob]);
      if (!skipProfilesRefresh && isLatest(target.id)) {
        refreshProfilesList().catch(() => {});
      }
    } else {
      await Promise.all([questJob, progressJob, coursesJob]);
    }
    if (isLatest(target.id)) scheduleStateReport(true);
    return target;
  }

  async function createProfile(nickname, theme = "island") {
    const name = String(nickname || "").trim();
    if (!name) throw new Error("请输入孩子昵称");
    const created = await state.api.post("/api/profiles", { nickname: name, theme });
    await refreshProfilesList();
    return created;
  }

  async function deleteProfile(pid) {
    const numId = Number(pid);
    const wasCurrent = !!(state.profile && Number(state.profile.id) === numId);
    const res = await state.api.request(`/api/profiles/${numId}`, { method: "DELETE" });
    // 乐观移除已删档，避免删除后再额外串行等待一轮 GET /api/profiles
    if (Array.isArray(state.profiles)) {
      state.profiles = state.profiles.filter((p) => Number(p.id) !== numId);
    }
    let list = Array.isArray(state.profiles) ? state.profiles : [];
    if (!list.length) {
      list = await refreshProfilesList();
    }
    if (wasCurrent && list.length) {
      await switchProfile(list[0].id, {
        reloadParent: state.openLayer === "parent-layer",
        skipProfilesRefresh: true,
      });
      refreshProfilesList().catch(() => {});
    } else {
      // 删除非当前活跃档：当前孩子的成长报告未变，直接原地重绘档案列表并后台校准
      if (state.openLayer === "parent-layer" && state.parentReport) {
        try {
          const { renderParentReport } = await ensureParentReportRenderer();
          await renderParentReport(state.parentReport, state.knowledgeCoverage);
        } catch (_) {
          await loadParentReport({ skipCoverageIfCached: true, skipProfilesRefresh: true });
        }
      } else if (state.openLayer === "parent-layer") {
        await loadParentReport({ skipCoverageIfCached: true, skipProfilesRefresh: true });
      }
      refreshProfilesList().catch(() => {});
    }
    return res;
  }
  async function onLearningPreferencesChanged(prefs) {
    if (prefs) {
      state.learningPrefs = {
        prioritized: prefs.prioritized || [],
        blocked: prefs.blocked || [],
        hanzi_curriculum_blocked: (prefs.blocked || []).includes("literacy"),
      };
    }
    state.catalogCache.clear();
    state.catalog = null;
    state.hanziIndex = null;
    state.hanziGradeCache.clear();
    state.packsDirty = true;
    state.prefsDirtyCache = true;
    if (state.drawerMode === "hanzi_grades" && state.learningPrefs && state.learningPrefs.hanzi_curriculum_blocked) {
      state.drawerMode = "packs";
    }
    await Promise.all([
      state.profile
        ? state.api.get(`/api/courses?profile_id=${state.profile.id}`).then((c) => {
            state.packs = c.packs || [];
            state.packsFetchedAt = Date.now();
            state.packsProfileId = state.profile.id;
            state.packsDirty = false;
            if (c.learning_preferences) state.learningPrefs = c.learning_preferences;
            const ok = state.packs.filter((p) => p.pack_id !== "sample" && Number(p.lessons || 0) > 0);
            if (ok.length && (!state.pack || !ok.some((p) => p.pack_id === state.pack.pack_id))) state.pack = ok[0];
          }).catch(() => {})
        : Promise.resolve(),
      typeof loadDailyQuest === "function" ? loadDailyQuest() : Promise.resolve(),
    ]);
  }
  let keypadBuilt = false;
  let parentReportPromise = null;

  function shake(node) {
    if (!node) return;
    node.classList.remove("shake");
    void node.offsetWidth;
    node.classList.add("shake");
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

  function openDressPanel() {
    showLayer("dress-layer");
    state.sfx.play("open");
    renderDressPanel();
    refreshProfile();
  }

  function ensureKeypad() {
    if (keypadBuilt || !dom.parentKeypad) return;
    keypadBuilt = true;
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

  async function openParentLock() {
    ensureKeypad();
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
        set_cookie: true,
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

  async function ensureParentReportRenderer() {
    if (!parentReportPromise) {
      parentReportPromise = import("./parent-report.js").then(({ createParentReportRenderer }) => {
        state.loadedModules.add("parent-report");
        return createParentReportRenderer({
          state, dom, h, toast, shake, closeLayer, domainName, updateHeader,
          loadParentReport, navigateToLesson, openParentLock, pollStageEvents,
          onLearningPreferencesChanged, switchProfile, createProfile, deleteProfile,
          refreshProfilesList,
        });
      }).catch((e) => {
        parentReportPromise = null;
        throw e;
      });
    }
    return parentReportPromise;
  }

  async function loadParentReport({ seq = null, skipCoverageIfCached = false, skipProfilesRefresh = false } = {}) {
    if (!state.profile || !state.parentToken) return null;
    const reqPid = Number(state.profile.id);
    const reqSeq = seq != null ? Number(seq) : Number(state.profileSwitchSeq || 0);
    const isLatest = () => (
      state.profile
      && Number(state.profile.id) === reqPid
      && Number(state.profileSwitchSeq || 0) === reqSeq
    );
    try {
      const covPromise = (skipCoverageIfCached && state.knowledgeCoverage)
        ? Promise.resolve(state.knowledgeCoverage)
        : state.api.get("/api/knowledge/coverage").catch(() => null);
      const profilesPromise = skipProfilesRefresh
        ? Promise.resolve(null)
        : (typeof refreshProfilesList === "function" ? refreshProfilesList().catch(() => null) : Promise.resolve(null));
      const [rep, cov] = await Promise.all([
        state.api.get(`/api/parent/profiles/${reqPid}/report?parent_token=${encodeURIComponent(state.parentToken)}`, {
          "X-Parent-Token": state.parentToken,
        }),
        covPromise,
        profilesPromise,
      ]);
      if (!isLatest()) return null;
      state.parentReport = rep;
      if (cov) state.knowledgeCoverage = cov;
      if (rep) {
        const { renderParentReport } = await ensureParentReportRenderer();
        if (!isLatest()) return null;
        await renderParentReport(rep, state.knowledgeCoverage);
      }
      return rep;
    } catch (e) {
      if (!isLatest()) return null;
      if (e && e.status === 403) {
        state.parentToken = null;
        closeLayer("parent-layer");
        await openParentLock();
      } else {
        dom.parentBody.replaceChildren(h("div", { class: "empty-tip", text: "读取失败，请点右上角「刷新」再试一次" }));
      }
      return null;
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

  async function openParentEntry() {
    if (state.parentToken && Date.now() < state.parentTokenExp) {
      await openParentPanel();
      return;
    }
    state.parentToken = null;
    await openParentLock();
  }

  return { openDressPanel, renderDressPanel, openParentEntry, openParentLock, submitParentAnswer, openParentPanel, loadParentReport };
}
