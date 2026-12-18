"""Quick access to the last confirmed WooCommerce links on this site."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QColor
from PySide6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QHBoxLayout,
    QLineEdit, QTabBar, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QPushButton, QLabel)

from auto_upload.ui.theme import StatusBadge, colors

LABELS={"publish":"Đã đăng","draft":"Bản nháp","future":"Đã hẹn"}


def product_url(site,pid,state,permalink):
    # A draft's permalink may return a 404. Open a logged-in preview instead.
    fallback=f"{site}/?post_type=product&p={int(pid)}"
    if state!="publish":
        return fallback+"&preview=true"
    url=QUrl(permalink or "")
    base=QUrl(site)
    if (url.isValid() and url.scheme()=="https" and url.host()==base.host()
            and url.port(443)==base.port(443) and not url.userInfo()
            and url.path().rstrip("/")!=base.path().rstrip("/")
            and not url.hasQuery() and not url.hasFragment()):
        return url.toString(QUrl.FullyEncoded)
    return fallback


class ProductLinks(QDialog):
    def __init__(self,store,names,latest,parent=None,*,project_only=False):
        super().__init__(parent)
        self.setWindowTitle("Link bài đăng")
        self.resize(1040,550)
        self.site=store.site.rstrip("/")
        self.latest=latest
        self.records=[(sku,pid,state,name or names.get(sku) or f"#{pid}",
                       product_url(self.site,pid,state,url))
                      for sku,pid,state,name,url in store.product_links() if not project_only or sku in names]
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18)
        layout.setSpacing(12)
        heading=QLabel("Link bài đăng")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        self.tabs=QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setAccessibleName("Trạng thái bài đăng")
        palette=colors()
        self.tabs.setStyleSheet("""
            QTabBar::tab { background:%(surface)s; color:%(text)s; border:1px solid %(border)s;
                padding:9px 17px; margin-right:6px; border-radius:8px; font-weight:600; }
            QTabBar::tab:hover { background:%(hover)s; border-color:%(blue)s; }
            QTabBar::tab:selected { background:#364bdd; border-color:#364bdd; color:white; }
        """ % palette)
        self.labels={"all":"Tất cả",**LABELS}
        if latest:
            self.labels["latest"]="Vừa lưu"
        for key,label in self.labels.items():
            self.tabs.setTabData(self.tabs.addTab(label),key)
        self.tabs.setCurrentIndex(0)
        layout.addWidget(self.tabs)
        top=QHBoxLayout()
        layout.addLayout(top)
        self.search=QLineEdit()
        self.search.setPlaceholderText("Tìm theo tên, SKU hoặc ID trên web…")
        top.addWidget(self.search,1)
        self.copy_all=QPushButton("Sao chép danh sách")
        self.copy_all.setAutoDefault(False)
        self.copy_all.clicked.connect(self.copy_list)
        top.addWidget(self.copy_all)
        self.table=t=QTableWidget(0,4)
        t.setHorizontalHeaderLabels(["Sản phẩm","SKU","Trạng thái","Link · bấm để mở"])
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setAlternatingRowColors(True)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(48)
        t.setItemDelegateForColumn(2,StatusBadge(t))
        t.setColumnWidth(1,145)
        t.setColumnWidth(2,114)
        for col in (0,3):
            t.horizontalHeader().setSectionResizeMode(col,QHeaderView.Stretch)
        t.setWordWrap(False)
        layout.addWidget(t,1)
        self.info=QLabel()
        layout.addWidget(self.info)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        self.note=QLabel()
        self.note.setTextFormat(Qt.PlainText)
        bar.addWidget(self.note,1)
        self.actions=[]
        for title,fn in (("Sao chép link",self.copy_one),("Mở quản trị",self.edit),("Mở bài",self.visit)):
            b=QPushButton(title)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            self.actions.append(b)
            bar.addWidget(b)
        self.actions[-1].setObjectName("primary")
        self.search.textChanged.connect(self.refresh)
        self.tabs.currentChanged.connect(self.refresh)
        t.currentCellChanged.connect(self.selection)
        t.cellClicked.connect(lambda r,c:self.visit() if c==3 else None)
        t.cellDoubleClicked.connect(lambda r,c:self.visit() if c!=3 else None)
        self.refresh()

    def refresh(self):
        mode=self.tabs.tabData(self.tabs.currentIndex())
        q=self.search.text().strip().casefold()
        matches=[row for row in self.records if q in f"{row[0]} {row[1]} {row[3]}".casefold()]
        for index,(key,label) in enumerate(self.labels.items()):
            rows=[r for r in matches if key in ("all",r[2]) or (key=="latest" and r[0] in self.latest)]
            self.tabs.setTabText(index,f"{label} ({len(rows)})")
            if key==mode:
                self.rows=rows
        t=self.table
        t.setRowCount(0)
        t.setRowCount(len(self.rows))
        for i,(sku,pid,state,name,url) in enumerate(self.rows):
            for col,value in enumerate((name,sku,LABELS[state],f"#{pid}   {url}")):
                item=QTableWidgetItem(value)
                item.setToolTip(url if col==3 else value)
                if col==3:
                    item.setForeground(QColor(colors()["blue"]))
                    font=item.font()
                    font.setUnderline(True)
                    item.setFont(font)
                t.setItem(i,col,item)
        if self.rows:t.setCurrentCell(0,0)
        self.copy_all.setEnabled(bool(self.rows))
        self.info.setText("Theo lần đồng bộ gần nhất. Xem nháp hoặc bài đã hẹn cần đăng nhập WordPress."
                          if self.records else "Chưa có link. Chọn sản phẩm và bấm Đồng bộ trong Đăng và lịch.")
        self.selection()

    def selection(self):
        active=self.table.currentRow()
        for b in self.actions:b.setEnabled(active>=0)
        self.note.setText(f"{len(self.rows)} bài   ·   {self.site}" if self.rows else "Không có bài phù hợp")
        if active>=0:
            self.actions[-1].setText("Mở bài" if self.rows[active][2]=="publish" else "Xem trước")

    def copy_list(self):
        QApplication.clipboard().setText("\n".join(row[4] for row in self.rows))
        self.note.setText(f"Đã sao chép {len(self.rows)} link")

    def copy_one(self):
        QApplication.clipboard().setText(self.rows[self.table.currentRow()][4])
        self.note.setText("Đã sao chép link")

    def edit(self):
        pid=self.rows[self.table.currentRow()][1]
        self.open_link(f"{self.site}/wp-admin/post.php?post={pid}&action=edit")

    def visit(self):
        self.open_link(self.rows[self.table.currentRow()][4])

    def open_link(self,url):
        if not QDesktopServices.openUrl(QUrl(url)):
            self.note.setText("Không mở được trình duyệt. Hãy sao chép link.")
