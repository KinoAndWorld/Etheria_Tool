"""Recognize the tournament's visible panels at a normalized client size."""

from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageOps

from battle_data import HEROES
from battle_sim import SHELLS, TEAM_ORDER
from .model import FIELDS, STAT_KEYS, Team


SIZE = (1280, 720)
ASSETS = Path(__file__).with_name("templates.npz")
PANEL_ANCHOR = (572, 107)
PANEL_BODY = (155, 151, 1135, 627)
BRACKET_ANCHOR = (556, 115)
CLOSED_ANCHOR = (572, 120)
CLOSE = (1100, 124)
SWITCH = (1016, 196)
SLOT_X = (130, 1090)
SLOT_Y = (226, 290, 435, 498)
PAIR_Y = (320, 407)
SLOT_CLICKS = tuple((x, y) for x in SLOT_X for y in SLOT_Y)
CLOSED_CLICKS = tuple((x, y) for x in (135, 1080) for y in (249, 315, 461, 528))
STATS_Y = (304, 332, 360, 388, 415, 443, 471, 498)
HERO_X = (370, 572, 773, 975)
MATRIX_X = (347, 549, 751, 952)
MATRIX_Y = 526
MATRIX_SLOT_OFFSETS = (1, 69)


def clean(text):
    return re.sub(r"[\s·:：]", "", unicodedata.normalize("NFKC", text))


def team_name(text):
    key = clean(text).upper()
    if key.replace(".", "") in ("RCS", "RC5"):
        return "R.C.S"
    return next((name for name in TEAM_ORDER if clean(name).upper() == key), "")


def normalize(image):
    return image.convert("RGB").resize(SIZE, Image.Resampling.LANCZOS)


@dataclass(frozen=True)
class View:
    image: Image.Image
    scale_x: float
    scale_y: float
    dx: float
    dy: float
    kind: str = ""

    def point(self, point):
        x, y = point
        return (round(x * self.scale_x + self.dx), round(y * self.scale_y + self.dy))

    def crop(self, box):
        return self.image.crop((*self.point(box[:2]), *self.point(box[2:]))).resize(
            (box[2] - box[0], box[3] - box[1]), Image.Resampling.BICUBIC)


def gray(image):
    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)


def matrix_tile(view, x):
    """Locate the dark square behind the colored glyph, independently of its shape."""
    left, top = x - 19, MATRIX_Y - 17
    crop = view.crop((left, top, x + 20, MATRIX_Y + 18))
    pixels = np.asarray(crop, dtype=np.int16)
    red, green, blue = np.moveaxis(pixels, -1, 0)
    dark_blue = (blue >= red + 9) & (red + green + blue < 330)
    colored_glyph = np.ptp(pixels, axis=2) > 55
    tile_pixels = (dark_blue | colored_glyph).astype(np.uint8)
    joined = cv2.morphologyEx(tile_pixels, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8))
    _, _, regions, _ = cv2.connectedComponentsWithStats(joined)
    if len(regions) == 1:
        return None
    dx, dy, width, height, area = map(int, max(regions[1:], key=lambda region: region[-1]))
    if not (20 <= width <= 30 and 20 <= height <= 30 and area >= .32 * width * height):
        return None
    return left + dx + width // 2, top + dy + height // 2, left + dx + width


def locate(image, needle, anchor, bounds, threshold=.76, kind=""):
    scales = (1.0, .98, 1.02, .95, 1.05, .90, 1.10, .85, 1.15)
    candidates = [(s, s) for s in scales]
    candidates += [(s * f, s) for s in (1.0, .95, 1.05, .90, 1.10) for f in (.96, 1.04, .92, 1.08)]
    region = gray(image.crop(bounds))
    best = None
    for scale_x, scale_y in candidates:
        scaled = cv2.resize(needle, None, fx=scale_x, fy=scale_y, interpolation=cv2.INTER_LINEAR)
        if region.shape[0] < scaled.shape[0] or region.shape[1] < scaled.shape[1]:
            continue
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(region, scaled, cv2.TM_CCOEFF_NORMED))
        if best is None or score > best[0]:
            best = score, View(image, scale_x, scale_y, bounds[0] + x - anchor[0] * scale_x,
                               bounds[1] + y - anchor[1] * scale_y, kind)
        if score > .96:
            break
    return best[1] if best is not None and best[0] >= threshold else None


