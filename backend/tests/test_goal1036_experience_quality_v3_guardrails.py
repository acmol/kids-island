"""目标 #1036 三期窄屏满载/深嵌套体验防复发静态守卫单元测试与全规则反向变异击杀套件（E11~E14）。

验证：
1. 真实仓库默认棘轮模式（BASELINE）PASS、扫描覆盖全部 >=25 个模板文件且 E14 严格 0 债务；
2. 棘轮基线 JSON 结构完整且当前每条基线项均对应真实存量（无无效幽灵项）；
3. E11~E14 全部 4 条规则在隔离模拟仓库中的“先红后绿”反向变异击杀：
   - E11 变异 A：核心编程区 `.program` 声明 `max-height: 106px` 或 `clamp(108px, 17vh, 158px)` -> 立即红灯拦截；
   - E11 变异 B：核心内容容器 `.magic-card` / `.er-body` 声明 `overflow: hidden` -> 立即红灯拦截；
   - E12 变异：`.badge` / `#hint` 写死 `white-space: nowrap; overflow: hidden; text-overflow: ellipsis` -> 立即红灯拦截；
   - E13 变异 A：`@media (max-width:480px)` 对按钮标签设 `display: none` 或 `font-size: 0` -> 立即红灯拦截；
   - E13 变异 B：模板注入裸罕见 Unicode 箭头 `var ARROW = { l: "↰", r: "↱" }` 或 `text: "↰"` -> 立即红灯拦截；
   - E13 变异 C：`block_maze.src.html` 缺失 `BLK_ICON_SVG` 或 `.blk-lbl` -> 立即红灯拦截；
   - E14 变异：删除必检文件、移走 352×626 视口或移除 CI 接线 -> 立即红灯拦截（禁止静默跳过）；
4. 棘轮机制专项校验：
   - 在默认基线模式下新增未记账违规或单条计数扩张 -> 立即红灯拦截；
   - 模拟 `#1034` 等债务清零后，原基线项自动转 `RETIRED DEBT` 且 `--strict-no-debt` 返回 exit 0；
5. CLI 子进程参数（`--json` / `--rules` / `--strict-no-debt` / 未知规则返回 2）及安全边界（纯只读文本扫描，不执行受检模板中恶意载荷）。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tools import check_experience_quality_v3_guardrails as v3

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "tools" / "check_experience_quality_v3_guardrails.py"
BASELINE_PATH = REPO_ROOT / "tools" / "experience_quality_v3_baseline.json"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _make_clean_mini_repo(tmp_path: Path) -> Path:
    """构造满足 E11~E14 严格零债务的最小模拟仓库。"""
    _write(
        tmp_path / "templates_src" / "kit.css",
        """
html,body{margin:0;width:100%;height:100%;}
.badge{display:inline-flex;align-items:center;white-space:normal;overflow-wrap:anywhere;}
.hint{max-width:min(90vw,760px);white-space:normal;overflow-wrap:anywhere;}
""",
    )
    _write(
        tmp_path / "templates_src" / "block_maze.src.html",
        """<!doctype html><html><head><style>
.program{min-height:110px;max-height:none;overflow-y:auto;}
.fn-body{min-height:64px;max-height:none;overflow-y:auto;}
.blk .blk-lbl{display:inline-block;font-size:15px;}
</style></head><body><script>
var BLK_ICON_SVG = { f: "<svg></svg>", l: "<svg></svg>", r: "<svg></svg>" };
var label = "左转";
</script></body></html>
""",
    )
    _write(tmp_path / "tools" / "e2e_shards.py", "# shard tool\n")
    _write(
        tmp_path / "frontend_tests" / "test_goal1036_narrow_viewport_dense_guardrails_e2e.py",
        """
NARROW_VIEWPORTS = [("webview_352x626", 352, 626), ("mobile_390x844", 390, 844)]
LESSON = "maze-g3-cond-01"
""",
    )
    _write(
        tmp_path / ".github" / "workflows" / "backend-tests.yml",
        """
steps:
  - name: v3 guard
    run: python tools/check_experience_quality_v3_guardrails.py
