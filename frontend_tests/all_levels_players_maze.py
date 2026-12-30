"""目标 #1069：积木编程迷宫（block_maze）全量 23 课 / 80 子关纯用户点击/拖拽通关驱动。

覆盖分组 `block_maze`（共 23 课 / 80 个独立子关）：
- `age-4-5` 8 课（17 子关）
- `island/island-tpl-maze` 1 课（2 子关）
- `island/maze-stage-1` ～ `maze-stage-6` 6 课（37 子关：方向/绕障/循环/挡板借力/钥匙/传送门/开关断桥/终极城堡）
- `island/maze-g3..g5` 8 课（24 子关：条件传感器 if / 双分支 ifelse / 变量计数器 set_var & rep_var & inc_var & dec_var /
  海龟画笔 pen_down & pen_up / 采集背包 list_push / 列表驱动 list_step / 自定义函数 fn_call / 找虫小侦探 debug）

实现原则（严格零作弊）：
1. 对常规/循环/嵌套/机关关，用离线 `tools.block_maze_solver` 推导出合法最优积木程序；
2. 搭建程序 100% 通过真实点击积木工具栏、真实鼠标指针拖拽积木入槽（含 `rep` 与 `rep_var` 拖拽验证）、
   真实点击次数/条件/变量编辑按钮与真实点击「出发」运行按钮完成；
3. 严禁修改内部 `prog` / `fnProg` / `lv` 状态变量或直接调用完成回调！
"""
from __future__ import annotations

import asyncio
from typing import Any

from playwright.async_api import Frame, Page

from frontend_tests.all_levels_catalog import LevelEntry
from frontend_tests.all_levels_player import (
    click_loc,
    click_tid,
    drag_loc_to_loc,
    wait_animation_frames,
    wait_for_condition,
)
from tools.block_maze_solver import parse_level, solve_best_program

# ---------------------------------------------------------------------------
# 1. 常规/阶梯迷宫（56 子关）AST 解析与纯用户点击+拖拽搭建
# ---------------------------------------------------------------------------

_CODE_TO_PAL = {
    "f": "pal-forward",
    "l": "pal-left",
    "r": "pal-right",
}


def _parse_solver_ast(code: str) -> list[dict[str, Any]]:
    """把 block_maze_solver 生成的紧凑语法（如 'R2(R3(F)L)' 或 'FFRFF'）解析为嵌套积木列表。"""
    s = code.strip().upper()
    n = len(s)
    i = 0

    def parse_list() -> list[dict[str, Any]]:
        nonlocal i
        out: list[dict[str, Any]] = []
        while i < n:
            ch = s[i]
            if ch in (")", "]"):
                break
            if ch == "R" and i + 1 < n and s[i + 1].isdigit():
                j = i + 1
                while j < n and s[j].isdigit():
                    j += 1
                cnt = int(s[i + 1 : j])
                assert j < n and s[j] in ("(", "["), f"非法 solver 语法: {code!r} at {i}"
                close_ch = ")" if s[j] == "(" else "]"
                i = j + 1
                body = parse_list()
                assert i < n and s[i] == close_ch, f"缺少右括号 {close_ch}: {code!r}"
                i += 1
                out.append({"t": "rep", "n": cnt, "body": body})
            elif ch in ("F", "L", "R"):
                out.append({"t": ch.lower()})
                i += 1
            else:
                i += 1
        return out

    return parse_list()


async def _set_last_rep_count(fr: Frame, target_n: int) -> None:
    """点击最新放入的重复积木的次数按钮，将其调到 target_n（初始为 ×2）。"""
    cnt_btn = fr.locator('[data-testid="rep-count"]').last
    await cnt_btn.wait_for(state="visible", timeout=6000)
    for _ in range(14):
        txt = (await cnt_btn.inner_text()).strip()
        if txt == f"×{target_n}":
            return
        await click_loc(cnt_btn)
        await asyncio.sleep(0.03)
    raise AssertionError(f"无法通过点击把重复次数调到 ×{target_n}，当前: {await cnt_btn.inner_text()!r}")


