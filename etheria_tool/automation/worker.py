"""Single-use automation worker. Run via python -m etheria_tool.automation.worker."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from time import monotonic, sleep

import cv2
import numpy as np

from .flow import Flow, Step
from .story import (BUNDLE, READY, STEPS, POTION, CHAPTER, LOBBY, MAP, REFILL, DETAIL, FIGHT,
                    BACKGROUND_RETRIES, WIN_RETURN, REWARD, SKIP, CHAPTER_DONE, BACK, SLIDE,
                    WIN, START, DEFEAT_MARKS)
from .ending import EndCheck
from .story_screen import Screen


@dataclass
class PendingClick:
    """Reacquire moving map cards by content and wait for a stable target."""

    step: Step
    origin: tuple[int, int]
    sent: float
    label: np.ndarray | None = None
    retries: int = 0
    matches: int = 0
    left: bool = False
    scrolled: bool = False
    recentered: bool = False

    def recover_edge(self, screen, device, frame):
        if self.step.name != MAP or self.recentered or self.origin[0] >= 100:
            return False
        badge = screen.locate(self.step.target)
        if not badge or not screen.edge_card(badge) or not screen.map_point(self.step):
            return False
        # Drag the empty map lane, never a node. Reacquire NEW after inertia settles.
        device.drag_row(frame,
                        screen.original((260, 425)), screen.original((650, 425)))
        self.recentered = self.scrolled = True
        self.matches = 0
        self.sent = monotonic()
        return True

    def retry(self, screen, now):
        if self.left or self.step.name not in (MAP, *BACKGROUND_RETRIES):
            return None
        point = screen.retry_point(self.step)
        if self.step.name == MAP and (self.label is not None or self.origin[0] < 100):
            label = screen.map_label() if point else None
            if label is None and not (point and screen.edge_card(screen.locate(self.step.target))):
                self.matches = 0
                return None
            # A scrolling card may land between pixels. Match its lettering
            # with a few pixels of tolerance rather than comparing coordinates.
            if self.label is None and label is not None:
                self.label = label
            if label is not None and cv2.matchTemplate(
                    label, self.label[3:-3,4:-4], cv2.TM_CCOEFF_NORMED).max() < .76:
                self.matches = 0
                return None
            if max(abs(a-b) for a,b in zip(point,self.origin)) > 5:
                self.scrolled = True
                self.origin = point
                self.matches = 0
        if not point or max(abs(a-b) for a, b in zip(point, self.origin)) > 5:
            if self.step.name == SKIP:
                self.matches = 0
                return None
            self.left = True
            return None
        if self.step.name == DETAIL:
            label = screen.stage_label()
            if (self.label is None or label is None or
                    label.shape != self.label.shape or
                    cv2.matchTemplate(label, self.label, cv2.TM_CCOEFF_NORMED)[0,0] < .97):
                self.left = True
                return None
        self.matches += 1
        delay = 1.6 if self.step.name == MAP else 3.
        if self.matches < 3 or now - self.sent < delay + self.retries * .6:
            return None
        limit = 4 if self.scrolled else 2
        if self.retries >= limit:
            raise InterruptedError(f"「{self.step.name}」已尝试 {limit+1} 次，画面未切换。请检查游戏是否响应。")
        offsets = {MAP: (25,12,-40,32), DETAIL: (13,24), FIGHT: (0,6)}
        x = point[0] - offsets.get(self.step.name, (0,0))[self.retries]
        if self.step.name == MAP and point[0] < 100:
            x = max(12, point[0] - (10, -7, 5, -3)[self.retries])
        self.retries += 1
        self.matches = 0
        self.sent = now
        if self.step.name == SLIDE:
            # Only if the side card is still visible and no NEW is centred.
            return screen.original((screen.locate(self.step.target)[0], screen.locate(self.step.target)[1]+63))
        return x, point[1]


def stable_map_card(previous, current):
    """NEW can stay still while the node underneath it is still unlocking."""
    if previous is None or current is None:
        return previous is current  # Edge cards are checked separately.
    return cv2.matchTemplate(current, previous[3:-3, 4:-4], cv2.TM_CCOEFF_NORMED).max() >= .85


def save(path, frame):
    ok, data = cv2.imencode(path.suffix, frame)
    if not ok:
        raise RuntimeError("无法保存画面")
    path.write_bytes(data.tobytes())


def video_frames(file, cancelled):
    capture = cv2.VideoCapture(str(file))
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not capture.isOpened() or not 0 < fps <= 500:
            raise ValueError("无法读取录像，请先结束录制并保存为 MP4")
        stride = max(1, round(fps / 3))
        index = 0
        while capture.grab():
            if index % stride == 0:
                cancelled()
                ok, frame = capture.retrieve()
                if not ok:
                    raise ValueError("录像解码失败")
                h, w = frame.shape[:2]
                yield index / fps, cv2.resize(frame, (round(w * 720 / h), 720), interpolation=cv2.INTER_AREA)
            index += 1
        if not index:
            raise ValueError("录像没有可读取的画面")
    finally:
        capture.release()


class Run:
    def __init__(self, folder, *, allow_item=False, campaign=None):
        self.folder = folder
        self.folder.mkdir(exist_ok=True, parents=True)
        self.frame = None
        self.next_ping = 0
        self.allow_item = allow_item
        self.campaign = campaign

    def report(self, message):
        with (self.folder / "run.log").open("a", encoding="utf8") as f:
            print(message, file=f)
        print("ETHERIA " + json.dumps(message, ensure_ascii=False), flush=True)

    def is_set(self):
        now = monotonic()
        if now >= self.next_ping:
            print("ETHERIA_PING", flush=True)
            self.next_ping = now + 2
        return (self.folder / "stop").exists()

    def check(self):
        if self.is_set():
            raise InterruptedError("已停止")

    def review(self, file):
        self.report("只读分析录像 · 不会连接游戏")
        flow = Flow(STEPS)
        if STEPS:
            from .maa_backend import Matcher
            matcher = Matcher(BUNDLE)
        last_sample, samples = -2, 0
        sheet = np.zeros((4 * 180, 3 * 320, 3), np.uint8)
        status = blocked = ""
        used_item = False
        for t, frame in video_frames(file, self.check):
            self.frame = frame
            if t >= last_sample + 1.95:
                if samples and samples % 12 == 0:
                    save(self.folder / f"timeline-{samples//12:03}.jpg", sheet)
                    sheet.fill(0)
                i, j = divmod(samples % 12, 3)
                tile = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
                cv2.rectangle(tile, (0, 0), (75, 21), (0, 0, 0), -1)
                cv2.putText(tile, f"{t:.1f}s", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, .45, (255,255,255), 1, cv2.LINE_AA)
                sheet[i*180:i*180+180, j*320:j*320+320] = tile
                last_sample = t
                samples += 1
                if samples % 12 == 1:
                    self.report(f"已检查至 {t:.1f} 秒")
            if STEPS and not status:
                screen = Screen(matcher, frame)
                reason = screen.blocked(flow, self.allow_item and not used_item)
                if reason and reason != blocked:
                    self.report(f"{t:.1f}s  实机会停止 · {reason}，录像继续检查")
                    save(self.folder / f"blocked-{t:.1f}.jpg", frame)
                blocked = reason
                if blocked:
                    flow.last = None
                    continue
                try:
                    result = screen.intent(flow, t)
                except InterruptedError as e:
                    status = str(e)
                    save(self.folder / "stopped.png", frame)
                    self.report(f"{t:.1f}s  {status}")
                    continue
                if result:
                    step, point, action = result
                    if step.name == REFILL and (not self.allow_item or used_item):
                        status = "体力不足，已禁止继续补充"
                        self.report(f"{t:.1f}s  {status}")
                        save(self.folder / "stopped.png", frame)
                        continue
                    used_item = False if step.victory else used_item or step.name == POTION
                    self.report(f"{t:.1f}s  预计点击「{action}」 {point} · 胜利 {flow.wins}")
                    annotated = frame.copy()
                    cv2.circle(annotated, point, 16, (0,255,255), 3)
                    save(self.folder / f"step-{flow.actions:03}.jpg", annotated)
        save(self.folder / f"timeline-{(samples+11)//12:03}.jpg", sheet)
        if not STEPS:
            status = "已生成时间轴，等待配置主线识别规则"
        self.report(f"录像检查结束 · {flow.wins} 次胜利 · {status or '录像已结束'}")

    def live(self, preview, navigate=False, *, background=False):
        if not preview and (not READY or not STEPS):
            raise ValueError("主线规则尚未通过验证，已禁止自动点击")
        from ..game_window import Window, enable_dpi
        from .maa_backend import LiveDevice, Matcher
        enable_dpi()
        window = Window(self, entry="游戏大厅", background=background)
        if background:
            self.report("后台模式 · 窗口可遮挡，请勿最小化 · 按 F8 停止")
        else:
            self.report("请将伊瑟切到前台 · 按 F8 停止")
            window.foreground()
        device = LiveDevice(window, allow_input=not preview)
        matcher = Matcher(BUNDLE, device.controller)
        if preview:
            self.frame = device.read()
            if np.std(self.frame) < 3:
                raise RuntimeError("画面接近纯色，请检查窗口是否被遮挡")
            save(self.folder / "preview.png", self.frame)
            flow = Flow(STEPS)
            for i in range(2):
                screen = Screen(matcher, self.frame)
                reason = screen.blocked(flow, self.allow_item)
                if reason:
                    self.report(reason)
                    return
                result = screen.intent(flow, i)
                if not i:
                    sleep(.25)
                    self.frame = device.read()
            self.report(f"只读测试 · {result[2]} {result[1]}" if result else "已截图，未匹配到可接手的页面")
            return
        flow = Flow(STEPS, start=monotonic())
        campaign = None if navigate else self.campaign
        ending = EndCheck()
        ending.reset(monotonic())
        used_item = False
        pending = None
        map_sample = None
        map_step = next(s for s in STEPS if s.name == MAP)
        edge_x, edge_frames, edge_drags = None, 0, 0
        while True:
            self.frame = device.read()
            screen = Screen(matcher, self.frame)
            reason = screen.blocked(flow, self.allow_item and not used_item)
            if reason:
                raise InterruptedError(reason)
            if campaign and flow.state in (START, MAP, DETAIL, LOBBY, CHAPTER):
                campaign.confirm_retry(self.frame, screen)
            if flow.last and flow.last[0].name == MAP:
                if not stable_map_card(map_sample, screen.map_label()):
                    flow.last = None
            result = screen.intent(flow, monotonic())
            if result and result[0].name != MAP:
                edge_drags = 0
            edge = None
            if (not result and not flow.last and edge_drags < 2
                    and flow.state in (START, MAP, REWARD, WIN_RETURN, CHAPTER, SKIP)):
                edge = screen.clipped_node(map_step)
            edge_frames = edge_frames+1 if edge is not None and edge_x is not None and abs(edge-edge_x) <= 3 else 1
            edge_x = edge
            if edge is not None and edge_frames >= 3:
                edge_drags += 1
                save(self.folder / f"edge-{flow.actions:03}-{edge_drags}.jpg", self.frame)
                left_edge = edge < 0
                side = "左" if left_edge else "右"
                if background:
                    device.scroll_cards(self.frame, 1 if left_edge else -1, map_lane=True)
                    method = "窗口滚轮"
                else:
                    start, end = (260,700) if left_edge else (960,520)
                    device.drag_row(self.frame,screen.original((start,425)),screen.original((end,425)))
                    method = "拖动空白区"
                self.report(f"地图{side}侧关卡被截断，{method}重新查找 NEW · {edge_drags}/2")
                edge_frames = 0
                if pending and pending.step.name == MAP:
                    pending.matches = 0
                    pending.scrolled = True
                sleep(.9)
                continue
            if flow.last and flow.last[0].name == MAP:
                map_sample = screen.map_label()
                if campaign and flow.state in (WIN_RETURN, WIN, REWARD, SKIP):
                    sleep(1.1)
            if background and flow.last and flow.last[0].name in (MAP, DETAIL, FIGHT):
                # Wait out the panel entrance animation, then confirm from a fresh capture.
                sleep(.45)
            if pending and not result and flow.last is None:
                retry = pending.retry(screen, monotonic())
                if retry:
                    self.check()
                    if not background and pending.recover_edge(screen, device, self.frame):
                        self.report("NEW 关卡贴近左边缘，已右拖地图，等待重新定位")
                        sleep(.85)
                        continue
                    if background and pending.step.name == SKIP and pending.retries == 1:
                        device.dismiss_result(escape=True)
                        self.report("剧情仍在，向伊瑟窗口发送 Esc")
                    elif background and pending.retries == 2 and screen.has_action_key(pending.step):
                        device.action_key()
                        self.report(f"「{pending.step.name}」画面未切换，向伊瑟窗口发送 F")
                    elif background:
                        status = device.confirmed_click(self.frame, retry, map_card=pending.step.name == MAP)
                        if pending.scrolled:
                            status += f" · 地图横移后重新定位 {retry}"
                        self.report(f"「{pending.step.name}」重试 {pending.retries} · {status}")
                    else:
                        device.click(self.frame, retry, map_card=pending.step.name == MAP)
                        self.report(f"「{pending.step.name}」画面未切换，补点 {retry} · 第 {pending.retries} 次")
                    save(self.folder / f"retry-{flow.actions:03}-{pending.retries}.jpg", self.frame)
                    ending.reset(monotonic())
            if not result and flow.last is None and not navigate:
                message = ending.check(screen.frame, flow.state, monotonic(), locate=screen.locate)
                if message:
                    save(self.folder / "ending.png", self.frame)
                    if campaign and message == "战斗失败" and campaign.active:
                        filename = f"loss-{campaign.active[0]:03}.png"
                        save(self.folder / filename,self.frame)
                        self.report(f"战败 · {campaign.mode} · {campaign.stage or '关卡未识别'} · {'、'.join(campaign.active[2]) or '阵容未识别'}")
                        campaign.finish(False,filename)
                        plan = campaign.recommend()
                        if plan:
                            campaign.stage = None  # Require fresh detail verification after returning.
                            self.report(plan if campaign.same_retries else f"准备换阵 · {plan}")
                            self.frame = device.read()
                            fresh = Screen(matcher,self.frame)
                            if not all(fresh.locate(mark) for mark in DEFEAT_MARKS):
                                raise InterruptedError("失败页面已变化，停止重试")
                            blank = fresh.original((635,570))
                            if background:
                                device.confirmed_click(self.frame,blank)
                            else:
                                device.click(self.frame,blank)
                            flow.state,flow.last,flow.deadline = START,None,monotonic()+35
                            pending=None
                            ending.reset(monotonic())
                            sleep(.7)
                            continue
                        if campaign.adapt:
                            self.report("没有可继续尝试的阵容，保留战败现场")
                        elif campaign.same_retries:
                            self.report(f"原阵容已重试 {campaign.same_retries} 次，保留战败现场"
                                        if campaign.stage else "无法确认原阵容，停止重试")
                    self.report(f"{message}，本次已通关 {flow.wins} 关，助手停止")
                    return
            if result:
                step, point, action = result
                if pending:
                    self.report(f"「{pending.step.name}」后已识别到「{action}」")
                    pending = None
                if navigate and step.name not in (LOBBY, CHAPTER, MAP):
                    save(self.folder / "arrival.png", self.frame)
                    if flow.actions == 1:
                        self.report(f"当前已在「{action}」页面，未测试点击。请从大厅或主线地图测试。")
                    else:
                        self.report(f"导航检查结束，停在「{action}」前，未点击")
                    return
                if step.name == REFILL and (not self.allow_item or used_item):
                    raise InterruptedError("体力不足，已停止，未继续兑换。")
                if campaign:
                    if step.name in (CHAPTER, MAP, DETAIL):
                        hard = screen.hard_mode(step)
                        if hard != campaign.hard:
                            campaign.difficulty(hard)
                            self.report(f"已切换至{campaign.mode}主线，使用独立阵容与战绩")
                    if campaign.target and step.name not in (MAP,DETAIL,FIGHT,REFILL,POTION,REWARD):
                        raise InterruptedError("重试途中进入了其他页面，停止操作")
                    if step.name == DETAIL:
                        campaign.detail(campaign.reader.stage(self.frame,screen))
                        if not campaign.stage and campaign.retry_enabled:
                            raise InterruptedError("无法核实关卡和场次，未进入编队")
                        self.report(f"{campaign.mode}主线 · {campaign.stage or '关卡未识别，本场不自动换阵'}")
                    elif step.name == FIGHT:
                        if not campaign.stage and (campaign.retry_enabled or flow.actions == 1):
                            raise InterruptedError(
                                "编队页没有关卡编号，未按 F 出战。请返回显示关卡编号和「前往挑战」的详情页再启动。"
                            )
                        if campaign.target and campaign.stage != campaign.target[0]:
                            raise InterruptedError("返回后未重新确认同一关卡，未改动编队")
                        team=campaign.reader.team(self.frame)
                        from .formation import Formation
                        changer=Formation(device,matcher,campaign.reader,self,background)
                        if not team and campaign.retry_enabled and campaign.stage:
                            self.report("上阵角色分散在不同位置，正在核对角色栏")
                            team=changer.scan(set(),4,selected=True)
                        resumed=campaign.resume(team)
                        if resumed:
                            self.report(f"上次本关战败，准备换阵 · {resumed}")
                        if campaign.target and campaign.adapt:
                            team=changer.apply(campaign.target[1],team)
                            self.report(f"换阵核验 · {'、'.join(team)}")
                        self.frame=device.read()
                        screen=Screen(matcher,self.frame)
                        point=screen.retry_point(step)
                        seen=campaign.reader.team(self.frame)
                        if not point or (seen and team and set(seen)!=set(team)):
                            raise InterruptedError("编队已变化或未满编，未出战")
                        campaign.begin(flow.actions,team)
                        flow.deadline=monotonic()+step.timeout
                    elif step.victory:
                        save(self.folder / f"step-{flow.actions:03}.jpg",self.frame)
                        campaign.finish(True,f"step-{flow.actions:03}.jpg",step.name==WIN)
                if step.name == POTION:
                    # Refresh immediately before committing the only resource action.
                    self.frame = device.read()
                    fresh = Screen(matcher, self.frame)
                    if (not self.allow_item or used_item
                            or not all(fresh.locate(a) for a in (step.target, *step.guards))
                            or fresh.original(fresh.locate(step.target)) != point
                            or fresh.has_diamonds()):
                        raise InterruptedError("稳定剂确认页发生变化，未兑换")
                    used_item = True
                if step.victory:
                    used_item = False
                self.check()
                if step.name == SLIDE:
                    device.slide_chapter(self.frame, point, (point[0]-round(355/screen.scale),point[1]))
                elif background and step.name in (REWARD, REFILL, POTION, SKIP, CHAPTER, CHAPTER_DONE, BACK, MAP):
                    status = device.confirmed_click(self.frame, point, map_card=step.name == MAP)
                    action += f"（{status}）"
                elif background and step.name == WIN_RETURN:
                    device.dismiss_result(escape=True)
                    action += "（窗口快捷键 Esc）"
                elif background and screen.has_action_key(step):
                    device.action_key()
                    action += "（窗口快捷键 F）"
                else:
                    device.click(self.frame, point, map_card=step.name == MAP)
                if step.name == MAP or (background and step.name in BACKGROUND_RETRIES):
                    pending = PendingClick(step, point, monotonic(),
                                           screen.stage_label() if step.name == DETAIL else
                                           screen.map_label() if step.name == MAP else None)
                if step.name == MAP:
                    action = action.replace(MAP,"点击 NEW 关卡，等待页面切换")
                ending.reset(monotonic())
                self.report(f"{flow.actions:03}  {action} {point}  ·  已通关 {flow.wins} 关")
                save(self.folder / f"step-{flow.actions:03}.jpg", self.frame)
                if step.name in (CHAPTER, BACK, SLIDE):
                    # The NEW badge is rendered before the chapter transition finishes.
                    sleep(.65)
            sleep(.2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("preview", "navigate", "run", "review"))
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--video", type=Path)
    parser.add_argument("--limit", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--allow-item", action="store_true")
    retry = parser.add_mutually_exclusive_group()
    retry.add_argument("--adapt", action="store_true")
    retry.add_argument("--same-retries", type=int, default=0, metavar="N")
    parser.add_argument("--background", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.same_retries <= 99:
        parser.error("原阵容重试次数超出范围")
    if args.folder is None:
        if args.mode != "navigate":
            parser.error("请指定运行记录目录")
        from datetime import datetime
        args.folder = Path("automation-runs") / datetime.now().strftime("nav-%Y%m%d-%H%M%S-%f")
    run = Run(args.folder, allow_item=args.allow_item)
    if args.limit is not None and args.mode == "run":
        run.report("助手已升级为连续推图，请关闭旧窗口并重新打开伊瑟助手。")
        return 1
    try:
        if args.mode=="run":
            from .campaign import Campaign, Reader
            from .campaign_db import CampaignDB
            run.campaign=Campaign(CampaignDB(),run.folder,Reader(),adapt=args.adapt,
                                  same_retries=args.same_retries)
        if args.mode == "review":
            run.review(args.video)
        else:
            run.live(args.mode == "preview", args.mode == "navigate", background=args.background)
    except Exception as e:
        run.report(str(e) or type(e).__name__)
        if run.frame is not None and not run.is_set():
            save(run.folder / "last.jpg", run.frame)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
