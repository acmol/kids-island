# 目标 #1151 验收标准：全面盘点并去掉启蒙岛各类体验关

1. **全站无「体验课 / 试玩周 / 14 节早期体验关」**：
   - `/api/courses` 中 `island` 包不再叫「体验课」（改为「小小AI启蒙岛 · 专题闯关」）；
   - 所有公开课程包（非 `sample`）目录与选课抽屉中彻底不存在「欢迎来到启蒙岛」「通用模板试玩周」及 14 节早期体验关（`island-count`、`island-count-2`、`island-rainbow`、`island-flower`、`island-bobo`、`island-tpl-count-bond`、`island-tpl-pattern`、`island-tpl-flash`、`island-ai-theater`、`island-lab-rain`、`island-lab-float`、`island-lab-color`、`island-tpl-maze`、`island-tpl-classify`）。
2. **走迷宫及各模块直接从友好正式第 1 关开始**：
   - 选课抽屉默认展开 `age-4-5`（4～5 岁 12 周启蒙课）；
   - 语音/导航进入「走迷宫 / 编程游戏 / 积木编程」直接落入 `age-4-5/w01-coding-maze`（3 小关全直线 `S.G` / `S..G` / `S...G`），专题闯关内编程第 1 关为 `maze-stage-1`（1-1 纯直线 `S..G`）；
   - `block_maze` 内置 `DEFAULT_LEVELS` 首关为纯直线友好关；
   - `#1149` 卡关实时操作试玩辅助功能完好无损。
3. **旧体验关 ID 平滑重定向与安全边界**：
   - 14 个已下线体验关 ID 访问课程详情、舞台导航、在途通关结算与历史舞台状态恢复均平滑重定向至对应友好正式第 1 关（HTTP 200，零 404/白屏），不删改 `/data/kids.db` 历史数据；
   - 禁止通过 `/api/courses/dynamic/lessons` 重建已下线体验关（422）；
   - 家长屏蔽某类别时，旧体验关 ID 重定向同样被 403 拦截，绝不绕过权限。
4. **全量 CI 与正式站真端到端验证**：
   - `acmol/kids-island` 云端 `backend-tests`、`frontend-tests`（8 分片）与 `image` 全绿；
   - 发布更新至正式站 `https://kids-island.tonglu.ai/`（保持私有与 `/data/kids.db`），完成双视口实测截图与 `#865` 真实语音 WAV 端到端活体探针 `8/8` 全绿验证。
