"""Views and shared controls for the desktop workspace."""

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QComboBox, QDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from battle_data import HEROES
from battle_sim import MATRIX, SHELLS
from .model import FIELDS, ROW_KEYS, SLOTS, Team, today
from .prediction import champion_note, row_rate, table_row


MINT = "#a0e8be"
INK = "#e8ebf1"
MUTED = "#a7b1c2"
AMBER = "#efc88f"

# Icon paths use a 24-point square. Each tuple is one pen stroke.
ICONS = {
    "mark": [[(5, 9), (12, 4), (19, 9), (19, 15), (12, 20), (5, 15), (5, 9)],
             [(5, 9), (12, 14), (19, 9)], [(12, 14), (12, 20)]],
    "bracket": [[(4, 4), (9, 4), (9, 16), (4, 16)], [(9, 10), (20, 10)], [(15, 7), (20, 7), (20, 13), (15, 13)]],
    "folder": [[(3, 6), (9, 6), (11, 8), (21, 8), (21, 19), (3, 19), (3, 6)]],
    "play": [[(8, 5), (19, 12), (8, 19), (8, 5)]],
    "stop": [[(7, 7), (17, 7), (17, 17), (7, 17), (7, 7)]],
    "chart": [[(4, 4), (4, 20), (21, 20)], [(7, 15), (11, 11), (15, 13), (20, 7)]],
    "trophy": [[(7, 4), (17, 4), (17, 10), (15, 14), (9, 14), (7, 10), (7, 4)],
               [(7, 7), (4, 7), (4, 10), (8, 12)], [(17, 7), (20, 7), (20, 10), (16, 12)],
               [(12, 14), (12, 20)], [(8, 20), (16, 20)]],
    "document": [[(6, 3), (14, 3), (18, 7), (18, 21), (6, 21), (6, 3)], [(9, 12), (15, 12)], [(9, 16), (15, 16)]],
    "arrow": [[(6, 12), (18, 12)], [(13, 7), (18, 12), (13, 17)]],
    "check": [[(5, 12), (10, 17), (19, 7)]],
    "copy": [[(8, 8), (20, 8), (20, 20), (8, 20), (8, 8)], [(16, 4), (4, 4), (4, 16)]],
    "image": [[(3, 5), (21, 5), (21, 19), (3, 19), (3, 5)],
              [(4, 16), (9, 11), (13, 15), (16, 12), (20, 16)], [(15, 8), (16, 8)]],
}


