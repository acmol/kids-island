# 目标 #960 验收文档：优化「语音问波波」与字幕区占比，显著放大课程主体文字与实验图

## 1. 用户原话与目标
- **用户原话**（2026-12-27 语音转写，Task #2100 上报）：
  1. 「这个，嗯，当前这个页面里面。就是这个可以语音问波波，这块占的地方太大了。上，导致上面的字和图都特别小，我觉得这个不太行，得改进一下。」
  2. 「就是反正那个主体部分占的太小了，我觉得都看不清楚了。」
  3. 「你不用，你那个报给主控吧，你不用来修了，你报给主控让他去修。」
  4. 「行，那个下一关呗。」

## 2. 改动范围
- `frontend/styles.css`：取消 `.app` 旧版 `81fr / 19fr` 固定底栏霸屏，改为 `minmax(0, 1fr) auto` 紧凑自适应；压缩 `#subtitle-rail`、`.talk-orb`、`.subtitle-text`（空字幕 `:empty { display: none }`）与顶栏/边框留白，手机正常态隐藏装饰性 `.mood-chip` 彻底消除胶囊截断同时保持 V5 报错态零截断。
- `templates_src/kit.css`：全局瘦身 `.app`、`.top`、`.dock`（由 56–79px 压缩至 24–28px 单行）与 `.voice-cue`（「可语音问波波」胶囊由 44px 压缩至 26–28px 紧凑单行）。
- `templates_src/science_lab.src.html`：放宽 `.lab-shell` 至 1200px，`.lab-bar` 手机端单行不换行（86.1px → 28px），`phys-mode` 下消除重复 `.dock` 占位，全面放大 `.phys-prompt` / `.phys-choice` / `.pbtn` / `.phys-stage`，重绘 `air_convection` 热对流风箱 SVG 填满画布并放大文字与箭头。
- `templates_src/{idiom_vocab_arena,math_lab_g35,word_problem_atelier,reading_detective,poetry_garden,life_math_studio,sentence_builder}.src.html`：统一压缩底部操作栏为单行紧凑样式，防手机端「可语音问波波」换行挤占课程主体，并放宽 `idiom_vocab_arena` / `math_lab_g35` 主舞台尺寸。
- `templates/*.html`：经 `python tools/build_templates.py` 重新生成并与源码 100% 同步。
- `frontend_tests/conftest.py`、`frontend_tests/test_stage2_e2e.py`、`frontend_tests/test_goal960_voice_compact_and_subject_ratio_e2e.py`：升级全站布局占比契约（主舞台 80%–94%、底部语音字幕条 4%–14%），新增多视口/多模板布局占比回归测试与在线 DOM 反向变异击杀测试。

## 3. 改前 vs 改后实测对比（Playwright 真实浏览器）

| 场景（课程 / 视口 / 通话含字幕态） | 改前主体高度 (%) | 改后主体高度 (%) | 改前外层语音字幕区 (%) | 改后外层语音字幕区 (%) | 改前模板内语音条+dock | 改后模板内语音条+dock | 改前 SVG / 字号 | 改后 SVG / 字号 |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `phys-g3-thermal-05` 手机 390×844 | 337.6px (40.0%) | **639.4px (75.8%)** | 155.8px (18.5%) | **66.1px (7.8%)** | 86.1+78.8 = 164.9px | **28.0+0 = 28.0px** | 304×83.3px / 11.5px | **330×236.9px / 14.8px** |
| `phys-g3-thermal-05` 平板 768×1024 | 530.8px (51.8%) | **799.6px (78.1%)** | 189.6px (18.5%) | **56.0px (5.5%)** | 48.0+66.8 = 114.8px | **30.0+0 = 30.0px** | 663×172.0px / 11.5px | **688×333.3px / 17.0px** |
| `phys-g3-thermal-05` 桌面 1280×800 | 362.1px (45.3%) | **580.9px (72.6%)** | 145.9px (18.2%) | **60.0px (7.5%)** | 48.0+56.0 = 104.0px | **30.0+0 = 30.0px** | 530×296.5px / 12.0px | **681×502.7px / 15.0px** |
| `iva-g2-pinyin-01` 手机 390×844 | 481.7px (57.1%) | **660.9px (78.3%)** | 155.8px (18.5%) | **66.1px (7.8%)** | 44+58.5 = 102.5px | **26+24 = 50.0px** | 0 溢出 | **0 溢出** |
| `mlg-g3-frac-01` 手机 390×844 | 499.7px (59.2%) | **660.9px (78.3%)** | 155.8px (18.5%) | **66.1px (7.8%)** | 44换行+58.5 | **26单行+24** | 12.5px / 0 溢出 | **单行不换行 / 0 溢出** |

## 4. 回滚说明
本变更全量通过标准 Git PR 合入，如需回滚，执行 `git revert <merge_commit>` 并重新发布即可无损恢复，零数据库结构或数据变更。
