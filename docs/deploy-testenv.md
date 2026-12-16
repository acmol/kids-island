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

## 当前平台状态（2026-12-16）

- 阶段 2 实测 `publish_site` 返回 **403 `SiteNotAllowed`**：「平台未开启站点后端沙箱（管理员开关 `sites_backend`），带 backend 的站点暂不能发布」。
- `test.simishu.ai` 是 supai 自己的静态测试环境（仅 web + Postgres + 隧道，无 docker.sock / 后端容器运行时），不能承载 kids-island 后端。
- 已在本项目目标 #647 登记待决策 **#224**（平台开启后发布临时站 / 本地真实环境先验收后补 / 授权独立临时隧道）；平台目标 #630 正在推进站点动态后端能力。
- 开关开启或由平台管理员协助发布后，使用下方站点包与 `frontend_tests/test_testenv_live.py` 实测；用完 `unpublish_site` 并清理临时 DNS。

要点（阶段 1/2 实测）：

- `image.yml` 在 push `feat/**` / `master` 时构建镜像，tag 为完整 commit sha；测试环境要使用最新 commit 的镜像 tag。
- 平台代理给后端附加 `X-Supai-Site` / `X-Supai-User`（稳定的访客 user_ref）/ `X-Supai-User-Name` / `X-Supai-Owner`；后端以 `X-Supai-User` 作档案归属。
- 线上必须 `KIDS_ALLOW_LOCAL_OWNER=0`：不带身份头直连后端返回 401。
- 平台持久盘只有 `/data`，因此必须 `KIDS_DB=/data/kids.db`，否则更新/重启丢数据。
- `KIDS_AI_PROVIDER=none` 用于“无 AI 人工完整可玩”验收；`mock` 可联调规则话术。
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
