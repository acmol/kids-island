# 启蒙岛查字典小侦探与词语成语擂台设计（#801 / #790 G-P1-02）

## 1. 背景与目标
承接 `#790` K–G5 综合教学大纲路线图 `G-P1-02`（前置 `#791` 全量识字、`#792` 完整拼音、`#793` K–G5 知识图谱、`#796` 古诗词花园与 `#800` 句型语法医院均已合入上线至 v35，主干 655 关），补齐小学 2–5 年级查字典工具方法、多音字辨音与词语成语辨析实战。

## 2. 绘本模板 `idiom_vocab_arena` 四大互动机制
源码 `templates_src/idiom_vocab_arena.src.html` 经 `tools/build_templates.py` 内联构建为自包含模板 `templates/idiom_vocab_arena.html`，JSON Schema 为 `templates/schemas/idiom_vocab_arena.json`：
1. **音序查字典小侦探（`pinyin_dict`，G2–G3）**：三步绘本翻页字典——①点选大写音序字母（含平翘舌 Z/C/S 取首字母与零声母排雷）→ ②点选不带调音节索引条触发翻页动画 → ③在目标页码中结合生活词句选定准确字义。
2. **部首查字典工坊（`radical_dict`，G2–G4/G5 字源）**：四步拆解工坊——①拆选规范部首（覆盖左右/上下/半包围/全包围/独体字起笔与字源偏旁）→ ②在剩余笔画工坊核对“总笔画 − 部首笔画 = 剩余笔画”（支持 ± 计数器与快捷数字徽章双操作）→ ③拖动或点击放大镜在部首检字表中定位目标汉字 → ④结合语境选定字义。
3. **多音字变声剧场（`polyphone_theater`，G2–G5）**：双幕生活剧场 + 中央多音字变声徽章，孩子为不同词句语境贴上对应带调读音卡片点亮舞台与词义标签；支持语音朗读与通话静音门控下的静默点击双通。
4. **词语成语擂台（`vocab_idiom_arena`，G2–G5）**：严格与 `#796` 寓言成语剧场零重复，内置三种实战玩法：
   - `antonym_scale`（近义词/反义词配对天平，SVG 天平随配对动态平衡）；
   - `idiom_chain`（成语接龙灯笼桥，首尾同字高亮接龙）；
   - `context_arena`（语境填词与易错成语辨析，G5 关支持“先填词 + 再盖褒贬中性感情色彩印章”双步擂台）。

## 3. 分年级关卡包与覆盖度
- 新增 `courses/island/weeks/idiom_vocab_arena.json`（Week 71–74，G2–G5 共 20 关 / 80 轮，全站 655 → 675 关，100% 含 `#735` 多知识点 Meta）。
- 补齐此前未覆盖的 `literacy.dictionary_pinyin_radical`（语文实关覆盖由 37/42 提升至 38/42 = 90.5%），并深度覆盖 `literacy.polyphone_antonym_vocab`、`literacy.confusable_polyphone_g35`、`literacy.context_vocab_g35`、`literacy.homophone_idiom_g3`、`literacy.hanzi_evolution_etymology`。

## 4. 安全、懒加载与 v35 工程债修复
- 遵守 `#737` 懒加载（首页目录不返回单关 `args`，模板支持 Gzip + ETag 304）、`#713` 过关回调、`#714` 星星激励、`#707`/`#722` 语音不打架与静默点击双通。
- 纯内联 SVG，零外链、零内联事件、纯 `textContent` 防 XSS；静态直访 `courses/island/weeks/idiom_vocab_arena.json` 返回 404。
- 同步将 `backend/app/tonglu.py` 与 `site.json` 三处 `system_prompt` 由 4147 字符精简至 2989 字符（完整保留全部核心条款并纳入 `idiom_vocab_arena` 引导），新增 `len(system_prompt) <= 4000` 自动化单测守卫。