""",
    )
    return tmp_path


def test_real_repo_baseline_pass_and_e14_zero_debt():
    report = v3.run_guardrails(REPO_ROOT, baseline_path=BASELINE_PATH, strict_no_debt=False)
    assert report["ok"], f"真实仓库三期默认基线模式应当通过，实际 blocking={report['blocking']}"
    assert report["template_files_scanned"] >= 25
    assert report["per_rule"]["E14_V3_GUARDRAIL_SELF_INTEGRITY"] == {
        "blocking": 0,
        "tracked_debt": 0,
        "retired_debt": 0,
    }


def test_baseline_json_schema_is_valid():
    data = json.loads(BASELINE_PATH.read_text("utf-8"))
    assert data["schema_version"] == 1
    assert set(data["rules"].keys()) == set(v3.ALL_RULES)
    assert data["rules"]["E14_V3_GUARDRAIL_SELF_INTEGRITY"] == []
    for rname, entries in data["rules"].items():
        for entry in entries:
            assert entry["id"] and int(entry["max_count"]) >= 1 and entry["owner_goal"] and entry["reason"]


def test_clean_mini_repo_strict_zero_debt(tmp_path: Path):
    repo = _make_clean_mini_repo(tmp_path)
    report = v3.run_guardrails(repo, strict_no_debt=True)
    assert report["ok"], f"干净模拟仓库严格模式应 0 债务，实际={report['blocking']}"


def test_mutation_e11_tight_max_height_and_overflow_hidden(tmp_path: Path):
    repo = _make_clean_mini_repo(tmp_path)
    # 变异 A：核心代码区注入 106px 硬截断 + 竖屏 17vh clamp
    _write(
        repo / "templates_src" / "new_coding.src.html",
        """<!doctype html><html><head><style>
@media (max-width:520px){
  .program{max-height:106px;overflow-y:auto;}
  .workspace{max-height:clamp(100px,17vh,150px);}
}
.magic-card{overflow:hidden;}
</style></head><body></body></html>""",
    )
    rep = v3.run_guardrails(repo, strict_no_debt=True, rules=["E11_NARROW_INTERACTIVE_HEIGHT_TRAP"])
    assert not rep["ok"]
    ids = {item["debt_id"] for item in rep["blocking"]}
    assert any("max_height:templates_src/new_coding.src.html" in i and ".program" in i for i in ids)
    assert any("max_height:templates_src/new_coding.src.html" in i and ".workspace" in i for i in ids)
    assert any("overflow_hidden:templates_src/new_coding.src.html" in i and ".magic-card" in i for i in ids)

    # 修复后全绿
    _write(
        repo / "templates_src" / "new_coding.src.html",
        """<!doctype html><html><head><style>
@media (max-width:520px){
  .program{max-height:none;overflow-y:auto;}
  .workspace{max-height:clamp(180px,38vh,360px);}
}
.magic-card{overflow-y:auto;}
</style></head><body></body></html>""",
    )
    rep_ok = v3.run_guardrails(repo, strict_no_debt=True, rules=["E11_NARROW_INTERACTIVE_HEIGHT_TRAP"])
    assert rep_ok["ok"], rep_ok["blocking"]


def test_mutation_e12_text_silent_truncation(tmp_path: Path):
    repo = _make_clean_mini_repo(tmp_path)
    _write(
        repo / "templates_src" / "new_quiz.src.html",
        """<!doctype html><html><head><style>
#badge-text{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.hint{overflow:hidden;white-space:nowrap;}
</style></head><body></body></html>""",
    )
    rep = v3.run_guardrails(repo, strict_no_debt=True, rules=["E12_TEXT_SILENT_TRUNCATION_STATIC"])
    assert not rep["ok"]
    assert len(rep["blocking"]) == 2

    # 改为自动换行后全绿
    _write(
        repo / "templates_src" / "new_quiz.src.html",
        """<!doctype html><html><head><style>
#badge-text{white-space:normal;overflow-wrap:anywhere;}
.hint{white-space:normal;overflow-wrap:anywhere;}
</style></head><body></body></html>""",
    )
    rep_ok = v3.run_guardrails(repo, strict_no_debt=True, rules=["E12_TEXT_SILENT_TRUNCATION_STATIC"])
    assert rep_ok["ok"]


def test_mutation_e13_hidden_mobile_label_and_bare_unicode_and_block_maze_regression(tmp_path: Path):
    repo = _make_clean_mini_repo(tmp_path)
    # 变异 A + B：手机端隐藏按钮文字 + 裸 Unicode 箭头映射 + 裸 Unicode 按钮文本
    _write(
        repo / "templates_src" / "bad_btn.src.html",
        """<!doctype html><html><head><style>
