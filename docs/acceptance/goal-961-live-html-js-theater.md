# 目标 #961 验收文档：启蒙岛助手「现场看/改 HTML 与 JS」全链路闭环及剧场激光炮升级

## 1. 验收范围
- 后端免路径参数沙箱看/改接口：`/api/agent/frontend/eval`（POST/GET）、`/api/agent/screenshot`（GET）及原 `/api/profiles/{pid}/frontend/eval` 可选 `wait_ms`；
- 前端 SDK 动作注册：`stage_eval` / `frontend_eval`；
- `site.json`、`backend/app/tonglu.py`、`tools/build_site_zip.py`：21 个免审批接口（含 `summary` 与 `input_schema`）、三处一致 ≤4000 字符 `system_prompt`（含现场看/改 HTML & JS SOP、示例、`ack:true` 铁律、防误发布红线）；
- `templates_src/ai_theater.src.html` → `templates/ai_theater.html`、`templates/schemas/ai_theater.json`、`courses/age-4-5/course-pack.json`（`w04-story-ai`）。

## 2. 自动化测试与门禁
1. 后端单元测试：`python -m pytest backend/tests/test_goal961_live_html_js_and_laser_theater.py -v` 与全量 `backend/tests`。
2. 静态守卫：`tools/build_templates.py --check`、`tools/build_site_zip.py` + `tools/verify_site_release.py`、`tools/check_experience_quality_guardrails.py`、`tools/check_voice_wakeup_guardrails.py --strict-no-debt`、`tools/check_voice_wakeup_v3_guardrails.py`、`tools/check_voice_wakeup_v4_guardrails.py`。
3. Playwright 真浏览器双视口（桌面 1280×800 & 手机 390×844）回归：`python -m pytest frontend_tests/test_goal961_live_html_js_and_laser_theater_e2e.py -v`，覆盖场景 A（潜艇激光炮击碎发光宝箱）与场景 B（真实调 `/api/profiles/{pid}/frontend/eval` 与 `/api/agent/frontend/eval` 先看 DOM 再现场注入自定义 SVG/JS 能量护盾与徽章）。
4. 反向变异验证：分别破坏 `site.json` 开放接口与 `tonglu.py` 防误发布红线，确认单测与打包守卫均真实变红拦截，还原后全绿。

## 3. 安全验证
- 舞台 iframe 严格保持 `sandbox="allow-scripts"`，不含 `allow-same-origin`；
- `POST /api/agent/frontend/eval` 与 `GET /api/agent/frontend/eval` 严格按 owner 隔离，跨用户请求返回 404；
- 任意 `stage.eval` 调用均自动触发 `tainted_by_ai=True`（`sandbox_js_injected`）默认清零安全阀并在页面展示安全阀角标；
- 空代码与超长（>16000 字符）代码均返回 422 拒绝。

## 4. 上线后复核（本 PR 阶段保持 open，待独立验收通过后再合并发布）
- 合并 PR 后发布更新至正式永久站 `https://kids-island.tonglu.ai/`，通过 `verify_site_release.py` 与线上活体实证确认新 `site.json` 21 个接口生效、站点助手可调用 `frontend_eval`/`stage_command`。
- 真机手机语音通话真实麦克风/扬声器音频主观体验属物理真机硬限制，上线后复核。
