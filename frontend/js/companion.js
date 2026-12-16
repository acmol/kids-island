let uidCounter = 0;

export function boboMarkup() {
  const uid = `b${++uidCounter}`;
  return `
<svg class="bobo" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 260" role="img" aria-label="小伙伴波波">
  <defs>
    <linearGradient id="boboBody-${uid}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#8fe3cd"/>
      <stop offset="0.6" stop-color="#6fd0ba"/>
      <stop offset="1" stop-color="#52b8a2"/>
    </linearGradient>
    <linearGradient id="boboBelly-${uid}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fff8dc"/>
      <stop offset="1" stop-color="#ffe9b5"/>
    </linearGradient>
    <linearGradient id="boboHat-${uid}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#b79cff"/>
      <stop offset="1" stop-color="#7f5fe0"/>
    </linearGradient>
  </defs>
  <ellipse class="bobo-shadow" cx="120" cy="247" rx="72" ry="11"/>
  <g class="bobo-art">
    <g class="bobo-body-group">
      <!-- 小脚 -->
      <ellipse cx="86" cy="226" rx="24" ry="14" fill="#4fb39d"/>
      <ellipse cx="154" cy="226" rx="24" ry="14" fill="#4fb39d"/>
      <ellipse cx="82" cy="222" rx="10" ry="5" fill="#8fe3cd" opacity=".7"/>
      <ellipse cx="150" cy="222" rx="10" ry="5" fill="#8fe3cd" opacity=".7"/>
      <!-- 小手 -->
      <path d="M56 176 C 26 176 24 200 46 206 C 60 210 66 194 64 184 Z" fill="#63c6b0" stroke="#4aa995" stroke-width="3"/>
      <path d="M184 176 C 214 176 216 200 194 206 C 180 210 174 194 176 184 Z" fill="#63c6b0" stroke="#4aa995" stroke-width="3"/>
      <!-- 身体 -->
      <path d="M120 56 C 184 56 208 120 204 168 C 200 210 168 232 120 232 C 72 232 40 210 36 168 C 32 120 56 56 120 56 Z"
            fill="url(#boboBody-${uid})" stroke="#45a68f" stroke-width="3.5"/>
      <!-- 肚皮 -->
      <path d="M120 158 C 154 158 174 178 172 198 C 170 220 148 228 120 228 C 92 228 70 220 68 198 C 66 178 86 158 120 158 Z"
            fill="url(#boboBelly-${uid})" opacity=".96"/>
      <path d="M104 202 q 8 -10 16 0 q 8 10 16 0" fill="none" stroke="#f2c97d" stroke-width="4" stroke-linecap="round" opacity=".7"/>
      <!-- 头顶小芽 -->
      <path d="M120 58 C 120 44 122 36 126 28" fill="none" stroke="#45a68f" stroke-width="4" stroke-linecap="round"/>
      <path d="M124 34 C 112 22 98 22 94 30 C 104 38 116 38 124 34 Z" fill="#8fdc7e" stroke="#5bb65c" stroke-width="2.4"/>
      <path d="M126 34 C 138 22 152 22 156 30 C 146 38 134 38 126 34 Z" fill="#8fdc7e" stroke="#5bb65c" stroke-width="2.4"/>
      <!-- 腮红 -->
      <ellipse cx="76" cy="148" rx="14" ry="9" fill="#ffb3a7" opacity=".78"/>
      <ellipse cx="164" cy="148" rx="14" ry="9" fill="#ffb3a7" opacity=".78"/>
      <!-- 眼睛 -->
      <g class="bobo-eyes">
        <ellipse cx="91" cy="112" rx="11" ry="13" fill="#3b2f2a"/>
        <ellipse cx="149" cy="112" rx="11" ry="13" fill="#3b2f2a"/>
        <circle cx="87" cy="107" r="4.2" fill="#ffffff"/>
        <circle cx="145" cy="107" r="4.2" fill="#ffffff"/>
        <circle cx="95" cy="118" r="2" fill="#ffffff" opacity=".7"/>
        <circle cx="153" cy="118" r="2" fill="#ffffff" opacity=".7"/>
      </g>
      <!-- 闭眼（困倦） -->
      <g class="eye-sleepy">
        <path d="M80 112 Q 91 122 102 112" fill="none" stroke="#3b2f2a" stroke-width="5.5" stroke-linecap="round"/>
        <path d="M138 112 Q 149 122 160 112" fill="none" stroke="#3b2f2a" stroke-width="5.5" stroke-linecap="round"/>
      </g>
      <!-- 嘴巴 -->
      <path class="mouth-smile" d="M103 143 Q 120 161 137 143" fill="none" stroke="#3b2f2a" stroke-width="5.5" stroke-linecap="round"/>
      <g class="mouth-open">
        <ellipse cx="120" cy="150" rx="13" ry="16" fill="#6d4034"/>
        <ellipse cx="120" cy="157" rx="8" ry="7" fill="#ff9b9b"/>
      </g>
      <g class="mouth-yawn">
        <ellipse cx="120" cy="151" rx="16" ry="21" fill="#6d4034"/>
        <ellipse cx="120" cy="160" rx="10" ry="8" fill="#ff9b9b"/>
      </g>
    </g>

    <!-- 思考气泡 -->
    <g class="bobo-thought">
      <circle cx="176" cy="66" r="8" fill="#fffdf5" stroke="#d8b77f" stroke-width="2.5"/>
      <circle cx="190" cy="48" r="12" fill="#fffdf5" stroke="#d8b77f" stroke-width="2.5"/>
      <path d="M190 39 q 4 6 0 9 M186 44 q 4 1 8 0" fill="none" stroke="#b98a55" stroke-width="3" stroke-linecap="round"/>
    </g>

    <!-- 困倦 zzz -->
    <g class="bobo-zzz" fill="#fff6cf" stroke="#8a7ad6" stroke-width="1.6">
      <text x="166" y="74" font-size="24" font-family="KidsRound, sans-serif">Z</text>
      <text x="188" y="52" font-size="18" font-family="KidsRound, sans-serif">z</text>
      <text x="204" y="34" font-size="14" font-family="KidsRound, sans-serif">z</text>
    </g>

    <!-- 开心爱心与闪光 -->
    <g class="bobo-heart">
      <path d="M174 54 C 166 42 150 50 154 64 C 158 76 174 84 174 84 C 174 84 190 76 194 64 C 198 50 182 42 174 54 Z"
            fill="#ff8fa3" stroke="#e86d86" stroke-width="2.5"/>
    </g>
    <g class="bobo-spark">
      <path d="M38 84 l4 10 10 4 -10 4 -4 10 -4 -10 -10 -4 10 -4z" fill="#ffe58a" stroke="#e8b23c" stroke-width="1.5"/>
      <path d="M202 116 l3 8 8 3 -8 3 -3 8 -3 -8 -8 -3 8 -3z" fill="#ffe58a" stroke="#e8b23c" stroke-width="1.5"/>
    </g>

    <!-- 恐龙帽 -->
    <g data-outfit="dino_hat">
      <path d="M62 96 C 60 48 96 26 120 26 C 144 26 180 48 178 96 C 150 78 90 78 62 96 Z"
            fill="#6fcf7c" stroke="#3f9e54" stroke-width="3.5" stroke-linejoin="round"/>
      <path d="M92 40 l8 -22 13 17 M112 32 l10 -24 12 20 M138 36 l11 -17 8 21"
            fill="#8fe09a" stroke="#3f9e54" stroke-width="3" stroke-linejoin="round"/>
      <circle cx="94" cy="66" r="9" fill="#fff"/>
      <circle cx="146" cy="66" r="9" fill="#fff"/>
      <circle cx="96" cy="67" r="4.6" fill="#2f5a3d"/>
      <circle cx="144" cy="67" r="4.6" fill="#2f5a3d"/>
      <ellipse cx="120" cy="82" rx="18" ry="10" fill="#9be5a4" stroke="#3f9e54" stroke-width="2.5"/>
      <circle cx="113" cy="82" r="2.4" fill="#3f9e54"/>
      <circle cx="127" cy="82" r="2.4" fill="#3f9e54"/>
    </g>

    <!-- 太空盔 -->
    <g data-outfit="space_helmet">
      <circle cx="120" cy="104" r="70" fill="rgba(205,240,255,.26)" stroke="#8fd6ff" stroke-width="6"/>
      <path d="M74 92 C 80 68 96 54 116 50" fill="none" stroke="#ffffff" stroke-width="7" stroke-linecap="round" opacity=".8"/>
      <path d="M166 126 C 160 142 146 154 130 160" fill="none" stroke="#ffffff" stroke-width="4" stroke-linecap="round" opacity=".55"/>
      <ellipse cx="120" cy="172" rx="76" ry="18" fill="#ff9f55" stroke="#d97734" stroke-width="3.5"/>
      <circle cx="120" cy="172" r="8" fill="#fff3c4" stroke="#d97734" stroke-width="2.4"/>
    </g>

    <!-- 魔法帽 -->
    <g data-outfit="magic_hat">
      <path d="M78 76 Q 96 42 118 4 Q 128 42 162 76 Z" fill="url(#boboHat-${uid})" stroke="#6547c0" stroke-width="3.5" stroke-linejoin="round"/>
      <path d="M118 4 Q 128 2 134 8" fill="none" stroke="#6547c0" stroke-width="4" stroke-linecap="round"/>
      <ellipse cx="120" cy="78" rx="64" ry="15" fill="#7f5fe0" stroke="#6547c0" stroke-width="3.5"/>
      <path d="M118 34 l4 8 9 1 -6.5 6 1.6 9 -8.1 -4.3 -8.1 4.3 1.6 -9 -6.5 -6 9 -1z" fill="#ffe58a" stroke="#e8b23c" stroke-width="1.5"/>
      <circle cx="102" cy="64" r="3.4" fill="#ffe58a"/>
      <circle cx="140" cy="60" r="2.8" fill="#ffd1e0"/>
    </g>

    <!-- 博士镜 -->
    <g data-outfit="doctor_glasses">
      <circle cx="91" cy="112" r="23" fill="rgba(255,255,255,.16)" stroke="#5b4636" stroke-width="5"/>
      <circle cx="149" cy="112" r="23" fill="rgba(255,255,255,.16)" stroke="#5b4636" stroke-width="5"/>
      <path d="M114 112 Q 120 104 126 112" fill="none" stroke="#5b4636" stroke-width="5" stroke-linecap="round"/>
      <path d="M68 112 L 50 106 M172 112 L 190 106" fill="none" stroke="#5b4636" stroke-width="5" stroke-linecap="round"/>
      <path d="M80 102 C 86 97 94 95 100 96" fill="none" stroke="#ffffff" stroke-width="3.5" stroke-linecap="round" opacity=".8"/>
      <path d="M138 102 C 144 97 152 95 158 96" fill="none" stroke="#ffffff" stroke-width="3.5" stroke-linecap="round" opacity=".8"/>
    </g>

    <!-- 小皇冠 -->
    <g data-outfit="crown">
      <path d="M78 68 L 84 24 L 102 46 L 120 14 L 138 46 L 156 24 L 162 68 Z"
            fill="#ffd166" stroke="#d49a31" stroke-width="3.5" stroke-linejoin="round"/>
      <rect x="78" y="64" width="84" height="16" rx="7" fill="#ffbe45" stroke="#d49a31" stroke-width="3"/>
      <circle cx="120" cy="44" r="6" fill="#ff8fa3" stroke="#d9778d" stroke-width="2"/>
      <circle cx="97" cy="58" r="4.2" fill="#7fd8f5"/>
      <circle cx="143" cy="58" r="4.2" fill="#8fe3a6"/>
      <circle cx="120" cy="72" r="4" fill="#fff3c4"/>
    </g>
  </g>
</svg>`;
}

