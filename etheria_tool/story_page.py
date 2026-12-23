"""Campaign controls. Keep Maa's native runtime outside the desktop process."""

from datetime import datetime
import json
import os
import sys

from PySide6.QtCore import QProcess, QSettings, QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QPlainTextEdit, QSpinBox, QWidget

from .automation.story import READY
from .gui_views import button, label, layout_for, panel
from .model import ROOT


class StoryPage(QWidget):
    def __init__(self):
        super().__init__()
        self.folder = ROOT / "automation-runs"
        self.settings = QSettings(str(self.folder / "preferences.ini"), QSettings.Format.IniFormat)
        self.busy = False
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(ROOT))
        self.process.readyReadStandardOutput.connect(self.output)
        self.process.readyReadStandardError.connect(self.errors)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.kill_timer = QTimer(self, singleShot=True, interval=3000)
        self.kill_timer.timeout.connect(self.process.kill)
        self.watchdog = QTimer(self, singleShot=True, interval=30000)
        self.watchdog.timeout.connect(self.process.kill)

        root = layout_for(self, margins=(25, 19, 24, 20), gap=14)
        top = QHBoxLayout()
        root.addLayout(top)
        top.addWidget(label("自动主线", size=31, bold=True))
        top.addStretch()
        self.open = button("打开记录", self.open_folder, glyph="folder", role="quiet")
        top.addWidget(self.open)
        self.navigate = button("测试后台导航", lambda: self.launch("navigate"), glyph="arrow")
        self.navigate.setToolTip("从大厅或主线地图测试窗口点击，停在「前往挑战」之前，不消耗体力。")
        top.addWidget(self.navigate)
        self.review = button("检查录像", self.import_file, glyph="document")
        top.addWidget(self.review)
        control = panel("championCard")
        root.addWidget(control)
        config = layout_for(control, margins=(21, 18, 21, 18), gap=13)
        bar = QHBoxLayout()
        config.addLayout(bar)
        bar.addWidget(label("主线 · 普通 / 困难", size=19, bold=True))
        bar.addStretch()
        bar.addWidget(button("关卡阵容",self.formations,glyph="document"))
        self.start = button("开始推图", lambda: self.launch("run"), role="primary", glyph="play")
        self.cancel = button("停止", self.request_stop, role="stop", glyph="stop")
        bar.addWidget(self.start)
        bar.addWidget(self.cancel)
        options = QHBoxLayout()
        options.setSpacing(24)
        config.addLayout(options)
        self.background = QCheckBox("后台运行（试用）")
        self.background.setChecked(self.settings.value("story/background", False, type=bool))
        self.background.setToolTip("只向伊瑟窗口发送点击，不移动系统鼠标。若游戏不响应会停止。")
        options.addWidget(self.background)
        self.item = QCheckBox("体力不足时自动使用精神稳定剂（每次 1 个，可多次，禁止花钻）")
        self.item.setChecked(self.settings.value("story/refillRepeat", False, type=bool))
        self.item.toggled.connect(lambda v: self.settings.setValue("story/refillRepeat", v))
        options.addWidget(self.item)
        options.addStretch()
        retries = QHBoxLayout()
        config.addLayout(retries)
        self.adapt = QCheckBox("战败后按推荐换阵重试")
        self.same = QCheckBox("战败后原阵容重试")
        self.retry_count = QSpinBox()
        self.retry_count.setRange(1, 99)
        self.retry_count.setSuffix(" 次")
        self.retry_count.setAccessibleName("每场原阵容重试次数")
        self.retry_count.setToolTip("每场单独计数，不含首次出战。用完次数后停在战败页。")
        self.retry_count.setValue(self.settings.value("story/retryCount", 3, type=int))
        # Preserve explicit choices from older versions that only stored "adapt".
        self.same.setChecked(self.settings.value("story/same", not self.settings.contains("story/adapt"), type=bool))
        self.adapt.setChecked(not self.same.isChecked() and self.settings.value("story/adapt", False, type=bool))
        self.adapt.toggled.connect(lambda on: self.retry_changed(self.same, on))
        self.same.toggled.connect(lambda on: self.retry_changed(self.adapt, on))
        self.retry_count.valueChanged.connect(lambda n: self.settings.setValue("story/retryCount", n))
        retries.addWidget(self.adapt)
        retries.addSpacing(18)
        retries.addWidget(self.same)
        retries.addWidget(self.retry_count)
        retries.addStretch()
        self.guidance = label(tone="muted", wrap=True)
        config.addWidget(self.guidance)
        self.status = label("可从大厅、普通或困难章节页、当前新关卡开始。" if READY else "主线识别资源不完整，已关闭自动点击。",
                            tone="mint" if READY else "amber", wrap=True)
        config.addWidget(self.status)

        content = QHBoxLayout()
        content.setSpacing(14)
        root.addLayout(content, 1)
        preview = panel()
        content.addWidget(preview, 3)
        left = layout_for(preview, margins=(17, 15, 17, 17), gap=10)
        head = QHBoxLayout()
        left.addLayout(head)
        head.addWidget(label("最近画面", size=17, bold=True))
        head.addStretch()
        self.preview = button("只读识别", lambda: self.launch("preview"), glyph="image")
        head.addWidget(self.preview)
        self.image = label("只读识别会显示预计操作，不会点击。", tone="dim", wrap=True)
        self.image.setMinimumSize(1, 1)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setStyleSheet("background:#12171e;border-radius:9px;")
        left.addWidget(self.image, 1)
        self.engine = label(tone="dim", size=12)
        left.addWidget(self.engine)
        activity = panel()
        content.addWidget(activity, 2)
        right = layout_for(activity, margins=(17, 17, 17, 17), gap=14)
        right.addWidget(label("运行记录", size=17, bold=True))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setPlaceholderText("选择录像后，可在这里查看检查进度。")
        right.addWidget(self.log)
        self.background.toggled.connect(self.mode_changed)
        self.mode_changed(self.background.isChecked())
        self.set_busy(False)

    def formations(self):
        from .campaign_dialog import CampaignDialog
        CampaignDialog(self).exec()

    def mode_changed(self, background):
        self.settings.setValue("story/background", background)
        self.navigate.setVisible(background)
        self.engine.setText("MaaFramework    /    " + ("后台窗口" if background else "前台窗口"))
        self.guidance.setText(
            "请先开启自动战斗。窗口可以被遮挡，请勿最小化。后台点击失败会停止，不切换到前台。F8 停止。"
            if background else "使用现有满编队伍，自动跳过剧情。请先开启游戏内自动战斗，保持前台。按 F8 停止助手。")

    def retry_changed(self, other, checked):
        if checked:
            other.setChecked(False)
        self.settings.setValue("story/adapt", self.adapt.isChecked())
        self.settings.setValue("story/same", self.same.isChecked())
        self.retry_count.setEnabled(self.same.isChecked() and not self.busy)

    def set_busy(self, busy):
        self.busy = busy
        self.start.setEnabled(READY and not busy)
        self.start.setVisible(not busy)
        self.cancel.setVisible(busy)
        self.cancel.setEnabled(busy)
        self.retry_count.setEnabled(self.same.isChecked() and not busy)
        for widget in (self.review, self.preview, self.item, self.background, self.navigate, self.adapt, self.same):
            widget.setEnabled(not busy)

    def open_folder(self):
        self.folder.mkdir(exist_ok=True, parents=True)
        os.startfile(self.folder)

    def import_file(self):
        if not self.busy:
            file, _ = QFileDialog.getOpenFileName(self, "检查主线录像", str(ROOT), "录像 (*.mp4 *.mkv *.mov *.avi)")
            if file:
                self.launch("review", file)

    def launch(self, mode, file=None):
        if self.busy or (mode == "run" and not READY):
            return
        self.folder = ROOT / "automation-runs" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        try:
            self.folder.mkdir(parents=True)
        except OSError as e:
            self.status.setText(str(e))
            return
        args = ["-X", "utf8", "-u", "-m", "etheria_tool.automation.worker", mode, str(self.folder)]
        if file:
            args.extend(["--video", str(file)])
        if self.background.isChecked() and mode != "review":
            args.append("--background")
        if self.item.isChecked() and mode in ("run", "review"):
            args.append("--allow-item")
        if mode == "run" and self.adapt.isChecked():
            args.append("--adapt")
        elif mode == "run" and self.same.isChecked():
            args.extend(["--same-retries", str(self.retry_count.value())])
        self.set_busy(True)
        self.watchdog.start()
        self.image.setText("正在检查…")
        self.log.clear()
        self.status.setText("正在启动…")
        self.process.start(sys.executable, args)

    def output(self):
        while self.process.canReadLine():
            line = bytes(self.process.readLine()).decode("utf8", "replace").rstrip()
            if line == "ETHERIA_PING":
                self.watchdog.start()
            if line.startswith("ETHERIA "):
                message = json.loads(line[8:])
                self.status.setText(message)
                self.log.appendPlainText(message)

    def errors(self):
        data = bytes(self.process.readAllStandardError())
        if data:
            with (self.folder / "worker.log").open("ab") as f:
                f.write(data)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.watchdog.stop()
            self.set_busy(False)
            self.status.setText(self.process.errorString())

    def finished(self, code, status):
        self.kill_timer.stop()
        self.output()
        timed_out = not self.watchdog.isActive()
        self.watchdog.stop()
        self.errors()
        self.set_busy(False)
        if (self.folder / "stop").exists():
            self.status.setText("已停止")
        elif timed_out:
            self.status.setText("主线进程 30 秒未响应，已终止。")
        elif status == QProcess.ExitStatus.CrashExit or (code and not self.log.toPlainText()):
            self.status.setText("主线进程异常退出，请查看运行记录。")
        images = [self.folder / name for name in ("ending.png", "stopped.png", "arrival.png", "preview.png", "last.jpg", "timeline-001.jpg")]
        images += sorted(self.folder.glob("step-*.jpg"), reverse=True)
        path = next((p for p in images if p.is_file()), None)
        if path:
            self.image.setPixmap(QPixmap(str(path)).scaled(self.image.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                           Qt.TransformationMode.SmoothTransformation))
        else:
            self.image.setText("没有可显示的画面")

    def request_stop(self):
        if self.busy:
            self.cancel.setEnabled(False)
            self.kill_timer.start()
            (self.folder / "stop").touch()

    def shutdown(self):
        if self.busy:
            self.request_stop()
            if not self.process.waitForFinished(1500):
                self.process.kill()
                self.process.waitForFinished(1000)
