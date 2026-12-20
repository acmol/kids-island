# 阶段 6 试玩打磨、家长统计看板深化与正式站上线验收文档（目标 #623）

- **目标编号**：#623「阶段 6：iPad 真机全屏试玩打磨、家长统计看板深化与站点转正上线」
- **代码仓库**：`https://github.com/acmol/kids-island`（默认分支 `master`）
- **正式站点**：`https://kids-island.tonglu.ai/`（永久站 `site_id=c6a10e8f-ff03-465b-94ca-3adf9a3e682a`，`permanent=true`，`approved=true`）
- **使用文档**：[`docs/user-guide.md`](../user-guide.md)

## 一、核心交付与验收对照

1. **视觉与交互精修（iPad 全屏 + 桌面）**
   - `frontend/styles.css`：适配 iPad Safari PWA 安全区 `env(safe-area-inset-*)`，统一将全部可交互按钮（含选课筛选胶囊 `.filter-pill`、语音快捷胶囊 `.quick-pill`、视频进度条热区 `.video-progress-hit`、家长看板全部操作按钮与 64 字热力图字块）提升至 `≥48px` 触控热区，科普图卡改用 `object-fit: contain` 确保横竖屏零裁切；
   - `frontend/js/audio.js` & `frontend/app.js`：四路混音协调（视频播放 `mixGain=0.32`、通话期 `mixGain=0.42`、旁白朗读 `mixGain=0.52`、其余 `1.0`），延续 #707 通话静音与避让；顶栏与选课入口增加防连点节流 `guardAction`；
   - `frontend/js/stage.js`：视频切换释放 `<source>` 与解码资源无残音；遵循弱网按需加载原则（首页 0 课件请求，进课才按需拉取单个课件并带 `Cache-Control: public, max-age=86400` 缓存）。

2. **家长统计看板深化（100% 真实数据库统计一致）**
   - **周度学习趋势图**：`scoring.weekly_trend()` + 内联矢量 SVG 双维柱线图，支持「近 4 周趋势 / 最近 7 天」双视图；
   - **64 字掌握热力图**：`scoring.hanzi_heatmap()` 联查 `known_hanzi` 与 `results`，完整呈现 L1(24)/L2(24)/L3(16) 共 64 字 4 档掌握色阶，点击单字展示拼音/释义/练习次数并可一键跳转对应识字关；
   - **错题一键复练入口**：薄弱课程与未攻克错题携带精确 `pack_id` + `lesson_id`，点击「一键复练」直达原关卡，干净过关后自动攻克消除；
   - **每周日无屏幕亲子实操任务卡**：新增 `sunday_task_logs` 表持久化 12 周打卡记录，提供 `POST /api/parent/profiles/{pid}/sunday-tasks/{week}`（家长锁 + 越权隔离）；
   - **家长叮嘱直达 AI 导演**：保存 `parent_note` 时同步至 `state_bridge` / `agent_events` 并在 `lesson.completed` / `child.speak` / `eyecare.reached` 等节点由 `DirectorEngine` 自然融入；新增 `POST /api/parent/profiles/{pid}/note/deliver` 支持家长当场点击「让波波轻声转达」验证闭环。

3. **素材与体验完善**
   - 升级 12 张科普图解 SVG（`generator/svg_factory.py` → `courses/age-4-5/media/w*.svg`），绘本分步图解、上下安全区防遮挡、零脚本零外链；
   - 使用 `tools/generate_kids_videos.py` 制作 2 部版权 100% 原创自制轻量短片（`brush-teeth-song.{mp4,webm}`、`rocket-launch.{mp4,webm}`，MP4 约 103KB），彻底清零 `video_manifest` 中的 `placeholder`；
   - 跨日护眼计时自动归零（`updatePlaytimeState` 跨日重置 `restShown`）与多设备登录态/星星/配饰同步（`profiles.equipped_outfit` 服务端持久化 + 前台回切自动刷新）。

## 二、验证命令

```bash
# 1. 后端专项与全量测试
pytest backend/tests/test_stage6_polish_dashboard.py -v
pytest backend/tests/ -q

# 2. 模板一致性检查
python tools/build_templates.py --check

# 3. Playwright 无头浏览器（iPad 横竖屏 / 桌面 / 1Mbps 弱网 / 家长看板 / 多端同步）
KIDS_SHOTS_DIR=artifacts/stage6 pytest frontend_tests/test_stage6_polish_e2e.py -v
```
