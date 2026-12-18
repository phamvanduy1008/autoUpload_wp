"""Project photo list, lazy thumbnails, sequential research and recoverable removal."""
from html import escape
from pathlib import Path
from datetime import datetime
from PySide6.QtCore import Qt,QSize,QTimer
from PySide6.QtGui import QIcon,QPixmap,QImageReader
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QHeaderView,
    QTableWidget,QTableWidgetItem,QLineEdit,QComboBox,QAbstractItemView,QMessageBox,
    QLabel,QTextBrowser,QCheckBox,QProgressBar,QListWidget,QSizePolicy)
from auto_upload.photo_store import active,status,timestamp,internet,retryable
from auto_upload.projects import read
from auto_upload.pdf.product_json import write_record
from auto_upload.ui.import_pane import action,label
from auto_upload.ui.theme import StatusBadge,role
from auto_upload.ui.photo_tasks import PhotoTask
from auto_upload.ui.photo_upload import UploadDialog


def line(box):
    row=QHBoxLayout()
    row.setSpacing(7)
    box.addLayout(row)
    return row


def pixmap(path,size):
    reader=QImageReader(str(path))
    reader.setAutoTransform(True)
    original=reader.size()
    if not original.isValid() or original.width()*original.height()>40_000_000:return QPixmap()
    reader.setScaledSize(original.scaled(size,Qt.KeepAspectRatio))
    return QPixmap.fromImage(reader.read())


