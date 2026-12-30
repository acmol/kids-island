/** 通关后 3 选 1 选关面板与每日小岛宝箱庆祝弹层（按需懒加载，首屏 0 字节开销，目标 #925 / #962）。 */
const el = (t, c, x) => { const n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; };

const ICONS = {
  trophy: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4h10v5a5 5 0 0 1-10 0V4z" fill="#ffd447" stroke="#b86b0b" stroke-width="1.8" stroke-linejoin="round"/><path d="M7 6H4.5a2 2 0 0 0 0 4H7M17 6h2.5a2 2 0 0 1 0 4H17M12 14v4M8.5 20h7" fill="none" stroke="#b86b0b" stroke-width="1.8" stroke-linecap="round"/></svg>',
  next: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5" fill="#fff2cc" stroke="#e07a12" stroke-width="1.8"/><path d="M12 16.5V7.5M8 11.2L12 7.2l4 4" fill="none" stroke="#d95b00" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  rec_a: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5" fill="#dbf3ff" stroke="#2281b8" stroke-width="1.8"/><polygon points="12,5.5 14.8,12 12,18.5 9.2,12" fill="#ff7f45"/></svg>',
  rec_b: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5" fill="#ddf9e3" stroke="#2a944a" stroke-width="1.8"/><path d="M12 5.8l1.8 3.9 4.2.6-3 3 .7 4.2-3.7-2-3.7 2 .7-4.2-3-3 4.2-.6z" fill="#ffcf38" stroke="#c98014" stroke-width="1.3" stroke-linejoin="round"/></svg>',
  speaker: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 9v6h4l5 4V5L7 9H3z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.2 6a8.5 8.5 0 0 1 0 12" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>',
};

