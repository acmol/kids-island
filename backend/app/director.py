"""确定性 AI 导演与现场改题引擎（architecture §3、§4.2 + #621/#699）。

职责：
1. 4 类黄金节点主动触发：过关收尾、连续答错≥2次或停顿≥20秒卡壳、孩子主动开口/点伙伴、护眼到点。
2. 定期/切页静默同步（stage.sync / stage.changed）：绝不返回打断孩子的指令。
3. AI 快速导航：按意图秒切课程包内任意 template / image / video / companion 舞台。
4. 现场改题闭环：支持修改模板 JSON 参数（如降难/改目标数）或生成安全沙箱自包含微调 HTML 互动题（如“换成挖掘机/消防车”）。
"""
from __future__ import annotations

import html as html_lib
import json
import re
from typing import Any

from .courses import CourseStore, lesson_command, resolve_url

# 安全微调 HTML 危险模式拦截（防御越权读 Cookie / 家长锁 / 外联）
UNSAFE_HTML_RE = re.compile(
    r"(document\s*\.\s*cookie|window\s*\.\s*parent\s*\.\s*document|window\s*\.\s*top\s*\.\s*document|"
    r"localStorage|sessionStorage|parent_token|x-supai-token|XMLHttpRequest|"
    r"fetch\s*\(\s*['\"]https?:|navigator\s*\.\s*sendBeacon\s*\(\s*['\"]https?:)",
    re.IGNORECASE,
)

# 常见儿童兴趣主题的精美自包含矢量 SVG 定义（零外部 CDN）
THEME_CATALOG: dict[str, dict[str, Any]] = {
    "excavator": {
        "aliases": ("挖掘机", "挖土机", "挖机", "工程车", "excavator"),
        "name": "挖掘机",
        "unit": "辆",
        "bg": "linear-gradient(180deg,#fff7df 0%,#e7f6ff 100%)",
        "svg": (
            '<svg viewBox="0 0 110 90" aria-hidden="true">'
            '<rect x="14" y="62" width="58" height="18" rx="9" fill="#4f5666" stroke="#2d3340" stroke-width="3"/>'
            '<circle cx="26" cy="71" r="5" fill="#d9e0ea"/><circle cx="43" cy="71" r="5" fill="#d9e0ea"/><circle cx="60" cy="71" r="5" fill="#d9e0ea"/>'
            '<rect x="16" y="34" width="48" height="30" rx="8" fill="#ffb82e" stroke="#b57012" stroke-width="3"/>'
            '<rect x="24" y="40" width="20" height="14" rx="4" fill="#d7f3ff" stroke="#5c98b8" stroke-width="2"/>'
            '<path d="M62 46 L82 22 L94 34" fill="none" stroke="#ef9820" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            '<path d="M90 32 L102 44 C98 54 88 56 82 48 Z" fill="#636e82" stroke="#2d3340" stroke-width="2.5"/>'
            '</svg>'
        ),
    },
    "firetruck": {
        "aliases": ("消防车", "救火车", "firetruck"),
        "name": "消防车",
        "unit": "辆",
        "bg": "linear-gradient(180deg,#fff2ec 0%,#e8f7ff 100%)",
        "svg": (
            '<svg viewBox="0 0 110 90" aria-hidden="true">'
            '<rect x="12" y="32" width="84" height="36" rx="10" fill="#ff5a52" stroke="#b82c26" stroke-width="3"/>'
            '<rect x="64" y="38" width="24" height="16" rx="4" fill="#d9f4ff" stroke="#4d88a8" stroke-width="2"/>'
            '<rect x="20" y="22" width="44" height="8" rx="4" fill="#ffe6a3" stroke="#c78b28" stroke-width="2"/>'
            '<rect x="70" y="23" width="12" height="9" rx="4" fill="#52c4ff" stroke="#2977a8" stroke-width="2"/>'
            '<circle cx="32" cy="70" r="10" fill="#3a4150" stroke="#1f242e" stroke-width="3"/><circle cx="32" cy="70" r="4" fill="#fff"/>'
            '<circle cx="78" cy="70" r="10" fill="#3a4150" stroke="#1f242e" stroke-width="3"/><circle cx="78" cy="70" r="4" fill="#fff"/>'
            '</svg>'
        ),
    },
    "rocket": {
        "aliases": ("火箭", "太空船", "飞船", "宇宙", "rocket"),
        "name": "小火箭",
        "unit": "艘",
        "bg": "linear-gradient(180deg,#e9f0ff 0%,#fff6e8 100%)",
        "svg": (
            '<svg viewBox="0 0 110 90" aria-hidden="true">'
            '<path d="M55 10 C72 22 76 46 72 66 L38 66 C34 46 38 22 55 10 Z" fill="#ffffff" stroke="#5b6fa6" stroke-width="3"/>'
            '<path d="M55 10 C64 16 68 24 69 30 L41 30 C42 24 46 16 55 10 Z" fill="#ff6b6b"/>'
            '<circle cx="55" cy="44" r="9" fill="#82d9ff" stroke="#458cb8" stroke-width="2.5"/>'
            '<path d="M38 52 L24 66 L38 66 Z M72 52 L86 66 L72 66 Z" fill="#ff9f45" stroke="#c6691e" stroke-width="2.5"/>'
            '<path d="M47 68 Q55 86 63 68 Z" fill="#ffd15c"/>'
            '</svg>'
        ),
    },
    "dino": {
        "aliases": ("恐龙", "小恐龙", "霸王龙", "dino"),
        "name": "小恐龙",
        "unit": "只",
        "bg": "linear-gradient(180deg,#edfbe8 0%,#fff9e2 100%)",
        "svg": (
            '<svg viewBox="0 0 110 90" aria-hidden="true">'
            '<path d="M22 66 C22 44 38 30 56 30 C64 18 82 18 88 28 C94 38 86 48 74 48 L74 72 L60 72 L60 62 L44 62 L44 72 L30 72 Z" '
            'fill="#72cf82" stroke="#3c9150" stroke-width="3" stroke-linejoin="round"/>'
            '<circle cx="76" cy="30" r="4" fill="#2c3539"/>'
            '<path d="M38 34 l4 -9 6 7 M48 31 l5 -9 6 8" fill="#ffd15c" stroke="#c88d22" stroke-width="2"/>'
            '</svg>'
        ),
    },
    "cat": {
        "aliases": ("小猫", "猫咪", "猫猫", "cat"),
        "name": "小猫咪",
        "unit": "只",
        "bg": "linear-gradient(180deg,#fff3f7 0%,#fffbe6 100%)",
        "svg": (
            '<svg viewBox="0 0 110 90" aria-hidden="true">'
            '<path d="M28 36 L34 14 L50 28 L60 28 L76 14 L82 36 C86 58 76 76 55 76 C34 76 24 58 28 36 Z" '
            'fill="#ffbe76" stroke="#c47c32" stroke-width="3" stroke-linejoin="round"/>'
            '<circle cx="44" cy="48" r="4.5" fill="#3a2c24"/><circle cx="66" cy="48" r="4.5" fill="#3a2c24"/>'
            '<path d="M50 56 Q55 62 60 56" fill="none" stroke="#3a2c24" stroke-width="3" stroke-linecap="round"/>'
            '</svg>'
        ),
    },
    "apple": {
        "aliases": ("苹果", "草莓", "水果", "apple"),
        "name": "红苹果",
        "unit": "个",
        "bg": "linear-gradient(180deg,#fff5e8 0%,#f0fde9 100%)",
        "svg": (
            '<svg viewBox="0 0 110 90" aria-hidden="true">'
            '<path d="M55 28 C36 16 18 32 24 56 C29 76 44 82 55 76 C66 82 81 76 86 56 C92 32 74 16 55 28 Z" '
            'fill="#ff6b6b" stroke="#c23b3b" stroke-width="3"/>'
            '<path d="M55 26 C55 18 60 12 66 10" stroke="#7c4e24" stroke-width="4" fill="none" stroke-linecap="round"/>'
            '<path d="M59 16 C68 10 78 14 78 22 C69 24 62 21 59 16 Z" fill="#77d176" stroke="#429648" stroke-width="2.5"/>'
            '</svg>'
        ),
    },
}


