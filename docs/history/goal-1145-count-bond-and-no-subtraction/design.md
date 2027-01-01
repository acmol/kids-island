# 目标 #1145 设计与根因溯源：修复 `count_bond` / `w05-math-bond` 凑数减法题缺陷并落实“不再主动出减法题”

## 1. 用户原话（最高权威）
- 来源：2027-01-01 10:00 UTC（北京时间 18:00），小小AI启蒙岛站点助手 Task #3194 语音反馈
- 原文：「不要再给我出减法的题目了，你现在这个减法题目有问题。不要再给我出减法的题目了。嗯嗯」

## 2. 真实根因与引入 commit 时间线
1. **`count_bond` `loadBond` 交互语义缺陷**（引入 commit `0e5fc2e`, PR #3, 2026-12-17）：
   - 左盘已有物品未 `disabled` 且使用 `aria-label="第 1 个"` 误导点击；
   - 下方备选篮子无区域标题，且含 `need + extra` 个物品，竖屏折行后易被误认为盘中已放数量；
   - 右盘已放物品无序号徽章、无动态「已放 k 个」与目标差额/超额提示；
   - `okBtn` 答错 `cw >= 2` 播放计数演示前未调用 `Kit.clearTimers()`，多次点击定时器叠加；通用 `demo()` 未注册 `bond` 专属回调。
2. **`submitVoiceNumber` 的 `bond` 分支漏刷算式与状态**（引入 commit `00d68ff`, PR #10, 2026-12-19；注：语音被动转写误触由 `#1144` PR #151 专项治理）：
   - 移动物品进右盘后未调用 `refresh()`，导致算式区停留在 `1 + ? = 4` 与真实盘内数量脱节。
3. **4–5 岁低龄课程内容与推荐流未过滤减法/反向求差题**（引入 commit `25628ba` PR #7, `40697b8` PR #5, `daily_quest.py`）：
   - `w02-math-count`、`w03-math-compare` 混入 `bond` 反向求差题；`w05-math-bond` 副标题错写不存在的“小草莓”；
   - 通关 `w03-math-compare` 后 3 选 1 推荐首位自动推出 `w05-math-bond`；每日三关、错题复习与 AI 默认查课/泛导航均会主动推出减法/凑数关。
4. **`variant_gen.py` 边界缺陷**：`bond` 变式将 `extra` 设为 `ans` 可能超出 Schema `maximum: 5`。

## 3. 核心改动
- **`templates_src/count_bond.src.html` + `templates/count_bond.html`**：重构 `loadBond` 视觉分区（左盘 `disabled` + `已有 N 个`、右盘 `再放（已放 k 个）` + 绿序号角标、备选篮子顶部标题 `备选篮子（点一个放进右盘）`、科学真实等式 `a + k = cur` 杜绝 `1 + 4 = 4` 假等式 + 实时进度胶囊提示还差/正好/多了）、`submitVoiceNumber` 统一回调 `currentBondRefresh()`、演示前清理定时器并注册 `currentDemo`。
- **`backend/app/courses.py`**：新增全仓统一识别器 `is_subtraction_or_reverse_bond_lesson` 与 `is_explicit_subtraction_query`。
- **`backend/app/daily_quest.py` & `backend/app/main.py`**：每日三关（新生成/换一换/错题复习/未完成旧槽自动替换）、通关 3 选 1 推荐、AI 默认查课（`include_subtraction=false`）与泛数学导航统一默认排除减法与反向求差凑数关；显式 `lesson_id` 或明确点名减法仍可控放行且受家长屏蔽 403 守卫。
- **`curriculum/age-4-5.yaml` & `courses/age-4-5/course-pack.json`**：正向化 `w02-math-count` 第 4 题与 `w03-math-compare` 第 2 题为 `add` 题，修正 `w05-math-bond` 副标题道具文案。
- **`backend/app/variant_gen.py`**：限制 `bond` 变式 `extra` 在 `1..5` 内符合 Schema。
- **`site.json` & `backend/app/tonglu.py`**：三处 `system_prompt` 同步追加「6)禁主动推减法/反向凑数题(仅用户明确点名才开)。」（3274/3400 字）。
