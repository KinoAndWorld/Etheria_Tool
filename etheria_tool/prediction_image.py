"""Export a checked game bracket with the most relevant baseline matchups."""

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont

from .prediction import LABELS, champion_note, current_picks, pick_score, row_rate, matchup_status


VOTES = 3
MIN_MEETING_RATE = .05
CONDITIONAL_MARKS = {"左半决赛": (355, 363), "右半决赛": (934, 363), "决赛": (644, 466)}
MINT = "#9ce8bf"
GOLD = "#ffda8b"
INK = "#edf3fb"
MUTED = "#a9b9ce"
BACKGROUND = "#101923"
LINE = "#34465a"


def visible_matchups(rows):
    return [row for row in rows if row["actual"] or row["current"] or row["meeting"] >= MIN_MEETING_RATE]


def match_key(row):
    return row["label"], row["first"], row["second"]


def bracket_slot(row):
    if row["label"] == "八强":
        return match_key(row)
    return row["label"],


def ticket_picks(summary):
    if summary.get("champion"):
        return []
    rows = summary["rows"]
    occupied = {bracket_slot(row) for row in rows if row["actual"] or row["current"]}
    picks = current_picks(rows, VOTES)
    possible = [row for row in rows if not row["actual"] and not row["current"] and row["pick"]
                and row["meeting"] > 0 and bracket_slot(row) not in occupied]
    possible.sort(key=lambda row: (row["meeting"] * pick_score(row), row["primary_rate"]), reverse=True)
    for row in possible:
        if len(picks) == VOTES:
            break
        key = bracket_slot(row)
        if key not in occupied:
            picks.append(row)
            occupied.add(key)
    return picks


@dataclass(frozen=True)
class Championship:
    team: str
    rate: float | None
    settled: bool = False


def championship(summary):
    if team := summary.get("champion"):
        return Championship(team, None, settled=True)
    team, rate = summary["ranked"][0]
    return Championship(team, rate)


def card_boxes(vision, view, names, advances):
    from .vision import PAIR_Y, Vision

    closed = view.kind == "closed"
    boxes = {}
    for name, (x, y) in zip(names, Vision.slots(view)):
        badge, center = vision.card_badge(view, x, y)
        if badge == name:
            x, y = center[0] + 17, center[1]
        boxes["八强", name] = (x - 54, y - 29, x + (116 if closed else 124), y + 29)
    for index, (x, y) in enumerate((x, y) for x in (323, 899) for y in ((345, 434) if closed else PAIR_Y)):
        if team := advances[index]:
            boxes["左半决赛" if index < 2 else "右半决赛", team] = (x - 53, y - 27, x + 119, y + 27)
    for index, x in enumerate((526, 762)):
        if team := advances[4 + index]:
            boxes["决赛", team] = (x - 68, 326 if closed else 303, x + 68, 450 if closed else 423)
    return {slot: (*view.point(rect[:2]), *view.point(rect[2:])) for slot, rect in boxes.items()}


@lru_cache(maxsize=32)
def drawing_font(size, bold):
    folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    return ImageFont.truetype(str(folder / ("msyhbd.ttc" if bold else "msyh.ttc")), size)


