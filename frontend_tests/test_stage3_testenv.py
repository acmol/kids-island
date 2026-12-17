"""阶段 3 测试环境（平台临时站）实测：在真实代理后的主舞台里玩通 6 个通用模板。

KIDS_E2E_BASE_URL=https://<临时站> KIDS_E2E_LOGIN_FILE=/path/login.json KIDS_SHOTS_DIR=artifacts/s3-testenv \
    python -m pytest frontend_tests/test_stage3_testenv.py -v
"""
from __future__ import annotations

import os

import pytest

from conftest import active_frame, close_page, get_state, goto_ready, open_lesson, open_page, shot
from test_stage3_templates import EXPECT_WRONG, LESSON, PLAY, TEMPLATES
from test_testenv_live import login_test_env

pytestmark = pytest.mark.skipif(not os.environ.get("KIDS_E2E_BASE_URL"), reason="未设置 KIDS_E2E_BASE_URL")


@pytest.mark.parametrize("tid", TEMPLATES)
def test_testenv_template_in_main_stage(server, browser, shots_dir, tid):
    page = open_page(browser, server, 1024, 768, None)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        login_test_env(page, server["base_url"])
        goto_ready(page, server["base_url"])
        stars0 = get_state(page)["stars"]
        open_lesson(page, LESSON[tid], '[data-testid="stage-iframe"]')
        # 线上站会恢复上一次的舞台，旧 iframe 会先出现；等到目标模板的 iframe 再取 frame
        page.wait_for_selector(f'[data-testid="stage-iframe"][data-template="{tid}"]', timeout=int(30000 * float(os.environ.get("KIDS_E2E_TIMEOUT_SCALE", "1"))))
        frame = active_frame(page, '[data-testid="badge"]')
        page.wait_for_timeout(700)
        st = get_state(page)
        assert st["stage"]["kind"] == "template" and st["stage"]["template"] == tid
        assert page.get_attribute('[data-testid="stage-iframe"]', "sandbox") == "allow-scripts"
        shot(page, shots_dir, f"testenv-s3-{tid}-00.png")
        PLAY[tid](frame, page, lambda name: shot(page, shots_dir, f"testenv-s3-{tid}-{name}.png"))
        page.wait_for_selector("#reward-pop.show", timeout=30000)
        page.wait_for_timeout(800)
        shot(page, shots_dir, f"testenv-s3-{tid}-99-reward.png")
        # 星星只在刷新该课最好成绩时增加；线上重复实测同一课不再加星，所以只要求不减少
        assert get_state(page)["stars"] >= stars0
        assert EXPECT_WRONG[tid] >= 1
    finally:
        close_page(page)
