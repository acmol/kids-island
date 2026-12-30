"""目标 #924 体验质量防复发守卫单元测试与全规则反向变异击杀套件。

覆盖：
1. 真实仓库默认基线模式（不扩张）通过，且 E4（#912 字体 CORS / 401 退避）严格 0 债务；
2. 真实仓库 --strict-no-debt 严格模式与基线债表一致性（兼容 #922 合入前后均稳定绿灯）；
3. E1~E6 全部 6 条规则在隔离临时仓库中的“先红后绿”与“反向变异击杀”验证：
   - E1：低龄（3–5 岁）课程注入国际音标 / 模板缺失低龄隐藏守卫 -> 稳定拦截；
   - E2：数数类课程字幕或题干剧透答案（阿拉伯数字与中文数字）-> 稳定拦截；运算类题干不误报；
   - E3：block_maze 模板 parBlocks 分支未判 repeat 或关卡文案提及 allow 外的积木 -> 稳定拦截；
   - E4：#912 字体 CORS/CORP/MIME、stage.js 退化回 if (fontUri) 条件剥离、401 熔断缺失 -> 零容忍拦截；
   - E5：styles.css 640px .brand-kid 退化固定 px max-width、模板手机 @media nowrap+overflow-x:auto、抽屉居中裁切 -> 稳定拦截；
   - E6：life_math_studio 实验与选中耦合、首页欢迎语与推荐卡矛盾 -> 稳定拦截；
4. 模拟 #922 全部清零后，--strict-no-debt 严格模式 exit 0，且原基线项全部转为 retired_debt；
5. CLI 子进程参数（--json / --rules / --strict-no-debt / 未知规则返回 2）与基线 JSON 结构校验。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools import check_experience_quality_guardrails as guard

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "tools" / "check_experience_quality_guardrails.py"
BASELINE_PATH = REPO_ROOT / "tools" / "experience_quality_baseline.json"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_mini_repo(tmp_path: Path) -> Path:
    """构造一个满足 E1~E6 全部零债务要求的最小完整模拟仓库。"""
    _write(
        tmp_path / "backend" / "app" / "main.py",
        """
_FONT_MIME_TYPES = {".woff2": "font/woff2"}
headers = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
    "Cross-Origin-Resource-Policy": "cross-origin",
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "stage.js",
        """
export function buildTemplateDocument(html, args, fontUri = null) {
  if (typeof html !== "string") html = "";
  html = html.replace(/@font-face\\s*\\{[^}]*\\/fonts\\/[^}]*\\}/gi, "");
  return html;
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "api.js",
        """
if (res.status === 401 && this.onUnauthorized) {
  this.onUnauthorized({ status: 401 });
}
""",
    )
    _write(
        tmp_path / "frontend" / "js" / "lesson-drawer.js",
        """
function scrollActivePackTabIntoView() {
  const sw = dom.lessonControls.querySelector('[data-testid="pack-switcher"]');
  const activeTab = sw && sw.querySelector(".pack-tab.active");
  if (!sw || !activeTab) return;
  if (activeTab.offsetLeft < sw.scrollLeft) sw.scrollLeft = activeTab.offsetLeft;
}
""",
    )
    _write(
        tmp_path / "frontend" / "app.js",
        """
const dom = { authExpiredBanner: null };
function handleAuthExpired() {
  console.warn("[kids-island][auth] session_expired_401");
}
function getQuickPlayItems() { return []; }
function showWelcomeCompanion() {
  state.subtitle.speak({ text: "你好呀，我是波波！点下面任意卡片就能马上开玩，也可以点右上角选课！" });
}
""",
    )
    _write(
        tmp_path / "frontend" / "styles.css",
        """
@media (max-width: 640px) {
  .brand-kid { max-width: 100%; box-sizing: border-box; }
}
""",
    )
    _write(
        tmp_path / "templates_src" / "english_phonics_lab.src.html",
        """
<!doctype html><html><head><style>@media (max-width:720px){.ep-bar{display:flex;flex-wrap:wrap;}}</style></head>
<body><script>
const hideIpa = isEarlyAge;
const txt = hideIpa ? c.sound_cue : c.ipa;
</script></body></html>
""",
    )
    _write(
        tmp_path / "templates_src" / "block_maze.src.html",
        """
