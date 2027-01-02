#!/usr/bin/env python3
"""生成用于同路 publish_site 的动态站点包（zip，只含 site.json，不含静态 index.html）。

默认行为（目标 #837 防丢权硬守卫）：
- 默认 mode="full" 且 safe_api_only=True：完整保留仓库 site.json 的全部 #699 平台能力声明
  （permissions: microphone/voice:call/site_agent:task/site_agent:control，
   platform_scopes: profile:read/tasks:read/voice:tts/voice:asr，
   agent.voice_default_on、site_agent.voice_call_default_on 与 13 个免审批安全 api[]），
  在保留既有管理员永久审批的前提下，绝不引入未审批 API 阻塞，也绝不把线上权限静默剥空。
- --all-apis：在 full 模式下同时包含 needs_approval=true 的高敏 api[]。
- --mode compat：仅保留给无 #699 的极端旧平台调试，必须显式传入 --allow-strip-permissions
  二次确认，否则直接报错拒绝（防止 2026-12-24 v39 丢权事故重演）。
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_PERMISSIONS: tuple[str, ...] = (
    "microphone",
    "voice:call",
    "site_agent:task",
    "site_agent:control",
)

REQUIRED_PLATFORM_SCOPES: tuple[str, ...] = (
    "profile:read",
    "tasks:read",
    "voice:tts",
    "voice:asr",
)

MIN_FULL_MANIFEST_BYTES = 8000
SYSTEM_PROMPT_BUDGET_LIMIT = 3400
API_COUNT_BUDGET_LIMIT = 17
WAKE_AGENT_KEYS: tuple[str, ...] = (
    "wake_words",
    "voice_trigger_mode",
    "reply_window_ms",
)
ALLOWED_VOICE_TRIGGER_MODES: frozenset[str] = frozenset({"wake_word", "free_talk"})
FORBIDDEN_REDUNDANT_APIS: tuple[str, ...] = (
    "frontend_eval",
    "get_frontend_eval",
    "click_stage_action",
    "navigate_lesson",
    "push_stage_command",
    "get_knowledge_catalog",
    "get_agent_screenshot",
)


def _clean_apis(raw_apis: list[dict], *, safe_only: bool = False) -> list[dict]:
    out = []
    for a in raw_apis:
        path = str(a.get("path") or "")
        if not path.startswith("/") or "{" in path or "}" in path:
            continue
        needs = bool(a.get("needs_approval", False))
        if safe_only and needs:
            continue
        desc = str(a.get("desc") or a.get("description") or a.get("summary") or a["name"])
        summary = str(a.get("summary") or desc).strip()[:300]
        item: dict = {
            "name": a["name"],
            "method": a["method"],
            "path": path,
            "summary": summary,
            "desc": desc,
            "needs_approval": needs,
        }
        schema = a.get("input_schema")
        if isinstance(schema, dict) and len(json.dumps(schema, ensure_ascii=False)) <= 4096:
            item["input_schema"] = schema
        out.append(item)
    return out


def _validate_wake_trigger_block(blk: dict, label: str, *, require_present: bool = True) -> list[str]:
    """校验 agent / site_agent 中的 #1189 唤醒词四态配置字段。"""
    errs: list[str] = []
    has_any = any(k in blk for k in WAKE_AGENT_KEYS)
    if not has_any and not require_present:
        return errs
    raw_words = blk.get("wake_words")
    valid_words: list[str] = []
    if not isinstance(raw_words, list) or not (1 <= len(raw_words) <= 12):
        errs.append(f"{label}.wake_words 必须为 1–12 项非空字符串列表")
    else:
        for item in raw_words:
            if not isinstance(item, str):
                errs.append(f"{label}.wake_words 含非字符串项")
                break
            s = item.strip()
            if not (1 <= len(s) <= 20) or "<" in s or ">" in s or any(ord(ch) < 32 for ch in s):
                errs.append(f"{label}.wake_words 含非法字符或越界长度: {item!r}")
                break
            valid_words.append(s)
    mode = blk.get("voice_trigger_mode")
    if not isinstance(mode, str) or mode.strip().lower() not in ALLOWED_VOICE_TRIGGER_MODES:
        errs.append(f"{label}.voice_trigger_mode 必须为 wake_word 或 free_talk，实际={mode!r}")
    elif mode.strip().lower() == "wake_word" and not valid_words:
        errs.append(f"{label}.voice_trigger_mode=wake_word 时必须提供合法 wake_words")
    rw = blk.get("reply_window_ms")
    if isinstance(rw, bool) or not isinstance(rw, int) or (rw != 0 and not (1000 <= rw <= 15000)):
        errs.append(f"{label}.reply_window_ms 必须为 0 或 1000..15000 的整数，实际={rw!r}")
    return errs