class PhotoBoard(QWidget):
    def __init__(self,manager):
        super().__init__()
        self.m=manager
        self.job=self.cache=self.reference=None
        self.files={}
        self.visible=[]
        self.pos={}
        self.names=[]
        self.checked=set()
        self.mode=0
        self.key=None
        self.pending=[]
        self.setAcceptDrops(True)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,8,0,0)
        layout.setSpacing(9)
        stats=line(layout)
        self.cards=[]
        for i,text in enumerate(["Tất cả","Chưa tìm","Chưa nhận diện","Cần xác nhận","Đã nhận diện","Đủ thông tin","Lỗi xử lý"]):
            b=action("",lambda checked=False,k=i:self.filter_by(k),"group")
            b.setCheckable(True)
            b.setMinimumHeight(48)
            b.setProperty("caption",text)
            self.cards.append(b)
            stats.addWidget(b,1)
        controls=line(layout)
        self.query=QLineEdit()
        self.query.setPlaceholderText("Tìm tên tệp, sản phẩm hoặc SKU…")
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.filter)
        controls.addWidget(self.query,1)
        self.order=QComboBox()
        self.order.addItems(["Thứ tự nhập","Mới nhất","Tên tệp A–Z","Trạng thái"])
        self.order.currentIndexChanged.connect(lambda _:self.rebuild())
        controls.addWidget(self.order)
        controls.addWidget(action("Chọn đang hiện",lambda:self.mark(True)))
        controls.addWidget(action("Bỏ chọn",lambda:self.mark(False)))
        self.bin=action("Thùng rác",lambda:self.filter_by(0 if self.mode==7 else 7))
        controls.addWidget(self.bin)
        self.upload=action("+  Upload ảnh",self.add,"primary")
        controls.addWidget(self.upload)
        split=QSplitter()
        split.setChildrenCollapsible(False)
        layout.addWidget(split,1)
        left=QSplitter(Qt.Vertical)
        split.addWidget(left)
        self.table=t=QTableWidget(0,8)
        t.setHorizontalHeaderLabels(["","STT","Ảnh","Tệp  /  Sản phẩm","SKU","Nhận diện","Internet","Giây"])
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(58)
        t.horizontalHeader().setMinimumSectionSize(30)
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setAlternatingRowColors(True)
        t.setIconSize(QSize(48,46))
        t.setItemDelegateForColumn(5,StatusBadge(t))
        for i,w in enumerate((34,44,60,205,114,146,103,48)):t.setColumnWidth(i,w)
        t.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
        t.currentCellChanged.connect(self.preview)
        t.cellDoubleClicked.connect(lambda r,c:self.details() if c else None)
        t.itemChanged.connect(self.toggle)
        self.products_timer=QTimer(self)
        self.products_timer.setSingleShot(True)
        self.products_timer.timeout.connect(self.refresh_products)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.thumbnails)
        t.verticalScrollBar().valueChanged.connect(lambda:self.timer.start(55))
        left.addWidget(t)
        bottom=QWidget()
        log=QVBoxLayout(bottom)
        log.setContentsMargins(0,4,0,0)
        head=line(log)
        head.addWidget(label("Nhật ký nghiên cứu","logTitle"))
        head.addStretch()
        self.follow=QCheckBox("Theo dõi dòng đang chạy")
        self.follow.setChecked(True)
        head.addWidget(self.follow)
        self.log=QListWidget()
        self.log.setAlternatingRowColors(True)
        log.addWidget(self.log)
        left.addWidget(bottom)
        left.setSizes([420,116])
        side=QWidget()
        side.setObjectName("panel")
        side.setMinimumWidth(292)
        split.addWidget(side)
        split.setSizes([855,365])
        pane=QVBoxLayout(side)
        pane.setContentsMargins(13,13,13,13)
        self.title=label("Xem trước","sectionTitle")
        pane.addWidget(self.title)
        self.image=QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        pane.addWidget(self.image,5)
        tabs=line(pane)
        self.tabs=[]
        self.tab=0
        for i,text in enumerate(["Thông tin","Nguồn","Cảnh báo"]):
            b=action(text,lambda checked=False,k=i:self.change_tab(k),"importTab")
            b.setCheckable(True)
            self.tabs.append(b)
            tabs.addWidget(b,1)
        self.text=QTextBrowser()
        self.text.setOpenExternalLinks(True)
        pane.addWidget(self.text,4)
        self.compare=action("So ảnh với dự án khác",self.lookup)
        self.compare.setToolTip("So lại ảnh trong các dự án khác. Ứng viên chỉ dùng để đối chiếu.")
        tools=line(pane)
        tools.addWidget(self.compare,1)
        self.more=action("Tìm kiếm thêm",lambda:self.start("selected",[self.current()]))
        self.more.setToolTip("Chỉ tìm cho ảnh đang xem. Dùng lại nhận diện đã có.")
        tools.addWidget(self.more,1)
        actions=line(pane)
        self.feedback=action("Góp ý cho Gemini",self.revise,"primary")
        self.feedback.setToolTip("Đọc lại ảnh đang xem và viết lại thông tin theo góp ý")
        self.open=action("Xem và xác nhận",self.details)
        actions.addWidget(self.feedback,1)
        actions.addWidget(self.open,1)
        self.progress=QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        bar=line(layout)
        self.count=label("")
        bar.addWidget(self.count,1)
        self.delete=action("Xóa",self.trash)
        self.retry=action("Thử lại lỗi",lambda:self.start("retry"))
        self.resume=action("Tiếp tục",lambda:self.start("resume"))
        self.pause=action("Tạm dừng",self.pause_task)
        self.stop=action("Dừng",self.stop_task,"stop")
        self.selected=action("Nghiên cứu đã chọn",lambda:self.start("selected"))
        self.auto=action("Nghiên cứu tự động",lambda:self.start("auto"),"primary")
        for b in [self.delete,self.retry,self.resume,self.selected,self.auto,self.pause,self.stop]:bar.addWidget(b)
        self.pause.hide()
        self.stop.hide()
        self.resume.hide()
        self.upload_auto=False
        self.changes={}

    def lookup(self):
        if not self.current() or not self.m.free():return
        from auto_upload.ui.photo_reference import ReferenceTask
        entries=[p for p in self.m.projects.entries.values() if p!=self.key and not p.get("archived")]
        self.reference=ReferenceTask(self.picture(self.current()),entries)
        self.comparing=self.current()
        self.compare.setText("Đang so ảnh…")
        self.compare.setEnabled(False)
        self.more.setEnabled(False)
        self.feedback.setEnabled(False)
        self.reference.finished.connect(self.compared)
        self.reference.start()

    def compared(self):
        job,self.reference=self.reference,None
        self.compare.setText("So ảnh với dự án khác")
        self.preview()
        lines=[f"{name} · {sku} ({project})" for _,project,name,sku in job.results]
        job.deleteLater()
        QMessageBox.information(self,"Ứng viên tham khảo",f"{self.comparing} · Đã so {job.checked} ảnh\n\n"+
            (job.error or "\n".join(lines) or "Chưa thấy ứng viên gần giống.")+
            "\n\nĐộ giống hình không xác nhận cùng sản phẩm. Không sao chép dữ liệu.")

    def dragEnterEvent(self,event):
        if not self.job and event.mimeData().hasUrls():event.acceptProposedAction()

    def dropEvent(self,event):
        paths=[u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:self.add(paths=paths)

    def refresh(self):
        project=self.m.project
        if project!=self.key:
            self.key=project
            self.checked.clear()
            self.mode=0
            self.log.clear()
            self.changes.clear()
            self.order.blockSignals(True)
            self.order.setCurrentIndex(0)
            self.order.blockSignals(False)
            self.query.blockSignals(True)
            self.query.clear()
            self.query.blockSignals(False)
        self.files=self.m.project_data.get("files",{}) if project and project["kind"]!="pdf" else {}
        self.saved={Path(r["path"]).name:r for r in self.m.items}
        self.pending=[]
        if self.files:
            queue=self.m.projects.progress_path(project).parent/"research"/"queue.json"
            if queue.exists():
                task=read(queue)
                valid=active(self.m.project_data)
                self.pending=[n for n in task["names"][task["position"]:] if n in valid]
        self.checked.intersection_update(self.files)
        if not self.log.count():
            for when,name,r in sorted((e["report"]["at"],n,e["report"]) for n,e in self.files.items()
                    if e.get("report",{}).get("at") and not e.get("trashed"))[-20:]:
                self.log.insertItem(0,f"{when[:16].replace('T',' ')} UTC   ·   {name}   ·   {r.get('model','')}   ·   {r.get('tokens',0)} token")
        self.rebuild()

    def current(self):
        r=self.table.currentRow()
        if 0<=r<len(self.names) and not self.table.isRowHidden(r):return self.names[r]

    def rebuild(self):
        last=self.current()
        order=self.order.currentIndex()
        self.names=sorted(self.files,key=lambda n:(self.files[n].get("id",0),-self.files[n].get("id",0),
                                                  n.casefold(),status(self.files[n]))[order])
        self.pos={n:i for i,n in enumerate(self.names)}
        t=self.table
        t.blockSignals(True)
        t.clearContents()
        t.setRowCount(len(self.names))
        for i,name in enumerate(self.names):
            e=self.files[name]
            for j in range(8):
                cell=QTableWidgetItem()
                if j==0:cell.setCheckState(Qt.Checked if name in self.checked else Qt.Unchecked)
                if j in (1,6,7):cell.setTextAlignment(Qt.AlignCenter)
                t.setItem(i,j,cell)
            self.row(name)
        t.blockSignals(False)
        self.filter(focus=last)

    def row(self,name):
        i=self.pos[name]
        e=self.files[name]
        report=e.get("report",{})
        saved=self.saved.get(Path(e.get("record","")).name,{})
        title=saved.get("name") or report.get("label",{}).get("name")
        sku=saved.get("sku") or report.get("label",{}).get("code")
        state=self.changes.get(name,status(e))
        desc=Path(name).name+("\n"+title if title else "")
        for j,value in [(1,e.get("id",i+1)),(3,desc),(4,sku or "—"),(5,state),
                        (6,"Đang tìm" if state=="Tìm kiếm" else internet(e)),(7,report.get("seconds","—"))]:
            c=self.table.item(i,j)
            c.setText(str(value))
            c.setToolTip(str(value))
            if j==5:c.setData(Qt.UserRole,{"Đã xác nhận":"green","Chưa tìm":"neutral","Đủ thông tin":"green",
                "Đã nhận diện":"green","Chưa nhận diện":"amber","Cần xác nhận":"amber","Lỗi xử lý":"red",
                "Thiếu ảnh":"red","Thùng rác":"neutral"}.get(state,"blue"))
            if j==6 and report.get("warning"):c.setToolTip(report["warning"])

    def filter_by(self,i):
        self.mode=i
        self.mark(False)
        self.filter()

    def filter(self,*args,focus=None):
        q=self.query.text().casefold().strip()
        counts=[0]*8
        self.visible=[]
        for i,name in enumerate(self.names):
            e=self.files[name]
            st=status(e)
            k={"Chưa tìm":1,"Chưa nhận diện":2,"Cần xác nhận":3,"Đã nhận diện":4,
               "Đã xác nhận":4,"Đủ thông tin":5,"Lỗi xử lý":6,"Thiếu ảnh":6,"Thùng rác":7}[st]
            counts[k]+=1
            if k!=7:counts[0]+=1
            ok=(k==self.mode or (not self.mode and k!=7)) and q in (self.table.item(i,3).text()+" "+self.table.item(i,4).text()).casefold()
            self.table.setRowHidden(i,not ok)
            if ok:self.visible.append(name)
        for i,b in enumerate(self.cards):
            b.setText(f'{b.property("caption")}   {counts[i]}')
            b.setChecked(self.mode==i)
        self.bin.setText("Quay lại" if self.mode==7 else f"Thùng rác ({counts[7]})")
        if focus not in self.visible:focus=self.current()
        if focus not in self.visible:focus=self.visible[0] if self.visible else None
        self.table.setCurrentCell(self.pos[focus] if focus else -1,3)
        self.preview()
        self.buttons()
        self.timer.start(25)

    def toggle(self,item):
        if item.column()!=0:return
        name=self.names[item.row()]
        if item.checkState()==Qt.Checked:self.checked.add(name)
        else:self.checked.discard(name)
        self.buttons()

    def mark(self,value):
        self.table.blockSignals(True)
        for n in self.visible if value else self.names:
            if value:self.checked.add(n)
            else:self.checked.discard(n)
            self.table.item(self.pos[n],0).setCheckState(Qt.Checked if value else Qt.Unchecked)
        self.table.blockSignals(False)
        self.buttons()

    def candidates(self,mode):
        out=[]
        for n in self.pending if mode=="resume" else self.visible:
            e=self.files[n]
            if e.get("trashed") or e.get("missing"):continue
            if mode=="selected" and n not in self.checked:continue
            if mode=="auto" and status(e) not in ("Chưa tìm","Tạm dừng"):continue
            if mode=="retry" and not retryable(e):continue
            out.append(n)
        return out

    def buttons(self):
        busy=bool(self.job)
        total=len(self.checked.intersection(self.visible))
        self.count.setText(f"{len(self.visible)} ảnh   ·   Đã chọn {total}")
        self.delete.setText("Khôi phục" if self.mode==7 else "Xóa")
        self.delete.setEnabled(bool(total))
        for b in [self.delete,self.retry,self.selected,self.auto]:b.setVisible(not busy)
        self.resume.setVisible(bool(self.pending) and not busy)
        self.upload.setEnabled(not busy)
        self.upload.setText("+  Tạo dự án ảnh" if not self.key or self.key["kind"]=="pdf" else "+  Upload ảnh")
        self.pause.setVisible(busy and self.job.sources is None)
        self.stop.setVisible(busy)
        self.progress.setVisible(busy)
        self.selected.setEnabled(bool(self.candidates("selected")))
        redo=any(self.files[n].get("report") for n in self.checked if n in self.files)
        self.selected.setText((("Tìm thêm" if redo else "Nghiên cứu")+f" ({total})") if total else "Nghiên cứu đã chọn")
        amount=len(self.candidates("auto"))
        self.auto.setText(f"Nghiên cứu tự động ({amount})")
        self.auto.setEnabled(bool(amount))
        count=len(self.candidates("retry"))
        self.retry.setText(f"Thử lại ({count})")
        self.retry.setToolTip("Tìm lại khi Internet bị giới hạn hoặc chưa nhận diện được vật thể.")
        self.retry.setEnabled(bool(count))
        role(self.selected,"primary" if total else "")
        role(self.auto,"" if total else "primary")

    def thumbnails(self):
        if not self.isVisible():return
        self.preview()
        for n in self.visible:
            i=self.pos[n]
            y=self.table.rowViewportPosition(i)
            if y>self.table.viewport().height():break
            cell=self.table.item(i,2)
            if y< -60 or not cell.icon().isNull():continue
            path=self.picture(n)
            if path:cell.setIcon(QIcon(pixmap(path,QSize(55,48))))

    def picture(self,name):
        e=self.files[name]
        if e.get("record"):
            saved=self.saved.get(Path(e["record"]).name)
            if saved:return saved.get("photo")
        if e.get("missing"):return
        path=self.m.projects.paths(self.m.project,name,e)[0]
        thumb=path.parent/"thumb.webp"
        return thumb if e.get("assets") and thumb.exists() else path

    def showEvent(self,event):
        super().showEvent(event)
        self.timer.start(40)
        self.preview()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.timer.start(60)

    def change_tab(self,k):
        self.tab=k
        self.preview()

    def preview(self,*_):
        name=self.current()
        self.compare.setEnabled(bool(name and not self.reference and not self.job and self.mode!=7 and not self.files[name].get("missing")))
        self.more.setEnabled(self.compare.isEnabled())
        self.feedback.setEnabled(self.compare.isEnabled() and bool(self.files[name].get("report") or self.files[name].get("record")))
        self.open.setEnabled(bool(name and not self.job and self.mode!=7 and (not self.files[name].get("missing") or self.files[name].get("record"))))
        for i,b in enumerate(self.tabs):b.setChecked(i==self.tab)
        self.image.clear()
        self.text.clear()
        if not name:
            self.title.setText("Thư viện ảnh")
            self.image.setText("Chưa có ảnh phù hợp" if self.files else "Chọn + Upload ảnh để bắt đầu")
            self.text.setPlainText("Chọn bộ lọc khác hoặc xóa từ khóa tìm kiếm." if self.files else "Mỗi tệp là một sản phẩm. Nếu có nhiều góc chụp, chọn chế độ gộp khi nhập.")
            self.open.setText("Kiểm tra thông tin")
            return
        e=self.files[name]
        self.title.setText(f'Ảnh {e.get("id","")}   ·   {self.changes.get(name,status(e))}')
        self.open.setText("Xác nhận sản phẩm" if status(e)=="Cần xác nhận" else "Xem thông tin" if e.get("record") else "Kiểm tra thông tin")
        path=self.picture(name)
        if path:self.image.setPixmap(pixmap(path,self.image.size().boundedTo(QSize(480,330))))
        report=e.get("report",{})
        info=report.get("label",{})
        saved=self.saved.get(Path(e.get("record","")).name,{})
        if self.tab==0:
            title=saved.get("name") or info.get("name") or "Chưa nhận diện tên"
            code=saved.get("sku") or info.get("code") or "Tự tạo khi lưu"
            rows=[f"<b>{escape(title)}</b>","SKU · "+escape(code),"Tệp · "+escape(Path(name).name),
                  "<b>Internet</b> · "+escape(internet(e))]
            if report.get("warning"):rows.append(escape(report["warning"]))
            if e.get("save_error"):rows.append(escape(e["save_error"]))
            for heading,key in [("Quan sát từ ảnh","visual"),("Thông tin nhãn","facts"),("Nguyên văn","original_facts")]:
                if info.get(key):rows.append(f"<b>{heading}</b><br>"+"<br>".join(map(escape,info[key])))
            if e.get("local_matches"):
                rows.append("<b>Ảnh tương đồng · chưa xác nhận</b><br>"+"<br>".join(
                    escape(f'{m["name"]} · {m["project"]}') for m in e["local_matches"]))
            if info.get("suggested") or info.get("uncertainty"):
                rows.append("Cần xác nhận tên và phiên bản. "+escape(info.get("uncertainty","")))
            if report:
                rows.append(escape(str(report.get("model","")))+f' · {report.get("tokens",0)} token')
            elif not saved:rows.append("Chọn ảnh để nghiên cứu hoặc nhập tên thủ công.")
        elif self.tab==1:
            rows=["Từ khóa · "+escape(q) for q in report.get("queries",[])]
            for src in report.get("sources",[]):
                rows.append(escape(src["text"]))
                rows.extend(f'<a href="{escape(l["url"])}">{escape(l["title"])}</a>' for l in src["links"] if l["url"].startswith("https://"))
        else:
            rows=[escape(s) for s in [e.get("error"),report.get("warning"),info.get("uncertainty")] if s]
            rows.extend(escape(s["text"]) for s in report.get("conflicts",[]))
        self.text.setHtml("<p>"+"</p><p>".join(rows or ["Chưa có nguồn" if self.tab==1 else "Không có cảnh báo"])+"</p>")

    def details(self):
        if self.current() and self.open.isEnabled():self.m.edit_photo(self.current())

    def revise(self):
        from auto_upload.ui.photo_feedback import PhotoFeedback
        name=self.current()
        if not name or not self.feedback.isEnabled() or not self.m.free():return
        self.m.choose_photo_name(name)
        photo=self.m.imports.photo
        if (photo.origin or {}).get("file")!=name:return
        dialog=PhotoFeedback(self,photo,self.files[name]["id"])
        try:
            if dialog.exec() and dialog.report:
                photo.stage_revision(dialog.report,dialog.keep_notes.isChecked())
                self.m.edit_photo(name)
            else:photo.reset()
        finally:
            dialog.deleteLater()

    def message(self,text):
        self.log.insertItem(0,datetime.now().strftime("%H:%M:%S")+"    "+text)
        if self.log.count()>250:self.log.takeItem(250)

    def trash(self):
        if not self.m.free():return
        names=self.checked.intersection(self.visible)
        if not names:return
        restore=self.mode==7
        if not restore:
            articles=sum(bool(self.files[n].get("written")) for n in names)
            if QMessageBox.question(self,"Chuyển vào thùng rác",
                f"{len(names)} ảnh, trong đó có {articles} bài đã viết. Bạn có thể khôi phục sau. Ảnh gốc và bài trên web vẫn giữ nguyên.")!=QMessageBox.Yes:return
        photo=self.m.imports.photo
        if photo.dirty() and QMessageBox.question(self,"Chưa lưu","Bỏ các chỉnh sửa chưa lưu?")!=QMessageBox.Yes:return
        photo.reset()
        for name in names:
            if restore:self.files[name].pop("trashed",None)
            else:self.files[name]["trashed"]=timestamp()
        self.checked.clear()
        self.m.reload()
        self.message(f'{"Khôi phục" if restore else "Đưa vào thùng rác"} · {len(names)} ảnh')

    def add(self,*_,paths=None):
        if not self.m.free():return
        if not self.key or self.key["kind"]=="pdf":
            if not self.m.new_project(kind="folder"):return
        dlg=UploadDialog(self.m.project["name"],self)
        if paths:dlg.add(paths)
        if dlg.exec():
            self.cache=dlg.cache
            self.upload_auto=dlg.auto.isChecked()
            self.run(PhotoTask(self.m.projects,self.m.project,sources=dlg.paths,
                     options=dict(recursive=dlg.recursive.isChecked(),group=dlg.group.isChecked())))
        else:dlg.cache.cleanup()
        dlg.deleteLater()

    def start(self,mode,names=None):
        if not self.m.free():return
        names=names or self.candidates(mode)
        if not names:return
        force=mode=="selected"
        if mode=="resume":
            force=read(self.m.projects.progress_path(self.key).parent/"research"/"queue.json").get("force",False)
        if mode!="upload" and QMessageBox.question(self,"Nghiên cứu ảnh",
            f"Gửi lần lượt {len(names)} sản phẩm cho Gemini và tra cứu trên Google? Có thể phát sinh chi phí. Dữ liệu đã xác nhận được giữ nguyên.")!=QMessageBox.Yes:return
        self.run(PhotoTask(self.m.projects,self.m.project,names=names,config=self.m.imports.photo.config(),force=force))

    def run(self,worker):
        self.job=worker
        self.m.picker.setEnabled(False)
        self.m.imports.tabs[0].setEnabled(False)
        self.m.nav[6].setEnabled(False)
        self.order.setEnabled(False)
        self.changes={n:"Đang chờ" for n in worker.names or []}
        self.pause.setText("Tạm dừng")
        self.stop.setEnabled(True)
        self.progress.setFormat("Chuẩn bị…")
        self.progress.setRange(0,0)
        self.rebuild()
        worker.progress.connect(self.update_progress)
        worker.result.connect(self.update_result)
        worker.finished.connect(self.finish)
        worker.start()

    def update_progress(self,i,n,name,stage):
        self.progress.setRange(0,n)
        self.progress.setValue(i if stage=="Đang nhập" else i-1)
        self.progress.setFormat(f"{i}/{n}   ·   {stage[:76]}")
        if stage=="Đang nhập" and i%25 and i!=n:return
        self.message(f"{name}    ·    {stage}")
        if name in self.changes:
            self.changes[name]="Đối chiếu" if "Đối chiếu" in stage else "Tìm kiếm" if "tra cứu" in stage else "Nhận diện"
            self.row(name)
            if self.follow.isChecked() and name in self.visible:self.table.setCurrentCell(self.pos[name],3)
            self.preview()

    def update_result(self,name,e):
        self.files[name]=e
        self.changes.pop(name,None)
        self.row(name)
        self.preview()
        report=e.get("report",{})
        self.message(f'{name}    ·    {status(e)} · Internet {internet(e)}    ·    {report.get("model","")}    ·    {report.get("tokens",0)} token')
        if not self.changes or len(self.changes)%5==0:self.filter()
        if self.m.stack.currentIndex()==1 and not self.m.calendar:
            self.products_timer.start(350)
        if self.m.stack.currentIndex()==4:self.m.page(5)

    def refresh_products(self):
        if not self.job or self.m.calendar:return
        current=self.m.current() or self.m.pending_current()
        self.m.populate(current["path"] if current else None)

    def pause_task(self):
        if self.job.gate.is_set():
            self.job.gate.clear()
            self.pause.setText("Tiếp tục")
            self.message("Sẽ tạm dừng sau ảnh hiện tại")
        else:
            self.job.gate.set()
            self.pause.setText("Tạm dừng")

    def stop_task(self):
        self.job.stop.set()
        self.job.gate.set()
        self.stop.setEnabled(False)
        self.message("Đang dừng sau ảnh hiện tại…")

    def finish(self):
        job,self.job=self.job,None
        self.changes.clear()
        self.products_timer.stop()
        self.m.picker.setEnabled(True)
        self.m.nav[6].setEnabled(True)
        self.order.setEnabled(True)
        self.m.imports.tabs[0].setEnabled(True)
        job.deleteLater()
        if self.cache:self.cache.cleanup()
        self.cache=None
        self.m.imports.photo.reset()
        self.m.project_data=self.m.projects.progress(self.m.project,scan=True)
        self.m.reload()
        if self.m.stack.currentIndex()==4:self.m.page(5)
        self.buttons()
        auto,self.upload_auto=self.upload_auto,False
        if job.error:
            self.message("Lỗi · "+job.error)
            QMessageBox.warning(self,"Chưa hoàn tất",job.error)
        elif job.summary is not None:
            added,skipped,issues=job.summary
            self.message(f"Đã nhập {len(added)} ảnh chính    ·    Trùng {len(skipped)}    ·    Lỗi {len(issues)}")
            if issues:QMessageBox.warning(self,"Tệp chưa nhập được","\n".join(issues[:10]))
            if added:
                self.query.clear()
                self.filter_by(0)
                self.filter(focus=added[0])
                if auto and not job.stop.is_set():self.start("upload",added)
        else:self.message("Đã dừng" if job.stop.is_set() else "Hoàn tất lượt nghiên cứu")
