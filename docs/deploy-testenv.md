# 站点后端发布（supai 站点测试环境）

阶段 2 起，后端镜像同源托管 `frontend/`（PWA），所以站点包只需要声明 `site.json` 的 `backend`，无需静态入口页；平台把站点请求反代到容器 8000 端口，`/` 由 FastAPI 根路径 `StaticFiles(html=True)` 返回前端页面。

## 站点包（zip，仅测试环境临时站）

```json
{
  "title": "小小AI启蒙岛 · 阶段2测试站",
  "spa": false,
  "api": [],
  "backend": {
    "image": "ghcr.io/acmol/kids-island-backend:<完整 commit sha>",
    "port": 8000,
    "health": "/healthz",
    "env": {
      "KIDS_AI_PROVIDER": "none",
      "KIDS_ALLOW_LOCAL_OWNER": "0",
      "KIDS_DB": "/data/kids.db",
      "KIDS_TZ": "Asia/Shanghai"
    }
  }
}
```

## 当前平台状态（2026-12-17）：已正式部署

- 平台部署 #164（supai PR #1316）把站点运行时默认改为 docker 后，`kids-island.tonglu.ai` 已正式运行（只读根文件系统、丢弃全部 capability、非 root、256MB 内存、独立网络；匿名访问 302 到平台登录页）。
- 当前版本 v2：镜像 `ghcr.io/acmol/kids-island-backend:0e5fc2ef…`（含 6 套模板）；数据卷挂 `/data`，`KIDS_DB=/data/kids.db`，更新版本与容器重启后 `kids.db` 的 sha256 不变。
- 发布：用 `publish_site`（站点 id 不变）暂存新版本，再 `save_site` 上线；回滚用 `rollback_site`（v1 镜像 `58477fbf…`）。
- 线上实测（`frontend_tests/test_testenv_live.py`、`test_stage3_testenv.py`）：用 `get_web_login_link` 的一次性票据登录写入 `KIDS_E2E_LOGIN_FILE`（`{"ticket": "..."}`），`KIDS_E2E_LOGIN_ORIGIN=https://tonglu.ai`。经平台代理每个请求约 1~2 秒，启动链路长，需设 `KIDS_E2E_TIMEOUT_SCALE=5`；线上 CSP 禁 `unsafe-eval`，`wait_for_function` 会被拦，需改用轮询 `evaluate`。
- 注意：实测会写入线上档案（星星、家长设置、当天用时）。`test_testenv_live` 会把每日限时改成 1 分钟，跑完要改回（否则主舞台一直被护眼休息层盖住）。

要点（阶段 1/2 实测）：

- `image.yml` 在 push `feat/**` / `master` 时构建镜像，tag 为完整 commit sha；测试环境要使用最新 commit 的镜像 tag。
- 平台代理给后端附加 `X-Supai-Site` / `X-Supai-User`（稳定的访客 user_ref）/ `X-Supai-User-Name` / `X-Supai-Owner`；后端以 `X-Supai-User` 作档案归属。
- 线上必须 `KIDS_ALLOW_LOCAL_OWNER=0`：不带身份头直连后端返回 401。
- 平台持久盘只有 `/data`，因此必须 `KIDS_DB=/data/kids.db`，否则更新/重启丢数据。
- `KIDS_AI_PROVIDER=none` 用于“无 AI 人工完整可玩”验收；`mock` 为阶段 1 轻量桩；`director` 为阶段 5 本地完整 AI 导演；`tonglu` 为同路动态站点专属 Agent 适配层（配合 `KIDS_AI_FALLBACK=director`，当平台 #699 接口未上线或断网时自动优雅降级，待 #699 上线并配置 `KIDS_TONGLU_API_BASE` 后零改造切换实连）。
- 打包站点 zip（默认 `full + safe_api_only`，严禁对生产站使用 `--mode compat` 剥离权限）：
  `python3 tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:<sha> --out /tmp/site.zip`
  并立刻执行发布前强校验：`python3 tools/verify_site_release.py --zip /tmp/site.zip`。
  上线生效后必须复核 `site_permissions_view`（4 项权限全部 `approved=true`）与真实响应头 `Permissions-Policy: microphone=(self)`（可用 `tools/verify_site_release.py --permissions-policy ... --permissions-json ...` 校验），严禁只查 `get_site` 或 `list_profiles` 就放行。
