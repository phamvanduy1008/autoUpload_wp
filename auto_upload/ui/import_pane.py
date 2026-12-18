"""Import workspace. Research never modifies the product list until confirmed."""
from pathlib import Path
from hashlib import sha256
from urllib.parse import urlencode
from auto_upload.ui.theme import role
from PIL.Image import DecompressionBombError as ImageError
from PySide6.QtCore import Qt, QThread, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap, QIcon
from PySide6.QtWidgets import (QWidget,QHBoxLayout,QVBoxLayout,QLabel,QPushButton,
    QLineEdit,QPlainTextEdit,QFileDialog,QCheckBox,QScrollArea,QStackedWidget,
    QComboBox,QSplitter,QListWidget,QListWidgetItem,QMessageBox,QFrame)
from auto_upload import ROOT
from auto_upload.content.photo_import import images,research,save_photo
from auto_upload.ui.pdf_pane import Viewer


def label(text,style="status"):
    item=QLabel(text)
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(style)
    item.setWordWrap(True)
    return item


def action(text,slot,style=""):
    item=QPushButton(text)
    item.setObjectName(style)
    item.clicked.connect(slot)
    return item


class ResearchJob(QThread):
    progress=Signal(str)

    def __init__(self,photos,hint,model,fallback,cached=None,*,revision=None):
        super().__init__()
        self.args=photos,hint,model,fallback
        self.cached=cached
        self.revision=revision
        self.report=None
        self.error=""

    def run(self):
        from google import genai
        from google.genai import types
        from auto_upload.catalogue_jobs import secret,friendly
        from auto_upload.content.batch_rate import BatchRate
        photos,hint,model,fallback=self.args
        rate=BatchRate()
        client=None
        try:
            opts=types.HttpOptions(timeout=45000,retry_options=types.HttpRetryOptions(attempts=1))
            client=genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=opts)
            self.report=research(client,rate,model,fallback,photos,hint,
                                 lambda *parts:self.progress.emit(" · ".join(parts)),cached=self.cached,
                                 revision=self.revision)
        except Exception as exc:
            self.error=friendly(exc)
        finally:
            rate.close(client)
            if client:client.close()


