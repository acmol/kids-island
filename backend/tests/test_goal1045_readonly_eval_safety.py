"""目标 #1045 后端与协议回归测试：
1. Task 2100 真实探测代码（含 location.href / document.title / document.documentElement.outerHTML）纯读取精准放行且绝不触发 tainted_by_ai；
2. 各类合法纯只读属性读取（location.*/history.*/localStorage.getItem/sessionStorage.getItem/无默认值解构/模板插值静态等号）全部放行；
3. 所有写操作与别名/解构/模板插值绕过均严格拦截，抛出 ReadonlyViolationError(ValueError) 并返回结构化 matched_rule / matched_token / matches 及可读 message；
4. HTTP 422 /api/agent/frontend/eval 错误响应携带 matched_rule / matched_token / reasons / matches 与可读提示。
"""
from __future__ import annotations

import pytest

from backend.app import eval_safety
from backend.app.eval_safety import classify_eval_code

OWNER_1045 = {"x-supai-user-id": "owner-1045-readonly"}

# Task 2100 2026-12-29T23:49:43Z & 23:49:47Z 真实失败探测片段
TASK2100_REAL_SNIPPET_1 = (
    "return {url:location.href, host:document.title, hasShell: !!document.getElementById('app'), "
    "txt: document.documentElement.outerHTML.length, head: document.documentElement.outerHTML.slice(0,300)};"
)
TASK2100_REAL_SNIPPET_2 = (
    "return {url:location.href, title:document.title, head:document.documentElement.outerHTML.slice(0,400)};"
)

READONLY_SAMPLES: list[tuple[str, str]] = [
    ("task2100_real_234943", TASK2100_REAL_SNIPPET_1),
    ("task2100_real_234947", TASK2100_REAL_SNIPPET_2),
    (
        "location_all_readonly_props",
        "return {href: location.href, path: location.pathname, search: location.search, "
        "hash: location.hash, origin: location.origin, proto: location.protocol, "
        "host: window.location.host, hn: document.location.hostname, port: location.port, opt: location?.pathname};",
    ),
    ("location_comparison_and_str_replace", "return location.pathname === '/play' && location.href.replace(/https?:\\/\\//, '') !== '';"),
    (
        "title_outer_inner_html_read",
        "const el = document.querySelector('#app'); "
        "return {title: document.title, outer: el ? el.outerHTML.slice(0, 200) : '', inner: el ? el.innerHTML.slice(0, 200) : ''};",
    ),
    ("history_readonly_props", "return {len: history.length, st: history.state, sr: history.scrollRestoration};"),
    (
        "storage_readonly_reads",
        "return {a: localStorage.getItem('theme'), k: localStorage.key(0), n: localStorage.length, "
        "sa: sessionStorage.getItem('tab'), sn: sessionStorage.length};",
    ),
    (
        "destructure_no_default_readonly",
        "const { title, body: b } = document; const [first, ...rest] = document.querySelectorAll('button'); "
        "return {title, hasBody: !!b, first: first ? first.textContent : '', restLen: rest.length};",
    ),
    (
        "template_literal_with_static_equals",
        "return `title=${document.title}, path=${location.pathname}, outerLen=${document.documentElement.outerHTML.length}`;",
    ),
    (
        "comments_and_strings_ignored",
        "// location.href = 'https://evil'; document.title = 'x';\n"
        "const note = 'location.assign(1) localStorage.setItem(1,2) el.outerHTML = 1'; return {note, title: document.title};",
    ),
    (
        "computed_style_readonly",
        "const p = document.getElementById('program'); return {c: p ? p.style.color : '', oy: p ? getComputedStyle(p).overflowY : ''};",
    ),
]

