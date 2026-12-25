# 验收清单：启蒙岛交互防哑火与可观测加固（目标 #863）

## 1. 验收项与自动化覆盖

1. **全站面向用户文案零技术黑话**
   - 核对 `frontend/` 与 `templates_src/`/`templates/` 中已彻底清除「智能语音协调中」「协调中」「同路平台 SDK」「Permissions-Policy」「HTTP 403」「0帧」「待平台 #699」「音频引擎」等技术黑话；
   - 自动化守卫：`backend/tests/test_goal863_no_jargon_and_manifest_guard.py::test_goal863_no_technical_jargon_in_user_facing_frontend_and_templates`。
2. **实时可见状态条、音量波纹、双人字幕回显与人话诊断面板**
   - 正常唤醒态：`#audio-status` 显示「正在听你说话」/「正在听你说」，`#assistant-status-label` 显示「小助手在线」，`#mic-level-meter` 随声音电平实时跳动，用户识别字显示在 `#user-echo-chip`、助手回复显示在 `#subtitle-text`；
   - 点击状态胶囊展开 `#assistant-diag-panel`，显示大白话状态、排查建议、音量条、双人回显、最近事件记录与「重新叫醒小助手」「打字和波波说」大按钮（≥48px 触控热区）。
3. **打开即玩（非阻塞预热）与一键重试**
   - 模拟助手冷启动耗时 4.5 秒时，首屏 <2 秒内隐藏遮罩并可立即点击「选课」打开课程列表；
   - 唤醒失败时明确展示可重连状态，点击「点我重试」或诊断面板「重新叫醒小助手」可成功恢复在线。
4. **WS / 麦克风权限失败大白话报错**
   - 权限被拒或建连失败时顶部按钮绝不亮绿灯（`aria-pressed="false"`），状态条与诊断面板用大白话提示原因与重试方法，页面零技术黑话。
5. **永不哑火的文字 + 高频快捷兜底**
   - 点击右下角按钮可随时打字或点「换一关」「读一遍」「给我提示」「重新叫醒小助手」；
   - 助手未唤醒时发文字立即回显并自动触发后台唤醒，同时上报后端 `/api/profiles/{pid}/events`。
6. **防丢权、模板一致性、安全与性能守卫**
   - `tools/build_templates.py --check` 通过；
   - `tools/verify_site_release.py --zip` 通过，`site.json` 4 项 `permissions` + 4 项 `platform_scopes` 零丢失，`len(system_prompt) <= 4000` 且三处字节一致；
   - XSS 负载 0 执行，Bearer / x-supai-token / supai_session / 后端 secret 0 泄露；
   - 1 Mbps 首屏传输预算 < 160 KB、0 非首屏字体偷跑、0 console error / 0 pageerror / 0 5xx / 0 横向溢出。

## 2. 自动化回归命令

```bash
python3 tools/build_templates.py --check
pytest -v backend/tests/test_goal863_no_jargon_and_manifest_guard.py backend/tests/test_goal837_release_manifest_guard.py
pytest -v frontend_tests/test_goal863_anti_stall_and_status_e2e.py frontend_tests/test_lazy_loading_1mbps_e2e.py frontend_tests/test_stage6_polish_e2e.py
```

## 3. 线上故障诊断速查

- 若再出现“说话没反应/未唤醒”：
  1. 引导用户点击底部状态胶囊展开人话自检卡片，查看顶部状态、麦克风音量条与最近记录；
  2. 在浏览器控制台过滤 `[kids-island][assistant-diag]` 与 `[kids-island][voice-diag]`，或检查 `window.__kidsIsland.getState().assistantStatus` 与 `voiceDiag`（均已自动脱敏，不含密钥与令牌）。
