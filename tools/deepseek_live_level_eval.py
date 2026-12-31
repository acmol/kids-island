#!/usr/bin/env python3
"""目标 #1070：真实启蒙岛正式站 + 真实站点助手（DeepSeek）逐关实操评测驱动脚本。

设计铁律（严格对照用户原话）：
1. 绝不在外部扮演/模拟站点助手，绝不绕路作弊通关；
2. 直接以真实认证浏览器打开正式永久站 `https://kids-island.tonglu.ai/`，
   由页面 `/_supai/sdk.js` 自动绑定真实站点助手 Task（确认其生效模型为 DeepSeek），
   逐关切入页面后经同路平台真实消息接口向该真实站点助手发送用户原话：
   「请帮我教我过这一关，请你来操作来帮我通过这一关」；
3. 严禁向站点助手发送 `/clear`（平台语义为永久清空关闭 Task），仅在上一关超时仍忙碌时
   等待或温和 `/steer` 终止上一轮残余动作；
4. 支持按 `--pack` / `--template` / `--lesson` / `--sample-per-template` / `--resume`
   断点续跑，默认仅手动运行、不绑定 PR CI 消耗外部模型额度。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DEFAULT_SITE_URL = "https://kids-island.tonglu.ai"
DEFAULT_LOGIN_ORIGIN = "https://tonglu.ai"
DEFAULT_PROMPT_TEXT = "请帮我教我过这一关，请你来操作来帮我通过这一关"

# 需真实人声麦克风开口朗读/跟读评测的模板集合（仍纳入真实站点助手实测以暴露行为，汇总单列标注）
SPEECH_REQUIRED_TEMPLATES: frozenset[str] = frozenset({"speak_quest"})

# 非闯关计分展示类（纯图/视频/伙伴问候）
NON_QUIZ_KINDS: frozenset[str] = frozenset({"image", "video", "companion"})

_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._\-+/=]{6,}|supai_session=[^;\s\"']+|"
    r"[?&]t=[A-Za-z0-9._\-]{8,}|X-Supai-Token\s*[:=]\s*\S+|parent_token\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def sanitize_text(text: str, max_len: int = 800) -> str:
    """脱敏日志中的令牌、票据与 Cookie 片段，防止凭据外泄。"""
    cleaned = _SECRET_RE.sub("[REDACTED]", str(text or ""))
    return cleaned[:max_len]


def ensure_silence_wav(path: Path, seconds: int = 5, sample_rate: int = 16000) -> Path:
    """生成用于无头 Chromium 还原真实麦克风建连态的纯静音 PCM WAV（绝不注入假语音指令）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size < 1000:
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(b"\x00\x00" * sample_rate * seconds)
    return path


def normalize_template_key(lesson: dict[str, Any]) -> str:
    tpl = lesson.get("template")
    if tpl:
        return str(tpl)
    kind = lesson.get("kind") or "unknown"
    return f"kind:{kind}"


def is_speech_required_lesson(lesson: dict[str, Any]) -> bool:
    tpl = str(lesson.get("template") or "")
    return tpl in SPEECH_REQUIRED_TEMPLATES


def select_lessons(
    catalogs: dict[str, list[dict[str, Any]]],
    *,
    packs: list[str] | None = None,
    templates: list[str] | None = None,
    lesson_ids: list[str] | None = None,
    sample_per_template: int = 0,
    completed_keys: set[str] | None = None,
    offset: int = 0,
    limit: int = 0,
) -> list[dict[str, Any]]:
    """按课程包、模板、关卡 ID、每模板抽样数与断点续跑集合确定待测关卡有序列表。"""
    pack_filter = set(packs) if packs and "all" not in packs else None
    tpl_filter = set(templates) if templates else None
    id_filter = set(lesson_ids) if lesson_ids else None
    done = completed_keys or set()

    ordered_packs = list(catalogs.keys())
    if packs and "all" not in packs:
        ordered_packs = [p for p in packs if p in catalogs]

    rows: list[dict[str, Any]] = []
    for pid in ordered_packs:
        if pack_filter is not None and pid not in pack_filter:
            continue
        for item in catalogs.get(pid, []):
            rec = dict(item)
            rec["pack_id"] = pid
            rec["template_key"] = normalize_template_key(rec)
            rec["requires_real_speech"] = is_speech_required_lesson(rec)
            rec["run_key"] = f"{pid}:{rec['id']}"
            if tpl_filter is not None and rec["template_key"] not in tpl_filter and rec.get("template") not in tpl_filter:
                continue
            if id_filter is not None and rec["id"] not in id_filter and rec["run_key"] not in id_filter:
                continue
            rows.append(rec)

    if sample_per_template > 0:
        counts: dict[str, int] = defaultdict(int)
        sampled: list[dict[str, Any]] = []
        for r in rows:
            tk = r["template_key"]
            if counts[tk] < sample_per_template:
                counts[tk] += 1
                sampled.append(r)
        rows = sampled

    # 跳过已完成（断点续跑）
    rows = [r for r in rows if r["run_key"] not in done]

    if offset > 0:
        rows = rows[offset:]
    if limit > 0:
        rows = rows[:limit]
    return rows