- 阶段 5 线上实测：`KIDS_E2E_BASE_URL=https://kids-island.tonglu.ai KIDS_E2E_LOGIN_FILE=/tmp/live-login.json KIDS_E2E_LOGIN_ORIGIN=https://tonglu.ai KIDS_E2E_TIMEOUT_SCALE=5 KIDS_SHOTS_DIR=artifacts/stage5-live python -m pytest frontend_tests/test_stage5_live.py -v`（测试结束自动恢复家长每日时长设置，不破坏 `/data/kids.db`）。
- 平台自己占用 `/_supai/whoami` 路径（返回平台版 user_ref），后端同名路由只在本地开发时可见。
- 沙箱无公网：`/docs`（Swagger）依赖 CDN 的 JS，在站点里是空白页；用 `/openapi.json` 或本地跑 `/docs`。前端所有资源（字体、图标、JS、CSS、课程音视频）均自包含，不依赖外网。
- 管理员站点才能用宿主机 Docker 运行时；`sites_backend` 开关须开启。
- 测试完成后用 `unpublish_site` 下线临时站释放资源；本任务不调用 `save_site` 转正/上线正式站（须用户明确说“部署”）。

## 测试环境 E2E

```bash
KIDS_E2E_BASE_URL=https://<临时站域名> KIDS_SHOTS_DIR=artifacts/testenv \
  python -m pytest frontend_tests/test_testenv_live.py -v
```

覆盖：横屏 1024×768 全流程（四类主舞台、字幕独立、真实音频、视频静音避让、答题记分、换装、家长算术锁/看板/设置、护眼休息）与竖屏 768×1024 布局/舞台切换截图。

## 测试环境红线与历史说明（目标 #878 更新：严禁借用 test.simishu.ai）

> **⚠️ 硬红线**：小小AI启蒙岛项目的唯一测试与运行环境为启蒙岛自有永久站 `https://kids-island.tonglu.ai/`（保持 `tier=private` 与 `/data/kids.db` 完好，测好的站点永不删除）。**严禁对启蒙岛项目调用 `acquire_test_env` 或借用同路平台测试环境 `test.simishu.ai`**！完整跨仓语音/唤醒/发布防踩坑规范见 [docs/voice-wakeup-cross-repo-guide.md](voice-wakeup-cross-repo-guide.md)。

## 活体巡检与测试会话物理隔离铁律（目标 #1018 护栏 B）

> **⚠️ 严禁串台干扰用户真机**：2026-12-29 04:31 UTC 线上事故（#1010）系活体巡检复用同账号且未隔离 `client_id` 导致属主手机被强行切屏。所有线上活体巡检、自动化探针与 `*_live.py` / `*_testenv.py` 测试必须严格遵守以下物理隔离铁律（受 `tools/check_voice_wakeup_v6_guardrails.py` V24 与 `tools/probe_session_guard.py` 强制门禁约束）：
> 1. **独立隔离会话**：巡检必须使用 `tools/probe_session_guard.py` 的 `new_isolated_client_id("patrol")` 与 `new_isolated_client_secret()` 生成专属 `client_id`（必须带 `probe-`/`patrol-`/`test-`/`e2e-` 前缀）与高熵 `client_secret`；
> 2. **显式定向零广播**：所有发往 `/api/agent/*`、`/api/stage/*`、`/api/profiles/{pid}/bridge/remix`、`/api/courses/dynamic/lessons` 的写请求必须经 `ensure_isolated_stage_payload()` 校验并显式携带本会话 `client_id`（或 `target_client_id`），**严禁省略 `client_id` 触发 `active_client(pid)` 隐式回退命中用户真机**；
> 3. **碰撞即拒**：巡检前如发现其他活跃客户端，严禁向非本会话 `client_id` 发送任何切屏/互动/改题指令；涉及只读验收时优先走纯只读接口（`/healthz`、`/openapi.json`、`/api/profiles`、`/api/courses`、隔离浏览器 Tab 静态验屏）。

