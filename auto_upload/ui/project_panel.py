"""Project selection and file-level progress for the overview page."""
from pathlib import Path

from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QComboBox,
    QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QLineEdit,QMenu,QPushButton,
    QDialog,QLabel,QDialogButtonBox)

from auto_upload.ui.import_pane import action,label
from auto_upload.ui.theme import StatusBadge
from auto_upload.photo_store import status,retryable


class CreateProject(QDialog):
    def __init__(self,projects,parent,kind=None,name=""):
        super().__init__(parent)
        self.setWindowTitle("Tạo dự án")
        self.setMinimumWidth(440)
        box=QVBoxLayout(self)
        box.setSpacing(10)
        box.addWidget(label("Tên dự án","heading"))
        self.name=QLineEdit(name)
        self.name.setPlaceholderText("Ví dụ: Gia dụng tháng 12")
        box.addWidget(self.name)
        box.addWidget(label("Loại dữ liệu"))
        self.kind=QComboBox()
        self.kind.addItem("Ảnh sản phẩm  ·  Ảnh lẻ hoặc cả thư mục","folder")
        self.kind.addItem("Catalogue PDF  ·  Cắt bảng sản phẩm","pdf")
        if kind:
            self.kind.setCurrentIndex(self.kind.findData(kind))
            self.kind.setEnabled(False)
        box.addWidget(self.kind)
        self.path=QLabel()
        self.path.setTextFormat(Qt.PlainText)
        self.path.setWordWrap(True)
        box.addWidget(self.path)
        buttons=QDialogButtonBox()
        cancel=buttons.addButton("Hủy",QDialogButtonBox.RejectRole)
        cancel.setAutoDefault(False)
        create=buttons.addButton("Tạo dự án",QDialogButtonBox.AcceptRole)
        create.setObjectName("primary")
        create.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        def validate(text):
            try:
                destination=projects.destination(text) if text.strip() else projects.output
                self.path.setText(f"Lưu tại  ·  {destination}")
                create.setEnabled(bool(text.strip()))
            except (OSError,ValueError) as exc:
                self.path.setText(str(exc))
                create.setEnabled(False)
        self.name.textChanged.connect(validate)
        validate(name)
        self.name.selectAll()


class ProjectPicker(QWidget):
    selected=Signal(object)
    def __init__(self,manager):
        super().__init__()
        self.manager=manager
        box=QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        bar=QHBoxLayout()
        box.addLayout(bar)
        bar.addWidget(label("Dự án","heading"))
        self.combo=QComboBox()
        self.combo.setMinimumWidth(180)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.activated.connect(self.choose)
        bar.addWidget(self.combo,1)
        manage=QPushButton("Quản lý")
        menu=QMenu(manage)
        from auto_upload.ui.transfer_dialog import transfer
        menu.addAction("Nhập dự án (.zip)",lambda:transfer(manager,True))
        self.export_zip=menu.addAction("Xuất dự án (.zip)",lambda:transfer(manager,False))
        menu.addAction("Mở thư mục đã cắt",manager.choose_folder)
        menu.addSeparator()
        self.rename=menu.addAction("Đổi tên",manager.rename_project)
        self.open=menu.addAction("Mở thư mục dự án",manager.open_source)
        self.progress=menu.addAction("Mở thư mục tiến độ",manager.open_progress)
        self.refresh=menu.addAction("Quét lại",manager.rescan)
        menu.addSeparator()
        self.archive=menu.addAction("Lưu trữ",manager.archive_project)
        manage.setMenu(menu)
        bar.addWidget(manage)
        bar.addWidget(action("+ Tạo dự án",manager.new_project,"primary"))

    def choose(self,i):
        if i>=0:self.selected.emit(self.combo.itemData(i))

    def show_projects(self):
        project=self.manager.project
        self.combo.clear()
        for entry in sorted(self.manager.projects.entries.values(),key=lambda e:bool(e.get("archived"))):
            kind={"folder":"Ảnh","pdf":"PDF","library":"Ảnh đã lưu"}[entry["kind"]]
            if entry.get("archived"):kind="Lưu trữ"
            self.combo.addItem(f'{kind}   ·   {entry["name"]}',entry)
            self.combo.setItemData(self.combo.count()-1,entry["folder"],Qt.ToolTipRole)
            if project==entry:self.combo.setCurrentIndex(self.combo.count()-1)
        self.combo.setPlaceholderText("Chọn dự án")
        if not project:self.combo.setCurrentIndex(-1)
        self.archive.setEnabled(bool(project))
        self.archive.setText("Khôi phục" if project and project.get("archived") else "Lưu trữ")
        self.combo.setToolTip(str(Path(project["index"]).parent) if project else "Chọn dự án")
        for w in (self.rename,self.open,self.refresh,self.progress,self.export_zip):w.setEnabled(bool(project))


