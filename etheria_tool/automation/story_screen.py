"""Image-space calibration and safeguards for campaign actions."""

import cv2
import numpy as np

from .story import (
    CHAPTER_BADGE, SIDE_CARD, FINAL_BOSS, MAP_BADGE, CHAPTER, SLIDE, BACK,
    AGAIN, ALTERNATIVES, BOSS, CHECK, DIAMOND_CHECKED, DIAMONDS, EXCHANGE, FIRST_REWARD, FOUR, FRESH, ITEM, RESULT_STATS,
    ITEM_TEXT, ITEM_COST_PARTS, ONE, REFILL, POTION, SINGLE, MINIMUM, MAP, WIN, BACKGROUND_RETRIES, DETAIL, F_KEYS,
)


class Screen:
    def __init__(self, matcher, frame):
        self.matcher = matcher
        # The source recording has 16px horizontal bars. The Maa client capture
        # has no bars. Match at a common content height, then map clicks back.
        h, w = frame.shape[:2]
        self.scale = 1.
        self.pad = 0
        self.frame = frame
        bars = w == 1280 and frame[:14].mean() < 4 and frame[-14:].mean() < 4
        if not bars:
            self.scale = 688 / h
            width = round(w * self.scale)
            self.pad = (1280 - width) // 2
            image = cv2.resize(frame, (width,688), interpolation=cv2.INTER_AREA)
            self.frame = np.zeros((720,1280,3), np.uint8)
            start = max(0, self.pad)
            src = max(0, -self.pad)
            length = min(width,1280)
            self.frame[16:704, start:start+length] = image[:,src:src+length]
        self.cache = {}

    def original(self, point):
        x,y = point
        if self.scale == 1:
            return x,y
        return round((x-self.pad)/self.scale), round((y-16)/self.scale)

    def locate(self, anchor):
        if anchor not in self.cache:
            self.cache[anchor] = self._find(anchor)
        return self.cache[anchor]

    def _find(self, anchor):
        point = self.matcher.locate(self.frame, anchor)
        if point and anchor == SIDE_CARD and self.locate(CHAPTER_BADGE):
            return None
        if point and anchor == FINAL_BOSS and self.locate(MAP_BADGE):
            return None
        if anchor == FRESH and point is None:
            # Single-stage boss panels have no stage list. The first-clear
            # reward must still be available, even when resuming on this page.
            boss = self.locate(BOSS)
            if boss and self.locate(FIRST_REWARD):
                return boss
        if anchor == ITEM_TEXT and point is None:
            # Client font spacing differs slightly from the video. Require all
            # three sections of the same price line, in order and on one baseline.
            parts = [self.locate(part) for part in ITEM_COST_PARTS]
            if all(parts) and all(abs(x-parts[0][0]-90*i) <= 3 and abs(y-parts[0][1]) <= 2
                                  for i,(x,y) in enumerate(parts)):
                point = parts[1]
        probe = point
        if point is None and anchor.file in ALTERNATIVES:
            alternative, (dx, dy) = ALTERNATIVES[anchor.file]
            icon = self.locate(alternative)
            if icon:
                point = icon[0] + dx, icon[1] + dy
                probe = icon
        if not point:
            return None
        if anchor == RESULT_STATS:
            # A normal win has the same stats button. Prefer its direct next-stage action.
            if self.locate(AGAIN) or self.locate(EXCHANGE):
                return None
            x, y = point
            if np.count_nonzero(self.frame[y-25:y+25,x-30:x+30].min(axis=2) > 170) < 48:
                return None
        x,y = probe
        if anchor == MAP_BADGE:
            # Ignore the white flash while a node unlocks. Don't require a
            # particular font, text or background to open a stationary card.
            if x < 112:
                if not self.edge_card(point):
                    return None
            elif self.frame[y+10:y+38,x-112:x-44].mean() > 215:
                return None
        patch = self.frame[y-7:y+7,x-13:x+13]
        # Normalized correlation alone can also match the dimmed background
        # behind a confirmation dialog. Require the foreground colours too.
        if anchor.file in {"node.png", "chapter.png", "fresh.png"}:
            b,g,r = cv2.split(patch)
            if np.count_nonzero((g > 155) & (r > 175) & (b < 142)) < 26:
                return None
        elif anchor.file in {"go.png", "fight.png", "again.png", "accept.png", "close.png",
                              "skip.png", "back.png", "refill.png", "chapter_continue.png", "chapter_done.png"}:
            if np.count_nonzero(patch.min(axis=2) > 165) < 4:
                return None
        if anchor == FRESH:
            # NEW must be on the currently selected white row.
            row = self.frame[y+8:y+32, x-112:x-26]
            if (row.min(axis=2) > 170).mean() < .48:
                return None
        if anchor.file == "full.png":
            # Isolate the numerator so "3/4" cannot pass on the shared "/4".
            four = self.locate(FOUR)
            if four is None or abs(x - four[0] - 7) > 2 or abs(y - four[1]) > 2:
                return None
        return point

    def has_diamonds(self):
        return bool(self.locate(DIAMOND_CHECKED) or self.locate(DIAMONDS))

    def edge_card(self, badge):
        # The name can scroll offscreen. Require a visible dark card below
        # the yellow badge and a clear lower edge, never just the badge.
        x,y = badge
        if x >= 112 or x-max(0,self.pad) < 42:
            return False
        card = self.frame[y+12:y+39,x-39:x-4]
        below = self.frame[y+58:y+68,x-39:x-4]
        return (card.max(axis=2) < 115).mean() > .58 and below.mean()-card.mean() > 35

    def map_label(self):
        badge = self.locate(MAP_BADGE)
        if not badge:
            return None
        x,y = badge
        if x < 112:
            return None
        # Exclude the animated badge and the movie icon. A white unlock flash
        # cannot identify a card, so wait for the lettering to appear.
        crop = self.frame[y+10:y+38,x-112:x-44]
        label = cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
        return label if label.std() > 12 and label.mean() < 205 else None

    def map_point(self, step):
        """Reacquire the actionable NEW card, never use a cached desktop position."""
        if step.name != MAP or self.locate(FRESH) or self.locate(EXCHANGE):
            return None
        badge = self.locate(step.target)
        if not badge or not all(self.locate(a) for a in step.guards):
            return None
        dx = -23 if badge[0] < 112 else step.offset[0]
        return self.original((badge[0] + dx, badge[1] + step.offset[1]))

    def hard_mode(self, step):
        # The mode-switch icon is shared. Check the difficulty banner or
        # the red lower gradient visible on both map and detail pages.
        if step.name in (CHAPTER, SLIDE):
            area = self.frame[126:180, 60:210]
            threshold = .3
        elif step.name in (MAP, DETAIL, BACK):
            area = self.frame[678:701]
            threshold = .55
        else:
            return False
        b, g, r = cv2.split(area.astype(np.int16))
        return ((r-g > 25) & (r-b > 20)).mean() > threshold

    def retry_point(self, step):
        if step.name == MAP:
            return self.map_point(step)
        if step.name not in BACKGROUND_RETRIES or self.locate(EXCHANGE):
            return None
        button = self.locate(step.target)
        if not button or not all(self.locate(a) for a in step.guards):
            return None
        return self.original((button[0] + step.offset[0], button[1] + step.offset[1]))

    def has_action_key(self, step):
        if step.name not in F_KEYS or not self.retry_point(step):
            return False
        key = self.locate(F_KEYS[step.name])
        if key is None:
            return False
        x,y = self.locate(step.target)
        dx,dy = (84,0) if step.name == DETAIL else (73,40)
        return abs(x-key[0]-dx) < 10 and abs(y-key[1]-dy) < 8

    def retry_row(self):
        """After defeat the white selection and arrow remain, but NEW disappears."""
        if self.locate(FRESH) or not self.locate(FIRST_REWARD):
            return None
        mask = (self.frame[150:490, 820:1100].min(axis=2) > 170).astype(np.uint8)
        boxes = [cv2.boundingRect(c) for c in
                 cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]]
        rows = [(x, y, w, h) for x, y, w, h in boxes
                if 120 <= w <= 148 and 39 <= h <= 51 and
                mask[y:y+h, x:x+w].mean() > .65 and
                any(7 <= aw <= 14 and 13 <= ah <= 22 and 17 <= x-ax <= 27
                    and abs(ay+ah/2-y-h/2) <= 3 for ax, ay, aw, ah in boxes)]
        if len(rows) == 1:
            x, y, w, _ = rows[0]
            return 820+x+w-15, 150+y+5

    def stage_label(self):
        # Compare only the selected row with its previous appearance. No
        # dependency on a specific chapter, number or typeface.
        badge = self.locate(FRESH)
        if not badge:
            return None
        x, y = badge
        if badge == self.locate(BOSS):
            return cv2.cvtColor(self.frame[225:265,232:385], cv2.COLOR_BGR2GRAY)
        return cv2.cvtColor(self.frame[y+2:y+30,x-84:x-23], cv2.COLOR_BGR2GRAY)

    def blocked(self, flow, allow_item):
        if not self.locate(EXCHANGE):
            return ""
        if self.has_diamonds():
            return "检测到海德拉晶钻兑换，禁止确认"
        if flow.state == POTION:
            # Acknowledgement can take several frames. Only the reward screen
            # may follow this state, so a delayed confirmation cannot fire twice.
            return ""
        if flow.state != REFILL:
            return "出现非助手发起的体力兑换，未操作"
        if not allow_item:
            return "未允许使用稳定剂或上次补充后尚未通关"
        if not all(self.locate(a) for a in (ITEM, CHECK, ONE, SINGLE, MINIMUM, ITEM_TEXT)):
            return "无法确认选中的是 1 个精神稳定剂，未兑换"
        return ""

    def intent(self, flow, now):
        result = flow.advance(now, self.locate)
        if not result:
            return None
        step, point = result
        action = step.name
        if step.name == MAP:
            badge = self.locate(MAP_BADGE)
            if badge[0] < 112:
                point = (badge[0]-23,point[1])
        if step.name == WIN:
            # Red cost on the result screen means insufficient stamina. Leave
            # the countdown and handle the explicit prompt from the new stage.
            x, y = point
            b, g, r = cv2.split(self.frame[y-46:y-22,x+4:x+34].astype(np.int16))
            low = np.count_nonzero((r > 110) & (r-b > 60) & (r-g > 65)) >= 12
            if low:
                point = (420, 507)
                action = "胜利后体力不足，返回关卡"
        return step, self.original(point), action
