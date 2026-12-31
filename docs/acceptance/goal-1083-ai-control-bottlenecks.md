# 目标 #1083 验收文档：修复启蒙岛 #1070 实测暴露的 5 项 AI 操控卡点

## 1. 用户原话与权威来源
- 来源：2026-12-30 16:33 UTC / 2026-12-31 00:33 CST，主控 Task #17 属主补充语音原话（承接目标 #1070）
  1. 「然后确保所有的关卡都可以通过。」
  2. 「如果通过不了的这些记下来，然后你看看该怎么去修复。」

## 2. 5 项修复内容与改动清单
1. **P0-1（批量顺序点击 + `compact=true` <900B 极简回包）**
   - `backend/app/stage.py`、`backend/app/agent_bridge.py`、`backend/app/main.py`、`frontend/js/voice-stage-bridge.js`、`site.json`：
     - `POST /api/agent/stage/interact` 新增 `actions[]`（最多 20 步，支持对象或字符串简称）、`step_delay_ms`（0~1000ms，默认 120ms）、`stop_on_error`、`stop_on_clear` 与 `compact` 参数，100% 向后兼容单步入参；
     - `_compact_interact_response` 经 UTF-8 字节硬预算逐级裁剪，严格保证单次回包 JSON `< 900` 字节，彻底规避 MCP >1KB 落盘。
2. **P0-2（未连麦态纯文字操控不再静默吞指令）**
   - `frontend/app.js`、`frontend/js/supai-sdk-bridge.js`、`backend/app/main.py`：
     - 区分显式关麦（`isInteractBlocked = () => isVoiceCallExplicitlyOff()`）与托管源未连麦态纯文字互动；
     - `frontend/state` 同步透传 `voice_explicit_off`，且在任何拦截分支立即向 `/api/profiles/{pid}/frontend/interact/result` 发送结构化失败回执，彻底消除 3–5 秒超时黑洞，同时 100% 保留 #1010 显式关麦硬门禁与 V6 AST 门禁。
3. **P0-3（`idiom_vocab_arena`、`sample_tap` 点击后 `next_actions` 零滞后）**
   - `templates_src/kit.js`、`templates_src/idiom_vocab_arena.src.html`、`frontend/js/voice-stage-bridge.js`：
     - `kit.js` 新增过渡态感知（`markTransition`/`endTransition`）+ DOM 变化与稳定观察 + 通关即返，替代写死 110ms 抢拍；
     - `idiom_vocab_arena.src.html` 在 7 处延迟重绘窗口标记过渡态并在重绘后立即解除；
     - `voice-stage-bridge.js` 的非 Kit 模板（如 `sample_tap.html`）fallback 点击后重新扫描最新按钮与上下文并同步发送 `stage.actions_sync` 与 `stage.interact_result.next_actions`。
4. **P1-6（非闯关媒体页完成出口 + `list_lessons` `query`/`template` 参数）**
   - `frontend/js/stage-media.js`、`frontend/js/stage.js`、`frontend/app.js`、`frontend/js/voice-stage-bridge.js`、`frontend/styles.css`：
     - 为 `image`、`video`（含加载失败 fallback 卡）与课程态 `companion`（如 `island-bobo`，不影响首页）补齐显式完成按钮 `data-testid="stage-media-complete"`，同步暴露 `shell:media_complete` 至 `get_stage_state.interactive_actions` 并触发标准 `lesson.result` 通关结算；
     - `backend/app/main.py` `/api/agent/lessons` 与 `site.json` `list_lessons` 同时支持 `query`（等价 `q`）及 `template` 参数。
5. **P2-7（`site.json` 边界提示词防误拒）**
   - `site.json`、`backend/app/tonglu.py`：三处 `system_prompt` 保持字节级一致且长度 3185/3400（<= 3250 零告警预算），明确站内陪玩/教过关/代点或“测试/试试这关”属正常玩学须热情配合勿误拒，同时完整保留站外事务拒答、防冒充站长与防误发布红线。

## 3. 自动化回归与安全验证
- 后端专项：`backend/tests/test_goal1083_ai_control_bottlenecks.py`（覆盖 P0-1 批量/极限载荷 <900B/向后兼容/422 校验/跨 owner 404 越权、P0-2 显式关麦 409 vs 未显式关麦 200、P1-6 `query`/`template`、P2-7 三处一致与零告警预算及发布包守卫）。
- 前端 Playwright E2E：`frontend_tests/test_goal1083_ai_control_bottlenecks_e2e.py`（覆盖 `idiom_vocab_arena` 零滞后、`sample_tap` 批量极简一轮通关、`image/video/companion` 桌面 1280×800 与手机窄屏 352×626 零溢出完成出口、托管源 `kids-hosted.test` 未连麦纯文字毫秒点击与被动切屏仍拦截）。
- 全量静态门禁：11 项体验质量/语音唤醒/预算门禁与 `build_templates.py --check` / `build_frontend.py --check` / `verify_site_release.py` / `e2e_shards.py --verify --total 4` 全部零违例通过。