const OVERLAY_CSS = `
.quest-next-banner{
  position:fixed;left:50%;bottom:calc(124px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);
  z-index:42;width:min(calc(100vw - 24px),780px);max-width:calc(100vw - 16px);
  box-sizing:border-box;padding:12px 14px 13px;border-radius:22px;
  background:rgba(255,253,246,.98);border:2.5px solid #f0b95b;
  box-shadow:0 12px 30px rgba(72,44,12,.22);
  font-family:"KidsRound",system-ui,-apple-system,sans-serif;
  overflow-x:hidden;overflow-y:auto;
}
.pc-wrap{display:flex;flex-direction:column;gap:10px;min-width:0}
.pc-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;min-width:0}
.pc-head-left{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;flex:1 1 200px}
.pc-trophy,.pc-trophy svg{width:24px;height:24px;flex:0 0 24px;display:inline-flex;align-items:center;justify-content:center}
.pc-title{margin:0;font-size:16px;font-weight:900;color:#5c310d;line-height:1.25}
.pc-quest-pill{display:inline-flex;align-items:center;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:800;background:#fff1cc;border:1.5px solid #ebb859;color:#874c12;white-space:nowrap}
.pc-quest-pill.done{background:#dff8e5;border-color:#6bc484;color:#1d6a35}
.pc-head-actions{display:flex;align-items:center;gap:6px;flex:0 0 auto}
.pc-chest-cta{border:0;border-radius:999px;padding:6px 14px;min-height:48px;min-width:48px;background:linear-gradient(180deg,#ffae34,#ef7e18);color:#fff;font-family:inherit;font-size:13px;font-weight:900;cursor:pointer;box-shadow:0 3px 0 #b85a0a;white-space:nowrap}
.pc-home-btn{border:1.5px solid #e7c282;border-radius:999px;padding:6px 12px;min-height:48px;min-width:48px;background:#fff7e2;color:#78481a;font-family:inherit;font-size:13px;font-weight:800;cursor:pointer;white-space:nowrap}
.pc-close-btn{border:1.5px solid #e7c282;border-radius:50%;width:48px;height:48px;min-width:48px;min-height:48px;background:#fff9eb;color:#855220;font-family:inherit;font-size:20px;font-weight:900;line-height:1;cursor:pointer;display:inline-flex;align-items:center;justify-content:center}
.pc-read-all-btn{border:1.5px solid #e7c282;border-radius:999px;padding:6px 12px;min-height:48px;min-width:48px;background:linear-gradient(180deg,#fff9dc,#ffe18a);color:#6e3d0e;font-family:inherit;font-size:13px;font-weight:900;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:4px;white-space:nowrap}
.pc-read-all-btn svg,.pc-card-speak svg{width:17px;height:17px;flex:0 0 auto;display:block}
.pc-card-speak{margin-left:auto;display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;min-width:32px;min-height:32px;border-radius:50%;background:linear-gradient(180deg,#fff9dc,#ffd86b);border:1.5px solid #e5a935;color:#744010;cursor:pointer;flex:0 0 auto;box-shadow:0 2px 0 rgba(168,108,24,.35)}
.pc-card-speak:active{transform:scale(.92)}
.pc-sub-note{margin:-4px 0 0;font-size:12.5px;font-weight:700;color:#8a5624;line-height:1.35}
.pc-star-notice{margin:-2px 0 0;padding:7px 11px;border-radius:12px;font-size:12.5px;font-weight:800;line-height:1.45;border:1.5px solid #ebb859;background:#fff4d6;color:#7a4410}
.pc-star-notice.ok{border-color:#5ec481;background:#e4f9ec;color:#166534}
.pc-grid{display:grid;grid-template-columns:1.15fr 1fr 1fr;gap:10px;min-width:0}
.pc-card{
  position:relative;display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-start;
  gap:6px;min-width:0;width:100%;min-height:112px;padding:11px 12px;border-radius:18px;
  text-align:left;cursor:pointer;font-family:inherit;box-sizing:border-box;
  transition:transform .12s ease,box-shadow .12s ease;
}
.pc-card:active{transform:translateY(2px)}
.pc-card.theme-next{border:2.5px solid #f59e0b;background:linear-gradient(180deg,#fffdf5,#ffe9b8);box-shadow:0 4px 0 #d98216}
.pc-card.theme-rec_a{border:2px solid #72c0ea;background:linear-gradient(180deg,#f8fdff,#e1f3ff);box-shadow:0 4px 0 #5aa4cc}
.pc-card.theme-rec_b{border:2px solid #76cc87;background:linear-gradient(180deg,#f9fff9,#e1f9e6);box-shadow:0 4px 0 #5cb06e}
.pc-card-top{width:100%;display:flex;align-items:center;gap:6px;min-width:0}
.pc-icon,.pc-icon svg{width:24px;height:24px;flex:0 0 24px;display:inline-flex;align-items:center;justify-content:center}
.pc-badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:900;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.pc-card.theme-next .pc-badge{background:#ff9924;color:#fff}
.pc-card.theme-rec_a .pc-badge{background:#cdeeff;color:#125882}
.pc-card.theme-rec_b .pc-badge{background:#cff5d6;color:#196632}
.pc-card-body{display:flex;flex-direction:column;gap:4px;min-width:0;width:100%;flex:1 1 auto}
.pc-card-title{font-size:14.5px;font-weight:900;color:#4a290b;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;word-break:break-word}
.pc-card-meta{display:flex;align-items:center;flex-wrap:wrap;gap:5px;font-size:11.5px;font-weight:800;color:#7a532d}
.pc-chip{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;background:rgba(255,255,255,.78);border:1px solid rgba(130,86,40,.18);white-space:nowrap}
.pc-chip-badge{display:none}
.pc-card-cta{margin-top:auto;font-size:12.5px;font-weight:900;color:#c2570a;white-space:nowrap}
.pc-card.theme-rec_a .pc-card-cta{color:#156594}
.pc-card.theme-rec_b .pc-card-cta{color:#1d7438}
.chest-sheet{max-width:420px;text-align:center}.chest-body{padding:18px 20px 22px;display:flex;flex-direction:column;align-items:center;gap:10px}.chest-hero{width:92px;height:82px;display:flex;align-items:center;justify-content:center;border-radius:24px;background:radial-gradient(circle,#fff8d1,#ffd978);border:3px solid #eb9f26}.chest-hero svg{width:64px;height:56px}.chest-reward-title{margin:0;font-size:20px;font-weight:900;color:#6b3b0e}.chest-reward-desc{margin:0;font-size:14px;line-height:1.5;color:#7c5228}.chest-ok-btn{margin-top:4px;min-width:150px;min-height:48px}
@media (max-width:640px){
  .quest-next-banner{width:calc(100vw - 16px);padding:9px 10px 10px;border-radius:18px}
  .pc-wrap{gap:7px}
  .pc-title{font-size:14px}
  .pc-trophy,.pc-trophy svg{width:20px;height:20px;flex:0 0 20px}
  .pc-quest-pill{font-size:11px;padding:2px 7px}
  .pc-home-btn{padding:4px 10px;font-size:12px}
  .pc-read-all-btn{padding:4px 10px;font-size:12px}
  .pc-chest-cta{padding:4px 10px;font-size:12px}
  .pc-grid{grid-template-columns:1fr;gap:7px}
  .pc-card{flex-direction:row;align-items:center;min-height:58px;padding:8px 10px;gap:8px;border-radius:15px}
  .pc-card-top{width:auto;flex:0 0 auto;flex-direction:column;align-items:center;gap:0}
  .pc-card-top .pc-badge{display:none}
  .pc-chip-badge{display:inline-flex;font-weight:900}
  .pc-card.theme-next .pc-chip-badge{background:#ff9924;color:#fff;border-color:#e88514}
  .pc-card.theme-rec_a .pc-chip-badge{background:#cdeeff;color:#125882;border-color:#98d3f2}
  .pc-card.theme-rec_b .pc-chip-badge{background:#cff5d6;color:#196632;border-color:#98dca5}
  .pc-card-body{gap:2px}
  .pc-card-title{font-size:13.5px;-webkit-line-clamp:1}
  .pc-card-meta{font-size:11px;gap:4px}
  .pc-card-cta{margin-top:0;flex:0 0 auto;padding:5px 9px;border-radius:999px;background:rgba(255,255,255,.85);font-size:11.5px}
}
`;

