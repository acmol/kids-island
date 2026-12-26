# 目标 #917 验收清单：站点上下文 Push / Pull / 纠偏与统一开口总控

## 自动化验证命令
```bash
# 1. 目标 #917 后端与契约专项单测
python -m pytest backend/tests/test_goal917_agent_context_push_pull.py -v

# 2. 目标 #917 前端双视口 Playwright E2E（真实 uvicorn + SQLite + Chromium）
KIDS_SHOTS_DIR=artifacts/goal917 python -m pytest frontend_tests/test_goal917_agent_context_push_pull_e2e.py -v

# 3. 全量后端测试 + CI 分片覆盖校验 + 发布包防丢权守卫
python -m pytest backend/tests -q
python tools/e2e_shards.py --verify --total 4
python tools/build_site_zip.py --image ghcr.io/acmol/kids-island-backend:<sha> --out /tmp/site.zip
python tools/verify_site_release.py --zip /tmp/site.zip
```

## 验收核对项
1. `docs/design/agent-context-push-vs-pull.md` 完整阐述 Push / Pull / 纠偏三层准则、统一开口总控与 `acmol/supai` 跨仓耦合清单。
2. 前端 SDK Push 快照在首屏、切关、弹窗、家长锁、本地朗读、极长标题压力下始终 ≤200 字符 / ≤380 字节，100% 合法 JSON，无 `playtime`/`stars`/`stage_token`/`subtitle_text`/`endedAt`/`recent_actions` 等噪音字段。
3. 模拟平台 480 字符语音/diff 预算与 360 字符事件预算下零截断；走秒心跳与重复静默 `pushState` 零假 diff、签名去重生效。
4. 语音在线时 `advisory=true` 后台提示语仅静默更新字幕不本地硬播，并推送脱敏 `suggested_speech`（含“可沉默”提示）；语音离线时本地照常播报；盲听题与敏感凭据零泄露。
5. `site.json` 与 `backend/app/tonglu.py` 三处 `system_prompt` 字节一致且 ≤4000 字符；`state_summary_hint` 清晰说明直推字段、Pull 工具地图、`tool_search` 按需时机与沉默权。
6. 后端 `/api/agent/navigate`、`/api/stage/navigate`、`/api/agent/command` 犯错时返回结构化 `correction_hint`，成功响应零冗余提示。
7. 上线 `https://kids-island.tonglu.ai/` 后执行 `tools/verify_site_release.py` 只读全量核验（私有态、4 项权限、4 项 scopes、`KIDS_DB=/data/kids.db` 零污染、匿名 302）。
