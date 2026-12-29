# 目标 #1012 验收文档：首屏并发 POST /api/tts 延迟触发与 15 模块 ESM 打包哈希长缓存

## 验收清单
1. **构建产物一致性与防漂移**：`python tools/build_frontend.py --check` 通过；`frontend/dist/manifest.json` 包含 12 个入口模块、0 个懒加载模块回流；改源码未打包 / 注入懒加载模块 / 残留旧哈希文件均触发反向变异拦截。
2. **`immutable` 长缓存与安全边界**：
   - `/dist/app.<hash>.js` 与 `/dist/styles.<hash>.css` 返回 `200` + `gzip` + `ETag` + `304` + `Cache-Control: public, max-age=31536000, immutable`；
   - `/`、`/index.html`、`/sw.js`、`/manifest.webmanifest` 严格保持 `Cache-Control: no-cache`；
   - `/dist/manifest.json` 不带 `immutable`，路径穿越返回 `404`。
3. **双视口首屏瀑布与二次缓存命中**：
   - iPad（1024×768）与手机（390×844）1 Mbps 首屏冷加载入口 JS 请求数从 12 降至 **1**，CSS 为 **1**，总传输 < 160 KB；
   - 二次访问 `/dist/app.<hash>.js` 与 `/dist/styles.<hash>.css` 命中长缓存（`0 B` 复载），选课抽屉等按需懒加载交互正常。
4. **Android WebView 首屏 `onPageFinished` 前 0 笔自动 `POST /api/tts`**：
   - 模拟 Android WebView（无 `speechSynthesis`）+ 慢唤醒 + 恢复旧字幕下，`window.load` 之前自动 `POST /api/tts` 严格为 `0`；
   - `window.load` 后合并补播 1 笔，单飞行并发 `maxInFlight <= 1`，同文本二次播报命中客户端内存缓存（`platformTtsCacheHits >= 1`，0 额外网络请求）。
5. **全量 CI 与线上正式站实测**：
   - 云端 `backend-tests`、全部静态守卫（E1~E10 / V1~V22 / #992 / #1010）、`frontend-tests` 4 分片 + summary 全绿；
   - 发布至 `https://kids-island.tonglu.ai/`（保持私有访问与 `/data/kids.db` 不变）后复核线上响应头与界面截图。