class PhotoPane(QWidget):
    saved=Signal(object)
    busy=Signal(bool)
    researched=Signal(object,str)

    def __init__(self,config,root=None):
        super().__init__()
        self.config=config
        self.root=root or ROOT/"output"/"photo-library"
        self.library_root=self.root
        self.folder_mode=False
        self.origin=None
        self.pending_revision=False
        self.photos=[]
        self.checks=[]
        self.report={}
        self.job=None
        self.setAcceptDrops(True)
        self.setAutoFillBackground(True)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,10,0,0)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        self.pick=action("Chọn ảnh",self.choose,"primary")
        bar.addWidget(self.pick)
        self.stage=None
        self.selector=QComboBox()
        self.selector.setMinimumWidth(230)
        self.selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setMaxVisibleItems(16)
        self.selector.hide()
        bar.addWidget(self.selector,2)
        self.info=label("JPG, PNG, WebP   ·   Tối đa 6 góc chụp của cùng một sản phẩm")
        bar.addWidget(self.info,1)
        split=QSplitter()
        layout.addWidget(split,1)
        left=QWidget()
        preview=QVBoxLayout(left)
        preview.setContentsMargins(0,0,9,0)
        split.addWidget(left)
        self.stack=QStackedWidget()
        preview.addWidget(self.stack,1)
        empty=label("Thả ảnh sản phẩm vào đây\n\nThêm mặt trước, mặt sau và tem mã để đối chiếu đúng mẫu.","emptyHint")
        empty.setAlignment(Qt.AlignCenter)
        self.stack.addWidget(empty)
        self.view=Viewer()
        self.view.setAcceptDrops(False)
        self.view.viewport().setAcceptDrops(False)
        self.stack.addWidget(self.view)
        self.list=QListWidget()
        self.list.setFlow(QListWidget.LeftToRight)
        self.list.setFixedHeight(76)
        self.list.setAcceptDrops(False)
        self.list.currentRowChanged.connect(self.display)
        self.list.hide()
        preview.addWidget(self.list)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        card=QWidget()
        card.setObjectName("importCard")
        scroll.setWidget(card)
        right=QWidget()
        actions=QVBoxLayout(right)
        actions.setContentsMargins(0,0,0,0)
        actions.addWidget(scroll,1)
        split.addWidget(right)
        split.setChildrenCollapsible(False)
        split.setSizes([720,500])
        form=QVBoxLayout(card)
        form.setContentsMargins(18,16,18,16)
        form.setSpacing(9)
        form.addWidget(label("1   Nhận diện và tra cứu","sectionTitle"))
        self.hint=QLineEdit()
        self.hint.setPlaceholderText("Gợi ý tên, hãng hoặc mã mẫu nếu biết")
        form.addWidget(self.hint)
        self.run=action("Phân tích ảnh và tìm nguồn",self.analyse,"primary")
        self.run.setEnabled(False)
        form.addWidget(self.run)
        form.addWidget(label("Gemini nhận ảnh và gợi ý. Google tìm theo tên và mã. Hãy che thông tin riêng trước khi gửi."))
        self.status=label("Bạn cũng có thể tự nhập thông tin bên dưới.","summary")
        form.addWidget(self.status)
        self.sources=QVBoxLayout()

        form.addWidget(label("2   Xác nhận thông tin","sectionTitle"))
        self.name=QLineEdit()
        self.name.setPlaceholderText("Tên sản phẩm và phiên bản")
        form.addWidget(self.name)
        line=QHBoxLayout()
        self.sku=QLineEdit()
        self.sku.setPlaceholderText("SKU · tự tạo nếu trống")
        self.price=QLineEdit()
        self.price.setPlaceholderText("Giá lẻ (₫)")
        self.price.setToolTip("Giá bán lẻ, có thể để trống")
        line.addWidget(self.sku,1)
        self.make_code=action("Tạo SKU",self.new_code)
        self.make_code.setToolTip("Tạo mã quản lý của cửa hàng từ ảnh chính, không phải mã hãng")
        self.make_code.setEnabled(False)
        line.addWidget(self.make_code)
        line.addWidget(self.price)
        form.addLayout(line)
        self.manual=action("Tra cứu tên và mã trên Google ↗",self.lookup)
        self.manual.setToolTip("Mở trình duyệt với tên sản phẩm và gợi ý. Không gửi ảnh hay giá.")
        self.manual.setVisible(False)
        form.addWidget(self.manual)
        self.notes=QPlainTextEdit()
        self.notes.setPlaceholderText("Thông tin đọc được trên nhãn hoặc do bạn xác nhận. Các trích dẫn được tích sẽ được thêm khi lưu.")
        self.notes.setMinimumHeight(112)
        form.addWidget(self.notes,1)
        form.addLayout(self.sources)
        self.record=None
        self.modify=action("Chỉnh sửa thông tin đã lưu",self.unlock)
        self.modify.hide()
        actions.addWidget(self.modify)
        self.confirm=QCheckBox("Tôi đã kiểm tra đúng sản phẩm và dữ kiện")
        actions.addWidget(self.confirm)
        self.save=action("Lưu thông tin",self.commit,"publish")
        actions.addWidget(self.save)
        self.save.setEnabled(False)
        self.confirm.toggled.connect(self.update_save)
        for edit in (self.name,self.sku,self.price,self.notes):
            edit.textChanged.connect(self.invalidate)

    def lookup(self):
        code=self.report.get("label",{}).get("code","")
        query=" ".join(dict.fromkeys(x for x in (self.name.text().strip(),code,self.hint.text().strip()) if x))
        if not query:
            self.status.setText("Nhập tên sản phẩm hoặc gợi ý trước khi tìm kiếm.")
            return
        QDesktopServices.openUrl(QUrl("https://www.google.com/search?"+urlencode({"q":query})))

    def new_code(self):
        if self.photos and not self.job:
            self.sku.setText("IMG-"+sha256(self.photos[0]).hexdigest()[:12].upper())
            self.status.setText("Đây là SKU mới của cửa hàng. Nếu đã có sản phẩm, hãy nhập SKU hiện có.")

    def invalidate(self):
        self.confirm.setChecked(False)

    def update_save(self):
        ready=self.name.text().strip()
        self.save.setEnabled(bool(ready and self.photos and not self.job and self.confirm.isChecked()))

    def dragEnterEvent(self,event):
        if not self.job and event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self,event):
        if not self.job:
            self.load([u.toLocalFile() for u in event.mimeData().urls()])
            event.acceptProposedAction()

    def choose(self):
        paths,_=QFileDialog.getOpenFileNames(self,"Ảnh của một sản phẩm","","Ảnh (*.jpg *.jpeg *.png *.webp)")
        if paths:self.load(paths)

    def clear_sources(self):
        while self.sources.count():
            self.sources.takeAt(0).widget().deleteLater()
        self.checks.clear()
        self.report={}

    def load(self,paths,origin=None):
        if self.job:return
        try:
            data=images(paths)
        except (ValueError,OSError,ImageError) as exc:
            QMessageBox.warning(self,"Ảnh không hợp lệ",str(exc))
            return
        if self.dirty():
            if QMessageBox.question(self,"Đổi sản phẩm","Bỏ thông tin chưa lưu và chọn ảnh mới?")!=QMessageBox.Yes:
                return
        if not origin and self.stage:
            self.stage(paths,data)
            return
        self.reset()
        self.origin=origin
        self.pick.setEnabled(True)
        self.photos=data
        role(self.pick,"")
        self.manual.show()
        self.make_code.setEnabled(True)
        for i,raw in enumerate(data):
            pix=QPixmap()
            pix.loadFromData(raw)
            item=QListWidgetItem(QIcon(pix.scaledToHeight(60,Qt.SmoothTransformation)),
                                 "Ảnh chính" if i==0 else f"Góc {i+1}")
            self.list.addItem(item)
        if origin:
            self.name.setPlaceholderText("Tên gợi ý từ tệp · "+Path(origin["file"]).stem)
            self.info.setText(f"{self.selector.count()} tệp trong dự án · {len(data)} góc chụp")
        else:
            self.info.setText(f"{len(data)} ảnh   ·   {Path(paths[0]).name}")
        self.view.setToolTip("Cuộn để phóng to, nhấp đúp để vừa khung")
        self.list.setVisible(len(data)>1)
        self.stack.setCurrentIndex(1)
        self.list.setCurrentRow(0)
        self.run.setEnabled(True)
        return True

    def snapshot(self):
        return (self.name.text(),self.notes.toPlainText(),self.sku.text(),self.price.text(),
                self.hint.text(),tuple(i for i,b in enumerate(self.checks) if b.isChecked()))

    def dirty(self):
        return bool(self.photos and (self.snapshot()!=self.baseline or self.pending_revision))

    def stage_revision(self,report,keep_notes=False):
        sku=self.sku.text()
        notes=self.notes.toPlainText()
        if self.record:self.unlock()
        self.show_result(report)
        if self.record:self.sku.setText(sku)
        if keep_notes:self.notes.setPlainText(notes)
        self.pending_revision=True
        self.run.setEnabled(False)
        self.confirm.setChecked(False)
        self.status.setText("Bản mới theo góp ý · Kiểm tra tên và dữ kiện trước khi lưu. Bài SEO hiện có được giữ nguyên.")

    def unlock(self):
        self.set_saved(False)
        self.sku.setReadOnly(True)
        self.make_code.setEnabled(False)
        self.run.setEnabled(False)
        self.status.setText("Giữ nguyên SKU. Nếu đổi dữ kiện, cần kiểm tra lại bài đã viết.")

    def set_saved(self,saved):
        self.modify.setVisible(saved)
        for field in (self.name,self.sku,self.price,self.notes,self.hint):field.setReadOnly(saved)
        for button in (self.make_code,self.run,self.confirm,self.save,self.manual):
            button.setEnabled(not saved)
        self.update_save()

    def reset(self):
        self.pending_revision=False
        self.record=None
        self.name.setPlaceholderText("Tên sản phẩm và phiên bản")
        self.set_saved(False)
        self.origin=None
        self.pick.setEnabled(True)
        self.list.clear()
        role(self.pick,"primary")
        self.manual.hide()
        self.view.scene().clear()
        self.stack.setCurrentIndex(0)
        self.photos=[]
        self.make_code.setEnabled(False)
        self.list.hide()
        self.clear_sources()
        for field in (self.hint,self.name,self.sku,self.price,self.notes):field.clear()
        self.confirm.setChecked(False)
        self.run.setEnabled(False)
        self.run.setText("Phân tích ảnh và tìm nguồn")
        self.info.setText("JPG, PNG, WebP   ·   Chọn ảnh của một sản phẩm")
        self.status.setText("Bạn cũng có thể tự nhập thông tin bên dưới.")
        self.baseline=self.snapshot()

    def display(self,i):
        if i<0:return
        pix=QPixmap()
        pix.loadFromData(self.photos[i])
        scene=self.view.scene()
        scene.clear()
        scene.addPixmap(pix).setTransformationMode(Qt.SmoothTransformation)
        self.view.setSceneRect(scene.itemsBoundingRect().adjusted(-20,-20,20,20))
        self.view.fit()

    def analyse(self):
        if self.job or not self.photos:return
        self.manual_values={k:v for k,v,b in zip(("name","notes","sku"),self.snapshot()[:3],self.baseline[:3]) if v!=b}
        if self.notes.toPlainText() or self.name.text() or self.sku.text():
            if QMessageBox.question(self,"Phân tích lại","Tra cứu lại bằng Gemini? Các trường bạn vừa sửa thủ công sẽ được giữ lại.")!=QMessageBox.Yes:
                return
        self.make_code.setEnabled(False)
        from auto_upload.content.photo_import import usable_label
        self.job=ResearchJob(self.photos,self.hint.text().strip(),*self.config(),cached=usable_label(self.report))
        self.invalidate()
        self.busy.emit(True)
        self.pick.setEnabled(False)
        self.run.setEnabled(False)
        self.manual.setEnabled(False)
        self.confirm.setEnabled(False)
        for widget in (self.name,self.sku,self.notes,self.hint):widget.setReadOnly(True)
        self.job.progress.connect(self.status.setText)
        self.job.finished.connect(self.finished)
        self.job.start()

    def finished(self):
        job,self.job=self.job,None
        job.deleteLater()
        self.busy.emit(False)
        self.make_code.setEnabled(True)
        self.pick.setEnabled(True)
        self.run.setEnabled(True)
        self.confirm.setEnabled(True)
        self.manual.setEnabled(True)
        for widget in (self.name,self.sku,self.notes,self.hint):widget.setReadOnly(False)
        if not job.report:
            self.status.setText("Không thể nhận diện · "+job.error)
            self.researched.emit(None,job.error)
            return
        self.show_result(job.report)
        for k,v in self.manual_values.items():
            if k=="notes":self.notes.setPlainText(v)
            else:getattr(self,k).setText(v)
        self.researched.emit(job.report,"")

    def show_result(self,report):
        self.clear_sources()
        self.report=report
        data=report["label"]
        self.run.setText("Tìm thêm trên Internet" if data["name"] else "Nhận diện lại")
        self.name.setText(data["name"])
        self.sku.setText(data["code"])
        self.manual.setText("Tra cứu trên Google ↗")
        self.notes.setPlainText("\n".join(data["facts"]))
        self.status.setText(" · ".join(filter(None,[f'{len(report["sources"])} trích dẫn',
                            "Tên đề xuất · cần xác nhận" if data.get("suggested") else data["uncertainty"],report["warning"],"Chỉ cần tên. SKU bỏ trống sẽ được tạo tự động."])))
        if report["sources"]:
            self.sources.addWidget(label("Tích dữ kiện đã đối chiếu với nguồn","fieldLabel"))
        for entry in report["sources"]:
            box=QCheckBox("Dùng thông tin này")
            box.toggled.connect(self.invalidate)
            self.checks.append(box)
            self.sources.addWidget(label(entry["text"],"fieldLabel"))
            for link in entry["links"]:
                url=link["url"]
                btn=action("↗  "+link["title"][:36],lambda checked=False,u=url:QDesktopServices.openUrl(QUrl(u)))
                btn.setToolTip(url)
                self.sources.addWidget(btn)
            self.sources.addWidget(box)

        self.baseline=self.snapshot()

    def commit(self):
        if not self.confirm.isChecked() or self.job:return
        selected=[i for i,box in enumerate(self.checks) if box.isChecked()]
        notes=[self.notes.toPlainText().strip(),*(self.report["sources"][i]["text"] for i in selected)]
        try:
            if self.record:
                from auto_upload.content.photo_import import update_photo
                if QMessageBox.question(self,"Cập nhật sản phẩm","Lưu thay đổi? Bài đã viết có thể cần được tạo và duyệt lại.")!=QMessageBox.Yes:return
                index=update_photo(self.record,self.name.text(),"\n".join(dict.fromkeys(filter(None,notes))),
                                   self.price.text().strip(),self.report,selected)
                if self.pending_revision:self.researched.emit(self.report,"")
                self.last_sku=self.sku.text().strip()
                self.reset()
                self.saved.emit(index)
                return
            target=self.library_root if self.folder_mode and not self.origin else self.root
            index=save_photo(target,self.photos,self.name.text(),self.sku.text(),
                             "\n".join(filter(None,notes)),self.price.text().strip(),self.report,selected,self.origin)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Chưa lưu được",str(exc))
            return
        if self.pending_revision:self.researched.emit(self.report,"")
        self.last_sku=self.sku.text().strip() or "IMG-"+sha256(self.photos[0]).hexdigest()[:12].upper()
        self.reset()
        self.saved.emit(index)


