"""Window identity, client area and focus policy for Etheria."""

from pathlib import Path
from time import monotonic, sleep


GAME_EXE = "gameue_cpp-win64-shipping.exe"


def enable_dpi():
    import ctypes

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except AttributeError:
        ctypes.windll.user32.SetProcessDPIAware()


class CaptureError(RuntimeError):
    pass


class Window:
    def __init__(self, stop, entry="今日对阵图", *, background=False):
        import win32api
        import win32gui
        import win32process

        self.gui, self.api, self.stop = win32gui, win32api, stop
        self.background = background
        self.process = win32process
        handles = []

        def candidate(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
                return
            try:
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                handle = win32api.OpenProcess(0x1000, False, pid)
                try:
                    try:
                        path = win32process.QueryFullProcessImageName(handle, 0)
                    except AttributeError:
                        path = process_path(int(handle))
                finally:
                    handle.Close()
                if Path(path).name.lower() == GAME_EXE:
                    handles.append((hwnd, pid))
            except (OSError, win32api.error):
                # A protected window belongs to another application.
                return

        win32gui.EnumWindows(candidate, None)
        if not handles:
            raise CaptureError(f"没找到伊瑟窗口。请打开游戏的「{entry}」。")
        self.hwnd, self.pid = max(handles, key=lambda pair: self.gui.GetClientRect(pair[0])[2]
                                  * self.gui.GetClientRect(pair[0])[3])

    def foreground(self):
        if self.background:
            raise CaptureError("后台模式禁止切换前台窗口")
        if self.gui.IsIconic(self.hwnd):
            self.gui.ShowWindow(self.hwnd, 9)
        try:
            self.gui.SetForegroundWindow(self.hwnd)
        except self.gui.error:
            pass
        deadline = monotonic() + 8
        while self.gui.GetForegroundWindow() != self.hwnd and monotonic() < deadline:
            self.cancelled()
            sleep(.10)
        self.check()

    def cancelled(self):
        if self.stop.is_set() or self.api.GetAsyncKeyState(0x77) & 0x8000:
            raise InterruptedError("已停止操作。")

    def same_window(self):
        return (self.gui.IsWindow(self.hwnd)
                and self.process.GetWindowThreadProcessId(self.hwnd)[1] == self.pid)

    def check(self):
        self.cancelled()
        if not self.same_window():
            raise CaptureError("伊瑟窗口已关闭或重建，已停止操作。")
        if self.background:
            if self.gui.IsIconic(self.hwnd) or not self.gui.IsWindowVisible(self.hwnd):
                raise CaptureError("后台模式允许遮挡，请保持伊瑟窗口打开，不要最小化。")
        elif self.gui.GetForegroundWindow() != self.hwnd:
            raise CaptureError("游戏已离开前台，已停止操作。")

    def bounds(self):
        self.check()
        _, _, width, height = self.gui.GetClientRect(self.hwnd)
        if width < 1280 or height < 720 or not 1.58 <= width / height <= 2.05:
            raise CaptureError("请使用至少 1280×720 的宽屏窗口，推荐 16:9。")
        x, y = (0, 0) if self.background else self.gui.ClientToScreen(self.hwnd, (0, 0))
        return x, y, x + width, y + height


def process_path(handle):
    import ctypes
    from ctypes import wintypes

    query = ctypes.windll.kernel32.QueryFullProcessImageNameW
    query.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    query.restype = wintypes.BOOL
    buffer = ctypes.create_unicode_buffer(32768)
    size = wintypes.DWORD(len(buffer))
    if not query(handle, 0, buffer, ctypes.byref(size)):
        raise OSError("无法读取窗口进程路径")
    return buffer.value
