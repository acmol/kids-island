# 验收文档：启蒙岛手机端语音失声失聪修复与发布防丢权硬门禁（目标 #837）

## 1. 验收范围
- `tools/build_site_zip.py` 默认 `full + safe_api_only` 打包与防 `--mode compat` 静默剥离权限校验；
- `tools/verify_site_release.py` 发布前 zip 校验与上线后响应头 / `site_permissions_view` 强校验；
- `.github/workflows/backend-tests.yml` 打包守卫 CI 门禁与 `docs/deploy-testenv.md` 同步更新；
- 前端 403 与 `Permissions-Policy: microphone=()` 真实故障展示（杜绝绿灯「通话开」假象）、脱敏 `[kids-island][voice-diag]` 日志与 `voiceDiag` 诊断状态、`sw.js` 缓存升级。

## 2. 自动化验收矩阵
| 校验项 | 命令 / 工具 | 通过基准 |
|---|---|---|
| 后端打包与上线守卫单测 | `pytest backend/tests/test_goal837_release_manifest_guard.py -v` | 4/4 通过（覆盖真实 v39 5093B 残废包拦截、默认 full、compat 拒绝、上线响应头/权限校验） |
| 手机 390×844 假麦 WAV E2E | `pytest frontend_tests/test_goal837_mobile_voice_permission_guard.py -v` | 2/2 通过（403+禁麦无假绿灯 + 诊断/XSS 安全 + 恢复权限假麦 WAV 正常建连与 0 叠音） |
| 模板产物一致性 | `python tools/build_templates.py --check` | 18 套模板一致 |
| 打包防丢权 CI 门禁 | `python tools/build_site_zip.py ... && python tools/verify_site_release.py --zip ...` | `ok: true`，`site_json_bytes >= 8000`，4 项权限与 4 项 scopes 齐全 |
| 全量回归（云端 CI） | `backend-tests`、`frontend-tests`、`image` | 全部绿灯且 `mergeable_state=clean` |
| 上线后线上复核（独立验收通过后） | `publish_site` + `save_site` + `site_permissions_view` + 响应头 `Permissions-Policy` + 页面实测 | 4 项权限 `approved=true`、`Permissions-Policy` 含 `microphone=(self)`、无 `/_supai/agent` 与 `/_supai/voice-call` 403、`/data/kids.db` 保留 |

## 3. 安全验证要点
- SDK / 接口 403 返回恶意 HTML/JS 负载时，前端纯文本渲染、0 XSS 执行；
- 诊断日志与 `voiceDiag` 仅含脱敏状态码/布尔值，零 token/cookie/后端密钥泄露；
- `backend.env.KIDS_ALLOW_LOCAL_OWNER` 强制锁定为 `"0"`，`KIDS_DB` 锁定为 `"/data/kids.db"`。