export function createBoboElement() {
  const tpl = document.createElement("template");
  tpl.innerHTML = boboMarkup().trim();
  return tpl.content.firstElementChild;
}

export class BoboView {
  constructor(container, { outfit = null, baseState = "idle" } = {}) {
    this.container = container;
    this.el = createBoboElement();
    this.container.replaceChildren(this.el);
    this.outfit = outfit || null;
    this.baseState = baseState || "idle";
    this.tempState = null;
    this.tempTimer = null;
    this.talking = false;
    this.state = this.baseState;
    this._render();
  }

  _render() {
    const state = this.tempState || (this.talking && this.baseState !== "sleepy" ? "talk" : this.baseState);
    this.state = state;
    let cls = "bobo";
    if (this.outfit) cls += ` outfit-${this.outfit}`;
    if (state) cls += ` state-${state}`;
    this.el.setAttribute("class", cls);
    this.el.dataset.state = state;
    this.el.dataset.outfit = this.outfit || "none";
  }

  setOutfit(id) {
    this.outfit = id || null;
    this._render();
  }

  setState(state) {
    this.baseState = state || "idle";
    this.tempState = null;
    if (this.tempTimer) clearTimeout(this.tempTimer);
    this.tempTimer = null;
    this._render();
  }

  react(state, ms = 900) {
    this.tempState = state;
    if (this.tempTimer) clearTimeout(this.tempTimer);
    this._render();
    if (ms > 0) {
      this.tempTimer = setTimeout(() => {
        this.tempState = null;
        this.tempTimer = null;
        this._render();
      }, ms);
    }
  }

  setTalking(on) {
    this.talking = !!on;
    this._render();
  }

  stopAll() {
    if (this.tempTimer) clearTimeout(this.tempTimer);
    this.tempTimer = null;
    this.tempState = null;
    this.talking = false;
    this._render();
  }

  getState() {
    return { state: this.state, baseState: this.baseState, outfit: this.outfit, talking: this.talking };
  }
}
