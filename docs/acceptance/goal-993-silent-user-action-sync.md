# 目标 #993 验收文档：启蒙岛日常用户操作事件静默同步与免强制播报

## 验收范围与核对清单
1. **AC-1 全量日常操作与 18/20 条环形轨迹**：打开/关闭抽屉、进关、点击沙箱 iframe 选项、答错、结算、重玩、回首页等均有序记录在前端 `recentActions`（上限 18）与后端 `GET /api/agent/state`（上限 20），带紧凑 `page_context`。
2. **AC-2 开启通话静默同步不强制发声**：`voice_active=true` 时经 350ms 防抖合批静默同步给 SDK（`notifyAgent=false, silent=true`，标注 `【操作同步·静默可不说】`），0 本地多余 TTS 抢播，极简 Push 快照 ≤200 字符 / ≤380 字节且 0 黑名单噪音字段；兼容 `#990` 原生 `reportUserAction` 通道；点击「听提示」求助按钮时高语义直推给波波念出。
3. **AC-3 关闭通话严格 0 外发（`#972`）**：`voice_active=false` 时 SDK 外发为 0、网络层 `/_supai/agent/*` 为 0、后端 `TongluSiteProvider` HTTP 为 0，本地轨迹照常记录；重开通话后自动补发同步。
4. **AC-4 提示词成对写透聊天不可见与操作沉默**：`site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py` 三处 `system_prompt` 字节一致且 ≤4000 字符，两处 `state_summary_hint` 一致且 ≤500 字符，通过 `build_site_zip` 与 `verify_site_release` 硬守卫。
5. **AC-5 安全与隐私脱敏**：家长锁脱敏为 `parent_private` 零算术题泄露，盲听防泄题，Token/Cookie/Bearer 凭据剥离或 `[REDACTED]`，跨用户访问严格 404。
6. **AC-6 回归与门禁全绿**：5 项静态门禁、`build_templates --check`、`e2e_shards --verify`、全量后端 pytest 与云端分片 E2E 全绿。

## 对应自动化测试
- 后端与契约单测：`backend/tests/test_goal993_silent_user_action_sync.py`
- 前端双视口 Playwright E2E：`frontend_tests/test_goal993_silent_user_action_sync_e2e.py`
- 回归守卫：`test_goal917_*`、`test_goal972_*` 及 5 项静态门禁脚本。