def icon(name, color=MUTED, size=18):
    bitmap = QPixmap(size * 2, size * 2)
    bitmap.setDevicePixelRatio(2)
    bitmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(bitmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    for stroke in ICONS[name]:
        painter.drawPolyline(QPolygonF([QPointF(*point) for point in stroke]))
    painter.end()
    return QIcon(bitmap)


def label(text="", *, tone="", size=None, bold=False, wrap=False):
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(wrap)
    if tone:
        result.setProperty("tone", tone)
    if size or bold:
        font = QFont(result.font())
        if size:
            font.setPixelSize(size)
        if bold:
            font.setWeight(QFont.Weight.DemiBold)
        result.setFont(font)
    return result


def button(text, callback=None, *, role="", glyph=None, active=False):
    result = QPushButton(text)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.setProperty("role", role)
    if glyph:
        result.setIcon(icon(glyph, "#173323" if role == "primary" else "#a7b7cb"))
        result.setIconSize(QSize(17, 17))
    if active:
        result.setCheckable(True)
    if callback:
        result.clicked.connect(lambda checked=False: callback())
    return result


def panel(name="card"):
    result = QFrame()
    result.setObjectName(name)
    return result


def layout_for(widget, *, horizontal=False, margins=(0, 0, 0, 0), gap=8):
    result = QHBoxLayout(widget) if horizontal else QVBoxLayout(widget)
    result.setContentsMargins(*margins)
    result.setSpacing(gap)
    return result


def symbol(name, *, tone=MINT, size=20):
    result = QLabel()
    result.setFixedSize(size, size)
    result.setPixmap(icon(name, tone, size).pixmap(QSize(size, size), 2.0))
    return result


def set_style(widget, prop, value):
    widget.setProperty(prop, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def segmented(names, callback, *, role="tab"):
    host = QWidget()
    row = layout_for(host, horizontal=True, gap=3)
    group = QButtonGroup(host)
    for index, name in enumerate(names):
        item = button(name, role=role, active=True)
        group.addButton(item, index)
        row.addWidget(item)
    group.button(0).setChecked(True)
    group.idClicked.connect(callback)
    return host, group


def table(headers, widths, stretch, *, row_height=42):
    result = QTableWidget(0, len(headers))
    result.setHorizontalHeaderLabels(headers)
    result.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    result.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    result.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    result.setAlternatingRowColors(True)
    result.setShowGrid(False)
    result.setWordWrap(False)
    result.verticalHeader().setVisible(False)
    result.verticalHeader().setDefaultSectionSize(row_height)
    header = result.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
    header.setMinimumSectionSize(64)
    for col, width in enumerate(widths):
        header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch if col in stretch
                                    else QHeaderView.ResizeMode.Interactive)
        if col not in stretch:
            result.setColumnWidth(col, width)
    return result


def populate(table_widget, rows, tones=None):
    table_widget.clearContents()
    table_widget.setRowCount(len(rows))
    for row, fields in enumerate(rows):
        for col, text in enumerate(fields):
            item = QTableWidgetItem(str(text))
            item.setToolTip(str(text))
            tone = tones(row, col) if tones else None
            if tone:
                item.setForeground(QColor(tone))
            table_widget.setItem(row, col, item)


class HistoryView(QWidget):
    """Daily records inside the Champion Prophet workspace."""

    def __init__(self, open_record):
        super().__init__()
        self.open_record = open_record
        self.records = []
        self.busy = False
        content = layout_for(self)
        section = panel("tableCard")
        content.addWidget(section, 1)
        body = layout_for(section, margins=(1, 1, 1, 1), gap=0)
        header = QWidget()
        toolbar = layout_for(header, horizontal=True, margins=(15, 10, 13, 10), gap=9)
        toolbar.addWidget(label("每日记录", size=17, bold=True))
        self.total = label(tone="tag", size=12)
        toolbar.addWidget(self.total)
        toolbar.addStretch()
        body.addWidget(header)

        self.entries = table(("日期", "赛段", "状态", "冠军 / 夺冠倾向", "更新时间"),
                             (138, 190, 136, 180, 112), (1, 3), row_height=45)
        self.entries.setAccessibleName("每日预测历史")
        self.entries.cellDoubleClicked.connect(lambda *_: self.open_selected())
        self.entries.itemSelectionChanged.connect(self.update_actions)
        body.addWidget(self.entries, 1)

        footer = QWidget()
        controls = layout_for(footer, horizontal=True, margins=(14, 9, 12, 9), gap=8)
        self.hint = label(tone="muted", wrap=True)
        controls.addWidget(self.hint, 1)
        self.draft_button = button("打开待分析阵容", lambda: self.open_selected(draft=True),
                                   role="quiet", glyph="folder")
        controls.addWidget(self.draft_button)
        self.open_button = button("查看预测", self.open_selected, role="primary", glyph="arrow")
        controls.addWidget(self.open_button)
        body.addWidget(footer)
        self.update_actions()

    def selected(self):
        row = self.entries.currentRow()
        return self.records[row] if 0 <= row < len(self.records) else None

    def render(self, records, *, active_date=None, busy=False):
        self.records = records
        self.busy = busy
        self.total.setText(f"{len(records)} 天")
        today_date = today()
        self.entries.clearSelection()
        self.entries.setCurrentCell(-1, -1)
        rows = []
        for record in records:
            when = record.date + (" · 今天" if record.date == today_date else "")
            stage = record.stage.removeprefix("当前进行中").strip("：: ")
            rows.append((when, stage, record.status, record.leader or "—", record.time))
        populate(self.entries, rows, lambda row, col: MUTED if col == 4 else
                 (AMBER if records[row].pending else MINT) if col == 2 else None)
        if rows:
            selected_row = next((i for i, record in enumerate(records) if record.date == active_date), 0)
            self.entries.selectRow(selected_row)
        self.update_actions()

    def update_actions(self):
        record = self.selected()
        self.open_button.setEnabled(record is not None and not self.busy)
        self.open_button.setText("查看预测" if not record or record.result else "打开阵容")
        self.draft_button.setVisible(bool(record and record.result and record.pending))
        self.draft_button.setEnabled(not self.busy)
        if self.busy:
            text = "任务完成后会更新对应日期。"
        elif not record:
            text = "保存阵容或预测后，这里会显示对应日期。"
        elif record.result and record.pending:
            text = "当天有待分析的阵容。"
        else:
            text = ""
        self.hint.setText(text)

    def open_selected(self, draft=False):
        record = self.selected()
        if record and not self.busy:
            path = record.draft if draft else record.result or record.draft
            if path:
                self.open_record(path)


class PredictionView(QWidget):
    def __init__(self, show_sample, export_image):
        super().__init__()
        root = layout_for(self, gap=15)
        self.summary = None
        self.visible_rows = []
        self.filter_index = 0
        self.spotlight = QWidget()
        root.addWidget(self.spotlight)
        cards = layout_for(self.spotlight, horizontal=True, gap=14)
        champion = panel("championCard")
        cards.addWidget(champion, 54)
        top = layout_for(champion, margins=(18, 15, 18, 15), gap=5)
        heading = QHBoxLayout()
        heading.setSpacing(8)
        heading.addWidget(symbol("trophy", size=19))
        self.champion_label = label("冠军预测", tone="mint", bold=True)
        heading.addWidget(self.champion_label)
        heading.addStretch()
        top.addLayout(heading)
        info = QHBoxLayout()
        self.favorite = label("等待读取阵容", size=32, bold=True)
        self.favorite.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.favorite_rate = label("", tone="mint", size=32, bold=True)
        info.addWidget(self.favorite, 1)
        info.addWidget(self.favorite_rate)
        top.addLayout(info)
        self.champion_note = label("读取今日的八支队伍后，计算整张签表。", tone="muted")
        top.addWidget(self.champion_note)
        top.addStretch(1)

        priorities = panel()
        cards.addWidget(priorities, 46)
        side = layout_for(priorities, margins=(18, 15, 18, 12), gap=6)
        header = QHBoxLayout()
        header.addWidget(symbol("chart", size=19))
        self.pick_heading = label("单场优先", bold=True)
        header.addWidget(self.pick_heading)
        header.addStretch()
        side.addLayout(header)
        self.pick_empty = label("等待读取当前可竞猜的对阵", tone="muted", wrap=True)
        side.addWidget(self.pick_empty, 1)
        self.pick_widgets = []
        for _ in range(2):
            block = QWidget()
            row = layout_for(block, horizontal=True, gap=10)
            names = QWidget()
            row.addWidget(names, 1)
            levels = layout_for(names, gap=1)
            choice = label(size=16, bold=True)
            versus = label(tone="muted", size=12)
            levels.addWidget(choice)
            levels.addWidget(versus)
            rate = label(tone="mint", size=22, bold=True)
            row.addWidget(rate)
            side.addWidget(block)
            block.hide()
            self.pick_widgets.append((block, choice, versus, rate))
        self.spotlight.setMinimumHeight(149)

        results = panel("tableCard")
        root.addWidget(results, 1)
        section = layout_for(results, margins=(1, 1, 1, 1), gap=0)
        toolbar = QWidget()
        section.addWidget(toolbar)
        tools = layout_for(toolbar, horizontal=True, margins=(15, 9, 13, 9), gap=8)
        tools.addWidget(label("对局预测", size=17, bold=True))
        tools.addStretch()
        filters, self.filters = segmented(("全部", "八强", "半决赛", "决赛"), self.set_filter, role="filter")
        tools.addWidget(filters)
        body = QStackedWidget()
        section.addWidget(body, 1)
        self.body = body
        self.results = table(("阶段", "对阵", "推荐 / 结果", "基准模拟", "对阵状态"),
                             (105, 240, 152, 151, 120), (1,))
        self.results.itemSelectionChanged.connect(self.selection_changed)
        self.results.cellDoubleClicked.connect(lambda *_: self.open_selected())
        body.addWidget(self.results)
        empty = QWidget()
        placeholder = layout_for(empty, margins=(20, 18, 20, 18), gap=11)
        placeholder.addStretch()
        placeholder.addWidget(symbol("chart", tone="#8296ad", size=38), 0, Qt.AlignmentFlag.AlignHCenter)
        self.empty_title = label("还没有对局预测", size=19, bold=True)
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        placeholder.addWidget(self.empty_title)
        self.empty_note = label("打开游戏内「今日对阵图」，或打开已有的阵容文件。", tone="muted", wrap=True)
        self.empty_note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        placeholder.addWidget(self.empty_note)
        placeholder.addStretch()
        body.addWidget(empty)
        body.setCurrentIndex(1)
        footer = QWidget()
        section.addWidget(footer)
        bottom = layout_for(footer, horizontal=True, margins=(14, 7, 12, 8), gap=8)
        self.count = label("等待预测", tone="dim", size=12)
        bottom.addWidget(self.count)
        bottom.addStretch()
        self.sample = button("查看逐手样本", self.open_selected, role="quiet", glyph="document")
        self.sample.setEnabled(False)
        bottom.addWidget(self.sample)
        self.export = button("导出预测图", export_image, glyph="image")
        self.export.setEnabled(False)
        bottom.addWidget(self.export)
        self.show_sample = show_sample
        self.render(None)

    def set_filter(self, index):
        self.filter_index = index
        self.render_matches()

    def selection_changed(self):
        self.sample.setEnabled(bool(self.selected_sample()))

    def selected_sample(self):
        row = self.results.currentRow()
        return self.visible_rows[row] if 0 <= row < len(self.visible_rows) and self.visible_rows[row].get(
            "representative") else None

    def open_selected(self):
        if row := self.selected_sample():
            self.show_sample(row)

    def render(self, summary):
        self.summary = summary
        self.spotlight.setVisible(bool(summary))
        self.filters.button(0).setChecked(True)
        self.filter_index = 0
        for block, *_ in self.pick_widgets:
            block.hide()
        self.pick_empty.show()
        self.favorite_rate.clear()
        self.pick_heading.setText("单场优先 · 按最低胜率" if summary and summary.get("model_champions") else "单场优先")
        if not summary:
            self.champion_label.setText("冠军预测")
            self.favorite.setText("等待读取阵容")
            self.champion_note.setText("读取今日的八支队伍后，计算整张签表。")
            self.pick_empty.setText("等待读取当前可竞猜的对阵")
        elif summary.get("champion"):
            self.champion_label.setText("实战冠军")
            self.favorite.setText(summary["champion"])
            final = next((row for row in summary["rows"] if row["label"] == "决赛" and row["actual"]), None)
            self.champion_note.setText(f"决赛  ·  {final['first']} vs {final['second']}" if final else "本轮已结算")
            self.pick_empty.setText("本轮已结算。可以查看各场的模拟和逐手样本。")
            if final:
                self.pick_heading.setText("决赛模拟")
                self.pick_empty.hide()
                block, name, note, rate = self.pick_widgets[0]
                name.setText(final["primary"] or "模拟平手")
                note.setText("多模型" if summary.get("model_champions") else "基准模拟")
                rate.setText(row_rate(final, summary["base_runs"]))
                block.show()
        else:
            ranked = summary["ranked"][0]
            initial = "冠军竞猜" in summary.get("stage", "")
            self.champion_label.setText("赛前冠军" if initial else "当前夺冠倾向")
            self.favorite.setText(ranked[0])
            self.favorite_rate.setText(f"{ranked[1]:.1%}")
            self.champion_note.setText(champion_note(summary))
            picks = summary.get("picks", [])
            self.pick_empty.setText("等待当前对阵确定")
            self.pick_empty.setVisible(not picks)
            for (block, name, matchup, rate), pick in zip(self.pick_widgets, picks):
                name.setText(pick["pick"])
                opponent = pick["second"] if pick["pick"] == pick["first"] else pick["first"]
                tag = "有分歧" if pick.get("disagreement") else pick["label"]
                matchup.setText(f"{tag}  ·  对阵 {opponent}")
                rate.setText(row_rate(pick, summary["base_runs"]))
                block.show()
        self.render_matches()

    def render_matches(self):
        summary = self.summary
        filters = (None, "八强", "半决赛", "决赛")
        stage = filters[self.filter_index]
        rows = summary["rows"] if summary else []
        multi = bool(summary and summary.get("model_champions"))
        self.results.horizontalHeaderItem(3).setText("多模型 · 胜率" if multi else "基准模拟")
        self.visible_rows = [r for r in rows if not stage or r["label"] == stage
                             or stage == "半决赛" and r["label"] in ("左半决赛", "右半决赛")]
        self.results.clearSelection()
        self.results.setCurrentCell(-1, -1)
        for choice in self.filters.buttons():
            choice.setEnabled(bool(summary))
        if self.visible_rows:
            def tone(row, col):
                if col == 2:
                    value = self.visible_rows[row]
                    if value.get("disagreement") and not value["actual"]:
                        return AMBER
                    return MINT if value["actual"] or value["pick"] else AMBER
                return MUTED if col in (0, 3, 4) else None

            populate(self.results, [table_row(row, summary) for row in self.visible_rows], tone)
            self.body.setCurrentIndex(0)
            count = f"{len(self.visible_rows)} 场对局   ·   每组 {summary['base_runs']} 局基准"
            if multi:
                count = f"{len(self.visible_rows)} 场 · 每组最多 {summary['base_runs']} 局 · 悬停胜率看分项"
                for i, row in enumerate(self.visible_rows):
                    details = [f"{row['primary'] or row['first']} · {row['sample_count']} 局",
                               *(f"{k}  {v:.1%}" for k, v in row["model_rates"].items()),
                               f"未决 {row['unresolved_rate']:.1%} · 未相遇的模型不参与",
                               "模拟全胜也可能预测错误"]
                    self.results.item(i, 3).setToolTip("\n".join(details))
            self.count.setText(count)
        else:
            self.empty_title.setText("这个阶段暂无对局" if summary else "还没有对局预测")
            self.empty_note.setText("试试切换到「全部」。" if summary else "打开游戏内「今日对阵图」，或打开已有的阵容文件。")
            self.body.setCurrentIndex(1)
            self.count.setText("0 场对局" if summary else "等待预测")
        self.selection_changed()


class ImagePreview(QWidget):
    def __init__(self, image=None, text="此记录没有队伍截图", *, crop_panel=False):
        super().__init__()
        self.image = QPixmap(str(image)) if image else QPixmap()
        if crop_panel and not self.image.isNull():
            width, height = self.image.width(), self.image.height()
            self.image = self.image.copy(round(width * .10), round(height * .12),
                                         round(width * .80), round(height * .77))
        self.text = text
        self.setMinimumSize(190, 140)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.image.isNull():
            painter.setPen(QColor(MUTED))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.text)
        else:
            factor = min(area.width() / self.image.width(), area.height() / self.image.height())
            width, height = factor * self.image.width(), factor * self.image.height()
            dest = QRectF(area.center().x() - width / 2, area.center().y() - height / 2, width, height)
            painter.drawPixmap(dest, self.image, QRectF(self.image.rect()))
        painter.end()


