"""Consecutive publication dates, in Vietnam time."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from PySide6.QtCore import QDate, QTime, QDateTime, Qt, QLocale
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QDateEdit,
    QGridLayout,QSpinBox,QTimeEdit,QSizePolicy,QTableWidget,QTableWidgetItem,QHeaderView,QPushButton,QWidget,
    QMessageBox,QDateTimeEdit,QAbstractItemView,QListWidget,QCalendarWidget)
from PySide6.QtGui import QTextCharFormat,QColor
from auto_upload.ui.theme import colors
from auto_upload.catalogue_jobs import VN,now,MIN_LEAD,from_server


def daily_times(count, first, limit, start_time=time(8), end_time=time(20)):
    """Spread each day's share evenly over the chosen interval, inclusive."""
    if not 1 <= limit <= 721:
        raise ValueError("Chọn từ 1 đến 721 bài mỗi ngày.")
    span=(end_time.hour-start_time.hour)*60+end_time.minute-start_time.minute
    if span<0 or min(count,limit)>span+1:
        raise ValueError("Khung giờ quá ngắn. Mỗi bài cần một phút riêng.")
    result=[]
    for offset in range(0,count,limit):
        start=datetime.combine(first+timedelta(days=offset//limit),start_time,VN)
        size=min(limit,count-offset)
        result.extend(start+timedelta(minutes=round(i*span/max(1,size-1))) for i in range(size))
    return result


def interval_times(count, first, days, per_day, start, minutes):
    """Repeat the same clock slots daily, never carry overflow to another date."""
    if min(days,per_day,minutes)<1 or count<0:
        raise ValueError("Số ngày, số bài và khoảng cách phải lớn hơn 0.")
    if count>days*per_day:
        raise ValueError(f"Đã chọn {count} bài, lịch chỉ đủ {days*per_day} bài.")
    if start.hour*60+start.minute+(min(count,per_day)-1)*minutes>=1440:
        raise ValueError("Giờ đăng vượt qua nửa đêm. Hãy giảm khoảng cách hoặc số bài mỗi ngày.")
    initial=datetime.combine(first,start,VN)
    return [initial+timedelta(days=i//per_day,minutes=(i%per_day)*minutes)
            for i in range(count)]


def label(text,name):
    widget=QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(True)
    return widget


def blocker(row):
    if not row["sku"] or row.get("duplicate"):
        return "Kiểm tra SKU"
    if row["pid"]:
        if row["remote"]=="publish":return "Đã đăng"
        if row["remote"] not in ("draft","future"):return "Cần bản nháp"
    else:
        if "price" in row and not row["price"]:return "Thiếu giá bán lẻ"
        if not row["ok"]:return "Cần duyệt bài" if row.get("valid") else "Cần viết bài"
    return ""


class SchedulePanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("panel")
        layout=QVBoxLayout(self)
        layout.setContentsMargins(12,9,12,9)
        layout.setSpacing(6)
        layout.addWidget(label("Chia lịch đăng","sectionTitle"))
        fields=QGridLayout()
        fields.setColumnStretch(0,1)
        fields.setColumnStretch(1,1)
        fields.setHorizontalSpacing(12)
        layout.addLayout(fields)
        self.date=QDateEdit(QDate(now().date()+timedelta(days=1)))
        self.date.setMinimumDate(QDate(now().date()))
        self.date.setMaximumDate(QDate(2099,12,31))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd/MM/yyyy")
        self.day_count=QSpinBox()
        self.day_count.setRange(1,9999)
        self.limit=QSpinBox()
        self.limit.setRange(1,1440)
        self.limit.setValue(5)
        self.start=QTimeEdit(QTime(8,0))
        self.start.setDisplayFormat("HH:mm")
        self.interval=QSpinBox()
        self.interval.setRange(1,1439)
        self.interval.setValue(60)
        self.interval.setSuffix(" phút")
        self.interval.setToolTip("Ví dụ 30 phút, 60 phút (1 giờ) hoặc 120 phút (2 giờ)")
        for i,(title,field) in enumerate([("Ngày bắt đầu",self.date),("Số ngày liên tiếp",self.day_count),
                ("Số bài mỗi ngày",self.limit),("Giờ bắt đầu mỗi ngày",self.start)]):
            fields.addWidget(label(title,"fieldLabel"),2*(i//2),i%2)
            fields.addWidget(field,2*(i//2)+1,i%2)
        fields.addWidget(label("Cách nhau","fieldLabel"),4,0)
        fields.addWidget(self.interval,4,1)
        self.fit=QPushButton()
        self.fit.clicked.connect(lambda:self.day_count.setValue(self.needed_days()))
        layout.addWidget(self.fit)
        self.summary=label("","summary")
        layout.addWidget(self.summary)
        self.days=QListWidget()
        self.days.setMinimumHeight(46)
        self.days.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Ignored)
        layout.addWidget(self.days,1)
        self.notice=label("","warning")
        layout.addWidget(self.notice)
        self.days.setToolTip("Giờ Việt Nam · Có thể sửa từng giờ ở bước xem trước.")
        self.preview=QPushButton("Xem trước lịch")
        self.preview.setObjectName("primary")
        layout.addWidget(self.preview)
        self.count=0
        self.date.dateChanged.connect(self.refresh)
        self.start.timeChanged.connect(self.refresh)
        for field in (self.day_count,self.limit,self.interval):
            field.valueChanged.connect(self.refresh)
        self.refresh()

    def update_rows(self,rows):
        self.count=len(rows)
        blocked=sum(bool(blocker(r)) for r in rows)
        self.notice.setText(f"{blocked}/{len(rows)} bài chưa thể hẹn. Xem trước để kiểm tra." if blocked else "")
        self.notice.setVisible(bool(blocked))
        self.refresh()

    def needed_days(self):
        return (self.count+self.limit.value()-1)//self.limit.value()

    def refresh(self,*_):
        days,limit=self.day_count.value(),self.limit.value()
        capacity=days*limit
        self.days.clear()
        self.times=[]
        self.preview.setEnabled(False)
        self.preview.setText("Xem trước lịch")
        self.fit.setVisible(self.count>capacity)
        self.fit.setText(f"Dùng {self.needed_days()} ngày để xếp đủ {self.count} bài")
        self.interval.setEnabled(limit>1)
        first=self.date.date().toPython()
        start=self.start.time().toPython()
        gap=self.interval.value()
        try:
            times=interval_times(self.count,first,days,limit,start,gap)
            if not times:
                times=interval_times(limit,first,days,limit,start,gap)
        except ValueError as error:
            self.summary.setText(str(error))
            return
        if not self.count:
            self.summary.setText(f"{days} ngày × {limit} bài = {capacity} bài  ·  Hãy tích bài để chia lịch.")
            hours=times[0].strftime("%H:%M")
            if len(times)>1:hours+=f" – {times[-1]:%H:%M}"
            self.days.addItem("Giờ mẫu mỗi ngày  ·  "+hours)
            return
        self.times=times
        self.preview.setText(f"Xem trước lịch ({self.count} bài)")
        self.preview.setEnabled(True)
        detail=(f"{days} ngày × {limit} bài = {capacity} bài" if self.count==capacity
                else f"{self.count}/{capacity} bài  ·  Dùng {self.needed_days()}/{days} ngày")
        self.summary.setText(f"{detail}  ·  Đến {times[-1]:%d/%m/%Y}")
        for offset in range(0,self.count,limit):
            group=times[offset:offset+limit]
            hours="  ·  ".join(t.strftime("%H:%M") for t in group)
            brief=hours if len(group)<=3 else f"{group[0]:%H:%M} – {group[-1]:%H:%M}"
            self.days.addItem(f"{group[0]:%d/%m/%Y}   ·   {len(group)} bài   ·   {brief}")
            self.days.item(self.days.count()-1).setToolTip(hours)


class MonthDialog(QDialog):
    def __init__(self,rows,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lịch tháng · giờ Việt Nam")
        self.resize(850,500)
        layout=QVBoxLayout(self)
        layout.addWidget(label("Lịch đã đồng bộ của catalogue đang mở","sectionTitle"))
        split=QHBoxLayout()
        layout.addLayout(split,1)
        self.by_date=defaultdict(list)
        for row in rows:
            if row.get("due"):
                when=from_server(row["due"])
                self.by_date[when.date()].append((when,row["sku"],row["name"]))
        self.calendar=QCalendarWidget()
        self.calendar.setLocale(QLocale(QLocale.Vietnamese,QLocale.Vietnam))
        self.calendar.setFirstDayOfWeek(Qt.Monday)
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        split.addWidget(self.calendar,1)
        self.entries=QListWidget()
        split.addWidget(self.entries,1)
        marked=QTextCharFormat()
        palette=colors()
        marked.setBackground(QColor(palette["blueFill"]))
        marked.setForeground(QColor(palette["blue"]))
        weekend=QTextCharFormat()
        weekend.setForeground(QColor(palette["muted"]))
        for weekday in (Qt.Saturday,Qt.Sunday):
            self.calendar.setWeekdayTextFormat(weekday,weekend)
        for day in self.by_date:
            self.calendar.setDateTextFormat(QDate(day),marked)
        self.calendar.selectionChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        day=self.calendar.selectedDate().toPython()
        self.entries.clear()
        for when,sku,name in sorted(self.by_date.get(day,[])):
            self.entries.addItem(f"{when:%H:%M} · {sku} · {name}")
        if not self.entries.count():
            self.entries.addItem(f"{day:%d/%m/%Y} · Chưa có lịch đã đồng bộ")


class PlanDialog(QDialog):
    def __init__(self,rows,remote,parent=None,times=None,end_time=time(20)):
        super().__init__(parent)
        self.setWindowTitle("Xác nhận lịch xuất bản")
        self.resize(900,600)
        selected={r["sku"] for r in rows}
        self.busy={from_server(due).replace(second=0,microsecond=0) for sku,(_,st,due) in remote.items()
                   if due and sku not in selected}
        outer=QVBoxLayout(self)
        outer.setContentsMargins(22,20,22,20)
        outer.setSpacing(12)
        outer.addWidget(label(f"Xem trước lịch  ·  {len(rows)} bài","headerTitle"))
        outer.addWidget(label(f"{parent.site if parent else ''}   ·   Giờ Việt Nam (UTC+7)   ·   Chỉnh ngày giờ ngay trong bảng.","headerSub"))
        self.table=QTableWidget(len(rows),3)
        self.table.setHorizontalHeaderLabels(["SKU","Sản phẩm","Ngày giờ công khai"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        self.table.setColumnWidth(0,150)
        self.table.setColumnWidth(2,240)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        outer.addWidget(self.table)
        self.edits=[]
        self.blocked=sum(bool(blocker(r)) for r in rows)
        times=times or daily_times(len(rows),now().date()+timedelta(days=1),5)
        used=set(self.busy)
        occupied=set(times)
        adjusted=[]
        for position,scheduled in enumerate(times):
            candidate=scheduled
            if candidate in used and end_time is not None:
                end=scheduled.replace(hour=end_time.hour,minute=end_time.minute)
                if position+1<len(times):
                    end=min(end,times[position+1]-timedelta(minutes=1))
                candidate=next((scheduled+timedelta(minutes=offset)
                                for offset in range(1,int((end-scheduled).total_seconds()/60)+1)
                                if scheduled+timedelta(minutes=offset) not in used | occupied),scheduled)
            used.add(candidate)
            adjusted.append(candidate)
        for i,(r,t) in enumerate(zip(rows,adjusted,strict=True)):
            name=(f'#{r["pid"]} · '+(r.get("web_name") or r["name"])) if r["pid"] else "Tạo nháp · "+r["name"]
            if r.get("due"):name=f'Đổi lịch {from_server(r["due"]):%d/%m %H:%M} · '+name
            if blocker(r):name=blocker(r)+" · "+r["name"]
            for j,value in enumerate((r["sku"],name)):
                cell=QTableWidgetItem(value)
                cell.setToolTip(value)
                self.table.setItem(i,j,cell)
            edit=QDateTimeEdit(QDateTime(QDate(t.date()),QTime(t.hour,t.minute)))
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd/MM/yyyy   HH:mm")
            self.edits.append(edit)
            self.table.setCellWidget(i,2,edit)
        self.hint=label(f"{self.blocked} bài chưa thể hẹn. Quay lại để bỏ chọn hoặc xử lý các dòng này." if self.blocked else
                        "Bài có ID dùng nội dung đang lưu trên web. Nếu vừa sửa bài trên máy, hãy cập nhật nháp trước. Bài mới dùng bản đã duyệt trên máy.","summary")
        if not self.blocked and adjusted!=list(times):
            self.hint.setText(self.hint.text()+" Một số giờ đã dịch để tránh lịch đã đồng bộ.")
        if not self.blocked and self.busy.intersection(adjusted):
            self.hint.setText("Có giờ trùng với lịch đã đồng bộ. Hãy chỉnh các giờ được đánh dấu trước khi gửi.")
            for edit,t in zip(self.edits,adjusted):
                if t in self.busy:
                    edit.setStyleSheet("border:1px solid "+colors()["red"]+";")
                    edit.setToolTip("Giờ đã có bài khác")
        outer.addWidget(self.hint)
        line=QHBoxLayout()
        outer.addLayout(line)
        line.addStretch()
        for title,fn in [("Quay lại",self.reject),("Gửi lịch lên web",self.submit)]:
            b=QPushButton(title)
            b.setAutoDefault(False)
            if title.startswith("Gửi"):
                b.setObjectName("primary")
                b.setEnabled(bool(rows) and not self.blocked)
            b.clicked.connect(fn)
            line.addWidget(b)

    def submit(self):
        if self.blocked or not self.edits:return
        times=[datetime.combine(e.date().toPython(),e.time().toPython(),VN) for e in self.edits]
        seen=set(self.busy)
        for i,t in enumerate(times):
            if t in seen or t<now()+MIN_LEAD:
                self.table.scrollToItem(self.table.item(i,0))
                self.edits[i].setFocus()
                reason="Trùng giờ với sản phẩm khác." if t in seen else "Chọn giờ cách hiện tại ít nhất 5 phút."
                QMessageBox.warning(self,"Lịch",f"{t:%d/%m/%Y %H:%M} · {reason}")
                return
            seen.add(t)
        self.times=times
        self.accept()