def validate_release_manifest(manifest: dict, *, legacy_platform_agent_keys: bool = False) -> list[str]:
    """校验线上动态站点 manifest 是否完整，返回错误列表（空列表表示通过）。"""
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["manifest 必须是 JSON 对象"]

    perms = set(manifest.get("permissions") or [])
    missing_perms = [p for p in REQUIRED_PERMISSIONS if p not in perms]
    if missing_perms:
        errors.append(f"permissions 缺失必填权限: {missing_perms}")

    raw_scopes = manifest.get("platform_scopes") or []
    scope_names = {
        str(item.get("scope") or "")
        for item in raw_scopes
        if isinstance(item, dict) and item.get("scope") and item.get("purpose")
    }
    missing_scopes = [s for s in REQUIRED_PLATFORM_SCOPES if s not in scope_names]
    if missing_scopes:
        errors.append(f"platform_scopes 缺失必填范围: {missing_scopes}")

    agent = manifest.get("agent")
    if not isinstance(agent, dict):
        errors.append("缺少 agent 配置块")
    else:
        if agent.get("voice_default_on") is not True:
            errors.append("agent.voice_default_on 必须为 true")
        prompt = str(agent.get("system_prompt") or "").strip()
        if not prompt:
            errors.append("agent.system_prompt 不能为空")
        elif len(prompt) > SYSTEM_PROMPT_BUDGET_LIMIT:
            errors.append(
                f"agent.system_prompt 超过健康预算上限 ({len(prompt)} > {SYSTEM_PROMPT_BUDGET_LIMIT}，平台硬配额 4000)"
            )
        hint = str(agent.get("state_summary_hint") or "")
        if len(hint) > 500:
            errors.append(f"agent.state_summary_hint 超长 ({len(hint)} > 500)")
        if not legacy_platform_agent_keys:
            errors.extend(_validate_wake_trigger_block(agent, "agent", require_present=True))

    site_agent = manifest.get("site_agent")
    if not isinstance(site_agent, dict):
        errors.append("缺少 site_agent 配置块")
    else:
        if site_agent.get("voice_call_default_on") is not True:
            errors.append("site_agent.voice_call_default_on 必须为 true")
        if site_agent.get("binding_scope") != "per_user":
            errors.append("site_agent.binding_scope 必须为 per_user")
        sprompt = str(site_agent.get("system_prompt") or "").strip()
        if not sprompt:
            errors.append("site_agent.system_prompt 不能为空")
        elif len(sprompt) > SYSTEM_PROMPT_BUDGET_LIMIT:
            errors.append(
                f"site_agent.system_prompt 超过健康预算上限 ({len(sprompt)} > {SYSTEM_PROMPT_BUDGET_LIMIT}，平台硬配额 4000)"
            )
        errors.extend(_validate_wake_trigger_block(site_agent, "site_agent", require_present=True))

    backend = manifest.get("backend")
    if not isinstance(backend, dict):
        errors.append("缺少 backend 配置块")
    else:
        if not str(backend.get("image") or "").strip():
            errors.append("backend.image 不能为空")
        env = backend.get("env") if isinstance(backend.get("env"), dict) else {}
        if env.get("KIDS_DB") != "/data/kids.db":
            errors.append(f"backend.env.KIDS_DB 必须为 /data/kids.db，实际={env.get('KIDS_DB')!r}")
        if str(env.get("KIDS_ALLOW_LOCAL_OWNER")) != "0":
            errors.append(
                f"backend.env.KIDS_ALLOW_LOCAL_OWNER 必须为 '0'，实际={env.get('KIDS_ALLOW_LOCAL_OWNER')!r}"
            )

    apis = manifest.get("api")
    if not isinstance(apis, list) or len(apis) < 5:
        errors.append(f"api 列表异常（长度={len(apis) if isinstance(apis, list) else 'invalid'}）")
    else:
        if len(apis) > API_COUNT_BUDGET_LIMIT:
            errors.append(
                f"api 数量超过健康预算上限 ({len(apis)} > {API_COUNT_BUDGET_LIMIT}，平台硬配额 20)"
            )
        bad_paths = [a.get("path") for a in apis if not isinstance(a, dict) or "{" in str(a.get("path") or "")]
        if bad_paths:
            errors.append(f"api 存在非法路径参数: {bad_paths}")
        api_map = {str(a.get("name") or ""): a for a in apis if isinstance(a, dict)}
        for req_api in ("stage_command", "remix_lesson", "request_agent_screenshot"):
            entry = api_map.get(req_api)
            if not entry:
                errors.append(f"api 缺失核心现场改画/查看接口: {req_api}")
            elif entry.get("needs_approval") is True:
                errors.append(f"核心现场改画接口不应被 needs_approval=true 阻塞: {req_api}")
        for forbidden_api in FORBIDDEN_REDUNDANT_APIS:
            if forbidden_api in api_map:
                errors.append(
                    f"api 不应再暴露已废弃/已合并的冗余接口: {forbidden_api}"
                )
        bad_summaries = [
            a.get("name")
            for a in apis
            if isinstance(a, dict) and (not isinstance(a.get("summary"), str) or len(a.get("summary") or "") > 300)
        ]
        if bad_summaries:
            errors.append(f"api 存在缺失或超长(>300)的 summary: {bad_summaries}")

    return errors


