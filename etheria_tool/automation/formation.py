"""Read the campaign card strip and verify every substitution before deployment."""

from dataclasses import dataclass
import re
from time import sleep, monotonic

import cv2
import numpy as np

from .story import EXCHANGE, FIGHT, STEPS, HERO_STATS, HERO_SHELL
from .story_screen import Screen

DEPLOY = next(step for step in STEPS if step.name == FIGHT)


@dataclass(frozen=True)
class Card:
    name: str
    point: tuple[int, int]
    selected: bool


def read_strip(frame, screen, reader):
    formation, _, swords = DEPLOY.guards
    anchor = screen.locate(formation)
    if not anchor or not screen.locate(swords) or screen.locate(EXCHANGE):
        return None
    x, y = screen.original(anchor)
    match = re.search(
        r"([0-4])/4$", reader.read(frame[y - 12 : y + 13, x - 38 : x + 68], 0.85)
    )
    if not match:
        return None
    # Selected cards are slightly larger. Use the horizontal rarity stripe
    # under each name, not a fixed pitch or an assumed scroll position.
    dy = round((y - 496) * 1.4)
    if abs(dy) > 15:
        return None
    stripe = frame[680 + dy : 692 + dy]
    bright = (stripe.max(2) > 155) & ((stripe.max(2) - stripe.min(2)) > 52)
    mask = np.max(bright, axis=0).astype("uint8").reshape(1, -1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, 7), "uint8"))[0]
    runs = np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)
    crosses = reader.crosses(frame)
    cards = {}
    for left, right in runs.tolist():
        if not (
            90 <= right - left <= 122 and 55 <= left and right < frame.shape[1] - 245
        ):
            continue
        name = reader.name(frame, left - 7, dy)
        if not name:
            continue
        if name in cards:
            return None
        selected = any(abs(cx - (left + 95)) < 10 for cx, cy in crosses)
        cards[name] = Card(name, ((left + right) // 2, 594 + dy), selected)
    return int(match[1]), cards


def card_overlay(screen):
    """A hero detail panel can cover several cards after a successful tap."""
    stats = screen.locate(HERO_STATS)
    shell = screen.locate(HERO_SHELL) if stats else None
    if (stats and shell and abs(stats[0]-shell[0]) < 6
            and abs(shell[1]-stats[1]-93) < 6
            and screen.locate(DEPLOY.target) and screen.locate(DEPLOY.guards[2])
            and not screen.locate(EXCHANGE)):
        return screen.original((1100 if stats[0] < 640 else 155, 205))


class Formation:
    def __init__(self, device, matcher, reader, run, background):
        self.device, self.matcher, self.reader = device, matcher, reader
        self.run, self.background = run, background

    def snapshot(self, expected):
        previous = None
        dismissals = 0
        moved = False
        overlay = None
        until = monotonic() + 12
        while monotonic() < until:
            self.run.check()
            frame = self.device.read()
            self.run.frame = frame
            screen = Screen(self.matcher, frame)
            current = read_strip(frame, screen, self.reader)
            blank = card_overlay(screen)
            if blank:
                if self.background and not moved:
                    self.device.leave_card(frame, blank)
                    moved = True
                    sleep(.35)
                elif blank == overlay and dismissals < 3:
                    self.run.check()
                    self.run.report(f"角色详情遮挡编队，尝试收起浮窗 · 第 {dismissals + 1} 次")
                    # A blank area does not scroll. Let the client see the press
                    # across render frames, unlike a quick tap on a hero card.
                    point = (blank[0], blank[1] + (0, 70, 120)[dismissals])
                    if self.background:
                        self.device.confirmed_click(frame, point)
                        self.device.leave_card(frame, point)
                    else:
                        self.device.click(frame, point)
                    dismissals += 1
                    overlay = None
                    sleep(.65)
                    continue
                overlay = blank
                previous = None
                sleep(.15)
                continue
            overlay = None
            if (
                current
                and current[0] == expected
                and current[1]
                and current == previous
            ):
                return frame, current[1]
            previous = current
            sleep(0.12)
        if overlay:
            raise InterruptedError("角色详情仍遮挡编队，未重复点击角色，未出战")
        raise InterruptedError(
            f"无法确认稳定的编队画面和 {expected}/4 人数，已停止换阵"
        )

    def scan(self, needed, count, *, selected=False, adding=False):
        """Sweep both directions. Never tap a card merely to locate it."""
        found = {}
        signs = (-1, 1) if adding else (1, -1)
        for sign in signs:
            last = None
            visited = set()
            for i in range(48):
                frame, cards = self.snapshot(count)
                if cards != last and (len(needed) > 1 or selected):
                    visible = "、".join(n + ("✓" if c.selected else "") for n, c in cards.items())
                    self.run.report(f"核对角色栏 · {count}/4 · {visible}")
                for name, card in cards.items():
                    if selected and card.selected:
                        if needed and name not in needed:
                            raise InterruptedError(
                                f"发现推荐之外的上阵角色 {name}，取消出战"
                            )
                        found[name] = card
                    elif not selected and name in needed:
                        found[name] = card
                if selected and len(found) > count:
                    raise InterruptedError("跨页上阵人数不一致，取消出战")
                if selected and len(found) == count:
                    return tuple(found)
                if not selected and found:
                    return frame, cards
                signature = tuple((n, c.point[0] // 6) for n, c in cards.items())
                if signature in visited:
                    break
                visited.add(signature)
                last = cards
                left = frame.shape[1] // 2 - 345
                start, end = (left, left + 440) if sign == 1 else (left + 440, left)
                self.run.check()
                if self.background:
                    self.device.scroll_cards(frame, sign)
                else:
                    self.device.drag_row(frame, (start, 600), (end, 600))
                sleep(0.65)
        missing = "、".join(sorted(needed - set(found))) or "完整上阵名单"
        raise InterruptedError(f"角色栏未找到 {missing}，未出战")

    def apply(self, target, team):
        if len(set(team)) != 4 or len(set(target)) != 4:
            raise InterruptedError("当前四人未识别完整，未改动编队")
        members = set(team)
        if members == set(target):
            raise InterruptedError("推荐与当前阵容相同，已停止")
        self.run.report("先下阵当前四人，确认空队后按角色栏顺序上阵")
        for index in range(8):
            self.run.check()
            adding = index >= 4
            if index == 4:
                if members:
                    raise InterruptedError("未清空编队，取消换阵")
                self.run.report("已确认 0/4，开始寻找 " + "、".join(target))
            needed = set(target) - members if adding else members
            frame, cards = self.scan(needed, len(members), adding=adding)
            name = next(n for n in cards if n in needed)
            card = cards[name]
            if card.selected != (name in members):
                raise InterruptedError(f"{name} 的上阵标志与记录不符，未继续换人")
            # Re-read the specific card immediately before the only toggle.
            frame = self.device.read()
            current = read_strip(frame, Screen(self.matcher, frame), self.reader)
            if (
                not current
                or current[0] != len(members)
                or current[1].get(name) != card
            ):
                raise InterruptedError("角色栏发生变化，已取消点击")
            self.run.check()
            if self.background:
                self.device.confirmed_click(frame, card.point, map_card=True)
                self.device.leave_card(frame, (frame.shape[1] // 2, 145))
            else:
                self.device.click(frame, card.point)
            sleep(0.55)
            members.symmetric_difference_update({name})
            _, after = self.snapshot(len(members))
            if name not in after or after[name].selected != (name in members):
                raise InterruptedError(f"未核实 {name} 的上阵标志，已停止")
            self.run.report(
                ("上阵 " if name in members else "下阵 ")
                + name
                + f" · {len(members)}/4"
            )
        if members != set(target):
            raise InterruptedError("目标阵容不符")
        return self.scan(set(target), 4, selected=True)
