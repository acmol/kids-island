# 启蒙岛阅读策略小侦探设计（#845 / #790 G-P1-06）

## 1. 背景与目标
承接 `#790` K–G5 综合教学大纲补齐路线图 `G-P1-06`（基线 `b7f257d`，已含 `#809`/`#812`/`#821`/`#837`/`#843`，全站 726 关），补齐小学 3–5 年级（`grade3_up` 至 `grade5_down`）统编版语文三大核心阅读策略单元与实用性说明文阅读互动玩法。

## 2. 绘本侦探风模板 `reading_detective` 四大可动手策略模式
源码 `templates_src/reading_detective.src.html` 经 `tools/build_templates.py` 内联构建为自包含模板 `templates/reading_detective.html`，JSON Schema 为 `templates/schemas/reading_detective.json`。全部纯原创故事/科普短文与内联 SVG 探案图标，拒绝枯燥整段文字 + 纯 ABCD 选择题：
1. **预测小侦探（`predict_clue` · G3 统编三上预测策略）**：采用“分段解锁短文 → 放大镜圈画原文依据线索 → 解锁预测卡 → 翻开封存后续对照”三步探案闭环，未圈齐线索前预测选项保持锁定。
2. **提问批注本（`question_note` · G4 统编四上提问策略）**：提供三色提问便签（🔵内容提问 / 🟠写法提问 / 🟢联系生活启示），先将便签按角度贴到对应句段上，再解锁并筛选最有价值的探究问题。
3. **速读追光灯（`speed_spotlight` · G5 统编五上提高阅读速度）**：温和护眼聚光灯逐句束推进（可选 220/300/380 字/分节奏，防回读柔光遮罩，非压迫倒计时），读完解锁中心句/关键信息/名著人物思辨速答卡，并实时展示“有效阅读速度（字/分）+ 理解正确率（%）”双指标。
4. **说明方法解剖台（`expository_lab` · G3–G5 实用性说明文）**：支持将“列数字 / 作比较 / 打比方 / 举例子”徽章拖放或点贴到短文对应句子上（自动高亮原文线索短语并弹出表达效果），配对完成后解锁并锁定本段中心句（兼容段首总起与段尾总结）。

## 3. 确定性校验器与 G3–G5 原创关卡包
- 新增 `backend/app/reading_detective_validator.py` 并集成至 `generator/validator.py`，对全部 4 种模式的段落/句子/语块索引边界（`0 <= idx < len`）、线索/便签/说明方法标签集合、`clue_phrase` 原文子串存在性、`target_cpm` 合理区间及答案 ID 唯一非空进行确定性校验。
- 新增 `courses/island/weeks/reading_detective.json`（Week 101–104，4 周 × 6 关 = 24 关 / 48 篇 100% 原创短文与公版名著原创思辨改编，零搬运版权课文原文），全站由 726 关扩至 750 关（100% 含 `#735` Meta），同时将语文学科 `literacy` 权威知识点实关覆盖率由 38/42（90.5%）提升至 **42/42（100.0%）**。

## 4. 安全、音频仲裁与 `system_prompt <= 4000` 守卫
- 完整复用 `kit.js` 的 `#821`/`#837` 单一音频仲裁委托（`stage.demo_speak`）、`#713` 通关通知、`#714` 星星激励与 `#737` 按需懒加载（目录不返回 `args`，模板支持 Gzip + ETag 304）。
- 零外链、零内联事件、全部动态文本使用 `textContent` 防 XSS；静态直访 `courses/island/weeks/reading_detective.json` 返回 404。
- 接入 `director.py`、`main.py` 路由及 `tonglu.py` / `site.json` 三处 `system_prompt`，严格一致且保持 `<= 4000` 字符守卫。
