# 目标 #980 验收清单：补齐启蒙岛护栏二期（#979）验收遗留 3 项盲区

## 1. 背景与来源
- 来源：目标 `#979`（PR `#82`）第 1 轮独立验收（Task `#2873`）通过时指出的 3 项确定性护栏盲区：
  1. `.voice-cue` 模板碰撞矩阵遗漏了 5 个调用 `mountCue` 的模板（仅覆盖 9/14）；
  2. 静态门禁 E7~E10 对 9/10 个受检目标文件采用 `if path.is_file():` 条件包裹，文件缺失或移动时会静默放过而非阻断；
  3. 双视口几何判定容差（`2px` 横向溢出 / `1px²` 重叠面积 / `43.5px` 热区下限）未在文档与测试注释中显式写明。

## 2. 3 项加固落地清单

### 2.1 全仓全部 14 个 `mountCue` 模板（15 场景）双视口覆盖 + 防漏守卫
- 通过 `tools/check_experience_quality_v2_guardrails.py::discover_mount_cue_templates()` 动态扫描 `templates_src/*.src.html` 中全部调用 `mountCue(` 的模板；
- 在 `frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py` 与 `backend/tests/test_goal979_experience_guardrails_v2.py` 双重断言 `COLLISION_MATRIX_LESSONS` 100% 覆盖全部 14 个模板，新增或漏配任一模板即自动红灯拦截；
- 强制校验 `floaterCount >= 1`（`require_floater=True`），并对多阶段模板自动交互推进至真实渲染 `.voice-cue` 的阶段：

| # | 模板名 | 课程包 / 课程 ID | 触发 `.voice-cue` 方式 | 备注 |
|---:|---|---|---|---|
| 1 | `ai_theater` | `age-4-5` / `w03-story-ai` | 开屏挂载 | 原 `#979` 已覆盖 |
| 2 | `count_bond` | `age-4-5` / `w01-math-count` | 开屏挂载 | **`#980` 新增补齐** |
| 3 | `english_phonics_lab` | `english` / `en-k56-raz-ac` | `mode=sight_words, allow_voice=true` 开屏挂载 | **`#980` 新增补齐** |
| 4 | `flash_card` | `island` / `island-tpl-flash` | 点击 `next-card` 进入 `quiz` 听音挑战挂载 | **`#980` 新增补齐** |
| 5 | `idiom_vocab_arena` | `island` / `iva-g2-pinyin-01` | 开屏挂载 | 原 `#979` 已覆盖 |
| 6 | `life_math_studio` | `island` / `lm-shapes3d-01` | 开屏挂载 | 原 `#979` 已覆盖 |
| 7 | `math_lab_g35` | `island` / `mlg-g3-frac-01` | 开屏挂载 | 原 `#979` 已覆盖 |
| 8 | `pattern_strip` | `age-4-5` / `w04-math-pattern` | 开屏挂载 | **`#980` 新增补齐** |
| 9 | `pinyin_magic` | `pinyin` / `pinyin-s2-yw-bdpq` | `mode=confusable_lab` 点击 `btn-start-confusable-quiz` 进入闯关挂载 | **`#980` 新增补齐** |
| 10 | `poetry_garden` | `island` / `pg-g1-poem-01` | 开屏挂载 | 原 `#979` 已覆盖 |
| 11 | `reading_detective` | `island` / `rd-g3-predict-01` | 开屏挂载 | 原 `#979` 已覆盖 |
| 12 | `science_lab` (×2) | `age-4-5` / `w01-science-lab` 与 `island` / `phys-g3-thermal-05` | 开屏挂载（非 phys 刷牙课 + phys 物理课） | 原 `#979` 已覆盖 |
| 13 | `sentence_builder` | `island` / `sb-g1-train-01` | 开屏挂载 | 原 `#979` 已覆盖 |
| 14 | `word_problem_atelier` | `island` / `wpa-k56-queue-01` | 开屏挂载 | 原 `#979` 已覆盖 |

### 2.2 静态门禁（E7~E10）彻底消除 `is_file()` 静默跳过
- `tools/check_experience_quality_v2_guardrails.py` 声明 `RULE_REQUIRED_FILES` 并通过 `_require_file()` 强制检查 E7~E10 全部 10 个目标文件（14 组 `rule × file`）；
- 同步消除 E7 中 `supai-sdk-bridge.js` 缺失 `setVoiceEnabled`、`app.js` 缺失 `dom.btnCall` / `voice.request_call` 时的条件静默跳过；
- `backend/tests/test_goal979_experience_guardrails_v2.py` 补充逐文件删除单测与 CLI 非零退出码验证。

### 2.3 容差与模板数口径校准
- `frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py` 抽离具名常量 `MAX_OVERFLOW_X_PX = 2`、`BUTTON_CLIP_TOLERANCE_PX = 2`、`MAX_OVERLAP_AREA_PX2 = 1`、`MIN_HOTZONE_PX = 43.5` 并加注释说明依据；
- `docs/postmortems/experience-quality-guardrails.md`（§5.3~§5.5）与 `docs/acceptance/goal-979-experience-guardrails-v2.md` 同步更新模板数与容差表。

## 3. 核心验收指标
1. `python tools/check_experience_quality_v2_guardrails.py` 在仓库返回 `0`（0 blocking），删除 10 个受检文件中任意 1 个均返回 `1` 并报出明确 `:missing:` 阻断；
2. `pytest backend/tests/test_goal979_experience_guardrails_v2.py -v` 全绿（含 10 目标文件逐一缺失阻断测试与 14 模板覆盖守卫及反向变异）；
3. `pytest frontend_tests/test_goal979_dual_viewport_and_state_guardrails_e2e.py -v` 双视口全绿（14 模板 / 15 场景均满足 `floaterCount >= 1` 与零实质碰撞、含 6 组反向变异击杀、字幕 XSS 安全测试与关麦零站点助手外发验证）；
4. 全仓后端单测、所有静态门禁脚本、`build_templates.py --check`、`verify_site_release.py`、`e2e_shards.py --verify` 及云端 CI 全部绿灯，PR `mergeable_state=clean`（保持 open 等待独立验收）。
