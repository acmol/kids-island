/** 首页「今日 3 关小探险」轻量渲染器（目标 #925，单模块内联极简样式，零额外 HTTP 往返）。 */
const el = (t, c, x) => { const n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; };

const DQ_CSS = `.dq-panel{width:min(100%,760px);padding:8px 12px;gap:6px}.dq-head{flex-wrap:wrap;gap:6px 8px}.dq-head-left{display:flex;align-items:center;flex-wrap:wrap;gap:6px;min-width:0}.dq-progress-pill,.dq-wrong-pill{display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:800;white-space:nowrap}.dq-progress-pill{background:#fff1cc;border:1.5px solid #ebbd63;color:#8a5116}.dq-progress-pill.done{background:#dff8e5;border-color:#6bc484;color:#1f6d37}.dq-wrong-pill{background:#ffe8dc;border:1.5px solid #f29d72;color:#a84214}.dq-more-btn{min-height:48px;min-width:92px;padding:6px 14px;font-size:13px}.dq-track{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.dq-slot{display:flex;flex-direction:column;gap:4px;min-width:0}.quick-play-card.dq-card{width:100%;flex:1 1 auto;display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-start;min-height:92px;padding:8px 10px;gap:4px;border-radius:16px;border:2px solid #f1ce8b;background:linear-gradient(180deg,#fffef9,#fff2cf);box-shadow:0 4px 0 #dfba78}.dq-slot.role-review .dq-card{border-color:#f3a476;background:linear-gradient(180deg,#fffaf6,#ffe8d6);box-shadow:0 4px 0 #df976d}.dq-slot.role-explore .dq-card{border-color:#8cc9e8;background:linear-gradient(180deg,#f9fdff,#e3f4ff);box-shadow:0 4px 0 #78b3d4}.dq-slot.role-bonus .dq-card{border-color:#93d69c;background:linear-gradient(180deg,#fafffa,#e4f9e8);box-shadow:0 4px 0 #78be84}.dq-slot.is-next .dq-card{outline:2.5px solid #ff9c3b;outline-offset:1px}.dq-slot.is-done .dq-card{border-color:#82ce95;background:linear-gradient(180deg,#f8fff9,#e5f9ea);box-shadow:0 3px 0 #73bc86}.dq-card-top{width:100%;display:flex;align-items:center;gap:5px;min-width:0}.dq-step-dot{width:22px;height:22px;flex:0 0 22px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;background:#ffae42;color:#fff;font-size:12px;font-weight:900}.dq-step-dot.done{background:#36b368}.dq-role-icon,.dq-role-icon svg{width:20px;height:20px;flex:0 0 20px;display:inline-flex;align-items:center;justify-content:center}.dq-badge{white-space:nowrap;flex:0 1 auto}.dq-badge.role-review{background:#ffd8c2;color:#a63d0e}.dq-badge.role-explore{background:#d2efff;color:#165e8a}.dq-badge.role-bonus{background:#d7f5dc;color:#1d6c35}.dq-card-name{font-size:clamp(13px,1.6vw,15px);line-height:1.25;width:100%}.dq-card-sub{font-size:11px;line-height:1.25;color:#7c5632;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.dq-cta{margin-top:auto;font-size:12px;font-weight:800;color:#c45f14}.dq-cta.done{color:#217a41}.dq-reroll-btn{width:100%;border:1.5px solid #e7c993;background:#fffcf2;color:#845424;border-radius:14px;padding:4px 10px;min-height:48px;min-width:48px;font-size:12px;font-weight:800;cursor:pointer;font-family:inherit}.dq-reroll-btn:disabled{opacity:.6}.dq-chest-bar{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 11px;border-radius:16px;background:linear-gradient(90deg,#fff8e2,#ffefc2);border:1.5px dashed #e6b85c;color:#7a4a18;font-size:12px;font-weight:800}.dq-chest-bar.ready{background:linear-gradient(90deg,#fff1b8,#ffd978);border-style:solid;border-color:#e69d20}.dq-chest-bar.opened{background:linear-gradient(90deg,#eafcf0,#d8f5e2);border-style:solid;border-color:#74c48b;color:#1f6b36}.dq-chest-icon,.dq-chest-icon svg{width:28px;height:24px;flex:0 0 28px;display:inline-flex;align-items:center;justify-content:center}.dq-chest-text{flex:1 1 auto;min-width:0;line-height:1.3}.dq-chest-btn{border:0;border-radius:999px;padding:8px 16px;min-height:48px;min-width:88px;background:linear-gradient(180deg,#ffae34,#f07d18);color:#fff;font-family:inherit;font-size:13px;font-weight:900;cursor:pointer;white-space:nowrap;box-shadow:0 3px 0 #bd5c0b}.dq-stamp-chip{padding:4px 10px;border-radius:999px;background:#fff;border:1.5px solid #6bc484;color:#1f6b36;font-size:11px;font-weight:800;white-space:nowrap}@media (max-width:640px){.companion-scene.has-quickplay{padding:36px 8px 8px;gap:4px;justify-content:flex-end}.companion-scene.has-quickplay .companion-bobo{max-height:20%;max-width:42%;min-height:66px}.dq-panel{padding:7px 9px;gap:5px;border-radius:18px}.dq-head{gap:4px 6px}.dq-title{font-size:14px}.dq-progress-pill,.dq-wrong-pill{font-size:11px;padding:2px 7px}.dq-more-btn{min-height:48px;min-width:82px;padding:4px 10px;font-size:12px}.dq-track{grid-template-columns:1fr;gap:5px}.dq-slot{flex-direction:row;align-items:stretch;gap:6px}.quick-play-card.dq-card{flex-direction:column;align-items:flex-start;justify-content:center;min-height:56px;padding:6px 10px;gap:3px;border-radius:14px}.dq-step-dot{width:20px;height:20px;flex:0 0 20px;font-size:11px}.dq-role-icon,.dq-role-icon svg{width:18px;height:18px}.dq-card-name{font-size:13.5px;-webkit-line-clamp:1}.dq-card-sub,.dq-cta{display:none}.dq-reroll-btn{width:auto;align-self:center;flex:0 0 auto;min-height:48px;min-width:52px;padding:4px 9px;border-radius:14px;font-size:11px}.dq-chest-bar{padding:5px 9px;font-size:11px;border-radius:13px}.dq-chest-btn{min-height:48px;min-width:78px;padding:4px 12px;font-size:12px}}`;

