# 目标 #1096 验收文档：语音播报三通道路由契约与拼音发音九期防复发护栏（VA1~VA6）

## 1. 验收范围
- 完整 `#662/#669` 深度复盘文档：`docs/postmortems/goal-1096-voice-routing-and-pinyin-13-faults-reflection.md`（含 13 次故障总表、精确引入 commit 与时间线、Task `#3194` 脱敏原始日志、单边拉锯根因分析与清债路线）。
- 仓库防坑规范同步更新：`docs/voice-wakeup-cross-repo-guide.md` 与 `docs/design/voice-audio-wakeup-invariants.md`。
- 声明式三通道音频路由契约与九期门禁：`tools/voice_audio_routing_contract.json`、`tools/check_voice_audio_routing_guardrails.py`、`tools/voice_audio_routing_baseline.json`，接入 `.github/workflows/backend-tests.yml`。
- 先红后绿单测、真实事件流回放、12 项定向反向变异击杀与安全验证：`backend/tests/test_goal1096_voice_audio_routing_guardrails.py`。

## 2. 验收检查项
1. **零冲突边界**：`git diff --name-only` 与 `#1094`（Task `#3230`）在改运行时热点文件严格零冲突；`python tools/build_frontend.py --check` 与 `python tools/build_templates.py --check` 全绿。
2. **先红后绿与棘轮基线核验**：
   - 默认模式 `python tools/check_voice_audio_routing_guardrails.py` 退出码 `0`（`blocking=0`，精确锁定 25 条在途/存量债务，0 退役残账）；
   - 严格模式 `python tools/check_voice_audio_routing_guardrails.py --strict-no-debt` 退出码 `1`，精准暴露当前 `master` 上 `#1094` 的 3 条 `VA2` + 20 条 `VA3` 与全仓 2 条 `VA5` 缺陷（先红证据）；
   - Task `#3194` 真实事件序列回放测试先红（复刻 `master` 缺陷路由器）后绿（三通道契约合规路由器）。
3. **定向反向变异击杀（12 项全红灯拦截）**：
   - 在独立 `tmp_path` 副本中分别注入 12 项变异（篡改 `VA1` 契约允许主动点播转 AI / 允许拼音裸字母走 AI、恢复 `VA2` 连麦一刀切静音 / 恢复 `template_read_aloud` 反冲 / 恢复 `btn-.*hear` 误捕获、在 `VA3` 拼音课程包新增裸拉丁字母课 / 删拼音通道标识、破坏 `VA4` 仲裁/打断、破坏 `VA5` `kit.js` `userInitiated` / 删模板 `setReadAloud`、删 `VA6` CI 接线 / 删复盘关键条款），每项均必须返回非 `0` 退出码并精准命中目标规则 ID。
4. **安全验证**：
   - 校验 `AudioArbiter` 敏感凭据脱敏正则、`stripSayPrefix` 协议清洗、`action-sync.js` 家长私密层与盲听禁用词脱敏守卫均在线且变异必红；
   - 校验契约校验器对非法 JSON 契约安全报错不崩溃。
5. **CI 全绿与启蒙岛正式站只读状态核验**：
   - GitHub Actions `backend-tests` 与 `frontend-tests`（8 分片 + `e2e-summary`）全绿后 squash 合并并删除源分支；
   - 启蒙岛正式永久站 `https://kids-island.tonglu.ai/` 只读权限/版本核验完好，`/data/kids.db` 零污染，未触碰 `test.simishu.ai` 或 `acquire_test_env`。
