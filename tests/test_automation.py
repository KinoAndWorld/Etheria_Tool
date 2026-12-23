"""Regression checks with no real desktop input or game assets."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
from unittest import TestCase, mock

import cv2
import numpy as np
from PIL import Image

from etheria_tool.automation.flow import Anchor, Flow, Step
from etheria_tool.automation.maa_backend import LiveDevice, Matcher
from etheria_tool.automation.worker import PendingClick, Run
from etheria_tool.automation.story import MAP, STEPS
from etheria_tool.game_window import Window, CaptureError


BUTTON = Anchor("button.png", (0, 0, 300, 200))
GUARD = Anchor("guard.png", (-200, 0, 200, 100))
STOP = Anchor("stop.png", (0, 0, 400, 300))
ENTRY = Step("进入", BUTTON, (GUARD,), ("大厅起点", "胜利"))
WIN = Step("胜利", GUARD, (BUTTON,), ("进入",), victory=True)
FAIL = Step("中止", STOP, terminal=True)


def hit(anchor):
    return None if anchor == STOP else (80, 80)


class FlowTests(TestCase):
    def test_background_bounds_and_identity(self):
        window = Window.__new__(Window)
        window.hwnd, window.pid, window.background = 7, 91, True
        window.gui, window.process = mock.Mock(), mock.Mock()
        window.cancelled = mock.Mock()
        window.process.GetWindowThreadProcessId.return_value = (8,91)
        window.gui.IsIconic.return_value = False
        window.gui.GetClientRect.return_value = (0,0,1845,997)
        self.assertEqual(window.bounds(), (0,0,1845,997))
        window.gui.ClientToScreen.assert_not_called()
        with self.assertRaises(CaptureError):
            window.foreground()
        window.gui.SetForegroundWindow.assert_not_called()
        window.gui.IsIconic.return_value = True
        with self.assertRaisesRegex(CaptureError, "最小化"):
            window.bounds()
        window.process.GetWindowThreadProcessId.return_value = (8,92)
        with self.assertRaisesRegex(CaptureError, "重建"):
            window.bounds()

    @mock.patch("etheria_tool.automation.maa_backend.sleep")
    @mock.patch("etheria_tool.automation.maa_backend.Win32Controller")
    def test_background_never_uses_global_input(self, controller, sleep):
        import win32con
        import win32gui
        from maa.define import MaaWin32InputMethodEnum as Input, MaaWin32ScreencapMethodEnum as Capture
        window = mock.Mock(background=True, hwnd=7)
        window.bounds.return_value = (0,0,1845,997)
        window.gui.GetForegroundWindow.return_value = 9
        device = LiveDevice(window, allow_input=True)
        controller.assert_called_once_with(7, Capture.FramePool, Input.Null, Input.Null)
        frame = np.zeros((720,1332,3), np.uint8)
        for map_card in (False,True):
            window.gui.PostMessage.reset_mock()
            device.click(frame,(669,358),map_card=map_card)
            point = (496 << 16) | 927
            self.assertEqual(window.gui.PostMessage.call_args_list, [
                mock.call(7, win32con.WM_MOUSEMOVE, 0, point),
                mock.call(7, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, point),
                mock.call(7, win32con.WM_LBUTTONUP, 0, point)])
        window.gui.error = win32gui.error
        window.gui.PostMessage.side_effect = win32gui.error(5, "PostMessage", "denied")
        with self.assertRaisesRegex(RuntimeError, "拒绝后台消息"):
            device.click(frame,(669,358))
        window.gui.SetForegroundWindow.assert_not_called()
        window.gui.WindowFromPoint.assert_not_called()
        window.api.SetCursorPos.assert_not_called()
        controller.return_value.post_click.assert_not_called()
        controller.return_value.post_touch_down.assert_not_called()

    @mock.patch("etheria_tool.automation.maa_backend.sleep")
    @mock.patch("etheria_tool.automation.maa_backend.Win32Controller")
    def test_background_mouse_deactivates_even_if_down_fails(self, controller, sleep):
        import win32con as c
        import win32gui
        w = mock.Mock(background=True, hwnd=7)
        w.bounds.return_value = (0,0,1845,997)
        g = w.gui
        g.error = win32gui.error
        g.GetForegroundWindow.return_value = 8
        device = LiveDevice(w, allow_input=True)
        frame = np.zeros((720,1332,3),np.uint8)
        for fail in (False,True):
            g.reset_mock()
            g.SendMessageTimeout.side_effect = [(1,0),(1,0),(0,0) if fail else (1,0),(1,0),(1,0)]
            if fail:
                with self.assertRaisesRegex(RuntimeError,"响应超时"):
                    device.confirmed_click(frame,(669,542))
            else:
                self.assertIn("窗口已响应",device.confirmed_click(frame,(669,542)))
            calls = g.SendMessageTimeout.call_args_list
            point = (751 << 16) | 927
            self.assertEqual([call.args[:4] for call in calls], [
                (7,c.WM_ACTIVATEAPP,1,0), (7,c.WM_MOUSEMOVE,0,point),
                (7,c.WM_LBUTTONDOWN,c.MK_LBUTTON,point), (7,c.WM_LBUTTONUP,0,point),
                (7,c.WM_ACTIVATEAPP,0,0)])
            g.SetWindowPos.assert_not_called()
            g.SetForegroundWindow.assert_not_called()
            w.api.SetCursorPos.assert_not_called()

    @mock.patch("etheria_tool.automation.maa_backend.sleep")
    @mock.patch("etheria_tool.automation.maa_backend.Win32Controller")
    def test_chapter_drag_stays_in_game(self, controller, sleep):
        import win32con as c
        w = mock.Mock(background=True, hwnd=7)
        w.bounds.return_value = (0,0,1845,997)
        w.gui.GetForegroundWindow.return_value = 8
        w.gui.SendMessageTimeout.return_value = (1,0)
        d = LiveDevice(w,allow_input=True)
        d.slide_chapter(np.zeros((720,1332,3),np.uint8),(820,358),(448,358))
        calls = w.gui.SendMessageTimeout.call_args_list
        self.assertTrue(all(call.args[0] == 7 for call in calls))
        self.assertEqual(calls[2].args[1],c.WM_LBUTTONDOWN)
        self.assertEqual(calls[-2].args[1],c.WM_LBUTTONUP)
        xs = [call.args[3] & 65535 for call in calls[2:-2]]
        self.assertTrue(all(x>y for x,y in zip(xs,xs[1:])))
        w.api.SetCursorPos.assert_not_called()
        w.gui.SetForegroundWindow.assert_not_called()

    def test_map_only_retries_the_same_stable_point_twice(self):
        screen = mock.Mock()
        screen.retry_point.return_value = (669, 358)
        pending = PendingClick(next(s for s in STEPS if s.name == MAP), (669, 358), 1.)
        for t in (1.1,1.5,2.0):
            self.assertIsNone(pending.retry(screen, t))
        self.assertEqual(pending.retry(screen, 2.8), (644,358))
        for t in (4,4.8):
            self.assertIsNone(pending.retry(screen, t))
        self.assertEqual(pending.retry(screen, 5.2), (657,358))
        for t in (6,7):
            self.assertIsNone(pending.retry(screen, t))
        with self.assertRaisesRegex(InterruptedError, "3 次"):
            pending.retry(screen, 9)

    def test_map_no_retry_on_new_screen_or_moving_card(self):
        screen = mock.Mock()
        pending = PendingClick(next(s for s in STEPS if s.name == MAP), (669,358), 0.)
        screen.retry_point.side_effect = [(669,358), (669,358), (692,358), (669,358), (669,358), (669,358)]
        for t in range(2,8):
            self.assertIsNone(pending.retry(screen, t))

    @mock.patch("etheria_tool.automation.maa_backend.sleep")
    @mock.patch("etheria_tool.automation.maa_backend.Win32Controller")
    def test_map_checks_cursor_and_releases_on_error(self, controller, sleep):
        window = mock.Mock()
        window.background = False
        window.bounds.return_value = (677,118,2522,1115)
        window.gui.GetAncestor.return_value = window.hwnd
        frame = np.zeros((720,1332,3), np.uint8)
        device = LiveDevice(window, allow_input=True)
        window.api.GetCursorPos.return_value = (1522,107)
        with self.assertRaisesRegex(RuntimeError, "已取消点击"):
            device.click(frame, (669,358), map_card=True)
        target = (677 + round(669*1845/1332),118 + round(358*997/720))
        window.api.SetCursorPos.assert_called_once_with(target)
        controller.return_value.post_touch_down.assert_not_called()
        window.api.GetCursorPos.return_value = target
        sleep.side_effect = [None, InterruptedError()]
        with self.assertRaises(InterruptedError):
            device.click(frame,(669,358),map_card=True)
        controller.return_value.post_touch_down.assert_called_once_with(669,358)
        controller.return_value.post_touch_up.assert_called_once()

    def test_click_needs_context(self):
        flow = Flow([ENTRY, WIN])
        for t in (0, .3, .6):
            self.assertIsNone(flow.advance(t, lambda a: (10, 10) if a == BUTTON else None))

    def test_two_stable_frames(self):
        flow = Flow([ENTRY, WIN])
        for t, p in enumerate([(10, 10), (40, 40), None, (40, 40)]):
            self.assertIsNone(flow.advance(t, lambda a: p))
        self.assertEqual(flow.advance(4, lambda a: (42, 42)), (ENTRY, (42, 42)))

    def test_multiple_hits_do_not_click(self):
        other = Step("另一入口", GUARD, (BUTTON,), ("大厅起点",))
        with self.assertRaisesRegex(InterruptedError, "多个"):
            Flow([ENTRY, WIN, other]).advance(0, hit)

    def test_terminal_preempts_click(self):
        flow = Flow([ENTRY, WIN, FAIL])
        flow.advance(0, hit)
        with self.assertRaisesRegex(InterruptedError, "中止"):
            flow.advance(1, lambda a: (40, 50))
        self.assertEqual(flow.actions, 0)

    def test_timeout_and_no_retry(self):
        flow = Flow([Step("开始", BUTTON, (GUARD,), ("大厅起点",))])
        flow.advance(0, hit)
        flow.advance(.3, hit)
        for i in range(1,20):
            self.assertIsNone(flow.advance(i, hit))
        with self.assertRaisesRegex(InterruptedError, "未识别"):
            flow.advance(21, hit)
        self.assertEqual(flow.actions, 1)

    def test_continues_past_old_action_and_session_limits(self):
        flow = Flow([ENTRY, WIN])
        for t in range(800):
            flow.advance(t * 4, hit)
        self.assertEqual((flow.actions, flow.wins), (400, 200))

    def test_background_action_key_is_window_scoped(self):
        import win32con
        window = mock.Mock(background=True, hwnd=7)
        window.bounds.return_value = (0,0,1332,720)
        window.api.MapVirtualKey.return_value = 33
        with mock.patch("etheria_tool.automation.maa_backend.Win32Controller"), \
             mock.patch("etheria_tool.automation.maa_backend.sleep"):
            device = LiveDevice(window, allow_input=True)
            device.action_key()
            calls = window.gui.PostMessage.call_args_list
            self.assertEqual([c.args[:3] for c in calls], [(7,win32con.WM_KEYDOWN,70), (7,win32con.WM_KEYUP,70)])
            self.assertEqual(calls[-1].args[-1] & 0xffffffff, 0xC0210001)
            for escape, key in [(True,win32con.VK_ESCAPE),(False,win32con.VK_SPACE)]:
                window.gui.PostMessage.reset_mock()
                device.dismiss_result(escape=escape)
                self.assertEqual([c.args[:3] for c in window.gui.PostMessage.call_args_list],
                                 [(7,win32con.WM_KEYDOWN,key),(7,win32con.WM_KEYUP,key)])
            window.api.keybd_event.assert_not_called()
            window.gui.SetForegroundWindow.assert_not_called()

    def test_invalid_rule(self):
        with self.assertRaises(ValueError):
            Flow([Step("裸点击", BUTTON, after=("大厅起点",))])
        with self.assertRaises(ValueError):
            Flow([WIN])

    def test_matcher_image_and_negative_control(self):
        rng = np.random.default_rng(123)
        image = rng.integers(0, 255, size=(720,1280,3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "image").mkdir()
            Image.fromarray(image[20:60,1150:1250,::-1]).save(folder / "image" / GUARD.file)
            matcher = Matcher(folder)
            self.assertEqual(matcher.locate(image, GUARD), (1200, 40))
            self.assertIsNone(matcher.locate(np.zeros_like(image), GUARD))

    def test_video_path_two_stages_real_maa(self):
        # Use independent controls and guards in each scene. A loading screen
        # between them must produce no actions, even when the UI is animated.
        rng = np.random.default_rng(77)
        scenes = [rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8) for _ in range(2)]
        steps = []
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            assets = root / "image"
            assets.mkdir()
            # Include the overlay detector and the same viewport as the capture.
            from etheria_tool.automation.story import BUNDLE
            (assets / "exchange.png").write_bytes((BUNDLE / "image/exchange.png").read_bytes())
            for index, scene in enumerate(scenes):
                button = Anchor(f"btn{index}.png", (0, 0, 220, 160), .88)
                guard = Anchor(f"marker{index}.png", (-200, 0, 200, 160), .88)
                # Grayscale shapes keep their contrast under MJPEG compression.
                scene[:] = scene[:, :, :1].copy()
                scene[:16] = scene[-16:] = 0
                Image.fromarray(scene[32:96,32:160]).save(assets / button.file)
                Image.fromarray(scene[32:96,1104:1232]).save(assets / guard.file)
                if index == 0:
                    steps.append(Step("进入", button, (guard,), ("大厅起点", "结算")))
                else:
                    steps.append(Step("结算", button, (guard,), ("进入",), victory=True))
            clip = root / "demo.avi"
            writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 3, (1280,720))
            try:
                for scene in scenes * 2:
                    writer.write(np.zeros_like(scene))
                    for _ in range(3):
                        writer.write(scene)
            finally:
                writer.release()
            with mock.patch.multiple("etheria_tool.automation.worker", BUNDLE=root, STEPS=steps), \
                 mock.patch("etheria_tool.automation.maa_backend.Win32Controller") as controller, \
                 redirect_stdout(StringIO()):
                Run(root).review(clip)
                controller.assert_not_called()
            self.assertEqual(len(list(root.glob("step-*.jpg"))), 4)
            self.assertIn("2 次胜利", (root / "run.log").read_text(encoding="utf8"))

    @mock.patch("etheria_tool.automation.worker.READY", False)
    def test_unverified_rules_block_before_window_access(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch("etheria_tool.game_window.Window") as window:
                with self.assertRaisesRegex(ValueError, "禁止"):
                    Run(Path(td)).live(False)
                window.assert_not_called()

    @mock.patch("etheria_tool.automation.maa_backend.Win32Controller")
    def test_preview_and_occlusion(self, controller):
        window = mock.Mock()
        window.background = False
        window.bounds.return_value = (0,0,1280,720)
        frame = np.zeros((720,1280,3), np.uint8)
        with self.assertRaisesRegex(RuntimeError, "只读"):
            LiveDevice(window).click(frame, (123, 45))
        device = LiveDevice(window, allow_input=True)
        window.gui.WindowFromPoint.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "遮挡"):
            device.click(frame, (123,45))
        window.bounds.return_value = (1,0,1281,720)
        with self.assertRaisesRegex(RuntimeError, "变化"):
            device.click(frame,(123,45))
        controller.return_value.post_click.assert_not_called()