def align_panel_body(title):
    """Map roster fields to the modal body, which resizes independently of the title."""
    image = title.image
    pixels = gray(image)
    x0, y0, x1, y1 = PANEL_BODY
    expected_left, expected_top = title.point((x0, y0))
    expected_right, expected_bottom = title.point((x1, y1))
    start_y = title.point((0, 218))[1]
    end_y = title.point((0, 572))[1]

    def side_columns(x):
        start, end = max(0, x - 35), min(image.width, x + 36)
        return np.flatnonzero((pixels[start_y:end_y, start:end] > 172).mean(axis=0) > .91) + start

    left_rail, right_rail = side_columns(expected_left), side_columns(expected_right)
    if len(left_rail) < 20 or len(right_rail) < 20:
        return None
    left, right = int(left_rail[0]), int(right_rail[-1]) + 1
    start_y = max(0, expected_top - 38)
    end_y = min(image.height, expected_bottom + 46)
    left_rows = (pixels[start_y:end_y, left + 7:left + 27] > 172).mean(axis=1) > .80
    right_rows = (pixels[start_y:end_y, right - 27:right - 7] > 172).mean(axis=1) > .80
    rows = np.flatnonzero(left_rows & right_rows)
    if not rows.size:
        return None
    top, bottom = start_y + int(rows[0]), start_y + int(rows[-1]) + 1
    scale_x, scale_y = (right - left) / (x1 - x0), (bottom - top) / (y1 - y0)
    if (rows.size < .97 * (bottom - top)
            or not .90 <= scale_x / title.scale_x <= 1.10
            or not .90 <= scale_y / title.scale_y <= 1.10):
        return None
    return View(image, scale_x, scale_y, left - x0 * scale_x, top - y0 * scale_y)


