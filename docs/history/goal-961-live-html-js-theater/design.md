# 目标 #961 设计与根因复盘：打通启蒙岛助手「现场看/改 HTML 与 JS」链路、补齐提示词与防误发布红线并升级剧场激光炮

## 1. 背景与原始诉求（2026-12-27）
在小小AI启蒙岛正式站（v62，`https://kids-island.tonglu.ai/`）的 `w04-story-ai`「海底寻宝小潜艇」中，孩子向站点助手（Task #2100）提出“给船加装激光炮”“用激光炮击碎发光宝箱”等模板外创意时，助手只做了口头播报，画面没有任何变化，甚至一度去查阅 `publish_site` / `build_site_zip` 文档。

## 2. 四重根因
1. **改画 API 被 `needs_approval=true` 阻塞并被打包过滤**：`site.json` 中 `stage_command`、`remix_lesson`、`push_stage_command`、`create_dynamic_lesson`、`request_agent_screenshot` 标了 `needs_approval: true`，被 `tools/build_site_zip.py` 默认 `safe_api_only=True` 过滤，导致线上仅有 13 个接口，调 `stage_command` 返回 404；同时 `site.json` 与 `build_site_zip.py` 漏写同路平台解析的 `summary`（≤300 字）与 `input_schema`。
2. **沙箱看/改 HTML & JS 接口未暴露给站点助手**：后端已有 `/api/profiles/{pid}/frontend/eval` 及前端 `stage.js` 沙箱执行链路，但因路径含 `{pid}` 违反平台 `_API_PATH` 规范而未声明进 `site.json`，且前端 SDK 动作未暴露 `stage_eval`。
3. **系统提示词缺 SOP 与防误发布红线**：`site.json` 与 `backend/app/tonglu.py` 缺少“何时及如何先看舞台 DOM 再注入 JS/SVG 增量改画、必验 `ack:true`、严禁画面没变嘴上说变了、严禁调 `publish_site`/`save_site`/`build_site_zip`”的清晰指引。
4. **`ai_theater` 能力与动态改画锚点缺口**：原模板仅 6 个固定道具，无潜艇激光炮与击碎发光宝箱效果，也缺少面向 `stage.eval` 的命名 SVG 挂载层。

## 3. 解决方案与设计取舍
1. **免路径参数沙箱看/改接口 + 同步短等待直返 `ack`**：
   - 在 `backend/app/main.py` 新增 `POST /api/agent/frontend/eval`（自动解析活跃档案 `pid`，支持 `wait_ms` 默认 2000ms、上限 5000ms 异步轮询等待前端回传 `stage.eval_result`，一次调用即可直接拿到 `ok`/`ack`/`result`）、`GET /api/agent/frontend/eval`、`GET /api/agent/screenshot`；原 `/api/profiles/{pid}/frontend/eval` 保持 100% 兼容并支持可选 `wait_ms`。
   - **安全取舍**：所有 `stage.eval`（含查看 DOM）一律在 `sandbox="allow-scripts"` 隔离 iframe 内执行（严禁 `allow-same-origin`），一律自动触发 `mark_session_taint(taint_reason="sandbox_js_injected")` 默认清零安全阀，杜绝借“只读模式”绕过防作弊清分。
   - 前端 `supai-sdk-bridge.js` 与 `app.js` 同步注册 `stage_eval`（别名 `frontend_eval`）动作，经 `site_agent_control(kind="action")` 亦可同步返回沙箱执行 `ack` 与 `result`。
2. **开放 `site.json` 21 个免审批接口并补齐平台 `summary` 与 `input_schema`**：
   - 开放上述 5 个改画/截图接口及 3 个新免路径参数接口（共 21 个接口均 `needs_approval: false`）；
   - `tools/build_site_zip.py` 输出平台读取的 `summary`（≤300 字）与 `input_schema`（≤4096 字节），并在 `validate_release_manifest()` 中强制守卫 `frontend_eval`、`stage_command`、`remix_lesson`、`request_agent_screenshot` 不可缺失或被 `needs_approval: true` 阻塞。
3. **升级三处字节一致的 `system_prompt`（3633 / 4000 字符）与 `state_summary_hint`**：
   - 精炼冗余措辞，在总纲第一条后置顶「防误发布红线」与「核心能力·现场看和改 HTML/JS 与游戏内容」（触发时机、3 段可照抄最小示例、`ack:true` 强制核验、防清分说明），同时 100% 保留全部既有测试断言与 V1~V17 守卫条款。
4. **升级 `ai_theater` 剧场与 `w04-story-ai`**：
   - 新增激光炮挂载组件 `#th-laser-cannon`（挂载于跟随潜艇移动的 `#th-veh-attachments`）、发光宝箱光晕 `#th-chest-glow`、高能双层激光束 `#th-laser-beam`（位于 `#th-fx-layer`）与宝箱碎裂/散落发光宝藏持久态 `#th-chest-smashed`；
   - 新增顶层自定义注入锚点 `#th-custom-layer` 与 `window.TheaterStage` 调试/操控接口，同步支持语音、按钮与 `stage.act`（`mount_laser`、`fire_laser`、`apply_story_beat(effect="laser_smash")`）。
