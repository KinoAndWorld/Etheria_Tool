"""MaaFramework adapters. Replay has no Win32 controller or input path."""

from pathlib import Path
from time import sleep

from maa.controller import CustomController, Win32Controller
from maa.define import MaaWin32InputMethodEnum, MaaWin32ScreencapMethodEnum
from maa.pipeline import JRecognitionType, JTemplateMatch
from maa.resource import Resource
from maa.tasker import Tasker


class ReplayController(CustomController):
    # Frames go directly into post_recognition. No desktop input is implemented.
    def connect(self):
        return True

    def request_uuid(self):
        return "etheria-video"


def check_job(job, message):
    if not job.wait().succeeded:
        raise RuntimeError(message)
    return job


class Matcher:
    def __init__(self, bundle: Path, controller=None):
        self.controller = controller or ReplayController()
        if controller is None:
            check_job(self.controller.post_connection(), "离线控制器初始化失败")
        self.resources = Resource()
        check_job(self.resources.post_bundle(bundle), "识别资源加载失败")
        self.tasker = Tasker()
        if not self.tasker.bind(self.resources, self.controller):
            raise RuntimeError("无法绑定 MaaFramework 识别任务")

    def locate(self, frame, anchor):
        x, y, w, h = anchor.roi
        if x < 0:
            x += frame.shape[1]
        if min(x, y) < 0 or x + w > frame.shape[1] or y + h > frame.shape[0]:
            return None
        params = JTemplateMatch([anchor.file], roi=(x, y, w, h),
                                threshold=[anchor.threshold], order_by="Score")
        job = self.tasker.post_recognition(JRecognitionType.TemplateMatch, params, frame)
        try:
            detail = check_job(job, "模板识别失败").get()
            if not detail or not detail.nodes or not detail.nodes[0].recognition:
                raise RuntimeError(f"识别引擎未返回结果 · {anchor.file}")
            result = detail.nodes[0].recognition
            if not result.hit or not result.box:
                return None
            rect = result.box
            return rect.x + rect.w // 2, rect.y + rect.h // 2
        finally:
            self.tasker.clear_cache()


