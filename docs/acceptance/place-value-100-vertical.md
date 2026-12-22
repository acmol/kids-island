# 100 以内数感进退位与竖式小棒工坊（#795）验收手册

## 一、自动化验收命令
```bash
# 1. 模板源码与产物一致性检查
python3 tools/build_templates.py --check

# 2. 全站 Meta 完整性与权威知识点覆盖度检查（验证 math.add_sub_within_100 已覆盖）
python3 tools/check_knowledge_coverage.py

# 3. 新增专项后端单测 + 全量后端 pytest
python3 -m pytest backend/tests/test_place_value_100.py -v
python3 -m pytest backend/tests -v

# 4. Playwright 真浏览器多视口端到端实测（含既有 28 关无回归）
KIDS_SHOTS_DIR=artifacts/goal795 python3 -m pytest \
  frontend_tests/test_place_value_100_e2e.py \
  frontend_tests/test_arithmetic_games.py -v
```

## 二、核心验收核对项
1. **向后兼容**：既有 37+ 节 `count_bond` 关卡（含 `arithmetic.json` 6 周 28 关）100% 通过新版 Schema 与 E2E 无回归；
2. **分级关卡包**：`courses/island/weeks/place_value_100.json`（Week 17–20，14 节 `pv100-*` 关卡）全部通过 `#735` Meta 校验，全站 `math.add_sub_within_100` 缺口归零，竖式谜穷举验证严格唯一解；
3. **小棒与竖式实时联动**：
   - 位值工坊未满十捆绑提交被拒并温和引导，捆绑后十位+1、个位-10；
   - 两位数进位加点击「凑十捆一捆」同步点亮竖式进位小 `1`（`carry-mark[data-active="1"]`），忘加进位错答精准归因 `forgot_carry` 并进错题本；
   - 两位数退位减（含整十退位 `70 - 36`）点击「拆一捆借十」同步点亮退位借位点（`borrow-dot[data-active="1"]`）；
   - 两步连算（`chain`）与趣味竖式谜（`mystery`）可完整通关并触发 `#713` 主动通知与 `#714` 星星记分；
4. **多视口响应式与安全**：iPad 横屏 `1024×768`、iPad 竖屏 `768×1024`、手机窄屏 `390×844` 零溢出、零遮挡、0 console error、0 pageerror、0 5xx；XSS 注入纯文本渲染不执行，`/courses/island/weeks/place_value_100.json` 静态直访返回 404。