let _resizeBound = null;

function ensureOverlayStyle() {
  if (document.getElementById("dq-overlay-style")) return;
  const st = document.createElement("style");
  st.id = "dq-overlay-style";
  st.textContent = OVERLAY_CSS;
  document.head.appendChild(st);
}

function syncTaintBadgeOffset() {
  const badge = document.getElementById("stage-taint-badge");
  if (badge) badge.style.bottom = "";
}

function positionAboveRail(bannerEl) {
  if (!bannerEl || bannerEl.hidden) return;
  const rail = document.getElementById("subtitle-rail");
  const topBar = document.querySelector(".stage-top");
  const badge = document.getElementById("stage-taint-badge");
  const vh = window.innerHeight || 800;
  let bottomPx = 120;
  if (rail) {
    const r = rail.getBoundingClientRect();
    if (r.height > 0 && r.top > 0) {
      bottomPx = Math.max(12, Math.ceil(vh - r.top) + 10);
    }
  }
  const topBarBottom = topBar ? Math.ceil(topBar.getBoundingClientRect().bottom) : 60;
  const badgeBottom = (badge && !badge.hidden) ? Math.ceil(badge.getBoundingClientRect().bottom) : 0;
  const topLimit = Math.max(topBarBottom, badgeBottom) + 8;
  const availH = Math.max(160, vh - bottomPx - topLimit);
  bannerEl.style.bottom = `${bottomPx}px`;
  bannerEl.style.maxHeight = `${availH}px`;
  syncTaintBadgeOffset();
}

function unbindResize() {
  if (_resizeBound) {
    window.removeEventListener("resize", _resizeBound);
    _resizeBound = null;
  }
}

export function markKeepScored(bannerEl, awarded, renderBadge) {
  const n = Math.max(1, Number(awarded) || 1);
  if (typeof renderBadge === "function") {
    renderBadge({ showRetry: false, keepScored: true, customText: `波波帮你留住星星啦 · 获得 ${n} 颗星` });
  }
  if (!bannerEl || bannerEl.hidden) return;
  const sn = bannerEl.querySelector('[data-testid="post-clear-star-notice"]');
  if (sn) {
    sn.className = "pc-star-notice ok";
    sn.dataset.noticeKind = "keep_scored";
    delete sn.dataset.rejectCode;
    sn.textContent = `波波已经帮你留住这局星星啦，获得 ${n} 颗星星！`;
  }
  const pt = bannerEl.querySelector('[data-testid="post-clear-title"]');
  if (pt) {
    pt.textContent = n >= 3 ? "通关拿满 3 颗星！接下来玩什么？" : `通关获得 ${n} 颗星！接下来玩什么？`;
  }
}

