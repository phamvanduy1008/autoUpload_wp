"""Desktop catalogue workspace. No network or publication on startup."""
import sys
from html import escape
import csv
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import os
import json
from collections import Counter
from pathlib import Path
from functools import partial
from dotenv import load_dotenv
from PySide6.QtCore import Qt,QSize,QTimer,QUrl,QSettings,QLockFile
from PySide6.QtGui import QIcon,QImageReader,QDesktopServices,QPixmap
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,
    QLabel,QPushButton,QFileDialog,QMessageBox,QComboBox,QLineEdit,QTableWidget,QTableWidgetItem,
    QHeaderView,QAbstractItemView,QStackedWidget,QProgressBar,QTextBrowser,QPlainTextEdit,QDialog,
    QFormLayout,QSplitter,QScrollArea,QMenu,QInputDialog)
from auto_upload.automation import HOME,ENV_FILE,records,read,sidecar,save,audit,digest
from auto_upload.catalogue_jobs import Registry,article_for,friendly,from_server,now
from auto_upload.ui.desktop_worker import Jobs
from auto_upload.job_queue import WritingQueue, AUTO_WRITE, auto_write_rows
from auto_upload.pricing import calculate_prices
from auto_upload.catalogue_review import ArticleReview,compare_catalogues
from auto_upload.content.product_assets import prepare_photo,photo_path,match_photos
from auto_upload.ui.generation_log import GenerationLog
from auto_upload.content.model_pool import model_order
from auto_upload.content.seo_checks import MIN_WORDS, MAX_WORDS
from auto_upload.ui.schedule_dialog import PlanDialog,SchedulePanel,blocker
from auto_upload.ui.theme import apply_theme,StatusBadge,role
from auto_upload.ui.article_preview import export,render_preview
from auto_upload.ui.review_panel import ReviewPanel
from auto_upload.ui.pdf_pane import PdfPane
from auto_upload.ui.import_pane import ImportPane

from auto_upload import ROOT as APP
STATUS={"draft":"Bản nháp","future":"Đã hẹn","publish":"Đã đăng","pending":"Chờ web duyệt",
        "private":"Riêng tư","trash":"Thùng rác"}


def button(line,title,fn,primary=False):
    b=QPushButton(title)
    if primary:b.setObjectName("primary")
    b.clicked.connect(lambda checked=False:fn())
    line.addWidget(b)
    return b


def line(box):
    row=QHBoxLayout()
    box.addLayout(row)
    return row


