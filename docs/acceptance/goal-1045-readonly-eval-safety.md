# 目标 #1045 验收文档：`stage_eval(readonly: true)` 只读校验优化与命中词可观测性

## 验收范围
- 仓库：`acmol/kids-island`
- 核心文件：
  - `backend/app/eval_safety.py`
  - `backend/app/main.py`
  - `frontend/js/voice-stage-bridge.js`
  - `frontend/js/stage-eval-action.js`
  - `backend/tests/test_goal1045_readonly_eval_safety.py`
  - `frontend_tests/test_goal1045_readonly_eval_e2e.py`

## 验收核对项
1. **纯读取精准放行**：Task 2100 两条真实探测片段以及 `location.href`/`pathname`/`search`/`hash`/`origin`、`document.title`、`el.outerHTML`、`el.innerHTML`、`history.length`/`state`、`localStorage.getItem`/`key`/`length`、`sessionStorage.getItem`、无默认值解构、模板插值静态等号，在前后端双层校验中全部判 `readonly=True` 放行，绝不触发 `tainted_by_ai` 或污点角标。
2. **写操作与绕过严格拦截**：`document.title =`、`el.outerHTML =`、`el.innerHTML =`、`el.style.* =`、`location =`、`location.href =`、`location.assign/replace/reload(...)`、`history.pushState/replaceState/back/go(...)`、`localStorage.setItem/removeItem/clear/foo=/['a']=`、`sessionStorage.setItem`、`document.cookie`、`indexedDB`、别名/解构/括号绕过、模板插值藏写操作、`setAttribute`/`appendChild`/`remove`/`click`/`fetch`/`XHR`/`postMessage`/`eval`/计算属性调用，在前后端全部拦截返回 `readonly_violation`。
3. **报错指明命中词**：触发 `readonly_violation` 时，前后端响应均包含 `matched_rule`、`matched_token`、`reasons`、`matches` 且 `message` 可读列出命中的规则名与代码片段。
4. **前后端镜像一致 & 门禁全绿**：`backend/tests/test_goal1045_readonly_eval_safety.py`、`frontend_tests/test_goal1045_readonly_eval_e2e.py`、全量 `pytest`、`build_frontend.py --check`、V1~V26 及体验质量门禁、`build_site_zip` + `verify_site_release` 全部通过。
5. **线上正式站验证**：CI 全绿合入 `master` 后发布至 `https://kids-island.tonglu.ai/`，验证权限与 `Permissions-Policy` 完好，并在真实线上站隔离会话完成 Playwright 实测与脱敏截图。