<!doctype html><html><body><script>
if (lv.parBlocks && lv.allow.indexOf("repeat") >= 0) tipTxt = "用“重复”积木不超过 " + lv.parBlocks + " 块可拿三星徽章";
else if (lv.parBlocks) tipTxt = "不超过 " + lv.parBlocks + " 块积木就能拿三星徽章";
</script></body></html>
""",
    )
    _write(
        tmp_path / "templates_src" / "hanzi_grade.src.html",
        """
<!doctype html><html><head><style>
@media (max-width:720px){
  .hg-pocket{display:flex;flex-wrap:wrap;justify-content:center;gap:5px;}
}
</style></head><body></body></html>
""",
    )
    _write(
        tmp_path / "templates_src" / "life_math_studio.src.html",
        """
<!doctype html><html><body><script>
if (round.type === "lab_roll_stack") {
  card.addEventListener("click", function () {
    tested[sh] = true;
    runExperiment(sh);
  });
}
</script></body></html>
""",
    )
    _write(
        tmp_path / "courses" / "island" / "course-pack.json",
        json.dumps(
            {
                "pack_id": "island",
                "weeks": [
                    {
                        "week": 1,
                        "lessons": [
                            {
                                "id": "clean-count-1",
                                "title": "数一数小恐龙蛋",
                                "template": "stage_count",
                                "args": {"count": 5, "choices": [4, 5, 6]},
                                "subtitle": "小恐龙藏了几颗蛋？数一数，点出正确的数字吧！",
                                "meta": {"age_range": "4-5", "stage_codes": ["preschool_4_5"]},
                            },
                            {
                                "id": "clean-bond-1",
                                "title": "凑一凑",
                                "template": "count_bond",
                                "args": {
                                    "rounds": [
                                        {
                                            "type": "count",
                                            "count": 4,
                                            "prompt": "篮子里有几个红苹果？数一数吧！",
                                        },
                                        {
                                            "type": "count",
                                            "count": 5,
                                            "prompt": "左边有 2 颗糖，右边有 3 颗糖，合起来有 5 颗吗？",
                                        },
                                    ]
                                },
                                "meta": {"age_range": "4-5", "stage_codes": ["preschool_4_5"]},
                            },
                            {
                                "id": "clean-maze-1",
                                "title": "直线出发",
                                "template": "block_maze",
                                "args": {
                                    "levels": [
                                        {
                                            "allow": ["forward"],
                                            "par_blocks": 2,
                                            "prompt": "放 2 块前进积木走到红旗旁",
                                        }
                                    ]
                                },
                            },
                            {
                                "id": "clean-en-k34",
                                "title": "动物问好",
                                "template": "english_phonics_lab",
                                "args": {
                                    "cards": [
                                        {"word": "Hello!", "sound_cue": "he-llo", "meaning": "你好"}
                                    ]
                                },
                                "meta": {"age_range": "3-4", "stage_codes": ["preschool_3_4"]},
                            },
                            {
                                "id": "clean-en-g2",
                                "title": "二年级自然拼读",
                                "template": "english_phonics_lab",
                                "args": {
                                    "cards": [
                                        {"word": "ship", "ipa": "/ʃɪp/", "meaning": "轮船"}
                                    ]
                                },
                                "meta": {"age_range": "7-8", "stage_codes": ["grade2_up"]},
                            },
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
    )
    return tmp_path


def test_real_repo_passes_baseline_and_zero_debt_on_e4():
    """真实仓库在默认基线不扩张模式下必须通过，且 E2~E6 及 E1 模板均严格零债务（#1047 已清零 7 项退役债）。"""
    report = guard.evaluate_guardrails(REPO_ROOT, baseline_path=BASELINE_PATH, strict_no_debt=False)
    assert report["ok"] is True, f"默认基线模式出现新增体验债务：{report['blocking']}"
    assert report["summary"]["blocking_count"] == 0
    assert report["summary"]["retired_debt_count"] == 0, f"基线不得残留已退役债务：{report['retired_debt']}"
    for rule_name in (
        "E2_NO_ANSWER_SPOILER",
        "E3_BLOCK_MAZE_HINT_CONSISTENCY",
        "E4_SRCDOC_FONT_CORS_AND_401_GUARD",
        "E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC",
        "E6_TEMPLATE_INTERACTION_SAFETY",
    ):
        rstat = report["per_rule"][rule_name]
        assert rstat["blocking"] == 0 and rstat["tracked_debt"] == 0, f"{rule_name} 必须保持 0 债务：{rstat}"


