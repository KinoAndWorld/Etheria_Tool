"""Review a locally recorded match inside Champion Prophet."""
from threading import Event
import cv2
from PySide6.QtCore import Qt, QThread, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QAbstractItemView)

from battle_sim import TEAM_ORDER, load_roster
from .model import write_text
from PySide6.QtWidgets import QPlainTextEdit, QTabWidget
from .replay import read_names
from .replay_review import ROOT, analyze, compare, save, suggested_day


class Task(QThread):
    progress=Signal(str)
    done=Signal(object)
    failed=Signal(str)

    def __init__(self,parent,work):
        super().__init__(parent)
        self.stop=Event()
        self.work=work

    def run(self):
        try:
            result=self.work(self.progress.emit,self.stop.is_set)
            if self.stop.is_set():
                raise InterruptedError
            self.done.emit(result)
        except InterruptedError:
            self.failed.emit("已停止。")
        except Exception as exc:
            self.failed.emit(str(exc))


class ReplayDialog(QDialog):
    def __init__(self,parent,path):
        super().__init__(parent)
        self.path=path
        self.job=self.cap=self.data=None
        self.setWindowTitle("冠军预言家 · 录像复盘")
        self.resize(1140,720)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18)
        top=QHBoxLayout()
        layout.addLayout(top)
        days=sorted([p.name for p in (ROOT/"predictions").glob("????-??-??")
                     if (p/"simulation.json").is_file() and (p/"roster.md").is_file()], reverse=True)
        self.day=QComboBox()
        self.day.addItems(days)
        self.day.setCurrentText(suggested_day(path,days) or "")
        self.teams=[QComboBox(),QComboBox()]
        for combo in self.teams:
            combo.addItems(["",*TEAM_ORDER])
        for title,combo in zip(("阵容日期","蓝方","红方"),(self.day,*self.teams)):
            top.addWidget(QLabel(title))
            top.addWidget(combo)
        top.addStretch()
        self.start=QPushButton("分析录像")
        self.start.clicked.connect(self.start_scan)
        top.addWidget(self.start)
        self.inspect=QPushButton("开局与伤害对照")
        self.inspect.clicked.connect(self.inspect_opening)
        top.addWidget(self.inspect)
        self.cancel=QPushButton("停止")
        self.cancel.clicked.connect(self.stop_job)
        top.addWidget(self.cancel)
        self.info=QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        body=QHBoxLayout()
        layout.addLayout(body,1)
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(["秒","事件","角色","候选 / 校对"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for i,w in enumerate([72,60,108,116]):
            self.table.setColumnWidth(i,w)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.currentCellChanged.connect(self.show_row)
        body.addWidget(self.table,4)
        right=QVBoxLayout()
        body.addLayout(right,7)
        self.preview=QLabel(path.name)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(430,250)
        right.addWidget(self.preview,1)
        self.detail=QLabel()
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setFixedHeight(122)
        right.addWidget(self.detail)
        target_line=QHBoxLayout()
        target_line.addWidget(QLabel("主目标（选填）"))
        self.target=QComboBox()
        target_line.addWidget(self.target)
        target_line.addWidget(QLabel("丹弗里 S3 看镜棺，荼蘼 S3 看追击。"))
        target_line.addStretch()
        right.addLayout(target_line)
        self.note=QLabel("核对队名与阵容日期再开始。首次分析完成后，重新导入同一文件将打开已有记录。")
        self.note.setWordWrap(True)
        right.addWidget(self.note)
        self.tools=QWidget()
        buttons=QHBoxLayout(self.tools)
        buttons.setContentsMargins(0,0,0,0)
        self.value=QLineEdit()
        self.value.setMaximumWidth(94)
        for title,cb in (("前一帧",lambda:self.seek(-1)),("后一帧",lambda:self.seek(1))):
            btn=QPushButton(title)
            btn.clicked.connect(cb)
            buttons.addWidget(btn)
        buttons.addWidget(self.value)
        for title,cb in (("确认读数",lambda:self.edit(False)),("排除",lambda:self.edit(True)),
                         ("打开记录",lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.dest))))):
            btn=QPushButton(title)
            btn.clicked.connect(cb)
            buttons.addWidget(btn)
        right.addWidget(self.tools)
        self.tools.setEnabled(False)
        for combo in (self.day,*self.teams):
            combo.currentIndexChanged.connect(self.clear_record)
        hint=QLabel("技能根据冷却推断。S1? 表示未见新冷却。只识别蓝方冰冻图标与部分暴击红字。重叠数字请逐帧复核，校对不改预测。")
        hint.setWordWrap(True)
        right.addWidget(hint)
        self.launch("正在识别录像顶部的队名…",lambda send,stop:read_names(path),self.fill_names)

    def clear_record(self):
        if self.data:
            self.table.setRowCount(0)
            self.data=None
            self.preview.setText(self.path.name)
            self.detail.clear()
            self.note.clear()
            self.info.setText("阵容已切换，请重新分析。")
            self.tools.setEnabled(False)
            self.target.clear()
            self.target.setEnabled(False)
            self.inspect.setEnabled(False)

    def launch(self,msg,work,callback):
        self.info.setText(msg)
        self.start.setEnabled(False)
        self.inspect.setEnabled(False)
        self.target.setEnabled(False)
        self.cancel.setEnabled(True)
        for w in (self.day,*self.teams,self.tools,self.table):
            w.setEnabled(False)
        self.job=Task(self,work)
        self.job.progress.connect(self.info.setText)
        self.job.failed.connect(self.info.setText)
        self.job.done.connect(callback)
        self.job.finished.connect(self.idle)
        self.job.start()

    def idle(self):
        self.start.setEnabled(bool(self.day.count()))
        self.cancel.setEnabled(False)
        for w in (self.day,*self.teams,self.tools,self.table):
            w.setEnabled(True)
        self.tools.setEnabled(bool(self.data))
        self.inspect.setEnabled(bool(self.data))
        self.target.setEnabled(bool(self.data and self.target.count()>1))

    def stop_job(self):
        if self.job:
            self.job.stop.set()

    def reject(self):
        if self.job and self.job.isRunning():
            self.stop_job()
            return
        if self.cap:
            self.cap.release()
        super().reject()

    def fill_names(self,names):
        for combo,name in zip(self.teams,names):
            combo.setCurrentText(name)
        self.info.setText("请确认蓝红方和阵容日期。" if self.day.count() else "未找到有阵容截图的每日记录。")

    def start_scan(self):
        names=[combo.currentText() for combo in self.teams]
        if not all(names) or names[0]==names[1]:
            self.info.setText("请选择不同的蓝红队伍。")
            return
        folder=ROOT/"predictions"/self.day.currentText()
        self.launch("正在准备复盘…",lambda send,stop:analyze(self.path,folder,names,send,stop),self.loaded)

    def loaded(self,result):
        self.table.setRowCount(0)
        self.dest,self.data=result
        self.roster=load_roster(ROOT/"predictions"/self.data["date"]/"roster.md")
        if self.cap:
            self.cap.release()
        self.cap=cv2.VideoCapture(str(self.path))
        self.info.setText(self.data["comparison"])
        self.table.setRowCount(len(self.data["events"]))
        for i in range(self.table.rowCount()):
            self.fill(i)
        self.table.setCurrentCell(0,0)

    def inspect_opening(self):
        from p7.report import diagnose
        data=self.data
        folder=ROOT/"predictions"/data["date"]
        def work(send,stop):
            result=diagnose(folder,data["teams"],data["events"],send,stop)
            if not stop():
                write_text(self.dest/"开局对照.txt",result)
            return result
        self.launch("正在比较已确认的开局…",work,self.show_report)

    def show_report(self,text):
        self.info.setText(self.data["comparison"])
        dlg=QDialog(self)
        dlg.setWindowTitle("开局与伤害对照 · 已保存至复盘目录")
        dlg.resize(800,660)
        layout=QVBoxLayout(dlg)
        tabs=QTabWidget()
        layout.addWidget(tabs)
        summary,marker,detail=text.partition("\n逐段伤害 · ")
        for title,body in (("开局对照",summary),("逐段伤害",detail)):
            if body:
                box=QPlainTextEdit(body)
                box.setReadOnly(True)
                tabs.addTab(box,title)
        dlg.exec()

    def fill(self,i):
        e=self.data["events"][i]
        flag="排除" if e.get("ignore") else ("✓ " if e.get("verified") else "")+e["value"]
        name=(("蓝·","红·")[e["side"]] if "side" in e else "")+e["hero"]
        for j,text in enumerate((f"{e['time']:.2f}",e["kind"],name,flag)):
            self.table.setItem(i,j,QTableWidgetItem(text))

    def show_row(self,i,*_):
        if i<0 or not self.data:
            return
        e=self.data["events"][i]
        self.value.setText(e["value"])
        self.target.clear()
        self.target.addItem("未确认","")
        if e["kind"]=="行动":
            enemy=self.data["teams"][1-e["side"]]
            for unit in self.roster[enemy]:
                self.target.addItem(unit.name,unit.name)
            self.target.setCurrentIndex(max(0,self.target.findData(e.get("target",""))))
        self.target.setEnabled(e["kind"]=="行动" and not self.job.isRunning())
        self.index=round(e["frame"]*self.cap.get(cv2.CAP_PROP_FPS))
        self.seek(0)

    def seek(self,delta):
        self.index=max(0,min(int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))-1,self.index+delta))
        self.cap.set(cv2.CAP_PROP_POS_FRAMES,self.index)
        ok,x=self.cap.read()
        if not ok:
            self.preview.setText("该帧无法读取。")
            return
        e=self.data["events"][self.table.currentRow()]
        raw=f" · 原读数 {e['original']}" if "original" in e else ""
        self.note.setText(f"{self.index/self.cap.get(cv2.CAP_PROP_FPS):.2f} 秒 · {e['note']}{raw}")
        h,w=x.shape[:2]
        img=QImage(x.data,w,h,x.strides[0],QImage.Format.Format_BGR888)
        pm=QPixmap.fromImage(img)
        self.preview.setPixmap(pm.scaled(self.preview.size(),Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        if e["kind"]=="暴击":
            box=(e["x"]-70,e["y"]-64,206,100)
        elif e["kind"]=="状态":
            box=(20,30,295,210)
        else:
            box=(794,538,466,145)
        rect=tuple(round(val*scale) for val,scale in zip(box,(w/1280,h/720)*2))
        self.detail.setPixmap(pm.copy(*rect).scaled(self.detail.size(),Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation))

    def edit(self,ignore):
        i=self.table.currentRow()
        if i<0:
            return
        e=self.data["events"][i]
        value=self.value.text().strip().upper()
        if not ignore:
            if ((e["kind"]=="行动" and value not in ("S1","S2","S3"))
                or (e["kind"]=="暴击" and not (value.isdecimal() and 0<len(value)<=6))
                or (e["kind"]=="状态" and value!="冰冻")):
                self.info.setText("技能请填 S1、S2 或 S3，暴击填数字，冰冻图标误读请排除。")
                return
        data=dict(self.data,events=self.data["events"].copy())
        data["events"][i]=dict(e,verified=not ignore,ignore=ignore,value=e["value"] if ignore else value,
                               original=e.get("original",e["value"]),frame=self.index/self.cap.get(cv2.CAP_PROP_FPS))
        if e["kind"]=="行动":
            data["events"][i]["target"]=self.target.currentData() or ""
        def work(send,stop):
            if e["kind"]=="行动":
                data["comparison"]=compare(ROOT/"predictions"/data["date"],data["teams"],data["events"],stop)
            if not stop():
                save(self.dest,data)
            return data
        self.launch("正在保存校对…",work,self.edited)

    def edited(self,data):
        self.data=data
        self.fill(self.table.currentRow())
        self.show_row(self.table.currentRow())
        self.info.setText(data["comparison"])
