# 站点后端发布（supai 站点沙箱）

站点包 = `site.json` + 一个静态入口页，后端为 GHCR 镜像（`image.yml` 在 push 时构建，tag 为完整 commit sha）：

```json
{
  "title": "小小AI启蒙岛（阶段1测试站）",
  "spa": false,
  "api": [],
  "backend": {
    "image": "ghcr.io/acmol/kids-island-backend:<完整 sha>",
    "port": 8000,
    "health": "/healthz",
    "env": {"KIDS_AI_PROVIDER": "mock", "KIDS_ALLOW_LOCAL_OWNER": "0", "KIDS_DB": "/data/kids.db"}
  }
}
```

要点（均在 supai 测试环境实测）：

- 平台代理给后端附加 `X-Supai-Site` / `X-Supai-User`（稳定的访客 user_ref）/ `X-Supai-User-Name` / `X-Supai-Owner`；后端以 `X-Supai-User` 作档案归属。
- 线上必须 `KIDS_ALLOW_LOCAL_OWNER=0`：不带身份头直连后端返回 401。
- 平台自己占用 `/_supai/whoami` 路径（返回平台版 user_ref），后端同名路由只在本地开发时可见。
- 沙箱无公网：`/docs`（Swagger）依赖 CDN 的 JS，在站点里是空白页；用 `/openapi.json` 或本地跑 `/docs`。
- 管理员站点才能用宿主机 Docker 运行时；`sites_backend` 开关须开启（线上目前关闭，需用户定）。