def evidence_path(folder, name):
    if not folder or not name or Path(name).name != name:
        return None
    path = Path(folder) / name
    return path if path.is_file() and path.suffix.lower() in (".png", ".jpg", ".jpeg") else None


class TeamEditor(QDialog):
    def __init__(self, parent, team, slot, folder):
        super().__init__(parent)
        self.setWindowTitle("校对阵容")
        self.resize(1050, 635)
        self.team = team
        self.result_team = None
        overview = layout_for(self, margins=(22, 20, 22, 18), gap=14)
        overview.addWidget(label(team.name or slot, size=27, bold=True))
        detail = (f"{slot}  ·  {len(team.review)} 项待校对" if team.review else f"{slot}  ·  核对角色面板与配装")
        overview.addWidget(label(detail, tone="amber" if team.review else "muted", wrap=True))
        columns = QHBoxLayout()
        columns.setSpacing(15)
        overview.addLayout(columns, 1)
        fields = panel()
        columns.addWidget(fields, 55)
        form = layout_for(fields, margins=(13, 12, 13, 12), gap=8)
        stack = QStackedWidget()
        row_tabs, _ = segmented(tuple(row.get("name") or f"角色 {i + 1}" for i, row in enumerate(team.rows)),
                                stack.setCurrentIndex)
        form.addWidget(row_tabs)
        form.addWidget(stack, 1)
        self.inputs = []
        for i, row in enumerate(team.rows, 1):
            page = QWidget()
            grid = QGridLayout(page)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(9)
            grid.setVerticalSpacing(6)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(3, 1)
            lookup = {}
            for n, key in enumerate(ROW_KEYS):
                col, line = n // 8 * 2, n % 8
                unit = " %" if key in ("crit", "crit_damage", "acc", "res") else ""
                field_label = label(FIELDS[key] + unit, tone="muted", size=12)
                grid.addWidget(field_label, line, col)
                if key in ("name", "shell", "matrix_a", "matrix_b"):
                    options = HEROES if key == "name" else SHELLS if key == "shell" else MATRIX
                    field = QComboBox()
                    field.setEditable(True)
                    field.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                    field.addItems(sorted(options))
                    field.setCurrentText(str(row.get(key, "")))
                    field.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                else:
                    field = QLineEdit(str(row.get(key, "")))
                    field.setMaximumWidth(124)
                field.setAccessibleName(FIELDS[key])
                code = f"角色 {i} · {FIELDS[key]}"
                issue = next((name for name in team.review if name.split("（", 1)[0] == code), None)
                if issue:
                    field.setProperty("review", True)
                    field.setToolTip(issue)
                field_label.setBuddy(field)
                grid.addWidget(field, line, col + 1)
                lookup[key] = field
            grid.setRowStretch(8, 1)
            self.inputs.append(lookup)
            stack.addWidget(page)
        if team.review:
            form.addWidget(label("带橙色边框的字段需要核对。", tone="amber", wrap=True))

        evidence = panel("imageCard")
        columns.addWidget(evidence, 45)
        source = layout_for(evidence, margins=(14, 13, 14, 13), gap=8)
        source.addWidget(label("读取时的游戏画面", size=16, bold=True))
        shot = evidence_path(folder, team.image)
        source.addWidget(ImagePreview(shot, crop_panel=True), 1)
        if shot:
            source.addWidget(button("放大截图", lambda: show_image(self, shot), role="quiet"))

        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(button("取消", self.reject, role="quiet"))
        footer.addWidget(button("保存校对", self.save, role="primary", glyph="check"))
        overview.addLayout(footer)

    def save(self):
        rows = [{key: (field.currentText() if isinstance(field, QComboBox) else field.text()).strip()
                 for key, field in fields.items()} for fields in self.inputs]
        verified = Team(self.team.name, rows, self.team.image)
        try:
            verified.loadouts()
        except ValueError as error:
            QMessageBox.warning(self, "请检查字段", str(error))
            return
        self.result_team = verified
        self.accept()


