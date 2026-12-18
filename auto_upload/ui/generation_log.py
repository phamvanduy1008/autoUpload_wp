"""Compact live Gemini events. No prompts, API responses or credentials."""
from time import monotonic

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QLabel, QHBoxLayout, QVBoxLayout,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView)
from auto_upload.catalogue_jobs import now
from auto_upload.ui.theme import colors, StatusBadge


class GenerationLog(QWidget):
    inspect_sku=Signal(str)
    capacity=300

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(116)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(4)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        title=QLabel("Nhật ký viết bài")
        title.setObjectName("logTitle")
        bar.addWidget(title)
        bar.addStretch()
        self.summary=QLabel("Chưa có lượt viết")
        self.summary.setObjectName("status")
        bar.addWidget(self.summary)
        self.table=t=QTableWidget(0,5)
        t.setItemDelegateForColumn(2,StatusBadge(t))
        layout.addWidget(t)
        t.setHorizontalHeaderLabels(["Thời gian","SKU","Trạng thái","Chi tiết","Đã chạy"])
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(29)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setStyleSheet("QTableWidget{font-size:12px} QHeaderView::section{padding:4px;font-size:11px}")
        for col,width in enumerate((100,130,118,240,76)):
            t.setColumnWidth(col,width)
        t.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
        t.cellDoubleClicked.connect(lambda row,_:self.inspect_sku.emit(t.item(row,1).text()))
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.started=None
        self.pending=self.done=self.errors=self.waiting=0

    def history(self,records):
        self.table.setRowCount(0)
        self.summary.setText("Nhật ký dự án hiện tại")
        for at,sku,job,msg in reversed(records):
            self.append(sku,"Lỗi" if msg.startswith("Lỗi") else "Chờ bổ sung" if msg.startswith("Chờ bổ sung") else "Đã lưu",msg,at)
        if records:self.summary.setText("Kết quả gần đây  ·  Nhấp đúp để xem sản phẩm")

    def append(self,sku,stage,detail,stamp=None):
        if stage=="Hàng sửa":
            self.started=monotonic()
            self.timer.start(500)
            self.summary.setText("Hàng sửa · "+detail)
        t=self.table
        if t.rowCount()>=self.capacity:t.removeRow(t.rowCount()-1)
        t.insertRow(0)
        tone={"Lỗi":"red","Chờ bổ sung":"amber","Thử lại":"amber","Đã lưu":"green","Cần kiểm tra":"amber","Đã dừng":"amber"}.get(stage,"blue")
        for j,value in enumerate((stamp or now().strftime("%H:%M:%S"),sku,stage,detail,"—")):
            cell=QTableWidgetItem(value)
            cell.setToolTip(value)
            if j==2:
                cell.setData(Qt.UserRole,tone)
                cell.setForeground(QColor(colors()[tone]))
            t.setItem(0,j,cell)
        self.tick()
        if stage=="Kết quả sửa":
            self.timer.stop()
            self.started=None
        t.scrollToTop()

    def recolor(self):
        for i in range(self.table.rowCount()):
            cell=self.table.item(i,2)
            cell.setForeground(QColor(colors()[cell.data(Qt.UserRole)]))

    def tick(self):
        if self.started is not None and self.table.rowCount():
            self.table.item(0,4).setText(f"{monotonic()-self.started:.1f} s")

    def begin(self,rows,model):
        self.pending=len(rows)
        self.done=self.errors=self.waiting=0
        self.summary.setText(f"{self.pending} đang chờ")
        self.append("","Hàng đợi",f"{len(rows)} sản phẩm · {model}")

    def progress(self,sku,message):
        if message=="Đang xử lý…":
            self.started=monotonic()
            self.timer.start(500)
            self.pending-=1
            self.append(sku,"Chuẩn bị","Đọc dữ liệu và kiểm tra bài đã lưu")
        else:
            failed=message.startswith("Lỗi")
            self.errors+=int(failed)
            waiting=message.startswith("Chờ bổ sung")
            self.waiting+=int(waiting)
            self.done+=int(not failed and not waiting)
            self.append(sku,"Lỗi" if failed else "Chờ bổ sung" if waiting else "Đã lưu",message)
            self.timer.stop()
            self.started=None
        self.summary.setText(f"{self.done} đã lưu   ·   {self.waiting} chờ bổ sung   ·   {self.errors} lỗi   ·   {self.pending} đang chờ")

    def finish(self):
        self.timer.stop()
        self.started=None
        self.summary.setText(f"{self.done} đã lưu   ·   {self.waiting} chờ bổ sung   ·   {self.errors} lỗi   ·   {self.pending} chưa chạy")
        if self.pending:
            self.append("","Đã dừng",f"Còn {self.pending} sản phẩm chưa chạy")
