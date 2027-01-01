# 目标 #1157 验收文档：启蒙岛 AI 获取状态 / 注入 JS / 代操作站点侧修复与 CI 自动化保障

## 1. 验收范围与通过标准

1. **获取状态可靠紧凑**：
   - 5 类代表性 iframe 关卡（数学 `count_bond`、汉字 `hanzi_grade`、英语 `english_phonics_lab`、编程 `block_maze`、科学 `science_lab`）下，`GET /api/agent/state` 均 `<4096B`，准确同步当前 `stage`、`stage_context`、`interactive_actions` 与 `current_lesson_meta`；
   - 服务端 `StageHub` 滞留 `companion` 且存在 `probe-*` 死客户端时自动校准回活跃前端关卡；
   - `SupaiSiteSDK` `getState()`/`pushState` 保留有效 `q`/`btns`，`onDomSnapshot` 穿透沙箱返回真实控件与可见文本；
   - `reportUserAction` 首参字符串化绝不为 `"[object Object]"`，非按钮 `[data-testid]` 容器点击零污染。
2. **注入 JS（`stage_eval`）真生效有返回值**：
   - 裸表达式、多语句尾表达式、块级 `try { const v = await ... }`、循环引用与 DOM 对象返回均返回 `ok=true` 且非 `null`、零 `"[object Object]"`；
   - 写操作（`readonly=false`）产生真实 DOM/游戏副作用并经只读二次读取验证，`tainted_by_ai=true`；
   - 安全边界：`readonly=true` 拦截 DOM 写操作返回 `readonly_violation`。
3. **AI 代操作（`click_stage_action`）真成功**：
   - `open_lesson` 后 0ms 立即调用 `click_stage_action` 自动排队等 `iframeReady`，返回 `ok=true, ack=true`；
   - 5 类代表性关卡真实点击生效且干净会话 `tainted_by_ai=false`，杜绝假 `ack`；
   - `block_maze` 放置 12 块积木 + 6 关卡圆点后，状态接口与 `onDomSnapshot` 均保留 `run` 与 `pal-*`，并可真实点击 `run` 执行。
4. **安全边界与隐私保护**：
   - 打开家长锁后，`onDomSnapshot` 返回 `null`、`/api/agent/state` 脱敏 `interactive_actions=[]`；
   - 跨属主访问 `profile_id` 返回 `404`；
   - 保持 `sandbox="allow-scripts"` 与零 `new Function`/`eval`。
5. **CI 自动化回归与线上实测**：
   - 新增 `backend/tests/test_goal1157_ai_state_eval_interact.py` 与 `frontend_tests/test_goal1157_ai_state_eval_interact_e2e.py` 纳入 GitHub Actions 必填 CI 并全绿；
   - 完成 ≥2 项反向变异击杀（破坏代码后新测试真实标红）；
   - 合入 `master`、构建镜像并部署至 `https://kids-island.tonglu.ai/`，完成隔离临时档案真站实测（附 `/data/kids.db` 零污染证明与双视口脱敏截图）及 `#865` 活体探针 `scripts/site_voice_e2e_probe.py` 验证；
   - 明确区分依赖主平台 `#1067` 待部署生效的跨站端到端部分，并附主平台部署后一键复跑脚本。
