# 目标 #1144 验收文档：禁止语音听到数字自动乱放东西与误点答案

## 验收项清单
1. **`count_bond` 真实日志回放（`w03-math-compare`）**：语音通话收到「3+几=5」「三加几等于五呀」「已经有了 3 颗，再加几颗变成 5 颗？」「一二三四五」「三」「四」「六」等终态与流式片段时，右盘物品数保持 `0`、「凑好啦」点击次数 `0`、`stage.wrong` 次数 `0`；手动点篮子放 2 颗并点「凑好啦」正常过关。
2. **全仓 28 模板盘点与同源修复**：`flash_card` 测验态与 `pattern_strip` 收到被动语音转写时 0 误点、0 自动填图；显式 AI `stage.act("voice_answer")` 仍正常工作。
3. **双层流式拦截与解析护栏**：`VoiceCallClient.onTranscript` 与 `Kit.VoiceCall._onParent` 拦截 `isFinal=false`；`Kit.voiceMatch.parseNumber` 拒识 17 组算式/问句/多数字/长句/虚词负例并保持 12 组既有合法单数字单测全绿。
4. **产物、静态门禁与线上实测**：`build_templates.py --check`、`build_frontend.py --check`、全部 16 项静态门禁、全量后端与前端分片 CI 全绿；发布至正式站 `https://kids-island.tonglu.ai/` 后在真实登录态浏览器实测 `w03-math-compare` 不再自动乱放东西并留存截图。
