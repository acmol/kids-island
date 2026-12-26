"""目标 #912 后端静态字体 CORS 与 MIME 响应头回归单测（先红后绿）。"""
from __future__ import annotations


def test_font_assets_return_woff2_mime_cors_and_corp_headers(client):
    """P2-1：/fonts/*.woff2 必须返回 font/woff2 MIME、Access-Control-Allow-Origin: * 与 CORP: cross-origin。"""
    for path in ("/fonts/kids-shell.woff2", "/fonts/kids-ui.woff2"):
        r = client.get(path)
        assert r.status_code == 200, path
        ctype = (r.headers.get("content-type") or "").lower()
        assert ctype.startswith("font/woff2"), f"{path} expected font/woff2, got {ctype!r}"
        assert r.headers.get("access-control-allow-origin") == "*"
        assert (r.headers.get("cross-origin-resource-policy") or "").lower() == "cross-origin"
        assert "immutable" in (r.headers.get("cache-control") or "")

    # Preflight OPTIONS 也必须放行 GET/HEAD/OPTIONS
    opt = client.options("/fonts/kids-shell.woff2")
    assert opt.status_code == 204
    assert opt.headers.get("access-control-allow-origin") == "*"
    assert "GET" in (opt.headers.get("access-control-allow-methods") or "")


def test_cors_header_is_minimally_scoped_to_fonts_and_blocks_traversal(client):
    """安全最小范围：CORS * 仅限 /fonts/ 静态字体资源，不扩散到 API 或普通 JS/HTML，且阻断路径穿越。"""
    for non_font in ("/", "/app.js", "/styles.css", "/api/courses"):
        r = client.get(non_font)
        assert r.status_code == 200, non_font
        assert r.headers.get("access-control-allow-origin") is None, (
            f"{non_font} should not expose wildcard ACAO: {dict(r.headers)}"
        )

    assert client.get("/fonts/..%2F..%2Fbackend%2Fapp%2Fmain.py").status_code == 404
    assert client.get("/fonts/not-exist.woff2").status_code == 404