class Vision:
    def __init__(self):
        from rapidocr import RapidOCR

        with np.load(ASSETS, allow_pickle=False) as assets:
            self.templates = dict(assets)
        self.ocr = RapidOCR(params={"Global.use_det": False, "Global.use_cls": False,
                                    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                                    "EngineConfig.onnxruntime.inter_op_num_threads": 1})

    def line(self, image, alternate=False):
        if alternate:
            image = ImageOps.autocontrast(ImageOps.grayscale(image)).convert("RGB")
        image = image.resize((image.width * 3, image.height * 3), Image.Resampling.LANCZOS)
        result = self.ocr(image, use_det=False, use_cls=False)
        return (clean(result.txts[0]), float(result.scores[0])) if result.txts else ("", 0)

    def view(self, image, screen):
        if screen == "panel":
            title = locate(image, self.templates["panel"], PANEL_ANCHOR, (470, 66, 820, 178))
            return align_panel_body(title) if title else None
        bounds = (465, 62, 812, 202)
        if view := locate(image, self.templates["bracket"], BRACKET_ANCHOR, bounds, kind="open"):
            return view
        return locate(image, self.templates["closed"], CLOSED_ANCHOR, bounds, kind="closed")

    @staticmethod
    def slots(view):
        return CLOSED_CLICKS if view.kind == "closed" else SLOT_CLICKS

    def header(self, view):
        side, score = self.line(view.crop((247, 173, 296, 199)))
        name, name_score = self.line(view.crop((299, 171, 496, 200)))
        side = "blue" if "蓝" in side else "red" if "红" in side else ""
        return ((team_name(name) or name) if name_score >= .82 else "", side if score >= .74 else "")

    def read_bracket(self, view):
        if view.kind == "closed":
            return self.read_closed_bracket(view)
        stage, _ = self.line(view.crop((484, 174, 795, 205)))
        names = [self.card_name(view, x, y, required=True) for x, y in SLOT_CLICKS]
        advances = [self.card_name(view, x, y) for x in (323, 899) for y in PAIR_Y]
        advances += [self.final_card(view, x) for x in (526, 762)]
        review = []
        for i, name in enumerate(names):
            if not name or names.count(name) > 1:
                review.append(f"对阵图第 {i + 1} 个队伍卡位待确认")
        pairs = [names[i:i + 2] for i in range(0, 8, 2)] + [advances[i:i + 2] for i in (0, 2)]
        for i, (pair, winner) in enumerate(zip(pairs, advances)):
            if winner and winner not in pair:
                review.append(f"第 {i + 1} 个晋级队与其对阵不一致")
        for start, (x, y) in enumerate(SLOT_CLICKS):
            if self.winner_badge(view.crop((x + 69, y - 33, x + 117, y - 13))):
                if advances[start // 2] and advances[start // 2] != names[start]:
                    review.append(f"第 {start // 2 + 1} 场八强赛胜标与晋级卡位不一致")
                elif names[start]:
                    advances[start // 2] = names[start]
        if "决赛" in stage and "半决赛" not in stage and not all(advances):
            review.append("界面显示决赛，仍有晋级队未读到")
        if "半决赛" in stage and not all(advances[:4]):
            review.append("界面显示半决赛，仍有四强队未读到")
        # The announced champion has a winner marker on the final card.
        final_marks = [self.winner_badge(view.crop((x + 25, 287, x + 77, 315))) for x in (526, 762)]
        champion = ""
        if sum(final_marks) == 1 and all(advances[4:]):
            champion = advances[4 + final_marks.index(True)]
        return names, stage, [*advances, champion], review

    def read_closed_bracket(self, view):
        date, _ = self.line(view.crop((599, 170, 686, 196)))
        names = [self.card_name(view, x, y, required=True) for x, y in CLOSED_CLICKS]
        advances = [self.card_name(view, x, y) for x in (324, 889) for y in (345, 434)]
        advances += [self.final_card(view, x, 427) for x in (524, 754)]
        champion, score = self.line(view.crop((650, 209, 739, 240)))
        advances.append(team_name(champion) if score >= .75 else "")
        review = [] if all(advances) else ["冠军之路的晋级结果有缺项"]
        if not all(names) or len(set(names)) != 8:
            review.append("冠军之路的八强队伍有缺项")
        return names, f"冠军之路 {date}", advances, review

    def card_name(self, view, x, y, required=False):
        left = x + (5 if x > 1000 else 1)
        text, score = self.line(view.crop((left, y - 17, x + 118, y + 16)))
        name = team_name(text) if score >= .75 else ""
        if name:
            return name
        if not required and "虚位" in text:
            return ""
        name, _ = self.card_badge(view, x, y)
        return name

    def card_badge(self, view, x, y):
        # The title and lower cards can shift independently when the game window is resized.
        bounds = (x - 47, y - 38, x + 14, y + 39)
        name, point = self.team_badge(view.crop(bounds))
        return name, (point[0] + bounds[0], point[1] + bounds[1]) if point else None

    def team_card_point(self, view, index, expected):
        x, y = self.slots(view)[index]
        name, center = self.card_badge(view, x, y)
        if name == expected:
            return view.point((center[0] + 22, center[1]))
        if not name and self.card_name(view, x, y, required=True) == expected:
            return view.point((x, y))
        return None

    def final_card(self, view, x, y=399):
        text, score = self.line(view.crop((x - 69, y - 13, x + 69, y + 13)))
        return team_name(text) if score >= .80 else ""

    def team_badge(self, crop):
        region = gray(crop)
        scores = {}
        for key, patch in self.templates.items():
            if not key.startswith("t_"):
                continue
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(region, patch, cv2.TM_CCOEFF_NORMED))
            name = key[2:].split("#", 1)[0]
            if score > scores.get(name, (0, None))[0]:
                scores[name] = score, (x + patch.shape[1] // 2, y + patch.shape[0] // 2)
        scored = [(score, name, center) for name, (score, center) in scores.items()]
        scored.sort(reverse=True)
        if scored and scored[0][0] >= .86 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= .06):
            return scored[0][1], scored[0][2]
        return "", None

    def winner_badge(self, crop):
        return self.line(crop)[0] == "胜"

    def read_team(self, frames, expected, side):
        views = [self.view(frame, "panel") for frame in frames]
        if not all(views) or any(self.header(view) != (expected, side) for view in views):
            return Team(expected, review=["详情页队名或蓝红方未确认"])
        reports = [self.read_rows(view, alternate) for alternate, view in enumerate(views)]
        combined, review = [], []
        for index, (left, right) in enumerate(zip(*reports), 1):
            row = {}
            for key in left:
                a, b = left[key], right[key]
                row[key] = a if a == b else a or b
                if not a or not b or a != b:
                    suggestion = " / ".join(dict.fromkeys(x for x in (a, b) if x))
                    review.append(f"角色 {index} · {FIELDS[key]}" + (f"（{suggestion}）" if suggestion else ""))
            combined.append(row)
        return Team(expected, combined, review=review)

    def read_rows(self, view, alternate=False):
        rows = []
        for col, x in enumerate(HERO_X):
            name = self.text_field(view, (x - 2, 258, x + 115, 282), HEROES, alternate)
            shell = self.text_field(view, (x - 2, 554, x + 122, 582), SHELLS, alternate)
            numbers = [self.number(view, (x - 4, y - 11, x + 59, y + 11), alternate)
                       for y in STATS_Y]
            matrix = self.matrices(view, col, alternate)
            rows.append(dict(zip(STAT_KEYS, numbers)) | dict(zip(
                ("name", "shell", "level", "matrix_a", "points_a", "matrix_b", "points_b"),
                (name, shell, "40", *matrix))))
        return rows

    def text_field(self, view, box, names, alternate):
        text, score = self.line(view.crop(box), alternate)
        aliases = {"白猿武者": "白獠武者"}
        text = aliases.get(text, text)
        return text if score >= .78 or text in names else ""

    def number(self, view, box, alternate):
        text, score = self.line(view.crop(box), alternate)
        text = text.lstrip("+").rstrip("%")
        return text if re.fullmatch(r"[0-9]{1,6}", text) and score >= .82 else ""

    def matrices(self, view, col, alternate):
        output = []
        for offset in MATRIX_SLOT_OFFSETS:
            tile = matrix_tile(view, MATRIX_X[col] + offset)
            if tile is None:
                output.extend(("", ""))
                continue
            x, y, right = tile
            region = gray(view.crop((x - 13, y - 13, x + 14, y + 14)))
            scores = {}
            for key, needle in self.templates.items():
                if key.startswith("m_"):
                    name = key[2:].rsplit("#", 1)[0]
                    score = cv2.matchTemplate(region, needle, cv2.TM_CCOEFF_NORMED).max()
                    scores[name] = max(score, scores.get(name, 0))
            (score, name), (runner_up, _) = sorted(((score, name) for name, score in scores.items()),
                                                  reverse=True)[:2]
            output.extend((name if score >= .74 and score - runner_up >= .045 else "",
                           self.number(view, (right + 1, y - 11, right + 30, y + 12), alternate)))
        return output