class FolderFiles(QWidget):
    requested=Signal(str)
    def __init__(self):
        super().__init__()
        box=QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        bar=QHBoxLayout()
        box.addLayout(bar)
        self.query=QLineEdit()
        self.query.setPlaceholderText("Tìm theo tên ảnh hoặc SKU")
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.filter)
        bar.addWidget(self.query,1)
        self.mode=QComboBox()
        self.mode.addItems(["Tất cả ảnh","Chưa tìm","Đã có nguồn","Chờ xác nhận","Chưa viết","Đã viết","Thiếu ảnh","Lỗi"])
        self.mode.currentIndexChanged.connect(self.filter)
        bar.addWidget(self.mode)
        self.next=action("Tiếp tục xử lý",self.resume,"primary")
        bar.addWidget(self.next)
        self.table=t=QTableWidget(0,5)
        t.setHorizontalHeaderLabels(["Tệp ảnh","Tra cứu","SKU","Bài viết","SEO"])
        t.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        for i,width in enumerate([154,155,150,74],1):t.setColumnWidth(i,width)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(41)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        for i in (1,3):t.setItemDelegateForColumn(i,StatusBadge(t))
        t.cellDoubleClicked.connect(lambda i,_:self.requested.emit(self.names[i]))
        box.addWidget(t,1)
        self.entries={}

    def refresh(self,entries):
        self.entries=entries
        self.filter()

    def filter(self,*_):
        self.table.clearSelection()
        self.names=[]
        query=self.query.text().strip().casefold()
        mode=self.mode.currentText()
        for name,e in self.entries.items():
            if query not in (name+" "+e.get("sku","")).casefold():continue
            if not {"Tất cả ảnh":True,"Chưa tìm":status(e)=="Chưa tìm" and not e.get("record"),
                    "Đã có nguồn":bool(e.get("report",{}).get("sources")) or e["research"]=="Đã có nguồn",
                    "Chờ xác nhận":status(e)=="Cần xác nhận",
                    "Chưa viết":not e["written"],"Đã viết":e["written"],
                    "Thiếu ảnh":e["missing"],"Lỗi":bool(status(e)=="Lỗi xử lý" or e.get("write_error"))}[mode]:continue
            self.names.append(name)
        self.table.setRowCount(len(self.names))
        for i,name in enumerate(self.names):
            e=self.entries[name]
            state=e.get("article") if e.get("record") else ("Chờ xác nhận" if status(e)=="Cần xác nhận" else "Chưa nhập")
            if e.get("write_error"):state="Lỗi"
            for j,text in enumerate([name,status(e),
                                     e.get("sku","—"),state,e.get("seo","—")]):
                cell=QTableWidgetItem(text)
                if text in ("Chưa nhập","Chưa tìm"):cell.setData(Qt.UserRole,"neutral")
                if text=="Đã có nguồn":cell.setData(Qt.UserRole,"green")
                if text=="Thiếu ảnh":cell.setData(Qt.UserRole,"red")
                cell.setToolTip(e.get("error") or e.get("write_error") or "Nhấp đúp để mở · "+name)
                self.table.setItem(i,j,cell)
        self.next.setEnabled(bool(self.names))

    def resume(self):
        current=self.table.currentRow()
        if self.table.selectedItems() and current>=0:
            self.requested.emit(self.names[current])
            return
        for name in self.names:
            entry=self.entries[name]
            if not entry["written"] and (not entry["missing"] or entry.get("record")):
                self.requested.emit(name)
                return
        if self.names:self.requested.emit(self.names[0])


