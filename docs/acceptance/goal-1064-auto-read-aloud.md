# 目标 #1064 验收清单

1. **关通话态全模板进关/切题自动读题**：
   - `science_lab` `body-g3-life-02` 进关自动读第 1 题 `r.prompt`，完成第 1 题切第 2 题自动读第 2 题 `r.prompt`；
   - `data_chart_lab`、`geometry_sandbox`、`english_reader`、`hanzi_grade`、`hanzi_magic`、`pinyin_magic`、`count_bond`、`block_maze`（含点击积木报读）、`classify_lab`（含播报分类名）等进关与切题自动读题；
   - 全量 23 个模板顶栏具备大号「🔊 读题」重读入口（`data-testid="kit-read-aloud"`）且零新增常驻行、零横向溢出。
2. **开通话态严格方案 A（页面本地播报严格 === 0）**：
   - 进关、切题、点击「读一遍/读题」时页面本地 TTS 与 `<audio>` 播放次数严格为 0；
   - 播报/读题文本完整送达站点助手通道（含 `allowSilence: true`），底部字幕轨保持 Agent Say 独占（`#950`），盲听保持零泄题（`#702`）。
3. **任何本地播报毫秒级可打断**：
   - 开启通话、`onLocalSpeechInterrupt`、用户语音转录（即使在回声窗内）、AI 开口、切关/回首页均毫秒级停播清队。
4. **`stage.act read_aloud` 全链路打通**：
   - 彻底消除 `unknown_action:stage.act`，支持 `stage.act` / `stage_act` / `read_aloud` / `stage_command(op='stage.act')`，全量 23 模板可靠响应并回传清晰结构化状态。
5. **保持 `#821` 红线与工程门禁**：
   - 无“网站播报开关”，轻音效 SFX 保留；
   - `tools/build_templates.py --check`、`tools/build_frontend.py --check`、全部 11 项静态守卫、后端单测与 Playwright E2E 及线上正式站验收（含 `verify_site_release.py`、`/data/kids.db` 零污染、`#865` 探针）全部通过。
