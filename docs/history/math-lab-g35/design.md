# 启蒙岛高阶计算与数论实验台设计（#809 / #790 G-P1-04）

## 1. 背景与目标
承接 `#790` K–G5 综合教学大纲路线图 **`G-P1-04`**（前置 `#793` 知识图谱底座及 `#794`–`#802` 均已合入上线至正式站 v37，主干基线 `bc63fcd`，全站 699 关），补齐小学三年级至五年级（`grade3`、`grade4`、`grade5`）分数、小数、运算律、质数数论与简易方程五大高阶计算互动实验玩法。

## 2. 5 合 1 绘本互动实验室模板 `math_lab_g35`
源码 `templates_src/math_lab_g35.src.html` 经 `tools/build_templates.py` 内联构建为自包含模板 `templates/math_lab_g35.html`，配套严格 JSON Schema `templates/schemas/math_lab_g35.json` 与 5 模式示例 `templates/schemas/examples/math_lab_g35.json`。全模板零外部 CDN、零内联事件、全量 `textContent` / `escHtml` 防 XSS，采用“**① 动手操作数学实验室教具验证 → ② 解锁并确认数学结论**”两步闭环：
1. **分数切分通分器（`fraction_lab`，G3–G5）**：支持披萨圆盘/巧克力条自由切分与涂色（`build`）、分子分母同除公因数等值约分（`simplify`）、通分切齐比较大小（`compare`）与同/异分母分数拼盘加减（`add_sub`）。
2. **小数点滑轨（`decimal_rail`，G3–G5）**：千位至千分位十进位值表 + 魔法小数点滑轨，支持左右滑动放大/缩小 10/100/1000 倍（`shift`）、锁紧小数点中轴线对齐加减（`add_sub`）以及小数放大成整数再精准归位的乘除实验（`mul_div`），全程使用精确字符串位移杜绝浮点精度误差。
3. **乘法分配律矩形拼合（`area_distributive`，G3–G4）**：支持大矩形沿虚线拆分求面积和（`split_add`）、两块同高矩形提取公因数磁吸拼合或裁剪（`merge_factor`）与黄金搭档结合律凑整百整千（`associative`）。
4. **埃拉托斯特尼质数筛网（`prime_sieve`，G5）**：10 列紧凑百数表网格，支持划除 1 后依次点亮质数并自动筛除全部倍数（`sieve_primes`，覆盖 20/30/50/60/100 以内质数与 51/57/91 合数陷阱），以及蓝橙双色因数网找最大公因数 GCD（`gcd_grid`）与青蛙跳格倍数网找最小公倍数 LCM（`lcm_grid`）。
5. **等式代数天平（`equation_balance`，G5）**：纯 SVG 绘本物理天平直观呈现未知数礼盒 `x`、金色数字砝码与粉色向上负常数气球；采用前后端同构线性等式状态机 `(lx, lc) = (rx, rc)`，**支持孩子按任意顺序对天平两边执行合法等式变换**（两边同减常数、同加常数、同减 `kx`、同加 `kx`、同除以公因数 `k`，以及撤销/重置），并提供单边失衡反例演示按钮，直到化简为 `x = ans`（或 `ans = x`）即时反馈解出未知数。

## 3. 确定性数学验算器与分年级关卡包
- 新增 `backend/app/math_lab_solver.py` 并集成至 `generator/validator.py`：使用 `fractions.Fraction`、`decimal.Decimal`、埃氏筛法与 `EquationState` / `apply_equation_step` / `verify_equation_path` 对全部 5 种教具的参数范围、分母非零、约分通分、小数精确有限解、分配律恒等、质数/GCD/LCM 及方程唯一正整数解与任意等式变换等价性进行严格校验。
- 新增 `courses/island/weeks/math_lab_g35.json`（Week 87–91，G3–G5 共 27 关 / 81 轮，全站 699 → 726 关，100% 含 `#735` 多知识点 Meta），全面覆盖 `G-P1-04` 全部 4 个目标模块（`g3.math.multidigit_fraction_decimal`、`g4.math.bignum_laws_decimals`、`g5.math.decimal_fraction_number_theory`、`g5.math.equation_geometry_volume`），数学学科 KP 实体覆盖率由 70.0% 提升至 92.0%。

## 4. 合规、安全与 `system_prompt <= 4000` 守卫
- 遵守 `#737` 单关按需懒加载（目录不返回 `args`，模板支持 Gzip + ETag 304）、`#713` 通关主动通知助手、`#714` 星星激励、`#707`/`#722` 语音静音门控与静默点击双通。
- 静态直访 `courses/island/weeks/math_lab_g35.json` 与路径穿越均返回 404；接入 `director.py`、`main.py` 路由及 `tonglu.py`/`site.json` 三处 `system_prompt` 严格一致且 `<= 4000` 字符。