class ProjectActions:
    """Manager actions shared by import, writing and overview."""
    def init_projects(self,home,root):
        from auto_upload.projects import Projects
        from PySide6.QtWidgets import QMessageBox
        self.imports.photo.stage=self.stage_photos
        self.imports.photo.selector.activated.connect(self.choose_photo)
        self.project=None
        self.project_data={}
        try:
            self.projects=Projects(home,root/"output")
            self.pdf.ensure_project=self.ensure_pdf_project
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"Không đọc được danh sách dự án",str(exc))
            raise
        last=Path(self.settings.value("index",""))
        for path in [*sorted((root/"output").glob("*/metadata.json")),last]:
            if path.is_file():
                try:self.projects.register(path)
                except (OSError,ValueError,KeyError,TypeError):continue
        choices=list(self.projects.entries.values())
        selected=next((e for e in choices if Path(e["index"])==last and last.is_file()),None)
        if not selected and len(choices)==1:selected=choices[0]
        if selected:self.activate(selected)
        self.page(5)

    def ensure_pdf_project(self,source):
        return self.pdf.project_root is not None or self.new_project(kind="pdf",name=source.stem)

    def new_project(self,*,kind=None,name=""):
        from PySide6.QtWidgets import QMessageBox
        if not self.free():return False
        dialog=CreateProject(self.projects,self,kind,name)
        if not dialog.exec():return False
        try:
            if self.activate(self.projects.create(dialog.name.text(),dialog.kind.currentData()),overview=False):
                self.page(0)
                return True
        except (OSError,ValueError) as exc:QMessageBox.warning(self,"Không tạo được dự án",str(exc))
        return False

    def archive_project(self):
        from auto_upload.pdf.product_json import write_record
        if self.project and self.free():
            self.project["archived"]=not self.project.get("archived")
            write_record(self.projects.registry,self.projects.entries)
            self.picker.show_projects()

    def choose_folder(self):
        from PySide6.QtWidgets import QFileDialog,QMessageBox
        if not self.free():return
        directory=QFileDialog.getExistingDirectory(self,"Chọn thư mục chứa ảnh hoặc metadata.json")
        if not directory:return
        try:
            project=self.projects.add(Path(directory))
            from_import=self.stack.currentIndex()==0
            if self.activate(project) and from_import:self.page(0)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,"Chưa thể mở dự án",str(exc))

    def rename_project(self):
        from PySide6.QtWidgets import QInputDialog
        from auto_upload.pdf.product_json import write_record
        if not self.project:return
        name,ok=QInputDialog.getText(self,"Đổi tên dự án","Tên hiển thị",text=self.project["name"])
        if ok and name.strip():
            self.project["name"]=name.strip()
            write_record(self.projects.registry,self.projects.entries)
            self.picker.show_projects()
            self.show_project_title()

    def show_project_title(self):
        name=self.project["name"]
        self.setWindowTitle("Catalogue Studio   ·   "+name)
        self.project_title.setText("Dự án  ·  "+name)
        self.project_title.setToolTip(name)

    def open_source(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        if self.project:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.project["index"]).parent)))

    def open_progress(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        if self.project:
            directory=self.projects.progress_path(self.project).parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def rescan(self):
        if self.project:self.activate(self.project)

    def activate(self,entry,overview=True):
        from auto_upload.projects import identity
        from auto_upload.automation import records
        from PySide6.QtWidgets import QMessageBox
        if not self.free():
            self.picker.show_projects()
            return False
        index=Path(entry["index"])
        entry=self.projects.entries[identity(index)]
        photo=self.imports.photo
        try:
            if not index.is_file():raise ValueError(f"Thiếu dữ liệu dự án tại {index}")
            # Resolve every product path before switching the active workspace.
            products=list(self.store.indexed_products(index,records))
            if any(not isinstance(p,dict) for _,p in products):raise ValueError("JSON sản phẩm không hợp lệ.")
            data=self.projects.progress(entry,scan=True)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            self.picker.show_projects()
            QMessageBox.warning(self,"Không thể mở dự án",str(exc))
            return False
        if photo.photos and (self.project!=entry or photo.origin):
            if photo.dirty() and QMessageBox.question(self,"Đổi dự án","Bỏ phần chỉnh sửa ảnh chưa lưu? Kết quả tra cứu đã lưu vẫn được giữ.")!=QMessageBox.Yes:
                self.picker.show_projects()
                return False
            photo.reset()
        self.index,self.project,self.project_data=index,entry,data
        self.store.project_id=identity(index)
        self.show_project_title()
        self.report.setRowCount(0)
        self.report_stats.clear()
        self.review.filter.blockSignals(True)
        self.review.filter.setCurrentIndex(0)
        self.review.filter.blockSignals(False)
        self.status.setText("Đang mở · "+entry["name"])
        self.views.clear()
        self.selected.clear()
        self.group=""
        self.latest_links.clear()
        self.links_button.setText("Link bài đăng")
        self.query.clear()
        self.filter.setCurrentIndex(0)
        self.file_panel.query.clear()
        self.file_panel.mode.setCurrentIndex(0)
        photo.root=index.parent if entry["kind"]!="pdf" else photo.library_root
        photo.folder_mode=entry["kind"]=="folder"
        managed=entry.get("managed",False)
        for i,tab in enumerate(self.imports.tabs):
            tab.setVisible(not managed or i==int(entry["kind"]!="pdf"))
        self.pdf.project_root=index.parent if managed and entry["kind"]=="pdf" else None
        if entry["kind"]=="pdf":
            if self.pdf.root!=index.parent:self.pdf.open_results(index)
            self.imports.select(0)
        else:
            self.pdf.clear_project()
            self.imports.select(1)
        self.reload(products=products)
        self.gen_log.history(self.store.project_events((r["sku"] for r in self.items),limit=50,writing=True))
        self.review.refresh(reset=True)
        if overview:self.page(5)
        if entry["kind"]=="folder" and not data.get("managed") and any(
                not e.get("inbox") and not e.get("assets") and not e.get("missing") for e in data["files"].values()):
            from auto_upload.ui.photo_tasks import PhotoTask
            self.imports.board.run(PhotoTask(self.projects,entry,sources=[],options={"adopt":True}))
        return True

    def sync_project(self):
        if not self.project or self.imports.board.job:return
        try:
            self.projects.sync(self.project,self.items,self.project_data)
        except (OSError,ValueError) as exc:
            self.status.setText("Chưa lưu được tiến độ JSON · "+str(exc))

    def save_research(self,report,error):
        from auto_upload.pdf.product_json import write_record
        origin=self.imports.photo.origin
        if not origin or not self.project:return
        entry=self.project_data["files"][origin["file"]]
        if report:
            entry["report"]=report
            entry["hint"]=self.imports.photo.hint.text().strip()
            if report.get("search_error") and not report.get("label",{}).get("name"):error=report["warning"]
        if report and entry.get("id"):
            side=self.projects.progress_path(self.project).parent/"research"/f'{entry["id"]:06}.json'
            try:write_record(side,dict(name=origin["file"],report=report,sha256=entry.get("sha256")))
            except OSError as exc:self.imports.photo.status.setText(str(exc))
        entry["error"]=error
        entry["research"]=status(entry)
        try:write_record(self.projects.progress_path(self.project),self.project_data)
        except OSError as exc:self.imports.photo.status.setText("Không lưu được tiến độ · "+str(exc))
        from auto_upload.photo_store import active
        self.file_panel.refresh(active(self.project_data))
        self.build_groups()
        self.populate()
        self.refresh_photos()

    def stage_photos(self,paths,data):
        from auto_upload.pdf.product_json import write_record
        from PySide6.QtWidgets import QMessageBox
        if not self.free():return
        project=self.project
        photo=self.imports.photo
        try:
            if not project or project["kind"]=="pdf":
                index=photo.library_root/"metadata.json"
                index.parent.mkdir(parents=True,exist_ok=True)
                if not index.exists():write_record(index,[])
                project=self.projects.remember(index,"Thư viện ảnh","library")
            name=Path(paths[0]).name
            if project["kind"]=="folder":
                original=Path(project["folder"])/name
                if len(paths)==1 and Path(paths[0]).resolve()==original.resolve() and name in self.project_data["files"]:
                    self.choose_photo_name(name)
                    return
                name="Ảnh thêm/"+name
            name=self.projects.stage(project,data,name)
            photo.reset()
            if self.activate(project,overview=False):
                self.choose_photo_name(name)
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"Không nhập được ảnh",str(exc))

    def pending_photos(self):
        if not self.project or self.project["kind"]=="pdf":return []
        rows=[]
        for name,e in self.project_data["files"].items():
            if e.get("trashed") or e["missing"] or e.get("record"):continue
            label=e.get("report",{}).get("label",{})
            path=self.projects.paths(self.project,name,e)[0]
            state=self.imports.board.changes.get(name) or {"Chưa tìm":"Chờ tra cứu","Cần xác nhận":"Chờ xác nhận"}.get(status(e),status(e))
            rows.append(dict(pending=name,photo=path,path=path,name=label.get("name") or ("Chưa nhận diện · "+Path(name).name if e.get("report") else Path(name).stem),
                             sku=label.get("code") or "",state=state,status=state,group="Ảnh chờ xử lý",
                             subgroup=name,reason=status(e),error=e.get("error","") if status(e)=="Lỗi xử lý" else "",stt=e.get("id"),
                             price=None,due=None,score="—",valid=False,duplicate=False))
        return rows

    def refresh_photos(self):
        photo=self.imports.photo
        box=photo.selector
        box.clear()
        if self.project and self.project["kind"]!="pdf":
            for name,e in self.project_data["files"].items():
                if e.get("trashed") or e["missing"] and not e.get("record"):continue
                caption=status(e)
                box.addItem(f"{box.count()+1} · {Path(name).name}  —  {caption}",name)
        box.setVisible(bool(box.count()))
        box.setCurrentIndex(box.findData((photo.origin or {}).get("file")))
        photo.pick.setText("Thêm ảnh" if box.count() else "Chọn ảnh")
        self.imports.board.refresh()

    def choose_photo(self,i):
        box=self.imports.photo.selector
        if i>=0:self.choose_photo_name(box.itemData(i))

    def choose_photo_name(self,name):
        from auto_upload.projects import fingerprint,read
        from PySide6.QtWidgets import QMessageBox
        photo=self.imports.photo
        if not self.free():return
        e=self.project_data["files"][name]
        try:
            if (photo.origin or {}).get("file")==name:return
            origin=dict(file=name,sha256=e.get("sha256"))
            if e.get("record"):
                row=next(r for r in self.items if r["path"].name==Path(e["record"]).name)
                p=read(row["path"])
                angles=[row["photo"]]+[row["path"].parent/Path(n).name for n in p.get("Ảnh bổ sung",[])]
                if photo.load([p for p in angles if p.is_file()],origin):
                    photo.record=row["path"]
                    report=e.get("report") or p.get("Nghiên cứu ảnh",{}).get("result")
                    if report:photo.show_result(report)
                    photo.name.setText(row["name"])
                    photo.sku.setText(row["sku"])
                    photo.price.setText(str(row["price"] or ""))
                    photo.notes.setPlainText(p.get("Mô tả sản phẩm",""))
                    photo.status.setText("Đã lưu · Xem bài viết tại tab Sản phẩm")
                    photo.baseline=photo.snapshot()
                    photo.set_saved(True)
                return
            paths=self.projects.paths(self.project,name,e)
            if not e.get("assets") and not e.get("inbox") and paths[0].resolve().parent!=Path(self.project["folder"]).resolve():
                raise ValueError("Đường dẫn ảnh không hợp lệ.")
            if fingerprint(paths[0])!=e["sha256"]:raise ValueError("Ảnh đã thay đổi. Hãy bấm Quét lại.")
            if photo.load(paths,origin):
                photo.hint.setText(e.get("hint",""))
                if e.get("report"):photo.show_result(e["report"])
                if status(e)=="Lỗi xử lý":photo.status.setText(e["error"])
        except (OSError,ValueError,StopIteration) as exc:
            QMessageBox.warning(self,"Kiểm tra ảnh",str(exc) or "Không tìm thấy sản phẩm.")
        finally:
            photo.selector.setCurrentIndex(photo.selector.findData((photo.origin or {}).get("file")))

    def open_photo_file(self,name):
        if not self.free() or not self.project:return
        e=self.project_data["files"][name]
        if e.get("record"):
            self.page(1)
            self.inspect_sku(e["sku"])
            return
        self.page(0)
        self.imports.select(1)
        self.edit_photo(name)

    def edit_photo(self,name):
        if not self.free():return
        self.choose_photo_name(name)
        photo=self.imports.photo
        if (photo.origin or {}).get("file")==name:
            self.imports.dialog.setWindowTitle("Chi tiết ảnh   ·   "+Path(name).name)
            self.imports.navigation()
            self.imports.dialog.open()
