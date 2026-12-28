# 目标 #1002：治理启蒙岛 site.json 预算告急与健康余量护栏设计

## 1. 背景与治理目标
在目标 #999（`master@7a7d81ea` / 现网 v76）的五期预算体检中，`site.json` 两项平台硬配额已达临界/满额状态：
- `agent.system_prompt`：**3,966 / 4,000 字符（99.15%）**，仅剩 34 字符；
- `agent.api[]`：**20 / 20 个（100.0%）**，零余量。

本次治理目标：
1. 将三处 `system_prompt`（`site.json` `agent.system_prompt`、`site_agent.system_prompt`、`backend/app/tonglu.py` `SITE_AGENT_SYSTEM_PROMPT`）无损压缩至 **≤ 3,400 字符**（实测 **2,988 字符**，平台余量 **1,012 字 / 25.3%**）；
2. 将 `site.json` `api[]` 兼容合并精简至 **≤ 17 个**（实测 **16 个**，平台余量 **4 槽 / 20.0%**），后端 100% 保留所有旧 HTTP 路径向后兼容；
3. 首屏静态外壳（146.56 KB / 154 KB）与 15 个按需懒加载模块零退化；
4. 收紧 `V21` 静态守卫（`tools/check_voice_wakeup_v5_guardrails.py`）与发布包校验（`tools/build_site_zip.py`），将健康预算硬上限（`3,400 字` / `17 API`）及已合并冗余 API 禁回流规则锁定进 CI，并通过反向变异验证。

## 2. 治理明细

### 2.1 `agent.system_prompt` 无损压缩对比（3,966 → 2,988 字，节省 978 字 / -24.7%）
- 消除“三层工具分工”与“现场看/改 HTML/JS”两段对 `site_agent_control(kind='action',action='stage_eval',...)`、`site_agent_get_state`、`site_agent_inject_js`、`stage_command`/`remix_lesson` 的重复表述与重复示例；
- 消除【一、上下文与按需工具】对全站工具名与极简指针字段的重复罗列（完整字段字典已在 `state_summary_hint` 中声明）；
- 压缩赘语与冗余括号修饰，同时 **100% 保留**：
  - 总纲职责边界、防冒充（`viewer_is_site_owner_or_admin === true`）、防误发布红线（禁调 `publish_site/save_site/build_site_zip`）；
  - 纯语音三层分工（`get_stage_state`/`click_stage_action`/`stage_eval`）、只读零污染与写操作清零、`ack:true` 核验；
  - 静默操作同步边界、`[say]` 唯一可见通道、禁调 `subtitle.speak`、`localSpeech` 防抢话、`speak_quest` 仅未命中/求助教读；
  - 家长学习方向（`learning_preferences`/`prioritized`/`blocked`）、选课防重（`play_status`）与通关三关推荐（`post_clear_choices`）；
  - 双 ack 逐字原话（`award_stars`、`keep_score_after_js_inject`）、星星激励限额与演示模式；
  - 全部 13 个教学模板联动指引及 `ai_theater` 改画锚点与儿童温暖童趣语调。

### 2.2 `site.json` `api[]` 兼容合并清单（20 → 16 个，释放 4 槽 / -20.0%）

| 移除的冗余 `site.json` 工具 | 旧后端路径（100% 保留兼容） | 合并目标工具 | 兼容实现与收益 |
|---|---|---|---|
| `navigate_lesson` | `POST /api/stage/navigate` | `navigate_stage` (`POST /api/agent/navigate`) | `agent_navigate` 内部直调 `navigate()`，严格超集且 `profile_id` 可选；schema 补充 `kind`/`scene` |
| `push_stage_command` | `POST /api/stage/command` | `stage_command` (`POST /api/agent/command`) | `agent_command` 支持单条 `command` 与批量 `commands`、可选 `profile_id`、沙箱校验与 `ack:true`；顺手消除原 `push_stage_command` schema 字段错配隐患 |
| `get_knowledge_catalog` | `GET /api/knowledge/catalog` | `get_knowledge_coverage` (`GET /api/knowledge/coverage`) | 新增向后兼容查询参数 `view=coverage\|catalog`（默认 `coverage`）与 `stage_group`，`view=catalog` 复用 `knowledge_catalog()` |
| `get_agent_screenshot` | `GET /api/agent/screenshot` | `request_agent_screenshot` (`POST /api/agent/screenshot`) | `BridgeScreenshotRequestBody` 新增可选 `action=request\|latest`（默认 `request`）与 `request_id`，`action=latest` 复用 `agent_get_screenshot()`（保留完整跨用户隔离） |

## 3. 健康预算护栏锁定（CI 硬门禁）
1. `tools/check_voice_wakeup_v5_guardrails.py`（V21）：
   - `SYSTEM_PROMPT_HARD_LIMIT = 3400`（预警线 `3250`，平台硬配额 `4000`）；
   - `API_COUNT_HARD_LIMIT = 17`（预警线 `17`，平台硬配额 `20`）；
   - 阻断已合并冗余工具回流 `site.json`（`V21:merged_redundant_api_backflow:<name>`）；
2. `tools/build_site_zip.py`（`validate_release_manifest`）：
   - 同步将发布打包校验上限收紧至 `3400 字` / `17 API`，并禁止 6 个已废弃/已合并冗余工具回流；
3. `backend/tests/test_goal1002_site_json_budget_governance.py`：
   - 锁定健康预算、4 组兼容合并真实端点与安全隔离、以及 3401 字 / 18 API / 冗余工具回流反向变异验证。
