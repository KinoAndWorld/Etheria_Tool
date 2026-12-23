import json
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QVBoxLayout,
)
from .automation.campaign_db import CampaignDB, ROOT, stage_id
from .gui_views import button


class CampaignDialog(QDialog):
    def __init__(self, parent=None, db=None):
        super().__init__(parent)
        self.db = db or CampaignDB()
        self.databases = (self.db, self.db.hard_database())
        self.setWindowTitle("主线 · 关卡阵容")
        self.resize(840, 610)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(
            QLabel(
                "关卡阵容推荐    ·    指定阵容优先，其次同场通关阵容，最后同章最多补试一队"
            )
        )
        bar = QHBoxLayout()
        root.addLayout(bar)
        self.mode = QComboBox()
        self.mode.addItems(["普通", "困难"])
        bar.addWidget(self.mode)
        self.stage = QLineEdit()
        self.stage.setPlaceholderText("章-关-场次")
        self.stage.setMaximumWidth(135)
        self.team = QLineEdit()
        self.team.setPlaceholderText("输入四个角色名，用顿号或空格分隔")
        bar.addWidget(self.stage)
        bar.addWidget(self.team)
        bar.addWidget(button("保存阵容", self.add, role="primary"))
        bar.addWidget(button("停用所选", self.disable))
        self.info = QLabel()
        root.addWidget(self.info)
        self.plans = QListWidget()
        root.addWidget(self.plans, 2)
        actions = QHBoxLayout()
        root.addLayout(actions)
        actions.addWidget(QLabel("最近对局    ·    选择记录查看该关推荐"))
        actions.addStretch()
        for title, slot in (
            ("查看编队", lambda: self.open_image(True)),
            ("查看结果", lambda: self.open_image(False)),
            ("刷新", self.refresh),
        ):
            actions.addWidget(button(title, slot))
        self.records = QListWidget()
        root.addWidget(self.records, 3)
        self.records.currentRowChanged.connect(self.pick)
        self.stage.textChanged.connect(self.update_plans)
        self.mode.currentIndexChanged.connect(self.switch_mode)
        self.refresh()

    def switch_mode(self, index):
        self.db = self.databases[index]
        self.stage.clear()
        self.team.clear()
        self.refresh()

    def refresh(self):
        self.records.clear()
        self.rows = self.db.query(
            "SELECT * FROM attempts ORDER BY observed DESC,rowid DESC LIMIT 500"
        )
        for r in self.rows:
            fields = (
                r["observed"].replace("T", " "),
                self.mode.currentText() + " " + (r["stage"] or "未识别"),
                "战败" if r["result"] == "loss" else "胜利",
                "、".join(json.loads(r["team"])) if r["team"] else "未识别",
            )
            self.records.addItem("     ".join(fields))
        if self.rows:
            self.records.setCurrentRow(0)
        self.update_plans()

    def pick(self, i):
        if i >= 0:
            self.stage.setText(self.rows[i]["stage"] or "")

    def update_plans(self):
        self.items = []
        self.plans.clear()
        try:
            stage = stage_id(self.stage.text())
        except ValueError:
            self.info.setText("请输入完整场次，例如 14-5-05 指第 14 章第 5 关第 5 场。")
            return
        self.items = list(self.db.choices(stage))
        for i, (names, source) in enumerate(self.items):
            self.plans.addItem(f"{i + 1}    {source}    " + "、".join(names))
        self.info.setText(
            "每个组合只尝试一次。无法确认关卡或四人阵容时会停止。"
            if self.items
            else "本场暂无指定或通关阵容。战败后会查找同章最近通关的不同阵容，最多补试一次。"
        )

    def add(self):
        try:
            self.db.add(self.stage.text(), self.team.text())
        except ValueError as error:
            self.info.setText(str(error))
            return
        self.team.clear()
        self.update_plans()

    def disable(self):
        i = self.plans.currentRow()
        if 0 <= i < len(self.items):
            self.db.suppress(self.stage.text(), self.items[i][0])
            self.update_plans()

    def open_image(self, formation):
        i = self.records.currentRow()
        if not 0 <= i < len(self.rows):
            return
        r = self.rows[i]
        name = f"step-{r['action']:03}.jpg" if formation else r["evidence"]
        file = (ROOT / "automation-runs" / r["run"] / name).resolve()
        if (
            file.is_relative_to(ROOT / "automation-runs")
            and file.suffix in (".png", ".jpg")
            and file.is_file()
        ):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(file)))
        else:
            self.info.setText("未找到这次对局的截图。")
