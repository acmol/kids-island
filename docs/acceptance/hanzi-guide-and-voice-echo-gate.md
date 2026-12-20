# 目标 #745 验收清单：「活画魔法剧场」视觉引导、通话防回声协调与 `speak_quest` 单通道分流

## 1. 自动验证项（本地 + 线上 `https://kids-island.tonglu.ai/`）
- [x] `backend/tests/test_hanzi_magic.py`：全 12 周与体验包 `hanzi_magic theater` 前 4 框 `spell_cue` 唯一、非占位词、零泄字 + 反向变异验证（故意恢复占位词或泄字时校验器必报错拒绝）。
- [x] `frontend_tests/test_goal745_hanzi_guide_and_voice_gate.py`：
  - `w01-literacy-magic` 常开语音通话态全流程通关（阶段①步骤引导 → 阶段②4 个图画剪影框+序号+脉冲高亮+手势指引+拖拽/点击 → 阶段③AI 错峰不叠音+自动出题+再播一遍+上行麦暂停/恢复+双层零泄题）；
  - 20s 定时循环催促彻底关闭且 `idle_nag` 严格 0 发声；
  - `flash_card` 通话期「听一听」「再听一遍」与盲听出题正常发声且零泄题；
  - `speak-word-05`（「弯弯月亮」「小小水滴」「闪闪星星」）冷启动延迟 SDK 校准 + 念对 0 发 AI、念错转交 AI + 通关恢复上行麦；
  - iPad 竖屏（768×1024）、移动端（390×844）与纯静音态独立可玩，零水平溢出、零 `pageerror`、零 404。
- [x] 既有回归全绿：`backend/tests/` 全量 + `test_hanzi_magic_e2e.py` + `test_voice_call_mute_regular_tts.py` + `test_speak_quest_voice_routing.py` + `test_lazy_loading_1mbps_e2e.py`。
- [x] 安全验证：恶意 SVG XSS 净化零执行、双层盲听零泄题、家长锁 `data-supai-private` 隔离、敏感词脱敏。
- [x] 线上 `https://kids-island.tonglu.ai/` 新版本部署上线实测与修复前后对比截图，私有属性与 `/data/kids.db` 保持不变。

## 2. 上线后真机复核项（AI 客观无物理真机，不阻塞通过与合并）
- 物理 iPad / 手机扬声器播放教学读音与「再播一遍」时的声学主观音量及通话防回声实际听感；
- 物理麦克风在真实环境开口跟读 `speak-word-05`（「弯弯月亮」「小小水滴」）时各浏览器（Safari / Chrome）本地 ASR 识别率。
