"""Classify explicit result banners. Missing NEW alone never proves completion."""

import re

from .story import DEFEAT_MARKS, FIGHT


def outcome(lines, state):
    for text, score in lines:
        if score < .82:
            continue
        text = re.sub(r"[\s！!。·]", "", text).upper()
        if state == FIGHT and text in {"战斗失败", "挑战失败", "作战失败", "任务失败", "失败",
                                      "战败", "异常排除失败", "DEFEAT", "FAILED",
                                      "系统陷落", "ELIMINATIONFAILURE"}:
            return "战斗失败"
        if text in {"主线全部通关", "主线已全部通关", "主线关卡已全部通关", "全部主线关卡已通关",
                    "已通关全部主线关卡", "已完成全部主线关卡", "主线全部完成", "主线已全部完成"}:
            return "主线全部通关"
    return None


class EndCheck:
    def __init__(self):
        self.ocr = None
        self.reset(0)

    def reset(self, now):
        self.next_scan = now + 5
        self.previous = None

    def check(self, frame, state, now, *, locate=None):
        if now < self.next_scan:
            return None
        if state == FIGHT and locate and all(locate(a) for a in DEFEAT_MARKS):
            message = "战斗失败"
        else:
            message = self._read(frame, state)
        confirmed = message if message == self.previous else None
        self.previous = message
        self.next_scan = now + (1 if message else 5)
        return confirmed

    def _read(self, frame, state):
        if self.ocr is None:
            from rapidocr import RapidOCR
            self.ocr = RapidOCR(params={"Global.use_cls": False,
                                        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                                        "EngineConfig.onnxruntime.inter_op_num_threads": 1})
        # Exclude chat, the top bar and bottom navigation.
        result = self.ocr(frame[95:565], use_cls=False)
        return outcome(zip(result.txts, result.scores), state) if result.txts else None