class Poster:
    margin = 24
    board_y = 126
    width = 1328
    scale = 2
    row_height = 69

    def __init__(self, board, rows):
        self.footer_top = self.board_y + board.height
        self.sections = [(label, [row for row in rows if row["label"] == label]) for label in LABELS]
        self.sections = [(label, matches) for label, matches in self.sections if matches]
        self.height = self.footer_top + 91 + sum(
            36 + self.row_height * ((len(matches) + 1) // 2) for _, matches in self.sections) + 18
        self.image = Image.new("RGB", (self.width * self.scale, self.height * self.scale), BACKGROUND)
        self.image.paste(board.resize((board.width * self.scale, board.height * self.scale), Image.Resampling.LANCZOS),
                         (self.margin * self.scale, self.board_y * self.scale))
        self.draw = ImageDraw.Draw(self.image)

    def text(self, x, y, text, *, size=18, color=INK, bold=False, anchor="lt"):
        self.draw.text((x * self.scale, y * self.scale), text,
                       font=drawing_font(size * self.scale, bold), fill=color, anchor=anchor)

    def box(self, xy, *, radius=9, fill=None, outline=None, width=1):
        self.draw.rounded_rectangle(tuple(point * self.scale for point in xy), radius=radius * self.scale,
                                    fill=fill, outline=outline, width=width * self.scale)

    def heading(self, summary, winner):
        self.text(28, 25, summary["date"], size=19, color=MUTED)
        self.text(28, 56, "冠军预言家", size=42, bold=True)
        audit = summary.get("audit", {}).get("state")
        extra = "技改待核验 · 当前为试算" if audit == "review" else "对阵预测"
        self.text(312, 76, extra, size=19, color=GOLD if audit == "review" else MUTED)
        self.box((647, 18, 1304, 108), fill="#242b31", outline="#6e5c3c")
        self.text(667, 35, "实战冠军" if winner.settled else "冠军推荐", size=17, color=GOLD, bold=True)
        self.text(667, 62, winner.team, size=34, bold=True)
        if winner.rate is None:
            self.text(1280, 62, "已结算", size=20, color=MUTED, anchor="rt")
            return
        self.text(1280, 34, f"{winner.rate:.1%}", size=30, color=GOLD, bold=True, anchor="rt")
        note = champion_note(summary) if summary.get("model_champions") else "置信度 · 模拟夺冠率"
        self.text(1280, 73, note, size=15, color=MUTED, anchor="rt")

    def mark(self, rect, badges):
        x1, y1, x2, y2 = rect
        x1, x2 = x1 + self.margin, x2 + self.margin
        y1, y2 = y1 + self.board_y, y2 + self.board_y
        border = (x1 - 3, y1 - 3, x2 + 3, y2 + 3)
        self.box(border, radius=6, outline="#111921", width=6)
        self.box(border, radius=6, outline=badges[0][1], width=3)
        for i, (text, color) in enumerate(badges):
            # Keep the game labels readable by placing badges on the border, away from the card name.
            x, y = x1 + 5 + i * 38, y1 - 16
            self.box((x, y, x + 31, y + 27), radius=6, fill=color, outline="#172533", width=1)
            self.text(x + 15.5, y + 13.5, text, size=17, color="#11251e", bold=True, anchor="mm")

    def mark_conditional(self, center, number):
        x, y = center[0] + self.margin, center[1] + self.board_y
        self.box((x - 42, y - 13, x + 42, y + 13), radius=6, fill="#302b22", outline=GOLD, width=1)
        self.text(x, y, f"{number} 等碰面", size=14, color=GOLD, bold=True, anchor="mm")

    def footer(self, summary, picks):
        top = self.footer_top
        self.text(26, top + 19, "对局预测", size=27, bold=True)
        mode = "多模型试算 · 每组最多" if summary.get("model_champions") else "基准模拟 · 每组"
        self.text(1300, top + 27, f"{mode} {summary['base_runs']} 局", color=MUTED,
                  size=17, anchor="rt")
        if any(not row["current"] and not row["actual"] for row in summary["rows"]):
            note = f"待定对阵仅列相遇率 ≥ {MIN_MEETING_RATE:.0%} 的组合，胜率以实际相遇为前提。"
            self.text(26, top + 57, note, color=MUTED, size=16)
        if picks:
            self.text(1300, top + 57, "投票序号与上方签表对应", color=MUTED, size=16, anchor="rt")
        vote_numbers = {match_key(row): i for i, row in enumerate(picks, 1)}
        y = top + 91
        for label, matches in self.sections:
            self.text(26, y, label, size=21, bold=True)
            y += 28
            for i, row in enumerate(matches):
                x = 24 + i % 2 * 646
                line = y + i // 2 * self.row_height
                self.match_card(x, line, row, vote_numbers.get(match_key(row)), summary["base_runs"])
            y += self.row_height * ((len(matches) + 1) // 2) + 8

    def match_card(self, x, y, row, vote, runs):
        edge = x + 634
        color = GOLD if vote and not row["current"] else MINT
        self.box((x, y, edge, y + self.row_height - 7), fill="#192634", outline=LINE)
        name_x = x + 14
        if vote:
            self.box((name_x, y + 10, name_x + 40, y + 30), radius=4, fill=color)
            self.text(name_x + 20, y + 20, f"投 {vote}", color="#11251e", size=12, bold=True, anchor="mm")
            name_x += 50
        self.text(name_x, y + 11, f"{row['first']} vs {row['second']}", size=18, bold=True)
        actual = row["actual"]
        status = f"实战 {actual} 胜出" if actual else matchup_status(row)
        self.text(edge - 14, y + 12, status, color=MINT if actual else MUTED, size=15, anchor="rt")
        pick = row["pick"]
        choice = f"{'模拟倾向' if actual else '推荐'}  {pick}" if pick else "模拟平手"
        self.text(x + 14, y + 36, choice, color=color if pick else MUTED, size=17)
        probability = row["primary_rate"]
        rate = row_rate(row, runs)
        caption = f"胜率 {rate}" if pick else f"双方各 {rate}"
        if row.get("model_rates"):
            caption = ("有分歧 · " if pick and row["disagreement"] else "") + (rate if probability == 1 else caption)
        elif probability == 1:
            caption = f"{rate} 全胜"
        self.text(edge - 14, y + 36, caption, color=INK, size=17, bold=True, anchor="rt")


def export_image(source, destination, summary, session):
    from .vision import Vision, normalize

    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("请选择不同的导出路径，保留原始截图。")
    if session.date != summary["date"]:
        raise ValueError("阵容日期与预测日期不一致。")
    try:
        with Image.open(source) as image:
            board = normalize(image)
    except OSError as error:
        raise ValueError("打不开这张截图，请选择有效的图片。") from error
    vision = Vision()
    view = vision.view(board, "bracket")
    if view is None:
        raise ValueError("请选择游戏中的「今日对阵图」或「冠军之路」截图。")
    names, stage, advances, review = vision.read_bracket(view)
    if review or tuple(names) != session.names:
        raise ValueError("截图的八队签表无法确认与本次预测一致。")
    if any(str(old or "") != str(new or "") for old, new in zip(session.advances, advances)):
        raise ValueError("截图的晋级结果与这份预测不同。请选同一赛段的截图，或重新预测。")
    if view.kind == "closed" and not stage.endswith(summary["date"][5:].replace("-", "/")):
        day = "/".join(str(int(part)) for part in summary["date"][5:].split("-"))
        if not stage.endswith(f" {day}"):
            raise ValueError("截图日期与预测日期不同。")

    summary = {**summary, "rows": visible_matchups(summary["rows"])}
    winner = championship(summary)
    picks = ticket_picks(summary)
    locations = card_boxes(vision, view, names, advances)
    marks = {}
    for (label, team), box in reversed(tuple(locations.items())):
        if team == winner.team:
            marks[box] = [("冠", GOLD)]
            break
    for i, row in enumerate(picks, 1):
        if row["current"]:
            box = locations.get((row["label"], row["pick"]))
            if box:
                marks.setdefault(box, []).append((str(i), MINT))
    poster = Poster(board, summary["rows"])
    poster.heading(summary, winner)
    for box, badges in marks.items():
        poster.mark(box, badges)
    for i, row in enumerate(picks, 1):
        if not row["current"] and (point := CONDITIONAL_MARKS.get(row["label"])):
            poster.mark_conditional(view.point(point), i)
    poster.footer(summary, picks)
    temp = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        poster.image.save(temp, format="PNG")
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)
    return destination
