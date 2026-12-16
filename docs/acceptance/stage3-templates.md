# 阶段 3 验收对照（目标 #648）

运行：`TMPDIR=/dev/shm/kt KIDS_SHOTS_DIR=artifacts/local python -m pytest frontend_tests/test_stage3_templates.py -q`（SQLite 在网络盘上会卡，TMPDIR 请用本地盘）；`python tools/build_templates.py --check`。

| 验收项 | 实现 | 证据 |
|---|---|---|
| 6 个独立自包含模板 | `templates/*.html`，无外链 | `test_templates_are_self_contained`：无 `src=`/`href=` 外链 |
| 严格 Schema + 多主题样例 | `templates/schemas/` | `test_schema_valid_and_examples_pass + test_schema_rejects_bad_args`：Draft2020-12 校验、样例通过、多余字段被拒 |
| 不写死年龄/题目 | 每模板 ≥2 组不同主题 | `test_second_example_renders_without_errors` |
| 绘本游戏手感，iPad 横屏 1024×768 | 共用 kit 样式 | test_direct_playthrough_ipad_landscape 截图 `s3-<id>-*.png` |
| `stage.act` 分步演示 | count_bond `highlight_steps` | `test_stage_act_demo_steps` |
| 主舞台内玩通并落库 | 课程包 week 2 | `test_playthrough_inside_stage2_main_stage`：results/stars/wrong_count 直查 SQLite |
| 测试环境实测 | 见交付报告 | 报告“测试环境”节 |