def test_real_repo_strict_mode_matches_baseline_contract():
    """--strict-no-debt 在真实仓库下报告的所有违规必须全部已记入基线（兼容 #922 合入前后）。"""
    baseline = guard.load_baseline(BASELINE_PATH)
    baseline_ids = {did for entries in baseline.values() for did in entries}

    strict_report = guard.evaluate_guardrails(REPO_ROOT, baseline_path=BASELINE_PATH, strict_no_debt=True)
    strict_ids = {item["debt_id"] for item in strict_report["blocking"]}

    assert strict_ids.issubset(baseline_ids), f"存在未记入基线的未知债务：{strict_ids - baseline_ids}"
    if strict_ids:
        assert strict_report["ok"] is False
    else:
        assert strict_report["ok"] is True


def test_clean_repo_passes_strict_no_debt_and_retires_all_debts(tmp_path: Path):
    """干净仓库在 --strict-no-debt 下严格 0 债务，当前基线残余条目全部转为 retired_debt。"""
    repo = _make_clean_mini_repo(tmp_path)
    strict_res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, strict_no_debt=True)
    assert strict_res["ok"] is True, f"干净仓库未通过 strict 模式：{strict_res['blocking']}"
    assert strict_res["summary"]["blocking_count"] == 0

    baseline = guard.load_baseline(BASELINE_PATH)
    expected_baseline_count = sum(len(entries) for entries in baseline.values())
    assert expected_baseline_count == 5, f"#1047 清零 7 项后应仅余 5 项 K 段课程包 JSON ipa 元数据债，实际 {expected_baseline_count}"

    base_res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, strict_no_debt=False)
    assert base_res["ok"] is True
    assert base_res["summary"]["tracked_debt_count"] == 0
    assert base_res["summary"]["retired_debt_count"] == expected_baseline_count


def test_mutation_e1_early_age_ipa_is_killed(tmp_path: Path):
    """反向变异 E1：向 3–4 岁新课注入国际音标，或移除模板低龄 IPA 守卫时，默认模式立即变红。"""
    repo = _make_clean_mini_repo(tmp_path)
    pack = repo / "courses" / "island" / "course-pack.json"
    data = json.loads(pack.read_text("utf-8"))
    # 变异 1：低龄 3-4 岁课加入 IPA
    data["weeks"][0]["lessons"][3]["args"]["cards"][0]["ipa"] = "/həˈləʊ/"
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, rules=("E1_NO_EARLY_AGE_IPA",))
    assert res["ok"] is False
    assert any("clean-en-k34" in x["debt_id"] and x["status"] == "new_violation" for x in res["blocking"])

    # 变异 2：高龄 7-8 岁课含 IPA 不误报；但模板退化去掉低龄守卫必须拦截
    data["weeks"][0]["lessons"][3]["args"]["cards"][0].pop("ipa")
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _write(
        repo / "templates_src" / "english_phonics_lab.src.html",
        '<script>Kit.h("span", { class: "ls-ipa", text: c.ipa })</script>',
    )
    res2 = guard.evaluate_guardrails(repo, strict_no_debt=True, rules=("E1_NO_EARLY_AGE_IPA",))
    assert res2["ok"] is False
    assert any("missing_early_age_ipa_guard" in x["debt_id"] for x in res2["blocking"])


def test_mutation_e2_answer_spoiler_is_killed(tmp_path: Path):
    """反向变异 E2：向数数课字幕（阿拉伯数字或中文数字）注入答案剧透，默认模式立即变红。"""
    repo = _make_clean_mini_repo(tmp_path)
    pack = repo / "courses" / "island" / "course-pack.json"
    data = json.loads(pack.read_text("utf-8"))

    # 变异 1：阿拉伯数字剧透
    data["weeks"][0]["lessons"][0]["subtitle"] = "小恐龙藏了 5 颗蛋，快数数吧！"
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, rules=("E2_NO_ANSWER_SPOILER",))
    assert res["ok"] is False
    assert any("clean-count-1" in x["debt_id"] for x in res["blocking"])

    # 变异 2：中文数字剧透（round prompt）
    data["weeks"][0]["lessons"][0]["subtitle"] = "小恐龙藏了几颗蛋？"
    data["weeks"][0]["lessons"][1]["args"]["rounds"][0]["prompt"] = "篮子里一共有四个红苹果，点出数字吧！"
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    res2 = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, rules=("E2_NO_ANSWER_SPOILER",))
    assert res2["ok"] is False
    assert any("clean-bond-1:r1" in x["debt_id"] for x in res2["blocking"])


