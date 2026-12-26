"""agent 指挥采集：告诉操作的人演示哪个任务，每条录完看质检结果，不合格就请对方重来。

- 大模型做成可替换的接口 `LanguageModel`（一个 `complete(system, user)` 函数 + `model_id`）。没有联网模型时用
  `ScriptedModel` 离线跑通。**还没有接任何真实的大模型**。
- 指令原文就是这一条的任务标签（写进 manifest.instruction）。
- `Director.caption()` 返回要叠在视频上的“当前是哪个模型在指挥”的字幕，随模型替换自动变化。
- 模型出错或返回空文本时，退回固定模板，并把这件事记进返回值（`fallback=True`），不假装是模型说的。
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Optional, Protocol


class LanguageModel(Protocol):
    model_id: str

    def complete(self, system: str, user: str) -> str: ...


class Speaker(Protocol):
    def say(self, text: str) -> None: ...


class ConsoleSpeaker:
    def say(self, text: str) -> None:
        print(f"[agent] {text}")


class RecordingSpeaker:
    """只记录说过什么（测试用）。"""

    def __init__(self) -> None:
        self.spoken: list[str] = []

    def say(self, text: str) -> None:
        self.spoken.append(text)


class SayCommandSpeaker:                       # pragma: no cover - 依赖 macOS 的 say 命令与音频设备，未实测
    def __init__(self, voice: Optional[str] = None) -> None:
        if shutil.which("say") is None:
            raise RuntimeError("没有找到 say 命令（只有 macOS 自带）")
        self.voice = voice

    def say(self, text: str) -> None:
        cmd = ["say"] + (["-v", self.voice] if self.voice else []) + [text]
        subprocess.run(cmd, check=False, timeout=60)


@dataclass
class TaskSpec:
    task_id: str
    kind: str                       # wipe | pick_place …
    goal: str                       # 例如 “把桌面上的污渍擦干净”
    scene_type: str = "bench"
    duration_s: tuple = (4.0, 60.0)   # 合理时长范围，质检用它判断时长异常


class ScriptedModel:
    """离线占位模型：按模板出话，不是真正的语言模型。"""

    model_id = "scripted-offline"

    def complete(self, system: str, user: str) -> str:
        if user.startswith("INSTRUCT"):
            goal = user.split("goal=", 1)[1].split("\n", 1)[0]
            return f"请演示：{goal}。"
        if user.startswith("RETRY"):
            reasons = user.split("reasons=", 1)[1].split("\n", 1)[0]
            return f"这一条没有通过检查（{reasons}）。请重新来一次，动作可以慢一点、连贯一点。"
        return ""


@dataclass
class Instruction:
    instruction_id: str
    text: str                       # 同时是任务标签
    task: TaskSpec
    attempt: int
    model_id: str
    fallback: bool = False
    provider: Optional[dict] = None   # 模型适配器的 info()：provider、接口主机名；没有密钥等敏感内容

    def agent_info(self) -> dict:
        info = {"model_id": self.model_id, "instruction_id": self.instruction_id, "attempt": self.attempt,
                "fallback_template": self.fallback}
        if self.provider:
            info["provider"] = self.provider
        return info


@dataclass
class Review:
    accepted: bool
    retry: bool
    message: str
    reasons: list = field(default_factory=list)
    fallback: bool = False


HOW_TO = "按一下示教键开始，拖着机械臂完成动作，做完再按一次。"
SYSTEM_PROMPT = ("你是数据采集现场的指挥员。用一两句话、口语化地告诉操作的人演示什么任务或者为什么要重来。"
                 "用户消息以 INSTRUCT 开头时，给出要演示的任务（goal=后面的内容）；以 RETRY 开头时，"
                 "根据 reasons=后面的原因请对方重做并说明怎么改。只输出要说的话，不要提技术细节编号，不要超过 80 字。")


class Director:
    def __init__(self, model: LanguageModel, speaker: Optional[Speaker] = None, *, max_attempts: int = 3) -> None:
        self.model = model
        self.speaker = speaker or ConsoleSpeaker()
        self.max_attempts = max_attempts
        self._counter = 0

    def caption(self) -> str:
        return f"agent: {self.model.model_id}"

    def _ask(self, user: str, template: str) -> tuple[str, bool]:
        try:
            text = (self.model.complete(SYSTEM_PROMPT, user) or "").strip()
        except Exception:                          # 模型不可用不能让采集停下
            text = ""
        if not text or len(text) > 300:
            return template, True
        return text, False

    def instruct(self, task: TaskSpec, attempt: int = 1) -> Instruction:
        self._counter += 1
        template = f"请演示：{task.goal}。"
        text, fallback = self._ask(f"INSTRUCT goal={task.goal}\nattempt={attempt}", template)
        info = getattr(self.model, "info", None)
        ins = Instruction(f"ins_{self._counter:04d}", text, task, attempt, self.model.model_id, fallback,
                          info() if callable(info) else None)
        self.speaker.say(text)
        if attempt == 1:                       # 操作提示只口头说，不进任务标签
            self.speaker.say(HOW_TO)
        return ins

    def review(self, report: dict, attempt: int) -> Review:
        """把质检报告变成给操作者的话。通过 → 接受；没通过且还有次数 → 请重来；次数用完 → 不再要求重来。"""
        verdict = report["verdict"]
        if verdict == "passed":
            text = "这一条合格，已保存。"
            self.speaker.say(text)
            return Review(True, False, text)
        # 先说没通过的原因；只有警告时才说警告
        fails = [c["message"] or c["title"] for c in report["checks"] if c["status"] == "fail"]
        warns = [c["message"] or c["title"] for c in report["checks"] if c["status"] == "warn"]
        reasons = fails or warns
        short = "；".join(reasons[:3]) or "质检未通过"
        if attempt >= self.max_attempts:
            text = f"已经试了 {attempt} 次仍有问题（{short}），这一条先留给人工复核。"
            self.speaker.say(text)
            return Review(False, False, text, reasons)
        template = f"这一条没有通过检查（{short}）。请重新来一次。"
        text, fallback = self._ask(f"RETRY reasons={short}\nattempt={attempt}", template)
        self.speaker.say(text)
        return Review(False, True, text, reasons, fallback)
