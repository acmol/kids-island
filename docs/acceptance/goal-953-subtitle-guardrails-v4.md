# 目标 #953 验收标准：启蒙岛语音与字幕双通道四期防复发护栏与主干 E2E 红灯根治

## 验收项清单
1. **三期盲区复盘与全仓审计**：
   - `docs/history/goal-953-subtitle-guardrails-v4/design.md` 与 `docs/voice-wakeup-cross-repo-guide.md` 第十章完整记录 `#878/#944/#949` 漏出 `#950` 的根因、全仓字幕 DOM 审计结果及 PR `#74` 之后封堵的 3 处 `agentSayOnly` 真相源边缘漏洞（`source` 防污染、`clearSubtitle` 清 `last` 与 `replay` 守卫、`assistantEcho` 同步清理）。
2. **主干 E2E 红灯根治**：
   - `frontend_tests/test_goal949_voice_wakeup_contract_v3_e2e.py:174`（`assert 3 == 2`）及 207 行并发竞态定位到精确引入 commit（`53564f1`）与后台 `app.js` 并发堆栈，通过同源空白宿主与按实例追踪 `FakeWS` 根治（零删断言），本地连续实测 ≥15 次 100% 通过。
3. **四期静态守卫（V13~V17）与反向变异击杀**：
   - `python tools/check_voice_wakeup_v4_guardrails.py` 实仓 0 阻塞且接入 `.github/workflows/backend-tests.yml`；
   - `backend/tests/test_goal953_subtitle_guardrails_v4.py` 覆盖 V13~V17 全部规则的反向变异击杀，验证移除防线或新增直写字幕 DOM 入口立即变红拦截。
4. **双视口浏览器行为回归与安全验证**：
   - `frontend_tests/test_goal953_subtitle_source_and_replay_v4_e2e.py` 在桌面（1280×800）与手机（390×844）双视口下全部通过，验证 3 处边缘漏洞已彻底封堵、0 XSS、0 凭据泄露、0 黑话、0 横向溢出，并保留脱敏截图。
5. **首屏预算与全量 CI**：
   - `tools/check_voice_wakeup_guardrails.py --strict-no-debt`、`tools/check_voice_wakeup_v3_guardrails.py`（静态壳 `< 154 KB`）、`tools/check_voice_wakeup_v4_guardrails.py` 与 GitHub Actions 全量检查（`backend-tests` + `frontend-tests` `e2e shard 1~4` + `e2e-summary` + `image`）全绿且 PR `mergeable_state=clean`。
