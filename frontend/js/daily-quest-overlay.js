/** 通关连关浮条与每日小岛宝箱庆祝弹层（按需懒加载，首屏 0 字节开销，目标 #925）。 */
const el = (t, c, x) => { const n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; };

function ensureOverlayStyle() {
  if (document.getElementById("dq-overlay-style")) return;
  const st = document.createElement("style");
  st.id = "dq-overlay-style";
  st.textContent = `.quest-next-banner{position:fixed;left:50%;bottom:calc(94px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);z-index:42;width:min(calc(100vw - 24px),560px);padding:10px 14px;border-radius:20px;background:rgba(255,253,245,.97);border:2.5px solid #f0b95b;box-shadow:0 8px 24px rgba(80,52,16,.22);font-family:system-ui,-apple-system,sans-serif}.dq-next-inner{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px 10px}.dq-next-info{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1 1 200px}.dq-next-title{font-size:14px;color:#5e3410}.dq-next-sub{font-size:12px;color:#8a5a2b}.dq-next-actions{display:flex;align-items:center;flex-wrap:wrap;gap:6px}.dq-next-primary{border:0;border-radius:999px;padding:7px 14px;min-height:38px;background:linear-gradient(180deg,#ffae34,#ef7e18);color:#fff;font-family:inherit;font-size:13px;font-weight:800;cursor:pointer;box-shadow:0 3px 0 #bc5d0a}.dq-next-secondary{border:1.5px solid #e7c282;border-radius:999px;padding:6px 12px;min-height:38px;background:#fff7e2;color:#7c4c1c;font-family:inherit;font-size:13px;font-weight:800;cursor:pointer}.chest-sheet{max-width:420px;text-align:center}.chest-body{padding:18px 20px 22px;display:flex;flex-direction:column;align-items:center;gap:10px}.chest-hero{width:92px;height:82px;display:flex;align-items:center;justify-content:center;border-radius:24px;background:radial-gradient(circle,#fff8d1,#ffd978);border:3px solid #eb9f26}.chest-hero svg{width:64px;height:56px}.chest-reward-title{margin:0;font-size:20px;font-weight:900;color:#6b3b0e}.chest-reward-desc{margin:0;font-size:14px;line-height:1.5;color:#7c5228}.chest-ok-btn{margin-top:4px;min-width:150px;min-height:44px}`;
  document.head.appendChild(st);
}

export function renderQuestNextBanner(bannerEl, questUpdate, { onContinueNext, onGoHome, onOpenChest } = {}) {
  ensureOverlayStyle();
  if (!bannerEl) return;
  if (!questUpdate || !questUpdate.slot_completed) {
    bannerEl.hidden = true;
    bannerEl.replaceChildren();
    return;
  }
  const wrap = el("div", "dq-next-inner");
  const info = el("div", "dq-next-info");
  const doneCount = Number(questUpdate.completed_count || 0);
  const totalSlots = Number(questUpdate.total_slots || 3);
  const wrMsg = questUpdate.wrong_review && questUpdate.wrong_review.message ? questUpdate.wrong_review.message : "";
  info.append(
    el("strong", "dq-next-title", questUpdate.all_completed ? `今日探险 ${doneCount}/${totalSlots} 关全部通关！` : `今日探险已点亮 ${doneCount}/${totalSlots} 关！`),
    el("span", "dq-next-sub", wrMsg || (questUpdate.next_slot ? `下一关：${questUpdate.next_slot.title}` : "回小岛打开今日宝箱吧！"))
  );
  const actions = el("div", "dq-next-actions");
  if (questUpdate.all_completed && !questUpdate.chest_opened) {
    const b = el("button", "dq-next-primary", "去开今日宝箱！");
    b.type = "button"; b.dataset.testid = "quest-banner-chest";
    b.addEventListener("click", () => { bannerEl.hidden = true; if (onGoHome) onGoHome(); if (onOpenChest) onOpenChest(); });
    actions.appendChild(b);
  } else if (questUpdate.next_slot) {
    const b = el("button", "dq-next-primary", `下一关：${String(questUpdate.next_slot.title || "继续探险").slice(0, 12)} →`);
    b.type = "button"; b.dataset.testid = "quest-banner-next";
    b.addEventListener("click", () => { bannerEl.hidden = true; if (onContinueNext) onContinueNext(questUpdate.next_slot); });
    actions.appendChild(b);
  }
  const hb = el("button", "dq-next-secondary", "回探险小径");
  hb.type = "button"; hb.dataset.testid = "quest-banner-home";
  hb.addEventListener("click", () => { bannerEl.hidden = true; if (onGoHome) onGoHome(); });
  actions.appendChild(hb);
  wrap.append(info, actions);
  bannerEl.replaceChildren(wrap);
  bannerEl.hidden = false;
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
