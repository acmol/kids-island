# 目标 #989 验收清单（启蒙岛 frontend_eval 重叠通道收敛与回执超时修复）

## 验收范围
1. **通道收敛与提示词清晰度**：
   - `site.json` `api[]` 不再包含 `frontend_eval` 与 `get_frontend_eval`；
   - `site.json`（`agent` / `site_agent`）与 `backend/app/tonglu.py` 三处 `system_prompt` 字节一致、≤ 4000 字，清晰区分宿主读取（`site_agent_get_state` / `site_agent_inject_js`）、沙箱改画（`site_agent_control(kind='action',action='stage_eval')`）与整场指令（`stage_command` / `remix_lesson`）；
   - `tools/build_site_zip.py` 与 `tools/verify_site_release.py` 打包验包通过，且反向守卫拒绝重新加入 `frontend_eval` / `get_frontend_eval`。
2. **后端路由、快速失败与安全隔离**：
   - 失活旧 tab（>180s）无法劫持活跃可见 tab；
   - 显式传入已关闭 `client_id` 自动回退至当前活跃 tab（`fallback_used=true`）；
   - 无活跃 tab 时 0ms 快速失败（`status="failed"`, `timed_out=false`, `client_alive=false`, `failure_reason="no_active_client"`），绝不阻塞语音；
   - 跨 owner 严格隔离（404 / 不跨用户回退）。
3. **真浏览器双视口 E2E（1280×800 & 390×844）**：
   - `w08-coding-classify` 真实通关（`game_session=finished`）后连续执行 `stage_eval` 毫秒级稳定成功（`ack=true, timed_out=false`）；
   - 离线旧 `client_id` 自动回退活跃端成功、无活跃端 0ms 快速失败；
   - 切关 `w12-coding-eco` 立即执行 `stage_eval` 准确读出 iframe 内「可回收 / 厨余垃圾」按钮；
   - 不破坏 `#712 N-08` 轮询守卫与 `< 154 KB / 160 KB` 首屏静态预算，0 console error / 0 pageerror / 0 水平溢出。
