# 语音答题关（`speak_quest`）单通道语音分流验收清单（#722）

## 1. 功能验收项
1. **进入 `speak_quest` 临时暂停 AI 语音上行 + 能力探测**：
   - 在 #699 常开语音通话活跃态下进入 `speak_quest`（如 `speak-word-01`、`speak-word-04`、`speak-energy-01`），前端自动暂停向外部 AI 直发麦克风上行（优先探测 `setUplinkPaused` → `setMicPaused` → `pauseUplink`，当前线上优雅降级至原生 `setMuted(true)`；直连 `VoiceCallClient` 冻结 PCM16 二进制上行帧）；
   - 通话 WebSocket 连接与 AI 语音下行播报保持不断开；
   - 离开关卡（切关/回陪伴/页面卸载）或整局通关（`finished: true`）后，自动无感恢复 AI 语音通话上行。
2. **本地优先判题 + 命中 0 发 AI + 未命中/求助带上下文转交 AI**：
   - 父窗口单路本地 ASR（`SpeechRecognition` / `webkitSpeechRecognition`）识别孩子语音并送入 `speak_quest` 本地宽松匹配判题；
   - **命中答案 / 答题成功**：直接就地过关并触发游戏反馈，向 AI 助手转发次数严格为 0；
   - **未命中 / 读错 / 求助 / 闲聊**：附当前关卡名、题号、目标词/拼音/含义极简上下文（`<= 220` 字）转发给常驻站点助手（`SupaiSdkBridge.pushState({ notifyAgent: true, summary })`，无 SDK 降级走后端事件），并具备 `utteranceId` 去重、2.5s 文本去重与 1s 频率节流；
   - 助手通过下行语音开口教读期间，本地 ASR 自动暂避回声，播完冷却后再恢复监听。
3. **协同细节验证**：
   - `speak_quest` iframe 具备 `allow="autoplay; microphone"` 且严格保持 `sandbox="allow-scripts"`（无 `allow-same-origin`）；普通 AI HTML 沙箱保持 `allow="autoplay"`；
   - 点击「听波波示范」播音期间同时暂避本地 ASR 与保持 AI 上行暂停；在 `speak_quest` 内示范播完后继续保持 AI 上行暂停、仅恢复本地 ASR，绝不误放开双路拾取。
4. **安全验证**：
   - 伪造跨源/非活跃 iframe 的 `stage.voice_judge` 被拒绝；
   - 敏感凭据样式（`Bearer` / `supai_session` / `parent_token`）与控制字符转发前自动脱敏与限长；
   - 来自 `agent_action` 的判错不回环重发给 AI。
5. **测试、CI 与发布上线**：
   - 先红后绿回归测试 + 变异验证 + 后端全部单测 + 前端语音相关 E2E + GitHub Actions CI 全绿；
   - 以 `full` 模式发布更新 `https://kids-island.tonglu.ai/`，完整保留 `#699` 权限声明与 `/data/kids.db` 持久化数据，并完成线上真站核对与截图。
