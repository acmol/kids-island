# 目标 #1069 设计说明：全关卡纯用户点击/拖拽自动化通关 E2E 架构

## 架构要点

1. **单一真相源清点器（`frontend_tests/all_levels_catalog.py`）**
   - 直接复用 `CourseStore`（5 个静态课程包）与 `hanzi_bank.iter_all_unit_summaries()`（12 学段 412 单元），过滤 `is_retired_lesson_spec()` 退役项。
   - 对 891 个课程项严格分类为 875 必测（932 子关）+ 16 豁免（`speak_quest` 7 + 非游戏展示页 9）。
   - `validate_full_coverage()` 作为 CI 永久防漏测门禁，任何新增未覆盖模板或识字学段直接抛 `ValueError`。

2. **纯用户交互并发引擎（`frontend_tests/all_levels_player*.py`）**
   - 23 个可玩模板按领域拆分为 5 个驱动模块（核心通用、`math_g35`、`science_lab`、`chinese_lang`、`block_maze`）。
   - 全部操作仅使用 Playwright 真实鼠标点击与真实指针移动/按下/释放拖拽（含 `<input type="range">` 真实沿滑轨拖拽与 `+/-` 微调，零 JS 改 `.value` / 零 `dispatchEvent`）。
   - 单套件支持多 Worker 隔离上下文并发（默认 4 并发，支持 `KIDS_ALL_LEVELS_WORKERS` 适配内存受限环境），每 25 关回收重开干净 Page 防 Chromium renderer 长时间切 iframe 内存膨胀。
   - 所有帧等待采用 `requestAnimationFrame`（`wait_animation_frames`）与确定性条件轮询（`wait_for_condition`），严格遵守仓库 V25 固定等待零新增护栏。

3. **顺手修复的 2 个真实线上 HTTP 422 Bug**
   - `backend/app/bridge.py` + `backend/app/agent_bridge.py`：剥离前端 `.slice()` 截断 emoji 遗留的 UTF-16 孤立代理码点。
   - `frontend/js/bridge.js`：`buildSnapshot()` 返回前按精确 UTF-8 字节预算（7600B < 后端 8192B 硬上限）分层裁剪，消除复杂关卡（如 `block_maze`）持续 422 报错。

4. **CI 8 分片均衡接入**
   - 将 875 关拆分为 10 个按领域/学段均衡的 E2E 文件，实测权重写入 `tools/e2e_shards.py`。
   - `.github/workflows/frontend-tests.yml` 扩容至 8 分片并行（`e2e-summary` 校验 8 分片齐全、`--min-tests 124`、0 失败）。
