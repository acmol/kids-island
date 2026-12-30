/**
 * 选课抽屉按需懒加载模块（课程包筛选、难度快筛、关键词搜索、分年级识字大纲）。
 * 仅在点击「选课」或切换课程包时动态 import，保持首屏 1Mbps 冷启动零额外传输负担。
 */
import { kindIcon, starSvg, clamp } from "./icons.js";

const DIFF_ORDER = ["L1", "L2", "L3", "L4", "L5"];
const DIFF_LABELS = {
  L1: "L1 启蒙",
  L2: "L2 进阶",
  L3: "L3 挑战",
  L4: "L4 高阶",
  L5: "L5 大师",
};

function diffLabel(code) {
  const key = String(code || "").toUpperCase();
  return DIFF_LABELS[key] || code || "L1";
}

const DRAWER_SPK_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 9v6h4l5 4V5L7 9H3z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.2 6a8.5 8.5 0 0 1 0 12" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>';

const _LAZY_CSS_KIDS_LESSON_DRAWER_CSS = "/* ---------- 选课抽屉 ---------- */\n.lesson-read-btn { display: inline-flex; align-items: center; justify-content: center; width: 48px; height: 48px; min-width: 48px; min-height: 48px; border-radius: 50%; background: linear-gradient(180deg, #fff9dc, #ffd86b); border: 2px solid #e5a935; color: #744010; cursor: pointer; flex: 0 0 auto; box-shadow: 0 2px 0 rgba(168, 108, 24, .35); }\n.lesson-read-btn svg { width: 22px; height: 22px; display: block; pointer-events: none; }\n.lesson-read-btn:active { transform: scale(.92); }\n.lesson-controls {\n  flex: 0 0 auto;\n  display: flex;\n  flex-direction: column;\n  gap: 8px;\n  padding: 2px 20px 10px 24px;\n  border-bottom: 2px dashed #edd4a6;\n}\n.lesson-search-row { display: flex; align-items: center; gap: 6px; }\n.lesson-search-input { flex: 1 1 auto; min-width: 0; height: 38px; padding: 0 12px; border: 2px solid #ecd09c; border-radius: 14px; background: #fffdf7; color: #5b3a1d; font-family: inherit; font-size: 14px; outline: none; }\n.lesson-search-input:focus { border-color: #f39d3b; box-shadow: 0 0 0 3px rgba(243, 157, 59, .2); }\n.lesson-search-clear { flex: 0 0 auto; min-height: 48px; min-width: 56px; padding: 0 12px; border: 2px solid #ecd09c; border-radius: 14px; background: #fff5df; color: #7c522c; font-family: inherit; font-size: 14px; font-weight: 700; cursor: pointer; }\n.lesson-filter-bar {\n  display: flex;\n  align-items: center;\n  gap: 8px;\n  min-height: 48px;\n}\n.lesson-filter-toggle {\n  flex: 0 0 auto;\n  min-height: 48px;\n  min-width: 88px;\n  padding: 0 14px;\n  border: 2px solid #e6c48c;\n  border-radius: 16px;\n  background: #fffdf6;\n  color: #6b4428;\n  font-family: inherit;\n  font-size: 14px;\n  font-weight: 800;\n  cursor: pointer;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  gap: 4px;\n  box-shadow: 0 2px 0 #e6c58e;\n  white-space: nowrap;\n}\n.lesson-filter-toggle[aria-expanded=\"true\"] {\n  background: linear-gradient(180deg, #ffefc8, #ffe0a3);\n  border-color: #df9a39;\n  color: #4f2c0b;\n}\n.lesson-filter-toggle:active { transform: translateY(2px); box-shadow: 0 0 0 #e6c58e; }\n.lesson-filter-summary {\n  flex: 1 1 auto;\n  min-width: 0;\n  font-size: 13px;\n  color: #8a6642;\n  overflow: hidden;\n  text-overflow: ellipsis;\n  white-space: nowrap;\n}\n.lesson-filter-reset {\n  flex: 0 0 auto;\n  min-height: 48px;\n  min-width: 56px;\n  padding: 0 12px;\n  border: 2px solid #eed6aa;\n  border-radius: 14px;\n  background: #fff7e6;\n  color: #8c521a;\n  font-family: inherit;\n  font-size: 13px;\n  font-weight: 700;\n  cursor: pointer;\n  white-space: nowrap;\n}\n.lesson-filter-panel {\n  display: flex;\n  flex-direction: column;\n  gap: 8px;\n}\n.lesson-filter-panel[hidden] { display: none; }\n.pack-switcher {\n  position: relative;\n  display: flex;\n  gap: 8px;\n  overflow-x: auto;\n  padding-bottom: 2px;\n  scrollbar-width: none;\n}\n.pack-switcher::-webkit-scrollbar { display: none; }\n.pack-tab {\n  flex: 1 0 auto;\n  min-height: 52px;\n  padding: 8px 14px;\n  border: 2px solid #ecd09c;\n  border-radius: 18px;\n  background: #fffdf6;\n  color: #7c522c;\n  cursor: pointer;\n  display: flex;\n  flex-direction: column;\n  align-items: flex-start;\n  justify-content: center;\n  gap: 2px;\n  box-shadow: 0 3px 0 #e6c48c;\n  transition: transform .08s ease, box-shadow .08s ease, background .15s ease;\n}\n.pack-tab:active { transform: translateY(2px); box-shadow: 0 1px 0 #e6c48c; }\n.pack-tab.active {\n  background: linear-gradient(180deg, #ffcf6e, #ffa93e);\n  border-color: #e68d22;\n  color: #4f2c0b;\n  box-shadow: 0 3px 0 #d07e19;\n}\n.pack-tab-title { font-size: 16px; line-height: 1.2; white-space: nowrap; }\n.pack-tab-meta { font-size: 12px; opacity: .82; white-space: nowrap; }\n.filter-row {\n  display: flex;\n  align-items: center;\n  gap: 6px;\n  overflow-x: auto;\n  padding: 2px 0;\n  scrollbar-width: none;\n}\n.filter-row::-webkit-scrollbar { display: none; }\n.filter-pill {\n  flex: 0 0 auto;\n  min-height: 48px;\n  min-width: 48px;\n  padding: 6px 14px;\n  border: 2px solid #eed6aa;\n  border-radius: 999px;\n  background: #fffef9;\n  color: #7e5630;\n  font-size: 15px;\n  cursor: pointer;\n  white-space: nowrap;\n  box-shadow: 0 2px 0 #e6c58e;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n}\n.filter-pill:active { transform: translateY(2px); box-shadow: 0 0 0 #e6c58e; }\n.filter-pill.active {\n  background: #5cb9e8;\n  border-color: #3f93c4;\n  color: #fff;\n  box-shadow: 0 2px 0 #347aa6;\n}\n.filter-pill.week-pill.active {\n  background: #7fd47a;\n  border-color: #4ba557;\n  color: #1d4a25;\n  box-shadow: 0 2px 0 #3f8f4b;\n}\n.pack-tab.hz-curriculum-tab {\n  border-color: #93d6a4;\n  background: linear-gradient(180deg, #f3fff5, #e3faea);\n  color: #1f6a37;\n  box-shadow: 0 3px 0 #74c288;\n}\n.pack-tab.hz-curriculum-tab.active {\n  background: linear-gradient(180deg, #68d388, #3fb364);\n  border-color: #2f9650;\n  color: #fff;\n  box-shadow: 0 3px 0 #267b41;\n}\n.hz-grade-pill.active {\n  background: linear-gradient(180deg, #ffb44c, #ff8c2e);\n  border-color: #dc721a;\n  color: #fff;\n  box-shadow: 0 2px 0 #b85c12;\n}\n.hz-stage-banner {\n  display: flex;\n  flex-direction: column;\n  gap: 6px;\n  padding: 12px 14px;\n  border-radius: 18px;\n  background: linear-gradient(135deg, #fffaf0, #fff0d1);\n  border: 2px solid #f0cb88;\n  box-shadow: 0 4px 0 rgba(215, 165, 92, .25);\n}\n.hz-banner-top {\n  display: flex;\n  align-items: center;\n  justify-content: space-between;\n  gap: 8px;\n  flex-wrap: wrap;\n}\n.hz-banner-title {\n  display: flex;\n  align-items: center;\n  gap: 8px;\n  flex-wrap: wrap;\n  color: #5b3716;\n  font-size: 16px;\n}\n.hz-tier-pill {\n  padding: 2px 9px;\n  border-radius: 999px;\n  font-size: 12px;\n  font-weight: 700;\n}\n.hz-tier-pill.lower { background: #e5faeb; color: #1d743b; border: 1px solid #8bd8a1; }\n.hz-tier-pill.upper { background: #e8f3ff; color: #205796; border: 1px solid #96c2f2; }\n.hz-banner-stat { font-size: 13px; font-weight: 700; color: #9c5b1e; }\n.hz-banner-sub { font-size: 13px; color: #7a5533; line-height: 1.4; }\n.hz-progress-track {\n  height: 8px;\n  border-radius: 999px;\n  background: rgba(214, 170, 102, .28);\n  overflow: hidden;\n}\n.hz-progress-track i {\n  display: block;\n  height: 100%;\n  border-radius: 999px;\n  background: linear-gradient(90deg, #62cf7c, #ffb444);\n  transition: width .25s ease;\n}\n.hz-unit-grid {\n  display: grid;\n  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));\n  gap: 10px;\n}\n.hz-unit-card {\n  flex-direction: column;\n  align-items: stretch;\n  gap: 8px;\n  padding: 12px 14px;\n  text-align: left;\n}\n.hz-unit-head {\n  display: flex;\n  align-items: center;\n  gap: 6px;\n  flex-wrap: wrap;\n}\n.hz-unit-no {\n  padding: 2px 8px;\n  border-radius: 999px;\n  background: #ffebc2;\n  color: #8c4a12;\n  font-size: 12px;\n  font-weight: 800;\n}\n.hz-unit-theme {\n  flex: 1 1 auto;\n  font-size: 15px;\n  font-weight: 800;\n  color: #4a321d;\n  min-width: 0;\n}\n.hz-unit-chars {\n  display: flex;\n  gap: 5px;\n  flex-wrap: wrap;\n}\n.hz-unit-foot {\n  display: flex;\n  align-items: center;\n  justify-content: space-between;\n  gap: 6px;\n  font-size: 12px;\n  color: #8c643c;\n}\n.hz-unit-meta { font-weight: 600; }\n.lesson-list { display: flex; flex-direction: column; gap: 12px; }\n.week-block { display: flex; flex-direction: column; gap: 10px; }\n.week-head { display: flex; align-items: center; gap: 8px; margin-top: 6px; color: #8a5a2b; font-size: 18px; flex-wrap: wrap; }\n.week-head::before { content: \"\"; width: 12px; height: 12px; border-radius: 50%; background: #ffb347; box-shadow: 0 0 0 4px rgba(255, 179, 71, .25); flex: 0 0 auto; }\n.week-head-title { flex: 1 1 auto; min-width: 0; }\n.stage-badge {\n  display: inline-flex;\n  align-items: center;\n  padding: 2px 10px;\n  border-radius: 999px;\n  font-size: 13px;\n  color: #fff;\n  background: #ff9b45;\n  flex: 0 0 auto;\n}\n.stage-badge.stage-l1 { background: #64b86c; }\n.stage-badge.stage-l2 { background: #5599e8; }\n.stage-badge.stage-l3 { background: #9b74e8; }\n.stage-badge.stage-l4 { background: #e0822b; }\n.stage-badge.stage-l5 { background: #c93b6b; }\n.week-hanzi-bar {\n  display: flex;\n  align-items: center;\n  gap: 5px;\n  flex-wrap: wrap;\n  padding: 6px 12px;\n  border-radius: 16px;\n  background: #fff9e8;\n  border: 2px solid #f0d7a3;\n  font-size: 14px;\n  color: #8a5a2b;\n}\n.week-hanzi-label { font-size: 13px; color: #9a6e3e; }\n.hanzi-chip {\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  min-width: 28px;\n  height: 28px;\n  padding: 0 6px;\n  border-radius: 10px;\n  background: #fff;\n  color: #df6c2a;\n  font-size: 16px;\n  box-shadow: 0 2px 0 #ebd19e;\n}\n.parent-tip-card {\n  border-radius: 16px;\n  background: #f3fbff;\n  border: 2px solid #c9e7f6;\n  padding: 8px 12px;\n  color: #38637c;\n  font-size: 14px;\n}\n.parent-tip-summary {\n  cursor: pointer;\n  list-style: none;\n  font-size: 14px;\n  color: #2f6c8d;\n}\n.parent-tip-summary::-webkit-details-marker { display: none; }\n.parent-tip-summary::before { content: \"▸ \"; }\n.parent-tip-card[open] .parent-tip-summary::before { content: \"▾ \"; }\n.parent-tip-list {\n  margin: 8px 0 2px;\n  padding-left: 18px;\n  display: flex;\n  flex-direction: column;\n  gap: 4px;\n  line-height: 1.45;\n}\n.lesson-card {\n  width: 100%;\n  min-height: 80px;\n  display: flex;\n  align-items: center;\n  gap: 14px;\n  padding: 12px 16px;\n  border: 0;\n  border-radius: 24px;\n  background: #fffef9;\n  box-shadow: 0 5px 0 #e7c894, 0 8px 16px rgba(140, 95, 45, .08);\n  text-align: left;\n  cursor: pointer;\n  color: var(--ink);\n  transition: transform .08s ease, box-shadow .08s ease;\n}\n.lesson-card:active { transform: translateY(4px); box-shadow: 0 1px 0 #e7c894; }\n.lesson-card.current { box-shadow: 0 5px 0 #f0b35a, 0 0 0 3px #ffd88f; }\n.lesson-icon {\n  width: 54px;\n  height: 54px;\n  flex: 0 0 auto;\n  border-radius: 18px;\n  display: inline-flex;\n  align-items: center;\n  justify-content: center;\n  color: #fff;\n  box-shadow: inset 0 -4px 0 rgba(0, 0, 0, .12);\n}\n.lesson-icon svg { width: 28px; height: 28px; }\n.lesson-icon[data-domain=\"math\"] { background: linear-gradient(180deg, #ffb85f, #f08a35); }\n.lesson-icon[data-domain=\"literacy\"] { background: linear-gradient(180deg, #ff9fb5, #ef6f8e); }\n.lesson-icon[data-domain=\"coding\"] { background: linear-gradient(180deg, #86c9ff, #5599e8); }\n.lesson-icon[data-domain=\"science\"] { background: linear-gradient(180deg, #8fe0a3, #4fc477); }\n.lesson-info { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 4px; }\n.lesson-title { font-size: clamp(19px, 2vw, 22px); line-height: 1.25; color: #543a24; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }\n.lesson-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; color: #9a7a55; }\n.kind-chip { padding: 1px 9px; border-radius: 999px; background: #f4e7d0; color: #8a6a48; }\n.kind-chip[data-kind=\"template\"], .kind-chip[data-kind=\"html\"] { background: #ffe1c2; color: #b46224; }\n.kind-chip[data-kind=\"image\"] { background: #d8f3ff; color: #2f7a9c; }\n.kind-chip[data-kind=\"video\"] { background: #e4dcff; color: #6f52b8; }\n.kind-chip[data-kind=\"companion\"] { background: #d9f6e2; color: #2f8a54; }\n.diff-chip { padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #eef6ff; color: #3672b4; }\n.diff-chip.diff-l1 { background: #e3f7e8; color: #2e8445; }\n.diff-chip.diff-l2 { background: #e5f1ff; color: #2f6db8; }\n.diff-chip.diff-l3 { background: #f2e8ff; color: #7142b8; }\n.diff-chip.diff-l4 { background: #fff0dc; color: #b45a0c; }\n.diff-chip.diff-l5 { background: #ffe8f0; color: #b42458; }\n.kp-chip { padding: 1px 8px; border-radius: 999px; font-size: 12px; background: #fff1d6; color: #9c5a18; }\n.lesson-best { flex: 0 0 auto; display: flex; flex-direction: column; align-items: flex-end; gap: 4px; font-size: 14px; color: #b98a55; }\n.star-row { display: inline-flex; gap: 2px; }\n.star-row svg { width: 18px; height: 18px; }\n.star-row .on { color: #ffb02e; }\n.star-row .off { color: #eadbc2; }\n@media (max-width: 600px) {\n  #lessons-layer .sheet.drawer {\n    width: min(96vw, 620px);\n    height: calc(100% - max(12px, env(safe-area-inset-top) + env(safe-area-inset-bottom) + 8px));\n    margin: max(6px, env(safe-area-inset-top)) max(6px, env(safe-area-inset-right)) max(6px, env(safe-area-inset-bottom)) 0;\n    border-radius: 24px;\n  }\n  #lessons-layer .sheet-head { padding: 10px 12px 6px 14px; gap: 8px; }\n  #lessons-layer .sheet-head h2 { font-size: 20px; }\n  #lessons-layer .sheet-sub { font-size: 12.5px; margin-top: 2px; }\n  #lessons-layer .round-close { width: 48px; height: 48px; }\n  #lessons-layer .lesson-controls { padding: 2px 12px 8px; gap: 6px; }\n  #lessons-layer .pack-tab { min-height: 48px; padding: 6px 11px; border-radius: 15px; }\n  #lessons-layer .pack-tab-title { font-size: 14.5px; }\n  #lessons-layer .pack-tab-meta { font-size: 11px; }\n  #lessons-layer .lesson-filter-panel { gap: 6px; }\n  #lessons-layer .filter-pill { font-size: 13.5px; padding: 6px 12px; }\n  #lessons-layer .sheet-body { padding: 4px 12px 18px; }\n  #lessons-layer .week-head { font-size: 15.5px; margin-top: 2px; }\n  #lessons-layer .lesson-list { gap: 10px; }\n  #lessons-layer .week-block { gap: 8px; }\n  #lessons-layer .lesson-card:not(.hz-unit-card) {\n    display: grid;\n    grid-template-columns: 42px minmax(0, 1fr) auto;\n    grid-template-rows: auto auto;\n    column-gap: 10px;\n    row-gap: 6px;\n    align-items: start;\n    padding: 10px 12px;\n    border-radius: 20px;\n    min-height: 76px;\n  }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-read-btn { grid-column: 3; grid-row: 1; align-self: center; width: 34px; height: 34px; min-width: 34px; min-height: 34px; }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-icon {\n    width: 42px;\n    height: 42px;\n    border-radius: 14px;\n    grid-column: 1;\n    grid-row: 1;\n  }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-icon svg { width: 22px; height: 22px; }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-info {\n    grid-column: 2;\n    grid-row: 1;\n    gap: 4px;\n  }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-title {\n    font-size: 16.5px;\n    line-height: 1.3;\n    white-space: normal;\n    display: -webkit-box;\n    -webkit-line-clamp: 2;\n    -webkit-box-orient: vertical;\n    overflow: hidden;\n  }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-meta { gap: 5px; font-size: 12.5px; }\n  #lessons-layer .lesson-card:not(.hz-unit-card) .lesson-best {\n    grid-column: 1 / -1;\n    grid-row: 2;\n    flex-direction: row;\n    align-items: center;\n    justify-content: space-between;\n    padding-top: 6px;\n    border-top: 1px dashed #f0dfc2;\n    font-size: 12.5px;\n  }\n}\n\n";
function _ensureStyle_kids_lesson_drawer_css() {
  if (typeof document === "undefined" || document.getElementById("kids-lesson-drawer-css")) return;
  const st = document.createElement("style");
  st.id = "kids-lesson-drawer-css";
  st.textContent = _LAZY_CSS_KIDS_LESSON_DRAWER_CSS;
  const ref = document.head.querySelector('link[rel="stylesheet"]');
  document.head.insertBefore(st, ref || null);
}
_ensureStyle_kids_lesson_drawer_css();

