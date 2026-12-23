"""Deterministic state transitions shared between video and Win32 runs."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Anchor:
    file: str
    roi: tuple[int, int, int, int]  # x (<0 from right), y, width, height at 720p
    threshold: float = .93


@dataclass(frozen=True)
class Step:
    name: str
    target: Anchor
    guards: tuple[Anchor, ...] = ()
    after: tuple[str, ...] = ()
    timeout: float = 20
    terminal: bool = False
    victory: bool = False
    offset: tuple[int, int] = (0, 0)


class Flow:
    def __init__(self, steps, *, start=0):
        self.steps = tuple(steps)
        self.wins = self.actions = 0
        self.state = "大厅起点"
        self.last = None
        self.deadline = start + 20
        names = {s.name for s in self.steps}
        if len(names) != len(self.steps):
            raise ValueError("重复步骤")
        for s in self.steps:
            if not s.terminal and (not s.guards or not s.after or s.name in s.after or
                                   s.target in s.guards or s.name == self.state or
                                   not set(s.after) <= names | {self.state}):
                raise ValueError(f"缺少页面校验或无效的前置步骤 · {s.name}")

    def advance(self, now, locate):
        """Return a single (step, point) intent, or wait. Never touch the device."""
        if now >= self.deadline:
            raise InterruptedError(f"「{self.state}」之后未识别到预期画面，已停止")
        hits = []
        for step in self.steps:
            if not step.terminal and self.state not in step.after:
                continue
            point = locate(step.target)
            if point is None or not all(locate(a) is not None for a in step.guards):
                continue
            if step.terminal:
                raise InterruptedError(step.name)
            hits.append((step, point))
        if len(hits) > 1:
            raise InterruptedError("多个操作同时命中，已停止")
        previous, self.last = self.last, hits[0] if hits else None
        if not self.last or not previous:
            return None
        step, point = self.last
        if previous[0] != step or max(abs(a-b) for a,b in zip(previous[1], point)) > 4:
            return None
        self.last = None
        self.actions += 1
        self.state = step.name
        self.deadline = now + step.timeout
        if step.victory:
            self.wins += 1
        return step, (point[0] + step.offset[0], point[1] + step.offset[1])