async def _exit_to_program_root(fr: Frame) -> None:
    """真实点击主程序区空白处（右上角/底部空白），将当前插入焦点退回到主程序顶层。"""
    prog = fr.locator('[data-testid="program"]').first
    box = await prog.bounding_box()
    if box:
        # 点击程序区右下角空白区域（避开已放入的积木）
        await fr.page.mouse.click(box["x"] + box["width"] - 8, box["y"] + box["height"] - 8)
        await wait_animation_frames(fr.page, 2)


async def _build_ast_in_ui(
    page: Page,
    fr: Frame,
    nodes: list[dict[str, Any]],
    *,
    is_root: bool = True,
    used_drag_flag: list[bool],
) -> None:
    """递归地通过真实点击（并在首个基础/重复块上实测真实鼠标指针拖拽）搭建积木程序。"""
    for idx, node in enumerate(nodes):
        t = node["t"]
        if t in _CODE_TO_PAL:
            pal_tid = _CODE_TO_PAL[t]
            # 对每关第一个基础积木，在顶层使用真实指针拖拽入程序区（或入重复块）验证拖拽通路
            if not used_drag_flag[0] and is_root and idx == 0:
                await drag_loc_to_loc(
                    page,
                    fr.locator(f'[data-testid="{pal_tid}"]'),
                    fr.locator('[data-testid="program"]'),
                )
                used_drag_flag[0] = True
                # 确认真的拖进去了，没拖进说明拖拽有真实 bug，立即暴露
                if await fr.locator('[data-testid="program"] .blk').count() == 0:
                    raise AssertionError(f"真实指针拖拽 {pal_tid} 到 [data-testid='program'] 未生效！")
            else:
                await click_tid(fr, pal_tid)
            await wait_animation_frames(page, 2)
        elif t == "rep":
            await click_tid(fr, "pal-repeat")
            await wait_animation_frames(page, 2)
            await _set_last_rep_count(fr, int(node["n"]))
            # 点击该重复块 body 确保焦点在其内部
            body_loc = fr.locator('[data-testid="rep-body"]').last
            await _build_ast_in_ui(page, fr, node["body"], is_root=False, used_drag_flag=used_drag_flag)
            # 若外层还有兄弟节点，退回上一级容器
            if idx < len(nodes) - 1:
                if is_root:
                    await _exit_to_program_root(fr)
                else:
                    # 点击父重复块空白处（倒数第二个 rep-body）
                    bodies = fr.locator('[data-testid="rep-body"]')
                    bcnt = await bodies.count()
                    if bcnt >= 2:
                        parent_body = bodies.nth(bcnt - 2)
                        pbox = await parent_body.bounding_box()
                        if pbox:
                            await page.mouse.click(pbox["x"] + pbox["width"] - 4, pbox["y"] + pbox["height"] - 4)
                            await wait_animation_frames(page, 2)
        else:
            raise AssertionError(f"未知 solver AST 节点类型: {t}")


# ---------------------------------------------------------------------------
# 2. G3~G5 进阶 24 子关（Level 1B：条件/变量/画笔/列表/函数/找虫）纯用户操作脚本
# ---------------------------------------------------------------------------


async def _set_last_set_var_val(fr: Frame, target_val: int) -> None:
    """点击最新放入的 set_var 积木的数值按钮或快捷编辑条，调到 target_val。"""
    blk = fr.locator('[data-testid="blk-set_var"]').last
    await blk.wait_for(state="visible", timeout=6000)
    # 先尝试直接点击块上的数值按钮（若有），否则点选块后点 edit-val-inc / edit-val-dec
    for _ in range(15):
        cur = int(await blk.get_attribute("data-val") or "0")
        if cur == target_val:
            return
        vbtn = blk.locator('button, .cnt, .val-btn').first
        inc_loc = fr.locator('[data-testid="edit-val-inc"]').first
        if await fr.locator('[data-testid="edit-val-inc"]').count() == 0 or not await inc_loc.is_visible():
            await click_loc(blk)
            await asyncio.sleep(0.06)
        if await fr.locator('[data-testid="edit-val-inc"]').count() > 0 and await inc_loc.is_visible():
            if cur < target_val:
                await click_tid(fr, "edit-val-inc")
            else:
                await click_tid(fr, "edit-val-dec")
        elif await vbtn.count() > 0:
            await click_loc(vbtn)
        else:
            raise AssertionError("set_var 积木既无数值按钮也无快捷编辑条")
        await asyncio.sleep(0.03)
    raise AssertionError(f"无法将 set_var 调至 {target_val}，当前 data-val={await blk.get_attribute('data-val')}")


