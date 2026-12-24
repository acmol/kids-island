# 设计与决策记录：提速并加固 kids-island CI（目标 #849）

## 1. 问题现状与实验数据
- 基线实测（PR `#48` Run `51615953173` / Job `159539577243`）：`.github/workflows/frontend-tests.yml` 串行执行 40 个 E2E 测试文件（118 个测试函数、178 个 pytest 收集项：167 passed + 11 skipped），pytest 耗时 **1316.76s（21m56s）**，整 Job 耗时 **22m39s**；其中环境准备仅占 26s（`pip install` 7s + `playwright install --with-deps chromium` 19s）。
- 40 个文件耗时呈明显头重脚轻分布：`test_block_maze_levels.py`（162.4s）、`test_stage3_templates.py`（140.5s，44 items）、`test_pinyin_system_e2e.py`（68.8s）等前 7 个文件即占一半耗时。
- 4 分片均衡仿真结果：
  - 按文件名取模：`max=582.3s (9.70m)`, `spread=358.5s`（极易逼近/超过 10m）；
  - 按文件字节大小 LPT：`max=538.2s (8.97m)`, `spread=335.9s`；
  - 按实测耗时权重 LPT（`tools/e2e_shards.py`）：`max=330.5s (5.51m)`, `min=327.5s`, `spread=3.1s`，加上环境安装约 35s，预计云端总墙钟耗时 ~6 分钟（提速 3.5x+）。

## 2. 技术方案与决策记录
1. **确定性动态分片 + LPT 负载均衡（`tools/e2e_shards.py` + `frontend_tests/conftest.py`）**：
   - `tools/e2e_shards.py` 始终动态扫描 `frontend_tests/test_*.py`，以实测基线秒数作排序权重（未录入的未来新文件按 `max(15.0, round(size_bytes / 600.0, 1))` 自动估时），通过 LPT 贪心算法分配到 4 个分片，并在每次分片选择前强制执行 `verify_shard_coverage`（100% 覆盖、零漏跑、零重复）。
   - `frontend_tests/conftest.py` 新增轻量级 `pytest_ignore_collect` 钩子读取 `KIDS_E2E_SHARD_INDEX` / `KIDS_E2E_SHARD_TOTAL`（未设置时默认全量运行，零影响本地开发；仅设其一立即抛出 `pytest.UsageError` 防误配）。如此 CI 保持干净的 `python -m pytest frontend_tests -v --junitxml=...` 命令形式，100% 兼容 `#843` 防回归单测。
   - **否决备选**：静态文件白名单分组（新增 E2E 文件极易漏跑）；`pytest-xdist` 单机多进程（2-vCPU runner 上并发多 Chromium 实例内存与 CPU 争抢严重且超时波动大，不如 4 个独立 Ubuntu Runner 物理隔离彻底、提速线性稳定）。
2. **汇总门禁 job（`e2e-summary`）**：
   - `e2e` matrix 设 `fail-fast: false`，避免单个分片失败时中断其余 3 个分片的错误采集。
   - `e2e-summary`（`needs: [e2e]`, `if: always()`, `timeout-minutes: 5`）下载 4 份 JUnit XML，调用 `tools/e2e_shards.py --summarize-junit --expected-shards 4 --min-tests 114` 校验分片齐全、总用例数达标、零失败/错误，输出逐分片汇总表至 `$GITHUB_STEP_SUMMARY` 并对 `needs.e2e.result == 'success'` 做最终门禁。
3. **三工作流工程护栏与 `#843` 零回退**：
   - `timeout-minutes`：`backend-tests` 15m、`frontend-tests` `e2e` 20m / `e2e-summary` 5m、`image` 20m。
   - `concurrency`：`frontend-tests` 与 `backend-tests` 使用 `cancel-in-progress: ${{ github.event_name == 'pull_request' && github.ref != 'refs/heads/master' }}`，同时严格满足 `#849` 的 PR 级取消语义与 `#843` 单测对 `github.ref != 'refs/heads/master'` 的断言；`image.yml` 保持原 `group: image-${{ github.ref }}` 与 `cancel-in-progress: ${{ github.ref != 'refs/heads/master' }}`。
   - 所有 `actions/upload-artifact@v4` 显式配置 `retention-days: 7`。
   - `image.yml` 增加 `docker/setup-buildx-action@v3` 与 `cache-from: type=gha`、`cache-to: type=gha,mode=max`，完整保留 `#843` `id: meta` bash 标签解析步骤与无表达式注入安全边界。

## 3. 影响边界与回滚
- 仅改动 `.github/workflows/*.yml`、`tools/e2e_shards.py`、`frontend_tests/conftest.py`（仅分片收集钩子）、单测与文档；零修改业务代码、`site.json` 或 `/data/kids.db`，合入后无需重建/发布正式站。
- 回滚方式：`git revert` 本 PR 合并提交即可完整恢复。
