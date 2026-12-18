"""Read-only comparison of source, rendered article and local SEO checks."""
from html import escape
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QTextBrowser,
                               QLabel,QPushButton,QComboBox,QMessageBox)
from auto_upload.automation import read,digest
from auto_upload.catalogue_jobs import article_for,friendly
from auto_upload.content.product_assets import photo_path
from auto_upload.ui.article_preview import render_preview


class ReviewPanel(QWidget):
    def __init__(self,manager):
        super().__init__()
        self.manager=manager
        self.rows=[]
        self.index=0
        layout=QVBoxLayout(self)
        top=QHBoxLayout()
        layout.addLayout(top)
        self.title=QLabel()
        self.title.setObjectName("heading")
        top.addWidget(self.title,1)
        self.filter=QComboBox()
        self.filter.addItems(["Chưa duyệt","Cần kiểm tra","SEO dưới 15","Đã duyệt"])
        self.filter.currentIndexChanged.connect(lambda:self.refresh(reset=True))
        top.addWidget(self.filter)
        split=QSplitter()
        split.setChildrenCollapsible(False)
        layout.addWidget(split,1)
        self.source,self.article,self.seo=[QTextBrowser() for _ in range(3)]
        for pane in (self.source,self.article,self.seo):
            pane.setOpenLinks(False)
            pane.setObjectName("article")
            pane.document().setDefaultStyleSheet("p{line-height:145%} h1{font-size:16pt;color:#18335c} h2,h3{color:#096757;font-size:12pt}")
            split.addWidget(pane)
        split.setSizes([270,590,330])
        actions=QHBoxLayout()
        layout.addLayout(actions)
        self.buttons=[]
        for title,fn,key in [("Bài trước",lambda:self.move(-1),"Left"),("Bài tiếp",lambda:self.move(1),"Right"),
                             ("Sửa bài",lambda:manager.edit(self.current()),"Ctrl+E"),
                             ("Góp ý cho Gemini",lambda:manager.review_feedback(self.current()),"Ctrl+G"),
                             ("Duyệt và tiếp tục",self.approve,"Ctrl+Return")]:
            if len(self.buttons)==2:actions.addStretch()
            b=QPushButton(title)
            b.setToolTip(key)
            b.clicked.connect(lambda checked=False,action=fn:action())
            shortcut=QShortcut(key,self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(b.click)
            self.buttons.append(b)
            actions.addWidget(b)
        self.buttons[-1].setObjectName("primary")

    def current(self):
        return self.rows[self.index] if self.rows else None

    def refresh(self,reset=False):
        focus=self.current() if not reset else None
        mode=self.filter.currentIndex()
        self.rows=[r for r in self.manager.items if r["valid"] and
                   (not r["ok"],r["state"]=="Cần kiểm tra",not r["ok"] and int(r["score"].split("/")[0])<15,r["ok"])[mode]]
        self.index=next((i for i,r in enumerate(self.rows) if focus and r["path"]==focus["path"]),
                        min(self.index,len(self.rows)-1) if focus and self.rows else 0)
        self.move(0)

    def move(self,delta):
        self.index=max(0,min(self.index+delta,len(self.rows)-1))
        r=self.current()
        for pane in (self.source,self.article,self.seo):pane.clear()
        for b in self.buttons:b.setEnabled(bool(r))
        self.buttons[0].setEnabled(self.index>0)
        self.buttons[1].setEnabled(self.index+1<len(self.rows))
        if not r:
            self.title.setText("Duyệt bài")
            self.article.setPlainText("Không còn bài trong bộ lọc này.")
            return
        self.title.setText(f'Duyệt bài   {self.index+1}/{len(self.rows)}     ·     SKU {r["sku"]}     ·     SEO {r["score"]}')
        self.buttons[-1].setEnabled(not r["ok"] and bool(r["sku"]) and not r["duplicate"])
        try:
            path=r["path"]
            product=read(path)
            ai=article_for(path,product)
            self.shown=digest(ai["content"])
            article,seo=render_preview(path,ai,price_override=r["price"],qt=True)
            image=photo_path(path,product)
            figure=f'<p align="center"><img src="{image.as_uri()}" width="160"></p>' if image.is_file() else "Thiếu ảnh"
            description=escape(str(product.get("Mô tả sản phẩm") or "")).replace("\n","<br>")
            self.source.setHtml(f'<h3>Dữ liệu catalogue</h3>{figure}<h3>{escape(r["name"])}</h3>'
                                f'<p>STT {r["stt"]} · {escape(str(product.get("Nguồn gốc SP") or ""))}</p>'
                                f'<p>{description}</p>')
            self.article.setHtml(article)
            self.seo.setHtml("".join(f'<p style="color:#ac451f">{escape(str(x))}</p>' for x in r["flags"])+seo)
        except Exception as exc:
            self.buttons[-1].setEnabled(False)
            self.article.setPlainText(friendly(exc))

    def approve(self):
        if not self.manager.free() or not self.buttons[-1].isEnabled():return
        r=self.current()
        if r["state"]=="Cần kiểm tra" or r["flags"]:
            if QMessageBox.question(self,"Còn cảnh báo",f'Đã đối chiếu các cảnh báo của SKU {r["sku"]} với catalogue?',
                                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:
            path=r["path"]
            ai=article_for(path,read(path))
            if digest(ai["content"])!=self.shown:
                raise ValueError("Bài đã thay đổi, hãy xem lại trước khi duyệt.")
            self.manager.store.approve(path,ai)
            r.update(ok=True,state="Đã duyệt")
            if not r["remote"]:r["status"]="Đã duyệt"
            self.manager.status.setText(f'Đã duyệt {r["sku"]} trên máy. Chưa đăng lên web.')
        except Exception as exc:
            QMessageBox.warning(self,"Duyệt bài",friendly(exc))
            self.manager.reload()
            return
        self.refresh()
        self.manager.review_dirty=True
        self.manager.sync_project()
