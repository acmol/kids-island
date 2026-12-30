# 目标 #1061 验收标准与测试矩阵

## 1. 自动化验收清单
- 后端与源码契约：`backend/tests/test_goal1061_subtitle_clear_and_touch_layout.py`（4 项用例）
- 真浏览器 Playwright E2E：`frontend_tests/test_goal1061_f3_subtitle_f5_touch_e2e.py`（4 项用例，覆盖 F3 切关字幕清零+XSS 安全、F5 三模板×三视口触控尺寸与留白比例；严格遵守 `#1018` V25 零 `wait_for_timeout` / `time.sleep`）
- 既有回归：全量 `backend/tests`、13 项静态质量与语音防复发门禁、`test_goal1037`、`test_goal1046`、`test_poetry_garden_e2e`、`test_goal700_science_and_ai_theater` 与 CI 全 4 分片 E2E

## 2. 正式站实测与安全校验清单（`https://kids-island.tonglu.ai/`）
1. 编程迷宫（`island-tpl-maze`）→ 古诗《咏鹅》（`pg-g1-poem-01`）→ 返回首页大厅，底栏 `#subtitle-text` 与后端 `/api/profiles/{pid}/stage/state` 均无「拼一拼积木」残留，附改前（v98）与改后实拍对比图。
2. 英语（`en-k34-rhyme-animals`）、拼音（`pinyin-s1-aoe`）、科学（`island-lab-rain`）在 `1024×768`、`390×844`、`352×626` 三视口下核心交互按钮 `getBoundingClientRect().height >= 44px`，竖屏底部留白大幅压缩，零横向溢出、零按钮裁切、零遮挡底栏/保分角标。
3. 安全与零污染：匿名 `/` 与 `/healthz` 双 302、容器 `/healthz` 200、`tools/verify_site_release.py` 全绿（4 权限 + 4 `platform_scopes` + `has_agent=true` + `Permissions-Policy: microphone=(self)`）、隔离临时档删除后 `/data/kids.db` 前后全表零污染。