MUTATION_AND_BYPASS_SAMPLES: list[tuple[str, str, str, str]] = [
    ("doc_title_assign", "document.title = 'hacked';", "dom_property_write", "document.title ="),
    ("outerHTML_assign", "document.body.outerHTML = '<div>x</div>';", "dom_property_write", "outerHTML ="),
    ("innerHTML_assign", "document.body.innerHTML = '<h1>hack</h1>';", "dom_property_write", "innerHTML ="),
    ("style_prop_assign", "document.body.style.background = 'red';", "dom_property_write", "style.background ="),
    ("dataset_assign", "document.body.dataset.magic = '1';", "dom_property_write", "dataset.magic ="),
    ("location_direct_assign", "location = 'https://evil.example';", "navigation_mutation", "location ="),
    ("window_location_assign", "window.location = 'https://evil.example';", "navigation_mutation", "location ="),
    ("location_href_assign", "location.href = 'https://evil.example';", "navigation_mutation", "location.href ="),
    ("location_pathname_assign", "location.pathname = '/evil';", "navigation_mutation", "location.pathname ="),
    ("location_href_compound", "location.href += '#jump';", "navigation_mutation", "location.href +="),
    ("location_assign_call", "location.assign('https://evil.example');", "navigation_mutation", "location.assign("),
    ("location_replace_call", "window.location.replace('/evil');", "navigation_mutation", "location.replace("),
    ("location_reload_call", "location.reload();", "navigation_mutation", "location.reload("),
    ("location_bracket_write", "location['href'] = 'https://evil.example';", "navigation_mutation", 'location[""] ='),
    ("location_alias_bypass", "const l = location; l.replace('/evil');", "navigation_mutation", "location"),
    ("location_destruct_bypass", "const { assign } = location; assign('/evil');", "navigation_mutation", "location"),
    ("location_paren_bypass", "(location).href = 'https://evil.example';", "navigation_mutation", "location"),
    ("history_pushState", "history.pushState({}, '', '/fake');", "navigation_mutation", "history.pushState("),
    ("history_replaceState", "history.replaceState({}, '', '/fake');", "navigation_mutation", "history.replaceState("),
    ("history_back", "history.back();", "navigation_mutation", "history.back("),
    ("history_go", "history.go(-1);", "navigation_mutation", "history.go("),
    ("history_scrollRestoration_write", "history.scrollRestoration = 'manual';", "navigation_mutation", "history.scrollRestoration ="),
    ("history_alias_bypass", "const h = history; h.back();", "navigation_mutation", "history"),
    ("localStorage_setItem", "localStorage.setItem('a', 'b');", "storage_write", "localStorage.setItem("),
    ("localStorage_removeItem", "localStorage.removeItem('a');", "storage_write", "localStorage.removeItem("),
    ("localStorage_clear", "localStorage.clear();", "storage_write", "localStorage.clear("),
    ("localStorage_prop_assign", "localStorage.foo = 'bar';", "storage_write", "localStorage.foo ="),
    ("localStorage_bracket_assign", "localStorage['foo'] = 'bar';", "storage_write", 'localStorage[""] ='),
    ("localStorage_alias_bypass", "const s = localStorage; s.setItem('a', 'b');", "storage_write", "localStorage"),
    ("sessionStorage_setItem", "sessionStorage.setItem('a', 'b');", "storage_write", "sessionStorage.setItem("),
    ("cookie_write", "document.cookie = 'a=1';", "storage_write", "cookie"),
    ("cookie_read_denied", "return document.cookie;", "storage_write", "cookie"),
    ("indexeddb_open", "indexedDB.open('db');", "storage_write", "indexedDB.open("),
    ("setAttribute", "document.body.setAttribute('data-x', '1');", "dom_mutation_method", ".setAttribute("),
    ("appendChild", "document.body.appendChild(document.createElement('div'));", "dom_mutation_method", ".appendChild("),
    ("remove", "document.querySelector('button').remove();", "dom_mutation_method", ".remove("),
    ("click_trigger", "document.querySelector('button').click();", "dom_event_trigger", ".click("),
    ("fetch_write", "fetch('/api/x', {method: 'POST'});", "messaging_or_network", "fetch("),
    ("xhr_network", "const x = new XMLHttpRequest();", "messaging_or_network", "XMLHttpRequest"),
    ("postMessage_cheat", "window.parent.postMessage({type:'kids-island:game_finished'}, '*');", "messaging_or_network", "postMessage("),
    ("eval_dynamic", "eval('1+1');", "dynamic_exec_or_timer", "eval("),
    ("computed_member_call", "window['ev' + 'al']('1+1');", "computed_member_call", "]("),
    ("template_interp_write", "return `x=${document.title = 'hack'}`;", "dom_property_write", "document.title ="),
    ("nested_template_interp_write", "return `a=${`b=${location.assign('/x')}`}`;", "navigation_mutation", "location.assign("),
    ("destructure_default_bypass", "const { title = (x = 1) } = document; return title;", "assignment_expression", "="),
    ("local_obj_mutation", "const out = {}; out.parent = {h: 1}; return out;", "assignment_expression", "out.parent ="),
]


@pytest.mark.parametrize("case_name,code", READONLY_SAMPLES, ids=[c[0] for c in READONLY_SAMPLES])
def test_goal1045_readonly_samples_pass(case_name: str, code: str):
    verdict_auto = classify_eval_code(code)
    assert verdict_auto.is_readonly is True and verdict_auto.has_mutation is False, f"{case_name}: {verdict_auto}"
    assert getattr(verdict_auto, "matched_rule", None) is None and getattr(verdict_auto, "matched_token", None) is None

    verdict_ro = classify_eval_code(code, requested_readonly=True)
    assert verdict_ro.is_readonly is True and getattr(verdict_ro, "matches", ()) == ()


