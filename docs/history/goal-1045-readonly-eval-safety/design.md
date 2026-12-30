# 目标 #1045 设计说明：优化 `stage_eval(readonly: true)` 只读校验与命中词可观测性

## 1. 问题背景与引入提交（#662 / #669）

- **用户原话**（Task 2100 实测反馈；属主于 Task 17 2026-12-30 授权启蒙岛自治推进）：
  > 4. 只读探查误判写操作：stage_eval(readonly:true) 只要代码里出现 location/title/outerHTML 等词就被判 readonly_violation，建议放宽只读白名单或在报错里指出命中关键词，避免助手排查时污染会话。
- **引入 commit**：`dc00cfd5cbed4333775cc6648caf5a62c680e478`（PR #88，合入于 `2026-12-29T02:54:58+08:00` = `2026-12-28T18:54:58Z`）。
- **事发时间线**：Task 2100 于 `2026-12-29T23:47:08Z`–`23:49:48Z`（线上 v85 部署于 `2026-12-29T23:10:48Z` 之后）多次触发：
  - `return {url:location.href, host:document.title, hasShell: !!document.getElementById('app'), txt: document.documentElement.outerHTML.length, head: document.documentElement.outerHTML.slice(0,300)};` 被判 `readonly_violation` 且返回无命中词固定文案。

## 2. 根因分析

1. **粗粒度标识符黑名单误伤纯读取**：`backend/app/eval_safety.py` 与 `frontend/js/voice-stage-bridge.js` 使用 `\b(?:localStorage|sessionStorage|indexedDB|cookie|history|location)\b`，导致 `location.href`/`location.pathname`/`history.length`/`localStorage.getItem(...)` 等纯只读访问无差别被拒。
2. **模板插值与解构误判**：含 `${...}` 的模板字符串原样保留静态文本，使 `` `title=${document.title}` `` 的静态 `=` 触发 `assignment_expression`；无默认值解构 `const { title } = document;` 亦被误判。
3. **报错黑盒无命中词**：前端主通道 `frontend/js/stage-eval-action.js` 仅调用返回布尔值的 `isReadonlyJsSnippet(code)`，拦截后只返回固定文案，完全不告知命中的规则名与关键词/片段。

## 3. 核心设计（前后端 100% 镜像同步）

1. **受保护全局对象严格白名单校验**（堵死别名与解构绕过）：
   - `location`：仅放行直接访问只读属性 `href|pathname|search|hash|origin|protocol|host|hostname|port` 且不紧跟赋值/复合赋值/`++`/`--`；裸引用（如 `const l = location`、`const { assign } = location`、`(location).href`）、赋值（`location =` / `location.href =`）或方法调用（`assign`/`replace`/`reload`）全部拦截为 `navigation_mutation`。
   - `history`：仅放行直接只读访问 `length|state|scrollRestoration`；其余全部拦截为 `navigation_mutation`。
   - `localStorage` / `sessionStorage`：仅放行 `getItem(...)` / `key(...)` / 只读 `length`；写入/删除/清空/属性赋值/裸引用全部拦截为 `storage_write`。
   - `indexedDB` 与 `cookie`：继续严格拦截为 `storage_write`。
2. **词法剥离升级与显式 DOM 属性写规则**：
   - 状态机剥离注释、单双引号字符串及模板字面量静态文本，同时递归保留 `${...}` 内真实表达式接受全量审计。
   - 新增 `dom_property_write` 显式匹配 `document.title =`、`el.outerHTML =`、`el.innerHTML =`、`el.style.* =`、`el.dataset.* =`，避免只返回泛化的 `assignment_expression`。
   - 放行无默认值对象/数组解构声明初始化，保留含 `=` 默认值解构的拦截。
3. **结构化命中诊断响应**：
   - 后端 `ReadonlyViolationError(ValueError)` 与 HTTP 422 `detail`、前端 `inspectReadonlyJsSnippet(code)` 与 `runStageEvalAction` 统一返回 `matched_rule`、`matched_token`、`reasons`、`matches`（最多 5 条）及可读 `message`（内含命中的规则名与代码片段）。
   - 向后兼容：`isReadonlyJsSnippet(code)` 与 `ValueError` 异常基类完整保留；首屏打包产物 `frontend/dist/app.*.js` 0 字节增量（模块均按需懒加载）。
