# 目标 #702 验收对照：全新绘本级三合一趣味识字玩法（`hanzi_magic`）

## 验收范围与核对清单

1. **三套全新趣味识字玩法全部上线供试玩挑选**：
   - `courses/island/weeks/hanzi_magic.json`（Week 3「汉字魔法岛 · 三套全新识字玩法」共 6 关）：
     - 活画魔法剧场：`hanzi-theater-nature`、`hanzi-theater-garden`
     - 汉字积木造字工坊：`hanzi-blocks-huiyi`、`hanzi-blocks-radicals`
     - 魔法手电筒全景寻字：`hanzi-flashlight-forest`、`hanzi-flashlight-farm`
   - `courses/age-4-5/course-pack.json`：全 12 周 64 字全部配备全新 `hanzi_magic` 关卡，且全部 60 道既有 `flash_card` 听音题同步修复至 0 泄题。
2. **前置教学 → 后置零泄题盲听闭环**：
   - 全部 3 套玩法均先完成交互教学与趣味互动，再自然衔接盲听找字；
   - 盲听作答前，iframe 非选项卡区域与父舞台底部字幕轨均不含目标汉字、目标拼音或剧透词，并自动拦截外部含目标字的 `subtitle.speak` 推送；答对后才亮出字义图画/拼字公式。
3. **标准化多知识点 `meta` 字段（对接 `#735`）**：
   - 所有新建 `hanzi_magic` 关卡均携带 `meta: { category, knowledge_points[>=4], difficulty, age_range, play_mode }`，且 `/api/courses/{pack_id}/catalog` 透传返回。
4. **多视口与安全边界**：
   - iPad 横屏 `1024×768` 与竖屏 `768×1024` 零滚动零裁切，支持 Pointer Events 真实拖拽与点击双操作；
   - 全内联 SVG 零外链，恶意 `<script>` / `onload=` SVG 经 `Kit.cleanSvg` 彻底净化零执行；静态直访 `/courses/island/weeks/hanzi_magic.json` 返回 404。
5. **并行兼容性**：
   - 严格通过 `#720`（零旧版 `island-hanzi*` / 「汉字找朋友」）、`#707`（语音通话静音常规 TTS）、`#713`（游戏结束通知）、`#723`（视觉一致校验）全量回归测试。
