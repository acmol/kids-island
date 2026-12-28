# 目标 #962 设计记录：启蒙岛通关后通用「3 选 1 选关」面板

## 1. 背景与问题定位
- 改前实测（`w01-coding-maze` 桌面 `1280×800` 与手机 `390×844`）：通关后仅停留于舞台内的「全部通关，真棒！」静态画面，没有任何切换下一个游戏的按钮或卡片；`POST /api/profiles/{pid}/lesson-result` 未返回 `next_choices`，且 `frontend/js/daily-quest-overlay.js` 仅在 `daily_quest.slot_completed === true` 时显示单一横幅按钮。

## 2. 架构决策与取舍记录
1. **后端统一在 `lesson-result` 附带 `next_choices` 并新增只读 `GET /api/profiles/{pid}/next-choices`**：
   - `backend/app/daily_quest.py` 新增 `build_post_clear_choices()`：
     - **选项 1（`kind="next_level"`）**：按 `(difficulty_rank, week, order_in_week, id)` 严格寻找同包同模板下一关（确保 `w01-coding-maze` → `w02-coding-maze`、`w03-coding-maze` → `w05-coding-debug`）；若同包达末关则跨非 `sample` 包找同模板 `difficulty_rank >= current` 进阶关；若达全局顶关（如 `maze-g5-debug-02` L5）则设置 `is_series_fallback=True` 优雅兜底同领域进阶关；同时支持 `hanzi-curriculum` 虚拟单元顺延。
     - **选项 2 & 3（`kind="recommend"`）**：强避让当前游戏与选项 1 的 `template` 及彼此 `template`，优先纳入未完成今日三关槽位（透传 `quest_slot` / `is_wrong_review`），其余从适龄池按未通关、薄弱领域、家长关注领域与领域多样性智能挑选，严格保证 3 项两两不同且均不等于当前关。
   - **安全与边界**：未通关（`score < 40`）、AI 示范（`play_mode="demo"`）与 JS 注入不返回 `next_choices`；`GET /next-choices` 强制 `own_profile` 与 `_pack_or_404` 校验；空库/少课安全降级。
2. **零首屏膨胀（按需懒加载）与统一单浮层**：
   - `check_voice_wakeup_v3_guardrails.py` 监测首屏壳已达 `149.92 KB / 154 KB`，因此全部 3 选 1 面板样式、SVG 图标与渲染逻辑集中在按需懒加载模块 `frontend/js/daily-quest-overlay.js`（首屏壳仅增 0.15 KB）；
   - 统一复用 `#quest-next-banner` 呈现 3 选 1 选关与今日三关进度/3/3 开宝箱入口，杜绝双层弹窗；动态测量 `#subtitle-rail` 顶部位置锚定 `bottom`，在 `1280×800` 与 `390×844` 下严格零溢出、零遮挡底部语音栏、触控区 ≥ 48px；全部动态文案用 `textContent` 防 XSS，绝不触碰 `#subtitle-text`（遵守 `#950/#953` 单通道门禁）。