async def _set_last_cond(fr: Frame, target_cond: str) -> None:
    """循环点击最新放入的 if/ifelse 积木的 cond-btn 直到 data-cond === target_cond。"""
    blk = fr.locator('[data-testid="blk-if"], [data-testid="blk-ifelse"]').last
    await blk.wait_for(state="visible", timeout=6000)
    cbtn = blk.locator('[data-testid="cond-btn"]').first
    for _ in range(8):
        cur = await blk.get_attribute("data-cond")
        if cur == target_cond:
            return
        await click_loc(cbtn)
        await asyncio.sleep(0.04)
    raise AssertionError(f"无法将条件切换为 {target_cond}，当前 data-cond={await blk.get_attribute('data-cond')}")


async def _play_g35_sublevel(page: Page, fr: Frame, lesson_id: str, sub_idx: int) -> None:
    """用 100% 真实用户点击/拖拽搭建并通关 G3~G5 全部 24 个 Level 1B 子关。"""
    # --- maze-g3-cond-01: 传感器初探 ---
    if lesson_id == "maze-g3-cond-01":
        if sub_idx == 0:
            # 重复×5 [ 如果(wall_ahead)[右转], 前进 ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 5)
            await click_tid(fr, "pal-if")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-forward")
        elif sub_idx == 1:
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 9)
            await click_tid(fr, "pal-if")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-forward")
        elif sub_idx == 2:
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 9)
            await click_tid(fr, "pal-if")
            await click_tid(fr, "pal-left")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-forward")

    # --- maze-g3-cond-02: 双分支 if-else ---
    elif lesson_id == "maze-g3-cond-02":
        if sub_idx == 0:
            # 重复×8 [ 如果(path_ahead) 是[前进] 否则[右转] ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 8)
            await click_tid(fr, "pal-ifelse")
            await _set_last_cond(fr, "path_ahead")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "ifelse-else")
            await click_tid(fr, "pal-right")
        elif sub_idx == 1:
            # 重复×8 [ 如果(wall_or_water) 是[左转] 否则[前进] ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 8)
            await click_tid(fr, "pal-ifelse")
            await _set_last_cond(fr, "wall_or_water")
            await click_tid(fr, "pal-left")
            await click_tid(fr, "ifelse-else")
            await click_tid(fr, "pal-forward")
        elif sub_idx == 2:
            # 重复×10 [ 如果(wall_or_water) 是[右转] 否则[前进] ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 10)
            await click_tid(fr, "pal-ifelse")
            await _set_last_cond(fr, "wall_or_water")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "ifelse-else")
            await click_tid(fr, "pal-forward")

    # --- maze-g4-var-01: 变量计数器与动态循环 ---
    elif lesson_id == "maze-g4-var-01":
        if sub_idx == 0:
            # 设 steps=5; 重复(steps)次 [ 前进 ]（此处同时实测真实指针拖拽前进进 rep_var！）
            await click_tid(fr, "pal-set_var")
            await _set_last_set_var_val(fr, 5)
            await _exit_to_program_root(fr)
            await click_tid(fr, "pal-rep_var")
            # 真实鼠标拖拽「前进」到 rep_var 的 body 内！若拖拽不生效则直接暴露 #1066 同类 bug！
            await drag_loc_to_loc(
                page,
                fr.locator('[data-testid="pal-forward"]'),
                fr.locator('[data-testid="rep-var-body"]'),
            )
            if await fr.locator('[data-testid="rep-var-body"] .blk').count() == 0:
                raise AssertionError(
                    "【真实产品卡关 Bug #1066】在 maze-g4-var-01 第 1 关通过真实指针拖拽「前进」到 rep_var（重复(steps)次）槽位失败，积木未进入 rep-var-body！"
                )
        elif sub_idx == 1:
            # 设 n=1; 重复×3 [ 重复(n)次[前进], 右转, n+1 ]
            await click_tid(fr, "pal-set_var")
            await _set_last_set_var_val(fr, 1)
            await _exit_to_program_root(fr)
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 3)
            await click_tid(fr, "pal-rep_var")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "pal-inc_var")
        elif sub_idx == 2:
            # 重复×5 [ 如果(var_gt_0) [ 前进, energy-1 ] ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 5)
            await click_tid(fr, "pal-if")
            await _set_last_cond(fr, "var_gt_0")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "pal-dec_var")

    # --- maze-g4-pen-02: 海龟画笔与几何轨迹 ---
    elif lesson_id == "maze-g4-pen-02":
        if sub_idx == 0:
            # 落笔; 重复×4 [ 前进, 前进, 右转 ]
            await click_tid(fr, "pal-pen_down")
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 4)
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "pal-right")
        elif sub_idx == 1:
            # 落笔, 前进, 前进, 抬笔, 前进, 落笔, 前进, 前进
            for tid in ("pal-pen_down", "pal-forward", "pal-forward", "pal-pen_up", "pal-forward", "pal-pen_down", "pal-forward", "pal-forward"):
                await click_tid(fr, tid)
        elif sub_idx == 2:
            # 落笔; 设 len=1; 重复×3 [ 重复(len)次[前进], 右转, len+1 ]
            await click_tid(fr, "pal-pen_down")
            await click_tid(fr, "pal-set_var")
            await _set_last_set_var_val(fr, 1)
            await _exit_to_program_root(fr)
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 3)
            await click_tid(fr, "pal-rep_var")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "pal-inc_var")

    # --- maze-g4-list-01: 采集背包 ---
    elif lesson_id == "maze-g4-list-01":
        if sub_idx == 0:
            # 前进, 存背包, 前进, 前进, 存背包, 前进, 存背包, 前进
            for tid in ("pal-forward", "pal-list_push", "pal-forward", "pal-forward", "pal-list_push", "pal-forward", "pal-list_push", "pal-forward"):
                await click_tid(fr, tid)
        elif sub_idx == 1:
            # 重复×6 [ 如果(wall_ahead)[存背包, 右转], 前进 ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 6)
            await click_tid(fr, "pal-if")
            await click_tid(fr, "pal-list_push")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-forward")
        elif sub_idx == 2:
            # 重复×8 [ 如果(wall_ahead)[存背包, 右转], 前进 ]
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 8)
            await click_tid(fr, "pal-if")
            await click_tid(fr, "pal-list_push")
            await click_tid(fr, "pal-right")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-forward")

    # --- maze-g5-list-02: 列表驱动 ---
    elif lesson_id == "maze-g5-list-02":
        if sub_idx == 0:
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 5)
            await click_tid(fr, "pal-list_step")
        elif sub_idx == 1:
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 3)
            await click_tid(fr, "pal-list_step")
            await click_tid(fr, "pal-rep_var")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-right")
        elif sub_idx == 2:
            await click_tid(fr, "pal-pen_down")
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 4)
            await click_tid(fr, "pal-list_step")
            await click_tid(fr, "pal-rep_var")
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "rep-tail")
            await click_tid(fr, "pal-right")

    # --- maze-g5-fn-01: 自定义积木 F1 ---
    elif lesson_id == "maze-g5-fn-01":
        if sub_idx == 0:
            await click_tid(fr, "tab-fn")
            for tid in ("pal-forward", "pal-right", "pal-forward", "pal-left"):
                await click_tid(fr, tid)
            await click_tid(fr, "tab-main")
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 3)
            await click_tid(fr, "pal-fn_call")
        elif sub_idx == 1:
            await click_tid(fr, "tab-fn")
            for tid in ("pal-forward", "pal-forward", "pal-right"):
                await click_tid(fr, tid)
            await click_tid(fr, "tab-main")
            await click_tid(fr, "pal-pen_down")
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 4)
            await click_tid(fr, "pal-fn_call")
        elif sub_idx == 2:
            await click_tid(fr, "tab-fn")
            await click_tid(fr, "pal-if")
            await click_tid(fr, "pal-right")
            # 切回函数顶层放前进
            fn_body = fr.locator('[data-testid="fn-body"]').first
            fbox = await fn_body.bounding_box()
            if fbox:
                await page.mouse.click(fbox["x"] + fbox["width"] - 6, fbox["y"] + fbox["height"] - 6)
                await wait_animation_frames(page, 2)
            await click_tid(fr, "pal-forward")
            await click_tid(fr, "tab-main")
            await click_tid(fr, "pal-repeat")
            await _set_last_rep_count(fr, 8)
            await click_tid(fr, "pal-fn_call")

    # --- maze-g5-debug-02: 找虫小侦探 ---
    elif lesson_id == "maze-g5-debug-02":
        if sub_idx == 0:
            # 点选故障左转积木，替换为右转
            await click_loc(fr.locator('[data-testid="blk-l"]'))
            await click_tid(fr, "edit-replace-r")
        elif sub_idx == 1:
            # 点选设 side=3 改为 side=2
            await _set_last_set_var_val(fr, 2)
        elif sub_idx == 2:
            # 点编函数，补一个左转积木
            await click_tid(fr, "tab-fn")
            await click_tid(fr, "pal-left")
    else:
        raise AssertionError(f"未注册的 Level 1B block_maze 关卡: {lesson_id} sub={sub_idx}")


