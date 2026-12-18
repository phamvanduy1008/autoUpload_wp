"""Local PDF selection, extraction and image inspection."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QProcess, QProcessEnvironment
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QListWidget,
    QLineEdit, QComboBox, QGraphicsView, QGraphicsScene, QSplitter, QMessageBox,
    QFileDialog, QStackedWidget
)
from auto_upload import ROOT
from auto_upload.ui.theme import role
from auto_upload.pdf.engine import folder, pdf


class Viewer(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setToolTip("Cuộn để phóng to / thu nhỏ · Kéo để di chuyển · Nhấp đúp để vừa khung")

    def fit(self):
        if self.scene().items():
            self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def mouseDoubleClickEvent(self, event):
        self.fit()

    def wheelEvent(self, event):
        dy = event.angleDelta().y()
        if dy:
            ratio = 1.2 if dy > 0 else 1/1.2
            if 0.02 < self.transform().m11() * ratio < 16:
                self.scale(ratio, ratio)
        event.accept()


class PdfPane(QWidget):
    saved = Signal(object)
    busy = Signal(bool)

    def __init__(self):
        super().__init__()
        self.source = self.doc = self.proc = self.root = None
        self.project_root = self.ensure_project = None
        self.rows = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.pick = QPushButton("Chọn PDF")
        self.cut = QPushButton("Cắt và lưu")
        self.pick.setObjectName("primary")
        self.cut.setEnabled(False)
        self.pick.clicked.connect(self.choose)
        self.cut.clicked.connect(self.start)
        bar.addWidget(self.pick)
        bar.addWidget(self.cut)
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.info.setMinimumWidth(0)
        self.info.setWordWrap(True)
        bar.addSpacing(8)
        bar.addWidget(self.info, 1)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        empty = QLabel("Chọn một file PDF để xem trước\n\nSau khi cắt, chọn từng dòng để xem ảnh đã lưu.")
        empty.setAlignment(Qt.AlignCenter)
        empty.setObjectName("emptyHint")
        self.stack.addWidget(empty)
        split = QSplitter()
        self.stack.addWidget(split)
        side = QWidget()
        left = QVBoxLayout(side)
        left.setContentsMargins(0, 0, 6, 0)
        self.mode = QComboBox()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        self.list.setSpacing(2)
        for widget in (self.mode, self.search, self.list):
            left.addWidget(widget)
        split.addWidget(side)
        self.view = Viewer()

        right = QWidget()
        panel = QVBoxLayout(right)
        panel.setContentsMargins(4,0,0,0)
        self.caption=QLabel()
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setObjectName("sectionTitle")
        self.caption.setWordWrap(True)
        panel.addWidget(self.caption)
        panel.addWidget(self.view,1)
        hint=QLabel("Cuộn để phóng to  ·  Kéo để di chuyển  ·  Nhấp đúp để vừa khung")
        hint.setObjectName("status")
        panel.addWidget(hint)
        split.addWidget(right)
        split.setChildrenCollapsible(False)
        split.setStretchFactor(1, 1)
        split.setSizes([310, 960])
        self.mode.currentIndexChanged.connect(self.rebuild)
        self.search.textChanged.connect(self.filter)
        self.list.currentRowChanged.connect(self.display)

    def choose(self):
        file, _ = QFileDialog.getOpenFileName(self, "Chọn PDF", "", "PDF (*.pdf)")
        if file:
            self.load(file)

    def load(self, path):
        if self.proc:
            return
        doc = None
        try:
            source = Path(path).resolve()
            doc = pdf.open(source)
            if not doc.is_pdf or doc.needs_pass or not len(doc):
                raise ValueError("PDF bị khóa hoặc không có trang.")
            if self.ensure_project and not self.ensure_project(source):
                doc.close()
                return
            if self.project_root is not None:
                from auto_upload.projects import store_pdf
                saved=store_pdf(self.project_root,source)
                if source!=saved:
                    doc.close()
                    doc=None
                    source=saved
                    doc=pdf.open(source)
                root=self.project_root
            else:
                root=folder(source)
        except Exception as exc:
            if doc is not None:
                doc.close()
            QMessageBox.warning(self, "Không mở được PDF", str(exc))
            return
        if self.doc is not None:
            self.doc.close()
        self.source, self.doc, self.root = source, doc, root
        role(self.pick,"")
        role(self.cut,"primary")
        self.cut.setEnabled(True)
        self.refresh()

    def clear_project(self):
        if self.doc is not None:self.doc.close()
        self.pick.setVisible(True)
        self.cut.setVisible(True)
        self.doc=self.source=self.root=None
        self.rows=[]
        self.mode.clear()
        self.rebuild()
        self.stack.setCurrentIndex(0)
        self.view.scene().clear()
        self.info.clear()
        self.info.setToolTip("")
        self.cut.setEnabled(False)
        role(self.pick,"primary")
        role(self.cut,"")

    def open_results(self, index):
        root = index.parent.resolve()
        if self.root == root:
            return
        if self.doc is not None:
            self.doc.close()
        self.doc = self.source = None
        self.root = root
        role(self.pick,"primary")
        role(self.cut,"")
        self.cut.setEnabled(False)
        self.refresh()
        imported = self.project_root==root and json.loads((root/"project.json").read_text("utf8")).get("imported")
        self.pick.setVisible(not imported)
        self.cut.setVisible(not imported)
        if imported:
            note = "  ·  PDF gốc trong thư mục dự án" if (root/"original.pdf").is_file() else ""
            self.info.setText(f"Đã nhập từ ZIP  ·  {len(self.rows)} sản phẩm{note}")
        elif self.project_root==root and (root/"source.pdf").is_file():
            self.load(root/"source.pdf")
            if self.rows:
                self.mode.setCurrentIndex(self.mode.findData("images"))
        elif self.project_root==root:
            self.info.setText(f"Chọn PDF để lưu vào {root.name}")

    def refresh(self, images=False):
        index = self.root / "metadata.json"
        self.rows = []
        invalid = False
        if index.is_file():
            try:
                self.rows = json.loads(index.read_text(encoding="utf-8-sig"))
            except (ValueError, OSError):
                invalid = True
        self.mode.blockSignals(True)
        self.mode.clear()
        if self.doc is not None:
            self.mode.addItem(f"Trang PDF ({len(self.doc)})", "pdf")
        if self.rows:
            self.mode.addItem(f"Ảnh đã cắt ({len(self.rows)})", "images")
            if images:
                self.mode.setCurrentIndex(self.mode.count()-1)
        self.mode.blockSignals(False)
        self.stack.setCurrentIndex(int(bool(self.mode.count())))
        self.rebuild()
        self.info.setToolTip(str(self.root))
        name = self.source.name if self.source else self.root.name
        if invalid:
            self.info.setText("Không đọc được kết quả cũ. Hãy chọn PDF và cắt lại.")
        elif images:
            if not self.rows:
                self.info.setText("Không tìm thấy dòng sản phẩm trong PDF.")
                return
            count = sum(r["status"] == "done" for r in self.rows)
            photos = sum(r["image_status"] == "done" for r in self.rows)
            self.info.setText(f"{count}/{len(self.rows)} ảnh dòng · {photos} ảnh sản phẩm · {self.root}")
            self.saved.emit(index)
        else:
            self.info.setText(name if self.source else f"Đã lưu   ·   {len(self.rows)} dòng sản phẩm")

    def rebuild(self):
        pages = self.mode.currentData() == "pdf"
        self.list.blockSignals(True)
        self.list.clear()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.search.setPlaceholderText("Tìm số trang" if pages else "Tìm STT, SKU hoặc nhóm")
        if pages:
            self.list.addItems([f"Trang {n+1}" for n in range(len(self.doc))])
        else:
            for row in self.rows:
                stt = row["stt"] if row["stt"] is not None else "—"
                self.list.addItem(f'Tr. {row["page"]}   ·   {stt}   ·   {row["sku"] or "—"}')
                self.list.item(self.list.count()-1).setToolTip(row["path"])
        self.list.blockSignals(False)
        self.list.setCurrentRow(0)

    def filter(self, text):
        query = text.strip().casefold()
        first = -1
        for i in range(self.list.count()):
            item = self.list.item(i)
            if query.isdecimal():
                number = query.lstrip("0") or "0"
                if self.mode.currentData() == "pdf":
                    match = str(i+1) == number
                else:
                    row = self.rows[i]
                    sku = str(row["sku"] or "")
                    match = str(row["stt"]) == number or query == sku or (len(query)>4 and query in sku)
            else:
                match = query in (item.text() + " " + item.toolTip()).casefold()
            item.setHidden(not match)
            if match and first < 0:
                first = i
        self.list.setCurrentRow(first)

    def display(self, i):
        scene = self.view.scene()
        scene.clear()
        if i < 0:
            self.caption.setText("Không tìm thấy sản phẩm")
            scene.addText("Không có kết quả")
            self.view.resetTransform()
            self.view.setSceneRect(scene.itemsBoundingRect())
            return
        if self.mode.currentData() == "pdf":
            self.caption.setText(f"Trang {i+1} / {len(self.doc)}")
            page = self.doc[i]
            scale = min(2.4, 3000/max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), colorspace=pdf.csRGB, alpha=False)
            pixels = pix.samples
            img = QImage(pixels, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
            scene.addPixmap(QPixmap.fromImage(img))
        else:
            row = self.rows[i]
            name = ""
            try:
                record=(self.root/row["json_path"]).resolve()
                if record.is_relative_to(self.root):
                    name=json.loads(record.read_text("utf-8-sig")).get("Tên sản phẩm","")
            except (KeyError,OSError,ValueError):
                pass
            self.caption.setText(f'{row["stt"]}   ·   {name or row["sku"] or "Sản phẩm"}')
            y = 0
            for key, title in (("path", "Ảnh toàn dòng"), ("image_path", "Ảnh sản phẩm")):
                if not row.get(key):continue
                path = (self.root / row[key]).resolve()
                pix = QPixmap(str(path)) if path.is_relative_to(self.root) else QPixmap()
                label = title if not pix.isNull() else title + " · Chưa có ảnh"
                text=scene.addText(label)
                font=text.font()
                font.setPixelSize(19)
                text.setFont(font)
                text.setDefaultTextColor(self.view.palette().text().color())
                text.setPos(0,y)
                y += 40
                if not pix.isNull():
                    width = 1100 if key == "path" else min(320, pix.width()*2.5)
                    item = scene.addPixmap(pix)
                    item.setTransformationMode(Qt.SmoothTransformation)
                    item.setScale(width/pix.width())
                    item.setPos((1100-width)/2, y)
                    y += pix.height()*item.scale()+24

        self.view.setSceneRect(scene.itemsBoundingRect().adjusted(-14,-14,14,14))
        self.view.fit()

    def start(self):
        if self.proc or not self.doc:
            return
        if not (self.root/"progress.sqlite").exists():
            from auto_upload.pdf.layouts import preview
            from auto_upload.ui.column_dialog import ColumnDialog
            try:
                match=preview(self.doc)
                if match and not ColumnDialog(*match,self).exec():return
            except (OSError,ValueError) as exc:
                QMessageBox.warning(self,"Đọc tiêu đề PDF",str(exc))
                return
        proc = self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        proc.setProcessEnvironment(env)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self.progress)
        proc.finished.connect(self.finish)
        proc.errorOccurred.connect(self.failed)
        self.busy.emit(True)
        self.pick.setEnabled(False)
        self.cut.setEnabled(False)
        self.info.setText("Đang đọc bảng…")
        entry="--pdf-worker" if getattr(sys,"frozen",False) else str(ROOT/"engine.py")
        proc.start(sys.executable, [entry, str(self.source)])

    def progress(self):
        lines = bytes(self.proc.readAllStandardOutput()).decode(errors="replace").splitlines()
        if lines:
            self.info.setText(lines[-1].replace("Scan ", "Đang đọc trang ").replace("PNG ", "Đang lưu ảnh "))

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.info.setText(self.proc.errorString())
            self.finish(1)

    def finish(self, code, *args):
        self.proc.deleteLater()
        self.proc = None
        self.busy.emit(False)
        self.pick.setEnabled(True)
        self.cut.setEnabled(True)
        if code:
            QMessageBox.warning(self, "Không cắt được PDF", self.info.text())
        else:
            self.refresh(images=True)

    def closeEvent(self, event):
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        super().closeEvent(event)