def validate_sandbox_html(raw_html: str, max_html_bytes: int = 64 * 1024) -> None:
    """校验沙箱微调 HTML：大小上限 + 阻止显式越权/外联企图。"""
    if not isinstance(raw_html, str) or not raw_html.strip():
        raise ValueError("html 不能为空")
    if len(raw_html.encode("utf-8")) > max_html_bytes:
        raise ValueError(f"html 超过 {max_html_bytes} 字节上限")
    m = UNSAFE_HTML_RE.search(raw_html)
    if m:
        raise ValueError(f"html 包含不允许的越权或外联片段: {m.group(0)}")


def detect_theme(text: str) -> str | None:
    low = (text or "").lower()
    for key, info in THEME_CATALOG.items():
        if any(alias in low for alias in info["aliases"]):
            return key
    return None


def _extract_target_number(text: str, default: int = 5) -> int:
    cn_map = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    m = re.search(r"(\d{1,2})", text or "")
    if m:
        n = int(m.group(1))
        if 1 <= n <= 10:
            return n
    for ch, val in cn_map.items():
        if ch in (text or ""):
            return val
    return default


def render_remix_counting_html(
    *,
    theme_key: str,
    target: int = 5,
    title: str | None = None,
    difficulty: str = "normal",
    lesson_id: str | None = None,
) -> str:
    """生成自包含、零外联、符合 StageBridge 契约的安全沙箱微调互动 HTML 关卡。"""
    info = THEME_CATALOG.get(theme_key) or THEME_CATALOG["excavator"]
    target = max(2, min(10, int(target)))
    name = info["name"]
    unit = info["unit"]
    heading = title or f"波波现场改题：数一数有几{unit}{name}？"
    choices_set = {target}
    for delta in (-1, 1, 2, -2, 3):
        cand = target + delta
        if 1 <= cand <= 10:
            choices_set.add(cand)
        if len(choices_set) >= (3 if difficulty == "easy" else 4):
            break
    choices = sorted(choices_set)
    safe_heading = html_lib.escape(heading)
    safe_name = html_lib.escape(name)
    safe_unit = html_lib.escape(unit)
    safe_theme = html_lib.escape(theme_key)
    safe_lid = html_lib.escape(lesson_id or f"remix-{theme_key}-{target}")
    choices_json = json.dumps(choices)
    svg_markup = info["svg"]

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{safe_heading}</title>
<style>
*{{box-sizing:border-box;user-select:none;-webkit-user-select:none;touch-action:manipulation}}
html,body{{margin:0;width:100%;height:100%;overflow:hidden;font-family:"KidsRound","PingFang SC","Microsoft YaHei",sans-serif;background:{info["bg"]};color:#4a3423}}
.wrap{{height:100dvh;display:flex;flex-direction:column;align-items:center;justify-content:space-between;padding:14px 18px 18px;gap:10px}}
.badge{{display:inline-flex;align-items:center;gap:8px;padding:6px 18px;border-radius:999px;background:#fffdf6;border:3px solid #ffd36e;box-shadow:0 4px 0 #d9a74b;font-size:clamp(16px,2.8vh,24px);color:#7a4a24}}
.pill{{background:#ff9f45;color:#fff;border-radius:999px;padding:2px 10px;font-size:.78em}}
.arena{{flex:1 1 auto;width:100%;max-width:860px;display:flex;flex-wrap:wrap;align-items:center;justify-content:center;align-content:center;gap:clamp(10px,2vw,18px);padding:12px;border-radius:28px;background:rgba(255,255,255,.72);box-shadow:inset 0 -6px 0 rgba(190,140,70,.16),0 6px 0 #e2c593}}
.obj{{position:relative;width:clamp(84px,15vw,116px);height:clamp(74px,13vw,98px);border:0;padding:4px;border-radius:20px;background:transparent;cursor:pointer;transition:transform .18s ease,filter .18s ease}}
.obj svg{{width:100%;height:100%;display:block;filter:drop-shadow(0 4px 0 rgba(90,70,40,.22))}}
.obj.lit{{transform:translateY(-6px) scale(1.09);filter:drop-shadow(0 0 10px #ffe066)}}
.obj .num{{position:absolute;top:-4px;right:-2px;min-width:28px;height:28px;border-radius:50%;background:#ff8c3a;color:#fff;font-size:17px;font-weight:700;display:none;align-items:center;justify-content:center;box-shadow:0 3px 0 #c65d18}}
.obj.lit .num{{display:flex}}
.status{{font-size:clamp(16px,2.6vh,22px);color:#8a5a2b;background:#fff9e4;padding:4px 16px;border-radius:999px;box-shadow:0 3px 0 #e0be7d}}
.choices{{display:flex;gap:clamp(12px,2.4vw,22px);flex-wrap:wrap;justify-content:center}}
.choice{{min-width:84px;min-height:66px;border:0;border-radius:24px;padding:6px 20px;font-size:clamp(28px,5.2vh,44px);font-weight:700;color:#fff;background:linear-gradient(180deg,#ffbe5c,#ef7f3a);box-shadow:0 6px 0 #c45c1b;cursor:pointer;transition:transform .1s ease}}
.choice:nth-child(2){{background:linear-gradient(180deg,#7ad4f7,#4eaee0);box-shadow:0 6px 0 #2e7ca8}}
.choice:nth-child(3){{background:linear-gradient(180deg,#9be084,#5cc06c);box-shadow:0 6px 0 #378a47}}
.choice:nth-child(4){{background:linear-gradient(180deg,#c9a6ff,#946ee8);box-shadow:0 6px 0 #6642b8}}
.choice:active{{transform:translateY(4px)}}
.choice.ok{{background:linear-gradient(180deg,#9fe58a,#54c26b)!important;box-shadow:0 6px 0 #2f8742,0 0 0 6px rgba(255,255,255,.8)!important}}
.choice.hint-glow{{box-shadow:0 0 0 6px #ffe066,0 6px 0 #c45c1b}}
.choice.tried{{opacity:.45;filter:grayscale(.4)}}
</style>
</head>
<body data-remix-theme="{safe_theme}" data-remix-target="{target}" data-remix-lesson="{safe_lid}">
<div class="wrap" data-testid="remix-stage">
  <div class="badge" data-testid="remix-title"><span class="pill">AI 现场改题</span><span>{safe_heading}</span></div>
  <div class="arena" id="arena" data-testid="remix-arena"></div>
  <div class="status" id="status" data-testid="remix-status">点一点{safe_name}一起数一数，再选出正确的数字吧！</div>
  <div class="choices" id="choices" data-testid="remix-choices"></div>
</div>
<script>
(function(){{
  var TARGET = {target};
  var CHOICES = {choices_json};
  var SVG = {json.dumps(svg_markup)};
  var NAME = {json.dumps(name)};
  var UNIT = {json.dumps(unit)};
  var LESSON_ID = {json.dumps(safe_lid)};
  var arena = document.getElementById("arena");
  var choicesEl = document.getElementById("choices");
  var statusEl = document.getElementById("status");
  var litCount = 0, attempts = 0, wrongCount = 0, consecutiveWrong = 0, hintsUsed = 0, done = false;
  var t0 = Date.now();
  var items = [];

  for (var i = 0; i < TARGET; i++) {{
    (function(idx){{
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "obj";
      btn.setAttribute("data-testid", "remix-item-" + (idx + 1));
      btn.setAttribute("aria-label", NAME + " " + (idx + 1));
      btn.innerHTML = SVG + '<span class="num"></span>';
      btn.addEventListener("click", function(){{
        if (!btn.classList.contains("lit")) {{
          litCount += 1;
          btn.classList.add("lit");
          btn.querySelector(".num").textContent = String(litCount);
          statusEl.textContent = "已经数了 " + litCount + " " + UNIT + NAME + "啦！";
        }}
      }});
      items.push(btn);
      arena.appendChild(btn);
    }})(i);
  }}

  CHOICES.forEach(function(val){{
    var b = document.createElement("button");
    b.type = "button";
    b.className = "choice";
    b.textContent = String(val);
    b.setAttribute("data-testid", "choice-" + val);
    b.addEventListener("click", function(){{
      if (done) return;
      attempts += 1;
      if (val === TARGET) {{
        done = true;
        consecutiveWrong = 0;
        b.classList.add("ok");
        statusEl.textContent = "答对啦！一共有 " + TARGET + " " + UNIT + NAME + "！";
        var score = Math.max(60, 100 - wrongCount * 15 - hintsUsed * 5);
        window.StageBridge.emit("lesson.result", {{
          lesson_id: LESSON_ID,
          domain: "math",
          template: "ai_remix_html",
          score: score,
          attempts: attempts,
          wrong_count: wrongCount,
          hints_used: hintsUsed,
          duration_sec: Math.max(1, Math.round((Date.now() - t0) / 1000)),
          wrong_details: []
        }});
      }} else {{
        wrongCount += 1;
        consecutiveWrong += 1;
        b.classList.add("tried");
        statusEl.textContent = "差一点点哦，再点一点" + NAME + "数一数吧！";
        window.StageBridge.emit("stage.wrong", {{
          lesson_id: LESSON_ID,
          consecutive_wrong: consecutiveWrong,
          selected: val,
          expected: TARGET
        }});
      }}
    }});
    choicesEl.appendChild(b);
  }});

  function highlightSteps(steps) {{
    hintsUsed += 1;
    var count = Array.isArray(steps) && steps.length ? Math.min(steps.length, items.length) : items.length;
    litCount = 0;
    items.forEach(function(it){{ it.classList.remove("lit"); }});
    for (var k = 0; k < count; k++) {{
      (function(idx){{
        setTimeout(function(){{
          items[idx].classList.add("lit");
          items[idx].querySelector(".num").textContent = String(idx + 1);
          litCount = idx + 1;
          statusEl.textContent = "波波陪你数：" + litCount + " " + UNIT + NAME + "！";
        }}, idx * 160);
      }})(k);
    }}
  }}

  window.StageBridge.onAct = function(action, payload) {{
    if (action === "highlight_steps" || action === "show_hint") {{
      highlightSteps(payload && payload.steps);
      var rightBtn = choicesEl.querySelector('[data-testid="choice-' + TARGET + '"]');
      if (rightBtn && action === "show_hint") rightBtn.classList.add("hint-glow");
    }} else if (action === "celebrate") {{
      statusEl.textContent = "太棒啦！你和波波一起完成挑战！";
    }}
  }};
  window.__remixReady = Date.now();
  window.StageBridge.emit("stage.ready", {{ theme: "{safe_theme}", target: TARGET, lesson_id: LESSON_ID }});
}})();
</script>
</body>
</html>"""


def build_remix_commands(
    *,
    courses: CourseStore,
    max_html_bytes: int,
    theme: str | None = None,
    target: int | None = None,
    difficulty: str = "normal",
    template: str | None = None,
    args_patch: dict[str, Any] | None = None,
    custom_html: str | None = None,
    subtitle: str | None = None,
    current_lesson_id: str | None = None,
) -> list[dict[str, Any]]:
    """构造现场改题指令流（支持模板 JSON 参数微调、自定义安全沙箱 HTML 或主题计数微关卡）。"""
    if custom_html:
        validate_sandbox_html(custom_html, max_html_bytes=max_html_bytes)
        cmds: list[dict[str, Any]] = [{"op": "stage.show", "kind": "html", "html": custom_html}]
        if subtitle:
            cmds.append({"op": "subtitle.speak", "text": subtitle[:500], "mood": "happy"})
        return cmds

    if template:
        # 模板参数现场改写：优先以当前课或同模板首课为基准合并 args_patch
        base_args: dict[str, Any] = {}
        if current_lesson_id:
            found = courses.find_lesson(current_lesson_id)
            if found and found[1].template == template:
                base_args = dict(found[1].args)
        if not base_args:
            for lp in courses.packs():
                for les, _ in lp.lessons.values():
                    if les.kind == "template" and les.template == template:
                        base_args = dict(les.args)
                        break
                if base_args:
                    break
        merged = {**base_args, **(args_patch or {})}
        if target is not None:
            merged["target"] = max(1, min(20, int(target)))
            if isinstance(merged.get("rounds"), list) and merged["rounds"]:
                r0 = dict(merged["rounds"][0])
                r0["target"] = merged["target"]
                merged["rounds"] = [r0, *merged["rounds"][1:]]
        if theme:
            merged["theme"] = theme
        cmds = [{"op": "stage.show", "kind": "template", "template": template, "args": merged}]
        cmds.append({
            "op": "subtitle.speak",
            "text": (subtitle or f"波波帮你把题目微调好啦，我们一起来试试吧！")[:500],
            "mood": "happy",
        })
        return cmds

    t_key = theme if theme in THEME_CATALOG else (detect_theme(theme or "") or "excavator")
    info = THEME_CATALOG[t_key]
    num = target if target is not None else (3 if difficulty == "easy" else 5)
    num = max(2, min(10, int(num)))
    rendered = render_remix_counting_html(theme_key=t_key, target=num, difficulty=difficulty)
    validate_sandbox_html(rendered, max_html_bytes=max_html_bytes)
    text = subtitle or f"好呀！波波变出了 {num} {info['unit']}超酷的{info['name']}，我们点一点一起数吧！"
    return [
        {"op": "stage.show", "kind": "html", "html": rendered},
        {"op": "subtitle.speak", "text": text[:500], "mood": "excited"},
    ]


class DirectorEngine:
    """确定性 AI 导演：结合 CourseStore 与状态快照，完整响应 4 类黄金节点与快速导航/改题。"""

    def __init__(self, courses: CourseStore, max_html_bytes: int = 64 * 1024):
        self.courses = courses
        self.max_html_bytes = max_html_bytes

    def _find_lesson_by_filter(
        self,
        *,
        kind: str | None = None,
        template: str | None = None,
        domain: str | None = None,
        keyword: str | None = None,
        prefer_pack: str | None = None,
    ):
        packs = self.courses.packs()
        if prefer_pack:
            packs = sorted(packs, key=lambda lp: (0 if lp.pack.pack_id == prefer_pack else 1, lp.pack.pack_id))
        else:
            packs = sorted(packs, key=lambda lp: (0 if lp.pack.pack_id == "island" else (1 if lp.pack.pack_id == "age-4-5" else 2), lp.pack.pack_id))
        for lp in packs:
            for w in sorted(lp.pack.weeks, key=lambda x: x.week):
                for les in w.lessons:
                    if kind and les.kind != kind:
                        continue
                    if template and les.template != template:
                        continue
                    if domain and les.domain != domain:
                        continue
                    if keyword and keyword not in (les.title or "") and keyword not in les.id:
                        continue
                    return lp, les
        return None

    def _next_lesson(self, current_lesson_id: str | None, pack_id: str | None = None):
        if not current_lesson_id:
            return self._find_lesson_by_filter(kind="template", prefer_pack=pack_id)
        found = self.courses.find_lesson(current_lesson_id, pack_id)
        if not found:
            return self._find_lesson_by_filter(kind="template", prefer_pack=pack_id)
        lp, _, _ = found
        ordered = [les for w in sorted(lp.pack.weeks, key=lambda x: x.week) for les in w.lessons]
        for idx, les in enumerate(ordered):
            if les.id == current_lesson_id and idx + 1 < len(ordered):
                return lp, ordered[idx + 1]
        return (lp, ordered[0]) if ordered else None

    def _lesson_to_commands(self, lp, les, intro_text: str | None = None) -> list[dict[str, Any]]:
        cmds = [lesson_command(lp.pack.pack_id, les)]
        text = intro_text or les.subtitle or f"波波带你来到「{les.title}」，我们开始吧！"
        audio_url = resolve_url(lp.pack.pack_id, les.audio_url) if not intro_text else None
        sub: dict[str, Any] = {"op": "subtitle.speak", "text": text[:500], "mood": "happy"}
        if audio_url:
            sub["audio_url"] = audio_url
        cmds.append(sub)
        return cmds

    @staticmethod
    def _note_snippet(context: dict[str, Any]) -> str:
        raw = str(context.get("parent_note") or "").strip()
        if not raw:
            return ""
        clean = re.sub(r"\s+", " ", raw)[:80]
        return clean

    def handle_signal(self, signal: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        # 定期/切页静默同步：只更新视野，绝不打断孩子
        if signal in ("stage.sync", "stage.changed"):
            return []

        nick = str(context.get("nickname") or "小朋友")
        snap = context.get("snapshot") if isinstance(context.get("snapshot"), dict) else {}
        lesson_id = context.get("lesson_id") or snap.get("lesson_id")
        pack_id = context.get("pack_id") or snap.get("pack_id")
        parent_note = self._note_snippet(context)

        # 家长叮嘱直达 AI 导演：仅在明确要求立即轻声转达时发字幕，常规保存保持静默不打断孩子
        if signal == "parent.note_updated":
            if not context.get("deliver_now") or not parent_note:
                return []
            return [
                {
                    "op": "subtitle.speak",
                    "text": f"波波悄悄告诉你，爸爸妈妈给{nick}留了小叮嘱：{parent_note}",
                    "mood": "gentle",
                    "advisory": True,
                    "event_kind": "parent_note",
                },
                {"op": "stage.act", "action": "happy", "payload": {"reason": "parent_note"}},
            ]

        # 黄金触发 ①：过关收尾（#1040-1 / #1044：严禁在 demo 局、未保分局或保分被拒 0 星时误报「拿到 N 颗星星」）
        if signal == "lesson.completed":
            stars = int(context.get("stars") or 0)
            stars_awarded = int(context["stars_awarded"]) if context.get("stars_awarded") is not None else stars
            total_stars = int(context.get("total_stars") or 0)
            play_mode = str(context.get("play_mode") or "normal")
            tainted = bool(context.get("tainted_by_ai"))
            decision_status = str(context.get("decision_status") or "")
            reject_reason = str(context.get("keep_score_rejected_reason") or "").strip()
            keep_available = bool(context.get("keep_score_available"))
            nxt = self._next_lesson(lesson_id, pack_id)
            next_hint = f"想继续挑战「{nxt[1].title}」就告诉波波哦！" if nxt else "点波波可以开启下一场冒险哦！"
            note_tail = f" 爸爸妈妈还叮嘱：{parent_note}。" if parent_note else ""

            if play_mode == "demo" or decision_status == "skipped_demo_mode":
                text = f"波波示范完成啦！点一下「轮到我来试试！」，{nick}自己闯关就能赢星星哦！{note_tail}"
                mood = "gentle"
                act_stars = 0
            elif reject_reason and stars_awarded == 0:
                text = f"{nick}答得真棒，顺利过关啦！{reject_reason}{note_tail}{next_hint}"
                mood = "gentle"
                act_stars = 0
            elif tainted and stars_awarded == 0:
                if keep_available:
                    text = f"{nick}真棒，顺利过关啦！波波刚才帮你调了一下画面，这局先不计星星；如果只是调画面，告诉波波就能帮你留住星星哦！{note_tail}{next_hint}"
                else:
                    text = f"{nick}挑战完成啦！这局是波波陪你玩的特别关，先不计入星星，点「轮到我来试试！」就能自己赢星星哦！{note_tail}{next_hint}"
                mood = "gentle"
                act_stars = 0
            elif decision_status == "capped_daily" and stars_awarded == 0:
                text = f"{nick}真棒！今天的星星罐子已经装满啦，继续开心闯关吧！{note_tail}{next_hint}"
                mood = "gentle"
                act_stars = 0
            elif decision_status == "already_best" and stars_awarded == 0 and stars > 0:
                text = f"{nick}复习得真棒，这关已经拿满星星啦！{note_tail}{next_hint}"
                mood = "gentle"
                act_stars = 0
            elif stars_awarded >= 3:
                text = f"{nick}太厉害啦！满分拿到 3 颗大星星，现在一共有 {total_stars} 颗星！{note_tail}{next_hint}"
                mood = "excited"
                act_stars = stars_awarded
            elif stars_awarded > 0:
                text = f"{nick}真棒，拿到 {stars_awarded} 颗星星！{note_tail}{next_hint}"
                mood = "gentle"
                act_stars = stars_awarded
            else:
                text = f"{nick}已经很努力啦，波波陪你再来一次，一定能拿星星！{note_tail}"
                mood = "gentle"
                act_stars = 0
            return [
                {
                    "op": "subtitle.speak",
                    "text": text[:500],
                    "mood": mood,
                    "advisory": True,
                    "event_kind": "lesson_completed",
                },
                {"op": "stage.act", "action": "celebrate", "payload": {"stars": act_stars, "lesson_id": lesson_id}},
            ]

        # 黄金触发 ②a：连续答错 ≥ 2 次卡壳（严禁在用户未主动要求时自动切关或换简单题）
        if signal == "stage.wrong":
            wrong_n = int(context.get("consecutive_wrong") or 0)
            if wrong_n < 2:
                return []
            expected = context.get("expected")
            steps = list(range(1, min(int(expected) if str(expected or "").isdigit() else 5, 8) + 1))
            if wrong_n >= 3:
                return [
                    {
                        "op": "subtitle.speak",
                        "text": f"{nick}不着急，这一关我们慢慢试，波波给你一个小提示，想换关再告诉我哦！",
                        "mood": "gentle",
                        "advisory": True,
                        "event_kind": "stage_wrong",
                    },
                    {
                        "op": "stage.act",
                        "action": "show_hint",
                        "payload": {"lesson_id": lesson_id, "steps": steps, "consecutive_wrong": wrong_n},
                    },
                ]
            return [
                {
                    "op": "subtitle.speak",
                    "text": f"{nick}别着急，波波帮你亮起来，我们跟着一步一步慢慢数！",
                    "mood": "gentle",
                    "advisory": True,
                    "event_kind": "stage_wrong",
                },
                {"op": "stage.act", "action": "highlight_steps", "payload": {"lesson_id": lesson_id, "steps": steps, "consecutive_wrong": wrong_n}},
            ]

        # 黄金触发 ②b：无操作停顿 ≥ 20 秒卡壳（目标 #745：标注 category=idle_nag，仅视觉高亮与静默文字，绝不循环发声催促）
        if signal == "stage.idle":
            idle_sec = int(context.get("idle_sec") or 0)
            if idle_sec < 20:
                return []
            return [
                {
                    "op": "subtitle.speak",
                    "text": f"{nick}，是不是在认真思考呀？波波给你一个小提示，我们一起试试吧！",
                    "mood": "curious",
                    "category": "idle_nag",
                    "silent": True,
                },
                {"op": "stage.act", "action": "show_hint", "payload": {"lesson_id": lesson_id, "reason": "idle", "idle_sec": idle_sec}},
            ]

        # 黄金触发 ④：护眼到点（目标 #1010：严禁游玩中发 stage.show 强切舞台，仅发温和字幕提醒）
        if signal == "eyecare.reached":
            used_min = max(1, round(int(context.get("used_seconds") or 60) / 60))
            total_stars = context.get("total_stars")
            star_part = f"今天已经攒到 {total_stars} 颗星星啦，" if total_stars is not None else ""
            note_part = f"记得爸爸妈妈的叮嘱：{parent_note}。" if parent_note else ""
            return [
                {
                    "op": "subtitle.speak",
                    "text": f"波波打了个哈欠～{nick}已经认真玩了 {used_min} 分钟啦，{star_part}{note_part}让小眼睛看一看远处休息一下吧，休息好还可以继续回来玩哦！"[:500],
                    "mood": "sleepy",
                    "advisory": True,
                    "event_kind": "eyecare_reached",
                },
            ]

        # 黄金触发 ③：孩子主动开口 / 点伙伴（显式关语音态严禁切屏/代点）
        if signal == "child.speak":
            transcript = str(context.get("transcript") or "").strip()
            cmds = self._handle_child_speak(nick, transcript, context, snap, lesson_id, pack_id)
            if context.get("_voice_explicit_off") is True or (context.get("_voice_call_off") is True and context.get("voice_explicit_off") is True):
                cmds = [c for c in cmds if isinstance(c, dict) and c.get("op") not in ("stage.show", "stage.interact")]
            return cmds

        return []

    def _handle_child_speak(
        self,
        nick: str,
        transcript: str,
        context: dict[str, Any],
        snap: dict[str, Any],
        lesson_id: str | None,
        pack_id: str | None,
    ) -> list[dict[str, Any]]:
        # 1. 现场主题改题（如“我想换成挖掘机”“换成消防车数数”）
        theme = detect_theme(transcript)
        if theme and any(k in transcript for k in ("换", "改", "变", "数", "玩", "要", "喜欢", "来")):
            target = _extract_target_number(transcript, default=4 if "简单" in transcript else 5)
            return build_remix_commands(
                courses=self.courses,
                max_html_bytes=self.max_html_bytes,
                theme=theme,
                target=target,
                difficulty="easy" if "简单" in transcript else "normal",
                current_lesson_id=lesson_id,
            )

        # 2. 难度调整（太难了/简单点/难点）
        if any(k in transcript for k in ("太难", "简单点", "简单一点", "容易")):
            return build_remix_commands(
                courses=self.courses,
                max_html_bytes=self.max_html_bytes,
                theme=theme or "dino",
                target=3,
                difficulty="easy",
                subtitle=f"没问题，波波给{nick}换了一道轻松的小题，我们一起来数 3 个吧！",
                current_lesson_id=lesson_id,
            )
        if any(k in transcript for k in ("太简单", "难一点", "难点", "挑战")):
            return build_remix_commands(
                courses=self.courses,
                max_html_bytes=self.max_html_bytes,
                theme=theme or "rocket",
                target=8,
                difficulty="normal",
                subtitle=f"{nick}好勇敢！波波准备了 8 艘小火箭大挑战，加油数一数！",
                current_lesson_id=lesson_id,
            )

        # 3. 下一关 / 快速导航
        if any(k in transcript for k in ("下一关", "下一个", "换一关", "继续玩")):
            nxt = self._next_lesson(lesson_id, pack_id)
            if nxt:
                return self._lesson_to_commands(nxt[0], nxt[1], f"好呀！波波马上带你跳到「{nxt[1].title}」！")

        nav_rules = [
            (("脑筋急转弯", "脑洞急转弯", "急转弯", "脑洞擂台", "猜谜", "猜谜语", "考波波", "考考波波", "动物王国奇思妙想", "汉字谐音笑翻天", "校园生活大反转", "数理脑洞王", "ai_brain_teaser"), {"template": "ai_brain_teaser"}),
            (("魔法神笔", "造物主", "神笔造物", "魔法工坊", "星际神兽", "超级潜艇", "深海潜艇", "魔法树屋", "未来发明", "ai_magic_studio", "ai_magic_brush"), {"template": "ai_magic_studio"}),
            (("跨时空", "情境对话", "对话屋", "角色扮演", "面包店", "伦敦魔法面包店", "星际小老板", "杂货铺", "李白", "恐龙探险", "ai_roleplay_world"), {"template": "ai_roleplay_world"}),
            (("阅读策略", "阅读侦探", "阅读小侦探", "预测小侦探", "预测策略", "提问批注", "批注本", "速读", "追光灯", "提高阅读速度", "说明方法", "解剖台", "列数字", "作比较", "打比方", "举例子", "中心句"), {"template": "reading_detective"}),
            (("奇幻探案局", "奇幻探案", "探案局", "探案", "大侦探", "小侦探", "侦探推理", "自由提问推理", "破案", "20问", "二十问", "猜物大挑战", "蜂蜜派", "彩虹药水", "神秘百宝箱", "消失的恐龙蛋", "ai_detective"), {"template": "ai_detective"}),
            (("统计图", "条形图", "折线图", "复式条形图", "平均数", "移多补少", "概率转盘", "概率", "可能性", "摸球", "公平游戏", "韦恩图", "容斥原理", "容斥", "搭配树", "乘法原理", "加法原理", "找次品", "三分法", "抽屉原理", "鸽巢原理", "最不利原则", "报数博弈", "取石子", "data_chart_lab"), {"template": "data_chart_lab"}),
            (("几何沙盒", "几何空间", "量角器", "量角", "画角", "内角和", "锐角", "钝角", "平角", "周角", "面积割补", "割补", "周长平移", "平行四边形面积", "梯形面积", "三角形面积", "展开图", "3d展开", "三视图", "表面积", "棱长", "排水法", "量筒", "阿基米德", "体积", "容积"), {"template": "geometry_sandbox"}),
            (("分数", "约分", "通分", "小数点", "小数滑轨", "分配律", "结合律", "运算律", "质数", "质数筛", "埃氏筛", "公因数", "公倍数", "gcd", "lcm", "解方程", "方程天平", "代数天平", "等式天平", "数论", "高阶计算"), {"template": "math_lab_g35"}),
            (("排队问题", "等量代换", "天平代换", "线段图", "和差", "和倍", "差倍", "鸡兔同笼", "鸡兔", "抬脚", "相遇", "追及", "行程", "火车过桥", "植树", "植树问题", "逻辑游乐场", "思维建模"), {"template": "word_problem_atelier"}),
            (("查字典", "字典", "音序", "部首", "检字表", "多音字", "近义词", "反义词", "成语接龙", "成语擂台", "词语擂台", "词语辨析", "感情色彩", "褒义", "贬义"), {"template": "idiom_vocab_arena"}),
            (("造句", "句型", "语法", "标点", "句号", "问号", "感叹号", "把字句", "被字句", "关联词", "病句", "修辞", "扩句", "缩句", "反问句"), {"template": "sentence_builder"}),
            (("古诗", "诗词", "飞花令", "成语", "寓言", "小古文", "文言文", "竹简", "断句", "司马光", "守株待兔", "精卫填海", "自相矛盾", "杨氏之子", "王戎"), {"template": "poetry_garden"}),
            (("英语绘本", "英文绘本", "分级阅读", "英语阅读", "英文阅读", "绘本馆", "蓝思", "raz", "lexile", "英文故事", "英语科普", "english_reader"), {"template": "english_reader"}),
            (("自然拼读", "phonics", "英语", "英文", "cvc", "magic-e", "高频词", "sight words", "字母音"), {"template": "english_phonics_lab"}),
            (("立体图形", "正方体", "长方体", "圆柱", "球体", "钟表", "看时间", "拨钟", "人民币", "买东西", "超市", "找零", "直尺", "量长度", "厘米", "生活数学"), {"template": "life_math_studio"}),
            (("实验", "科普", "科学", "造雨", "浮沉", "混色", "刷牙", "恐龙化石", "水三态", "热传递", "热传导", "热对流", "溶解", "过滤", "蒸发", "电路", "串联", "并联", "短路", "导体", "绝缘体", "潜望镜", "反射角", "三棱镜", "色散", "音高", "琴弦", "杠杆", "力矩", "定滑轮", "动滑轮", "滑轮组", "斜面", "物理实验", "光合作用", "种子发芽", "磁铁", "南北极", "食物链", "食物网", "生态", "呼吸", "肺泡", "消化", "血液循环", "膳食宝塔", "生命周期", "变态发育", "月相", "三球仪", "日食", "月食", "岩石", "矿物", "莫氏硬度", "土壤", "水循环", "地形", "地震", "火山", "桁架桥", "净水器", "活性炭", "保温杯", "工程原型"), {"template": "science_lab"}),
            (("彩虹", "图片", "插画", "看图"), {"kind": "image"}),
            (("视频", "短片", "动画", "小花", "儿歌"), {"kind": "video"}),
            (("迷宫", "积木", "编程", "机器人"), {"template": "block_maze"}),
            (("规律", "排排队", "排队"), {"template": "pattern_strip"}),
            (("汉字", "认字", "识字", "月亮"), {"domain": "literacy"}),
            (("小老师", "我是小老师", "教机器人", "笨笨机器人", "迷糊波比"), {"template": "ai_tutor_bot"}),
            (("故事", "剧场", "绘本", "编故事"), {"template": "ai_theater"}),
            (("分类", "小ai", "水果"), {"template": "classify_lab"}),
            (("数数", "算术", "加法", "恐龙蛋"), {"template": "count_bond"}),
        ]
        low = transcript.lower()
        for keywords, flt in nav_rules:
            if any(kw in low for kw in keywords):
                found = self._find_lesson_by_filter(prefer_pack=pack_id, **flt)
                if found:
                    return self._lesson_to_commands(found[0], found[1], f"收到！波波立刻把「{found[1].title}」搬上大舞台！")

        if any(k in transcript for k in ("回首页", "找波波", "陪伴", "休息一下")):
            return [
                {"op": "stage.show", "kind": "companion", "scene": "island"},
                {"op": "subtitle.speak", "text": f"波波回来啦！{nick}想玩数数、迷宫、看彩虹，还是换成挖掘机，都可以直接告诉我哦！", "mood": "happy"},
            ]

        # 4. 求助 / 提示
        if any(k in transcript for k in ("帮帮我", "提示", "不会", "怎么玩", "教教我")):
            return [
                {"op": "subtitle.speak", "text": f"波波来帮忙啦！看看亮起来的地方，跟着波波一步一步来！", "mood": "gentle"},
                {"op": "stage.act", "action": "show_hint", "payload": {"lesson_id": lesson_id, "reason": "child_help", "steps": [1, 2, 3]}},
            ]

        # 5. 点击伙伴或自由聊天
        total_stars = context.get("total_stars")
        stage_title = snap.get("lesson_title") or ""
        recent_n = len(context.get("recent_actions") or [])
        parent_note = self._note_snippet(context)
        note_part = f" 爸爸妈妈悄悄叮嘱：{parent_note}。" if parent_note else ""
        if stage_title:
            msg = f"嗨{nick}，波波在陪你玩「{stage_title}」呢！{note_part}可以说「换成挖掘机」「帮帮我」或「下一关」哦！"
        elif total_stars is not None:
            msg = f"嗨{nick}，你已经有 {total_stars} 颗星星啦！{note_part}想玩「数数」「迷宫」「看彩虹」，还是「换成消防车」？直接告诉波波吧！"
        else:
            msg = f"嗨{nick}，我是波波（已同步最近 {recent_n} 步状态）！{note_part}告诉我你想玩什么，我马上帮你变出来！"
        return [{"op": "subtitle.speak", "text": msg[:500], "mood": "happy"}]
