# 目标 #1047 验收清单：清零启蒙岛 #1046 守卫（V27~V30 / E15~E17）历史棘轮债务并锁定硬门禁

## 验收环境
- **本地验证**：真实 FastAPI + SQLite + Playwright Chromium（`352×626` / `390×844` / `1024×768`）
- **云端 CI**：`acmol/kids-island` GitHub Actions（`pytest` + `e2e (shard 1..4/4)` + `e2e-summary` 6/6 必填全绿）
- **线上正式/测试站**：`https://kids-island.tonglu.ai/`（`site_id: c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，保持私有访问与 `KIDS_DB=/data/kids.db`，严禁借用 `test.simishu.ai`）

## 验收项
1. `python tools/check_experience_quality_v4_guardrails.py --strict-no-debt` 退出码 0（`blocking=0, tracked_debt=0, retired_debt=0`），`tools/experience_quality_v4_baseline.json` `debts` 为 `{}`。
2. `python tools/check_voice_wakeup_v7_guardrails.py --strict-no-debt` 退出码 0（`blocking=0, tracked_debt=0, retired_debt=0`），`tools/voice_wakeup_v7_baseline.json` `debts` 为 `{}`。
3. `.github/workflows/backend-tests.yml` 已将 V7 与 E4 守卫升级为 `--strict-no-debt`，且 `V30` / `E17` 拦截移除 `--strict-no-debt` 的回退。
4. `tools/experience_quality_baseline.json` 已清零 7 项已退役债务（`E2`/`E3`/`E4`/`E5`/`E6` 及 `E1:template` 严格 0 容忍），`python tools/check_experience_quality_guardrails.py` 输出 `retired_debt=0, tracked_debt=5`。
5. `/api/agent/navigate` 真实路由：`query="数学"` / `"数学游戏"` → `count_bond`、`query="语文"` / `"语文游戏"` → `hanzi_magic`，同时 `"生活数学"` → `life_math_studio`、`"古诗"` → `poetry_garden` 等零回归。
6. 反向变异击杀全覆盖：`V27` / `V28` / `V29` / `V30` / `E15` / `E16` / `E17` 及 `E2`~`E6` 在人为破坏后均真实红灯拦截，恢复后全绿。
7. 正式站发布后验证：`verify_site_release.py` 通过、`get_site` 4 项权限 + 4 项作用域 + 站点助手配置零丢失、`/healthz` 200、线上 `/api/agent/navigate` 实测通过、`#865` `site_voice_e2e_probe.py` 活体实证通过、`/data/kids.db` 档案零污染。