export function markKeepScoreRejected(bannerEl, { code = "", text = "", badge = "" } = {}, renderBadge) {
  const msg = String(text || "这局暂时没能领到星星，点「轮到我来试试！」自己独立闯关就能赢星星哦！");
  const bText = String(badge || "这局暂未获得星星 · 自己闯关就能赢");
  if (typeof renderBadge === "function") {
    renderBadge({ showRetry: true, keepScored: false, customText: bText });
  }
  if (!bannerEl || bannerEl.hidden) return;
  let sn = bannerEl.querySelector('[data-testid="post-clear-star-notice"]');
  if (!sn) {
    const wrap = bannerEl.querySelector(".pc-wrap");
    const head = wrap && wrap.querySelector(".pc-head");
    if (wrap && head) {
      sn = el("p", "pc-star-notice", msg);
      sn.dataset.testid = "post-clear-star-notice";
      head.insertAdjacentElement("afterend", sn);
    }
  }
  if (sn) {
    sn.className = "pc-star-notice";
    sn.dataset.noticeKind = "keep_rejected";
    if (code) sn.dataset.rejectCode = String(code);
    sn.textContent = msg;
  }
}

export function hidePostClearChoices(bannerEl) {
  unbindResize();
  if (!bannerEl) return;
  bannerEl.hidden = true;
  bannerEl.replaceChildren();
  syncTaintBadgeOffset(bannerEl);
}

