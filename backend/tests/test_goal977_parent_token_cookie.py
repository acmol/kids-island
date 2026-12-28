"""目标 #977（P2-5）：家长令牌 HttpOnly Cookie 兼容与三级鉴权安全单测。"""
from __future__ import annotations

import re

from fastapi.testclient import TestClient


def _solve_question(q: str) -> int:
    nums = [int(x) for x in re.findall(r"\d+", q)]
    if "×" in q or "*" in q:
        return nums[0] * nums[1]
    if "+" in q:
        return nums[0] + nums[1]
    return nums[0] - nums[1]


def test_parent_unlock_sets_httponly_cookie_and_supports_three_tier_auth(client: TestClient, alice, kid):
    """解锁家长锁后下发 HttpOnly Cookie，且 Header / Cookie / Query 三路均正常鉴权。"""
    ch = client.post("/api/parent/challenge", headers=alice).json()
    ans = _solve_question(ch["question"])
    # 1) HTTPS 反代场景：验证下发 Secure + HttpOnly + SameSite=Lax + Path=/api/parent Cookie
    unlock_https = client.post(
        "/api/parent/unlock",
        json={"challenge": ch["challenge"], "answer": ans, "set_cookie": True},
        headers={**alice, "X-Forwarded-Proto": "https"},
    )
    assert unlock_https.status_code == 200
    set_cookie = unlock_https.headers.get("set-cookie", "")
    assert "kids_parent_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/parent" in set_cookie
    assert "samesite=lax" in set_cookie.lower()
    assert "Secure" in set_cookie

    # 2) 本地 HTTP 场景下发非 Secure HttpOnly Cookie，仅凭 Cookie（不传 Header/Query）即可访问报告与 #971 接口
    client.cookies.clear()
    ch2 = client.post("/api/parent/challenge", headers=alice).json()
    ans2 = _solve_question(ch2["question"])
    unlock = client.post(
        "/api/parent/unlock",
        json={"challenge": ch2["challenge"], "answer": ans2, "set_cookie": True},
        headers=alice,
    )
    assert unlock.status_code == 200
    tok = unlock.json()["parent_token"]
    assert tok

    r_cookie = client.get(f"/api/parent/profiles/{kid}/report", headers=alice)
    assert r_cookie.status_code == 200

    r_put = client.put(
        f"/api/parent/profiles/{kid}/learning-preferences",
        json={"modes": {"coding": "prioritized"}},
        headers=alice,
    )
    assert r_put.status_code == 200
    assert "coding" in r_put.json()["prioritized"]

    # 2) 仅 Header 可访问（兼容现有测试与客户端）
    client.cookies.clear()
    r_hdr = client.get(f"/api/parent/profiles/{kid}/report", headers={**alice, "X-Parent-Token": tok})
    assert r_hdr.status_code == 200

    # 3) 仅 Query 兜底可访问（兼容反代剥离 Header/Cookie）
    r_qry = client.get(f"/api/parent/profiles/{kid}/report?parent_token={tok}", headers=alice)
    assert r_qry.status_code == 200


def test_parent_cookie_security_forged_cross_owner_and_expired(client: TestClient, alice, bob, kid, clock):
    """安全校验：伪造 Cookie、跨用户复用 Cookie、过期 Cookie 均严格返回 403。"""
    ch = client.post("/api/parent/challenge", headers=alice).json()
    ans = _solve_question(ch["question"])
    tok = client.post(
        "/api/parent/unlock",
        json={"challenge": ch["challenge"], "answer": ans},
        headers=alice,
    ).json()["parent_token"]
    client.cookies.clear()

    # 伪造 Cookie -> 403
    client.cookies.set("kids_parent_token", "forged.token.sig", path="/api/parent")
    r_forged = client.get(f"/api/parent/profiles/{kid}/report", headers=alice)
    assert r_forged.status_code == 403

    # 跨 owner 使用 alice 的 Cookie -> 403
    client.cookies.set("kids_parent_token", tok, path="/api/parent")
    r_cross = client.get(f"/api/parent/profiles/{kid}/report", headers=bob)
    assert r_cross.status_code == 403

    # 过期 Cookie -> 403
    clock.advance(seconds=601)
    r_exp = client.get(f"/api/parent/profiles/{kid}/report", headers=alice)
    assert r_exp.status_code == 403
