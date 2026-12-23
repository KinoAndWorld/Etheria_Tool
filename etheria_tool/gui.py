"""Desktop shell and the Champion Prophet workflow."""

from dataclasses import dataclass
import os
from pathlib import Path
from queue import Empty, Queue
import re
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import strftime

from PySide6.QtCore import QLockFile, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QMainWindow, QMenu,
    QMessageBox, QPlainTextEdit, QProgressBar, QStackedWidget, QWidget,
)

from .gui_views import (
    AMBER, MINT, MUTED, BracketEditor, HistoryView, PredictionView, TeamEditor, button, evidence_path,
    icon, label, layout_for, panel, populate, segmented, set_style, show_image,
    show_sample, symbol, table,
)
from .daily import (
    copy_draft, day_folder, draft_folder, image_file, list_days, prediction_session, publish, read_json, restore_exports,
)
from .model import ROOT, RUNS, SLOTS, Session, today
from .prediction import RULE_VERSION, predict, saved_summary
from .story_page import StoryPage
from . import __version__
from .diagnostics import export_bundle


@dataclass(frozen=True)
class Feature:
    key: str
    title: str
    factory: object
    glyph: str = "bracket"


class Desktop(QMainWindow):
    def __init__(self, features):
        super().__init__()
        self.setWindowTitle("伊瑟助手")
        logo_icon = QIcon(str(ROOT / "launcher" / "assistant.ico"))
        self.setWindowIcon(logo_icon if not logo_icon.isNull() else icon("mark", MINT, 22))
        self.resize(1240, 790)
        self.setMinimumSize(980, 653)
        root = QWidget(objectName="workspace")
        self.setCentralWidget(root)
        row = layout_for(root, horizontal=True, gap=0)

        sidebar = panel("rail")
        sidebar.setFixedWidth(199)
        row.addWidget(sidebar)
        rail = layout_for(sidebar, margins=(15, 23, 15, 16), gap=9)
        brand = QWidget()
        logo = layout_for(brand, horizontal=True, margins=(5, 0, 0, 0), gap=9)
        logo.addWidget(symbol("mark", size=31))
        logo.addWidget(label("伊瑟助手", size=23, bold=True))
        logo.addStretch()
        rail.addWidget(brand)
        rail.addSpacing(20)
        rail.addWidget(label("工具", tone="dim", size=12))

        self.pages = QStackedWidget()
        row.addWidget(self.pages, 1)
        self.features = {}
        self.nav = QButtonGroup(sidebar)
        for i, feature in enumerate(features):
            page = feature.factory()
            self.pages.addWidget(page)
            self.features[feature.key] = page
            tab = button(feature.title, role="nav", glyph=feature.glyph, active=True)
            rail.addWidget(tab)
            self.nav.addButton(tab, i)
        self.nav.button(0).setChecked(True)
        self.nav.idClicked.connect(self.switch_tool)
        rail.addStretch()
        self.export_logs = button("导出日志", self.export_diagnostics, glyph="document", role="quiet")
        rail.addWidget(self.export_logs)
        rail.addWidget(label(f"伊瑟助手  v{__version__}", size=12, tone="dim"))
        self.open_shortcut = QShortcut(QKeySequence.StandardKey.Open, self)
        self.open_shortcut.activated.connect(self.open_current)

    def export_diagnostics(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("导出日志")
        dialog.setMinimumWidth(490)
        body = layout_for(dialog, margins=(24, 22, 24, 22), gap=12)
        body.addWidget(label("导出诊断包", size=21, bold=True))
        body.addWidget(label("包含版本、运行选项、界面日志与主线日志。仅保存到本机。", tone="muted"))
        count = QComboBox()
        for n in (1, 3, 5):
            count.addItem(f"最近 {n} 次主线任务", n)
        count.setCurrentIndex(1)
        body.addWidget(count)
        notes = QPlainTextEdit()
        notes.setMaximumHeight(88)
        notes.setPlaceholderText("可选 · 当时在哪一关，出现了什么问题？")
        body.addWidget(notes)
        shots = QCheckBox("附带现场截图（每次任务最多 3 张）")
        body.addWidget(shots)
        body.addWidget(label("不包含战绩数据库、录像和预测文件。截图可能显示昵称或账号，请在分享前检查。", tone="dim", wrap=True))
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("取消", dialog.reject, role="quiet"))
        actions.addWidget(button("保存 ZIP", dialog.accept, role="primary"))
        body.addLayout(actions)
        if not dialog.exec():
            return
        name = str(Path.home() / strftime("伊瑟助手-日志-%Y%m%d-%H%M%S.zip"))
        path, _ = QFileDialog.getSaveFileName(self, "保存诊断包", name, "ZIP 文件 (*.zip)")
        if not path:
            return
        story = self.features["story"]
        try:
            export_bundle(Path(path), ROOT / "automation-runs", limit=count.currentData(),
                          images=shots.isChecked(), notes=notes.toPlainText(),
                          live={"自动主线":story.log.toPlainText(),
                                "冠军预言家":self.features["champion-prophet"].log.toPlainText()},
                          options={"background":story.background.isChecked(), "refill":story.item.isChecked(),
                                   "adapt":story.adapt.isChecked(), "running":story.busy,
                                   "same_retries":story.retry_count.value() if story.same.isChecked() else 0})
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "导出失败", str(error))
            return
        self.statusBar().showMessage("诊断包已保存到 " + path, 9000)
        os.startfile(str(Path(path).parent))

    def switch_tool(self, index):
        current = self.pages.currentIndex()
        if index != current and getattr(self.pages.currentWidget(), "busy", False):
            self.nav.button(current).setChecked(True)
            self.statusBar().showMessage("请先停止当前任务，再切换工具。", 3500)
            return
        self.pages.setCurrentIndex(index)

    def open_current(self):
        page = self.pages.currentWidget()
        if hasattr(page, "import_file"):
            page.import_file()

    def closeEvent(self, event):
        for page in self.features.values():
            if hasattr(page, "shutdown"):
                page.shutdown()
            if hasattr(page, "stop"):
                page.stop.set()
        super().closeEvent(event)


