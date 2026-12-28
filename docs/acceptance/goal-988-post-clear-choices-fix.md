# 目标 #988 验收清单：通关后 3 选 1 推荐面板修复与全站模板统一覆盖

## 1. 验收范围
- 根因与历史版本溯源（`0a61982..HEAD`，明确说明引入 commit 与时间线）。
- `w08-coding-classify`（`classify_lab`）与 `w09-coding-loop`（`block_maze`）真实通关及 `frontend_eval` / `host_js_injected` 场景下稳定弹出 3 选 1 推荐面板（① 原游戏升级版 + ②③ 两个不同玩法游戏）。
- 语音助手切关跨关会话隔离：上一关触发 `frontend_eval` 后经 `/api/agent/navigate` 切入新关，新关会话干净重置、不串污、不吞星、不吞推荐面板。
- 全站所有 25 个游戏模板（23 个 `templates_src/*.src.html` + `sample_tap.html` + `stage_count.html`）与 HTML 沙箱（`kids-island:game_finished` / `game-sessions/finish`）统一覆盖并纳入 CI 静态/动态护栏。
- `GET /api/agent/state`（`get_stage_state`）与 `lesson.completed` / `game_finished` 推送携带 3 个推荐槽位，且遵守 #917 预算、#971 家长偏好与 #982 已玩/未玩防重过滤。
- 首页伴读态每日推荐区（「今日 3 关小探险：错题小怪兽 / 今日新发现 / 惊喜彩蛋」）：四视口（桌面 `1280×800`、iPad 横屏 `1024×768`、iPad 竖屏 `768×1024`、手机 `390×844`）冷启动可见可点；后端残留 `sleepy` 冷启动不覆写首页推荐、关闭休息层自动恢复首页推荐、`#btn-home` 返回首页并刷新后仍稳留首页推荐、`daily_quests.slots_json='[]'` 自动重建。
- 双视口（桌面 `1280×800`、iPad 横屏 `1024×768`、iPad 竖屏 `768×1024`）通关推荐面板真实浏览器截图验收，0 溢出、0 遮挡（含污点胶囊自动避让不重叠）、触控区 ≥ 48px、0 控制台/页面报错。
- 安全验证：防刷星安全阀（`js_injected` 仍为 0 星、`play_mode=demo` 不弹推荐）、跨 owner 越权拒绝、屏蔽类别不泄露、XSS 转义。

## 2. 自动化验证命令
```bash
/opt/supai-dev/bin/python -m pytest backend/tests/test_goal988_post_clear_choices_all_templates.py backend/tests/test_goal962_post_clear_next_choices.py backend/tests/test_goal714_star_incentives_and_memory.py -v
/opt/supai-dev/bin/python -m pytest frontend_tests/test_goal988_post_clear_choices_e2e.py frontend_tests/test_goal962_post_clear_next_choices_e2e.py frontend_tests/test_game_finish_notify_e2e.py -v
python3 tools/check_experience_quality_guardrails.py
python3 tools/check_experience_quality_v2_guardrails.py
python3 tools/check_voice_wakeup_guardrails.py --strict-no-debt
python3 tools/check_voice_wakeup_v3_guardrails.py
python3 tools/check_voice_wakeup_v4_guardrails.py
python3 tools/build_templates.py --check
python3 tools/e2e_shards.py --verify --total 4
```