function ensureDqStyle() {
  if (document.getElementById("dq-inline-style")) return;
  const st = document.createElement("style");
  st.id = "dq-inline-style";
  st.textContent = DQ_CSS;
  document.head.appendChild(st);
}

const ICONS = {
  review: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="13" r="8.5" fill="#ff9f68" stroke="#c85a20" stroke-width="1.8"/><circle cx="9" cy="12" r="1.5" fill="#4a2511"/><circle cx="15" cy="12" r="1.5" fill="#4a2511"/><path d="M9 16.5c1.6 1.2 4.4 1.2 6 0M6 6l2.5 2.5M18 6l-2.5 2.5" fill="none" stroke="#c85a20" stroke-width="1.8" stroke-linecap="round"/></svg>',
  warmup: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="6" fill="#ffd257" stroke="#d98719" stroke-width="1.8"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5" stroke="#f09a24" stroke-width="1.8" stroke-linecap="round"/></svg>',
  explore: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="#d8f2ff" stroke="#2c84b5" stroke-width="1.8"/><polygon points="12,5.5 14.8,12 12,18.5 9.2,12" fill="#ff7f50"/></svg>',
  bonus: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5l2.5 5.2 5.7.8-4.1 4 1 5.6-5.1-2.7-5.1 2.7 1-5.6-4.1-4 5.7-.8z" fill="#ffe066" stroke="#c98418" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  chest: '<svg viewBox="0 0 32 28" aria-hidden="true"><rect x="3" y="11" width="26" height="14" rx="4" fill="#e89a3c" stroke="#8c4e12" stroke-width="2"/><path d="M4 11.5C4 7 9.5 4 16 4s12 3 12 7.5z" fill="#f7b955" stroke="#8c4e12" stroke-width="2"/><rect x="13" y="10" width="6" height="7" rx="2" fill="#ffe680" stroke="#8c4e12" stroke-width="1.5"/></svg>',
};