def build_manifest(
    *,
    image: str,
    mode: str = "full",
    safe_api_only: bool | None = None,
    allow_strip_permissions: bool = False,
    legacy_platform_agent_keys: bool = False,
    ai_provider: str = "tonglu",
    ai_fallback: str = "director",
    tonglu_api_base: str = "",
    tonglu_site_id: str = "",
    allow_local_owner: str = "0",
    title: str | None = None,
) -> dict:
    base = json.loads((ROOT / "site.json").read_text("utf-8"))
    env = {
        "KIDS_DB": "/data/kids.db",
        "KIDS_TZ": "Asia/Shanghai",
        "KIDS_AI_PROVIDER": ai_provider,
        "KIDS_AI_FALLBACK": ai_fallback,
        "KIDS_ALLOW_LOCAL_OWNER": allow_local_owner,
    }
    if tonglu_api_base:
        env["KIDS_TONGLU_API_BASE"] = tonglu_api_base
    if tonglu_site_id:
        env["KIDS_TONGLU_SITE_ID"] = tonglu_site_id

    backend = {
        "image": image,
        "port": 8000,
        "health": "/healthz",
        "env": env,
        "secrets": [],
    }
    if mode == "compat":
        if not allow_strip_permissions:
            raise ValueError(
                "拒绝生成剥离 permissions/platform_scopes/agent 的 compat 包！"
                "线上发布必须使用默认 full 模式；仅极端旧环境调试时显式传 allow_strip_permissions=True。"
            )
        return {
            "title": title or base.get("title", "小小AI启蒙岛"),
            "spa": False,
            "api": _clean_apis(base.get("api", []), safe_only=True),
            "backend": backend,
        }

    if mode != "full":
        raise ValueError(f"不支持的打包模式: {mode!r}")

    effective_safe_only = True if safe_api_only is None else bool(safe_api_only)
    agent_cfg = dict(base.get("agent") or {}) if isinstance(base.get("agent"), dict) else base.get("agent")
    if legacy_platform_agent_keys and isinstance(agent_cfg, dict):
        for k in WAKE_AGENT_KEYS:
            agent_cfg.pop(k, None)
    manifest = {
        **base,
        "agent": agent_cfg,
        "title": title or base.get("title", "小小AI启蒙岛"),
        "spa": False,
        "api": _clean_apis(base.get("api", []), safe_only=effective_safe_only),
        "backend": backend,
    }
    errors = validate_release_manifest(manifest, legacy_platform_agent_keys=legacy_platform_agent_keys)
    if errors:
        raise ValueError("site.json 发布清单校验失败:\n- " + "\n- ".join(errors))
    return manifest


def write_zip(manifest: dict, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("site.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return out_path


def main() -> None:
    p = argparse.ArgumentParser(description="Build kids-island site.zip for tonglu publish_site")
    p.add_argument("--image", required=True, help="GHCR image with commit sha tag")
    p.add_argument("--out", required=True, help="Output zip file path")
    p.add_argument(
        "--mode",
        choices=("full", "compat"),
        default="full",
        help="Packaging mode (default: full; compat requires --allow-strip-permissions)",
    )
    p.add_argument(
        "--safe-api-only",
        action="store_true",
        default=None,
        help="Keep only needs_approval=false api[] (default in full mode)",
    )
    p.add_argument(
        "--all-apis",
        action="store_true",
        help="Include needs_approval=true api[] in full mode",
    )
    p.add_argument(
        "--allow-strip-permissions",
        action="store_true",
        help="Explicit acknowledgement required when using --mode compat",
    )
    p.add_argument(
        "--legacy-platform-agent-keys",
        action="store_true",
        help="Omit #1189 agent wake-word keys when targeting a platform deployment prior to #1189",
    )
    p.add_argument("--ai-provider", default="tonglu")
    p.add_argument("--ai-fallback", default="director")
    p.add_argument("--tonglu-api-base", default="")
    p.add_argument("--tonglu-site-id", default="")
    p.add_argument("--title", default=None)
    args = p.parse_args()

    safe_only = False if args.all_apis else (True if args.safe_api_only is None else bool(args.safe_api_only))
    try:
        manifest = build_manifest(
            image=args.image,
            mode=args.mode,
            safe_api_only=safe_only,
            allow_strip_permissions=args.allow_strip_permissions,
            legacy_platform_agent_keys=args.legacy_platform_agent_keys,
            ai_provider=args.ai_provider,
            ai_fallback=args.ai_fallback,
            tonglu_api_base=args.tonglu_api_base,
            tonglu_site_id=args.tonglu_site_id,
            title=args.title,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)

    out = write_zip(manifest, Path(args.out))
    print(
        f"built {out} ({out.stat().st_size} bytes, mode={args.mode}, "
        f"safe_api_only={safe_only}, perms={len(manifest.get('permissions', []))}, "
        f"scopes={len(manifest.get('platform_scopes', []))}, apis={len(manifest.get('api', []))})"
    )


if __name__ == "__main__":
    main()
