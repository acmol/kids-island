# 目标 #714：启蒙岛星星激励、统一默认清零安全阀与细颗粒度学习档案设计落地

## 一、实现总览（方案 A：平衡教育版）
1. **修通 `stars.add` 4 层断链 & 封堵 `remix-` 无限刷星**：
   - `frontend/app.js`：`handleSupaiSdkAction("stage_command")` 改为严格白名单校验，未知 `op`（含 `stars.add`）返回 `{ ok: false, error: "unsupported_op" }`；新增 `stars.sync` 与 `stage.demo_mode` 处理；移除 `remix-${Date.now()}` 直刷路径。
   - `backend/app/stage.py`：新增 `StarsSync`（`op="stars.sync"`）与 `StageDemoMode`（`op="stage.demo_mode"`）。
2. **统一 `tainted_by_ai` 默认清零安全阀与双专属 `ack` 契约**：
   - 覆盖 4 类污点：`ai_demo`、`ai_custom_game`、`host_js_injected`（前端监听平台 `#716` 通用事件 `supai:agent-js-injected`，保持 `supai` 零业务耦合）、`sandbox_js_injected`（`stage.eval` 自动打标）。
   - 默认态四重屏蔽：0 星、不消耗额度/衰减次数、不覆盖 `best_prev`、不写入 `known_hanzi` / 已熟练档案，统计自动排除。
   - 显式不清零拒绝模糊满分，必须同时指定具体星数（1~3）与逐字匹配专属 `ack`：
     - `POST /api/agent/stars/award`：`reward_stars` + 自定义游戏专属 `ack`；
     - `POST /api/agent/stars/keep-score`：`keep_score` + `reason` + JS 注入专属 `ack`（显式 `play_mode="demo"` 单向锁死返回 HTTP 409 `rejected_demo_mode`）；
     - 缺星数或 `ack` 不匹配一律返回 HTTP 400 并回显完整准则，写入 `star_ledger` 审计。
3. **后端强校验硬约束引擎（`backend/app/star_policy.py`）**：
   - 双池每日上限：总上限默认 15（家长 5~30 可调）、AI 子上限默认 8（家长 0~15 可调，设 0 或暂停即拦截）；
   - 难度档单局上限 & 服务端权威反水局门槛（L1≥15s/3题≤1星，L2≥25s/4题/70%≤2星，L3≥40s/5题/80%≤3星，纯语音≥180s冷却≤1星）；
   - 同知识点 7 天阶梯衰减（100%→50%→0%，已熟练直接 0，兼容 `#735` `meta.category` 与多知识点数组 `meta.knowledge_points`）；
   - 幂等键去重、90s 全局 AI 冷却 / 10 分钟同技能冷却与全量 `star_ledger` 审计流水。
4. **细颗粒度学习记忆档案（`backend/app/learning_memory.py`）**：
   - 落盘启蒙岛独立持久卷 `/data/learning_memory/profile_<pid>.md`（硬拦截严禁访问属主个人 `/data/memory`），支持结构化增量 patch（≤5条、≤120字、禁删已掌握、演示局禁晋级、16KB 上限、写前自动快照保留 20 版、家长校正与回滚、删档级联清理）。
5. **家长看板升级与助手职责边界总纲**：
   - 家长算术锁抽屉内新增今日配额卡、最近 20 条审计明细（醒目标红「含 JS 注入 · keep_score 保留」与橙标「演示代玩 · 0星」）、规则与一键暂停/手动微调、细颗粒度学习档案页签；
   - `backend/app/auth.py` 从可信平台反代头（`X-Supai-Owner`/`X-Supai-Admin`/`X-Supai-Role`）只读计算不可伪造的 `viewer_is_site_owner_or_admin` 注入 `GET /api/agent/state`（默认保守 `False`，剥离客户端伪造字段）；
   - `site.json` 与 `backend/app/tonglu.py` 三处系统提示词严格同步，总纲第一条写死普通用户仅限启蒙岛站内儿童学习、严防口头冒充、仅可信站长/管理员调试时允许配合及通知主控。
