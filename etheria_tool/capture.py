"""Read the eight normal roster pages through the foreground game window."""

from time import monotonic, sleep

import numpy as np
from PIL import Image, ImageGrab

from .game_window import CaptureError, Window as GameWindow
from .daily import copy_team_evidence, evidence_pairs, legacy_roster, reusable_capture
from .model import Session, Team
from .vision import CLOSE, Vision, normalize


class Window(GameWindow):
    def frame(self):
        bbox = self.bounds()
        frame = ImageGrab.grab(bbox=bbox, all_screens=True)
        self.check()
        return normalize(frame)

    def click(self, point):
        x, y, right, bottom = self.bounds()
        screen = (x + round(point[0] * (right - x) / 1280), y + round(point[1] * (bottom - y) / 720))
        window_at_point = self.gui.WindowFromPoint(screen)
        if not window_at_point or self.gui.GetAncestor(window_at_point, 2) != self.hwnd:
            raise CaptureError("游戏的目标位置被其他窗口遮挡，已停止点击。")
        try:
            self.api.SetCursorPos(screen)
        except self.api.error as error:
            raise CaptureError("游戏窗口拒绝普通鼠标输入。可从菜单选择「手动点队伍并读取」。") from error
        if max(abs(a - b) for a, b in zip(self.api.GetCursorPos(), screen)) > 2:
            raise CaptureError("无法把鼠标移到游戏卡片。可从菜单选择「手动点队伍并读取」。")
        self.check()
        self.api.mouse_event(0x0002, 0, 0)
        self.api.mouse_event(0x0004, 0, 0)


def stable(window, vision, screen, expected=None):
    deadline = monotonic() + 4
    bounds = (186, 171, 1094, 591) if screen == "panel" else (550, 109, 740, 156)
    prior = None
    while monotonic() < deadline:
        frame = window.frame()
        view = vision.view(frame, screen)
        if view is not None and (expected is None or vision.header(view) == expected):
            tile = np.asarray(view.crop(bounds).resize((160, 60)).convert("L"), dtype=np.int16)
            if prior and np.mean(np.abs(prior[1] - tile)) < 1.6:
                return [prior[0], frame], view
            prior = frame, tile
        else:
            prior = None
        sleep(.17)
    raise CaptureError("对局详情未打开或阵容页未稳定。" if expected else "未识别到「今日对阵图」。")


def save_panel(folder, index, frames):
    files = []
    for image_index, frame in enumerate(frames, 1):
        name = f"team-{index + 1:02d}-{image_index}.png"
        frame.save(folder / name)
        files.append(name)
    return files[0]


