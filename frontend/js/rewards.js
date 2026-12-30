
const _REWARD_CSS = "/* ---------- 奖励与提示 ---------- */\n.reward-pop {\n  position: fixed;\n  left: 50%;\n  top: 40%;\n  z-index: 75;\n  transform: translate(-50%, -50%) scale(.7);\n  opacity: 0;\n  pointer-events: none;\n  transition: opacity .18s ease, transform .28s cubic-bezier(.2, .9, .3, 1.3);\n}\n.reward-pop.show { opacity: 1; transform: translate(-50%, -50%) scale(1); }\n.reward-pop-inner {\n  display: flex;\n  flex-direction: column;\n  align-items: center;\n  gap: 4px;\n  padding: 18px 38px 20px;\n  border-radius: 34px;\n  border: 4px solid #fffdf5;\n  background: linear-gradient(180deg, #fffdf5, #ffedbf);\n  box-shadow: 0 10px 0 #e0b463, 0 22px 44px rgba(90, 60, 20, .28);\n  animation: rewardBounce .5s ease;\n}\n@keyframes rewardBounce { 0% { transform: scale(.9); } 50% { transform: scale(1.04); } 100% { transform: scale(1); } }\n.reward-stars { display: flex; gap: 6px; height: 46px; align-items: center; }\n.reward-stars svg { width: 44px; height: 44px; color: #ffb02e; filter: drop-shadow(0 3px 0 rgba(190, 120, 20, .35)); animation: starPop .45s cubic-bezier(.2, .9, .3, 1.4) both; }\n.reward-stars svg:nth-child(2) { animation-delay: .1s; }\n.reward-stars svg:nth-child(3) { animation-delay: .2s; }\n.reward-stars svg:nth-child(4) { animation-delay: .3s; }\n@keyframes starPop { from { transform: scale(0) rotate(-40deg); } to { transform: scale(1) rotate(0); } }\n.reward-title { font-size: clamp(28px, 3.8vw, 38px); color: #d9711f; letter-spacing: 1px; }\n.reward-sub { font-size: 19px; color: #7a5a3a; }\n.confetti-canvas { position: fixed; inset: 0; width: 100%; height: 100%; z-index: 72; pointer-events: none; }\n.flying-star { position: fixed; width: 40px; height: 40px; z-index: 78; pointer-events: none; color: #ffc23d; filter: drop-shadow(0 3px 0 rgba(190, 120, 20, .4)); will-change: transform, opacity; }\n.flying-star svg { width: 100%; height: 100%; display: block; }\n";
if (typeof document !== "undefined" && !document.getElementById("kids-reward-css")) {
  const st = document.createElement("style");
  st.id = "kids-reward-css";
  st.textContent = _REWARD_CSS;
  const ref = document.head.querySelector('link[rel="stylesheet"]');
  document.head.insertBefore(st, ref || null);
}
import { starSvg } from "./icons.js";

const CONFETTI_COLORS = ["#ff8fa3", "#ffd166", "#8ce99a", "#7fd8f5", "#c4a1ff", "#ffb347", "#ff6f91", "#ffe66d"];