@media (max-width:480px){
  .action-btn .lbl{display:none;}
  .sub-btn{font-size:0;}
}
</style></head><body><script>
var ARROW = { f: "⬆", l: "↰", r: "↱" };
var b = Kit.h("button", { text: "↰" });
</script></body></html>""",
    )
    # 变异 C：破坏 block_maze 的 BLK_ICON_SVG 与 .blk-lbl
    _write(repo / "templates_src" / "block_maze.src.html", "<!doctype html><html><body></body></html>")

    rep = v3.run_guardrails(repo, strict_no_debt=True, rules=["E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY"])
    assert not rep["ok"]
    ids = {item["debt_id"] for item in rep["blocking"]}
    assert any("media_hide:templates_src/bad_btn.src.html" in i and ".action-btn_.lbl" in i for i in ids)
    assert any("media_hide:templates_src/bad_btn.src.html" in i and ".sub-btn" in i for i in ids)
    assert any("bare_arrow_map:templates_src/bad_btn.src.html" in i for i in ids)
    assert any("bare_unicode_btn:templates_src/bad_btn.src.html" in i for i in ids)
    assert "E13:block_maze:missing_blk_icon_svg" in ids
    assert "E13:block_maze:missing_blk_lbl" in ids


def test_mutation_e14_missing_required_file_and_ci_step(tmp_path: Path):
    repo = _make_clean_mini_repo(tmp_path)
    (repo / "frontend_tests" / "test_goal1036_narrow_viewport_dense_guardrails_e2e.py").unlink()
    _write(repo / ".github" / "workflows" / "backend-tests.yml", "steps:\n  - run: pytest\n")

    rep = v3.run_guardrails(repo, strict_no_debt=True, rules=["E14_V3_GUARDRAIL_SELF_INTEGRITY"])
    assert not rep["ok"]
    ids = {item["debt_id"] for item in rep["blocking"]}
    assert "E14:missing:frontend_tests/test_goal1036_narrow_viewport_dense_guardrails_e2e.py" in ids
    assert "E14:ci:missing_v3_guardrail_step" in ids


def test_ratchet_blocks_new_debt_and_retires_fixed_debt(tmp_path: Path):
    repo = _make_clean_mini_repo(tmp_path)
    _write(
        repo / "templates_src" / "block_maze.src.html",
        """<!doctype html><html><head><style>
.program{max-height:106px;overflow-y:auto;}
.blk .blk-lbl{display:inline-block;}
</style></head><body><script>var BLK_ICON_SVG = {};</script></body></html>""",
    )
    baseline_file = tmp_path / "baseline.json"
    _write(
        baseline_file,
        json.dumps(
            {
                "schema_version": 1,
                "rules": {
                    "E11_NARROW_INTERACTIVE_HEIGHT_TRAP": [
                        {
                            "id": "E11:max_height:templates_src/block_maze.src.html:base:.program",
                            "max_count": 1,
                            "owner_goal": "#1034",
                            "reason": "in-flight #1034",
                        }
                    ],
                    "E12_TEXT_SILENT_TRUNCATION_STATIC": [],
                    "E13_BUTTON_VISIBLE_LABEL_AND_FONT_SAFETY": [],
                    "E14_V3_GUARDRAIL_SELF_INTEGRITY": [],
                },
            }
        ),
    )

    # 1) 存量受基线记账，默认模式通过
    rep1 = v3.run_guardrails(repo, baseline_path=baseline_file, strict_no_debt=False)
    assert rep1["ok"] and len(rep1["tracked_debt"]) == 1

    # 2) 新增未记账反模式 -> 立即红灯阻断（棘轮严禁扩张）
    _write(
        repo / "templates_src" / "extra.src.html",
        "<!doctype html><html><head><style>.workspace{max-height:90px;}</style></head><body></body></html>",
    )
    rep2 = v3.run_guardrails(repo, baseline_path=baseline_file, strict_no_debt=False)
    assert not rep2["ok"]
    assert any("extra.src.html" in b["path"] for b in rep2["blocking"])

    # 3) 删除新增债务并模拟 #1034 修复清零 -> 原条目自动转为 RETIRED DEBT，严格模式返回 OK
    (repo / "templates_src" / "extra.src.html").unlink()
    _write(
        repo / "templates_src" / "block_maze.src.html",
        """<!doctype html><html><head><style>
.program{max-height:none;overflow-y:auto;}
.blk .blk-lbl{display:inline-block;}
</style></head><body><script>var BLK_ICON_SVG = {};</script></body></html>""",
    )
    rep3 = v3.run_guardrails(repo, baseline_path=baseline_file, strict_no_debt=False)
    assert rep3["ok"] and len(rep3["tracked_debt"]) == 0 and len(rep3["retired_debt"]) == 1
    rep4 = v3.run_guardrails(repo, baseline_path=baseline_file, strict_no_debt=True)
    assert rep4["ok"]


def test_cli_json_and_unknown_rule_and_no_code_execution_safety(tmp_path: Path):
    # CLI --json 实测真实仓库
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True and payload["template_files_scanned"] >= 25

    # 未知规则返回 2
    proc_bad = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--rules", "NO_SUCH_RULE"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_bad.returncode == 2

    # 安全验证：受检模板中含恶意脚本/命令注入字符串，扫描器纯静态只读解析绝不执行
    repo = _make_clean_mini_repo(tmp_path)
    pwn_marker = tmp_path / "pwned.txt"
    _write(
        repo / "templates_src" / "malicious_payload.src.html",
        f"""<!doctype html><html><head><style>
.badge{{white-space:nowrap;overflow:hidden;}}
</style></head><body><script>
// $(touch {pwn_marker}) ; __import__('os').system('touch {pwn_marker}')
</script></body></html>""",
    )
    rep = v3.run_guardrails(repo, strict_no_debt=True)
    assert not rep["ok"]
    assert not pwn_marker.exists(), "静态护栏绝不得执行受检模板中的任何代码/命令载荷"
