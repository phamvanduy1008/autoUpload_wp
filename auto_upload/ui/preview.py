import sys
from auto_upload import ROOT
import json
from pathlib import Path
from PySide6.QtCore import QProcess,QUrl
from PySide6.QtGui import QPixmap,QPainter,QPen,QColor,QDesktopServices,QFontDatabase
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,
    QPushButton,QFileDialog,QLabel,QScrollArea,QSpinBox,QDoubleSpinBox,QListWidget,
    QMessageBox,QCheckBox,QComboBox)
from auto_upload.pdf.engine import folder,connect,pdf
from auto_upload.pdf.product_images import product_path


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        for font in ("segoeui.ttf","segoeuib.ttf"):
            QFontDatabase.addApplicationFont("C:/Windows/Fonts/"+font)
        self.setWindowTitle("Catalogue • Cắt dòng PDF")
        self.resize(1260,860)
        self.doc = self.db = self.proc = None
        self.rows = []
        self.current = None
        widget = QWidget()
        self.setCentralWidget(widget)
        layout = QVBoxLayout(widget)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.buttons = []
        def button(parent,name,fn):
            b = QPushButton(name)
            b.clicked.connect(fn)
            parent.addWidget(b)
            self.buttons.append(b)
        button(bar,"Mở PDF",self.choose)
        button(bar,"Quét bảng",lambda:self.start("scan"))
        button(bar,"Cắt / Tiếp tục",lambda:self.start("all"))
        button(bar,"Thử lại lỗi",lambda:self.start("retry"))
        self.debug = QCheckBox("Xuất overlay")
        bar.addWidget(self.debug)
        bar.addWidget(QLabel("Tiến trình"))
        self.workers = QSpinBox()
        self.workers.setRange(1,4)
        self.workers.setValue(2)
        bar.addWidget(self.workers)
        button(bar,"Mở kết quả",lambda: self.doc and QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root))))
        body = QHBoxLayout()
        layout.addLayout(body,1)
        side = QVBoxLayout()
        body.addLayout(side)
        self.page = QSpinBox()
        self.page.setPrefix("Trang  ")
        self.page.setMinimum(1)
        self.page.valueChanged.connect(self.refresh)
        side.addWidget(self.page)
        self.jump = QComboBox()
        self.jump.activated.connect(self.go)
        side.addWidget(self.jump)
        self.list = QListWidget()
        self.list.setFixedWidth(325)
        self.list.currentRowChanged.connect(self.pick)
        side.addWidget(self.list)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setFixedWidth(325)
        side.addWidget(self.info)
        self.edges = []
        for label in ("Mép trên","Mép dưới"):
            spin = QDoubleSpinBox()
            spin.setDecimals(3)
            spin.setPrefix(label+"   ")
            spin.setSuffix(" pt")
            spin.setSingleStep(.25)
            spin.valueChanged.connect(self.paint_page)
            side.addWidget(spin)
            self.edges.append(spin)
        button(side,"Lưu đường cắt và xuất lại dòng",self.save)
        button(side,"Tách ảnh sản phẩm còn thiếu",lambda:self.start("images"))
        pair = QHBoxLayout()
        side.addLayout(pair)
        button(pair,"Xem toàn dòng",lambda:self.show_png())
        button(pair,"Xem ảnh sản phẩm",lambda:self.show_png(True))
        data_bar = QHBoxLayout()
        side.addLayout(data_bar)
        button(data_bar,"Xuất JSON",lambda:self.start("json"))
        button(data_bar,"Xem JSON",self.show_json)
        article_bar = QHBoxLayout()
        side.addLayout(article_bar)
        button(article_bar,"Viết lại bằng Gemini",self.write_article)
        button(article_bar,"Preview và SEO",self.article_preview)
        self.article_path = None
        self.scroll = QScrollArea()
        self.canvas = QLabel()
        self.scroll.setWidget(self.canvas)
        body.addWidget(self.scroll,1)
        self.status = QLabel("Mở catalogue để bắt đầu")
        layout.addWidget(self.status)
        self.setStyleSheet("QMainWindow,QScrollArea{background:#e8edf3} QWidget{font:10pt 'Segoe UI';color:#143251} QPushButton{padding:8px;background:#10695f;color:white;border-radius:5px} QPushButton:disabled{background:#8998a6} QListWidget,QSpinBox,QDoubleSpinBox,QComboBox{background:white;padding:6px;border:1px solid #bdccd8} QListWidget::item{padding:5px} QListWidget::item:selected{background:#bde9e0;color:#143251}")

    def choose(self):
        path,_ = QFileDialog.getOpenFileName(self,"Mở catalogue","","PDF (*.pdf)")
        if path:
            self.load(path)

    def load(self,path):
        doc = pdf.open(path)
        if doc.needs_pass or not len(doc):
            QMessageBox.warning(self,"PDF","PDF bị khóa hoặc không có trang.")
            doc.close()
            return
        if self.doc:
            self.doc.close()
            self.db.close()
        self.source = Path(path).resolve()
        self.root = folder(self.source)
        self.doc,self.db = doc,connect(self.root)
        self.page.setMaximum(len(doc))
        self.page.setSuffix(f" / {len(doc)}")
        self.page.setValue(1)
        self.status.setText(self.source.name)
        self.refresh()
        if self.db.execute("SELECT count(*) FROM pages").fetchone()[0]!=len(doc):
            self.start("scan")

    def go(self,index):
        if index>0:
            page,key = self.jump.itemData(index)
            self.page.setValue(page)
            self.list.setCurrentRow(next(i for i,r in enumerate(self.rows) if r["id"]==key))

    def refresh(self,*args):
        if not self.doc:
            return
        n = self.page.value()
        p = self.doc[n-1]
        if p.rotation:
            p.set_rotation(0)
        self.scale = max(1.0,(self.scroll.viewport().width()-22)/p.rect.width)
        self.base = QPixmap()
        self.base.loadFromData(p.get_pixmap(matrix=pdf.Matrix(self.scale,self.scale)).tobytes())
        self.jump.clear()
        self.jump.addItem("Đến dòng cần kiểm tra…")
        for r in self.db.execute("SELECT * FROM rows WHERE flags!='' OR status='error' OR image_status='error' OR json_status='error'"):
            self.jump.addItem(f'Tr. {r["page"]} • {r["stt"] or "?"} • {r["flags"] or "Lỗi"}',(r["page"],r["id"]))
        self.list.clear()
        self.rows = list(self.db.execute("SELECT * FROM rows WHERE page=? ORDER BY id",(n,)))
        for r in self.rows:
            self.list.addItem(f'{r["section"][:3]}  /  {r["stt"] or "?"}    {r["sku"] or "—"}    {r["status"]} {"⚠" if r["flags"] else ""}')
        self.info.setText("Chưa nhận diện được dòng")
        if self.rows:
            self.list.setCurrentRow(0)
        else:
            self.paint_page()

    def pick(self,i):
        self.current = self.rows[i] if i>=0 else None
        if not self.current:
            return
        r = self.current
        box = json.loads(r["box"])
        cells = json.loads(r["cells"]) if "cells" in r.keys() else []
        note = "\nPNG giữ trọn ô chung với các STT " + ", ".join(
            str(n) for n in dict.fromkeys(n for c in cells for n in c["shared_stt"])
        ) if cells else ""
        self.info.setText(r["title"]+"\n"+r["flags"]+" "+r["error"]+note+
                          "\nẢnh sản phẩm • "+r["image_status"]+" "+r["image_error"]+
                          "\nJSON • "+r["json_status"]+" "+r["json_error"])
        for spin,v in zip(self.edges,[box[1],box[3]]):
            spin.blockSignals(True)
            spin.setMaximum(self.doc[r["page"]-1].rect.height)
            spin.setValue(v)
            spin.blockSignals(False)
        self.paint_page()
        self.scroll.ensureVisible(0,int((box[1]+box[3])*self.scale/2),0,155)

    def paint_page(self,*args):
        pix = self.base.copy()
        painter = QPainter(pix)
        for r in self.rows:
            x,y,u,v = json.loads(r["box"])
            selected = r==self.current
            if selected:
                y,v = [s.value() for s in self.edges]
            painter.setPen(QPen(QColor("#e23b24" if selected else "#0c9883"),3 if selected else 1))
            painter.drawRect(*(round(a*self.scale) for a in (x,y,u-x,v-y)))
        painter.end()
        self.canvas.setPixmap(pix)
        self.canvas.adjustSize()

    def article_preview(self,path=None):
        if not path and not self.current:
            return
        if not path:
            path = (self.root/self.current["path"]).with_suffix(".json")
        try:
            from auto_upload.ui.article_preview import show
            show(self,path)
        except FileNotFoundError:
            self.status.setText("Cần xuất JSON và viết bài bằng Gemini trước khi xem.")
        except ValueError as exc:
            QMessageBox.warning(self,"Kiểm tra nội dung",str(exc))

    def write_article(self):
        if not self.current or self.proc:
            return
        sku = self.current["sku"]
        if not sku or self.current["json_status"]!="done":
            self.status.setText("Chọn một sản phẩm có SKU và đã xuất JSON.")
            return
        self.article_path = (self.root/self.current["path"]).with_suffix(".json")
        self.launch([str(ROOT / "automation.py"),"gemini","generate",
                     "--index",str(self.root/"metadata.json"),"--sku",sku,"--limit","1","--force"])

    def show_json(self):
        if self.current:
            path = (self.root/self.current["path"]).with_suffix(".json")
            if path.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            else:
                self.status.setText("Chưa có dữ liệu. Chọn Xuất JSON.")

    def show_png(self,product=False):
        if self.current:
            path = self.root/self.current["path"]
            if product:
                path = product_path(path)
            if path.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            else:
                self.status.setText("Chưa xuất ảnh cho dòng này.")

    def save(self):
        if not self.current:
            return
        a,b = [s.value() for s in self.edges]
        if b<=a:
            QMessageBox.warning(self,"Đường cắt","Mép dưới phải lớn hơn mép trên.")
            return
        key = self.current["id"]
        box = json.loads(self.current["box"])
        box[1],box[3] = a,b
        with self.db:
            self.db.execute("UPDATE rows SET box=?,status='pending',image_status='pending',json_status='pending' WHERE id=?",(json.dumps(box),key))
        self.start("all",key)

    def start(self,mode,key=None):
        if not self.doc or self.proc:
            return
        args = [str(ROOT / "engine.py"),str(self.source),"--mode",mode,
                "--workers",str(self.workers.value())]
        if key:
            args += ["--id",str(key)]
        if self.debug.isChecked():
            args.append("--debug")
        self.launch(args)

    def launch(self,args):
        from PySide6.QtCore import QProcessEnvironment
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING","utf-8")
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.progress)
        self.proc.finished.connect(self.finished)
        for b in self.buttons:
            b.setEnabled(False)
        self.status.setText("Đang xử lý…")
        python = Path(sys.executable).with_name("python.exe")
        self.proc.start(str(python) if python.exists() else sys.executable,args)

    def progress(self):
        lines = bytes(self.proc.readAllStandardOutput()).decode(errors="replace").splitlines()
        if lines:
            self.status.setText(lines[-1])

    def finished(self,code,*args):
        self.proc.deleteLater()
        self.proc = None
        for b in self.buttons:
            b.setEnabled(True)
        index = self.list.currentRow()
        self.refresh()
        if index>=0:
            self.list.setCurrentRow(index)
        article,self.article_path = self.article_path,None
        if code:
            QMessageBox.warning(self,"Lỗi xử lý",self.status.text())
        elif article:
            self.article_preview(article)

    def closeEvent(self,event):
        if self.proc:
            self.status.setText("Đang xử lý, vui lòng đợi trước khi đóng.")
            event.ignore()
        else:
            event.accept()


if __name__=="__main__":
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    files = list(ROOT.glob("*.pdf"))
    if len(sys.argv)>1 or len(files)==1:
        w.load(sys.argv[1] if len(sys.argv)>1 else files[0])
    sys.exit(app.exec())