function toFallback(items = []) {
  const list = Array.isArray(items) ? items.slice(0, 3) : [];
  const roles = ["warmup", "explore", "bonus"];
  const badges = ["热身出发", "今日新发现", "惊喜彩蛋"];
  return {
    completed_count: 0, total_slots: list.length || 3, all_completed: false,
    chest_opened: false, chest_reward: null, pending_wrong_count: 0, next_slot_index: 0,
    slots: list.map((it, i) => ({
      slot_index: i, role: roles[i] || "explore", badge: badges[i] || "今日探险",
      subtitle: it.tag || "点一下马上开玩", pack_id: it.pack_id || "age-4-5",
      lesson_id: it.lesson_id || "", title: it.title || "开始冒险",
      domain: it.domain || "math", kind: it.kind || "template", completed: false, is_wrong_review: false,
    })),
  };
}

export function renderDailyQuestPanel(container, { quest, fallbackItems = [], loading = false, renderLoading, onPlaySlot, onRerollSlot, onOpenChest, onOpenLessons } = {}) {
  ensureDqStyle();
  const hasReal = !!(quest && Array.isArray(quest.slots) && quest.slots.length);
  const existing = container.querySelector('[data-testid="companion-quickplay"]');
  if (loading && !hasReal && typeof renderLoading === "function") return renderLoading(container, existing, onOpenLessons);
  const data = hasReal ? quest : toFallback(fallbackItems);
  if (!data.slots.length) return false;

  const panel = el("section", "companion-quickplay dq-panel");
  panel.dataset.testid = "companion-quickplay";
  panel.dataset.completed = String(data.completed_count || 0);
  panel.dataset.total = String(data.total_slots || data.slots.length);
  panel.dataset.pendingWrong = String(data.pending_wrong_count || 0);
  panel.setAttribute("aria-label", "今日 3 关小探险");

  const head = el("div", "quickplay-head dq-head");
  const headLeft = el("div", "dq-head-left");
  const title = el("span", "quickplay-title dq-title", "今日 3 关小探险");
  const prog = el("span", `dq-progress-pill${data.all_completed ? " done" : ""}`, `${data.completed_count || 0}/${data.total_slots || 3} 关 · 5分钟`);
  prog.dataset.testid = "dq-progress";
  headLeft.append(title, prog);
  if (Number(data.pending_wrong_count || 0) > 0) {
    const wp = el("span", "dq-wrong-pill", `${data.pending_wrong_count} 题待变身`);
    wp.dataset.testid = "dq-wrong-count";
    headLeft.appendChild(wp);
  }
  const moreBtn = el("button", "quickplay-more dq-more-btn", "全部课程 →");
  moreBtn.type = "button";
  moreBtn.dataset.testid = "quick-open-lessons";
  moreBtn.addEventListener("click", () => { if (onOpenLessons) onOpenLessons(); });
  head.append(headLeft, moreBtn);

  const grid = el("div", "quickplay-grid dq-track");
  grid.dataset.testid = "dq-track";
  for (const slot of data.slots.slice(0, 3)) {
    const idx = Number(slot.slot_index) || 0;
    const isDone = !!slot.completed;
    const isNext = !isDone && data.next_slot_index === idx;
    const role = slot.role || (idx === 0 ? "warmup" : (idx === 1 ? "explore" : "bonus"));

    const wrap = el("div", `dq-slot role-${role}${isDone ? " is-done" : ""}${isNext ? " is-next" : ""}`);
    wrap.dataset.testid = `dq-slot-${idx}`;
    wrap.dataset.slotIndex = String(idx);
    wrap.dataset.role = role;
    wrap.dataset.done = isDone ? "1" : "0";

    const card = el("button", "quick-play-card dq-card");
    card.type = "button";
    card.dataset.testid = "quick-play-card";
    card.dataset.slotIndex = String(idx);
    card.dataset.lessonId = String(slot.lesson_id || "");
    card.dataset.packId = String(slot.pack_id || "");
    card.dataset.role = role;
    card.dataset.wrongReview = slot.is_wrong_review ? "1" : "0";
    if (slot.domain) card.dataset.domain = String(slot.domain);
    if (slot.category) card.dataset.category = String(slot.category);
    if (slot.prioritized) card.dataset.prioritized = "1";

    const topRow = el("span", "dq-card-top");
    topRow.append(el("span", `dq-step-dot${isDone ? " done" : ""}`, isDone ? "✓" : String(idx + 1)));
    const ic = el("span", "dq-role-icon");
    ic.innerHTML = ICONS[role] || ICONS.explore;
    topRow.append(ic, el("span", `quick-play-tag dq-badge role-${role}`, slot.badge || "今日探险"));

    const name = el("span", "quick-play-name dq-card-name", slot.title || slot.lesson_id || "开始冒险");
    const sub = el("span", "dq-card-sub", isDone
      ? (slot.is_wrong_review ? "小怪兽已赶跑！" : "这一关已点亮！")
      : (slot.variant_summary || slot.subtitle || "点一下马上开玩"));
    const cta = el("span", `dq-cta${isDone ? " done" : ""}`, isDone ? "再玩一次" : (isNext ? "开始这一关 →" : "点我开玩"));

    card.append(topRow, name, sub, cta);
    card.addEventListener("click", () => { if (onPlaySlot) onPlaySlot(slot); });
    wrap.appendChild(card);

    if (!isDone && quest && onRerollSlot) {
      const rr = el("button", "dq-reroll-btn", "换一换");
      rr.type = "button";
      rr.dataset.testid = `quest-reroll-${idx}`;
      rr.setAttribute("aria-label", `更换第 ${idx + 1} 关`);
      rr.addEventListener("click", async () => {
        if (rr.disabled) return;
        rr.disabled = true; rr.textContent = "换关中…";
        try { await onRerollSlot(idx); } finally { if (rr.isConnected) { rr.disabled = false; rr.textContent = "换一换"; } }
      });
      wrap.appendChild(rr);
    }
    grid.appendChild(wrap);
  }

  const bar = el("div", `dq-chest-bar${data.all_completed ? " ready" : ""}${data.chest_opened ? " opened" : ""}`);
  bar.dataset.testid = "dq-chest-bar";
  const ci = el("span", "dq-chest-icon"); ci.innerHTML = ICONS.chest;
  const remain = Math.max(0, (data.total_slots || 3) - (data.completed_count || 0));
  const ct = el("span", "dq-chest-text",
    (data.chest_opened && data.chest_reward) ? `今日宝箱已开启：「${data.chest_reward.title}」` :
    (data.all_completed ? "3 关全部完成啦！快来开宝箱！" : `再走完 ${remain} 关就能打开今日小岛宝箱～`));
  bar.append(ci, ct);

  if (data.all_completed && !data.chest_opened && onOpenChest) {
    const ob = el("button", "dq-chest-btn", "开宝箱！");
    ob.type = "button"; ob.dataset.testid = "quest-open-chest";
    ob.addEventListener("click", async () => {
      if (ob.disabled) return;
      ob.disabled = true; ob.textContent = "开启中…";
      try { await onOpenChest(); } finally { if (ob.isConnected) ob.disabled = false; }
    });
    bar.appendChild(ob);
  } else if (data.chest_opened && data.chest_reward) {
    const sc = el("span", "dq-stamp-chip", `已获印章 · ${data.chest_reward.title}`);
    sc.dataset.testid = "dq-chest-stamp";
    bar.appendChild(sc);
  }

  panel.append(head, grid, bar);
  if (existing && existing.parentNode === container) existing.replaceWith(panel);
  else container.appendChild(panel);
  return true;
}
