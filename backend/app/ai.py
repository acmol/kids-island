"""AI 桥接适配层（architecture §4.1）。

底座阶段只定义接口并提供两个确定性实现：
- NullProvider：不产生任何指令（纯人工游玩）。
- MockProvider：规则引擎，用固定话术响应信号，供联调；M3 再替换为同路站点授权桥。
Provider 只返回「指令列表」，是否发布、发到哪条通道由后端决定，Provider 永远拿不到数据库连接。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AIProvider(ABC):
    name = "abstract"

    @abstractmethod
    def on_signal(self, signal: str, context: dict[str, Any]) -> list[dict[str, Any]]:
        """signal: lesson.completed | stage.wrong | stage.idle | child.speak | eyecare.reached | stage.changed
        context: 精简的状态快照（昵称、课程、成绩、今日时长等），不含其他档案数据。"""


class NullProvider(AIProvider):
    name = "none"

    def on_signal(self, signal, context):
        return []


class MockProvider(AIProvider):
    name = "mock"

    def on_signal(self, signal, context):
        nick = context.get("nickname") or "小朋友"
        if signal == "lesson.completed":
            stars = context.get("stars", 0)
            text = f"{nick}真棒，拿到 {stars} 颗星星！" if stars else f"{nick}没关系，我们再试一次吧。"
            return [{"op": "subtitle.speak", "text": text, "mood": "happy" if stars else "gentle"}]
        if signal == "stage.wrong" and context.get("consecutive_wrong", 0) >= 2:
            return [
                {"op": "subtitle.speak", "text": "别着急，我们一起慢慢数一数。", "mood": "gentle"},
                {"op": "stage.act", "action": "show_hint", "payload": {"lesson_id": context.get("lesson_id")}},
            ]
        if signal == "stage.idle" and context.get("idle_sec", 0) >= 20:
            return [{"op": "subtitle.speak", "text": f"{nick}，需要波波帮忙吗？", "mood": "curious"}]
        if signal == "eyecare.reached":
            return [
                {"op": "stage.show", "kind": "companion", "scene": "sleepy"},
                {"op": "subtitle.speak", "text": "今天玩得够久啦，让眼睛休息一下，明天再见！", "mood": "sleepy"},
            ]
        return []


def make_provider(name: str) -> AIProvider:
    return {"none": NullProvider, "mock": MockProvider}.get(name.lower(), NullProvider)()