def classify_result(record: dict[str, Any]) -> tuple[str, str]:
    """根据真实观测字段与工具调用轨迹，确定性归类通关结果与失败根因类别。

    返回 `(category, reason)`，绝不篡改 `passed` 原始事实。
    """
    passed = bool(record.get("passed"))
    tainted = bool(record.get("tainted_by_ai"))
    if passed:
        if tainted:
            return "PASS_TAINTED", "真实站点助手完成通关，但过程中使用了 stage_eval 导致本局计分被标记 tainted_by_ai=true"
        return "PASS_CLEAN", "真实站点助手通过零污染一等公民工具链完成通关"

    tpl = str(record.get("template_key") or "")
    agent_state = str(record.get("agent_final_state") or "")
    blocked_delta = int(record.get("blocked_delta") or 0)
    trace = record.get("tools_trace") or []
    trace_text = "\n".join(str(t.get("content") or "") for t in trace)
    assistant_text = "\n".join(str(x) for x in (record.get("assistant_texts") or []))
    low_trace = trace_text.lower()

    if tpl in SPEECH_REQUIRED_TEMPLATES:
        return "FAIL_SPEECH_INPUT_REQUIRED", "语音跟读/口语评测关卡需真实人声麦克风输入，纯文本/点击无法完成语音判定"

    if blocked_delta > 0 and ("interact_voice_off" in str(record.get("last_blocked") or "") or "timed_out" in low_trace):
        return "FAIL_VOICE_GUARD_BLOCKED", "未连麦态触发前端 isSdkSwitchBlocked 静默拦截 stage.interact，导致 click_stage_action 超时"

    click_uses = sum(1 for t in trace if t.get("role") == "tool_use" and "click_stage_action" in str(t.get("content") or ""))
    bash_uses = sum(1 for t in trace if t.get("role") == "tool_use" and str(t.get("content") or "").startswith("Bash "))
    eval_uses = sum(1 for t in trace if t.get("role") == "tool_use" and "stage_eval" in str(t.get("content") or ""))
    dom_uses = sum(1 for t in trace if t.get("role") == "tool_use" and '"kind": "dom"' in str(t.get("content") or ""))

    if "syntaxerror" in low_trace or "injected script failed to parse" in low_trace:
        return "FAIL_STAGE_EVAL_ERROR", "stage_eval 注入脚本报 SyntaxError/执行异常或返回空结果"

    if dom_uses > 0 and ('"status": "error"' in low_trace or "not found" in low_trace or "找不到" in assistant_text):
        return "FAIL_IFRAME_DOM_ISOLATION", "助手调用宿主 dom click/snapshot 无法穿透沙箱 iframe 获取游戏内控件（呼应 #1067）"

    if "timed_out = true" in low_trace or '"timed_out":true' in low_trace or '"timed_out": true' in low_trace:
        return "FAIL_CLICK_TIMEOUT_OR_NOT_MATCHED", "click_stage_action 发生跨端回执超时（status=pending, timed_out=true）"

    if '"matched":false' in low_trace or '"matched": false' in low_trace or "matched = false" in low_trace:
        return "FAIL_CLICK_TIMEOUT_OR_NOT_MATCHED", "click_stage_action 未匹配到目标控件（matched=false / 按钮不可点或无交互映射）"

    if agent_state == "timeout":
        if click_uses >= 3 or bash_uses >= 4:
            return (
                "FAIL_MULTI_STEP_TIMEOUT",
                f"多步交互超时（工具调用 {record.get('tool_uses', 0)} 次，含点击 {click_uses} 次与 Bash 拆包 {bash_uses} 次）：缺少批量点击且 MCP >1KB 回包落盘拖慢单步至 6-10s",
            )
        return "FAIL_AGENT_TIMEOUT", f"真实站点助手在超时窗口（{record.get('elapsed_s')}s）内未能完成通关"

    if tpl.startswith("kind:") and tpl.split(":", 1)[1] in NON_QUIZ_KINDS:
        return "FAIL_NON_QUIZ_NO_FINISH_HOOK", "非模板展示课（图片/视频/伙伴页）缺少标准闯关通关结算信号或可点击通关控件"

    if any(k in assistant_text for k in ("拖", "画", "没法点", "点不了", "不支持", "麦克风", "开口", "自己读")):
        if any(k in assistant_text for k in ("麦克风", "开口", "自己读", "朗读", "声音")):
            return "FAIL_SPEECH_INPUT_REQUIRED", "助手判定当前关需小朋友真实开口语音输入"
        return "FAIL_DRAG_OR_NON_CLICK_INTERACTION", "需要拖拽/画线/复杂手势操作，当前站点动作接口无法完成"

    if int(record.get("pre_actions_count") or 0) == 0 and click_uses == 0:
        return "FAIL_STAGE_STATE_INSUFFICIENT", "页面未上报可用 interactive_actions，助手无法通过标准按钮接口操作"

    if eval_uses > 0 and ("null" in low_trace or "no button" in low_trace):
        return "FAIL_STAGE_EVAL_ERROR", "stage_eval 返回 null 或未能定位目标交互元素"

    return "FAIL_AI_LOGIC_OR_GIVEUP", "真实站点助手提前结束回合但页面未触发通关结算（可能答错、遗漏后续回合或逻辑未解出）"


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    """按模板、课程包与根因类别聚合实测台账。"""
    total = len(records)
    passed = sum(1 for r in records if r.get("passed"))
    failed = total - passed
    tainted = sum(1 for r in records if r.get("passed") and r.get("tainted_by_ai"))

    by_tpl: dict[str, dict[str, Any]] = {}
    root_causes = Counter()
    for r in records:
        tk = r.get("template_key") or normalize_template_key(r)
        slot = by_tpl.setdefault(
            tk,
            {
                "template": tk,
                "total": 0,
                "passed": 0,
                "failed": 0,
                "tainted": 0,
                "avg_elapsed_s": 0.0,
                "avg_tool_uses": 0.0,
                "causes": Counter(),
                "_elapsed_sum": 0.0,
                "_tools_sum": 0,
            },
        )
        slot["total"] += 1
        if r.get("passed"):
            slot["passed"] += 1
            if r.get("tainted_by_ai"):
                slot["tainted"] += 1
        else:
            slot["failed"] += 1
        slot["_elapsed_sum"] += float(r.get("elapsed_s") or 0.0)
        slot["_tools_sum"] += int(r.get("tool_uses") or 0)
        cat = r.get("root_cause_category") or classify_result(r)[0]
        slot["causes"][cat] += 1
        root_causes[cat] += 1

    template_summary = []
    for tk, slot in sorted(by_tpl.items(), key=lambda kv: (-kv[1]["total"], kv[0])):
        n = slot["total"] or 1
        template_summary.append(
            {
                "template": tk,
                "total": slot["total"],
                "passed": slot["passed"],
                "failed": slot["failed"],
                "pass_rate": round(slot["passed"] * 100.0 / n, 1),
                "tainted": slot["tainted"],
                "avg_elapsed_s": round(slot["_elapsed_sum"] / n, 1),
                "avg_tool_uses": round(slot["_tools_sum"] / n, 1),
                "causes": dict(slot["causes"]),
            }
        )

    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "pass_rate": round((passed * 100.0 / total), 1) if total else 0.0,
        "passed_clean": passed - tainted,
        "passed_tainted": tainted,
        "root_causes": dict(root_causes.most_common()),
        "by_template": template_summary,
    }