class ChampionPage(QWidget):
    def __init__(self):
        super().__init__()
        self.session = self.folder = self.summary = None
        self.result_bracket = None
        self.stop = Event()
        self.messages = Queue()
        self.busy = False
        self.status_mode = ""
        root = layout_for(self, margins=(25, 17, 24, 19), gap=11)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        root.addLayout(bar)
        identity = QWidget()
        title = layout_for(identity, gap=4)
        title.addWidget(label("冠军预言家", size=31, bold=True))
        self.context = label(tone="muted")
        title.addWidget(self.context)
        self.context.hide()
        bar.addWidget(identity, 1)
        self.open_file = button("打开文件", self.import_file, role="quiet", glyph="folder")
        bar.addWidget(self.open_file, 0, Qt.AlignmentFlag.AlignVCenter)
        self.more = button("更多")
        self.more.setAccessibleName("更多采集与分析操作")
        self.more.setMinimumWidth(80)
        menu = QMenu(self.more)
        self.resume_action = menu.addAction("继续上次采集", self.resume_capture)
        self.manual_action = menu.addAction("手动点队伍并读取", self.manual_capture)
        self.force_action = menu.addAction("强制重读游戏八队", lambda: self.live(force=True))
        self.recheck_action = menu.addAction("重读保存的截图", self.recheck)
        menu.addSeparator()
        self.ensemble_action = menu.addAction("多模型评估（实验）")
        self.ensemble_action.setCheckable(True)
        self.replay_action = menu.addAction("导入录像复盘…", self.review_video)
        menu.addSeparator()
        self.output_action = menu.addAction("打开当日文件夹", self.open_output)
        menu.addAction("查看运行日志", self.open_log)
        self.more.setMenu(menu)
        bar.addWidget(self.more, 0, Qt.AlignmentFlag.AlignVCenter)
        self.start = button("读取今日并预测", self.live, role="primary", glyph="play")
        self.start.setMinimumWidth(152)
        bar.addWidget(self.start, 0, Qt.AlignmentFlag.AlignVCenter)

        self.status_bar = panel("workStatus")
        root.addWidget(self.status_bar)
        status = layout_for(self.status_bar, horizontal=True, margins=(12, 8, 12, 8), gap=10)
        self.state_tag = label("", tone="tag", size=12, bold=True)
        status.addWidget(self.state_tag, 0, Qt.AlignmentFlag.AlignVCenter)
        self.state = label("", tone="muted", wrap=True)
        status.addWidget(self.state, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(103)
        self.progress.setAccessibleName("当前任务进度")
        status.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignVCenter)
        self.recover = button("改用手动点读", self.manual_capture, role="quiet", glyph="arrow")
        self.stop_button = button("停止", self.cancel_run, role="stop", glyph="stop")
        status.addWidget(self.recover)
        status.addWidget(self.stop_button)
        self.status_bar.hide()

        controls = QHBoxLayout()
        pages, self.tabs = segmented(("预测", "阵容", "历史记录"), self.select_tab)
        controls.addWidget(pages)
        controls.addStretch()
        self.version = label(RULE_VERSION, tone="dim", size=12)
        controls.addWidget(self.version)
        root.addLayout(controls)

        divider = panel("divider")
        root.addWidget(divider)
        self.body = QStackedWidget()
        root.addWidget(self.body, 1)
        self.prediction = PredictionView(lambda row: show_sample(self, row), self.export_prediction)
        self.body.addWidget(self.prediction)
        self.body.addWidget(self.make_roster())
        self.history = HistoryView(self.load_file)
        self.body.addWidget(self.history)
        self.log_window = self.make_log()
        self.timer = QTimer(self, interval=65)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.update_controls()

    def make_roster(self):
        view = panel("tableCard")
        body = layout_for(view, margins=(1, 1, 1, 1), gap=0)
        top = QWidget()
        body.addWidget(top)
        actions = layout_for(top, horizontal=True, margins=(14, 9, 13, 9), gap=8)
        actions.addWidget(label("八队阵容", size=17, bold=True))
        self.team_progress = label("", tone="tag", size=12)
        actions.addWidget(self.team_progress)
        actions.addStretch()
        self.bracket_button = button("修正签表", self.edit_bracket, role="quiet")
        actions.addWidget(self.bracket_button)
        self.analyze_button = button("分析阵容", self.analyze, glyph="chart")
        actions.addWidget(self.analyze_button)
        self.roster = table(("卡位", "队伍", "角色", "校对状态"), (110, 142, 295, 112), (2,), row_height=44)
        self.roster.setAccessibleName("八队阵容")
        self.roster.itemSelectionChanged.connect(self.roster_selection_changed)
        self.roster.cellDoubleClicked.connect(lambda *_: self.edit_team())
        body.addWidget(self.roster, 1)
        bottom = QWidget()
        body.addWidget(bottom)
        footer = layout_for(bottom, horizontal=True, margins=(14, 8, 11, 8), gap=8)
        self.roster_notice = label("读取游戏签表，或打开已有的阵容文件。", tone="muted", wrap=True)
        footer.addWidget(self.roster_notice, 1)
        self.image_button = button("查看截图", self.show_capture, role="quiet")
        self.edit_button = button("校对所选队伍", self.edit_team, glyph="check")
        footer.addWidget(self.image_button)
        footer.addWidget(self.edit_button)
        return view

    def make_log(self):
        view = QDialog(self)
        view.setWindowTitle("冠军预言家 · 运行日志")
        view.resize(780, 525)
        body = layout_for(view, margins=(16, 13, 16, 14), gap=8)
        actions = QHBoxLayout()
        actions.addWidget(label("运行日志", size=17, bold=True))
        actions.addStretch()
        self.copy_log = button("复制日志", lambda: QApplication.clipboard().setText(self.log.toPlainText()),
                               role="quiet", glyph="copy")
        actions.addWidget(self.copy_log)
        body.addLayout(actions)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(800)
        self.log.setPlaceholderText("采集、校对和模拟进度会记录在这里。")
        body.addWidget(self.log, 1)
        return view

    def open_log(self):
        self.log_window.show()
        self.log_window.raise_()
        self.log_window.activateWindow()

    def select_tab(self, index):
        self.body.setCurrentIndex(index)
        self.tabs.button(index).setChecked(True)
        viewing_history = self.body.currentWidget() is self.history
        self.version.setVisible(not viewing_history)
        if viewing_history:
            self.refresh_history()

    def refresh_history(self):
        if self.body.currentWidget() is self.history:
            selected = self.history.selected()
            day = self.session.date if self.session else (self.summary or {}).get("date")
            day = day or (selected.date if selected else today())
            self.history.render(list_days(), active_date=day, busy=self.busy)

    def update_controls(self):
        has_session = self.session is not None
        has_capture = has_session and self.session.observed_bracket and self.session.date == today()
        for widget in (self.open_file, self.start, self.manual_action, self.force_action, self.replay_action):
            widget.setEnabled(not self.busy)
        self.bracket_button.setEnabled(not self.busy and has_session)
        self.analyze_button.setEnabled(not self.busy and has_session)
        self.resume_action.setEnabled(not self.busy and has_capture)
        self.recheck_action.setEnabled(not self.busy and has_session)
        self.output_action.setEnabled(self.folder is not None)
        self.prediction.export.setEnabled(not self.busy and self.summary is not None and has_session)
        self.roster_selection_changed()

    def status(self, text, mode=None):
        self.log.appendPlainText(f"{strftime('%H:%M:%S')}  {text}")
        if mode:
            self.status_mode = mode
        if self.status_mode == "done":
            self.status_bar.hide()
            return
        self.status_bar.show()
        title = {"capture": "读取阵容", "analysis": "正在模拟", "stopping": "正在停止",
                 "review": "需要校对", "error": "操作暂停", "info": "已更新"}.get(self.status_mode, "进度")
        self.state_tag.setText(title)
        self.state.setText(text.splitlines()[0])
        self.state.setToolTip(text)
        stopped = self.status_mode in ("error", "review")
        set_style(self.status_bar, "attention", stopped)
        self.stop_button.setVisible(self.busy and not stopped)
        self.stop_button.setEnabled(not self.stop.is_set())
        self.progress.setVisible(self.busy and not stopped)
        self.recover.setVisible(self.status_mode == "error" and ("鼠标" in text or "手动点队伍" in text))
        if self.busy:
            if progress := re.match(r"^(\d+)/8", text):
                self.progress.setRange(0, 8)
                self.progress.setValue(int(progress[1]))
            else:
                self.progress.setRange(0, 0)

    def set_session(self, session, folder):
        self.session, self.folder = session, folder
        self.invalidate_prediction()
        self.status_bar.hide()
        self.render_roster()
        self.update_controls()

    def invalidate_prediction(self):
        self.summary = None
        self.result_bracket = None
        self.prediction.render(None)
        self.prediction.export.setEnabled(False)
        self.version.setText(RULE_VERSION)
        self.version.setToolTip("")
        set_style(self.version, "tone", "dim")
        if self.session:
            stage = self.session.stage or "阵容记录"
            self.context.setText(f"{self.session.date}  ·  {stage}")
        self.context.setVisible(self.session is not None)

    def live(self, force=False):
        if self.busy:
            return
        date = today()
        self.set_session(Session(date), draft_folder(date))
        self.select_tab(0)
        self.worker("force" if force else "live")

    def manual_capture(self):
        if self.busy:
            return
        if self.session and self.session.observed_bracket and self.session.date == today():
            self.invalidate_prediction()
            self.worker("resume-manual")
        else:
            date = today()
            self.set_session(Session(date), draft_folder(date))
            self.worker("manual")

    def resume_capture(self):
        if self.session and self.session.observed_bracket and self.session.date == today():
            self.invalidate_prediction()
            self.worker("resume")

    def recheck(self):
        if self.session:
            self.invalidate_prediction()
            self.worker("reread")

    def review_video(self):
        from .replay_dialog import ReplayDialog
        path, _ = QFileDialog.getOpenFileName(self, "选择对战录像", str(ROOT/"复盘"), "录像 (*.mp4 *.mkv *.mov *.avi)")
        if path:
            ReplayDialog(self, Path(path)).exec()

    def analyze(self):
        if self.session:
            self.worker("analyze")

    def cancel_run(self):
        self.stop.set()
        self.status("等待当前步骤停止。", "stopping")

    def worker(self, operation):
        if self.busy or self.session is None:
            return
        try:
            working = draft_folder(self.session.date)
            if self.folder != working:
                self.folder = copy_draft(self.session, self.folder)
        except (OSError, ValueError) as error:
            self.status(str(error), "error")
            return
        self.stop.clear()
        ensemble = self.ensemble_action.isChecked()
        self.busy = True
        self.refresh_history()
        self.recover.setEnabled(False)
        self.update_controls()
        session, folder = self.session, self.folder
        is_capture = operation != "analyze"
        if operation == "reread":
            self.status("正在重读已保存的阵容截图。", "capture")
        elif is_capture:
            self.status("正在准备采集。读取时请让游戏保持前台。", "capture")
        else:
            self.status("正在核对已读阵容。", "analysis")

        def send(text):
            self.messages.put(("progress", text))

        def run():
            try:
                if operation == "reread":
                    from .capture import reread
                    reread(session, folder, self.stop, send)
                elif is_capture:
                    from .capture import collect
                    collect(session, folder, self.stop, send, force=operation == "force",
                            resume=operation in ("resume", "resume-manual"),
                            manual=operation in ("manual", "resume-manual"))
                issues = session.problems()
                if issues:
                    self.messages.put(("review", "\n".join(issues)))
                else:
                    self.messages.put(("analysis", "阵容已确认，开始计算对局。"))
                    with TemporaryDirectory(prefix=".calculate-", dir=folder) as temp:
                        summary = predict(session, Path(temp), self.stop.is_set, send, ensemble=ensemble)
                        path = publish(session.date, session, folder, Path(temp), stopped=self.stop.is_set)
                    self.messages.put(("result", (summary, path)))
            except InterruptedError as error:
                self.messages.put(("cancelled", str(error)))
            except Exception as error:
                self.messages.put(("error", str(error) or type(error).__name__))
            finally:
                self.messages.put(("done", None))

        Thread(target=run, name="champion-prophet", daemon=True).start()

    def poll(self):
        while True:
            try:
                kind, value = self.messages.get_nowait()
            except Empty:
                break
            if kind == "progress" and not self.stop.is_set():
                self.status(value)
            elif kind == "analysis":
                self.render_roster()
                self.status(value, "analysis")
            elif kind == "review":
                if self.body.currentWidget() is not self.history:
                    self.select_tab(1)
                issue_count = len(value.splitlines())
                self.status(f"有 {issue_count} 项需要确认。请选择队伍校对。\n{value}", "review")
            elif kind == "error":
                if "签表队名" in value and self.session and self.session.bracket_review:
                    self.select_tab(1)
                self.status(value, "error")
            elif kind == "cancelled":
                self.status(value or "已停止。", "info")
            elif kind == "result":
                summary, path = value
                snapshot = read_json(path).get("daily_capture", {})
                self.result_bracket = image_file(path.parent, snapshot.get("bracket_image"))
                self.render_results(summary)
                self.status("预测完成，已更新所选日期的记录。", "done")
                if self.body.currentWidget() is not self.history:
                    self.select_tab(0)
            elif kind == "done":
                self.busy = False
                self.progress.hide()
                self.stop_button.hide()
                self.recover.setEnabled(True)
                self.render_roster()
                self.update_controls()
                self.refresh_history()

    def render_results(self, summary):
        self.summary = summary
        self.prediction.render(summary)
        stage = summary.get("stage", "") or "预测记录"
        stage = "已结算" if summary.get("champion") else stage.removeprefix("当前进行中")
        prefix = "历史  ·  " if summary["date"] != today() else ""
        self.context.setText(f"{prefix}{summary['date']}  ·  {stage}")
        self.context.show()
        audit = summary["audit"]
        state = audit["state"]
        if state == "review":
            self.version.setText("技改待核对 · 当前为试算")
            self.version.setToolTip("\n".join(item["url"] for item in audit["updates"]))
        elif state == "unverified":
            self.version.setText("公告未核验 · " + audit["version"].split(" · ")[0])
            self.version.setToolTip(audit["version"])
        else:
            self.version.setText(audit["version"])
            self.version.setToolTip(audit.get("source", ""))
        set_style(self.version, "tone", "amber" if state != "checked" else "dim")
        self.update_controls()

    def export_prediction(self):
        if self.busy or not self.summary or self.session is None:
            return
        from .prediction_image import export_image

        def pick_screenshot():
            file, _ = QFileDialog.getOpenFileName(self, "打开这场预测的游戏对阵图", str(self.folder or ROOT),
                                                 "截图 (*.png *.jpg *.jpeg *.webp)")
            return Path(file) if file else None

        source = self.result_bracket or pick_screenshot()
        if source is None:
            return
        date = self.summary["date"]
        daily = day_folder(date)
        folder = daily if daily.is_dir() else self.folder or ROOT
        destination, _ = QFileDialog.getSaveFileName(
            self, "导出预测图", str(folder / f"{date}-预测图.png"), "PNG 图片 (*.png)")
        if not destination:
            return
        destination = Path(destination)
        if destination.suffix and destination.suffix.lower() != ".png":
            QMessageBox.warning(self, "导出预测图", "请使用 .png 文件名。")
            return
        if not destination.suffix:
            destination = destination.with_suffix(".png")
            if destination.exists() and QMessageBox.question(
                    self, "替换预测图", f"替换已有的 {destination.name}？") != QMessageBox.StandardButton.Yes:
                return
        while source is not None:
            error = save_error = None
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                export_image(source, destination, self.summary, self.session)
            except ValueError as exc:
                error = str(exc)
            except OSError as exc:
                save_error = str(exc)
            finally:
                QApplication.restoreOverrideCursor()
            if save_error is not None:
                QMessageBox.warning(self, "无法保存预测图", save_error)
                return
            if error is None:
                self.status(f"预测图已保存到 {destination}", "info")
                confirm = QMessageBox(self)
                confirm.setWindowTitle("预测图已导出")
                confirm.setText(destination.name)
                open_image = confirm.addButton("打开图片", QMessageBox.ButtonRole.ActionRole)
                confirm.addButton("完成", QMessageBox.ButtonRole.AcceptRole)
                confirm.exec()
                if confirm.clickedButton() == open_image:
                    os.startfile(destination)
                return
            prompt = QMessageBox(self)
            prompt.setWindowTitle("无法导出预测图")
            prompt.setText(error)
            replace = prompt.addButton("选择其他截图", QMessageBox.ButtonRole.ActionRole)
            prompt.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            prompt.exec()
            if prompt.clickedButton() != replace:
                return
            source = pick_screenshot()

    def render_roster(self):
        data = []
        verified = 0
        if self.session:
            for slot, team in zip(SLOTS, self.session.teams):
                heroes = "、".join(row.get("name") for row in team.rows if row.get("name"))
                state = "待读取" if not heroes else "已核对"
                if team.review:
                    state = "待校对"
                elif heroes:
                    try:
                        team.loadouts()
                    except ValueError:
                        state = "待校对"
                if state == "已核对":
                    verified += 1
                data.append((slot, team.name or "等待识别", heroes or "—", state))
        selected = self.roster.currentRow()
        populate(self.roster, data, lambda row, col: (MINT if data[row][3] == "已核对" else AMBER)
                 if col == 3 else MUTED if col == 0 else None)
        self.team_progress.setText(f"{verified} / 8 队已核对")
        if 0 <= selected < len(data):
            self.roster.selectRow(selected)
        self.roster_selection_changed()

    def selected_team(self):
        row = self.roster.currentRow()
        if self.session and 0 <= row < len(self.session.teams) and not self.busy:
            return row, self.session.teams[row]
        return None

    def roster_selection_changed(self):
        selection = self.selected_team()
        self.edit_button.setEnabled(selection is not None)
        self.image_button.setEnabled(selection is not None and evidence_path(self.folder, selection[1].image) is not None)
        if selection and selection[1].review:
            team = selection[1]
            self.roster_notice.setText(f"{team.name or '该队伍'}有 {len(team.review)} 项待校对。")
            self.roster_notice.setToolTip("\n".join(team.review))
        elif self.session and self.session.bracket_review:
            self.roster_notice.setText("签表待确认，请使用「修正签表」。")
            self.roster_notice.setToolTip("\n".join(self.session.bracket_review))
        else:
            self.roster_notice.setText("双击队伍，可对照截图修改识别结果。" if self.session
                                       else "读取游戏签表，或打开已有的阵容文件。")
            self.roster_notice.setToolTip("")

    def show_capture(self):
        if selection := self.selected_team():
            if path := evidence_path(self.folder, selection[1].image):
                show_image(self, path)

    def edit_team(self):
        if selection := self.selected_team():
            index, team = selection
            dialog = TeamEditor(self, team, SLOTS[index], self.folder)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.session.teams[index] = dialog.result_team
                self.folder = copy_draft(self.session, self.folder)
                self.invalidate_prediction()
                self.render_roster()
                self.refresh_history()
                self.status(f"{team.name or SLOTS[index]}的阵容已保存。可重新分析。", "info")

    def edit_bracket(self):
        if self.session and not self.busy:
            screenshot = evidence_path(self.folder, self.session.bracket_image)
            if BracketEditor(self, self.session, screenshot).exec() == QDialog.DialogCode.Accepted:
                self.folder = copy_draft(self.session, self.folder)
                self.invalidate_prediction()
                self.render_roster()
                self.refresh_history()
                self.status("签表已保存。可重新分析。", "info")

    def open_output(self):
        if self.folder:
            daily = day_folder(self.session.date) if self.session else self.folder
            result = daily / "simulation.json"
            if result.is_file() and daily != self.folder:
                restore_exports(daily, read_json(result))
            os.startfile(daily if daily.is_dir() else self.folder)

    def import_file(self):
        if self.busy:
            return
        path, _ = QFileDialog.getOpenFileName(self, "打开阵容或预测记录", str(ROOT),
                                             "阵容与记录 (*.md *.json);;所有文件 (*)")
        if path:
            self.load_file(Path(path))

    def load_file(self, path, *, quiet=False):
        if self.busy:
            return False
        try:
            if path.suffix.lower() == ".md":
                session = Session.from_roster(path)
                folder = copy_draft(session, None)
                self.set_session(session, folder)
                self.status("阵容已打开。可校对或开始分析。", "info")
                self.select_tab(1)
            elif path.suffix.lower() == ".json":
                data = read_json(path)
                if "summary" in data or "results" in data:
                    if data.get("video_evidence", {}).get("new_daily_roster_verified") is False:
                        raise ValueError("这份预测对应的当天阵容未确认，请打开该日期的修正版。")
                    session = prediction_session(path, data)
                    summary = saved_summary(data, session)
                    self.set_session(session, path.parent)
                    self.result_bracket = image_file(path.parent, session.bracket_image) if session else None
                    self.render_results(summary)
                    self.select_tab(0)
                else:
                    self.set_session(Session.read(path), path.parent)
                    self.status("采集记录已打开。", "info")
                    self.select_tab(1)
            else:
                raise ValueError("请选择阵容 Markdown、采集记录或预测结果 JSON。")
        except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
            if not quiet:
                QMessageBox.warning(self, "打开文件", str(error))
            return False
        return True

    def open_recent(self):
        for record in list_days():
            if record.result and self.load_file(record.result, quiet=True):
                return
            if record.draft and self.load_file(record.draft, quiet=True):
                return


FEATURES = (Feature("story", "自动主线", StoryPage, "play"),
            Feature("champion-prophet", "冠军预言家", ChampionPage))


def configure_application(app):
    app.setApplicationName("伊瑟助手")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#171b22"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e8ebf1"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#171c25"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e8ebf1"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#252c38"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#e8ebf1"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#3b6251"))
    app.setPalette(palette)
    app.setStyleSheet(Path(__file__).with_name("desktop.qss").read_text(encoding="utf-8"))


def main():
    from .game_window import enable_dpi
    import ctypes

    enable_dpi()
    app = QApplication([])
    configure_application(app)
    RUNS.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(RUNS / ".desktop.lock"))
    if not lock.tryLock(0):
        QMessageBox.information(None, "伊瑟助手", "伊瑟助手已经打开，请切换到现有窗口。")
        return 0
    window = Desktop(FEATURES)
    window.features["champion-prophet"].open_recent()
    window.show()
    dark = ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(window.winId())), 20,
                                              ctypes.byref(dark), ctypes.sizeof(dark))
    try:
        return app.exec()
    finally:
        lock.unlock()