export function renderPostClearChoices(
  bannerEl,
  { nextChoices = null, dailyQuest = null, stars = null, starNotice = null } = {},
  { onSelectChoice, onGoHome, onOpenChest, onDismiss, onSpeak } = {},
) {
  ensureOverlayStyle();
  if (!bannerEl) return;

  const items = nextChoices && Array.isArray(nextChoices.items) ? nextChoices.items.slice(0, 3) : [];
  const hasQuestOnly = !items.length && dailyQuest && dailyQuest.slot_completed;
  if (!items.length && !hasQuestOnly) {
    hidePostClearChoices(bannerEl);
    return;
  }

  const wrap = el("div", "pc-wrap");
  wrap.dataset.testid = "post-clear-panel";

  const head = el("div", "pc-head");
  const headLeft = el("div", "pc-head-left");
  const trophy = el("span", "pc-trophy");
  trophy.innerHTML = ICONS.trophy;
  const titleText = stars != null && Number(stars) >= 3
    ? "通关拿满 3 颗星！接下来玩什么？"
    : (stars != null && Number(stars) > 0
      ? `通关获得 ${Number(stars)} 颗星！接下来玩什么？`
      : "通关啦！接下来玩什么？");
  const titleEl = el("h3", "pc-title", titleText);
  titleEl.dataset.testid = "post-clear-title";
  headLeft.append(trophy, titleEl);

  if (dailyQuest && dailyQuest.slot_completed) {
    const doneCount = Number(dailyQuest.completed_count || 0);
    const totalSlots = Number(dailyQuest.total_slots || 3);
    const qPill = el(
      "span",
      `pc-quest-pill${dailyQuest.all_completed ? " done" : ""}`,
      dailyQuest.all_completed ? `今日探险 ${doneCount}/${totalSlots} 全部完成！` : `今日探险 ${doneCount}/${totalSlots} 关`,
    );
    qPill.dataset.testid = "post-clear-quest-pill";
    headLeft.appendChild(qPill);
  }

  const headActions = el("div", "pc-head-actions");
  if (dailyQuest && dailyQuest.all_completed && !dailyQuest.chest_opened) {
    const chestBtn = el("button", "pc-chest-cta", "去开今日宝箱！");
    chestBtn.type = "button";
    chestBtn.dataset.testid = "quest-banner-chest";
    chestBtn.addEventListener("click", () => {
      hidePostClearChoices(bannerEl);
      if (onGoHome) onGoHome();
      if (onOpenChest) onOpenChest();
    });
    headActions.appendChild(chestBtn);
  }

  const homeBtn = el("button", "pc-home-btn", "回首页");
  homeBtn.type = "button";
  homeBtn.dataset.testid = "post-clear-home";
  homeBtn.addEventListener("click", () => {
    hidePostClearChoices(bannerEl);
    if (onGoHome) onGoHome();
  });

  const closeBtn = el("button", "pc-close-btn", "×");
  closeBtn.type = "button";
  closeBtn.dataset.testid = "post-clear-close";
  closeBtn.setAttribute("aria-label", "先收起选关面板");
  closeBtn.addEventListener("click", () => {
    hidePostClearChoices(bannerEl);
    if (onDismiss) onDismiss();
  });

  const summarySpeech = (() => {
    if (!items.length) return titleText;
    const ord = ["第一", "第二", "第三"];
    const names = items.map((it, idx) => `${ord[idx] || `第${idx + 1}`}，${String(it.title || it.lesson_id || "新关卡")}`).join("；");
    return `${titleText}${names}。点小喇叭可以再听关名哦！`;
  })();
  if (typeof onSpeak === "function") {
    const readAllBtn = el("button", "pc-read-all-btn");
    readAllBtn.type = "button";
    readAllBtn.dataset.testid = "post-clear-read-all";
    readAllBtn.setAttribute("aria-label", "再听一遍推荐关卡");
    readAllBtn.innerHTML = `${ICONS.speaker}<span>听推荐</span>`;
    readAllBtn.addEventListener("click", () => {
      onSpeak(summarySpeech, { userInitiated: true, essentialPrompt: false, keepSubtitle: true });
    });
    headActions.appendChild(readAllBtn);
  }
  headActions.append(homeBtn, closeBtn);
  head.append(headLeft, headActions);
  wrap.appendChild(head);

  if (starNotice && starNotice.text) {
    const sn = el("p", `pc-star-notice${starNotice.kind === "keep_scored" ? " ok" : ""}`, String(starNotice.text));
    sn.dataset.testid = "post-clear-star-notice";
    sn.dataset.noticeKind = String(starNotice.kind || "info");
    if (starNotice.code) sn.dataset.rejectCode = String(starNotice.code);
    wrap.appendChild(sn);
  }

  const wrMsg = dailyQuest && dailyQuest.wrong_review && dailyQuest.wrong_review.message
    ? String(dailyQuest.wrong_review.message)
    : "";
  if (wrMsg) {
    const note = el("p", "pc-sub-note", wrMsg);
    note.dataset.testid = "post-clear-note";
    wrap.appendChild(note);
  }

  if (items.length) {
    const grid = el("div", "pc-grid");
    grid.dataset.testid = "post-clear-choices";
    grid.setAttribute("role", "group");
    grid.setAttribute("aria-label", "通关后 3 选 1 下一关推荐");

    items.forEach((item, idx) => {
      const theme = item.theme || (idx === 0 ? "next" : (idx === 1 ? "rec_a" : "rec_b"));
      const card = el("button", `pc-card theme-${theme}`);
      card.type = "button";
      card.dataset.testid = `post-clear-choice-${idx}`;
      card.dataset.choiceIndex = String(idx);
      card.dataset.choiceKind = String(item.kind || (idx === 0 ? "next_level" : "recommend"));
      card.dataset.lessonId = String(item.lesson_id || "");
      card.dataset.packId = String(item.pack_id || "");
      card.dataset.template = String(item.template || "");
      card.dataset.domain = String(item.domain || "");
      card.dataset.difficulty = String(item.difficulty || "");
      card.dataset.seriesFallback = item.is_series_fallback ? "1" : "0";
      if (typeof item.quest_slot === "number") card.dataset.questSlot = String(item.quest_slot);
      if (item.is_wrong_review) card.dataset.wrongReview = "1";

      const badgeText = String(item.badge || (idx === 0 ? "下一关 · 更难一点" : "换个游戏玩"));
      const top = el("span", "pc-card-top");
      const iconWrap = el("span", "pc-icon");
      iconWrap.innerHTML = ICONS[theme] || ICONS.rec_a;
      const badgeDesktop = el("span", "pc-badge", badgeText);
      top.append(iconWrap, badgeDesktop);
      let speakBadge = null;
      if (typeof onSpeak === "function") {
        speakBadge = el("span", "pc-card-speak");
        speakBadge.setAttribute("role", "button");
        speakBadge.setAttribute("tabindex", "0");
        speakBadge.dataset.testid = `post-clear-read-${idx}`;
        const cardTitle = String(item.title || item.lesson_id || "开始冒险");
        const speakText = `${idx === 0 ? "下一关" : "换个游戏玩"}，${cardTitle}`;
        speakBadge.setAttribute("aria-label", `听关名：${cardTitle}`);
        speakBadge.title = "点我听这一关的名字";
        speakBadge.innerHTML = ICONS.speaker;
        const doSpeak = (ev) => {
          ev.stopPropagation();
          ev.preventDefault();
          onSpeak(speakText, { userInitiated: true, keepSubtitle: true });
        };
        speakBadge.addEventListener("pointerdown", (ev) => ev.stopPropagation());
        speakBadge.addEventListener("click", doSpeak);
        speakBadge.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") doSpeak(ev); });
        top.appendChild(speakBadge);
      }

      const body = el("span", "pc-card-body");
      const name = el("span", "pc-card-title", String(item.title || item.lesson_id || "开始冒险"));
      const meta = el("span", "pc-card-meta");
      const badgeChip = el("span", "pc-chip pc-chip-badge", badgeText);
      const gameChip = el("span", "pc-chip", String(item.game_label || "趣味闯关"));
      meta.append(badgeChip, gameChip);
      if (idx === 0 && item.difficulty) {
        meta.appendChild(el("span", "pc-chip", String(item.difficulty)));
      }
      body.append(name, meta);

      const ctaText = idx === 0
        ? (item.is_series_fallback ? "挑战进阶 →" : "下一关 →")
        : "换这个 →";
      const cta = el("span", "pc-card-cta", ctaText);

      card.append(top, body, cta);
      card.addEventListener("click", () => {
        hidePostClearChoices(bannerEl);
        if (onSelectChoice) onSelectChoice(item);
      });
      grid.appendChild(card);
    });
    wrap.appendChild(grid);
  } else if (dailyQuest && dailyQuest.next_slot) {
    const fallbackGrid = el("div", "pc-grid");
    const b = el("button", "pc-card theme-next");
    b.type = "button";
    b.dataset.testid = "quest-banner-next";
    b.append(
      el("span", "pc-card-title", `下一关：${String(dailyQuest.next_slot.title || "继续探险")}`),
      el("span", "pc-card-cta", "继续探险 →"),
    );
    b.addEventListener("click", () => {
      hidePostClearChoices(bannerEl);
      if (onSelectChoice) {
        onSelectChoice({
          lesson_id: dailyQuest.next_slot.lesson_id,
          pack_id: dailyQuest.next_slot.pack_id,
          title: dailyQuest.next_slot.title,
          domain: dailyQuest.next_slot.domain || "math",
          kind_type: "template",
          quest_slot: dailyQuest.next_slot.slot_index,
          is_wrong_review: !!dailyQuest.next_slot.is_wrong_review,
        });
      }
    });
    fallbackGrid.appendChild(b);
    wrap.appendChild(fallbackGrid);
  }

  bannerEl.replaceChildren(wrap);
  bannerEl.hidden = false;
  positionAboveRail(bannerEl);
  unbindResize();
  _resizeBound = () => positionAboveRail(bannerEl);
  window.addEventListener("resize", _resizeBound);
  if (typeof onSpeak === "function" && summarySpeech) {
    onSpeak(summarySpeech, { userInitiated: false, essentialPrompt: true, keepSubtitle: true });
  }
}