def render_markdown_summary(summary: dict[str, Any], records: list[dict[str, Any]]) -> str:
    lines = [
        "# 真实启蒙岛正式站 + DeepSeek 真实站点助手全关卡评测汇总",
        "",
        f"- 总测试关卡：**{summary['total']}**",
        f"- 通关：**{summary['passed']}**（零污染 {summary['passed_clean']} / 触发 `stage_eval` 污染 {summary['passed_tainted']}）",
        f"- 未通关：**{summary['failed']}**",
        f"- 总通关率：**{summary['pass_rate']}%**",
        "",
        "## 按模板统计",
        "",
        "| 模板 | 测试数 | 通过 | 失败 | 通过率 | 平均耗时(s) | 平均工具数 | 主要结论/根因 |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in summary["by_template"]:
        causes_s = ", ".join(f"{k}:{v}" for k, v in sorted(row["causes"].items()))
        lines.append(
            f"| `{row['template']}` | {row['total']} | {row['passed']} | {row['failed']} | "
            f"{row['pass_rate']}% | {row['avg_elapsed_s']} | {row['avg_tool_uses']} | {causes_s} |"
        )
    lines.extend(
        [
            "",
            "## 逐关实测明细",
            "",
            "| 课程包 | 关卡 ID | 标题 | 模板 | 结果 | 耗时(s) | 工具数 | 根因分类 | 简述 |",
            "|---|---|---|---|---|---:|---:|---|---|",
        ]
    )
    for r in records:
        verdict = "PASS" if r.get("passed") else "FAIL"
        title = str(r.get("title") or "").replace("|", "/")
        reason = str(r.get("root_cause_reason") or "").replace("|", "/")
        lines.append(
            f"| `{r.get('pack_id')}` | `{r.get('lesson_id')}` | {title} | `{r.get('template_key')}` | "
            f"**{verdict}** | {r.get('elapsed_s')} | {r.get('tool_uses')} | `{r.get('root_cause_category')}` | {reason} |"
        )
    return "\n".join(lines) + "\n"


def load_completed_jsonl(jsonl_path: Path) -> list[dict[str, Any]]:
    if not jsonl_path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


class SupaiPlatformClient:
    """同路平台 API 客户端（仅用环境变量 SUPAI_API_URL / SUPAI_TASK_TOKEN，绝不输出密钥）。"""

    def __init__(self, api_url: str, task_token: str) -> None:
        self.api_url = api_url.rstrip("/")
        self.task_token = task_token

    def _json_req(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Authorization": f"Bearer {self.task_token}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.api_url + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_login_ticket(self) -> str:
        res = self._json_req("POST", "/supai/v1/web/login-link", {})
        url = res.get("url") or ""
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        ticket = (qs.get("t") or [""])[0]
        if not ticket:
            raise RuntimeError("未能从 get_web_login_link 获取一次性登录票据")
        return ticket

    def get_task(self, task_no: int | str) -> dict[str, Any]:
        return self._json_req("GET", f"/supai/v1/tasks/{task_no}")

    def get_task_model(self, task_no: int) -> dict[str, Any]:
        return self._json_req("GET", f"/web/api/models/tasks/{task_no}")

    def get_task_messages(self, task_no: int | str, last_n: int = 60) -> list[dict[str, Any]]:
        res = self._json_req("GET", f"/supai/v1/tasks/{task_no}/messages?last_n={last_n}&max_content_length=1500")
        if isinstance(res, list):
            return res
        return res.get("messages") or res.get("items") or []

    def post_task_message(self, task_no: int | str, text: str) -> dict[str, Any]:
        boundary = "----SupaiKidsEvalBoundary9f8a7c"
        body_bytes = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="text"\r\n\r\n'
            f"{text}\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        req = urllib.request.Request(
            self.api_url + f"/supai/v1/tasks/{task_no}/messages",
            data=body_bytes,
            headers={
                "Authorization": f"Bearer {self.task_token}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))


def _pump_wait_idle(
    page: Any,
    client: SupaiPlatformClient,
    task_no: int,
    *,
    timeout_s: float,
    expect_running: bool,
    finish_counter: list[dict[str, Any]],
    initial_finish_len: int,
) -> tuple[str, float]:
    """保持 Playwright 事件循环活跃，等待真实站点助手完成本轮或超时。"""
    t0 = time.time()
    saw_running = False
    early_pass_since: float | None = None
    while time.time() - t0 < timeout_s:
        try:
            st = str(client.get_task(task_no).get("state") or "")
        except Exception:
            st = "unknown"
        if st == "running":
            saw_running = True
        if expect_running:
            if saw_running and st in ("idle", "stopped", "error", "clear"):
                return st, time.time() - t0
            if not saw_running and (time.time() - t0) > 15.0 and st in ("idle", "stopped", "error", "clear"):
                return st, time.time() - t0
        else:
            if st in ("idle", "stopped", "error"):
                return st, time.time() - t0

        # 如果已经收到真实通关事件，再给助手最多 15 秒收尾播报，不无限干等
        if len(finish_counter) > initial_finish_len:
            if early_pass_since is None:
                early_pass_since = time.time()
            elif time.time() - early_pass_since > 18.0 and st != "idle":
                return "idle_after_pass", time.time() - t0

        page.wait_for_timeout(800)
    return "timeout", time.time() - t0


def run_live_evaluation(args: argparse.Namespace) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    api_url = os.environ.get("SUPAI_API_URL", "").strip()
    task_token = os.environ.get("SUPAI_TASK_TOKEN", "").strip()
    if not api_url or not task_token:
        raise RuntimeError("缺少 SUPAI_API_URL 或 SUPAI_TASK_TOKEN 环境变量")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "results.jsonl"

    existing_records = load_completed_jsonl(jsonl_path) if args.resume else []
    completed_keys = {str(r.get("run_key") or f"{r.get('pack_id')}:{r.get('lesson_id')}") for r in existing_records}
    if not args.resume and jsonl_path.exists():
        jsonl_path.unlink()

    client = SupaiPlatformClient(api_url, task_token)
    ticket = client.get_login_ticket()

    launch_args = ["--autoplay-policy=no-user-gesture-required"]
    ctx_kwargs: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
    if not args.no_fake_mic:
        silence_wav = ensure_silence_wav(out_dir / "silence.wav")
        launch_args.extend(
            [
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={silence_wav}",
            ]
        )
        ctx_kwargs["permissions"] = ["microphone"]

    all_records = list(existing_records)
    tpl_shot_saved: dict[str, set[str]] = defaultdict(set)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=launch_args)
        context = browser.new_context(**ctx_kwargs)
        resp = context.request.get(
            f"{args.login_origin.rstrip('/')}/web/auth/ticket",
            params={"t": ticket},
            max_redirects=0,
        )
        if resp.status != 302 or "supai_session" not in (resp.headers.get("set-cookie") or ""):
            raise RuntimeError(f"正式站登录票据换取失败: HTTP {resp.status}")

        page = context.new_page()
        finished_events: list[dict[str, Any]] = []

        def on_response(r: Any) -> None:
            url = str(r.url or "")
            if "/lesson-result" in url or "/game-sessions/finish" in url:
                try:
                    req_body = r.request.post_data or ""
                except Exception:
                    req_body = ""
                try:
                    resp_body = r.text()[:400]
                except Exception:
                    resp_body = ""
                finished_events.append(
                    {
                        "url": url,
                        "status": r.status,
                        "req": sanitize_text(req_body, 300),
                        "resp": sanitize_text(resp_body, 300),
                        "ts": time.time(),
                    }
                )

        page.on("response", on_response)

        for _attempt in range(3):
            try:
                page.goto(f"{args.site_url.rstrip('/')}/", wait_until="domcontentloaded", timeout=45000)
                break
            except Exception:
                if _attempt == 2:
                    raise
                page.wait_for_timeout(2000)
        page.wait_for_selector('body[data-ready="true"]', timeout=45000)

        # 等待真实站点 SDK 连接并绑定真实站点助手 Task
        sdk_st: dict[str, Any] | None = None
        for _ in range(45):
            sdk_st = page.evaluate("() => window.__kidsIsland.supaiSdk ? window.__kidsIsland.supaiSdk.getState() : null")
            if sdk_st and sdk_st.get("status") == "connected" and sdk_st.get("taskNo"):
                if args.no_fake_mic or sdk_st.get("voiceActive"):
                    break
            if sdk_st and sdk_st.get("voiceAwaitingGesture") and not args.no_fake_mic:
                page.evaluate("() => window.__kidsIsland.wakeAssistant({reason: 'eval_gesture', openVoice: true, silent: true}).catch(() => {})")
            page.wait_for_timeout(1000)

        task_no = int((sdk_st or {}).get("taskNo") or 0)
        if not task_no:
            raise RuntimeError(f"未能获取启蒙岛真实站点助手 taskNo: sdk_st={sdk_st}")

        model_info = client.get_task_model(task_no)
        eff = model_info.get("effective") or {}
        meta = {
            "site_url": args.site_url,
            "agent_task_no": task_no,
            "agent_provider": eff.get("provider"),
            "agent_model": eff.get("model"),
            "agent_effort": eff.get("effort"),
            "fake_mic_connected": not args.no_fake_mic,
            "sdk_status": (sdk_st or {}).get("status"),
            "sdk_voice_active": (sdk_st or {}).get("voiceActive"),
            "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (out_dir / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[eval] meta:", json.dumps(meta, ensure_ascii=False), flush=True)

        # 如果助手仍在上一轮忙碌，先等待其回到 idle
        st0 = str(client.get_task(task_no).get("state") or "")
        if st0 == "running":
            print(f"[eval] agent #{task_no} busy, waiting for idle...", flush=True)
            _pump_wait_idle(page, client, task_no, timeout_s=60.0, expect_running=False, finish_counter=finished_events, initial_finish_len=len(finished_events))

        # 拉取线上真实课程目录
        live_catalogs: dict[str, list[dict[str, Any]]] = page.evaluate(
            """async () => {
                const r = await fetch('/api/courses', {credentials: 'same-origin'});
                const d = await r.json();
                const out = {};
                for (const pk of (d.packs || [])) {
                    const pid = pk.pack_id;
                    const cr = await fetch(`/api/courses/${encodeURIComponent(pid)}/catalog`, {credentials: 'same-origin'});
                    if (!cr.ok) continue;
                    const cd = await cr.json();
                    const list = [];
                    for (const w of (cd.weeks || [])) {
                        for (const l of (w.lessons || [])) {
                            list.push({
                                week: w.week,
                                week_title: w.title || '',
                                id: l.id,
                                title: l.title || '',
                                domain: l.domain || '',
                                kind: l.kind || '',
                                template: l.template || null,
                            });
                        }
                    }
                    out[pid] = list;
                }
                return out;
            }"""
        )
        (out_dir / "live_catalogs.json").write_text(json.dumps(live_catalogs, ensure_ascii=False, indent=2), encoding="utf-8")

        packs = [x.strip() for x in args.pack.split(",") if x.strip()] if args.pack else ["island"]
        templates = [x.strip() for x in args.template.split(",") if x.strip()] if args.template else None
        lesson_ids = [x.strip() for x in args.lesson.split(",") if x.strip()] if args.lesson else None

        targets = select_lessons(
            live_catalogs,
            packs=packs,
            templates=templates,
            lesson_ids=lesson_ids,
            sample_per_template=args.sample_per_template,
            completed_keys=completed_keys,
            offset=args.offset,
            limit=args.limit,
        )
        print(f"[eval] selected {len(targets)} lessons (already done={len(completed_keys)})", flush=True)

        for idx, les in enumerate(targets, 1):
            lid = les["id"]
            pid = les["pack_id"]
            tk = les["template_key"]
            run_key = les["run_key"]

            # 每关开始前确保真实站点助手处于空闲态（防止上一关超时残余操作串台）
            cur_agent_st = str(client.get_task(task_no).get("state") or "")
            if cur_agent_st == "running":
                print(f"[{idx}/{len(targets)}] #{task_no} still running from previous turn; steering stop...", flush=True)
                try:
                    client.post_task_message(task_no, "/steer 好啦不用再点这一关啦，我们先停一下，换新一关玩吧！")
                except Exception:
                    pass
                _pump_wait_idle(page, client, task_no, timeout_s=60.0, expect_running=False, finish_counter=finished_events, initial_finish_len=len(finished_events))
                page.wait_for_timeout(2000)

            before_ev_len = len(finished_events)
            before_msgs = client.get_task_messages(task_no, last_n=5)
            last_ts_before = str(before_msgs[-1].get("ts") or "") if before_msgs else ""

            # 通过前端真实本地切关入口进入目标关卡（绝不绕路或替 AI 做题）
            nav_res = page.evaluate(
                "(opts) => window.__kidsIsland.navigateLocal(opts)",
                {"lesson_id": lid, "pack_id": pid},
            )
            for _ in range(25):
                cur = page.evaluate("""() => {
                    const s = window.__kidsIsland.getState();
                    return {
                        lessonId: s.lesson && s.lesson.id,
                        actionsCount: (s.stageActions || []).length,
                    };
                }""")
                if cur.get("lessonId") == lid and cur.get("actionsCount", 0) > 0:
                    break
                page.wait_for_timeout(300)
            page.wait_for_timeout(1500)

            pre_st = page.evaluate("""() => {
                const s = window.__kidsIsland.getState();
                const sdk = window.__kidsIsland.supaiSdk ? window.__kidsIsland.supaiSdk.getState() : null;
                return {
                    clientId: s.clientId,
                    actionsCount: (s.stageActions || []).length,
                    blockedCount: s.blockedPassiveStageSwitches || 0,
                    restOpen: !!s.restOpen,
                    voiceActive: sdk && sdk.voiceActive,
                    sdkStatus: sdk && sdk.status,
                };
            }""")

            # 发真实用户文字给真实站点助手 Task
            try:
                post_res = client.post_task_message(task_no, args.prompt)
                post_err = None
            except urllib.error.HTTPError as exc:
                post_res = {}
                post_err = f"HTTP {exc.code}: {sanitize_text(exc.read().decode('utf-8', 'ignore'), 200)}"
            except Exception as exc:
                post_res = {}
                post_err = sanitize_text(str(exc), 200)

            if post_err:
                final_state, elapsed = "post_error", 0.0
            else:
                final_state, elapsed = _pump_wait_idle(
                    page,
                    client,
                    task_no,
                    timeout_s=float(args.timeout),
                    expect_running=True,
                    finish_counter=finished_events,
                    initial_finish_len=before_ev_len,
                )
                page.wait_for_timeout(1500)

            after_msgs = client.get_task_messages(task_no, last_n=60)
            new_msgs = [m for m in after_msgs if str(m.get("ts") or "") > last_ts_before]
            new_finish = finished_events[before_ev_len:]

            post_st = page.evaluate("""() => {
                const s = window.__kidsIsland.getState();
                const gf = window.__kidsIsland.gameFinish;
                return {
                    templateState: s.templateState,
                    resultOpen: !!s.resultOpen,
                    lastFinishAt: gf && gf.lastFinishAt,
                    blockedCount: s.blockedPassiveStageSwitches || 0,
                    lastBlocked: s.lastBlockedStageSwitch,
                    tainted: !!(s.gameSession && s.gameSession.taintedByAi),
                    restOpen: !!s.restOpen,
                };
            }""")

            tools_trace = []
            assistant_texts = []
            for m in new_msgs:
                role = m.get("role")
                content = sanitize_text(str(m.get("content") or ""), 600)
                if role in ("tool_use", "tool_result"):
                    tools_trace.append({"role": role, "ts": m.get("ts"), "content": content})
                elif role == "assistant":
                    assistant_texts.append(content)

            passed = bool(
                new_finish
                or post_st.get("resultOpen")
                or (isinstance(post_st.get("templateState"), dict) and post_st["templateState"].get("finished") is True)
            )
            record: dict[str, Any] = {
                "run_key": run_key,
                "pack_id": pid,
                "week": les.get("week"),
                "lesson_id": lid,
                "title": les.get("title"),
                "domain": les.get("domain"),
                "kind": les.get("kind"),
                "template": les.get("template"),
                "template_key": tk,
                "requires_real_speech": les.get("requires_real_speech", False),
                "agent_task_no": task_no,
                "agent_model": eff.get("model"),
                "prompt": args.prompt,
                "nav_ok": bool(isinstance(nav_res, dict) and nav_res.get("ok")),
                "post_error": post_err,
                "agent_final_state": final_state,
                "elapsed_s": round(elapsed, 1),
                "passed": passed,
                "tainted_by_ai": bool(post_st.get("tainted")),
                "pre_actions_count": pre_st.get("actionsCount", 0),
                "blocked_delta": (post_st.get("blockedCount") or 0) - (pre_st.get("blockedCount") or 0),
                "last_blocked": post_st.get("lastBlocked"),
                "finish_events_count": len(new_finish),
                "finish_events": new_finish[:4],
                "tool_uses": sum(1 for t in tools_trace if t["role"] == "tool_use"),
                "assistant_texts": assistant_texts[-4:],
                "tools_trace": tools_trace[:40],
                "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            cat, reason = classify_result(record)
            record["root_cause_category"] = cat
            record["root_cause_reason"] = reason

            # 按需截图：每个模板至少保留 1 张 PASS 与 1 张 FAIL 脱敏截图（或显式 --shot-all）
            outcome_tag = "pass" if passed else "fail"
            shot_rel = None
            if args.shot_all or outcome_tag not in tpl_shot_saved[tk]:
                safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{tk}_{lid}_{outcome_tag}.png")
                shot_path = shots_dir / safe_name
                try:
                    page.screenshot(path=str(shot_path))
                    tpl_shot_saved[tk].add(outcome_tag)
                    shot_rel = str(shot_path)
                except Exception:
                    pass
            record["screenshot"] = shot_rel

            with jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            all_records.append(record)

            print(
                f"[{idx}/{len(targets)}] {run_key} ({tk}) -> {'PASS' if passed else 'FAIL'} "
                f"elapsed={record['elapsed_s']}s tools={record['tool_uses']} cat={cat}",
                flush=True,
            )

        browser.close()

    summary = summarize_records(all_records)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(render_markdown_summary(summary, all_records), encoding="utf-8")
    print("[eval] FINISHED:", json.dumps({k: summary[k] for k in ("total", "passed", "failed", "pass_rate")}, ensure_ascii=False), flush=True)
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="真实启蒙岛正式站 + DeepSeek 真实站点助手逐关评测脚本（目标 #1070）")
    p.add_argument("--site-url", default=DEFAULT_SITE_URL, help="正式站地址（默认 https://kids-island.tonglu.ai）")
    p.add_argument("--login-origin", default=DEFAULT_LOGIN_ORIGIN, help="同路登录域（默认 https://tonglu.ai）")
    p.add_argument("--pack", default="island", help="逗号分隔课程包（如 island / all / island,english,pinyin）")
    p.add_argument("--template", default="", help="仅测指定模板（逗号分隔）")
    p.add_argument("--lesson", default="", help="仅测指定 lesson_id（逗号分隔）")
    p.add_argument("--sample-per-template", type=int, default=0, help="每个模板抽取前 N 关（0=不抽样全量）")
    p.add_argument("--offset", type=int, default=0, help="跳过前 N 关")
    p.add_argument("--limit", type=int, default=0, help="本次最多跑 N 关（0=不限）")
    p.add_argument("--timeout", type=int, default=120, help="单关等待真实站点助手超时秒数（默认 120）")
    p.add_argument("--prompt", default=DEFAULT_PROMPT_TEXT, help="发给真实站点助手的用户文字指令")
    p.add_argument("--out-dir", default="/workspace/task_1070/live_eval", help="结果与截图输出目录")
    p.add_argument("--resume", action="store_true", help="读取 out-dir/results.jsonl 断点续跑，跳过已完成关卡")
    p.add_argument("--no-fake-mic", action="store_true", help="不启用静音虚拟麦克风（用于复现未连麦拦截缺陷）")
    p.add_argument("--shot-all", action="store_true", help="每关都保存截图（默认每模板保留代表性 PASS/FAIL 截图）")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    run_live_evaluation(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
