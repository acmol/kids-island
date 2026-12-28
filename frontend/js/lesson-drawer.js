/**
 * 选课抽屉按需懒加载模块（课程包筛选、难度快筛、关键词搜索、分年级识字大纲）。
 * 仅在点击「选课」或切换课程包时动态 import，保持首屏 1Mbps 冷启动零额外传输负担。
 */
import { kindIcon, starSvg, clamp } from "./icons.js";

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
}) {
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
          h("span", { class: `diff-chip diff-${String(u.difficulty || "L1").toLowerCase()}`, text: u.difficulty || "L1" })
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
    frag.appendChild(searchRow);

    const diffOrder = ["L1", "L2", "L3"];
    const diffLabels = { L1: "L1 启蒙", L2: "L2 进阶", L3: "L3 挑战" };
    const availDiffs = new Set();
    for (const w of state.catalog.weeks || []) {
      for (const l of w.lessons || []) {
        const d = l.meta && l.meta.difficulty ? String(l.meta.difficulty) : "";
        if (d) availDiffs.add(d);
      }
    }
    const orderedDiffs = [
      ...diffOrder.filter((d) => availDiffs.has(d)),
      ...Array.from(availDiffs).filter((d) => !diffOrder.includes(d)).sort(),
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
          text: diffLabels[d] || d,
        });
        dBtn.addEventListener("click", () => {
          state.selectedDifficulty = d;
          state.sfx.play("tap");
          renderLessonDrawer();
        });
        diffRow.appendChild(dBtn);
      }
      frag.appendChild(diffRow);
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
          )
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
    if (!state.catalog || !state.catalogCache.has(state.catalog.pack_id)) {
      await ensureCatalogLoaded(state.catalog ? state.catalog.pack_id : null, { force: true });
    }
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