export function renderQuestNextBanner(bannerEl, questUpdate, { onContinueNext, onGoHome, onOpenChest, nextChoices } = {}) {
  return renderPostClearChoices(
    bannerEl,
    { nextChoices: nextChoices || null, dailyQuest: questUpdate || null },
    {
      onSelectChoice: (item) => {
        if (onContinueNext) {
          onContinueNext({
            slot_index: typeof item.quest_slot === "number" ? item.quest_slot : undefined,
            lesson_id: item.lesson_id,
            pack_id: item.pack_id,
            title: item.title,
            domain: item.domain,
            is_wrong_review: !!item.is_wrong_review,
          });
        }
      },
      onGoHome,
      onOpenChest,
    },
  );
}

export function openChestModal(reward, { onClose } = {}) {
  ensureOverlayStyle();
  if (!reward) return null;
  let layer = document.getElementById("chest-layer");
  if (!layer) {
    layer = el("div", "layer");
    layer.id = "chest-layer";
    layer.dataset.testid = "chest-layer";
    layer.innerHTML = `<div class="scrim" data-close="chest-layer"></div>
      <section class="sheet modal chest-sheet" role="dialog" aria-modal="true" aria-label="每日小岛宝箱">
        <header class="sheet-head"><div><h2>每日小岛宝箱开启！</h2><p class="sheet-sub">今天 3 关小探险圆满通关啦</p></div>
        <button type="button" class="round-close" data-close="chest-layer" aria-label="关闭宝箱" data-testid="close-chest">×</button></header>
        <div class="chest-body">
          <div class="chest-hero" id="chest-reward-stamp" data-testid="chest-reward-stamp">
            <svg viewBox="0 0 64 58" aria-hidden="true"><rect x="8" y="22" width="48" height="28" rx="8" fill="#e89a3c" stroke="#8c4e12" stroke-width="3"/><path d="M10 23c0-9 10-15 22-15s22 6 22 15z" fill="#f7b955" stroke="#8c4e12" stroke-width="3"/><path d="M32 6l3 7 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z" fill="#fff3a8" stroke="#d98719" stroke-width="2" stroke-linejoin="round"/></svg>
          </div>
          <h3 class="chest-reward-title" id="chest-reward-title" data-testid="chest-reward-title"></h3>
          <p class="chest-reward-desc" id="chest-reward-desc" data-testid="chest-reward-desc"></p>
          <button type="button" class="primary-btn chest-ok-btn" id="btn-chest-ok" data-testid="chest-ok-btn">收进我的小岛！</button>
        </div>
      </section>`;
    document.body.appendChild(layer);
    layer.querySelectorAll('[data-close="chest-layer"]').forEach((btn) => {
      btn.addEventListener("click", () => { layer.hidden = true; if (onClose) onClose(); });
    });
  }
  const titleEl = layer.querySelector("#chest-reward-title");
  const descEl = layer.querySelector("#chest-reward-desc");
  const stampEl = layer.querySelector("#chest-reward-stamp");
  if (titleEl) titleEl.textContent = reward.title || "小岛探险印章";
  if (descEl) descEl.textContent = reward.desc || "今天的 3 关探险圆满完成，波波为你骄傲！";
  if (stampEl) stampEl.dataset.stampId = String(reward.stamp_id || "compass_gold");
  layer.hidden = false;
  const okBtn = layer.querySelector("#btn-chest-ok");
  if (okBtn) okBtn.onclick = () => { layer.hidden = true; if (onClose) onClose(); };
  return layer;
}

