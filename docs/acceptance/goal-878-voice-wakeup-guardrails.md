# 目标 #878 验收标准：启蒙岛语音与唤醒防复发护栏

## 验收范围

1. **深度复盘与跨仓规范落盘**：
   - `docs/voice-wakeup-cross-repo-guide.md` 完整记录 `#707`、`#812`、`#837`、`#847` 的真实目标号、引入与修复 commit SHA、时间线、跨仓契约脱节根因、6 条硬契约与排障步骤；
   - `docs/deploy-testenv.md` 明确标注严禁对小小AI启蒙岛使用 `test.simishu.ai` 或调用 `acquire_test_env`。
2. **站点侧残留缺陷修复**：
   - `frontend/js/supai-sdk-bridge.js`：`init()` 共享 `_initPromise` 消除慢冷启动并发唤醒双开 WS 竞态；403 失败即时通知并停止健康轮询，恢复 200 自动清除残留 `permission-403`；`setVoiceEnabled(true)` 三条失败分支立即停止 `_healthTimer`。
   - `frontend/js/voice-call-client.js`：`SDK_CONNECTED_STATES` 与 `CONNECTED_VOICE_STATES` 完全一致（含 `user_speaking`/`user-speaking`）。
   - `frontend/js/audio.js`：移除重复死分支，`!platformTtsEnabled` 时 `speechSynthesis.onerror` 真实错误走 `_handleTtsUnavailable` 立即释麦并可见提示；`frontend/sw.js` 升级至 `kids-island-shell-v18`。
   - `tools/verify_site_release.py`：新增 `verify_live_site_snapshot()` 及 `--site-json` / `--scopes-json` / `--anon-http-status` 参数。
3. **高确定性自动化回归与安全门禁**：
   - 后端与静态契约守卫：`backend/tests/test_goal878_voice_wakeup_guardrails.py`（含全站 23 套模板 + `frontend/` 0 技术黑话、状态集合一致、升级版 `verify_site_release.py` 正反全测、文档守卫）；
   - 前端双视口 Playwright 契约测试：`frontend_tests/test_goal878_voice_wakeup_contract_e2e.py`（1024×768 & 390×844，含并发冷启动合并、`user_speaking` 打断零叠音、403/拒麦定时器回收与文字兜底、XSS 与令牌脱敏 0 泄露、Web Speech 报错可见提示，自动纳入 4 分片）；
   - 先红后绿 + 至少 1 项真实代码级反向变异击杀（FAILED → 还原 PASSED）。
4. **线上只读活体核查与红线遵守**：
   - 对 `https://kids-island.tonglu.ai/`（当前 v49）执行只读核查并通过 `tools/verify_site_release.py` 验证（4 权限、4 scopes、私有 302、`/data/kids.db` 完好），如实记录 `get_binding` 当前观测状态；
   - 严禁调用 `acquire_test_env` / 借用 `test.simishu.ai` / 重启同路主平台 / 在独立验收前自行合并 PR 或覆盖线上站。

## 自动化验证命令

- `python3 tools/build_templates.py --check`
- `python3 tools/e2e_shards.py --verify --total 4`
- `python3 -m pytest backend/tests/test_goal878_voice_wakeup_guardrails.py -v`
- `python3 -m pytest frontend_tests/test_goal878_voice_wakeup_contract_e2e.py -v`
- `python3 -m pytest backend/tests -q`