def show_image(parent, path):
    window = QDialog(parent)
    window.setWindowTitle("队伍截图")
    window.resize(1080, 660)
    layout = layout_for(window, margins=(12, 12, 12, 12))
    layout.addWidget(ImagePreview(path), 1)
    window.exec()


class BracketEditor(QDialog):
    def __init__(self, parent, session, screenshot=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle("修正签表与晋级")
        self.resize(660, 540)
        outer = layout_for(self, margins=(22, 19, 22, 19), gap=12)
        outer.addWidget(label("修正签表与晋级", size=24, bold=True))
        outer.addWidget(label("选择已晋级的队伍。未结束的场次留空。", tone="muted"))
        body = panel()
        outer.addWidget(body, 1)
        grid = QGridLayout(body)
        grid.setContentsMargins(13, 13, 13, 13)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        self.names, self.winners = [], []
        for row, (name, slot) in enumerate(zip(session.names, SLOTS)):
            field = QLineEdit(name)
            field.setAccessibleName(slot)
            self.names.append(field)
            grid.addWidget(label(slot, tone="muted"), row, 0)
            grid.addWidget(field, row, 1)
        winner_labels = ("左上晋级", "左下晋级", "右上晋级", "右下晋级", "左半决赛胜", "右半决赛胜", "冠军")
        for row, (name, slot) in enumerate(zip(session.advances, winner_labels)):
            field = QComboBox()
            field.setEditable(True)
            field.addItems(["", *[n for n in session.names if n]])
            field.setCurrentText(name)
            field.setAccessibleName(slot)
            self.winners.append(field)
            grid.addWidget(label(slot, tone="muted"), row, 2)
            grid.addWidget(field, row, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        controls = QHBoxLayout()
        if screenshot:
            controls.addWidget(button("查看对阵截图", lambda: show_image(self, screenshot), role="quiet"))
        controls.addStretch()
        controls.addWidget(button("取消", self.reject, role="quiet"))
        controls.addWidget(button("保存签表", self.save, role="primary", glyph="check"))
        outer.addLayout(controls)

    def save(self):
        names = [field.text().strip() for field in self.names]
        winners = [field.currentText().strip() for field in self.winners]
        if not all(names) or len(set(names)) != 8:
            QMessageBox.warning(self, "请检查队名", "签表需要八支不同的队伍。")
            return
        prior_names, prior_winners = self.session.names, self.session.advances
        for team, name in zip(self.session.teams, names):
            team.name = name
        self.session.advances = winners
        try:
            self.session.winner_map()
        except ValueError as error:
            for team, name in zip(self.session.teams, prior_names):
                team.name = name
            self.session.advances = prior_winners
            QMessageBox.warning(self, "请检查晋级结果", str(error))
            return
        self.session.bracket_review.clear()
        self.accept()


def damage_text(events):
    lines = ["仅列常规命中与启示录。入盾前数值已计分摊，实扣不含后续治疗，回复只计麟佑实际回血。"]
    for e in events:
        lines.append(f"\n{e['turn']:03} {e['source']} → {e['target']}  {e['kind']}" +
                     ("  暴击" if e["critical"] else ""))
        lines.append(f"格挡前 {e['scaled']:.0f}  麟佑挡 {e['blocked']:.0f}  浴血后 {e['after_bloodbath']:.0f}"
                     f"  入盾前 {e['incoming']:.0f}  实扣 {e['lost']:.0f}  回复 {e['healed']:.0f}")
    return "\n".join(lines)


def show_sample(parent, matchup):
    sample = matchup["representative"]
    dialog = QDialog(parent)
    dialog.setWindowTitle("逐手模拟样本")
    if sample.get("model"):
        dialog.setWindowTitle(f"逐手模拟样本 · {sample['model']}")
    dialog.resize(785, 630)
    outer = layout_for(dialog, margins=(22, 19, 22, 16), gap=12)
    outer.addWidget(label(f"{matchup['first']} vs {matchup['second']}", size=25, bold=True))
    outer.addWidget(label(f"{sample['winner']} 胜  ·  {sample['actions']} 手  ·  随机种子 {sample['seed']}",
                          tone="mint"))
    actions = "\n".join(sample["trace"])
    trace = QPlainTextEdit(actions)
    trace.setReadOnly(True)
    outer.addWidget(trace, 1)
    row = QHBoxLayout()
    if sample.get("damage") or sample.get("decisions"):
        tabs = QButtonGroup(dialog)
        pages = {"出手顺序": lambda: actions}
        if sample.get("damage"):
            pages["逐段伤害"] = lambda: damage_text(sample["damage"])
        if sample.get("decisions"):
            pages["技能与判定"] = lambda: "\n".join(["仅列模拟中的技能选择、目标和进入命中判定的效果。判定通过后仍可能被其他机制拦截。", *sample["decisions"]])
        for title, content in pages.items():
            tab = QPushButton(title)
            tab.setCheckable(True)
            tabs.addButton(tab)
            tab.setChecked(title == "出手顺序")
            tab.clicked.connect(lambda checked=False, show=content: trace.setPlainText(show()))
            row.addWidget(tab)
    row.addStretch()
    copy = button("复制样本", lambda: QApplication.clipboard().setText(trace.toPlainText()), glyph="copy")
    row.addWidget(copy)
    row.addWidget(button("关闭", dialog.accept, role="quiet"))
    outer.addLayout(row)
    dialog.exec()
