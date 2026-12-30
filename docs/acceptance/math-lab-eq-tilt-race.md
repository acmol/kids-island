# 等式代数天平 420ms 复平定时回调竞态修复验收文档（目标 #1039）

## 1. 验收范围
- `templates_src/math_lab_g35.src.html` 及编译产物 `templates/math_lab_g35.html`
- `frontend_tests/test_math_lab_g35_e2e.py` 新增回归测试与既有 3 项测试
- `backend/tests/test_math_lab_g35.py` 新增契约测试与全量后端护栏

## 2. 自动化验收条目
1. **产物一致性与静态护栏**：
   - `python tools/build_templates.py --check` 与 `python tools/build_frontend.py --check` 全部通过；
   - 后端全量单测（含 `test_math_lab_g35.py`、V25 E2E wait 治理与全部经验/语音/窄屏护栏）全绿。
2. **先红后绿与稳定性实测**：
   - 修复前：在 `master@8f6cef82` 上新增回归测试必红（`stillConnected: False, sameNode: False`），且确定性复现真实用户点击被吞及与 CI Run `#52662305674` 一字不差的 `Element is not attached to the DOM` 报错；
   - 修复后：`frontend_tests/test_math_lab_g35_e2e.py` 连续多轮重复执行 100% 全绿，脱敏截图无排版溢出；
   - 反向变异：临时还原 `Kit.later(function () { redrawEq(0); }, 420);` 并重新编译模板后，新增 E2E 回归测试与后端契约测试均准确变红击杀。
3. **云端 CI 与合入边界**：
   - PR 触发的 `backend-tests`、`frontend-tests`（4 个 shard + `e2e-summary`）全部绿灯且 `mergeable_state=clean`；
   - 遵循任务约束：暂不自行合并 PR、不自行覆盖线上站，待独立验收通过后再按项目授权合并并视需发布。