function renderStarsRow(h, best) {
  const row = h("span", { class: "star-row", "aria-hidden": "true" });
  for (let i = 0; i < 3; i++) {
    const tpl = document.createElement("template");
    tpl.innerHTML = starSvg(i < best ? "on" : "off");
    row.appendChild(tpl.content.firstElementChild);
  }
  return row;
}

export function createLessonDrawerController({
  state,
  dom,
  h,
  visiblePacks,
  ensureCatalogLoaded,
  toast,
  navigateToLesson,
  kindLabel,
  domainName,
  onSpeak,
}) {
  function makeCardReadBtn(testid, label, speechText) {
    if (typeof onSpeak !== "function") return null;
    const spk = h("span", {
      class: "lesson-read-btn",
      role: "button",
      tabindex: "0",
      "data-testid": testid,
      "aria-label": `听关名：${label}`,
      title: "点我听这一关的名字",
      html: DRAWER_SPK_SVG,
    });
    const fire = (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      if (state.sfx) state.sfx.play("tap");
      onSpeak(speechText, { userInitiated: true, keepSubtitle: true });
    };
    spk.addEventListener("pointerdown", (ev) => ev.stopPropagation());
    spk.addEventListener("click", fire);
    spk.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") fire(ev); });
    return spk;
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
  async function ensureHanziIndexLoaded({ force = false } = {}) {
    if (!force && state.hanziIndex) return state.hanziIndex;
    const pidQ = state.profile ? `?profile_id=${encodeURIComponent(state.profile.id)}` : "";
    const cacheMode = state.prefsDirtyCache ? "no-cache" : "default";
    const data = await state.api.get(`/api/hanzi/index${pidQ}`, {}, { cache: cacheMode });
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
    const cacheMode = state.prefsDirtyCache ? "no-cache" : "default";
    const data = await state.api.get(`/api/hanzi/grades/${encodeURIComponent(gid)}${pidQ}`, {}, { cache: cacheMode });
    state.hanziGradeFetchCount += 1;
    state.hanziGradeCache.set(gid, data);
    return data;
  }

  function scrollActivePackTabIntoView() {
    if (!dom.lessonControls) return;
    const sw = dom.lessonControls.querySelector('[data-testid="pack-switcher"]');
    const activeTab = sw && sw.querySelector(".pack-tab.active");
    if (!sw || !activeTab) return;
    const alignNow = () => {
      const swRect = sw.getBoundingClientRect();
      const tabRect = activeTab.getBoundingClientRect();
      if (!swRect.width || !tabRect.width) return;
      // 精确相对容器起点计算位置：若激活标签在 scrollLeft=0 时即可完整展示，保持左首标签完整贴左；
      // 否则按整张标签左对齐滚动（Math.floor 避免亚像素截断），消除左边界半截裁切（如裁成“蒙课”）。
      const activeLeft = Math.max(0, Math.floor(tabRect.left - swRect.left + sw.scrollLeft));
      const activeRight = activeLeft + Math.ceil(tabRect.width);
      if (activeRight <= sw.clientWidth + 1) {
        sw.scrollLeft = 0;
        return;
      }
      const maxScroll = Math.max(0, sw.scrollWidth - sw.clientWidth);
      if (activeLeft <= maxScroll) {
        sw.scrollLeft = activeLeft;
        return;
      }
      const tabs = Array.from(sw.querySelectorAll(".pack-tab"));
      let chosen = maxScroll;
      for (const t of tabs) {
        const tr = t.getBoundingClientRect();
        const tl = Math.max(0, Math.floor(tr.left - swRect.left + sw.scrollLeft));
        if (tl + sw.clientWidth >= activeRight - 1 && tl <= maxScroll) {
          chosen = tl;
          break;
        }
      }
      sw.scrollLeft = chosen;
    };
    alignNow();
    // 抽屉首次打开时 kids-ui.woff2 按需懒加载完成后字宽可能微变，就绪后再校准一次
    if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === "function") {
      document.fonts.ready.then(() => {
        if (sw.isConnected && activeTab.isConnected && state.openLayer === "lessons-layer") {
          alignNow();
        }
      }).catch(() => {});
    }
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
          h("span", { class: `diff-chip diff-${String(u.difficulty || "L1").toLowerCase()}`, text: diffLabel(u.difficulty || "L1") }),
          makeCardReadBtn(`hanzi-unit-read-${u.unit_id}`, u.title || u.theme, `第 ${u.unit_no} 关，${u.theme}，一共认识 ${u.char_count} 个汉字`)
        ),
        h("div", { class: "hz-unit-chars" },
          ...(u.chars || []).map((ch) => h("span", { class: "hanzi-chip", text: ch }))
        ),
        h("div", { class: "hz-unit-foot" },
          h("span", { class: "hz-unit-meta", text: `${u.char_count}字${u.write_count ? ` · 会写${u.write_count}` : ""}${u.polyphone_count ? ` · 多音${u.polyphone_count}` : ""}` }),
          h("span", { class: "lesson-best" }, renderStarsRow(h, best), h("span", { text: best > 0 ? `${best}星` : "去闯关" }))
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
        state.selectedDifficulty = "all";
        state.lessonSearch = "";
        if (wasHanzi && state.catalog && p.pack_id === state.catalog.pack_id) {
          state.sfx.play("tap");
          renderLessonDrawer();
        } else {
          switchPack(p.pack_id);
        }
      });
      switcher.appendChild(btn);
    }
    const hanziBlocked = !!(state.learningPrefs && state.learningPrefs.hanzi_curriculum_blocked);
    if (!hanziBlocked) {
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
    }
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
      scrollActivePackTabIntoView();
      return;
    }

    const isCompactNarrow = typeof window !== "undefined" && (window.innerWidth <= 375 || window.innerHeight <= 700);
    if (typeof state.lessonFiltersExpanded !== "boolean") {
      state.lessonFiltersExpanded = !isCompactNarrow;
    }
    const filtersExpanded = state.lessonFiltersExpanded;
    const weeks = state.catalog.weeks || [];
    const weekDisplayMap = new Map();
    weeks.forEach((w, idx) => {
      const disp = Number(w.display_week) > 0 ? Number(w.display_week) : (idx + 1);
      weekDisplayMap.set(String(w.week), disp);
    });

    const activeFilterParts = [];
    if (state.lessonSearch) activeFilterParts.push(`搜「${state.lessonSearch}」`);
    if (state.selectedDifficulty !== "all") activeFilterParts.push(diffLabel(state.selectedDifficulty));
    if (state.selectedDomain !== "all") {
      const dObj = (state.catalog.domains || []).find((d) => d.id === state.selectedDomain);
      activeFilterParts.push((dObj && dObj.name) || domainName(state.selectedDomain));
    }
    if (state.selectedWeek !== "all") {
      const dispW = weekDisplayMap.get(String(state.selectedWeek));
      activeFilterParts.push(dispW ? `第${dispW}周` : `第${state.selectedWeek}周`);
    }

    const filterBar = h("div", { class: "lesson-filter-bar", "data-testid": "lesson-filter-bar" });
    const toggleBtn = h("button", {
      type: "button",
      class: "lesson-filter-toggle",
      "data-testid": "lesson-filter-toggle",
      "aria-expanded": filtersExpanded ? "true" : "false",
      "aria-controls": "lesson-filter-panel",
      text: filtersExpanded
        ? "收起筛选 ▴"
        : (activeFilterParts.length ? `筛选(${activeFilterParts.length}) ▾` : "筛选与搜索 ▾"),
    });
    toggleBtn.addEventListener("click", () => {
      state.lessonFiltersExpanded = !state.lessonFiltersExpanded;
      state.sfx.play("tap");
      renderLessonControls();
    });
    filterBar.appendChild(toggleBtn);
    filterBar.appendChild(h("span", {
      class: "lesson-filter-summary",
      "data-testid": "lesson-filter-summary",
      text: activeFilterParts.length ? activeFilterParts.join(" · ") : "可按难度、领域、周次或关键词快筛",
    }));
    if (activeFilterParts.length) {
      const resetBtn = h("button", {
        type: "button",
        class: "lesson-filter-reset",
        "data-testid": "lesson-filter-reset",
        text: "重置",
      });
      resetBtn.addEventListener("click", () => {
        state.lessonSearch = "";
        state.selectedDifficulty = "all";
        state.selectedDomain = "all";
        state.selectedWeek = "all";
        state.sfx.play("tap");
        renderLessonDrawer();
      });
      filterBar.appendChild(resetBtn);
    }
    frag.appendChild(filterBar);

    const filterPanel = h("div", {
      id: "lesson-filter-panel",
      class: "lesson-filter-panel",
      "data-testid": "lesson-filter-panel",
      hidden: !filtersExpanded,
    });

    const searchRow = h("div", { class: "lesson-search-row" });
    const searchInput = h("input", {
      type: "search",
      class: "lesson-search-input",
      "data-testid": "lesson-search",
      placeholder: "搜关卡名或知识点（如：恐龙蛋、拼音、乘法）",
      "aria-label": "搜索关卡或知识点",
      value: state.lessonSearch || "",
    });
    searchInput.value = state.lessonSearch || "";
    searchInput.addEventListener("input", (ev) => {
      state.lessonSearch = String(ev.target.value || "").slice(0, 40);
      renderLessonListOnly();
    });
    searchRow.appendChild(searchInput);
    if (state.lessonSearch) {
      const clearBtn = h("button", { type: "button", class: "lesson-search-clear", "data-testid": "lesson-search-clear", text: "清空" });
      clearBtn.addEventListener("click", () => {
        state.lessonSearch = "";
        renderLessonDrawer();
      });
      searchRow.appendChild(clearBtn);
    }
    filterPanel.appendChild(searchRow);

    const availDiffs = new Set();
    for (const w of weeks) {
      for (const l of w.lessons || []) {
        const d = l.meta && l.meta.difficulty ? String(l.meta.difficulty) : "";
        if (d) availDiffs.add(d);
      }
    }
    const orderedDiffs = [
      ...DIFF_ORDER.filter((d) => availDiffs.has(d)),
      ...Array.from(availDiffs).filter((d) => !DIFF_ORDER.includes(d)).sort(),
    ];
    if (orderedDiffs.length > 1) {
      const diffRow = h("div", { class: "filter-row", role: "group", "aria-label": "按难度筛选", "data-testid": "difficulty-filters" });
      const allDiff = h("button", {
        type: "button",
        class: `filter-pill${state.selectedDifficulty === "all" ? " active" : ""}`,
        "data-testid": "filter-diff-all",
        text: "全部难度",
      });
      allDiff.addEventListener("click", () => {
        state.selectedDifficulty = "all";
        state.sfx.play("tap");
        renderLessonDrawer();
      });
      diffRow.appendChild(allDiff);
      for (const d of orderedDiffs) {
        const active = state.selectedDifficulty === d;
        const dBtn = h("button", {
          type: "button",
          class: `filter-pill${active ? " active" : ""}`,
          "data-difficulty": d,
          "data-testid": `filter-diff-${d}`,
          text: diffLabel(d),
        });
        dBtn.addEventListener("click", () => {
          state.selectedDifficulty = d;
          state.sfx.play("tap");
          renderLessonDrawer();
        });
        diffRow.appendChild(dBtn);
      }
      filterPanel.appendChild(diffRow);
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
      filterPanel.appendChild(domRow);
    }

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
      weeks.forEach((w, idx) => {
        const wKey = String(w.week);
        const dispWeek = Number(w.display_week) > 0 ? Number(w.display_week) : (idx + 1);
        const active = state.selectedWeek === wKey;
        const label = w.stage ? `第${dispWeek}周 ${w.stage}` : `第${dispWeek}周`;
        const btn = h("button", {
          type: "button",
          class: `filter-pill week-pill${active ? " active" : ""}`,
          "data-week": wKey,
          "data-display-week": String(dispWeek),
          "data-testid": `filter-week-${w.week}`,
          title: w.title || label,
          text: label,
        });
        btn.addEventListener("click", () => {
          state.selectedWeek = wKey;
          state.sfx.play("tap");
          renderLessonDrawer();
        });
        weekRow.appendChild(btn);
      });
      filterPanel.appendChild(weekRow);
    }

    frag.appendChild(filterPanel);
    dom.lessonControls.replaceChildren(frag);
    scrollActivePackTabIntoView();
  }

  function renderLessonListOnly() {
    if (!state.catalog || state.drawerMode === "hanzi_grades") return;
    const blockedCats = new Set((state.learningPrefs && state.learningPrefs.blocked) || []);
    const prioritizedCats = new Set((state.learningPrefs && state.learningPrefs.prioritized) || []);
    const totalLessons = (state.catalog.weeks || []).reduce((acc, w) => acc + (w.lessons || []).length, 0);
    const q = String(state.lessonSearch || "").trim().toLowerCase();
    const frag = document.createDocumentFragment();
    let shownCount = 0;
    for (const week of state.catalog.weeks || []) {
      if (state.selectedWeek !== "all" && String(week.week) !== state.selectedWeek) continue;
      const filteredLessons = (week.lessons || []).filter((l) => {
        const meta = l.meta && typeof l.meta === "object" ? l.meta : null;
        const catId = (meta && meta.category) || "";
        if (catId && blockedCats.has(catId)) return false;
        if (state.selectedDomain !== "all" && l.domain !== state.selectedDomain) return false;
        const diff = meta && meta.difficulty ? String(meta.difficulty) : "";
        if (state.selectedDifficulty !== "all" && diff !== state.selectedDifficulty) return false;
        if (q) {
          const hay = [
            l.title || "",
            l.id || "",
            domainName(l.domain),
            (meta && meta.category_name) || "",
            ...(meta && Array.isArray(meta.tags) ? meta.tags : []),
            ...(meta && Array.isArray(meta.knowledge_point_names) ? meta.knowledge_point_names : []),
          ].join(" ").toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (!filteredLessons.length) continue;

      const dispWeek = Number(week.display_week) > 0 ? Number(week.display_week) : week.week;
      const block = h("div", { class: "week-block", "data-testid": `week-block-${week.week}`, "data-display-week": String(dispWeek) });
      const head = h("div", { class: "week-head" },
        week.stage ? h("span", { class: `stage-badge stage-${String(week.stage).toLowerCase()}`, text: week.stage }) : null,
        h("span", { class: "week-head-title", text: week.title || `第 ${dispWeek} 周` })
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
        const progRec = state.progress[key] || null;
        const lr = l.learning_record && typeof l.learning_record === "object" ? l.learning_record : null;
        const best = Math.max(Number((lr && lr.best_stars) || 0), Number((progRec && progRec.best_stars) || 0));
        const passed = Boolean((lr && lr.passed) || best > 0);
        const played = Boolean((lr && lr.played) || passed || (progRec && Number(progRec.plays || 0) > 0));
        const playStatus = passed ? "passed" : (played ? "played_not_passed" : "unplayed");
        const playCount = Math.max(Number((lr && lr.play_count) || 0), Number((progRec && progRec.plays) || 0));
        const current = state.currentLesson && state.currentLesson.id === l.id && state.stage.getState().kind !== "companion";
        const meta = l.meta && typeof l.meta === "object" ? l.meta : null;
        const kpIds = meta && Array.isArray(meta.knowledge_points) ? meta.knowledge_points : [];
        const kpNames = meta && Array.isArray(meta.knowledge_point_names) && meta.knowledge_point_names.length
          ? meta.knowledge_point_names
          : kpIds;
        const diff = meta && meta.difficulty ? meta.difficulty : "";
        const isPrioritized = Boolean(l.prioritized || (meta && meta.category && prioritizedCats.has(meta.category)));
        const metaRowKids = [
          h("span", { class: "kind-chip", "data-kind": l.kind, text: kindLabel(l.kind) }),
          h("span", { text: (meta && meta.category_name) || domainName(l.domain) }),
        ];
        if (isPrioritized) {
          metaRowKids.push(h("span", {
            class: "diff-chip",
            style: "background:#fff0cc;color:#9a5200;border:1px solid #f0b84b;",
            "data-testid": `lesson-prioritized-${l.id}`,
            text: "重点推荐",
          }));
        }
        if (playStatus === "passed") {
          metaRowKids.push(h("span", {
            class: "diff-chip",
            style: "background:#e6f9ef;color:#147a47;border:1px solid #82d9ac;",
            "data-testid": `lesson-status-${l.id}`,
            text: "已通关",
          }));
        } else if (playStatus === "played_not_passed") {
          metaRowKids.push(h("span", {
            class: "diff-chip",
            style: "background:#fff4e5;color:#a85500;border:1px solid #f5b971;",
            "data-testid": `lesson-status-${l.id}`,
            text: "已玩过",
          }));
        }
        if (diff) {
          metaRowKids.push(h("span", { class: `diff-chip diff-${diff.toLowerCase()}`, text: diffLabel(diff) }));
        }
        if (kpIds.length) {
          metaRowKids.push(h("span", {
            class: "kp-chip",
            "data-testid": `lesson-kp-${l.id}`,
            title: `知识点：${kpNames.join("、")}`,
            text: `${kpIds.length}个知识点`,
          }));
        }
        const statusText = playStatus === "passed"
          ? `最佳 ${best} 星`
          : (playStatus === "played_not_passed" ? (playCount > 0 ? `已玩 ${playCount} 次 · 待通关` : "已玩过 · 待通关") : "还没玩过");
        const btn = h("button", {
          type: "button",
          class: `lesson-card${current ? " current" : ""}`,
          "data-testid": `lesson-${l.id}`,
          "data-kind": l.kind,
          "data-domain": l.domain,
          "data-lesson-id": l.id,
          "data-category": (meta && meta.category) || "",
          "data-prioritized": isPrioritized ? "true" : "false",
          "data-play-status": playStatus,
          "data-played": played ? "true" : "false",
          "data-passed": passed ? "true" : "false",
          "data-play-count": String(playCount),
          "data-difficulty": diff,
          "data-kp-count": String(kpIds.length),
          title: kpNames.length ? `${l.title} · ${statusText} · 知识点：${kpNames.join("、")}` : `${l.title || l.id} · ${statusText}`,
          "aria-label": `${l.title}（${statusText}，${kindLabel(l.kind)}${kpIds.length ? `，含${kpIds.length}个知识点` : ""}）`,
        },
          h("span", { class: "lesson-icon", "data-domain": l.domain, html: kindIcon(l.kind) }),
          h("span", { class: "lesson-info" },
            h("span", { class: "lesson-title", text: l.title || l.id }),
            h("span", { class: "lesson-meta" }, ...metaRowKids)
          ),
          h("span", { class: "lesson-best" },
            renderStarsRow(h, best),
            h("span", { text: statusText })
          ),
          makeCardReadBtn(`lesson-read-${l.id}`, l.title || l.id, `${l.title || l.id}，${(meta && meta.category_name) || domainName(l.domain)}`)
        );
        btn.addEventListener("click", () => navigateToLesson(l));
        block.appendChild(btn);
      }
      frag.appendChild(block);
    }
    const blkHint = blockedCats.size > 0 ? ` · 已按家长设置隐藏 ${blockedCats.size} 类` : "";
    dom.lessonPackSub.textContent = (q || state.selectedDifficulty !== "all" || state.selectedDomain !== "all" || state.selectedWeek !== "all")
      ? `${state.catalog.title || "课程目录"} · 找到 ${shownCount} / ${totalLessons} 课${blkHint}`
      : `${state.catalog.title || "课程目录"} · 共 ${totalLessons} 课，点一下就能开始${blkHint}`;
    if (!shownCount) {
      frag.appendChild(h("div", { class: "empty-tip", "data-testid": "lesson-empty", text: "当前筛选下暂时没有课程，换个关键词、难度或领域看看吧～" }));
    }
    dom.lessonList.replaceChildren(frag);
  }

  function renderLessonDrawer() {
    if (state.drawerMode === "hanzi_grades") {
      renderHanziGradesDrawer();
      return;
    }
    if (!state.catalog) return;
    renderLessonControls();
    renderLessonListOnly();
  }

  async function refreshPacksSilently({ force = false } = {}) {
    if (!force && !state.packsDirty && Date.now() - state.packsFetchedAt < 60000 && state.packs.length > 0) return;
    try {
      const q = state.profile ? `?profile_id=${state.profile.id}` : "";
      const courses = await state.api.get(`/api/courses${q}`);
      state.packsFetchedAt = Date.now();
      state.packsProfileId = state.profile ? state.profile.id : null;
      state.packsDirty = false;
      const next = courses.packs || [];
      if (courses.learning_preferences) state.learningPrefs = courses.learning_preferences;
      const oldSig = (state.packs || []).map((p) => `${p.pack_id}:${p.lessons}`).join(",");
      const newSig = next.map((p) => `${p.pack_id}:${p.lessons}`).join(",");
      state.packs = next;
      const vis = visiblePacks();
      if (vis.length && (!state.pack || !vis.some((p) => p.pack_id === state.pack.pack_id))) {
        state.pack = vis[0];
        state.catalog = null;
      }
      if (oldSig !== newSig && state.openLayer === "lessons-layer") {
        renderLessonControls();
      }
    } catch (e) { /* ignore */ }
  }

  async function syncBeforeOpen() {
    if (state.packsDirty || (state.learningPrefs && state.learningPrefs.blocked && state.learningPrefs.blocked.length && state.packsProfileId !== (state.profile && state.profile.id))) {
      await refreshPacksSilently({ force: true });
    }
    if (!state.catalog) await ensureCatalogLoaded();
  }

  return {
    openHanziGradesView,
    renderHanziGradesDrawer,
    renderLessonControls,
    renderLessonListOnly,
    renderLessonDrawer,
    scrollActivePackTabIntoView,
    refreshPacksSilently,
    syncBeforeOpen,
  };
}
