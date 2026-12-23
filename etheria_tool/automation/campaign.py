"""Campaign identity, evidence capture and bounded retries."""

from collections import defaultdict
import re

import cv2
import numpy as np

from .story import BOSS, BUNDLE, FRESH, DETAIL, STEPS

DETAIL_STEP = next(s for s in STEPS if s.name == DETAIL)


class Reader:
    def __init__(self):
        self.engine = None
        self.cross = cv2.imdecode(
            np.frombuffer((BUNDLE / "image" / "team_cross.png").read_bytes(), np.uint8),
            cv2.IMREAD_COLOR,
        )

    def read(self, crop, threshold=0.91):
        if not crop.size:
            return ""
        if self.engine is None:
            from rapidocr import RapidOCR

            self.engine = RapidOCR(
                params={
                    "Global.use_cls": False,
                    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                }
            )
        result = self.engine(
            cv2.resize(crop, None, fx=3, fy=3), use_det=False, use_cls=False
        )
        if not result.txts or result.scores[0] < threshold:
            return ""
        return re.sub(r"\s+", "", result.txts[0])

    def stage(self, frame, screen):
        # Stage title and selected substage must agree on the middle number.
        dx = (frame.shape[1] - 1332) // 2
        title = self.read(frame[221:263, 244 + dx : 375 + dx])
        match = re.fullmatch(r"#?(\d+)-(\d+)", title)
        badge = screen.locate(FRESH)
        if not match or not badge:
            return None
        chapter, node = map(int, match.groups())
        if not chapter or not node:
            return None
        if badge == screen.locate(BOSS):
            return f"{chapter}-{node}-01"
        x, y = screen.original(badge)
        sub = self.read(frame[y + 2 : y + 32, x - 91 : x - 21])
        selected = re.fullmatch(r"#?(\d+)-(\d+)", sub)
        if not selected or int(selected[1]) != node or not int(selected[2]):
            return None
        return f"{chapter}-{node}-{int(selected[2]):02}"

    def crosses(self, frame):
        stripe = frame[597:660, : int(frame.shape[1] * 0.82)]
        scores = cv2.matchTemplate(stripe, self.cross, cv2.TM_CCOEFF_NORMED)
        points = []
        for _ in range(8):
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score < 0.69:
                break
            pts = stripe[y : y + 23, x : x + 22].astype(np.int16)
            if (
                np.count_nonzero(
                    (pts[:, :, 2] > 170) & (pts[:, :, 2] - pts[:, :, 1] > 45)
                )
                > 35
            ):
                points.append((x + 11, y + 608))
            scores[:, max(0, x - 45) : x + 45] = 0
        return sorted(points)

    def name(self, frame, left, dy=0):
        if left < 0 or left + 85 > frame.shape[1]:
            return ""
        raw = self.read(frame[659 + dy : 684 + dy, left + 3 : left + 84])
        if re.fullmatch(r"索尔[＝=·]?巴德凯", raw):
            return "索尔"
        return raw if re.fullmatch(r"[一-鿿·]{1,6}", raw) else ""

    def team(self, frame):
        points = self.crosses(frame)
        if len(points) != 4:
            return ()
        names = tuple(self.name(frame, x - 103, y - 632) for x, y in points)
        return names if all(names) and len(set(names)) == 4 else ()


class Campaign:
    def __init__(self, db, folder, reader, adapt=False, same_retries=0):
        if (adapt and same_retries) or not 0 <= same_retries <= 99:
            raise ValueError("重试模式互斥，原阵容重试次数应为 1 至 99 次")
        self.same_retries = same_retries
        self.db, self.folder, self.reader, self.adapt = db, folder, reader, adapt
        self.normal_db = db
        self.hard = False
        self.stage = None
        self.active = None
        self.target = None
        self.tried = defaultdict(list)
        self.chapter_used = set()

    @property
    def retry_enabled(self):
        return self.adapt or self.same_retries > 0

    @property
    def mode(self):
        return "困难" if self.hard else "普通"

    def difficulty(self, hard):
        if self.hard == hard:
            return
        if self.target or self.active:
            raise InterruptedError("战斗或换阵期间难度发生变化，停止操作")
        self.db = self.normal_db.hard_database() if hard else self.normal_db
        self.hard = hard
        self.stage = None
        self.tried.clear()
        self.chapter_used.clear()

    def confirm_retry(self, frame, screen):
        if not self.retry_enabled:
            return
        row = screen.retry_row()
        if not row:
            return
        self.difficulty(screen.hard_mode(DETAIL_STEP))
        screen.cache[FRESH] = row
        stage = self.reader.stage(frame, screen)
        if stage and self.target and self.target[0] == stage:
            return
        if stage and not self.target:
            last = self.db.query("SELECT result FROM attempts WHERE stage=? "
                                 "ORDER BY observed DESC,rowid DESC LIMIT 1", (stage,))
            if last and last[0]["result"] == "loss":
                return
        screen.cache[FRESH] = None

    def detail(self, stage):
        if self.target and self.target[0] != stage:
            raise InterruptedError(
                f"重试关卡不符，预期 {self.target[0]}，识别为 {stage or '未知'}，已停止"
            )
        self.stage = stage

    def resume(self, team):
        """A fresh run may start at the detail page of the last failed battle."""
        if (
            not self.adapt
            or not self.stage
            or not team
            or self.target
            or self.tried[self.stage]
        ):
            return None
        import json

        rows = self.db.query(
            "SELECT team,result FROM attempts WHERE stage=? ORDER BY observed DESC,rowid DESC LIMIT 1",
            (self.stage,),
        )
        if (
            rows
            and rows[0]["result"] == "loss"
            and rows[0]["team"]
            and set(json.loads(rows[0]["team"])) == set(team)
        ):
            self.tried[self.stage].append(team)
            return self.recommend()

    def begin(self, index, team):
        if self.retry_enabled and not self.stage:
            raise InterruptedError("未核对场次，取消出战")
        if self.target and (
            self.stage != self.target[0] or set(team) != set(self.target[1])
        ):
            raise InterruptedError("原阵容不符，取消出战" if self.same_retries else "换阵未核实，取消出战")
        self.target = None
        self.active = (index, self.stage, team)

    def finish(self, won, evidence, continue_stage=False):
        if not self.active:
            return
        index, stage, team = self.active
        self.db.record(self.folder.name, index, stage, team, won, evidence)
        self.active = None
        if won:
            if self.same_retries:
                self.tried.pop(stage, None)
            self.stage = None
            if stage and continue_stage:
                base, number = stage.rsplit("-", 1)
                self.stage = f"{base}-{int(number) + 1:02}"
        elif stage:
            if team:
                self.tried[stage].append(team)
            else:
                self.stage = None

    def recommend(self):
        if not self.retry_enabled or not self.stage or not self.tried[self.stage]:
            return None
        if self.same_retries:
            failures = self.tried[self.stage]
            if len(failures) > self.same_retries:
                return None
            self.target = (self.stage, failures[0])
            return f"{self.stage} · 原阵容重试 {len(failures)}/{self.same_retries}"
        choice = next(self.db.choices(self.stage, self.tried[self.stage]), None)
        if not choice and self.stage not in self.chapter_used:
            choice = self.db.chapter_choice(self.stage, self.tried[self.stage])
            if choice:
                self.chapter_used.add(self.stage)
        if choice:
            names, source = choice
            self.target = (self.stage, names)
            return f"{self.stage} · {source} · {'、'.join(names)}"
        return None
