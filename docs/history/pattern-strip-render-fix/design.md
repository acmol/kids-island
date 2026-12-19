# 目标 #697 设计说明：「排排队找规律」（pattern_strip）渲染缺陷根因修复

## 1. 问题现象与根因
线上 `https://kids-island.tonglu.ai/` 实测复现了用户在桌面、iPad 横竖屏与手机窄屏下看到的现象：规律格与选项按钮一片空白、上方题目文字被顶出裁切或撞入顶栏、窄屏长队列左右溢出。定位出 4 项根因：

1. **CSS 百分比 `padding` 导致 SVG 内容盒塌陷为 0×0~7×7 px**：
   `templates_src/pattern_strip.src.html` 中 `.cell { padding: 12%; }`、`.cell.blank { padding: 8%; }`、`.opt { padding: 14%; }` 按 CSS 规范以父容器（`.strip` 宽 704~957px / `.tray` 宽 270~360px）宽度计算内边距，单边达 79~108px，超过 `--cs`（≤100px），在 `box-sizing: border-box` 下把 `.cell` 撑爆冲出木板、将 `<svg>` 压成 0×0px，同时把 `.opt` 内 `<svg>` 压成 0~7px 且缺少 flex 居中。
2. **容器纵向溢出导致题目文字被顶出视口顶部 & 底部遮挡提示条**：
   膨胀后的 `.cell` 与换行的 `.tray` 撑爆 `.main`，将 `.prompt` 顶至 `y=-9px`（上半截裁出视口）或撞入 `.top`，底部 `.tray` 覆盖 `.dock` 波波提示条。
3. **窄屏与 8~9 格长队列水平溢出**：
   `--cs` 下限写死 `54px`、未按可用高度约束且无 `resize` 监听，390px 窄屏下 6/8/9 格分别溢出 36~216px，问号空位飞出屏幕外。
4. **玩法自解释性与对比度不足**：
   无默认操作指引，`.prompt` 缺少高对比度衬底胶囊，浅色 SVG（如 `cloud:white`）在白底按钮上层次偏弱。

## 2. 修复方案与设计取舍
- **仅改 `templates_src/pattern_strip.src.html` → `templates/pattern_strip.html`**（零冲突隔离，不触碰 `kit.css`、`block_maze` 及其他并行模板）。
- **自身尺寸变量驱动内边距**：`.cell` 使用 `padding: calc(var(--cs) * .13)`，`.cell.blank` 使用 `padding: calc(var(--cs) * .09)`，`.opt` 使用 `display: inline-flex; width: var(--os); height: var(--os); padding: calc(var(--os) * .14)`，并给 `.tok svg` 添加轻阴影 `drop-shadow(0 2px 3px rgba(0,0,0,.14))` 增强浅色图形辨识度。
- **宽高双约束自适应布局 `layoutSizes()` + `resize` 监听**：根据 `main.clientWidth`、`main.clientHeight`、实际题干高度、格子数 `n` 与选项数动态计算 `--cs`、`--gap`、`--spad`、`--svpad`、`--os`、`--tgap`，确保 6~14 格在 390px~1280px 全视口下零溢出、零裁切，且 `.bracket` 严格使用 `--cs` 与 `--gap` 与队列像素级对齐。
- **一眼看懂玩法**：`.prompt` 改为高对比度圆角胶囊（适配 `meadow`/`ocean`/`forest`/`night` 四主题），默认文案明确动作与目标（“找找排队的规律，点下面选出「？」是谁！”），下方选项区增加轻巧引导标签（“点一点下面的选项，补到「？」里：”）。

## 3. 回滚策略
若上线后出现异常，可通过 `rollback_site` 一键回滚至上一个正式版本（`v4`，镜像 `ghcr.io/acmol/kids-island-backend:25628ba64ef8b09004277c7db98cf2579537d5e6`），或 `git revert` 本 PR 提交后重建发布，不影响 `/data/kids.db` 与私有访问配置。