def collect(session, folder, stop, status, *, force=False, resume=False, manual=False):
    window = Window(stop)
    vision = Vision()
    status("正在切到游戏。读取时请保持游戏在前台，按 F8 可停止。")
    window.foreground()
    if resume and not manual:
        panel = vision.view(window.frame(), "panel")
        if panel is not None:
            name, side = vision.header(panel)
            if not name or name not in session.names or not side:
                raise CaptureError("当前详情页与保存的队伍不符，请返回「今日对阵图」。")
            window.click(panel.point(CLOSE))
    frames, bracket = stable(window, vision, "bracket")
    names, stage, advances, review = vision.read_bracket(bracket)
    previous = reusable_capture(session.date, names, folder) if not resume and not force else None
    if bracket.kind == "closed" and not stage.endswith(session.date[5:].replace("-", "/")):
        # OCR may omit an initial zero in the visible month/day.
        day = "/".join(str(int(part)) for part in session.date[5:].split("-"))
        if not stage.endswith(day):
            raise CaptureError(f"当前是「{stage}」。请打开今天的对阵图。")
    if resume:
        overlap = sum(bool(name) and name == saved for name, saved in zip(names, session.names))
        complete = all(names) and len(set(names)) == len(names)
        required = sum(bool(name) for name in session.names) if complete else 6
        if overlap < max(1, required) or any(name and saved and name != saved for name, saved in zip(names, session.names)):
            raise CaptureError("当前八强签表与保存的采集不同。请重新读取今日阵容。")
        names = [name or saved for name, saved in zip(names, session.names)]
        if all(names) and len(set(names)) == 8:
            review = [note for note in review if "队伍卡位待确认" not in note]
        advances = [new or saved for new, saved in zip(advances, session.advances)]
    frames[-1].save(folder / "bracket.png")
    session.bracket_image = "bracket.png"
    session.stage, session.advances, session.bracket_review = stage, advances, review
    session.observed_bracket = True
    if resume:
        for team, name in zip(session.teams, names):
            team.name = name
    else:
        session.teams = [Team(name) for name in names]
    session.save(folder)
    if not all(names) or len(set(names)) != 8:
        raise CaptureError("签表队名有缺项或重复。请在「阵容 → 修正签表」核对，再继续上次采集。")
    if not previous and not resume and not force:
        historical = legacy_roster(session.date)
        if historical.is_file():
            saved = Session.from_roster(historical)
            if saved.names == tuple(names):
                previous = historical.parent, saved
    if previous and not force:
        source_dir, saved = previous
        pairs = evidence_pairs(source_dir)
        for i, cached in enumerate(saved.teams):
            if not cached.review:
                try:
                    cached.loadouts()
                except ValueError:
                    continue
                copy_team_evidence(cached, i, source_dir, folder, pairs)
                session.teams[i] = cached
        session.save(folder)

    if manual:
        capture_manual(window, vision, session, folder, status)
        return

    for i, name in enumerate(names):
        if session.teams[i].rows[0] and not session.teams[i].review:
            status(f"{i + 1}/8 · {name} · 使用已核对的同日阵容")
            continue
        status(f"{i + 1}/8 · 正在读取 {name}")
        side = "blue" if i % 2 == 0 else "red"
        team = None
        for _ in range(2):
            _, bracket = stable(window, vision, "bracket")
            point = vision.team_card_point(bracket, i, name)
            if point is None:
                raise CaptureError(f"没能确认 {name} 的卡片位置。可从「更多」选择「手动点队伍并读取」。")
            window.click(point)
            try:
                frames, panel = stable(window, vision, "panel", (name, side))
            except CaptureError:
                # Retry only when the current screen can be safely identified.
                frame = window.frame()
                diagnostic = folder / f"team-{i + 1:02d}-error.png"
                frame.save(diagnostic)
                panel = vision.view(frame, "panel")
                if panel is not None:
                    window.click(panel.point(CLOSE))
                session.teams[i] = Team(name, image=diagnostic.name, review=["队伍详情未确认"])
                session.save(folder)
                continue
            image = save_panel(folder, i, frames)
            window.click(panel.point(CLOSE))
            team = vision.read_team(frames, name, side)
            team.image = image
            session.teams[i] = team
            session.save(folder)
            if not team.review:
                break
        if team is None:
            raise CaptureError(f"{name} 的详情连续两次未确认。")
    status("游戏页面读取结束，鼠标可以正常使用。")


def capture_manual(window, vision, session, folder, status):
    pending = {team.name: i for i, team in enumerate(session.teams) if team.review or not team.rows[0]}
    if pending:
        status("请在游戏内打开队伍详情。队伍读到后会自动保存，打开其余队伍或切换双方即可。")
    last_attempt = None
    while pending:
        frame = window.frame()
        panel = vision.view(frame, "panel")
        if panel is None:
            last_attempt = None
        else:
            name, side = vision.header(panel)
            index = pending.get(name)
            if index is not None and name != last_attempt and side == ("blue" if index % 2 == 0 else "red"):
                last_attempt = name
                try:
                    frames, _ = stable(window, vision, "panel", (name, side))
                except CaptureError:
                    window.check()
                    continue
                image = save_panel(folder, index, frames)
                result = vision.read_team(frames, name, side)
                result.image = image
                session.teams[index] = result
                session.save(folder)
                pending.pop(name)
                state = "待校对" if result.review else "已读取"
                status(f"{8 - len(pending)}/8 · {name} · {state}")
        sleep(.18)
    status("游戏页面读取结束。")


def reread(session, folder, stop, status):
    vision = Vision()
    for i, team in enumerate(session.teams):
        if stop.is_set():
            raise InterruptedError("已停止重读截图。")
        files = sorted(folder.glob(f"team-{i + 1:02d}-[12].png"))
        if len(files) != 2 or team.image != files[0].name:
            continue
        status(f"{i + 1}/8 · 重读 {team.name}")
        frames = []
        for file in files:
            with Image.open(file) as image:
                frames.append(normalize(image))
        result = vision.read_team(frames, team.name, "blue" if i % 2 == 0 else "red")
        if not result.review or team.review:
            result.image = files[0].name
            session.teams[i] = result
            session.save(folder)