def test_mutation_e3_block_maze_hint_mismatch_is_killed(tmp_path: Path):
    """反向变异 E3：关卡文案提及未开放积木，或模板 parBlocks 分支未校验 repeat，立即变红。"""
    repo = _make_clean_mini_repo(tmp_path)
    pack = repo / "courses" / "island" / "course-pack.json"
    data = json.loads(pack.read_text("utf-8"))

    # 变异 1：allow 只有 forward，prompt 却提“重复”
    data["weeks"][0]["lessons"][2]["args"]["levels"][0]["prompt"] = "用重复积木直走拿到旗子"
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    res = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, rules=("E3_BLOCK_MAZE_HINT_CONSISTENCY",))
    assert res["ok"] is False
    assert any("clean-maze-1:L1:重复" in x["debt_id"] for x in res["blocking"])

    # 变异 2：模板退化回 else if (lv.parBlocks) 直接提“重复”
    data["weeks"][0]["lessons"][2]["args"]["levels"][0]["prompt"] = "放 2 块前进积木"
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _write(
        repo / "templates_src" / "block_maze.src.html",
        '<script>else if (lv.parBlocks) tipTxt = "用“重复”积木不超过 " + lv.parBlocks + " 块";</script>',
    )
    res2 = guard.evaluate_guardrails(repo, strict_no_debt=True, rules=("E3_BLOCK_MAZE_HINT_CONSISTENCY",))
    assert res2["ok"] is False
    assert any("par_blocks_mentions_repeat_without_allow_check" in x["debt_id"] for x in res2["blocking"])


def test_mutation_e4_font_cors_and_401_regression_is_killed(tmp_path: Path):
    """反向变异 E4（零容忍）：stage.js 退化条件剥离字体、main.py 缺 CORP、app.js 缺 401 熔断均立即变红。"""
    # 变异 1：stage.js 退化为 if (fontUri) 内才剥离 @font-face
    repo1 = _make_clean_mini_repo(tmp_path / "m1")
    _write(
        repo1 / "frontend" / "js" / "stage.js",
        """
export function buildTemplateDocument(html, args, fontUri = null) {
  if (fontUri) {
    html = html.replace(/@font-face\\s*\\{[^}]*\\/fonts\\/[^}]*\\}/gi, "");
  }
  return html;
}
""",
    )
    r1 = guard.evaluate_guardrails(repo1, baseline_path=BASELINE_PATH, rules=("E4_SRCDOC_FONT_CORS_AND_401_GUARD",))
    assert r1["ok"] is False
    assert any("conditional_srcdoc_font_strip" in x["debt_id"] for x in r1["blocking"])

    # 变异 2：main.py 丢失 Cross-Origin-Resource-Policy
    repo2 = _make_clean_mini_repo(tmp_path / "m2")
    _write(
        repo2 / "backend" / "app" / "main.py",
        '_FONT_MIME_TYPES = {".woff2": "font/woff2"}\nheaders = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET"}\n',
    )
    r2 = guard.evaluate_guardrails(repo2, baseline_path=BASELINE_PATH, rules=("E4_SRCDOC_FONT_CORS_AND_401_GUARD",))
    assert r2["ok"] is False
    assert any("font_corp" in x["debt_id"] for x in r2["blocking"])

    # 变异 3：模板引入外部字体 CDN
    repo3 = _make_clean_mini_repo(tmp_path / "m3")
    _write(
        repo3 / "templates_src" / "new_game.src.html",
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fredoka">',
    )
    r3 = guard.evaluate_guardrails(repo3, baseline_path=BASELINE_PATH, rules=("E4_SRCDOC_FONT_CORS_AND_401_GUARD",))
    assert r3["ok"] is False
    assert any("external_font_cdn" in x["debt_id"] for x in r3["blocking"])

    # 变异 4：app.js 丢失 handleAuthExpired
    repo4 = _make_clean_mini_repo(tmp_path / "m4")
    _write(repo4 / "frontend" / "app.js", "function boot() {}\n")
    r4 = guard.evaluate_guardrails(repo4, baseline_path=BASELINE_PATH, rules=("E4_SRCDOC_FONT_CORS_AND_401_GUARD",))
    assert r4["ok"] is False
    assert any("handleAuthExpired" in x["debt_id"] for x in r4["blocking"])


