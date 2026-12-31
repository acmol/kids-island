# 目标 #1094 验收基准：拼音标准普通话发音直放与连麦点击读题/听示范/听发音立刻出声

## 验收对照项
1. **拼音标准发音绝不交 AI 念成英文 A**：
   - 全部 18 节拼音课 126 条 `speak` 零裸拉丁字母（`validate_pinyin_pack_coverage().speech_clean.ok === True`）；
   - 无论连麦还是非连麦，进入或操作 `pinyin_magic` 任意模式均由页面本地直接播放标准普通话呼读音，严禁触发 `template_read_aloud` / `user_help_hint` 给 AI。
2. **用户主动点击读题 / 听示范 / 听发音 / 听读音立刻本地直放**：
   - 连麦态点击 `pinyin-s1-aoe` 的「听发音」「听示范」「🔊 读题」「大拼音卡」及跨模板（`science_lab` / `block_maze` / `count_bond` / `story_theater` / `hanzi_magic` / `english_phonics_lab` / `speak_quest`）的读题/示范按钮，0 延迟触发本地播放且 0 条 `template_read_aloud` 误发；
   - 非拼音关进关自动读题在连麦态仍保持方案 A；AI 说话期保持零叠音与毫秒级打断；底部字幕保持 `#950` 独占；盲听保持 `#702` 零泄题。
3. **测试与正式站上线**：
   - 全量后端单测 + 反向变异验证 + 前端 E2E + 全套静态门禁 + 云端 CI 全绿；
   - 正式站 `https://kids-island.tonglu.ai/` 更新生效，保持私有访问（匿名 302）、`Permissions-Policy: microphone=(self)`、4 项权限 approved、`/data/kids.db` 17 表零污染。
