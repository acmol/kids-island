# 目标 #697 验收对照：「排排队找规律」（pattern_strip）渲染修复

## 用户原话对照
1. “那个排排队找规律，那个上面好像那，你是不是东西什么东西缺失了？什么显示不全呀？”
2. “我觉得渲染上可能有些问题，我是看不懂这是在干啥，觉得应该是那个那个上面有些字啥都没显示出来。”

## 验收核对项
- [x] **改前实拍复现**：在线上 `https://kids-island.tonglu.ai/` 与本地服务对桌面（1280×800）、iPad 横屏（1024×768）、iPad 竖屏（768×1024）、手机窄屏（390×844）的全部 5 个 `pattern_strip` 关卡完成改前实拍与 DOM 诊断，证实全部 `.cell` SVG 为 `0×0px`、`.opt` SVG 为 `0~7px`、桌面 8 格关 `prompt.y=-9px` 裁切、窄屏队列溢出 36~156px。
- [x] **模板构建一致**：`python3 tools/build_templates.py --check` 退出码 0；仅修改 `pattern_strip` 相关文件，零冲突隔离。
- [x] **自动化先红后绿 + 变异验证**：`frontend_tests/test_pattern_strip.py` 在修复前 6/6 失败、修复后 6/6 通过；变异改回 `padding: 12%` 后明确捕获失败。
- [x] **安全验证**：恶意 `<img src=x onerror=...>` 注入到 `title`/`prompt`/`sequence` 均按纯文本转义不执行脚本；`/courses/age-4-5/course-pack.json` 保持 404；站点保持私有且 `/data/kids.db` 不变。
- [x] **线上发布与改后实拍**：PR 合入 `master`、CI 全绿、构建最新 GHCR 镜像并发布上线至 `https://kids-island.tonglu.ai/`，完成线上改后全视口实拍与对比验收。
