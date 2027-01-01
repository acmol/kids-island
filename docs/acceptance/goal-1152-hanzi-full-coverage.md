# 目标 #1152 验收文档：修复启蒙岛汉字闯关漏字/提前结束（8 字 100% 全覆盖 + 每字多重关卡巩固）

## 1. 用户原话与根因溯源
- **用户原话**（2027-01-01 13:23Z，属主 Web 反馈）：
  > 「汉字闯关，有两个问题，明明一开始8个汉字，一是有的游戏没有出闯关就结束了，我觉得应该每个字都多重关卡才好，不然记不住」
- **引入 commit 与时间线**：
  - 主问题（`hanzi_grade`，412 关）：引入 commit `f2784f148740149cc80083bc86a20416bf2de2e0`（PR #33，2026-12-23T01:45:36+08:00），`_build_quiz_rounds()` 硬编码只抽 5 题（固定索引 0~4，漏掉后 3~4 个汉字且每字仅 1 轮单一题型），且前端 `hanzi_grade.src.html` 存在 `a.rounds.slice(0, 10)` 硬截断与 Schema `maxItems: 10` 限制。
  - 次级同类问题（`hanzi_magic`，18 关）：引入 commit `5f8fe401bafda8d56286cdb229210e891a966805`（PR #26，2026-12-20T11:52:23+08:00），`hanzi_magic.src.html` 在「用字施魔法」写死 `worldCards = cfg.cards.slice(0, 4)` 且盲听自动出题截断至 `4/8`，导致 5/6/12 字课漏字。
  - 合入与上线时间（2026-12-20 / 2026-12-23）严格早于属主反馈时间（2027-01-01 13:23Z），时间线完全一致。

## 2. 核心改造方案
1. **后端 `backend/app/hanzi_bank.py`**：
   - 低龄（`lower`，234 关）：全部 `N` 个字（8 字/7 字）100% 依次经历 **3 重不同关卡**（`3×N` 题）：
     - 第 1 关 · 听音辨字（`blind_listen`，全部 `N` 字，严格盲听零泄题 + 互无交集安全提示池）；
     - 第 2 关 · 组词配对（`word_match`，全部 `N` 字，优先第二常用词组）；
     - 第 3 关 · 开口跟读（`read_aloud`，全部 `N` 字，听→辨→说三阶闭环）。
   - 中高龄（`upper`，178 关）：全部 `N` 个字 100% 经历 **3 重核心关卡 + 多音字专项**：
     - 第 1 关 · 形近字辨析（`confusable`，全部 `N` 字）；
     - 第 2 关 · 组词填空（`word_fill`，全部 `N` 字）；
     - 第 3 关 · 语境选字（`context_choice`，全部 `N` 字）；
     - 第 4 关 · 多音字辨音（`polyphone`，覆盖本关全部多音字；若本关无多音字则保留 1 题本册温故）。
2. **前端 `templates_src/hanzi_grade.src.html` & `templates/schemas/hanzi_grade.json`**：
   - 解除 `rounds.slice(0, 10)` 与 `maxItems: 10` 截断，提升至 `48`；
   - 在已有 `.hg-q-badge` 清晰展示 `第 X/Y 关 · 关卡名（i/N）`（零新增手机端常驻横幅），顶部圆点进度条按当前重关卡展示 `stageCount` 个圆点防止 390px 窄屏溢出；
   - 切题延迟优化至 `650ms` 并在跨重关卡时给出过关提示；
   - 全量盲听 UI 文案增加动态避字守卫，确保全库 3000 字任意目标字（含「我」「听」「一」等高频字）盲听非选项 DOM 100% 零泄题；
   - 严格保留 `#1146` 的 `scheduleAutoSpeak` / `clearAutoSpeak` 且零改动任何语速配置。
3. **同步根治 `templates_src/hanzi_magic.src.html`**：
   - 取消 `worldCards = cfg.cards.slice(0, 4)` 硬截断，>4 字课程按每幕 4 字自动分页施法覆盖全部字；
   - 盲听自动出题默认 100% 覆盖 `pool.length` 全部目标字。

## 3. 自动化测试与门禁
- 后端专项测试 `backend/tests/test_goal1152_hanzi_full_coverage.py`：遍历全站 412 关断言 100% 全字覆盖 + 每字 ≥3 重关卡 + 0 盲听泄题 + Schema 合规 + 3 项代码级反向变异击杀。
- 前端双视口 E2E `frontend_tests/test_goal1152_hanzi_full_coverage_e2e.py`（0 固定等待）：覆盖 `1024×768` 与 `390×844` 双视口下低龄 8 字（24 题）、中高龄 8 字（25 题）、`hanzi_magic` 6 字分页施法与盲听，以及 0 横向溢出与记星/`known_hanzi` 落库。
- 同步更新 `tools/e2e_shards.py` 权重与 `.github/workflows/frontend-tests.yml`（`timeout-minutes: 30`）保障全 8 分片均衡跑绿。
