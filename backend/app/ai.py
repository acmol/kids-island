"""AI 桥接适配层（architecture §4.1、§4.2 + #621/#699）。

支持 4 种确定性/平台模式：
- none（NullProvider）：不产生任何指令（纯人工游玩）。
- mock（MockProvider）：阶段 1 轻量规则桩（保留既有单测契约）。
- director（DirectorProvider）：阶段 5 完整 AI 导演与现场改题引擎（4 类黄金节点 + 快速导航 + 主题改题/降难）。
- tonglu（TongluSiteProvider）：同路动态站点授权与每用户常驻 Agent Task 适配层，平台未就绪/断网/异常时自动优雅降级。

Provider 只返回「指令列表」，是否发布、发到哪条通道由后端决定，指令经协议严格校验。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AIProvider(ABC):
    name = "abstract"

    @abstractmethod
    def on_signal(self, signal: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        """signal: stage.sync | stage.changed | lesson.completed | stage.wrong | stage.idle | child.speak | eyecare.reached
        context: 精简的状态快照（<8KB，含昵称、课程、成绩、今日时长、最近操作等），不含其他档案数据。"""


class NullProvider(AIProvider):
    name = "none"

    def on_signal(self, signal, context):
        return []


class MockProvider(AIProvider):
    name = "mock"

    def on_signal(self, signal, context):
        nick = context.get("nickname") or "小朋友"
        if signal == "lesson.completed":
            stars = int(context.get("stars") or 0)
            stars_awarded = int(context["stars_awarded"]) if context.get("stars_awarded") is not None else stars
            play_mode = str(context.get("play_mode") or "normal")
            tainted = bool(context.get("tainted_by_ai"))
            decision_status = str(context.get("decision_status") or "")
            reject_reason = str(context.get("keep_score_rejected_reason") or "").strip()
            if play_mode == "demo" or decision_status == "skipped_demo_mode":
                text = f"波波示范完成啦！点「轮到我来试试！」，{nick}自己闯关就能赢星星哦！"
                return [{"op": "subtitle.speak", "text": text, "mood": "gentle"}]
            if reject_reason and stars_awarded == 0:
                text = f"{nick}真棒，顺利过关啦！不过{reject_reason}"
                return [{"op": "subtitle.speak", "text": text[:500], "mood": "gentle"}]
            if tainted and stars_awarded == 0:
                if context.get("keep_score_available"):
                    text = f"{nick}真棒，顺利过关啦！波波刚才帮你调了一下画面，这局先不计星星，只调画面可以让波波帮你留住星星哦！"
                else:
                    text = f"{nick}挑战完成啦！这局先不计入星星，点「轮到我来试试！」就能自己赢星星哦！"
                return [{"op": "subtitle.speak", "text": text, "mood": "gentle"}]
            if decision_status == "capped_daily" and stars_awarded == 0:
                text = f"{nick}真棒！今天的星星罐子已经装满啦，继续开心玩吧！"
                return [{"op": "subtitle.speak", "text": text, "mood": "gentle"}]
            eff = stars_awarded
            text = f"{nick}真棒，拿到 {eff} 颗星星！" if eff > 0 else (
                f"{nick}复习得真棒，这关已经拿满星星啦！" if stars > 0 and decision_status == "already_best" else f"{nick}没关系，我们再试一次吧。"
            )
            return [{"op": "subtitle.speak", "text": text, "mood": "happy" if eff > 0 else "gentle"}]
        if signal == "stage.wrong" and context.get("consecutive_wrong", 0) >= 2:
            return [
                {"op": "subtitle.speak", "text": "别着急，我们一起慢慢数一数。", "mood": "gentle"},
                {"op": "stage.act", "action": "show_hint", "payload": {"lesson_id": context.get("lesson_id")}},
            ]
        if signal == "stage.idle" and context.get("idle_sec", 0) >= 20:
            return [{"op": "subtitle.speak", "text": f"{nick}，需要波波帮忙吗？", "mood": "curious"}]
        if signal == "eyecare.reached":
            # 目标 #1010：护眼到点绝不发 stage.show 强切正在游玩的游戏，仅发温和提醒字幕
            return [
                {
                    "op": "subtitle.speak",
                    "text": "已经玩了一会儿啦，让小眼睛看一看远处休息一下，休息好可以继续回来玩哦！",
                    "mood": "sleepy",
                    "advisory": True,
                    "event_kind": "eyecare_reached",
                },
            ]
        return []


class DirectorProvider(AIProvider):
    name = "director"

    def __init__(self, courses, max_html_bytes: int = 64 * 1024):
        from .director import DirectorEngine

        self._engine = DirectorEngine(courses, max_html_bytes=max_html_bytes)

    def on_signal(self, signal: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        return self._engine.handle_signal(signal, context)


def make_provider(name: str, *, settings=None, courses=None) -> AIProvider:
    key = (name or "none").strip().lower()
    if key == "none":
        return NullProvider()
    if key == "mock":
        return MockProvider()
    if key == "director":
        if courses is None:
            return MockProvider()
        max_bytes = settings.max_html_bytes if settings is not None else 64 * 1024
        return DirectorProvider(courses, max_html_bytes=max_bytes)
    if key == "tonglu":
        from .tonglu import TongluSiteProvider

        fb_name = (settings.ai_fallback if settings is not None else "director").strip().lower()
        if fb_name == "tonglu":
            fb_name = "director"
        fallback = make_provider(fb_name, settings=settings, courses=courses)
        if settings is None:
            return fallback
        return TongluSiteProvider(settings=settings, fallback=fallback)
    return NullProvider()
