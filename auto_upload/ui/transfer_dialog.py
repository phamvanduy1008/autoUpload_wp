"""Project handoff runs off the UI thread with a separate database connection."""
from pathlib import Path
from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QCheckBox, QLineEdit, QDialogButtonBox,
    QFileDialog, QMessageBox, QProgressBar)
from auto_upload.catalogue_jobs import Registry
from auto_upload.projects import Projects
from auto_upload.transfer import export_zip, import_zip, inspect_zip
from auto_upload.ui.import_pane import label


class TransferJob(QThread):
    def __init__(self, manager, path, options, name=None):
        super().__init__(manager)
        self.home = manager.projects.root.parent
        self.output = manager.projects.output
        self.site = manager.store.site
        self.source = manager.project
        self.path, self.options, self.name = path, options, name
        self.error = None

    def run(self):
        try:
            projects = Projects(self.home, self.output)
            store = Registry(self.site, self.home/"desktop.sqlite")
            try:
                if self.name is None:
                    self.result = export_zip(projects,self.source,store,self.path,**self.options)
                else:
                    self.result = import_zip(projects,store,self.path,self.name,**self.options)
                    self.entries = projects.entries
            finally:
                store.close()
        except Exception as exc:
            self.error = str(exc)[:400] or type(exc).__name__


class Busy(QDialog):
    def reject(self):
        # Keep the manager locked until the worker has closed its files.
        pass


def counts(info):
    return (f'{info["products"]} sản phẩm  ·  {info["articles"]} bài viết  ·  '
            f'{info["approved"]} đã duyệt  ·  {info["links"]} liên kết web')


def transfer(manager, importing):
    if not manager.free() or (not importing and not manager.project):
        return
    title = "Nhập dự án" if importing else "Xuất dự án"
    dlg = QDialog(manager)
    dlg.setWindowTitle(title)
    dlg.setFixedWidth(510)
    box = QVBoxLayout(dlg)
    box.setSpacing(12)
    def check(text,checked=False):
        b=QCheckBox(text)
        b.setChecked(checked)
        box.addWidget(b)
        return b
    if importing:
        path,_=QFileDialog.getOpenFileName(manager,title,"","Catalogue Studio (*.zip)")
        if not path:return
        try:
            info=inspect_zip(path)
            suggested=info["name"]
            if not isinstance(suggested,str):raise ValueError()
        except Exception:
            QMessageBox.warning(manager,title,"ZIP hỏng hoặc không phải bản xuất Catalogue Studio.")
            return
        box.addWidget(label(counts(info),"heading"))
        box.addWidget(label("Tên dự án trên máy này"))
        name=QLineEdit(suggested)
        box.addWidget(name)
        tip=label("")
        box.addWidget(tip)
        if info["wholesale"] or info["pdf"]:
            box.addWidget(label("Gói có dữ liệu nội bộ. Kiểm tra trước khi chia sẻ tiếp."))
        approved=check(f'Giữ trạng thái duyệt ({info["approved"]} bài)',bool(info["approved"]))
        approved.setEnabled(bool(info["approved"]))
        box.addWidget(label("Chỉ giữ dấu duyệt nếu bạn tin tưởng người gửi. Dấu duyệt áp dụng cho kênh đang chọn."))
        history=check("Nhập liên kết và trạng thái đăng từ website gốc")
        history.setVisible(bool(info["links"]))
        history.setEnabled(bool(manager.store.site and manager.store.site==info["site"]))
        if info["links"]:
            box.addWidget(label(f'Kênh gốc · {info["site"]}. Chỉ nhập vào đúng kênh và giữ liên kết đã có.'))
    else:
        box.addWidget(label(manager.project["name"],"heading"))
        box.addWidget(label("Luôn gồm dữ liệu sản phẩm, giá bán lẻ và ảnh sản phẩm. Không kèm .env, khóa API hoặc cơ sở dữ liệu."))
        articles=check("Bài viết AI và SEO",True)
        approved=check("Trạng thái duyệt",True)
        articles.toggled.connect(approved.setEnabled)
        history=check("Lịch sử đăng · ID, trạng thái và lịch gần nhất theo SKU")
        history.setEnabled(bool(manager.store.site))
        is_pdf=manager.project["kind"]=="pdf"
        wholesale=check("Dữ liệu nội bộ · giá sỉ, chiết khấu và ảnh toàn dòng")
        wholesale.setVisible(is_pdf)
        pdf=check("Kèm PDF gốc (có thể chứa giá sỉ)")
        pdf.setVisible(is_pdf)
        pdf.setEnabled(False)
        wholesale.toggled.connect(pdf.setEnabled)
        box.addWidget(label("Mặc định chỉ xuất dữ liệu cho khách. Kiểm tra thông tin trong mô tả và hình ảnh trước khi gửi."))
    buttons=QDialogButtonBox()
    buttons.addButton("Hủy",QDialogButtonBox.RejectRole)
    ok=buttons.addButton(title,QDialogButtonBox.AcceptRole)
    ok.setObjectName("primary")
    box.addWidget(buttons)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    if importing:
        def validate_name(text):
            try:
                tip.setText(str(manager.projects.destination(text)))
                ok.setEnabled(True)
            except (ValueError,OSError) as exc:
                tip.setText(str(exc))
                ok.setEnabled(False)
        name.textChanged.connect(validate_name)
        validate_name(name.text())
    if not dlg.exec():return
    options=dict(approvals=approved.isChecked() and approved.isEnabled(),history=history.isChecked())
    if importing:
        options["checksum"]=info["checksum"]
    else:
        options.update(articles=articles.isChecked(),wholesale=wholesale.isChecked(),
                       pdf=pdf.isEnabled() and pdf.isChecked())
        if options["wholesale"] and QMessageBox.question(manager,title,
                "Gói này sẽ chứa thông tin thương mại nội bộ. Tiếp tục xuất?",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        path,_=QFileDialog.getSaveFileName(manager,title,"Catalogue.zip","Catalogue Studio (*.zip)",
                                          options=QFileDialog.DontConfirmOverwrite)
        if not path:return
        if not path.lower().endswith(".zip"):path+=".zip"
        if Path(path).exists():
            QMessageBox.warning(manager,title,"Tệp đã tồn tại. Vui lòng chọn tên ZIP mới.")
            return
    wait=Busy(manager)
    wait.setWindowTitle(title)
    wait.setWindowFlag(Qt.WindowCloseButtonHint,False)
    wait.setMinimumWidth(390)
    layout=QVBoxLayout(wait)
    layout.addWidget(label("Đang kiểm tra và nhập dữ liệu…" if importing else "Đang đóng gói và kiểm tra ZIP…"))
    bar=QProgressBar()
    bar.setRange(0,0)
    layout.addWidget(bar)
    job=TransferJob(manager,Path(path),options,name.text() if importing else None)
    job.finished.connect(wait.accept)
    job.start()
    wait.exec()
    job.wait()
    job.deleteLater()
    if job.error:
        QMessageBox.warning(manager,title,job.error)
        return
    if importing:
        project,stats=job.result
        manager.projects.entries=job.entries
        manager.activate(project)
        location=Path(project["index"]).parent
    else:
        stats,location=job.result,path
    QMessageBox.information(manager,title,counts(stats)+"\n"+str(location))
