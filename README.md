# 小小AI启蒙岛（Kids AI Island）

面向 **4～5 岁幼儿**起步的全屏游戏化启蒙教学站点，定位为**同路（tonglu / supai）平台动态站点与站点授权模型的首个标杆应用**。

## 核心设计原则

1. **全屏游戏级体验（一号红线）**：`100dvh` 满屏绘本游戏画布，暖色护眼、立体软糖/积木触控手感、即时清脆音效、活的动画小伙伴、底部轻盈语音字幕轨，无管理后台感、无滚动乱跳、无误触。
2. **无 AI 也可人工完整游玩**：课程包、HTML 交互模板、图片、视频、记分、成绩统计、错题本、护眼计时 100% 由确定性程序代码完成；哪怕不接入 AI 也能手动点开全部关卡流畅玩。
3. **有 AI 则聚焦高价值活**：通过「静默同步 + 黄金节点主动触发」状态注入桥，让同路 Task 里的 AI 导演专注做**语音陪玩、快速导航、按兴趣与卡点现场改题**。
4. **固定框架 × 教学大纲彻底解耦**：引擎与交互模板不写死具体题目或年龄段；修改教学大纲即可通过生成器重新产出标准课程包，无需改框架代码。

## 核心文档

- [总体系统架构与指令协议](docs/architecture.md)
- [4～5 岁 12 周三阶教学大纲](docs/curriculum-4-5.md)
- [后端底座运行与 API（阶段 1）](docs/backend.md)
- [阶段 2 设计说明与决策记录](docs/history/stage2-frontend/design.md)
- [阶段 2 验收对照](docs/acceptance/stage2-frontend.md)
- [阶段 3 设计与决策记录](docs/history/stage3-templates/design.md)
- [阶段 3 验收对照](docs/acceptance/stage3-templates.md)
- [测试环境发布说明](docs/deploy-testenv.md)

## 目录结构（阶段 2 现状）

```text
kids-island/
├── site.json                    # 同路动态站点与权限声明
├── docs/                        # 架构、大纲、后端文档、设计/验收与部署说明
├── backend/                     # FastAPI + SQLite 后端（同源托管 frontend/）
├── courses/
│   ├── sample/                  # 阶段 1 最小自测课程包
│   └── island/                  # 阶段 2 演示课程包：四类主舞台 + 5 个配饰 + 真实音视频
├── templates_src/               # 阶段 3 模板源码（kit.css/kit.js + *.src.html），改后 python tools/build_templates.py
├── tools/build_templates.py     # 内联构建 + --check
├── templates/
│   ├── {count_bond,pattern_strip,flash_card,story_theater,block_maze,classify_lab}.html  # 阶段 3 通用模板
│   ├── schemas/                 # 严格 JSON Schema + 多主题 examples
│   ├── sample_tap.html          # 阶段 1 StageBridge 契约样例
│   └── stage_count.html         # 阶段 2 数数互动模板（恐龙蛋/星星两套参数）
├── media/                       # 通用媒体目录
├── frontend/                    # 全屏儿童前端 PWA（主舞台 + 字幕轨 + 换装 + 家长看板）
└── frontend_tests/              # Playwright 端到端测试（本地 + 测试环境）
```

## 运行（本地开发）

```bash
pip install -r backend/requirements-dev.txt playwright
python -m playwright install chromium
KIDS_DB=/tmp/kids-dev.db python -m uvicorn backend.app.main:app_factory --factory --port 8000
# 打开 http://localhost:8000/ 即可完整体验（无 AI 也可人工通关）
```

环境变量（全部可选，无密钥默认值）：见 `docs/backend.md`；前端根目录可用 `KIDS_FRONTEND_DIR` 覆盖。

## 测试

```bash
# 后端单测
python -m pytest -q

# 前端全流程 E2E（真实 uvicorn + SQLite + Chromium；覆盖横屏/竖屏全流程、刷新恢复、安全、多视口）
KIDS_SHOTS_DIR=artifacts/local python -m pytest frontend_tests/test_stage2_e2e.py -v

# 测试环境（已发布的临时站）实测
KIDS_E2E_BASE_URL=https://<临时站域名> KIDS_SHOTS_DIR=artifacts/testenv \
  python -m pytest frontend_tests/test_testenv_live.py -v
```

CI：`.github/workflows/backend-tests.yml`（后端测试与启动冒烟）、`.github/workflows/frontend-tests.yml`（Playwright E2E 并上传截图 artifact）、`.github/workflows/image.yml`（GHCR 镜像）。

## 阶段 2 演示课程包与素材

- 演示包 `courses/island/`：2 节数数模板课、2 节内联 HTML 识字课、1 节绘本图片课、1 节科普短片课、1 节波波陪伴课；配饰 `恐龙帽(0星)`、`太空盔(3星)`、`魔法帽(4星)`、`博士镜(5星)`、`小皇冠(6星)`。
- 中文字体：`frontend/fonts/ZCOOLKuaiLe-Regular.ttf`（站酷快乐体，SIL OFL 1.1，见同目录 `OFL.txt`）。
- 视频素材：`courses/island/media/flower.mp4` 与 `flower.webm`（CC0，来自 MDN interactive-examples 的 `flower` 示例视频）。
- 音频：`courses/island/audio/welcome.wav` 由脚本合成的 3 秒轻柔旋律，用于验证课程包 `audio_url` 优先播放路径。

## 分阶段路线图（由平台主控按依赖顺序调度）

- **阶段 1（M1-A）**：后端确定性底座 + 统一指令协议 + 记分/统计/课程包 API（已完成，PR #1）
- **阶段 2（M1-B）**：全屏绘本游戏级前端主舞台（四类正交展示 + 活伙伴波波 + 人工选课 + 家长看板 + 护眼休息）
- **阶段 3（M1-C）**：首批 6 个通用 HTML 交互模板（严格按 Schema 解耦，带音效/动效与 iPad 真机截图验收）
- **阶段 4（M2）**：大纲 → 课程包生成管道（`curriculum/age-4-5.yaml` + 生成校验 + 首期 12 周课程包 + 童趣配音预生成）
- **阶段 5（M3）**：状态注入桥（静默同步 + 4 类黄金触发）+ 对接同路动态站点与站点授权模型（AI 快速导航与现场改题）
- **阶段 6（M4）**：真机 iPad 全屏试玩打磨 + 家长统计看板深化 + 正式站点转正上线