export async function rerollDailyQuestSlotAction(slotIndex, { state, refreshCompanionQuestView, recordUserAction, toast }) {
  if (!state.profile) return null;
  try {
    state.sfx.play("tap");
    const q = await state.api.post(`/api/profiles/${state.profile.id}/daily-quest/reroll`, { slot_index: slotIndex });
    if (q && Array.isArray(q.slots)) { state.dailyQuest = q; refreshCompanionQuestView(); recordUserAction("daily_quest_reroll", { target: `槽位${Number(slotIndex) + 1}` }); toast("已经换好新关卡啦，点一下马上玩！", 1500); return q; }
  } catch (e) { toast((e && e.message) || "暂时换不了这一关，先玩这一关试试吧", 1800); }
  return null;
}

export async function openDailyQuestChestAction({ state, closeLayer, refreshCompanionQuestView, recordUserAction, toast }) {
  if (!state.profile) return null;
  try {
    const res = await state.api.post(`/api/profiles/${state.profile.id}/daily-quest/chest`);
    recordUserAction("daily_quest_chest", { target: "每日宝箱" });
    if (res && res.quest) { state.dailyQuest = res.quest; refreshCompanionQuestView(); }
    if (res && res.reward) {
      if (state.rewards) state.rewards.launchConfetti(110);
      if (state.sfx) { state.sfx.play("unlock"); setTimeout(() => state.sfx.play("star"), 220); }
      openChestModal(res.reward, { onClose: () => { closeLayer("chest-layer"); refreshCompanionQuestView(); } });
      state.openLayer = "chest-layer";
      document.body.dataset.openLayer = "chest-layer";
    }
    return res;
  } catch (e) { toast((e && e.message) || "先走完今天的 3 关小探险再来开宝箱哦", 2000); }
  return null;
}