以下 2026-12-16 阶段 2 记录仅作历史归档，**不再适用于启蒙岛日常开发与验收**（禁止按其中步骤调用 `acquire_test_env` 或发布至 `test.simishu.ai`）：

### [已废弃归档] supai 测试环境（test.simishu.ai）实测步骤（2026-12-16，阶段 2）

平台线上 `publish_site` 在 `sites_backend` 默认关闭时不可用；按 #620 先例使用 supai 测试环境（独立 compose、sites_backend 默认开启、宿主 Docker 站点沙箱）：

1. 平台 `acquire_test_env(branch=master)` 占用测试环境；部署完成后平台消息给出地址、占用上限与测试账号（形如 `tester-165`）。占用期间可 `get_test_env_credentials` 取密码，但**固定密码登录拒绝管理员账号**。
2. 站点包：zip 只需包含 `site.json`（backend.image 指向本仓库 GHCR 镜像对应 commit sha，env 见上）。**不要放静态 `index.html`**，否则平台会优先返回静态页而不是后端 FastAPI 前端。
3. 在测试 web 容器内发布：把发布脚本放到 `supai-test-web-1:/tmp/publish_kids2.py`，脚本对测试账号设置 `WebUser.is_admin=True` 且 `supai.core.users.set_role(s, app_id, open_id, "admin")`（宿主 Docker 站点只允许管理员站点），然后 `sites.publish(s, task_id=None, app_id=app_id, open_id=..., data=zip_bytes)`；脚本会先 `sites.unpublish` 该账号旧站点。容器名为 `supai-test-site-<site_id前12位>`。
4. 在 Task 容器（有 `CLOUDFLARE_API_TOKEN`）跑 `deploy/test-env/test-dns.sh add <label>` 添加 `t-<label>.simishu.ai` CNAME；验收后 `test-dns.sh del <label>`。
5. 登录：用测试账号的 `WebUser.open_id` 调 `supai.core.web_users.issue_ticket` 生成一次性票据（900s），Playwright `context.request.get("https://test.simishu.ai/web/auth/ticket?t=...", max_redirects=0)` 写入会话 Cookie，再访问站点域名即可走真实站点打开/换票链路。
6. 平台代理实测限制：`site_proxy` 会缓冲完整响应（SSE 不流式）→ 前端每 600ms 轮询 `/api/profiles/{pid}/stage/events?after=` 兜底；会剥离后端 `Access-Control-Allow-Origin`（沙箱 iframe 取字体被 CORS 拦）→ 前端把字体转 data URI 注入 srcdoc，并对字体转码加 700ms 超时降级（代理下 fetch 大字体可能不返回）；CSP `frame-src 'none'` 不拦 `srcdoc` iframe。Cloudflare 会在 HTML 注入 analytics beacon，被平台 CSP 拦下仅产生一条控制台报错，不影响功能。
7. 测试环境 E2E：`KIDS_E2E_BASE_URL=https://t-<label>.simishu.ai KIDS_E2E_LOGIN_FILE=/tmp/testenv-login.json KIDS_SHOTS_DIR=/tmp/testenv-shots python -m pytest frontend_tests/test_testenv_live.py -q`（登录文件含 `{"ticket":"..."}`，不提交）。
8. 收尾：取消发布站点（`sites.unpublish`）、`test-dns.sh del <label>`、`release_test_env`；确认旧域名回到线上 421/无记录。