from PySide6.QtWidgets import QDialog


class PhotoDialog(QDialog):
    def reject(self):
        if self.editor.job:return
        if self.editor.dirty() and QMessageBox.question(self,"Chưa lưu","Bỏ phần chỉnh sửa chưa lưu?")!=QMessageBox.Yes:return
        super().reject()


class ImportPane(QWidget):
    def __init__(self,pdf,config,manager):
        super().__init__()
        self.pdf=pdf
        from auto_upload.ui.photo_board import PhotoBoard
        self.photo=PhotoPane(config)
        self.board=PhotoBoard(manager)
        self.dialog=PhotoDialog(manager)
        self.dialog.editor=self.photo
        self.dialog.setWindowTitle("Chi tiết ảnh")
        self.dialog.resize(1140,730)
        self.dialog.setModal(True)
        body=QVBoxLayout(self.dialog)
        body.addWidget(self.photo)
        self.photo.pick.hide()
        self.photo.setAcceptDrops(False)
        self.manager=manager
        self.next_file=None
        controls=QHBoxLayout()
        body.addLayout(controls)
        self.previous=action("←  Trước",lambda:self.go(-1))
        self.next=action("Tiếp  →",lambda:self.go(1))
        self.advance=action("Lưu và tiếp tục",self.save_next,"primary")
        controls.addWidget(self.previous)
        controls.addWidget(self.next)
        controls.addStretch()
        controls.addWidget(self.advance)
        self.photo.confirm.toggled.connect(self.navigation)
        self.photo.selector.currentIndexChanged.connect(self.navigation)
        self.photo.busy.connect(self.navigation)
        self.photo.saved.connect(self.dialog.accept)
        self.dialog.finished.connect(lambda _:self.photo.reset() if not self.photo.job else None)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,5,0,0)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(label("Nhập dữ liệu","heading"))
        bar.addSpacing(12)
        self.pages=QStackedWidget()
        self.tabs=[]
        for i,(text,pane) in enumerate([("Catalogue PDF",pdf),("Ảnh sản phẩm",self.board)]):
            tab=action(text,lambda checked=False,n=i:self.select(n),"importTab")
            tab.setCheckable(True)
            bar.addWidget(tab)
            self.tabs.append(tab)
            self.pages.addWidget(pane)
        bar.addStretch()
        layout.addWidget(self.pages,1)
        self.photo.busy.connect(lambda busy:self.tabs[0].setEnabled(not busy))
        self.photo.busy.connect(self.photo.selector.setDisabled)
        self.pdf.busy.connect(self.tabs[1].setDisabled)
        self.select(0)

    def navigation(self,*_):
        i=self.photo.selector.currentIndex()
        busy=bool(self.photo.job)
        self.previous.setEnabled(not busy and i>0)
        self.next.setEnabled(not busy and i+1<self.photo.selector.count())
        self.advance.setEnabled(not busy and self.next.isEnabled() and self.photo.save.isEnabled())

    def go(self,offset):
        self.manager.choose_photo(self.photo.selector.currentIndex()+offset)
        self.navigation()

    def save_next(self):
        self.next_file=self.photo.selector.itemData(self.photo.selector.currentIndex()+1)
        self.photo.commit()
        self.next_file=None

    def select(self,n):
        if not self.tabs[n].isEnabled():return
        self.pages.setCurrentIndex(n)
        for i,tab in enumerate(self.tabs):tab.setChecked(i==n)