class LiveDevice:
    def __init__(self, window, *, allow_input=False):
        self.window = window
        self.background = window.background
        self.allow_input = allow_input
        self.bounds = window.bounds()
        # The background controller has no input capabilities. Only scoped
        # client-area WM_* messages are allowed, including on retries.
        capture = MaaWin32ScreencapMethodEnum.FramePool if self.background else MaaWin32ScreencapMethodEnum.ScreenDC
        mouse = MaaWin32InputMethodEnum.Null
        if allow_input and not self.background:
            mouse = MaaWin32InputMethodEnum.Seize
        self.controller = Win32Controller(
            window.hwnd, capture, mouse, MaaWin32InputMethodEnum.Null,
        )
        if not self.controller.set_screenshot_target_short_side(720):
            raise RuntimeError("截图尺寸设置失败")
        check_job(self.controller.post_connection(), "无法连接伊瑟后台窗口，未切换前台" if self.background else "无法连接伊瑟窗口")

    def guard(self):
        if self.window.bounds() != self.bounds:
            raise RuntimeError("游戏窗口尺寸或位置发生变化，已停止")

    def read(self):
        self.guard()
        frame = check_job(self.controller.post_screencap(), "游戏截图失败").get()
        self.guard()
        left, top, right, bottom = self.bounds
        if (frame is None or frame.shape[0] != 720
                or abs(frame.shape[1] - 720 * (right-left) / (bottom-top)) > 2):
            raise RuntimeError("游戏截图与客户区尺寸不符")
        return frame

    def _post(self, message, keys, value):
        window = self.window
        if not self.background or not self.allow_input or not window.hwnd or not window.same_window():
            raise RuntimeError("后台窗口不可用，操作已停止")
        try:
            window.gui.PostMessage(window.hwnd, message, keys, value)
        except window.gui.error as error:
            if error.winerror == 5:
                raise RuntimeError("Windows 拒绝后台消息，请通过伊瑟助手.exe 启动。") from error
            raise RuntimeError(f"后台窗口消息发送失败（{error.winerror}）") from error

    def action_key(self):
        """Only for the visible F shortcut on stage/formation screens."""
        self._window_key(ord("F"))

    def dismiss_result(self, *, escape):
        """Dismiss a verified result, reward, or skippable story within this window."""
        import win32con
        self._window_key(win32con.VK_ESCAPE if escape else win32con.VK_SPACE)

    def _window_key(self, key):
        import win32con
        self.guard()
        was_background = self.window.gui.GetForegroundWindow() != self.window.hwnd
        bits = 1 | (self.window.api.MapVirtualKey(key, 0) << 16)
        self._post(win32con.WM_KEYDOWN, key, bits)
        try:
            sleep(.14)
        finally:
            self._post(win32con.WM_KEYUP, key, bits - (1 << 30))
        if was_background and self.window.gui.GetForegroundWindow() == self.window.hwnd:
            raise InterruptedError("伊瑟已切到前台，后台操作已停止")

    def _send_mouse(self, message, keys, location):
        import win32con
        w = self.window
        if not self.allow_input or not self.background or not w.same_window():
            raise RuntimeError("后台窗口不可用，操作已停止")
        try:
            ok, _ = w.gui.SendMessageTimeout(w.hwnd, message, keys, location,
                                             win32con.SMTO_ABORTIFHUNG, 700)
        except w.gui.error as exc:
            raise RuntimeError(f"伊瑟未响应鼠标消息（Windows {exc.winerror}）") from exc
        if not ok:
            raise RuntimeError("伊瑟窗口响应超时")

    def confirmed_click(self, frame, point, *, map_card=False):
        """Check window dispatch separately from visual confirmation of a page change."""
        import win32con as c
        self.guard()
        w = self.window
        if w.gui.GetForegroundWindow() == w.hwnd:
            return self._dispatch_click(frame, point, map_card)
        # WM_ACTIVATE can cause DefWindowProc to set focus. Only notify the
        # application, and restore its inactive state when still in background.
        try:
            self._send_mouse(c.WM_ACTIVATEAPP, 1, 0)
            sleep(.08)
            if w.gui.GetForegroundWindow() == w.hwnd:
                raise InterruptedError("伊瑟已切到前台，已停止后台点击")
            status = self._dispatch_click(frame, point, map_card)
            sleep(.12)
            return f"已发送 WM_ACTIVATEAPP · {status}"
        finally:
            if w.same_window() and w.gui.GetForegroundWindow() != w.hwnd:
                self._send_mouse(c.WM_ACTIVATEAPP, 0, 0)

    def _dispatch_click(self, frame, point, map_card):
        w = self.window
        if not self.allow_input or not self.background or not w.same_window():
            raise RuntimeError("禁止后台点击")
        h, width = frame.shape[:2]
        if not (0 <= point[0] < width and 0 <= point[1] < h):
            raise RuntimeError("目标不在游戏内")
        x = min(self.bounds[2]-1, round(point[0]*self.bounds[2]/width))
        y = min(self.bounds[3]-1, round(point[1]*self.bounds[3]/h))
        where = f"客户区 ({x}, {y})"
        self._window_click(x, y, sync=True, map_card=map_card)
        return f"窗口已响应 · {where}"

    def slide_chapter(self, frame, start, end):
        """One horizontal drag within the normal campaign carousel."""
        if end[0]>=start[0]:
            raise RuntimeError("章节滑动方向无效")
        self.drag_row(frame,start,end)

    def leave_card(self, frame, point):
        """Clear hover within the game client without moving the desktop pointer."""
        import win32con as c
        self.guard()
        h, width = frame.shape[:2]
        x = round(point[0] * self.bounds[2] / width)
        y = round(point[1] * self.bounds[3] / h)
        if not (0 < x < self.bounds[2] and 0 < y < self.bounds[3]):
            raise InterruptedError("悬停位置超出游戏窗口")
        self._send_mouse(c.WM_MOUSEMOVE, 0, x | (y << 16))

    def scroll_cards(self, frame, direction, *, map_lane=False):
        """Use the game window's wheel, without holding a hero card down."""
        import win32con as c
        self.guard()
        w = self.window
        if not self.background or not self.allow_input or direction not in (-1, 1):
            raise RuntimeError("角色栏滚动参数无效")
        h, width = frame.shape[:2]
        x = round((width // 2 - 100) * self.bounds[2] / width)
        y = round(self.bounds[3]/2) if map_lane else round(594 * self.bounds[3] / h)
        sx, sy = w.gui.ClientToScreen(w.hwnd, (x, y))
        location = (sx & 65535) | ((sy & 65535) << 16)
        bg = w.gui.GetForegroundWindow() != w.hwnd
        try:
            if bg:
                self._send_mouse(c.WM_ACTIVATEAPP, 1, 0)
            self._send_mouse(c.WM_MOUSEMOVE, 0, x | (y << 16))
            sleep(.12)
            # Five ticks moved less than one card on the PC client. Keep
            # several cards overlapping between consecutive captures.
            for _ in range(24 if map_lane else 22):
                self.guard()
                if bg and w.gui.GetForegroundWindow() == w.hwnd:
                    raise InterruptedError("游戏切至前台，停止滚动")
                self._send_mouse(c.WM_MOUSEWHEEL, direction * 120 << 16, location)
                sleep(.025)
        finally:
            if bg and w.same_window() and w.gui.GetForegroundWindow() != w.hwnd:
                self._send_mouse(c.WM_ACTIVATEAPP, 0, 0)

    def drag_row(self,frame,start,end):
        import win32con as c
        self.guard()
        h, width = frame.shape[:2]
        if not self.allow_input or not (0 < end[0] < width and 0 < start[0] < width and 0 < start[1] == end[1] < h):
            raise RuntimeError("横向滑动位置无效")
        if not self.background:
            check_job(self.controller.post_swipe(*start, *end, 380), "章节滑动失败")
            return
        w = self.window
        bg = w.gui.GetForegroundWindow() != w.hwnd
        def location(i):
            x = round((start[0]+(end[0]-start[0])*i/16)*self.bounds[2]/width)
            return x | (round(start[1]*self.bounds[3]/h) << 16)
        pos = location(0)
        try:
            if bg:
                self._send_mouse(c.WM_ACTIVATEAPP, 1, 0)
            self._send_mouse(c.WM_MOUSEMOVE, 0, pos)
            sleep(.14)
            self.guard()
            if bg and w.gui.GetForegroundWindow() == w.hwnd:
                raise InterruptedError("伊瑟已切到前台，已取消滑动")
            try:
                self._send_mouse(c.WM_LBUTTONDOWN, c.MK_LBUTTON, pos)
                sleep(.08)
                for i in range(1,17):
                    self.guard()
                    pos = location(i)
                    self._send_mouse(c.WM_MOUSEMOVE, c.MK_LBUTTON, pos)
                    sleep(.023)
                sleep(.08)
            finally:
                self._send_mouse(c.WM_LBUTTONUP, 0, pos)
        finally:
            if bg and w.same_window() and w.gui.GetForegroundWindow() != w.hwnd:
                self._send_mouse(c.WM_ACTIVATEAPP, 0, 0)

    def _window_click(self, x, y, *, sync=False, map_card=False):
        import win32con

        window = self.window
        if not window.hwnd or not (0 <= x < 32768 and 0 <= y < 32768):
            raise RuntimeError("无效的后台窗口或客户区坐标")
        location = x | (y << 16)
        was_background = window.gui.GetForegroundWindow() != window.hwnd

        def check_focus():
            if was_background and window.gui.GetForegroundWindow() == window.hwnd:
                raise InterruptedError("伊瑟已切到前台，后台点击已停止")

        send = self._send_mouse if sync else self._post
        send(win32con.WM_MOUSEMOVE, 0, location)
        # A throttled background renderer may process a 40 ms hover and a
        # 70 ms press in the same frame. Leave a full UI update for each.
        sleep(.18)
        self.guard()
        check_focus()
        if map_card:
            # Queue both button events together. A synchronous round trip
            # between them can let UE sample cursor movement as a map drag.
            send = self._post
        try:
            send(win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, location)
            # A scrollable map can interpret cursor motion during a long hold
            # as a swipe. Keep the press short and release at the same point.
            if not map_card:
                sleep(.15)
        finally:
            send(win32con.WM_LBUTTONUP, 0, location)
        check_focus()

    def click(self, frame, point, *, map_card=False):
        if not self.allow_input:
            raise RuntimeError("只读模式禁止点击")
        self.guard()
        x, y = point
        height, width = frame.shape[:2]
        if not (0 <= x < width and 0 <= y < height):
            raise RuntimeError("目标不在游戏内")
        left, top, right, bottom = self.bounds
        if self.background:
            self._window_click(min(right-left-1, round(x * (right-left)/width)),
                               min(bottom-top-1, round(y * (bottom-top)/height)))
            return
        screen = left + round(x * (right-left)/width), top + round(y * (bottom-top)/height)
        gui = self.window.gui

        def check_target():
            self.guard()
            target = gui.WindowFromPoint(screen)
            if not target or gui.GetAncestor(target, 2) != self.window.hwnd:
                raise RuntimeError("目标被其他窗口遮挡")

        check_target()
        if not map_card:
            check_job(self.controller.post_click(x, y), "发送点击失败")
            return
        # UE's scrollable map can miss a press and release in the same frame.
        api = self.window.api
        try:
            api.SetCursorPos(screen)
        except api.error as error:
            raise RuntimeError("Windows 拒绝移动鼠标。请检查游戏与助手的运行权限是否一致。") from error
        sleep(.15)
        check_target()
        actual = api.GetCursorPos()
        if max(abs(a-b) for a,b in zip(actual, screen)) > 3:
            raise RuntimeError(f"鼠标未到关卡位置，已取消点击。预期 {screen}，实际 {actual}")
        try:
            check_job(self.controller.post_touch_down(x, y), "关卡鼠标按下失败")
            sleep(.11)
        finally:
            check_job(self.controller.post_touch_up(), "关卡鼠标释放失败")