def test_mutation_e5_and_e6_mobile_clip_and_interaction_are_killed(tmp_path: Path):
    """反向变异 E5/E6：顶栏退化固定 px、新模板移动端 nowrap+overflow-x:auto、实验勾选耦合均立即变红。"""
    repo = _make_clean_mini_repo(tmp_path)
    _write(
        repo / "frontend" / "styles.css",
        "@media (max-width: 640px) { .brand-kid { max-width: 78px; } }\n",
    )
    _write(
        repo / "templates_src" / "new_strip.src.html",
        "<style>@media (max-width:720px){ .my-strip{flex-wrap:nowrap;overflow-x:auto;} }</style>",
    )
    r5 = guard.evaluate_guardrails(repo, baseline_path=BASELINE_PATH, rules=("E5_MOBILE_VIEWPORT_CSS_AND_CLIP_STATIC",))
    assert r5["ok"] is False
    ids5 = {x["debt_id"] for x in r5["blocking"]}
    assert "E5:css:frontend/styles.css:brand_kid_fixed_px_max_width" in ids5
    assert any("new_strip.src.html" in i for i in ids5)

    # E6：注入实验与勾选耦合
    _write(
        repo / "templates_src" / "life_math_studio.src.html",
        """<script>
if (round.type === "lab_roll_stack") {
  card.addEventListener("click", function () {
    picked[sh] = !picked[sh];
    runExperiment(sh);
  });
}
</script>""",
    )
    r6 = guard.evaluate_guardrails(repo, strict_no_debt=True, rules=("E6_TEMPLATE_INTERACTION_SAFETY",))
    assert r6["ok"] is False
    assert any("shapes3d_experiment_pick_coupled" in x["debt_id"] for x in r6["blocking"])


def test_mutation_baseline_debt_expansion_is_blocked(tmp_path: Path):
    """基线不扩张验证：即使 debt_id 在基线里，只要违规数量超过 max_count 也必须立即变红。"""
    repo = _make_clean_mini_repo(tmp_path)
    # 构造一个自定义基线允许 max_count=1，而实际出现 2 处 IPA -> debt_expanded 必须拦截
    custom_bl = tmp_path / "bl.json"
    custom_bl.write_text(
        json.dumps(
            {
                "rules": {
                    "E1_NO_EARLY_AGE_IPA": [
                        {
                            "id": "E1:data:courses/island/course-pack.json:clean-en-k34",
                            "max_count": 1,
                            "owner_goal": "#922",
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    pack = repo / "courses" / "island" / "course-pack.json"
    data = json.loads(pack.read_text("utf-8"))
    data["weeks"][0]["lessons"][3]["args"]["cards"] = [
        {"word": "Hello!", "ipa": "/həˈləʊ/"},
        {"word": "Apple", "ipa": "/ˈæpl/"},
    ]
    pack.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    res = guard.evaluate_guardrails(repo, baseline_path=custom_bl, rules=("E1_NO_EARLY_AGE_IPA",))
    assert res["ok"] is False
    assert res["blocking"][0]["status"] == "debt_expanded"
    assert res["blocking"][0]["count"] == 2


def test_cli_subprocess_json_and_exit_codes(tmp_path: Path):
    """验证 CLI 子进程在默认模式、--json、--strict-no-debt 与非法参数下的退出码与输出格式。"""
    p_ok = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_ok.returncode == 0, p_ok.stdout + p_ok.stderr
    payload = json.loads(p_ok.stdout)
    assert payload["ok"] is True
    assert set(payload["rules_checked"]) == set(guard.ALL_RULES)

    # 干净临时仓库下 --strict-no-debt 必须返回 0
    clean_repo = _make_clean_mini_repo(tmp_path)
    p_strict_ok = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(clean_repo), "--strict-no-debt", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_strict_ok.returncode == 0, p_strict_ok.stdout + p_strict_ok.stderr

    # 非法规则名必须返回 2
    p_bad = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--rules", "NON_EXISTENT_RULE"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_bad.returncode == 2
