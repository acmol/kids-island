# 验收标准：目标 #720 启蒙岛急修、下线旧课/能量关与契约轮询治理

## 验收项清单
1. **连错绝不自动切关（P0）**
   - `director` 模式下连续发送 `stage.wrong`（`consecutive_wrong=2/3/5/10`），后端仅返回温和不打断的 `subtitle.speak` + `stage.act`，0 条 `stage.show`；
   - Playwright 实测在 `maze-stage-6` 连错 5 次，舞台 `token` 与 `lesson_id` 保持不变。
2. **旧版「汉字找朋友」彻底下线（P0）**
   - `courses/` 全仓扫描、`/api/courses/island/catalog`、`/api/agent/lessons` 与前端选课抽屉中 0 个 `island-hanzi*` 或“汉字找朋友”；
   - SQLite 既有历史 `results` / `known_hanzi` / `profiles.stars` 完好无损不报错。
3. **全部魔法能量/吹气/大声喊声控能量关清零（P0）**
   - 全仓扫描所有课程包，0 个 `speak-energy*`、0 个 `type="energy"` 回合、0 个吹气/能量条关卡；
   - 保留 `speak-word-01~05`、`speak-mix-01`、`speak-mix-04` 全部 7 关纯开口念字词/口算关；
   - `POST /api/courses/dynamic/lessons` 拒绝新建含 `energy` 回合或已下线前缀关卡（返回 422）。
4. **`stage.show(kind="html")` 零语音断连回归（P0）**
   - 模拟 `SupaiSiteSDK` 语音通话活跃态下连续 3 次执行 `stage.show(kind="html")`，`stopVoice` = 0、`destroy` = 0、`beforeunload`/`pagehide` 未触发、`voiceActive` 保持 `true`。
5. **`open_lesson` 切关同步与精准记账（P0）**
   - 从 `speak-word-02` 经 `open_lesson(lesson_id="speak-word-03")` 切到第 3 关后，状态快照 `lesson_id === "speak-word-03"`、`lesson_title` 为第 3 关标题，通关结算 SQLite `results` 精准落到 `speak-word-03`。
6. **`add_level` 契约（P1 #712 N-03）**
   - 经 SDK 调用 `add_level`（显式 `lesson_id` + `navigate_now`，及旧别名 `open_now` + 缺省 `lesson_id`）均返回 201 成功创建并导航，不再 422。
7. **`navigate_stage` 路由与错误透传（P1 #712 N-04）**
   - `kind="template", template="counting"` 返回 422 与 `available_templates` 清单，舞台不静默回退 `companion/default`；
   - 合法 `template="count_bond"` 与 `query="迷宫"` 精准切到对应课程；无法匹配的 `query` 返回 404。
8. **字幕 `[say]` 防御清洗（P1 #712 N-10）**
   - `onTranscript`、`onAgentSay`、`subtitle.speak`、`toast` 与状态快照均自动剥离 `[say]` / `【say】` 前缀。
9. **收敛 600ms 轮询风暴（P1 #712 N-08）**
   - SSE 连通后 3.5s 内 `/stage/events` 请求次数 = 0；
   - SSE 阻断降级时 5.5s 内退避至 1–2 次（3–5s 间隔）；状态上报去重计数 `stateReportDeduped >= 1`。
10. **线上发布与核验**
    - CI 全部检查绿灯合入 `master`，`full` 模式发布 `https://kids-island.tonglu.ai/`，`/healthz` 返回 200、`#699` 权限与 `/data/kids.db` 保留，线上真实页面核验并截图。
