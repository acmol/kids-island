# 启蒙岛数学逻辑思维游乐场设计（#802 / #790 G-P1-03）

## 1. 背景与目标
承接 `#790` K–G5 综合教学大纲路线图 `G-P1-03`（前置 `#793` 知识图谱底座及 `#794`–`#801` 均已合入上线至正式站 v36，基线 `bf641f3`，全站 675 关），补齐幼儿园大班（`preschool_5_6`）至小学五年级（`grade5`）经典数学逻辑与物理建模互动玩法。

## 2. 绘本物理建模模板 `word_problem_atelier` 六大教具机制
源码 `templates_src/word_problem_atelier.src.html` 经 `tools/build_templates.py` 内联构建为自包含模板 `templates/word_problem_atelier.html`，JSON Schema 为 `templates/schemas/word_problem_atelier.json`。每题均采用“**① 动手操作物理教具验证关系 → ② 自动解锁并选择算式与答案**”两步探索闭环，全部纯原创 SVG，零搬运商业原题：
1. **排队小队列（`queue_line`，K 大班–G2）**：支持前后人数求总数（防漏自己 `+1`）、从前从后排位求总数（双向扫描防重算 `-1`）、两人之间人数（高亮中间区间不含甲乙）。
2. **天平等量代换（`balance_sub`，K 大班–G3）**：纯 SVG 倾角反馈物理天平，支持一步比例代换、三物链式代换、图文和差/倍比联立代换，实时倾斜反馈直到指针归零平衡解锁答题。
3. **动态线段图（`bar_model`，G2–G4）**：支持和差（截齐等长分 2 份）、和倍（含几倍多几）、差倍（含几倍少几），通过切分等份与对齐尾巴段直观看到每份长度。
4. **鸡兔抬脚动画（`chicken_rabbit`，G3–G5）**：先吹哨触发全员抬脚假设法，再逐一转化兔子/大船/三轮车/乌龟并实时核对总脚数仪表盘，配平后解锁答题。
5. **双车相遇追及时间轴（`motion_timeline`，G4–G5）**：支持相向相遇（速度和）、同向追及（速度差）与 G5 火车过桥（桥长+车长），可拖动时间轴滑块或自动播放观察实时路程变化。
6. **植树间隔模型（`tree_interval`，G3–G5）**：支持直道两端都栽（`+1`）、只栽一端（`=间隔`）、两端不栽（`-1`）、封闭环形（`=间隔`）及双侧植树/反求全长，先选定规则再在树坑种满树苗解锁答题。

## 3. 确定性数学验算器与分年级关卡包
- 新增 `backend/app/word_problem_solver.py` 并在 `generator/validator.py` 注册集成，对全部 6 种教具的子题型条件、整除性、正整数唯一解、标答一致、选项唯一不重复及算式自洽进行确定性数学校验，杜绝出题算错或无解。
- 新增 `courses/island/weeks/word_problem_atelier.json`（Week 81–86，K 大班至 G5 共 24 关 / 72 轮，全站 675 → 699 关，100% 含 `#735` 多知识点 Meta），深度覆盖 `G-P1-03` 全部 6 个 `math_logic` 目标模块（`k56.math.bond10_ops10_shapes3d`、`g1.math.clock_money_logic`、`g2.math.measure_geometry_logic`、`g3.math.area_word_problems_g3`、`g4.math.modeling_trip_counting`、`g5.math.olympiad_prob_coding`）。

## 4. 安全、懒加载与 `system_prompt <= 4000` 守卫
- 遵守 `#737` 单关按需懒加载（目录不返回 `args`，模板支持 Gzip + ETag 304）、`#713` 通关主动通知助手、`#714` 星星激励、`#707`/`#722` 语音静音门控与静默点击双通。
- 纯内联 SVG，零外链、零内联事件、全部文本节点使用 `textContent` / `escHtml` 防 XSS；静态直访 `courses/island/weeks/word_problem_atelier.json` 返回 404。
- 接入 `director.py`、`main.py` 路由及 `tonglu.py` / `site.json` 三处 `system_prompt`，严格一致且保持 `<= 4000` 字符守卫。