def browse(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


from auto_upload.ui.project_panel import ProjectActions,ProjectPicker,FolderFiles


class Manager(ProjectActions,QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Catalogue   •   Quản lý sản phẩm")
        self.resize(1340,min(830,QApplication.primaryScreen().availableGeometry().height()-50))
        self.settings=QSettings("CatalogueVN","Desktop")
        from auto_upload.channels import Channels
        self.channels=Channels(HOME)
        profile=self.channels.items[self.channels.current]
        self.site=profile["url"]
        self.woo_categories=[]
        self.user=profile["user"]
        self.store=Registry(self.site)
        self.writing_queue=WritingQueue(self.store.db)
        self.writer_lock=QLockFile(str(HOME/"desktop-writer.lock"))
        self.writer_lock.setStaleLockTime(0)
        self.job=None
        self.index=None
        self.items=[]
        self.calendar=False
        base=QWidget()
        self.setCentralWidget(base)
        app=QApplication.instance()
        apply_theme(app,self.settings.value("theme","light"))
        shell=QVBoxLayout(base)
        shell.setContentsMargins(0,0,0,0)
        shell.setSpacing(0)
        head=QWidget()
        head.setObjectName("appHeader")
        shell.addWidget(head)
        header=QHBoxLayout(head)
        header.setContentsMargins(22,7,22,7)
        header.setSpacing(14)
        brand=QLabel("C")
        brand.setObjectName("brandMark")
        brand.setStyleSheet("font-size:24px;font-weight:600")
        brand.setAlignment(Qt.AlignCenter)
        brand.setFixedSize(44,44)
        header.addWidget(brand)
        titles=QVBoxLayout()
        titles.setSpacing(0)
        header.addLayout(titles,1)
        for text,key in [("Catalogue Studio","headerTitle"),("Quản lý nội dung sản phẩm","headerSub")]:
            title=QLabel(text)
            title.setObjectName(key)
            titles.addWidget(title)
        from PySide6.QtWidgets import QSizePolicy
        self.project_title=title
        title.setTextFormat(Qt.PlainText)
        title.setMinimumWidth(0)
        title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        site=self.site_label=QLabel(self.site.removeprefix("https://") or "Chưa cấu hình website")
        site.setObjectName("summary")
        header.addWidget(site)
        self.theme_button=button(header,"Giao diện sáng" if app.property("themeMode")=="dark" else "Giao diện tối",self.switch_theme)
        self.theme_button.setObjectName("themeToggle")
        outer=QVBoxLayout()
        workspace=QHBoxLayout()
        shell.addLayout(workspace,1)
        rail=QVBoxLayout()
        rail.setContentsMargins(8,18,0,10)
        workspace.addLayout(rail)
        workspace.addLayout(outer,1)
        outer.setContentsMargins(20,9,20,10)
        bar=rail
        self.nav=[None]*7
        for i,title in [(5,"Tổng quan"),(0,"Nhập dữ liệu"),(1,"Sản phẩm"),(6,"Duyệt bài"),(2,"Đăng và lịch"),(3,"Báo cáo"),(4,"Cài đặt")]:
            b=button(bar,title,partial(self.page,i))
            b.setObjectName('workspaceTab')
            b.setCheckable(True)
            self.nav[i]=b
        bar.addStretch()

        self.stack=QStackedWidget()
        outer.addWidget(self.stack,1)
        self.pdf=PdfPane()
        self.pdf.saved.connect(self.after_pdf)
        self.imports=ImportPane(self.pdf,lambda:(self.model.currentText().strip(),self.fallbacks.text()),self)
        self.imports.photo.saved.connect(self.after_photo)
        self.stack.addWidget(self.imports)
        self.imports.photo.researched.connect(self.save_research)
        self.build_products()
        self.report=QTableWidget(0,5)
        self.report.setHorizontalHeaderLabels(["Thời gian","SKU","Thao tác","Kết quả","Chi tiết"])
        self.report.verticalHeader().hide()
        self.report.verticalHeader().setDefaultSectionSize(42)
        self.report.setAlternatingRowColors(True)
        self.report.setShowGrid(False)
        self.report.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.report.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.report.setItemDelegateForColumn(3,StatusBadge(self.report))
        for col,width in enumerate([152,145,146,130]):self.report.setColumnWidth(col,width)
        self.report.horizontalHeader().setSectionResizeMode(4,QHeaderView.Stretch)
        reports=QWidget()
        report_layout=QVBoxLayout(reports)
        report_bar=line(report_layout)
        self.report_stats=QLabel()
        self.report_stats.setWordWrap(True)
        self.report_stats.setObjectName("summary")
        report_bar.addWidget(self.report_stats,1)
        button(report_bar,"Xuất Excel",self.export_report)
        report_layout.addWidget(self.report,1)
        self.stack.addWidget(reports)
        self.build_settings()
        self.build_overview()
        self.review_dirty=False
        self.review=ReviewPanel(self)
        self.stack.addWidget(self.review)
        self.footer=QWidget()
        outer.addWidget(self.footer)
        footer=QHBoxLayout(self.footer)
        footer.setContentsMargins(0,0,0,0)
        self.status=QLabel("Sẵn sàng")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        footer.addWidget(self.status,1)
        self.progress=QProgressBar()
        self.progress.setMaximumWidth(210)
        footer.addWidget(self.progress)
        self.pause=button(footer,"Tạm dừng",self.pause_work)
        self.stop=button(footer,"Dừng sau bài này",self.stop_work)
        self.stop.setObjectName("stop")
        self.busy(False)
        self.status.setObjectName("status")
        if (HOME/"desktop.sqlite").is_file():self.backup_databases(automatic=True)
        self.init_projects(HOME,APP)
        if not self.project:self.imports.board.refresh()

    def switch_theme(self):
        app=QApplication.instance()
        mode="light" if app.property("themeMode")=="dark" else "dark"
        self.settings.setValue("theme",mode)
        apply_theme(app,mode)
        self.gen_log.recolor()
        self.theme_button.setText("Giao diện sáng" if mode=="dark" else "Giao diện tối")
        if hasattr(self,"rows"):
            current=self.current()
            self.populate(current["path"] if current else None)
        if self.stack.currentWidget()==self.review:self.review.refresh()
        if self.stack.currentIndex()==4:self.page(5)
        if self.pdf.list.currentRow()>=0:self.pdf.display(self.pdf.list.currentRow())

    def build_products(self):
        page=QWidget()
        self.stack.addWidget(page)
        box=QVBoxLayout(page)
        box.setContentsMargins(0,6,0,0)
        self.selected=set()
        self.group=""
        self.cards=[]
        self.views={}
        top=line(box)
        self.heading=QLabel("Sản phẩm")
        self.heading.setObjectName("heading")
        top.addWidget(self.heading)
        self.summary=QLabel()
        self.summary.setObjectName("stats")
        top.addWidget(self.summary)
        top.addStretch()
        self.latest_links=set()
        self.links_button=button(top,"Link bài đăng",self.open_links,True)
        self.product_tools=QPushButton("Công cụ")
        tools=QMenu(self.product_tools)
        tools.addAction("Tiếp tục hàng đợi AI",self.resume_writing)
        self.template_button=tools.addAction("Prompt mẫu",self.template_prompt)
        tools.addSeparator()
        tools.addAction("Sửa giá dòng xem trước",self.edit_price)
        tools.addAction("Nhập giá từ Excel hoặc CSV",self.import_prices)
        tools.addAction("Tính giá cho các dòng đã chọn",self.formula_prices)
        categories=tools.addMenu("Danh mục WooCommerce")
        categories.addAction("Gán ID danh mục",self.map_category)
        categories.addAction("Tải danh mục",lambda:self.launch("Tải danh mục",[{"sku":""}]))
        tools.addSeparator()
        tools.addAction("So sánh PDF",self.compare_index)
        tools.addAction("Tải lại",self.reload)
        self.product_tools.setMenu(tools)
        top.addWidget(self.product_tools)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setFixedHeight(90)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip=QWidget()
        self.group_strip=scroll
        self.groups=QHBoxLayout(strip)
        self.groups.setContentsMargins(0,0,0,0)
        scroll.setWidget(strip)
        box.addWidget(scroll)
        filters=line(box)
        self.query=QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("Tìm tên sản phẩm, SKU hoặc nhóm nhỏ…")
        filters.addWidget(self.query,1)
        self.filter=QComboBox()
        filters.addWidget(self.filter)
        button(filters,"Chọn đang hiện",partial(self.mark,True))
        button(filters,"Bỏ chọn tất cả",partial(self.mark,False))
        self.query.textChanged.connect(self.apply_filter)
        self.filter.currentIndexChanged.connect(self.apply_filter)
        split=QSplitter()
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)
        box.addWidget(split,1)
        self.table=QTableWidget(0,8)
        self.table.setItemDelegateForColumn(6,StatusBadge(self.table))
        self.table.setHorizontalHeaderLabels(["","STT","SKU","Sản phẩm","Giá lẻ","SEO","Trạng thái","Giờ VN"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        for i,w in enumerate([36,48,127,210,98,64,119,135]):self.table.setColumnWidth(i,w)
        self.table.horizontalHeader().setMinimumSectionSize(34)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
        self.table.currentCellChanged.connect(self.details)
        self.table.itemChanged.connect(self.check_item)
        self.table.cellDoubleClicked.connect(lambda r,c:self.preview() if c else None)
        left=QSplitter(Qt.Vertical)
        left.setHandleWidth(9)
        left.setChildrenCollapsible(False)
        left.addWidget(self.table)
        self.gen_log=GenerationLog()
        self.gen_log.inspect_sku.connect(self.inspect_sku)
        left.addWidget(self.gen_log)
        left.setSizes([310,148])
        left.setStretchFactor(0,1)
        split.addWidget(left)
        panel=QWidget()
        panel.setMinimumWidth(320)
        panel.setObjectName("panel")
        right=QVBoxLayout(panel)
        header=line(right)
        self.preview_title=QLabel("Xem trước")
        self.preview_title.setObjectName("sectionTitle")
        header.addWidget(self.preview_title)
        header.addStretch()
        self.log_toggle=button(header,"Ẩn nhật ký",self.toggle_log)
        self.expand=button(header,"Mở rộng",self.preview)
        self.info=QTextBrowser()
        self.info.setOpenLinks(False)
        self.info.setObjectName("article")
        self.info.document().setDefaultStyleSheet("""
            body {color:#203e49} h1 {font-size:15pt;color:#123e48}
            h2,h3 {font-size:12pt;color:#086d63} p {line-height:145%}
            small {color:#56737b} td,th {padding:4px}
        """)
        right.addWidget(self.info,1)
        edits=line(right)
        self.edit_btn=button(edits,"Sửa bài",self.edit)
        self.feedback_btn=button(edits,"Góp ý AI",self.review_feedback)
        role(self.feedback_btn,"approve")
        self.feedback_btn.setToolTip("Góp ý cho Gemini viết lại bài")
        self.import_btn=button(edits,"Phiên bản",self.import_version)
        self.photo_btn=button(edits,"Ảnh",self.replace_photo)
        photo_menu=QMenu(self)
        photo_menu.addAction("Chọn ảnh cho dòng đang xem",self.replace_photo)
        photo_menu.addAction("Ghép ảnh từ thư mục theo SKU",self.match_photo_library)
        photo_menu.addAction("Tìm ảnh của SKU đang xem trên web",self.search_photo)
        self.photo_btn.setMenu(photo_menu)
        self.side=QStackedWidget()
        self.side.addWidget(panel)
        self.planner=SchedulePanel()
        self.planner.preview.clicked.connect(lambda:self.action("Hẹn giờ"))
        planner_scroll=QScrollArea()
        planner_scroll.setWidgetResizable(True)
        planner_scroll.setWidget(self.planner)
        self.side.addWidget(planner_scroll)
        split.addWidget(self.side)
        self.split=split
        self.left=left
        split.setSizes([795,455])
        for widget,key in [(split,"split"),(left,"logSplit")]:
            state=self.settings.value(key)
            if state:widget.restoreState(state)
        self.table.setIconSize(QSize(36,36))
        self.thumbs=QTimer(self)
        self.thumbs.setSingleShot(True)
        self.thumbs.timeout.connect(self.load_visible_images)
        self.table.verticalScrollBar().valueChanged.connect(lambda:self.thumbs.start(65))
        actions=line(box)
        self.chosen=QLabel()
        actions.addWidget(self.chosen)
        actions.addStretch()
        self.local_buttons=[button(actions,title,partial(self.action,job),job=="Viết AI")
                            for title,job in [("Viết lại","Viết lại"),("Duyệt bài","Duyệt"),("Viết bài AI","Viết AI")]]
        rewrite_menu=QMenu(self)
        rewrite_menu.addAction("Viết lại bài đã chọn",partial(self.action,"Viết lại"))
        rewrite_menu.addAction("Biên tập bài ngoài 1.000–1.200 từ",self.rewrite_short)
        rewrite_menu.addAction("Viết lại các bài bị cảnh báo trùng",self.rewrite_duplicates)
        self.local_buttons[0].setMenu(rewrite_menu)
        self.auto_button=button(actions,AUTO_WRITE,self.start_auto_writing,True)
        self.auto_button.setToolTip("Tự chọn bài thiếu nội dung hoặc bị lỗi trong thẻ nhóm đang mở.")
        self.auto_button.setEnabled(False)
        menu=QMenu(self)
        menu.addAction("Đồng bộ bài đã chọn",lambda:self.action("Đồng bộ"))
        menu.addAction("Tải lại",self.reload)
        menu.addAction("Xem lịch tháng",self.open_month)
        menu.addSeparator()
        menu.addAction("Mở dòng hiện tại trên web",self.web)
        for title in ["Cập nhật nháp","Hủy lịch"]:
            menu.addAction(title,lambda checked=False,job=title:self.action(job))
        more=QPushButton("Thao tác khác")
        more.setMenu(menu)
        actions.addWidget(more)
        self.draft_button=button(actions,"Lưu bản nháp",partial(self.action,"Lưu nháp"),True)
        self.draft_button.setToolTip("Tạo bản nháp riêng trên web. Không xuất bản hoặc ghi đè.")
        self.public_button=button(actions,"Đăng công khai",partial(self.action,"Đăng ngay"))
        role(self.public_button,"publish")
        self.public_button.setToolTip("Công khai bản nháp trên web hoặc bài mới đã duyệt sau khi xác nhận.")
        self.web_buttons=[more,self.draft_button,self.public_button]
        self.configure_view()

    def toggle_log(self):
        self.gen_log.setVisible(self.gen_log.isHidden())
        self.log_toggle.setText("Hiện nhật ký" if self.gen_log.isHidden() else "Ẩn nhật ký")

    def configure_view(self):
        cal=self.calendar
        self.links_button.setVisible(cal)
        self.product_tools.setVisible(not cal)
        self.template_button.setVisible(not cal and any(r.get("custom_layout") for r in self.items))
        self.auto_button.setVisible(not cal)
        self.gen_log.setVisible(not cal and self.log_toggle.text()=="Ẩn nhật ký")
        self.heading.setText("Đăng bài · UTC+7" if cal else "Sản phẩm")
        for b in self.local_buttons+[self.edit_btn,self.feedback_btn,self.import_btn,self.photo_btn]:b.setVisible(not cal)
        for b in self.web_buttons:b.setVisible(cal)
        self.side.setCurrentIndex(int(cal))
        self.group_strip.setVisible(not cal)
        self.table.setColumnHidden(7,not cal)
        self.table.setColumnHidden(4,False)
        self.table.setColumnHidden(5,cal)
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItems(["Mọi trạng thái","Đã chọn","Có thể hẹn","Đã duyệt","Bản nháp","Đã hẹn","Đã đăng","Lỗi"] if cal else
                             ["Mọi trạng thái","Đã chọn","Chờ tra cứu","Chưa nhận diện","Đã nhận diện","Chờ xác nhận","Chưa viết","Đã có bài","Chờ bổ sung","Dưới 1.000 từ","Chờ duyệt","Đã duyệt","Cần kiểm tra","Thiếu giá","Trùng SKU","Lỗi"])
        self.filter.blockSignals(False)

    def build_groups(self):
        while self.groups.count():
            self.groups.takeAt(0).widget().deleteLater()
        self.cards=[]
        products=self.items+self.pending_photos()
        counts=Counter(r["group"] for r in products)
        if self.group not in counts:self.group=""
        pending=Counter(r["group"] for r in auto_write_rows(self.items))
        for i,(name,total) in enumerate([("",len(products)),*counts.items()]):
            card=QPushButton()
            card.setCheckable(True)
            card.setChecked(name==self.group)
            card.setCursor(Qt.PointingHandCursor)
            card.setMinimumWidth(161 if not i else 195)
            card.setFixedHeight(74)
            card.setToolTip(name or "Tất cả sản phẩm")
            card.setObjectName("group")
            layout=QVBoxLayout(card)
            layout.setContentsMargins(12,8,10,8)
            layout.setSpacing(2)
            remaining=pending[name] if name else sum(pending.values())
            caption=f"{total} SP · {remaining} chờ viết"
            if name=="Ảnh chờ xử lý":caption=f"{total} ảnh"
            elif not name and len(products)>len(self.items):caption=f"{total} mục · {len(products)-len(self.items)} ảnh chờ"
            count=QLabel(caption)
            count.setObjectName("total")
            label=QLabel((name[:47].rstrip()+"…" if len(name)>48 else name) or "TẤT CẢ")
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignTop)
            for widget in (count,label):
                widget.setProperty("active",card.isChecked())
                widget.setAttribute(Qt.WA_TransparentForMouseEvents)
                layout.addWidget(widget)
            card.toggled.connect(partial(self.style_card,card))
            layout.setStretch(1,1)
            card.clicked.connect(partial(self.select_group,name))
            self.cards.append((name,card))
            self.groups.addWidget(card,2 if i else 1)

    def style_card(self,card,active):
        for widget in card.findChildren(QLabel):
            widget.setProperty("active",active)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def select_group(self,name,*args):
        self.group=name
        for key,b in self.cards:b.setChecked(key==name)
        self.apply_filter()

    def build_settings(self):
        from auto_upload.ui.channel_panel import ChannelPanel
        self.channel_panel=ChannelPanel(self)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.channel_panel)
        self.stack.addWidget(scroll)

    def move_credentials(self):
        if not self.free():return
        if not ENV_FILE.is_file():
            self.status.setText("Chưa có file .env trong workspace.")
            return
        if QMessageBox.question(self,"Lưu khóa trong Windows",
            "Chuyển khóa Gemini và WooCommerce đang có trong .env vào Credential Manager của tài khoản Windows hiện tại?",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        from auto_upload.automation import vault
        from auto_upload.credentials import move_credentials
        try:
            count=move_credentials(ENV_FILE,vault,self.site,self.user)
            self.status.setText(f"Đã chuyển {count} thông tin xác thực.")
        except (ValueError,OSError):
            QMessageBox.warning(self,"Lưu khóa","Kiểm tra cấu hình .env và quyền sửa file.")
        except Exception:
            QMessageBox.warning(self,"Lưu khóa","Windows Credential Manager chưa xác nhận thao tác.")

    def backup_databases(self,automatic=False):
        if not self.free():return
        if automatic:
            name=HOME/"backups"/f"catalogue-db-{now():%Y%m%d}.zip"
            if name.exists():return
        else:
            name,_=QFileDialog.getSaveFileName(self,"Sao lưu cơ sở dữ liệu",
                str(HOME/f"catalogue-db-{now():%Y%m%d-%H%M%S}.zip"),"ZIP (*.zip)")
            if not name:return
        try:
            with TemporaryDirectory(dir=HOME) as temporary:
                folder=Path(temporary)
                archive=folder/"backup.zip"
                with ZipFile(archive,"w",ZIP_DEFLATED) as bundle:
                    for filename in ("desktop.sqlite","wordpress.sqlite"):
                        source=HOME/filename
                        if not source.is_file():continue
                        snapshot=folder/filename
                        with sqlite3.connect(source.as_uri()+"?mode=ro",uri=True) as live:
                            with sqlite3.connect(snapshot) as copy:
                                live.backup(copy)
                            copy.close()
                        live.close()
                        bundle.write(snapshot,filename)
                if automatic:
                    name.parent.mkdir(exist_ok=True)
                    archive.replace(name)
                else:
                    import shutil
                    shutil.copyfile(archive,name)
            if not automatic:self.status.setText("Đã sao lưu cơ sở dữ liệu hiện có.")
        except (OSError,sqlite3.Error) as exc:
            QMessageBox.warning(self,"Sao lưu",friendly(exc))

    def build_overview(self):
        page=QWidget()
        self.stack.addWidget(page)
        layout=QVBoxLayout(page)
        self.picker=ProjectPicker(self)
        self.picker.selected.connect(self.activate)
        layout.addWidget(self.picker)
        stats=line(layout)
        self.overview_stats=[]
        self.stat_titles=[]
        for caption in ("Sản phẩm","Bài đã viết","Bài đã duyệt","Đã hẹn · theo máy"):
            panel=QWidget()
            panel.setObjectName("panel")
            card=QVBoxLayout(panel)
            self.stat_titles.append(QLabel(caption))
            card.addWidget(self.stat_titles[-1])
            number=QLabel("0")
            number.setObjectName("metric")
            card.addWidget(number)
            self.overview_stats.append(number)
            stats.addWidget(panel,1)
        self.overview_progress=QProgressBar()
        self.overview_progress.setFixedHeight(28)
        layout.addWidget(self.overview_progress)
        self.groups_table=QTableWidget(0,5)
        self.groups_table.setHorizontalHeaderLabels(["Nhóm sản phẩm","Tổng","Chờ viết","Cần duyệt","Đã duyệt"])
        self.groups_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.groups_table.verticalHeader().hide()
        self.groups_table.verticalHeader().setDefaultSectionSize(52)
        self.groups_table.setShowGrid(False)
        self.groups_table.setAlternatingRowColors(True)
        self.groups_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.groups_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.groups_table.cellClicked.connect(self.open_group)
        layout.addWidget(self.groups_table,1)
        self.file_panel=FolderFiles()
        self.file_panel.requested.connect(self.open_photo_file)
        layout.addWidget(self.file_panel,1)
        self.overview_detail=QLabel()
        self.overview_detail.setObjectName("summary")
        self.overview_detail.setWordWrap(True)
        layout.addWidget(self.overview_detail)
        actions=line(layout)
        button(actions,"Xem sản phẩm thiếu giá",self.open_missing_prices)
        actions.addStretch()
        button(actions,"Đăng bài và hẹn giờ",lambda:self.page(2))
        button(actions,"Duyệt bài",lambda:self.page(6))
        button(actions,"Tiếp tục viết",lambda:self.page(1),True)

    def open_group(self,index,column):
        group=self.groups_table.item(index,0).text()
        self.page(1)
        self.query.clear()
        self.filter.setCurrentIndex(0)
        self.select_group(group)

    def load_visible_images(self):
        if self.calendar or not self.table.isVisible():return
        t=self.table
        for i in self.visible:
            y=t.rowViewportPosition(i)
            if y>=t.viewport().height():break
            if y < -t.rowHeight(i):continue
            cell=t.item(i,3)
            if not cell.icon().isNull():continue
            path=self.rows[i].get("photo")
            if not path:continue
            reader=QImageReader(str(path))
            size=reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(64,64,Qt.KeepAspectRatio))
                cell.setIcon(QIcon(QPixmap.fromImage(reader.read())))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"thumbs"):self.thumbs.start(60)

    def open_missing_prices(self):
        self.page(1)
        self.query.clear()
        self.select_group("")
        self.filter.setCurrentText("Thiếu giá")

    def page(self,n):
        if n==0 and self.job:return
        if self.review_dirty and n!=6:
            self.review_dirty=False
            self.build_groups()
            self.populate()
        self.footer.setVisible(n!=0)
        if n==0 and self.index:
            if self.index.parent==self.imports.photo.root:
                self.imports.select(1)
            elif self.pdf.root is None:
                self.pdf.open_results(self.index)
        for i,b in enumerate(self.nav):b.setChecked(i==n)
        self.stack.setCurrentIndex([0,1,1,2,3,4,5][n])
        if n==6:self.review.refresh()
        if n==5:
            self.picker.show_projects()
            folder=bool(self.project and self.project["kind"] in ("folder","library"))
            self.file_panel.setVisible(folder)
            self.groups_table.setVisible(not folder)
            for title,caption in zip(self.stat_titles,("Tệp ảnh","Đã tìm nguồn","Đã lưu sản phẩm","Bài đã viết") if folder else
                                     ("Sản phẩm","Bài đã viết","Bài đã duyệt","Đã hẹn · theo máy")):
                title.setText(caption)
            if folder:
                from auto_upload.photo_store import active as active_files
                files=active_files(self.project_data)
                self.file_panel.refresh(files)
                active=[e for e in files.values() if not e["missing"]]
                written=sum(e["written"] for e in active)
                found=sum(bool(e.get("report",{}).get("sources")) or e["research"]=="Đã có nguồn" for e in active)
                saved=sum(bool(e.get("record")) for e in active)
                for label,value in zip(self.overview_stats,(len(active),found,saved,written)):label.setText(str(value))
                self.overview_progress.setRange(0,max(1,len(active)))
                self.overview_progress.setValue(written)
                self.overview_progress.setFormat(f"Đã viết {written}/{len(active)} bài")
                self.overview_detail.setText(f'{len(active)-saved} ảnh chưa lưu sản phẩm   ·   {len(files)-len(active)} ảnh thiếu   ·   Nhấp đúp để mở ảnh hoặc bài viết')
                return
            totals=(len(self.items),sum(r["valid"] for r in self.items),
                    sum(r["ok"] for r in self.items),sum(r["remote"]=="future" for r in self.items))
            for label,total in zip(self.overview_stats,totals):label.setText(str(total))
            self.overview_progress.setRange(0,max(1,totals[0]))
            self.overview_progress.setValue(totals[1])
            self.overview_progress.setFormat(f"Đã viết {totals[1]}/{totals[0]} bài   ·   {100*totals[1]/max(1,totals[0]):.1f}%")
            groups=list(dict.fromkeys(r["group"] for r in self.items))
            self.groups_table.setRowCount(len(groups))
            for i,group in enumerate(groups):
                rows=[r for r in self.items if r["group"]==group]
                values=[group,len(rows),len(auto_write_rows(rows)),
                        sum(r["valid"] and not r["ok"] for r in rows),sum(r["ok"] for r in rows)]
                for j,value in enumerate(values):
                    cell=QTableWidgetItem(str(value))
                    cell.setToolTip(f"{group} · Nhấn để mở danh sách")
                    if j:cell.setTextAlignment(Qt.AlignCenter)
                    self.groups_table.setItem(i,j,cell)
            missing=sum(not r["price"] for r in self.items)
            flagged=sum(bool(r["flags"]) or r["state"]=="Cần kiểm tra" for r in self.items)
            paths={r["path"] for r in self.items}
            queued=sum(1 for _,row,_ in self.writing_queue.recoverable(self.site) if row["path"] in paths)
            self.overview_detail.setText(f"{missing} thiếu giá bán lẻ   ·   {flagged} cần kiểm tra dữ liệu hoặc nội dung   ·   {queued} bài chờ tiếp tục")
        if n==1:self.thumbs.start(50)
        if n in (1,2):
            if self.imports.board.job:self.populate()
            if hasattr(self,"rows") and self.calendar == (n==2):
                return
            self.views[self.calendar]=(self.group,self.query.text(),self.filter.currentText())
            self.calendar=n==2
            self.configure_view()
            group,q,state=self.views.get(self.calendar,("","","Mọi trạng thái"))
            if self.calendar:
                if hasattr(self,"visible"):
                    self.selected={r["path"] for r in self.picked()}
                group,q,state="","","Đã chọn" if self.selected else "Mọi trạng thái"
            self.group=group if any(r["group"]==group for r in self.items+self.pending_photos()) else ""
            for key,b in self.cards:b.setChecked(key==self.group)
            self.query.blockSignals(True)
            self.query.setText(q)
            self.query.blockSignals(False)
            self.filter.blockSignals(True)
            self.filter.setCurrentText(state)
            self.filter.blockSignals(False)
            self.populate()
        if n==3:
            tokens=Counter()
            for row in self.items:
                if row["valid"]:tokens[row["model"]]+=row["usage"].get("total") or 0
            self.report_stats.setText("Token các bản hiện tại · "+("   /   ".join(
                f"{name}  {count:,}" for name,count in tokens.items()) or "Chưa có bài"))
            entries=self.store.project_events(r["sku"] for r in self.items)
            self.report.setRowCount(len(entries))
            for i,(at,sku,job,msg) in enumerate(entries):
                result="Lỗi" if msg.startswith("Lỗi") else "Hoàn tất"
                for col,value in enumerate((at,sku,job,result,msg)):
                    item=QTableWidgetItem(value)
                    item.setToolTip(value)
                    self.report.setItem(i,col,item)

    def export_report(self):
        filename,_=QFileDialog.getSaveFileName(self,"Xuất báo cáo","catalogue.xlsx","Excel (*.xlsx)")
        if not filename:return
        try:
            from openpyxl import Workbook
            from openpyxl.cell import WriteOnlyCell
            book=Workbook(write_only=True)
            def sheet(title,headers,records):
                tab=book.create_sheet(title)
                tab.freeze_panes="B2"
                tab.append(headers)
                for record in records:
                    cells=[]
                    for value in record:
                        cell=WriteOnlyCell(tab,value=value)
                        if isinstance(value,str):cell.data_type="s"
                        cells.append(cell)
                    tab.append(cells)
            sheet("Sản phẩm",["STT","SKU","Tên","Nhóm","Giá lẻ","SEO nội bộ","Trạng thái","Web","Model","Token","Cảnh báo"],
                  ([r["stt"],r["sku"],r["name"],r["group"],r["price"],r["score"],r["state"],
                    STATUS.get(r["remote"],""),r["model"],r["usage"].get("total"),r["reason"]] for r in self.items))
            sheet("Nhật ký",["Giờ","SKU","Tác vụ","Kết quả","Chi tiết"],
                  ([self.report.item(i,j).text() for j in range(5)] for i in range(self.report.rowCount())))
            book.save(filename)
            self.status.setText(f"Đã xuất báo cáo · {filename}")
        except Exception as exc:
            QMessageBox.warning(self,"Xuất Excel",friendly(exc))

    def free(self):
        if self.job or self.pdf.proc or self.imports.photo.job or self.imports.board.job or self.imports.board.reference:
            self.status.setText("Đang xử lý. Vui lòng đợi trước khi bắt đầu tác vụ khác.")
            return False
        return True

    def choose_pdf(self):
        if not self.free():return
        file,_=QFileDialog.getOpenFileName(self,"Đọc catalogue","","PDF (*.pdf)")
        if not file:return
        self.page(0)
        self.imports.select(0)
        self.pdf.load(file)

    def after_photo(self,index):
        if self.project and self.project["kind"]!="pdf":
            for e in self.project_data["files"].values():
                if e.get("sku")==getattr(self.imports.photo,"last_sku",None):e.pop("automatic",None)
        self.after_pdf(index)
        if self.imports.next_file:
            self.page(0)
            self.edit_photo(self.imports.next_file)
            return
        self.page(1)
        if self.items:
            self.inspect_sku(getattr(self.imports.photo,"last_sku",self.items[-1]["sku"]))
        self.status.setText("Đang xem thư viện ảnh · Chọn sản phẩm để viết bài.")

    def after_pdf(self,index):
        try:
            entry=self.projects.register(index)
            if self.project==entry:self.reload()
            else:self.activate(entry,overview=False)
        except (OSError,ValueError,KeyError) as exc:
            QMessageBox.warning(self,"Dự án",str(exc))

    def compare_index(self):
        if not self.index or not self.free():return
        old,_=QFileDialog.getOpenFileName(self,"Chọn metadata.json của catalogue cũ",
                                        str(self.index.parent.parent),"Catalogue (metadata.json)")
        if not old:return
        try:
            changes=compare_catalogues(Path(old),self.index)
        except (OSError,ValueError,KeyError) as exc:
            QMessageBox.warning(self,"So sánh catalogue",friendly(exc))
            return
        dialog=QDialog(self)
        dialog.setWindowTitle("Thay đổi so với catalogue cũ")
        dialog.resize(920,540)
        layout=QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"{len(changes)} SKU có thay đổi hoặc cần kiểm tra"))
        table=QTableWidget(len(changes),3)
        table.setHorizontalHeaderLabels(["SKU","Sản phẩm","Thay đổi"])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        table.setColumnWidth(0,150)
        table.setColumnWidth(2,230)
        for position,change in enumerate(changes):
            for col,value in enumerate(change):
                table.setItem(position,col,QTableWidgetItem(value))
        layout.addWidget(table)
        button(layout,"Đóng",dialog.accept)
        dialog.exec()

    def open_month(self):
        from auto_upload.ui.schedule_dialog import MonthDialog
        MonthDialog(self.items,self).exec()

    def map_category(self):
        row=self.current()
        if not self.free() or not row:return
        product=read(row["path"])
        group=product.get("Nhóm hàng") or product.get("Tiêu đề bảng")
        if not group:return
        if self.woo_categories:
            from html import unescape
            names={"Bỏ gán danh mục":0}
            for cat in sorted(self.woo_categories,key=lambda row:row["name"].casefold()):
                names[f'{unescape(cat["name"])} · #{cat["id"]}']=cat["id"]
            selected=self.store.category_for(product) or 0
            position=next((i for i,term_id in enumerate(names.values()) if term_id==selected),0)
            name,accepted=QInputDialog.getItem(self,"Danh mục WooCommerce",str(group),list(names),position,False)
            value=names.get(name,0)
        else:
            value,accepted=QInputDialog.getInt(self,"Danh mục WooCommerce",
                f"{group}\nID danh mục hiện có · nhập 0 để bỏ gán",
                self.store.category_for(product) or 0,0,2_000_000_000)
        if accepted:
            self.store.set_category(group,value)
            self.status.setText("Đã lưu danh mục cho nhóm.")

    def formula_prices(self):
        if not self.free():return
        rows=self.picked()
        if not rows or any(not r["sku"] or r["duplicate"] for r in rows):
            self.status.setText("Tích sản phẩm có SKU duy nhất để tính giá.")
            return
        markup,ok=QInputDialog.getDouble(self,"Tính giá lẻ","Tăng trên đơn giá sỉ (%)",30,0,1000,2)
        if not ok:return
        step,ok=QInputDialog.getItem(self,"Làm tròn giá","Làm tròn lên đến bội số VND",
                                     ["1000","5000","10000"],0,False)
        if not ok:return
        try:
            prices,missing=calculate_prices((read(r["path"]) for r in rows),markup,int(step))
            from auto_upload.ui.tools_dialogs import confirm_rows
            preview=[(r["sku"],r["name"],str(r["price"] or "—"),
                      f'{prices[r["sku"]]:,} ₫' if r["sku"] in prices else "Bỏ qua · thiếu giá sỉ") for r in rows]
            if prices and confirm_rows(self,"Xem trước công thức giá",["SKU","Sản phẩm","Giá đang dùng","Giá mới"],
                                       preview,"Lưu giá lẻ cục bộ"):
                self.store.set_prices(prices)
                self.reload()
            elif missing and not prices:
                self.status.setText("Các dòng đã chọn thiếu đơn giá sỉ chuẩn.")
        except (ValueError,OSError,sqlite3.Error) as exc:
            QMessageBox.warning(self,"Tính giá",friendly(exc))

    def edit_price(self):
        row=self.current()
        if not self.free() or not row or not row["sku"] or row["duplicate"]:return
        value,accepted=QInputDialog.getInt(self,"Giá bán lẻ","VND · nhập 0 để về giá trong PDF",
                                           row["price"] or 0,0,2_000_000_000)
        if accepted:
            self.store.set_prices({row["sku"]:value or None})
            self.reload()

    def import_prices(self):
        if not self.free():return
        filename,_=QFileDialog.getOpenFileName(self,"Nhập giá bán lẻ","","Bảng giá (*.csv *.xlsx)")
        if not filename:return
        known={r["sku"] for r in self.items if r["sku"] and not r["duplicate"]}
        try:
            updates=self.read_prices(filename,known)
            if updates and QMessageBox.question(self,"Nhập giá",f"Lưu {len(updates)} giá bán lẻ?",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                self.store.set_prices(updates)
                self.reload()
        except (OSError,ValueError,KeyError,ImportError) as exc:
            QMessageBox.warning(self,"Nhập giá",str(exc))

    @staticmethod
    def read_prices(filename,known):
        def parse(rows):
            updates={}
            header=next(rows,())
            cols={str(value).strip().upper(): i for i,value in enumerate(header)}
            if not all(key in cols for key in ("SKU","VND")):
                raise ValueError("Cần hai cột SKU và VND.")
            for row in rows:
                if not any(value is not None and value!="" for value in row):continue
                if len(row)<=max(cols["SKU"],cols["VND"]):
                    raise ValueError("Một dòng chưa đủ cột SKU và VND.")
                sku=str(row[cols["SKU"]]).strip()
                if sku not in known or sku in updates:
                    raise ValueError(f"SKU không hợp lệ hoặc lặp trong file: {sku}")
                price=int(str(row[cols["VND"]]).strip())
                if price<=0:raise ValueError(f"Giá VND phải lớn hơn 0: {sku}")
                updates[sku]=price
            return updates
        if Path(filename).suffix.lower()==".xlsx":
            from openpyxl import load_workbook
            workbook=load_workbook(filename,read_only=True,data_only=True)
            try:
                return parse(iter(workbook.active.values))
            finally:
                workbook.close()
        with open(filename,encoding="utf-8-sig",newline="") as stream:
            return parse(iter(csv.reader(stream)))
    def template_prompt(self):
        if not self.free():return
        row=self.current()
        if not row or not row.get("custom_layout"):
            self.status.setText("Chọn một sản phẩm thuộc mẫu PDF mới.")
            return
        from auto_upload.ui.column_dialog import PromptDialog
        try:
            PromptDialog(read(row["path"]),self.model.currentText().strip(),
                         self.fallbacks.text(),self).exec()
        except (ValueError,OSError,KeyError) as exc:
            QMessageBox.warning(self,"Prompt mẫu",str(exc))

    def open_links(self):
        from auto_upload.ui.product_links import ProductLinks
        names={r["sku"]:r["name"] for r in self.items}
        ProductLinks(self.store,names,self.latest_links,self,project_only=True).exec()

    def reload(self,*,products=None):
        if not self.index or self.job or self.imports.board.job:return
        current=self.current() if hasattr(self,"visible") else None
        names=dict(self.store.db.execute("SELECT sku,name FROM titles WHERE site=?",(self.site,)))
        approved=self.store.approved()
        remote=self.store.remote()
        prices=self.store.prices()
        items=[]
        review=ArticleReview()
        try:
            if products is None:products=self.store.indexed_products(self.index,records)
            trashed={Path(e["record"]).name for e in self.project_data.get("files",{}).values()
                     if e.get("trashed") and e.get("record")}
            for path,p in products:
                if path.name in trashed:continue
                sku=str(p.get("Mã sản phẩm") or "")
                pid,st,due=remote.get(sku,(None,"",""))
                source=digest(p)
                score="—"
                words=None
                valid=ok=False
                state="Chưa viết"
                warnings=[]
                usage={}
                seconds=0
                reason=""
                if sidecar(path).exists():
                    try:
                        a=article_for(path,p)
                        report=audit(p,a["content"])
                        reason=a["content"].get("review_reason","")
                        usage=a.get("usage") or {}
                        seconds=sum(c.get("seconds",0) or 0 for c in a.get("calls",[]) if isinstance(c,dict))
                        valid=True
                        score=str(sum(v is True for v in report["checks"].values()))+"/19"
                        words=report["main_words"]
                        ok=MIN_WORDS<=words<=MAX_WORDS and approved.get(str(path))==digest(a["content"])
                        state="Đã duyệt" if ok else ("Cần kiểm tra" if a["content"]["requires_review"] else "Chờ duyệt")
                        warnings=review.add(sku,a["content"])
                        if not MIN_WORDS<=words<=MAX_WORDS or (warnings and not ok):state="Cần kiểm tra"
                    except (ValueError,OSError,KeyError,TypeError,AttributeError):state="Cần kiểm tra"
                research=p.get("Nghiên cứu ảnh")
                report=research.get("result",{}) if research else {}
                source_state=("Từ PDF" if research is None else "Đã có nguồn" if report.get("sources")
                              else "Đã đọc nhãn" if report else "Nhập tay")
                items.append(dict(path=path,protected=valid and approved.get(str(path))==digest(a["content"]),words=words,photo_source=p.get("Nguồn ảnh",{}),research=source_state,custom_layout=bool(p.get("Dữ liệu cột")),photo=photo_path(path,p),usage=usage,model=(a.get("model") or "Khác") if valid else "",seconds=seconds,reason=reason,sku=sku,name=p.get("Tên sản phẩm") or "Thiếu tên",stt=p.get("STT"),
                    group=p.get("Tiêu đề bảng") or "Khác",subgroup=p.get("Nhóm hàng") or "",source=source,
                    price=prices.get(sku,p.get("Giá quy đổi (VND)",{}).get("Giá bán lẻ đề xuất")),pid=pid,remote=st,due=due,
                    state=state,score=score,valid=valid,ok=ok,seo_duplicates=warnings,
                    flags=[*(p.get("Cần kiểm tra") or []),*warnings]))
        except Exception as e:
            QMessageBox.warning(self,"Catalogue",friendly(e))
            return
        counts=Counter(r["sku"] for r in items)
        latest={}
        for _,sku,job,msg in self.store.project_events(counts,limit=5000):
            latest.setdefault((sku,job.startswith("Viết")),msg)
        for r in items:
            r["web_name"]=names.get(r["sku"])
            r["duplicate"]=counts[r["sku"]]>1
            for key,local in (("error",True),("web_error",False)):
                msg=latest.get((r["sku"],local),"")
                if local and self.project and self.project["kind"]=="folder":
                    entry=self.project_data["files"].get(r["photo_source"].get("file"),{})
                    msg=entry.get("write_error","")
                if local and msg.startswith("Chờ bổ sung") and not r["ok"]:
                    r.update(state="Chờ bổ sung",reason=msg)
                r[key]=msg if msg.startswith("Lỗi") else ""
            r["status"]=STATUS.get(r["remote"],r["state"])
            if not r["sku"]:r["status"]="Cần kiểm tra"
            if r["duplicate"]:r["status"]="Trùng SKU"
        if self.project and self.project["kind"] in ("folder","library"):
            from auto_upload.photo_store import status
            for row in items:
                source=self.project_data["files"].get((row.get("photo_source") or {}).get("file"),{})
                if source.get("automatic") and status(source)=="Cần xác nhận":
                    row["needs_identity"]=True
                    row["status"]="Cần xác nhận"
        self.items=items
        self.sync_project()
        self.refresh_photos()
        self.template_button.setVisible(not self.calendar and any(r.get("custom_layout") for r in items))
        self.review_dirty=False
        if self.writer_lock.tryLock(0):
            try:
                self.writing_queue.reconcile(self.site, items)
            finally:
                self.writer_lock.unlock()
        self.settings.setValue("index",str(self.index))
        self.selected.intersection_update(r["path"] for r in items)
        self.build_groups()
        self.populate(current["path"] if current else None)
        if self.stack.currentWidget()==self.review:self.review.refresh()
        if self.stack.currentIndex()==4:self.page(5)

    def populate(self,focus=None):
        self.rows=self.items+self.pending_photos()
        if self.calendar:
            self.rows=sorted(self.items,key=lambda r:(not r["due"],r["due"] or ""))
        t=self.table
        t.blockSignals(True)
        t.clearContents()
        t.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            when=from_server(r["due"]).strftime("%d/%m/%y %H:%M") if r["due"] else ""
            price=f'{r["price"]:,} ₫'.replace(",",".") if r["price"] is not None else "—"
            state=r["status"] if self.calendar or not r["sku"] or r["duplicate"] else r["state"]
            error=r["web_error" if self.calendar else "error"]
            if error:state="Lỗi"
            for j,text in enumerate(["",r["stt"] or "—",r["sku"],r["name"],price,r["score"],state,when]):
                cell=QTableWidgetItem(str(text))
                if not j and not r.get("pending"):cell.setCheckState(Qt.Checked if r["path"] in self.selected else Qt.Unchecked)
                if j in (1,5):cell.setTextAlignment(Qt.AlignCenter)
                if j==5 and text!="—":
                    font=cell.font()
                    font.setBold(True)
                    cell.setFont(font)
                cell.setToolTip(error or (r["reason"] if j==6 else "") or str(text))
                t.setItem(i,j,cell)
        t.blockSignals(False)
        self.summary.setText(f'{sum(r["valid"] for r in self.items)} bài đã viết    ·    '
            f'{sum(r["ok"] for r in self.items)} đã duyệt    ·    '
            f'{sum(bool(r["due"]) for r in self.items)} đã hẹn' if self.items else "Chọn PDF hoặc ảnh ở tab Nhập dữ liệu để bắt đầu")
        waiting=len(self.rows)-len(self.items)
        if self.calendar and not self.rows and self.project:
            self.summary.setText("Chưa có sản phẩm đã xác nhận trong dự án này.")
        if waiting:
            self.summary.setText(f"{waiting} ảnh chờ xử lý   ·   {len(self.items)} sản phẩm đã lưu   ·   Nhấp đúp ảnh để nhập thông tin")
        self.apply_filter(focus=focus)

    def apply_filter(self,*args,focus=None):
        if not hasattr(self,"rows"):return
        q=self.query.text().casefold().strip()
        f=self.filter.currentText()
        self.visible=[]
        self.table.blockSignals(True)
        target=None
        for i,r in enumerate(self.rows):
            if r.get("pending"):
                yes=(not self.group or self.group==r["group"]) and q in (r["sku"]+" "+r["name"]+" "+r["pending"]).casefold() and (
                    not self.filter.currentIndex() or f==r["state"] or (f=="Lỗi" and bool(r["error"])))
            else:
                yes=(q in (r["sku"]+" "+r["name"]+" "+r["subgroup"]).casefold() and
                 (not self.group or self.group==r["group"]) and
                 (not self.filter.currentIndex() or f==r["state"] or (self.calendar and f==r["status"]) or
                  (f=="Đã chọn" and r["path"] in self.selected) or (f=="Đã có bài" and r["valid"]) or
                  (f=="Dưới 1.000 từ" and r["valid"] and r["words"]<MIN_WORDS) or
                  (f=="Có thể hẹn" and not blocker(r)) or (f=="Thiếu giá" and not r["price"]) or
                  (f=="Trùng SKU" and r["duplicate"]) or (f=="Lỗi" and r["web_error" if self.calendar else "error"]) or
                  (f=="Cần kiểm tra" and (r["flags"] or not r["sku"]))))
            self.table.setRowHidden(i,not yes)
            if yes:
                self.visible.append(i)
                if r["path"]==focus:target=i
        self.table.setCurrentCell(target if target is not None else (self.visible[0] if self.visible else -1),3)
        self.table.blockSignals(False)
        self.details()
        self.count()
        self.thumbs.start(60)

    def current(self):
        i=self.table.currentRow()
        return self.rows[i] if i in self.visible and not self.rows[i].get("pending") else None

    def pending_current(self):
        i=self.table.currentRow()
        return self.rows[i] if i in self.visible and self.rows[i].get("pending") else None

    def details(self,*args):
        r=self.current()
        self.expand.setEnabled(bool(r and r["valid"]))
        self.edit_btn.setEnabled(self.expand.isEnabled())
        self.feedback_btn.setEnabled(self.expand.isEnabled())
        self.import_btn.setEnabled(bool(r))
        self.preview_title.setText("Xem trước bài viết" if r and r["valid"] else "Thông tin sản phẩm")
        if self.calendar:return
        pending=self.pending_current()
        self.expand.setText("Nhập thông tin" if pending else "Mở rộng")
        role(self.expand,"primary" if pending else "")
        self.photo_btn.setEnabled(not pending)
        if pending:
            self.expand.setEnabled(True)
            self.preview_title.setText("Ảnh chờ xử lý")
            e=self.project_data["files"][pending["pending"]]
            facts=e.get("report",{}).get("label",{}).get("facts",[])
            self.info.setHtml(f'<p align="center"><img src="{pending["photo"].as_uri()}" width="280"></p>' 
                              f'<h1>{escape(pending["name"])}</h1><p>{escape(pending["pending"])}</p>'
                              f'<b>{escape(e["research"])}</b><p>{"<br>".join(map(escape,facts))}</p>'
                              '<p>Xác nhận thông tin trước khi viết bài.</p>')
            return
        if not r:
            self.info.setPlainText("Không có sản phẩm phù hợp." if self.items else "Chưa có sản phẩm.")
            return
        try:
            p=read(r["path"])
            data=""
            if r["valid"]:
                article,panel=render_preview(r["path"],price_override=r["price"],qt=True)
                data=article+"<hr>"+panel
            else:
                picture=photo_path(r["path"],p)
                if picture.is_file():
                    data=f'<p align="center"><img src="{picture.as_uri()}" width="142"></p>'
                desc=escape(str(p.get("Mô tả sản phẩm") or "")).replace("\n","<br>")
                data+=f'<h1>{escape(r["name"])}</h1><small>SKU {escape(r["sku"])}</small><p>{desc}</p>'
            web=STATUS.get(r["remote"],"Chưa đồng bộ")
            head=f'<b>STT {r["stt"] or "—"}</b> &nbsp; · &nbsp; {escape(r["state"])} &nbsp; · &nbsp; SEO nội bộ <b>{r["score"]}</b> &nbsp; · &nbsp; Web {web}'
            if r.get("words") is not None:
                color="#b42318" if not MIN_WORDS<=r["words"]<=MAX_WORDS else "#087553"
                head+=f' &nbsp; · &nbsp; <b style="color:{color}">{r["words"]:,} từ</b>'
            if self.calendar and r["pid"]:
                head+=f'<p>#{r["pid"]} · {escape(str(r["web_name"] or r["name"]))}</p>'
            for note in (r["reason"] if not r["ok"] else "",r["flags"],r["web_error" if self.calendar else "error"]):
                if note:head+=f'<p style="color:#a54720">{escape(str(note))}</p>'
            self.info.setHtml("<body>"+head+"<hr>"+data+"</body>")
            self.info.verticalScrollBar().setValue(0)
        except Exception as exc:
            self.info.setPlainText(friendly(exc))

    def picked(self):
        return [self.rows[i] for i in self.visible if not self.rows[i].get("pending") and self.rows[i]["path"] in self.selected]

    def check_item(self,item):
        if item.column()!=0:return
        path=self.rows[item.row()]["path"]
        if item.checkState()==Qt.Checked:self.selected.add(path)
        else:self.selected.discard(path)
        if self.filter.currentText()=="Đã chọn":self.apply_filter()
        else:self.count()

    def count(self,*args):
        picked=self.picked()
        total=len(picked)
        hidden=len(self.selected)-total
        if self.calendar:
            self.planner.update_rows(picked)
            for b,title in [(self.draft_button,"Lưu bản nháp"),(self.public_button,"Đăng công khai")]:
                b.setText(f"{title} ({total})" if total else title)
        else:
            _,approve,write=self.local_buttons
            pending=sum(not r["valid"] for r in self.picked())
            ready=bool(total) and not pending
            auto_pending=len(auto_write_rows(self.items,self.group))
            role(approve,"primary" if ready else "approve")
            role(write,"primary" if pending else "")
            role(self.auto_button,"primary" if not total else "")
            self.auto_button.setText(f"{AUTO_WRITE} ({auto_pending})" if auto_pending else AUTO_WRITE)
            self.auto_button.setToolTip(f"Phạm vi: {self.group or 'Tất cả nhóm'} · {auto_pending} bài đủ điều kiện")
            self.auto_button.setEnabled(bool(auto_pending) and self.job is None)
            for b in self.local_buttons:b.setEnabled(bool(self.items))
            write.setText(f"Viết bài AI ({pending})" if pending else "Viết bài AI")
            approve.setText(f"Duyệt bài ({total})" if ready else "Duyệt bài")
        role(self.chosen,"warning" if hidden else "chosen" if self.selected else "status")
        self.chosen.setText(f"{len(self.visible)} đang hiện   ·   Chọn {total}"+
                            (f" · Bỏ qua {hidden} ẩn" if hidden else ""))
        self.chosen.setMinimumWidth(self.chosen.fontMetrics().horizontalAdvance(self.chosen.text())+36)

    def mark(self,value):
        self.table.blockSignals(True)
        for i in self.visible if value else range(len(self.rows)):
            if self.rows[i].get("pending"):continue
            path=self.rows[i]["path"]
            if value:self.selected.add(path)
            else:self.selected.discard(path)
            self.table.item(i,0).setCheckState(Qt.Checked if value else Qt.Unchecked)
        self.table.blockSignals(False)
        if not value and self.filter.currentText()=="Đã chọn":self.filter.setCurrentIndex(0)
        elif self.filter.currentText()=="Đã chọn":self.apply_filter()
        else:self.count()

    def inspect_sku(self,sku):
        if not sku or self.calendar:return
        path=next((r["path"] for r in self.rows if r["sku"]==sku),None)
        if path is None:
            self.status.setText("SKU này không có trong catalogue đang mở.")
            return
        self.query.clear()
        self.filter.setCurrentIndex(0)
        self.select_group("")
        self.apply_filter(focus=path)

    def search_photo(self):
        from urllib.parse import urlencode
        row=self.current()
        if not row or not row["sku"]:return
        query=urlencode({"q":f'"{row["sku"]}" {row["name"]}',"udm":"2"})
        QDesktopServices.openUrl(QUrl("https://www.google.com/search?"+query))

    def match_photo_library(self):
        if not self.free():return
        rows=[r for r in self.picked() if r["sku"] and not r["duplicate"]]
        if not rows:
            self.status.setText("Tích các dòng cần tìm ảnh theo SKU.")
            return
        directory=QFileDialog.getExistingDirectory(self,"Chọn thư mục ảnh có tên file theo SKU")
        if not directory:return
        try:
            photos=match_photos(directory,[r["sku"] for r in rows])
            previews=[(r["sku"],r["name"],photos[r["sku"]].name if r["sku"] in photos
                       else "Thiếu ảnh hoặc có nhiều ảnh cùng SKU") for r in rows]
            from auto_upload.ui.tools_dialogs import confirm_rows
            if not photos:
                self.status.setText("Không tìm thấy ảnh có tên khớp duy nhất với SKU.")
                return
            if not confirm_rows(self,"Ghép ảnh theo SKU",["SKU","Sản phẩm","Ảnh tìm thấy"],previews,"Lưu ảnh thay thế"):return
            failed=[]
            for row in rows:
                file=photos.get(row["sku"])
                if file:
                    try:prepare_photo(row["path"],file)
                    except (OSError,ValueError):failed.append(row["sku"])
            self.details()
            self.status.setText(f"Đã lưu {len(photos)-len(failed)} ảnh"+(f" · Lỗi: {', '.join(failed)}" if failed else ""))
        except OSError as exc:
            QMessageBox.warning(self,"Ghép ảnh",friendly(exc))

    def rewrite_short(self):
        if self.calendar or not self.free():return
        pool=self.picked() or [self.rows[i] for i in sorted(self.visible)]
        rows=[r for r in pool if r.get("valid") and not MIN_WORDS<=r.get("words",MIN_WORDS)<=MAX_WORDS and not r.get("protected")
              and r.get("sku") and not r.get("duplicate") and not r.get("ok") and not r.get("remote")]
        if not rows:
            self.status.setText("Không có bài ngắn chưa đăng trong phạm vi này.")
            return
        if QMessageBox.question(self,"Viết lại bài ngắn",
            f"Viết lại {len(rows)} bài ngoài 1.000–1.200 từ trong các dòng {'đã tích' if self.picked() else 'đang hiện'}? "
            "Gemini sẽ dùng hạn mức API. Chỉ thay bản trên máy khi đạt 1.000–1.200 từ. Bản cũ được lưu riêng.",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.launch("Viết lại",rows)

    def rewrite_duplicates(self):
        if not self.free():return
        pool=self.picked()
        rows=[dict(r,distinct=True) for r in pool if r.get("seo_duplicates") and r["sku"] and not r["duplicate"]]
        if not rows:
            self.status.setText("Tích các bài có cảnh báo trùng SEO để viết lại.")
            return
        if QMessageBox.question(self,"Viết lại bài trùng",f"Chạy Gemini cho {len(rows)} bài có cảnh báo trùng?",
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.launch("Viết lại",rows)

    def replace_photo(self):
        row=self.current()
        if not row or not self.free():return
        filename,_=QFileDialog.getOpenFileName(self,"Chọn ảnh sản phẩm","","Ảnh (*.png *.jpg *.jpeg *.webp)")
        if not filename:return
        try:
            prepare_photo(row["path"],filename)
            self.details()
            self.status.setText("Đã lưu ảnh thay thế. Có thể xem lại ở khung bên phải.")
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Thay ảnh",str(exc))

    def preview(self):
        pending=self.pending_current()
        if pending:
            self.open_photo_file(pending["pending"])
            return
        r=self.current()
        if not r:return
        if not r["valid"]:
            self.status.setText("Chưa có bài phù hợp. Hãy viết AI hoặc chọn bản đã lưu.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(export(r["path"],price_override=r["price"]))))

    def web(self):
        r=self.current()
        if r and r["pid"]:
            QDesktopServices.openUrl(QUrl(self.site+f'/wp-admin/post.php?post={r["pid"]}&action=edit'))
        else:self.status.setText("Tích sản phẩm và bấm Đồng bộ để tìm ID trên website.")

    def import_version(self):
        r=self.current()
        if not self.free() or not r:return
        name,_=QFileDialog.getOpenFileName(self,"Chọn final.json hoặc bản AI",str(r["path"].parent),"JSON (*.json)")
        if not name:return
        try:self.save_version(r,read(Path(name)))
        except Exception as e:QMessageBox.warning(self,"Bản AI",friendly(e))

    def save_version(self,r,a):
        from auto_upload.content.gemini_content import validate
        if a.get("source")!=r["source"]:raise ValueError("Bản AI khác sản phẩm hoặc nguồn đã thay đổi.")
        a["content"]=validate(json.dumps(a["content"]))
        path=r["path"]
        save(path,read(path),a)
        self.reload()

    def review_feedback(self,row=None):
        if not self.free():return
        row=row or self.current()
        if not row or not row["valid"]:return
        try:
            product=read(row["path"])
            draft=article_for(row["path"],product)
            report=audit(product,draft["content"])
        except (OSError,ValueError,KeyError) as exc:
            QMessageBox.warning(self,"Góp ý cho Gemini",friendly(exc))
            return
        dialog=QDialog(self)
        dialog.setWindowTitle(f'Góp ý cho Gemini · {row["sku"]}')
        dialog.resize(660,485)
        layout=QVBoxLayout(dialog)
        name=QLabel(row["name"])
        name.setTextFormat(Qt.PlainText)
        name.setWordWrap(True)
        name.setObjectName("sectionTitle")
        layout.addWidget(name)
        layout.addWidget(QLabel("Các mục cần xem lại"))
        warnings=QTextBrowser()
        warnings.setMaximumHeight(144)
        issues=[label for label,passed in report["checks"].items() if passed is False]
        note=report["review"]
        issues=[*([note] if note else []),*(row.get("flags") or []),*issues]
        warnings.setPlainText("\n".join("• "+issue for issue in dict.fromkeys(issues)) or "Các mục kiểm tra hiện tại đều đạt hoặc chờ xác minh.")
        layout.addWidget(warnings)
        layout.addWidget(QLabel("Góp ý của bạn"))
        feedback=QPlainTextEdit()
        feedback.setPlaceholderText("Ví dụ: sửa mục cách dùng theo catalogue, bỏ đoạn bảo quản bị lặp.")
        layout.addWidget(feedback,1)
        actions=line(layout)
        actions.addStretch()
        button(actions,"Quay lại",dialog.reject)
        submit=button(actions,"Gửi góp ý và viết lại",dialog.accept,True)
        submit.setEnabled(False)
        feedback.textChanged.connect(lambda:submit.setEnabled(0<len(feedback.toPlainText().strip())<=4000))
        feedback.setFocus()
        if dialog.exec()==QDialog.Accepted:
            self.launch("Viết lại",[dict(row,review_feedback=feedback.toPlainText().strip())])

    def edit(self,r=None):
        r=r or self.current()
        if not self.free() or not r or not r["valid"]:return
        a=read(sidecar(r["path"]))
        dialog=QDialog(self)
        dialog.setWindowTitle("Chỉnh bài trên máy · Không thay đổi bản trên web")
        dialog.resize(860,680)
        form=QFormLayout(dialog)
        fields={}
        for key,label in [("title","Tên"),("focus_keyword","Từ khóa"),("seo_title","Tiêu đề SEO"),
                          ("slug","Đường dẫn"),("meta_description","Meta"),("short_description","Mô tả ngắn"),
                          ("content_html","HTML")]:
            fields[key]=(QPlainTextEdit if key=="content_html" else QLineEdit)(a["content"][key])
            form.addRow(label,fields[key])
        apply=QPushButton("Lưu phiên bản mới")
        apply.clicked.connect(dialog.accept)
        form.addRow(apply)
        if dialog.exec():
            for k,w in fields.items():a["content"][k]=w.toPlainText() if k=="content_html" else w.text()
            a["key"]="edited-"+digest(a["content"])
            try:self.save_version(r,a)
            except Exception as e:QMessageBox.warning(self,"Lỗi dữ liệu",friendly(e))

    def action(self,job,single=False):
        if not self.free():return
        if self.calendar == (job in ("Viết AI","Viết lại","Duyệt")):return
        rows=([self.current()] if self.current() else []) if single else self.picked()
        if not rows:
            self.status.setText("Tích ô ở đầu dòng sản phẩm cần xử lý.")
            return
        if any(not r["sku"] or r["duplicate"] for r in rows):
            return QMessageBox.warning(self,job,"Bỏ chọn SKU trùng hoặc thiếu trước khi tiếp tục.")
        if job=="Viết AI":
            rows=[r for r in rows if not r["valid"]]
            if not rows:
                self.status.setText("Các dòng đã có bài. Chọn một dòng và bấm Viết lại nếu cần.")
                return
        if job in ("Duyệt","Lưu nháp","Cập nhật nháp") and any(r.get("valid") and not MIN_WORDS<=r["words"]<=MAX_WORDS for r in rows):
            return QMessageBox.warning(self,job,"Có bài ngoài 1.000–1.200 từ. Chọn Viết tự động để biên tập lại.")
        if job in ("Viết lại","Cập nhật nháp") and len(rows)>1:
            return QMessageBox.warning(self,job,"Chọn đúng một sản phẩm để ghi lại.")
        if job in ("Duyệt","Lưu nháp","Cập nhật nháp") and not all(r["valid"] for r in rows):
            return QMessageBox.warning(self,job,"Cần có bài AI đúng dữ liệu nguồn.")
        if job=="Hủy lịch" and not all(r["remote"]=="future" for r in rows):
            return QMessageBox.warning(self,job,"Chọn các dòng đã hẹn giờ.")
        if job=="Lưu nháp" and any(r["pid"] or not r["price"] for r in rows):
            return QMessageBox.warning(self,job,"Chỉ tạo nháp mới cho bài có giá và chưa có trên web. Với nháp cũ, dùng Cập nhật nháp.")
        if job=="Đăng ngay":
            invalid=[r for r in rows if (r["pid"] and r["remote"]!="draft")
                     or (not r["pid"] and (r["remote"] or not r["valid"] or not r["ok"] or not r["price"]))]
            if invalid:
                return QMessageBox.warning(self,"Chưa thể công khai",
                    "Chọn nháp trên web hoặc bài mới đã duyệt và có giá. Kiểm tra SKU "
                    +", ".join(r["sku"] for r in invalid[:6]))
            drafts=sum(bool(r["pid"]) for r in rows)
            text="\n".join(f'{("Nháp #"+str(r["pid"])) if r["pid"] else "Bài mới"} · {r["sku"]} · '
                           f'{(r["web_name"] or r["name"]) if r["pid"] else r["name"]}' for r in rows)
            box=QMessageBox(QMessageBox.Warning,"Xác nhận đăng công khai",
                f"Đăng công khai ngay {len(rows)} sản phẩm trên {self.site}?\n"
                f"{len(rows)-drafts} bài mới đã duyệt  ·  {drafts} bản nháp trên web\n"
                "Khách truy cập sẽ thấy sản phẩm ngay. "
                +("Nháp có sẵn dùng nội dung trên web, bỏ qua thay đổi trên máy. " if drafts else "")
                +"\n\n"+"\n".join(text.splitlines()[:3])+("\nXem đầy đủ trong Chi tiết." if len(rows)>3 else ""),
                QMessageBox.Yes|QMessageBox.No,self)
            box.setTextFormat(Qt.PlainText)
            box.button(QMessageBox.Yes).setText("Đăng công khai")
            box.button(QMessageBox.No).setText("Quay lại")
            box.setDetailedText(text)
            box.setDefaultButton(QMessageBox.No)
            if box.exec()==QMessageBox.Yes:self.launch(job,rows)
            return
        if job=="Hẹn giờ":
            if not self.planner.times:return
            dialog=PlanDialog(rows,self.store.remote(),self,self.planner.times,end_time=None)
            if not dialog.exec():return
            rows=[dict(r,when=t) for r,t in zip(rows,dialog.times)]
        elif job!="Đồng bộ":
            note={"Duyệt":"Xác nhận đã kiểm tra dữ liệu và nội dung, kể cả các cảnh báo.",
                  "Lưu nháp":"Tải ảnh và tạo nháp mới. Không ghi đè sản phẩm đã có.",
                  "Cập nhật nháp":"Thay nội dung, ảnh và giá của nháp trên web bằng bản trên máy.",
                  "Hủy lịch":"Đưa các bài đã hẹn về nháp trên máy chủ.",
                  "Viết lại":"Tạo bản AI mới thay bản trên máy. Bản cũ sẽ được lưu riêng.",
                  "Viết AI":"Gửi dữ liệu sản phẩm cho Gemini, có thể tiêu tốn hạn mức."}[job]
            scope=self.site if self.calendar else "Chỉ những dòng đã tích đang hiển thị"
            if QMessageBox.question(self,job,f"{scope}\n{job} · {len(rows)} sản phẩm\n{note}",
                                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        if job=="Duyệt":
            try:
                for r in rows:self.store.approve(r["path"],article_for(r["path"],read(r["path"])))
            except Exception as exc:
                QMessageBox.warning(self,job,friendly(exc))
                self.reload()
                return
            self.reload()
            self.status.setText("Đã duyệt trên máy. Chưa gửi lên website.")
            return
        self.launch(job,rows)

    def busy(self,on):
        self.pause.setVisible(on)
        self.stop.setVisible(on)
        self.pause.setEnabled(on)
        self.stop.setEnabled(on)
        self.progress.setVisible(on)
        self.channel_panel.setEnabled(not on)
        self.nav[0].setEnabled(not on)
        self.picker.setEnabled(not on)
        self.pause.setText("Tạm dừng")
        for b in self.web_buttons:
            b.setEnabled(not on)
        if on:self.auto_button.setEnabled(False)

    def start_auto_writing(self):
        if self.calendar or not self.free():return
        group=self.group
        self.reload()
        rows=auto_write_rows(self.items,group)
        if not rows:
            self.status.setText("Nhóm đang mở đã hết bài đủ điều kiện viết tự động.")
            return
        scope=group or "Tất cả nhóm trong catalogue"
        from auto_upload.ui.writing_dialog import WritingDialog
        dialog=WritingDialog(self,scope,rows)
        if dialog.exec() and dialog.chosen:
            self.launch(AUTO_WRITE,dialog.chosen)

    def resume_writing(self):
        if not self.free():return
        scope=self.group or "Tất cả nhóm"
        self.reload()
        known={r["path"].resolve():r for r in self.items
               if r["sku"] and not r["duplicate"] and (not self.group or r["group"]==self.group)}
        pending=[(job,row,state) for job,row,state in self.writing_queue.recoverable(self.site)
                 if row["path"] in known and known[row["path"]]["source"]==row["source"]
                 and known[row["path"]]["sku"]==row["sku"]]
        if not pending:
            self.status.setText("Nhóm đang mở không có bài chờ hoặc lỗi cần chạy lại.")
            return
        job=pending[0][0]
        rows=[row for kind,row,state in pending if kind==job]
        fixing=sum(bool(r.get("repair_hash")) for r in rows)
        if QMessageBox.question(self,"Hàng đợi AI",f"{scope}\n{job} · tiếp tục {len(rows)-fixing} bài viết và {fixing} bài chờ sửa?",
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.launch(job,rows)

    def launch(self,job,rows):
        if not self.free():return
        if job not in ("Đồng bộ","Hủy lịch") and any(r.get("needs_identity") for r in rows):
            return QMessageBox.warning(self,job,"Xác nhận đúng sản phẩm trong Nhập dữ liệu trước khi tiếp tục.")
        if job!="Kết nối" and not job.startswith("Viết") and self.channels.items[self.channels.current]["mode"]!="woo":
            return QMessageBox.warning(self,job,"Chọn kênh WooCommerce trong Cài đặt.")
        self.progress.setRange(0,len(rows))
        self.progress.setValue(0)
        primary=self.model.currentText().strip()
        if job.startswith("Viết") and (not primary or "," in primary):
            return QMessageBox.warning(self,job,"Chọn một model chính.")
        fallback=",".join(model_order(primary,self.fallbacks.text())[1:])
        if job.startswith("Viết"):
            if not self.writer_lock.tryLock(0):
                self.status.setText("Một cửa sổ khác đang chạy hàng đợi viết AI.")
                return
            try:
                if not all(row.get("queue_id") for row in rows):
                    rows=self.writing_queue.enqueue(self.site,job,rows)
            except (OSError,sqlite3.Error) as exc:
                self.writer_lock.unlock()
                QMessageBox.warning(self,"Hàng đợi AI",friendly(exc))
                return
        self.job=Jobs(job,rows,self.site,self.user,primary,self,fallback=fallback)
        self.busy(True)
        self.job.categories.connect(self.remember_categories)
        if job.startswith("Viết"):
            self.gen_log.begin([r for r in rows if not r.get("repair_hash")],self.job.model)
            self.job.writing.connect(self.show_stage)
            self.job.writing.connect(self.gen_log.append)
        self.first_written=None
        self.job.progress.connect(self.update_status)
        self.job.finished.connect(self.finish)
        self.job.start()

    def show_stage(self,sku,stage,detail):
        if not self.job:return
        if stage=="Hàng sửa":
            self.progress.setRange(0,0)
            self.gen_log.summary.setText("Đã xong lượt viết · đang sửa các bài đã lưu")
        if self.progress.maximum()==0:
            self.status.setText(f"Sửa bài · {sku} · {stage} · {detail[:90]}")
            if stage=="Kết quả sửa":
                row=next((r for r in self.rows if r["sku"]==sku),None)
                if row is not None and self.current() is row:self.details()
            return
        current=self.job.done
        self.status.setText(f"{min(len(self.job.rows),current+1)}/{len(self.job.rows)} · {sku} · {stage} · {detail[:90]}")

    def remember_categories(self,entries):
        self.woo_categories=entries

    def update_status(self,i,sku,msg):
        self.progress.setValue(i)
        if self.job and self.job.job=="Kết nối":self.channel_panel.connection.setText(msg)
        self.status.setText(f"{i}/{self.progress.maximum()}   {sku}   {msg}")
        if not self.job or not self.job.job.startswith("Viết"):return
        if msg=="Đang xử lý…" or msg.startswith("Lỗi") or not sku:
            self.gen_log.progress(sku,msg)
        if not sku:return
        pos=next((j for j,r in enumerate(self.rows) if r["sku"]==sku),None)
        if pos is None:return
        row=self.rows[pos]
        state="Đang viết…"
        if msg.startswith("Chờ bổ sung"):
            state="Chờ bổ sung"
            row.update(state=state,error="",reason=msg)
            self.gen_log.progress(sku,msg)
        elif msg.startswith("Lỗi"):
            row["error"]=msg
            state="Lỗi"
        elif msg!="Đang xử lý…":
            try:
                path=row["path"]
                product=read(path)
                data=article_for(path,product)["content"]
                report=audit(product,data)
                row["words"]=report["main_words"]
                checks=report["checks"]
                ok=self.store.approved().get(str(path))==digest(data)
                state="Đã duyệt" if ok else ("Cần kiểm tra" if data["requires_review"] else "Chờ duyệt")
                row.update(valid=True,ok=ok,error="",state=state,
                           score=f"{sum(v is True for v in checks.values())}/19")
                self.table.item(pos,5).setText(row["score"])
                self.gen_log.progress(sku,f'{msg} · SEO {row["score"]} · {state}')
                if self.first_written is None:
                    self.first_written=path
                    if not self.calendar and self.stack.currentIndex()==1 and pos in self.visible:
                        self.table.setCurrentCell(pos,3)
            except (ValueError,KeyError,OSError) as exc:
                row["error"]=friendly(exc)
                state="Lỗi"
                self.gen_log.progress(sku,"Lỗi · "+row["error"])
        if self.project and self.project["kind"] in ("folder","library"):
            entry=self.project_data["files"].get(row["photo_source"].get("file"))
            if entry is not None and msg!="Đang xử lý…":
                entry["write_error"]=msg if msg.startswith("Chờ bổ sung") else row.get("error","")
                self.sync_project()
        if not self.calendar:
            cell=self.table.item(pos,6)
            cell.setText(state)
            cell.setToolTip(row["error"] or state)
            self.count()
            if self.current() is row:self.details()

    def finish(self):
        task=self.job
        if task.job in ("Đăng ngay","Lưu nháp","Cập nhật nháp","Hẹn giờ","Hủy lịch"):
            self.latest_links=set(task.completed_skus)
            self.links_button.setText(f"Link bài đăng · {len(self.latest_links)} mới" if self.latest_links else "Link bài đăng")
        if task.job.startswith("Viết"):
            self.writer_lock.unlock()
            self.gen_log.finish()
            if task.repairs_total:
                self.gen_log.summary.setText(f"{task.done-task.failures} đã xử lý · {task.failures} lỗi · xử lý hàng sửa {task.repairs_done}/{task.repairs_total}")
        self.job=None
        self.busy(False)
        self.status.setText(f"{task.job} · {task.done}/{len(task.rows)} · {task.failures} lỗi   |   "+self.status.text())
        task.deleteLater()
        if self.first_written and not self.calendar and self.filter.currentText() in ("Chưa viết","Lỗi"):
            self.filter.setCurrentIndex(0)
            if self.stack.currentIndex()==1:self.apply_filter(focus=self.first_written)
        if task.job!="Kết nối":self.reload()
        if self.stack.currentIndex()==2:self.page(3)

    def pause_work(self):
        if self.job.paused.is_set():
            self.job.paused.clear()
            self.pause.setText("Tạm dừng")
        else:
            self.job.paused.set()
            self.pause.setText("Tiếp tục")
            self.status.setText("Sẽ tạm dừng sau sản phẩm hiện tại.")

    def stop_work(self):
        self.job.stop.set()
        self.status.setText("Dừng sau sản phẩm hiện tại. Lịch đã gửi vẫn có hiệu lực.")

    def closeEvent(self,event):
        if not self.free():
            event.ignore()
            return
        self.settings.setValue("split",self.split.saveState())
        self.settings.setValue("logSplit",self.left.saveState())
        self.store.close()
        self.pdf.close()
        event.accept()


def main():
    load_dotenv(ENV_FILE,encoding="utf-8-sig",interpolate=False)
    app=QApplication(sys.argv)
    w=Manager()
    w.show()
    if len(sys.argv)>1:
        w.page(0)
        w.imports.select(0)
        w.pdf.load(sys.argv[1])
    sys.exit(app.exec())


if __name__=="__main__":
    main()