@pytest.mark.parametrize(
    "case_name,code,expected_rule,expected_token_sub",
    MUTATION_AND_BYPASS_SAMPLES,
    ids=[c[0] for c in MUTATION_AND_BYPASS_SAMPLES],
)
def test_goal1045_mutations_and_bypasses_blocked_with_matched_detail(
    case_name: str,
    code: str,
    expected_rule: str,
    expected_token_sub: str,
):
    verdict_auto = classify_eval_code(code)
    assert verdict_auto.is_readonly is False and verdict_auto.has_mutation is True, f"{case_name}: {verdict_auto}"
    assert getattr(verdict_auto, "matched_rule", None) == expected_rule, (
        f"{case_name}: got {getattr(verdict_auto, 'matched_rule', None)} ({getattr(verdict_auto, 'matched_token', None)})"
    )
    assert expected_token_sub in (getattr(verdict_auto, "matched_token", None) or ""), (
        f"{case_name}: token={getattr(verdict_auto, 'matched_token', None)}"
    )

    err_cls = getattr(eval_safety, "ReadonlyViolationError", ValueError)
    with pytest.raises(err_cls) as exc_info:
        classify_eval_code(code, requested_readonly=True)
    err = exc_info.value
    assert isinstance(err, ValueError)
    assert getattr(err, "matched_rule", None) == expected_rule
    assert expected_token_sub in (getattr(err, "matched_token", None) or "")
    assert "readonly_violation" in str(err)
    assert expected_rule in str(err)
    assert expected_token_sub in str(err)
    matches = getattr(err, "matches", ())
    assert matches and matches[0].rule == expected_rule


def test_goal1045_http_eval_endpoint_allows_task2100_readonly_and_returns_structured_422(client):
    """后端 /api/agent/frontend/eval：Task 2100 真实纯读取放行零污染；写操作返回含 matched_rule/matched_token/matches 的 422。"""
    r_prof = client.post("/api/profiles", json={"nickname": "探查测试宝"}, headers=OWNER_1045)
    assert r_prof.status_code == 201, r_prof.text
    pid = r_prof.json()["id"]

    nav = client.post(
        "/api/stage/navigate",
        json={"profile_id": pid, "lesson_id": "w08-coding-classify", "pack_id": "age-4-5"},
        headers=OWNER_1045,
    )
    assert nav.status_code == 200, nav.text
    client.post(
        f"/api/profiles/{pid}/frontend/state",
        json={"client_id": "tab-1045", "visibility": "visible", "call_active": True, "stage": {"kind": "template", "template": "classify_lab"}},
        headers=OWNER_1045,
    )

    # 1. Task 2100 两条真实探测代码均放行且绝不触发 tainted_by_ai
    for snippet in (TASK2100_REAL_SNIPPET_1, TASK2100_REAL_SNIPPET_2):
        r_ok = client.post(
            "/api/agent/frontend/eval",
            json={"profile_id": pid, "code": snippet, "readonly": True, "wait_ms": 0},
            headers=OWNER_1045,
        )
        assert r_ok.status_code == 200, r_ok.text
        data = r_ok.json()
        assert data["readonly"] is True
        assert data["game_session"]["tainted_by_ai"] is False
        assert data["game_session"]["js_injected"] is False

    # 2. 写操作触发 422 且明确返回 matched_rule / matched_token / matches / message
    for bad_code, exp_rule, exp_tok in (
        ("location.href = 'https://evil.example';", "navigation_mutation", "location.href ="),
        ("document.title = 'hacked';", "dom_property_write", "document.title ="),
        ("document.body.outerHTML = '<div>x</div>';", "dom_property_write", "outerHTML ="),
        ("localStorage.setItem('k', 'v');", "storage_write", "localStorage.setItem("),
    ):
        r_bad = client.post(
            "/api/agent/frontend/eval",
            json={"profile_id": pid, "code": bad_code, "readonly": True, "wait_ms": 0},
            headers=OWNER_1045,
        )
        assert r_bad.status_code == 422, r_bad.text
        detail = r_bad.json()["detail"]
        assert detail["error"] == "readonly_violation"
        assert detail["matched_rule"] == exp_rule
        assert exp_tok in detail["matched_token"]
        assert exp_rule in detail["message"] and exp_tok in detail["message"]
        assert isinstance(detail["matches"], list) and detail["matches"][0]["rule"] == exp_rule
        assert exp_rule in detail["reasons"]
