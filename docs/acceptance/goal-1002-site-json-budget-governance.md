# 目标 #1002 验收文档：site.json 预算治理与健康余量护栏

## 1. 验收基准对照
1. **System Prompt 预算**：三处 `system_prompt`（`site.json` `agent` / `site_agent` + `backend/app/tonglu.py`）字节级一致且 **≤ 3,400 字符**（实测 **2,988 / 4,000**，平台余量 **1,012 字 / 25.3%**），核心契约与历史单测 100% 保留。
2. **API 槽位预算**：`site.json` `api[]` 数量 **≤ 17 个**（实测 **16 / 20**，平台余量 **4 槽 / 20.0%**），4 组被合并旧路径在后端 100% 保留向后兼容，跨用户隔离与防注入校验通过。
3. **首屏与打包零退化**：`build_site_zip.py` + `verify_site_release.py` 零告警；首屏弱网外壳维持 **146.56 KB / 154 KB**，15 个按需懒加载模块零回流。
4. **收紧护栏与反向变异**：`tools/check_voice_wakeup_v5_guardrails.py`（V21）与 `tools/build_site_zip.py` 锁定 `3400 字` / `17 API` 及冗余 API 禁回流；3401 字、18 API 与回流冗余工具均触发红灯阻断，还原后全绿。
5. **全链路验证**：全量 `pytest`、全套静态守卫（E1~E10、V1~V22）、本地 Playwright 无头浏览器回归截图（首页 / 关卡 / 通关推荐 / 家长控制）及 GitHub Actions 全量 CI（pytest + 4 shard E2E + e2e-summary + build）全绿。

## 2. 一键验收命令
```bash
python tools/check_voice_wakeup_v5_guardrails.py --json
python tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:goal1002 --out /tmp/goal1002.zip
python tools/verify_site_release.py --zip /tmp/goal1002.zip
pytest backend/tests/test_goal1002_site_json_budget_governance.py backend/tests/test_goal999_voice_wakeup_guardrails_v5.py -v
```
