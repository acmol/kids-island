# 目标 #1024 验收文档：消除首屏 `/js/audio.js` 重复下载与 `/dist/*` 缓存排查

## 1. 验收项与标准
1. **零懒加载静态回流**：全仓 `frontend/js/*.js` 中所有非打包模块对 `bundled_modules` 的静态 import 严格为 0；`sdk-context.js -> audio.js` 与 `secondary-panels.js -> companion.js` 彻底消除。
2. **托管站高频按需模块哈希长缓存**：`/dist/sdk-context.<hash>.js` 与 `/dist/platform-tts.<hash>.js` 产物与源码一致，响应头含 `gzip + max-age=31536000, immutable + ETag 304`，不打入 `app.<hash>.js`，不进入 `sw.js` `SHELL` 预缓存，V21 首屏预算持续健康（< 148 KB 预警线）。
3. **构建与反向变异守卫**：`tools/build_frontend.py --check` 与 `backend/tests/test_goal1024_audio_dedup_and_cache.py` 全绿；注入回流静态 import、产物漂移、过期旧哈希残留均被准确击杀。
4. **`/dist/*` 二次导航缓存排查闭环**：线上三场景 CDP + ResourceTiming 实证响应头健康且 0 B 真实命中，修复 E2E CDP 录制器 Memory Cache 观测口径并补齐 `registerServiceWorker()` 防漏注册保护。
5. **正式站隔离上线实测**：合入 `master` 且全部云端 CI 绿灯后，按属主 2026-12-19 授权发布更新至 `https://kids-island.tonglu.ai/`，复核权限不丢、`/data/kids.db` `profiles_unchanged: true`，完成 iPad `1024×768` + 手机 `390×844` 双视口冷/热加载对比（0 请求 `/js/audio.js` & `/js/audio-arbiter.js`、`/dist/*` 0 B 缓存命中、`0 pageerror`、`0` 溢出）与脱敏截图。
