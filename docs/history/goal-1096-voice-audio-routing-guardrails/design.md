# 目标 #1096 设计说明：声明式三通道音频路由契约与九期防复发护栏（VA1~VA6）

## 1. 设计目标与边界
- **目标**：针对近 14 天启蒙岛 `voice_site_wakeup` 域累计 13 次重复故障（重点串联 `#987/#989/#1010/#1043/#1064/#1069/#1094`），建立机制层「声明式三通道音频路由契约 + 静态/语义门禁 + 真实事件回放 + 定向反向变异击杀」，终结“修防双播误杀主动点播”与“修自动读题误推拼音给 AI 念成英文”的反复拉锯。
- **与 `#1094`（Task `#3230`）并行零冲突边界**：本目标聚焦机制层复盘与自动化门禁，不触碰 `#1094` 正在修改的运行时业务代码与打包产物（`frontend/app.js`、`frontend/js/action-sync.js`、`templates_src/pinyin_magic.src.html`、`courses/pinyin/course-pack.json`、`frontend/dist/*`），通过 `tools/voice_audio_routing_baseline.json` 棘轮基线精确锁住在途债务并严禁任何扩张。

## 2. 核心设计产出
1. **声明式契约真相源**：`tools/voice_audio_routing_contract.json`
   - 显式定义三大正交音频通道（`user_explicit_click` / `pinyin_phonetic` / `auto_enter_prompt`）在连麦与未连麦态下的强制行为矩阵、显式播音按钮防误伤清单、裸拉丁字母拼音检测正则及 4 项安全脱敏不变量。
2. **九期防复发门禁脚本**：`tools/check_voice_audio_routing_guardrails.py`（`VA1~VA6`）
   - 导出 `evaluate_audio_route(contract, event)` 纯函数路由判定器，支撑真实事件序列回放与回归断言；
   - 跨 `frontend/app.js`、`action-sync.js`、`audio.js`、`audio-arbiter.js`、`templates_src/kit.js`、全量 24 套 `templates_src/*.src.html` + `stage_count.html` 及 `courses/pinyin/course-pack.json` 18 课执行静态与语义校验；
   - 支持默认棘轮模式（`RATCHET`）与严格零债务模式（`--strict-no-debt`），其中 `VA1` 与 `VA6` 始终强制严格零债务。
3. **CI 门禁接线**：`.github/workflows/backend-tests.yml` 追加 `python tools/check_voice_audio_routing_guardrails.py` 步骤。
4. **先红后绿回归、真实日志回放与 12 项定向反向变异击杀**：`backend/tests/test_goal1096_voice_audio_routing_guardrails.py`。
5. **深度复盘与项目规范沉淀**：
   - `docs/postmortems/goal-1096-voice-routing-and-pinyin-13-faults-reflection.md`
   - 更新 `docs/voice-wakeup-cross-repo-guide.md` 与 `docs/design/voice-audio-wakeup-invariants.md`
   - `docs/acceptance/goal-1096-voice-audio-routing-guardrails.md`
