# 目标 #737 验收文档：启蒙岛弱网首屏优化与单课件按需懒加载

## 1. 用户原话核对
1. “那启蒙岛不用，不需要一开始的时候把所有素材都加载完吧？现在我们这个网速不是很好，不需要在一开始的时候把素材全加载完。”
2. “特别是有些课程素材。嗯，我觉得是不需要去那个加载完的课程相关的素材啊。站点基本素材可以提前加载，但是那个有很多课程课件，有些课件根本就不可能会被用到。”

## 2. 验收清单
- [x] **现状基线审计**：本地 1 Mbps 弱网空缓存抓取完整首屏瀑布流（1,837.5 KB，字体就绪 15.9s，定位 5 大瓶颈）。
- [x] **首屏分层与预算守卫**：空缓存 1 Mbps 首屏严格 0 请求 `/templates/*`、`/courses/*`、`/media/*`、`/js/speak-voice-router.js`、`/js/game-finish-bridge.js`、`/api/courses/*/catalog`、`/fonts/ZCOOLKuaiLe-Regular.ttf`、`/fonts/kids-cjk-*`、`/icons/icon-512.png`；首屏总传输字节 < 220 KB（实测大幅下降 > 90%），中文字体在 1 Mbps 下快速就绪且布局验收全过。
- [x] **单课件按需懒加载与缓存命中**：打开选课按需加载目录并缓存；进入 `island-count` 仅加载 `stage_count.html`；进入 `island-rainbow` 仅加载对应 SVG；回切 `island-count` 0 网络请求直接命中缓存；进入 `speak-word-01` 才按需加载 `speak-voice-router.js` 与 `speak_quest.html`。
- [x] **响应压缩、缓存与安全隔离**：后端开启 SSE 安全 Gzip 压缩与分级 `Cache-Control`/`ETag`；SSE 不被缓冲；`/courses/*/*.json` 仍 404；路径穿越 404；非法 `?view=` 返回 422 且不反射；动态关卡目录按 `owner_id` 严格隔离 ETag 与内容。
- [x] **回归测试、变异验证与 CI 全绿**：后端全部单测 + 前端全部 Playwright E2E + 变异验证 + GitHub Actions CI 全绿；合入 `master` 并以 `full` 模式发布更新 `https://kids-island.tonglu.ai/`，完整保留 `/data/kids.db` 与 `#699` 权限。
