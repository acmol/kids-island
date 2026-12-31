# 目标 #1076 设计说明：《魔法神笔造物主》（`ai_magic_studio`）

## 1. 游戏定位与核心循环

《魔法神笔造物主》将幼儿与小学低中段儿童的语音想象力与随手涂鸦直接转化为可交互、会发光动画、能闯关的绘本级矢量舞台：

1. **第 1 阶段 · 奇思妙想造物台**：孩子可通过语音口述（如“变一只戴宇航员头盔、背着彩虹喷气背包的机械小恐龙”）、神笔画板随手涂鸦或点击魔法部件箱/配色特效卡组合专属作品，每项创意即时化作底部发光「魔法咒语槽」词牌并伴有 0ms 音效与语音播报；
2. **第 2 阶段 · AI 即兴冒险挑战**：达成 2 项造物创意后解锁 2 关冒险挑战——AI 可依据孩子作品现场调用 `spawn_quest` 编出专属挑战，孩子再次出点子或点魔法装备/闯关按钮触发舞台升级特效，完成 2 枚冒险印章后颁发「魔法造物大师徽章」并结算星星。

## 2. AI 实时造物协议（`stage_context` + `stage.act`）

- `stage_context` 实时同步：`studio_theme`, `phase`, `scene`, `creature`, `creature_name`, `palette`, `parts`, `effects`, `spells`, `doodle_strokes`, `custom_svg_count`, `quests`, `active_quest`, `can_finish`, `supported_actions`。
- `stage.act` 支持动作：`conjure_creature`、`add_part`、`set_style`、`cast_effect`、`set_scene`、`spawn_quest`、`complete_quest`、`render_custom_svg`、`ai_comment`、`show_hint`、`read_aloud`、`reset`。

## 3. 动态 SVG 防 XSS 白名单安全架构

`render_custom_svg` 严禁将不可信文本/SVG 直接写入 `innerHTML`，统一经过离线 `DOMParser` + 纯白名单 `document.createElementNS(SVG_NS, tag)` 节点重建函数 `sanitizeCustomSvg()`：
- 仅放行几何/渐变/基础文本 SVG 标签（`svg/g/path/circle/ellipse/rect/polygon/polyline/line/defs/linearGradient/radialGradient/stop/text`）；
- 彻底剔除 `<script>`、`<foreignObject>`、`<iframe>`、`<object>`、`<embed>`、`<use>`、`<image>`、`<style>`、`<animate*>`、`<a>` 等危险节点；
- 过滤全部 `on*` 事件属性、`href`/`xlink:href`/`src`/`style` 及含 `javascript:`/`vbscript:`/`data:`/`expression(` 的属性值，所有文本使用 `textContent` / `createTextNode`。

## 4. 课程包与工程解耦

- 4 大主题工坊（`courses/island/weeks/ai_magic_studio.json`，`week=133`）：《星际神兽发明家》《深海超级潜艇工坊》《魔法树屋建筑师》《未来超级发明展》（覆盖 4–10 岁）。
- 全量纳入 `#1069` 全关卡纯点击通关回归（`science_ai` 分组）、`#1079` 零识字全语音 K1~K5 守卫、`#979/#980` 双视口防遮挡矩阵与 `#1002` `site.json` 预算治理（3389 ≤ 3400）。