export class Rewards {
  constructor({ jarBtn, countEl, canvas, popEl, popStars, popTitle, popSub, sfx }) {
    this.jarBtn = jarBtn;
    this.countEl = countEl;
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.popEl = popEl;
    this.popStars = popStars;
    this.popTitle = popTitle;
    this.popSub = popSub;
    this.sfx = sfx;
    this.stars = 0;
    this.flyCount = 0;
    this.celebrateCount = 0;
    this.confettiRuns = 0;
    this.popTimer = null;
    this.particles = [];
    this.rafId = null;
    this._resize();
  }

  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = window.innerWidth;
    const h = window.innerHeight;
    if (this.canvas.width !== Math.round(w * dpr) || this.canvas.height !== Math.round(h * dpr)) {
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
    }
    this.canvas.style.width = `${w}px`;
    this.canvas.style.height = `${h}px`;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.viewW = w;
    this.viewH = h;
  }

  setStars(n) {
    const num = Math.max(0, Number(n) || 0);
    this.stars = num;
    this.countEl.textContent = String(num);
    this.countEl.dataset.value = String(num);
    this.jarBtn.dataset.stars = String(num);
  }

  flyStars(fromRect, count = 1) {
    const jarRect = this.jarBtn.getBoundingClientRect();
    const targetX = jarRect.left + jarRect.width / 2;
    const targetY = jarRect.top + jarRect.height / 2;
    const startX = fromRect.left + fromRect.width / 2;
    const startY = fromRect.top + fromRect.height / 2;
    const n = Math.max(1, Math.min(6, count));
    for (let i = 0; i < n; i++) {
      const star = document.createElement("div");
      star.className = "flying-star";
      star.innerHTML = starSvg();
      const ox = (Math.random() - 0.5) * 120;
      const oy = (Math.random() - 0.5) * 70;
      star.style.left = `${startX - 20 + ox}px`;
      star.style.top = `${startY - 20 + oy}px`;
      document.body.appendChild(star);
      this.flyCount += 1;
      const dx = targetX - (startX + ox);
      const dy = targetY - (startY + oy);
      const dur = 720 + i * 110;
      const cleanup = () => {
        if (star.parentNode) star.parentNode.removeChild(star);
      };
      if (typeof star.animate === "function") {
        const anim = star.animate([
          { transform: "translate(0, 0) scale(.5) rotate(-20deg)", opacity: 0.9 },
          { transform: `translate(${dx * 0.42}px, ${dy * 0.42 - 90}px) scale(1.18) rotate(140deg)`, opacity: 1, offset: 0.55 },
          { transform: `translate(${dx}px, ${dy}px) scale(.42) rotate(320deg)`, opacity: 0.92 },
        ], { duration: dur, easing: "cubic-bezier(.25,.7,.3,1)", fill: "forwards" });
        anim.onfinish = () => {
          cleanup();
          this.jarBtn.classList.remove("pop");
          void this.jarBtn.offsetWidth;
          this.jarBtn.classList.add("pop");
        };
        anim.oncancel = cleanup;
      } else {
        setTimeout(cleanup, dur);
      }
    }
  }

  launchConfetti(count = 90) {
    this._resize();
    const now = performance.now();
    for (let i = 0; i < count; i++) {
      const angle = (Math.PI * 2 * i) / count + Math.random() * 0.4;
      const speed = 260 + Math.random() * 520;
      this.particles.push({
        x: this.viewW / 2 + (Math.random() - 0.5) * 120,
        y: this.viewH * 0.38 + (Math.random() - 0.5) * 80,
        vx: Math.cos(angle) * speed * (0.7 + Math.random() * 0.6),
        vy: Math.sin(angle) * speed - 260 - Math.random() * 180,
        size: 7 + Math.random() * 10,
        color: CONFETTI_COLORS[i % CONFETTI_COLORS.length],
        rot: Math.random() * Math.PI,
        vr: (Math.random() - 0.5) * 12,
        round: i % 4 === 0,
        life: 0,
        maxLife: 1700 + Math.random() * 900,
        born: now,
      });
    }
    this.confettiRuns += 1;
    if (!this.rafId) {
      this.lastFrame = now;
      this.rafId = requestAnimationFrame((t) => this._tick(t));
    }
  }

  _tick(t) {
    const dt = Math.min(40, t - (this.lastFrame || t));
    this.lastFrame = t;
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.viewW, this.viewH);
    const alive = [];
    for (const p of this.particles) {
      p.life += dt;
      if (p.life >= p.maxLife) continue;
      const s = dt / 16.67;
      p.vy += 0.42 * s;
      p.vx *= 0.992;
      p.x += p.vx * s;
      p.y += p.vy * s;
      p.rot += p.vr * s;
      const alpha = Math.max(0, 1 - p.life / p.maxLife);
      ctx.save();
      ctx.globalAlpha = alpha;
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      ctx.fillStyle = p.color;
      if (p.round) {
        ctx.beginPath();
        ctx.arc(0, 0, p.size * 0.45, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.fillRect(-p.size / 2, -p.size * 0.3, p.size, p.size * 0.62);
      }
      ctx.restore();
      alive.push(p);
    }
    this.particles = alive;
    if (alive.length) {
      this.rafId = requestAnimationFrame((tt) => this._tick(tt));
    } else {
      this.rafId = null;
      ctx.clearRect(0, 0, this.viewW, this.viewH);
    }
  }

  celebrate({ stars, starsAwarded, totalStars, newOutfits = [], stageRect }) {
    this.celebrateCount += 1;
    this.setStars(totalStars);
    const awarded = Number(starsAwarded) || 0;
    this.popTitle.textContent = "太棒啦！";
    let sub = awarded > 0 ? `+${awarded} 颗星星 · 一共 ${totalStars} 颗` : `又巩固了一遍 · 一共 ${totalStars} 颗`;
    if (newOutfits.length) sub += " · 解锁新配饰！";
    this.popSub.textContent = sub;
    const n = Math.max(1, Math.min(5, awarded > 0 ? awarded : (Number(stars) || 1)));
    this.popStars.innerHTML = "";
    for (let i = 0; i < n; i++) {
      const tpl = document.createElement("template");
      tpl.innerHTML = starSvg();
      this.popStars.appendChild(tpl.content.firstElementChild);
    }
    this.popEl.classList.add("show");
    this.popEl.setAttribute("aria-hidden", "false");
    document.body.dataset.rewardActive = "1";
    if (this.popTimer) clearTimeout(this.popTimer);
    this.popTimer = setTimeout(() => {
      this.popEl.classList.remove("show");
      this.popEl.setAttribute("aria-hidden", "true");
      document.body.dataset.rewardActive = "0";
    }, 2300);
    const rect = stageRect || { left: window.innerWidth / 2 - 100, top: window.innerHeight / 2 - 100, width: 200, height: 200 };
    this.flyStars(rect, Math.max(1, awarded || 1));
    this.launchConfetti(96);
    if (this.sfx) {
      this.sfx.play("correct");
      setTimeout(() => this.sfx.play("star"), 180);
    }
    if (newOutfits.length && this.sfx) setTimeout(() => this.sfx.play("unlock"), 420);
  }

  getState() {
    return {
      stars: this.stars,
      flyCount: this.flyCount,
      celebrateCount: this.celebrateCount,
      confettiRuns: this.confettiRuns,
      activeParticles: this.particles.length,
      popVisible: this.popEl.classList.contains("show"),
    };
  }
}
