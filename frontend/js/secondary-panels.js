/** 换装间与家长算术锁/看板入口（按需懒加载，减轻 1Mbps 首屏传输压力）。 */
import { BoboView } from "./companion.js";
import { outfitIcon } from "./icons.js";

export function createSecondaryPanels({
  state,
  dom,
  h,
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
}) {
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
          onLearningPreferencesChanged,
        });
      }).catch((e) => {
        parentReportPromise = null;
        throw e;
      });
    }
    return parentReportPromise;
  }

  async function loadParentReport() {
    if (!state.profile || !state.parentToken) return;
    try {
      const [rep, cov] = await Promise.all([
        state.api.get(`/api/parent/profiles/${state.profile.id}/report?parent_token=${encodeURIComponent(state.parentToken)}`, {
          "X-Parent-Token": state.parentToken,
        }),
        state.api.get("/api/knowledge/coverage").catch(() => null),
      ]);
      state.parentReport = rep;
      state.knowledgeCoverage = cov;
      if (rep) {
        const { renderParentReport } = await ensureParentReportRenderer();
        await renderParentReport(rep, cov);
      }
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
