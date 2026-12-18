"""Import into the current project. File inspection and hashing run off the GUI thread."""
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFileDialog,QCheckBox,
    QListWidget,QAbstractItemView,QApplication,QButtonGroup,QMessageBox,QPushButton,QLabel)
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut,QKeySequence,QImageReader,QPixmap
from auto_upload.ui.import_pane import action,label


class UploadDialog(QDialog):
    def __init__(self,name,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Thêm ảnh vào dự án")
        self.setAcceptDrops(True)
        self.resize(620,520)
        self.cache=TemporaryDirectory()
        self.paths=[]
        box=QVBoxLayout(self)
        box.setContentsMargins(22,20,22,20)
        box.setSpacing(12)
        box.addWidget(label(name,"sectionTitle"))
        bar=QHBoxLayout()
        box.addLayout(bar)
        bar.addWidget(action("Chọn ảnh",self.files))
        bar.addWidget(action("Chọn thư mục",self.folder))
        bar.addWidget(action("Dán ảnh  ·  Ctrl + V",self.paste))
        self.shortcut=QShortcut(QKeySequence.Paste,self)
        self.shortcut.activated.connect(self.paste)
        self.empty=label("Kéo ảnh hoặc thư mục vào đây\n\nJPG, PNG, WebP  ·  Tối đa 40 MP mỗi ảnh","emptyHint")
        self.empty.setAlignment(Qt.AlignCenter)
        box.addWidget(self.empty,1)
        self.list=QListWidget()
        self.list.hide()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        preview=QHBoxLayout()
        box.addLayout(preview,1)
        preview.addWidget(self.list,1)
        self.picture=QLabel()
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setFixedSize(180,135)
        self.list.currentRowChanged.connect(self.display)
        preview.addWidget(self.picture)
        self.remove=action("Bỏ tệp đã chọn khỏi danh sách",self.exclude)
        self.remove.hide()
        box.addWidget(self.remove)
        modes=QHBoxLayout()
        box.addLayout(modes)
        self.buttons=QButtonGroup(self)
        self.single=QPushButton("Mỗi ảnh một sản phẩm")
        self.group=QPushButton("Gộp 1 sản phẩm · tối đa 6 ảnh")
        for b in (self.single,self.group):
            b.setObjectName("importTab")
            b.setCheckable(True)
            self.buttons.addButton(b)
            modes.addWidget(b,1)
        self.single.setChecked(True)
        self.recursive=QCheckBox("Bao gồm thư mục con")
        self.auto=QCheckBox("Gửi ảnh mới cho Gemini để nghiên cứu ngay sau khi nhập")
        for w in [self.recursive,self.auto]:box.addWidget(w)
        box.addWidget(label("Ảnh được sao chép vào dự án. Bỏ qua ảnh trùng và giữ nguyên bản gốc.","summary"))
        bar=QHBoxLayout()
        box.addLayout(bar)
        self.count=label("")
        bar.addWidget(self.count,1)
        bar.addWidget(action("Hủy",self.reject))
        self.upload=action("Nhập ảnh",self.accept,"primary")
        bar.addWidget(self.upload)
        self.add([])

    def files(self):
        paths,_=QFileDialog.getOpenFileNames(self,"Chọn ảnh","","Ảnh (*.png *.jpg *.jpeg *.webp)")
        self.add(paths)

    def folder(self):
        path=QFileDialog.getExistingDirectory(self,"Chọn thư mục ảnh")
        if path:self.add([path])

    def add(self,items):
        self.paths=list(dict.fromkeys(self.paths+[Path(p) for p in items]))
        self.list.clear()
        for i,p in enumerate(self.paths):
            self.list.addItem(p.name)
            self.list.item(i).setToolTip(str(p))
        self.list.setCurrentRow(0)
        self.picture.setVisible(bool(self.paths))
        self.empty.setVisible(not self.paths)
        for w in (self.list,self.remove):w.setVisible(bool(self.paths))
        self.upload.setEnabled(bool(self.paths))
        self.upload.setText("Nhập ảnh" if not self.paths else f"Nhập {len(self.paths)} mục")
        self.count.setText(f"{len(self.paths)} mục đã chọn")

    def display(self,i):
        self.picture.clear()
        if i<0 or i>=len(self.paths):return
        p=self.paths[i]
        if p.is_dir():
            self.picture.setText("Thư mục ảnh")
            return
        reader=QImageReader(str(p))
        reader.setAutoTransform(True)
        size=reader.size()
        if size.isValid() and size.width()*size.height()<=40_000_000:
            reader.setScaledSize(size.scaled(self.picture.size(),Qt.KeepAspectRatio))
            self.picture.setPixmap(QPixmap.fromImage(reader.read()))
        else:self.picture.setText("Không đọc được ảnh")

    def exclude(self):
        self.paths=[p for i,p in enumerate(self.paths) if not self.list.item(i).isSelected()]
        self.add([])

    def paste(self):
        cb=QApplication.clipboard()
        if cb.mimeData() and cb.mimeData().hasUrls():
            self.add([u.toLocalFile() for u in cb.mimeData().urls() if u.isLocalFile()])
            return
        path=Path(self.cache.name)/f"Ảnh dán {len(list(Path(self.cache.name).iterdir()))+1}.png"
        if cb.image().save(str(path)):self.add([path])
        else:QMessageBox.information(self,"Dán ảnh","Chưa có ảnh trong bộ nhớ tạm.")

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction()

    def dropEvent(self,event):
        self.add([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
        event.acceptProposedAction()