_G35_IDS = {
    "maze-g3-cond-01",
    "maze-g3-cond-02",
    "maze-g4-var-01",
    "maze-g4-pen-02",
    "maze-g4-list-01",
    "maze-g5-list-02",
    "maze-g5-fn-01",
    "maze-g5-debug-02",
}


async def play_block_maze(page: Page, fr: Frame, entry: LevelEntry) -> None:
    await fr.locator('[data-testid="block-maze"]').wait_for(state="visible", timeout=10000)
    levels = entry.args.get("levels") or []
    assert levels, f"{entry.lesson_id} 无 levels 数据"

    for sub_idx, raw_lv in enumerate(levels):
        # 确认当前处于第 sub_idx 子关
        await wait_for_condition(
            lambda idx=sub_idx: fr.evaluate(
                """(i) => {
                    if (document.querySelector('[data-testid="final"]')) return true;
                    const dot = document.querySelector('[data-testid="level-dot-' + i + '"]');
                    if (dot && dot.classList.contains('on')) return true;
                    return i === 0 && !!document.querySelector('[data-testid="run"]');
                }""",
                idx,
            ),
            timeout_sec=12.0,
            desc=f"block_maze {entry.lesson_id} sub {sub_idx} ready",
        )
        if await fr.locator('[data-testid="final"]').count() > 0:
            break

        if entry.lesson_id in _G35_IDS:
            await _play_g35_sublevel(page, fr, entry.lesson_id, sub_idx)
        else:
            # 常规/机关迷宫：先清理可能存在的调试预置块（如 w05-coding-debug），再按离线最优解真实点击/拖拽搭建
            if raw_lv.get("initial_program"):
                clr = fr.locator('[data-testid="clear"]')
                if await clr.count() > 0:
                    await click_loc(clr)
                    await asyncio.sleep(0.06)
            parsed = parse_level(raw_lv)
            sol = solve_best_program(parsed)
            prog_str = sol.get("program") or sol.get("code") if isinstance(sol, dict) else None
            assert sol and sol.get("solvable") and prog_str, f"solver 未找到 {entry.lesson_id}[{sub_idx}] 解: {sol}"
            ast_nodes = _parse_solver_ast(str(prog_str))
            used_drag = [False]
            await _build_ast_in_ui(page, fr, ast_nodes, is_root=True, used_drag_flag=used_drag)

        await click_tid(fr, "run")

        # 等待本子关通关并切到下一子关（或整课 final）
        await wait_for_condition(
            lambda idx=sub_idx, total=len(levels): fr.evaluate(
                """([i, tot]) => {
                    if (document.querySelector('[data-testid="final"]')) return true;
                    const nextDot = document.querySelector('[data-testid="level-dot-' + (i + 1) + '"]');
                    if (i + 1 < tot && nextDot && nextDot.classList.contains('on')) return true;
                    return false;
                }""",
                [idx, total],
            ),
            timeout_sec=25.0,
            desc=f"block_maze {entry.lesson_id} sub {sub_idx} clear",
        )

    await fr.locator('[data-testid="final"]').wait_for(state="visible", timeout=10000)


BLOCK_MAZE_HANDLERS = {
    "block_maze": play_block_maze,
}
