"""目标 #837 回归测试与发布防退化硬守卫（对应 2026-12-24 线上 v39 丢权事故）。

真实回放线上 v39（5093B 剥离 permissions/platform_scopes/agent/site_agent）与 v38（18341B 完整声明）差异：
1. `build_manifest()` 与 CLI 默认行为必须保留全部 4 项 #699 权限、4 项 platform_scopes、agent/site_agent 与 `/data/kids.db`；
2. 禁止静默运行 `--mode compat` 剥离权限（未显式传入 `allow_strip_permissions=True` / `--allow-strip-permissions` 必须拒绝）；
3. `validate_release_manifest()` 必须明确拒绝真实 v39 残废包结构并指出全部缺失字段，对完整清单放行；
4. `tools/verify_site_release.py` 必须能拦截 `Permissions-Policy: microphone=()`、空的 `site_permissions_view`、或未批准权限，
   并在 `microphone=(self)` + 4 项权限全部 approved 时通过。
"""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from tools.build_site_zip import (
    REQUIRED_PERMISSIONS,
    REQUIRED_PLATFORM_SCOPES,
    build_manifest,
    validate_release_manifest,
    write_zip,
)
from tools.verify_site_release import (
    verify_live_headers_and_permissions,
    verify_zip_bundle,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_IMAGE = "ghcr.io/acmol/kids-island-backend:df08cdc909676e683e774c31577353c1d0bb794a"

# 线上真实 v39 故障 manifest 快照（2026-12-23T16:55:13Z Task #2408 用 --mode compat 生成，5093B）
REAL_V39_BROKEN_MANIFEST = {
    "title": "小小AI启蒙岛",
    "spa": False,
    "api": [
        {"name": "list_profiles", "method": "GET", "path": "/api/profiles", "desc": "列出档案", "needs_approval": False},
    ],
    "backend": {
        "image": TEST_IMAGE,
        "port": 8000,
        "health": "/healthz",
        "env": {
            "KIDS_DB": "/data/kids.db",
            "KIDS_TZ": "Asia/Shanghai",
            "KIDS_AI_PROVIDER": "tonglu",
            "KIDS_AI_FALLBACK": "director",
            "KIDS_ALLOW_LOCAL_OWNER": "0",
        },
        "secrets": [],
    },
}


def test_default_build_manifest_never_strips_permissions_or_agent_config(tmp_path):
    """默认 build_manifest(image=...) 必须输出完整权限/scopes/agent 且保持免审批安全 API，不再默认退化为 compat。"""
    manifest = build_manifest(image=TEST_IMAGE)
    assert set(REQUIRED_PERMISSIONS) <= set(manifest.get("permissions") or []), manifest.keys()
    scope_names = {x.get("scope") for x in (manifest.get("platform_scopes") or []) if isinstance(x, dict)}
    assert set(REQUIRED_PLATFORM_SCOPES) <= scope_names
    assert manifest.get("agent", {}).get("voice_default_on") is True
    assert manifest.get("site_agent", {}).get("voice_call_default_on") is True
    assert manifest["backend"]["env"]["KIDS_DB"] == "/data/kids.db"
    assert manifest["backend"]["env"]["KIDS_ALLOW_LOCAL_OWNER"] == "0"
    assert all(not a.get("needs_approval") for a in manifest["api"])
    assert len(manifest["api"]) >= 13

    zpath = write_zip(manifest, tmp_path / "release-default.zip")
    report = verify_zip_bundle(zpath)
    assert report["ok"] is True, report
    assert report["site_json_bytes"] >= 10000


def test_cli_default_and_compat_guard_blocks_accidental_permission_strip(tmp_path):
    """CLI 不传 --mode 必须输出完整包；传 --mode compat 而不带 --allow-strip-permissions 必须非零退出拦截。"""
    out_default = tmp_path / "cli-default.zip"
    proc_ok = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "build_site_zip.py"), "--image", TEST_IMAGE, "--out", str(out_default)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr
    with zipfile.ZipFile(out_default) as zf:
        assert zf.namelist() == ["site.json"]
        doc = json.loads(zf.read("site.json").decode("utf-8"))
        assert set(REQUIRED_PERMISSIONS) <= set(doc.get("permissions") or [])
        assert len(doc.get("platform_scopes") or []) >= 4

    out_compat = tmp_path / "cli-compat-blocked.zip"
    proc_blocked = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "build_site_zip.py"),
            "--image",
            TEST_IMAGE,
            "--out",
            str(out_compat),
            "--mode",
            "compat",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_blocked.returncode != 0, "未传 --allow-strip-permissions 的 --mode compat 必须被拦截"
    assert not out_compat.exists()

    with pytest.raises(ValueError, match="allow_strip_permissions"):
        build_manifest(image=TEST_IMAGE, mode="compat")


def test_validate_release_manifest_rejects_real_v39_broken_snapshot(tmp_path):
    """用真实线上 v39 残废包回放：validate_release_manifest 与 verify_zip_bundle 必须明确判红并列出缺失项。"""
    errors = validate_release_manifest(REAL_V39_BROKEN_MANIFEST)
    joined = "\n".join(errors)
    assert errors, "v39 残废 manifest 不应通过校验"
    assert "permissions" in joined
    assert "platform_scopes" in joined
    assert "agent" in joined
    assert "site_agent" in joined

    broken_zip = tmp_path / "v39-broken.zip"
    with zipfile.ZipFile(broken_zip, "w") as zf:
        zf.writestr("site.json", json.dumps(REAL_V39_BROKEN_MANIFEST, ensure_ascii=False))
    rep = verify_zip_bundle(broken_zip)
    assert rep["ok"] is False
    assert any("permissions" in e for e in rep["errors"])


def test_verify_live_headers_and_permissions_catches_v39_and_passes_healthy():
    """上线后只读验收守卫：v39 空权限 + microphone=() 必判红；完整 4 项已批 + microphone=(self) 才变绿。"""
    # 1. 真实 v39 线上状态：site_permissions_view 返回 {"permissions": []}，响应头 microphone=()
    bad_v39 = verify_live_headers_and_permissions(
        permissions_policy="camera=(), microphone=(), geolocation=(), payment=(), usb=(), display-capture=()",
        site_permissions_payload={"permissions": []},
    )
    assert bad_v39["ok"] is False
    assert any("microphone=(self)" in e for e in bad_v39["errors"])
    assert any("microphone" in e and "voice:call" in e for e in bad_v39["errors"])

    # 2. 半残状态：声明了权限但管理员未批准（approved=False）也必须判红
    pending_admin = verify_live_headers_and_permissions(
        permissions_policy="camera=(), microphone=(), geolocation=()",
        site_permissions_payload={
            "permissions": [
                {"permission": "microphone", "approved": False},
                {"permission": "voice:call", "approved": False},
                {"permission": "site_agent:task", "approved": True},
                {"permission": "site_agent:control", "approved": True},
            ]
        },
    )
    assert pending_admin["ok"] is False

    # 3. 健康状态（目标 v40 期望）：4 项权限全部 approved=True 且 Permissions-Policy 含 microphone=(self)
    healthy = verify_live_headers_and_permissions(
        permissions_policy="camera=(), microphone=(self), geolocation=(), payment=(), usb=(), display-capture=()",
        site_permissions_payload={
            "permissions": [
                {"permission": "microphone", "approved": True},
                {"permission": "voice:call", "approved": True},
                {"permission": "site_agent:task", "approved": True},
                {"permission": "site_agent:control", "approved": True},
            ]
        },
    )
    assert healthy["ok"] is True, healthy
