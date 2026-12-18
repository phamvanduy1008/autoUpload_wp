from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QComboBox,QLabel,
    QLineEdit,QPushButton,QCheckBox,QMessageBox,QScrollArea,QDialog)
from auto_upload import automation
from auto_upload.channels import KEYS
from auto_upload.content.model_pool import model_order


def heading(text):
    label=QLabel(text)
    label.setObjectName("sectionTitle")
    return label


def btn(text,callback,primary=False):
    b=QPushButton(text)
    if primary:b.setObjectName("primary")
    b.clicked.connect(lambda _:callback())
    return b


class ChannelDialog(QDialog):
    def __init__(self,panel,new):
        super().__init__(panel)
        self.panel=panel
        channels=panel.manager.channels
        self.key="" if new else channels.current
        self.base=channels.items[channels.current]
        self.clone=not new and not self.key
        self.setWindowTitle("Thêm kênh" if new else "Chỉnh sửa kênh")
        self.resize(650,min(760,self.screen().availableGeometry().height()-80))
        layout=QVBoxLayout(self)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        area=QWidget()
        scroll.setWidget(area)
        layout.addWidget(scroll)
        form=QFormLayout(area)
        form.setVerticalSpacing(7)
        self.fields={}
        def field(key,title,value="",hint=""):
            edit=QLineEdit(value)
            edit.setPlaceholderText(hint)
            self.fields[key]=edit
            form.addRow(title,edit)
            return edit
        form.addRow(heading("Website WordPress"))
        field("name","Tên kênh","" if new else self.base["name"] if self.key else self.base["url"].removeprefix("https://"),"Ví dụ · Cửa hàng Hà Nội")
        field("url","Website","" if new else self.base["url"],"https://example.com").setReadOnly(bool(self.key))
        mode=self.mode=QComboBox()
        mode.addItem("WooCommerce · Sản phẩm","woo")
        mode.addItem("WordPress · Bài viết","wp")
        if not new:mode.setCurrentIndex(mode.findData(self.base["mode"]))
        form.addRow("Chế độ",mode)
        field("user","Tên đăng nhập","" if new else self.base["user"])
        def password(key,title):
            edit=field(key,title,hint="Để trống để giữ khóa hiện có" if not new else "")
            edit.setEchoMode(QLineEdit.Password)
            edit.setStyleSheet("QLineEdit { lineedit-password-character: 42; }")
            return edit
        password(KEYS[1],"Mật khẩu ứng dụng")
        woo=[password(KEYS[2],"Consumer Key · ck_"),password(KEYS[3],"Consumer Secret · cs_")]
        def toggle():
            for edit in woo:form.setRowVisible(edit,mode.currentData()=="woo")
        mode.currentIndexChanged.connect(toggle)
        toggle()
        form.addRow(heading("Gemini"))
        password(KEYS[0],"API key")
        self.copy=QCheckBox("Dùng khóa Gemini của kênh đang mở nếu để trống")
        if new:form.addRow(self.copy)
        field("model","Model chính",panel.manager.model.currentText())
        field("fallback","Model dự phòng",panel.manager.fallbacks.text(),"Phân cách bằng dấu phẩy")
        info=QLabel("Khi lưu, tạo bản riêng từ .env và giữ nguyên tệp gốc." if self.clone else
                    "Khóa được lưu trong Windows Credential Manager. Khi đổi tài khoản, nhập lại mật khẩu và khóa WooCommerce.")
        info.setWordWrap(True)
        layout.addWidget(info)
        row=QHBoxLayout()
        layout.addLayout(row)
        row.addStretch()
        row.addWidget(btn("Hủy",self.reject))
        row.addWidget(btn("Lưu và dùng kênh",self.submit,True))

    def submit(self):
        manager=self.panel.manager
        if not manager.free():return
        fields={k:v.text().strip() for k,v in self.fields.items() if k not in KEYS}
        fields["mode"]=self.mode.currentData()
        values={k:self.fields[k].text().strip() for k in KEYS}
        url=self.base["url"]
        try:
            if self.clone or self.copy.isChecked():
                names=["gemini",f'wp:{url}:{self.base["user"]}',"woo-key:"+url,"woo-secret:"+url]
                for i,k in enumerate(KEYS):
                    if i and (not self.clone or fields["url"].rstrip("/")!=url or fields["user"]!=self.base["user"]):continue
                    if values[k] or (i>1 and fields["mode"]!="woo"):continue
                    try:values[k]=automation.secret(names[i],k)
                    except ValueError:pass
            manager.channels.save(self.key,fields,values,automation.vault,automation.SERVICE)
        except ValueError as exc:
            return QMessageBox.warning(self,"Kiểm tra cấu hình",str(exc))
        except Exception:
            return QMessageBox.warning(self,"Chưa lưu được","Kiểm tra quyền ghi dữ liệu và Windows Credential Manager.")
        self.panel.apply()
        self.accept()


class ChannelPanel(QWidget):
    def __init__(self,manager):
        super().__init__()
        self.manager=manager
        layout=QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(heading("Kênh đăng bài"))
        row=QHBoxLayout()
        layout.addLayout(row)
        self.picker=QComboBox()
        self.picker.setMinimumContentsLength(24)
        self.picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.picker,1)
        self.change=btn("Chuyển kênh",self.switch,True)
        row.addWidget(self.change)
        self.picker.currentIndexChanged.connect(lambda:self.change.setEnabled(self.picker.currentData()!=manager.channels.current))
        row.addWidget(btn("+ Thêm kênh",lambda:self.edit(True)))
        card=QWidget()
        card.setObjectName("panel")
        layout.addWidget(card)
        box=QVBoxLayout(card)
        box.setContentsMargins(20,18,20,18)
        box.setSpacing(12)
        self.current=heading("")
        self.current.setTextFormat(Qt.PlainText)
        box.addWidget(self.current)
        self.details=QLabel()
        self.details.setTextFormat(Qt.PlainText)
        box.addWidget(self.details)
        form=QFormLayout()
        box.addLayout(form)
        manager.model=QComboBox()
        manager.model.setEditable(True)
        manager.fallbacks=QLineEdit()
        form.addRow("Gemini · Model chính",manager.model)
        form.addRow("Model dự phòng",manager.fallbacks)
        box.addWidget(QLabel("Thay đổi model áp dụng trong phiên. Chọn Chỉnh sửa để lưu cho kênh."))
        row=QHBoxLayout()
        box.addLayout(row)
        row.addWidget(btn("Chỉnh sửa kênh đang dùng",lambda:self.edit(False),True))
        row.addWidget(btn("Kiểm tra kết nối",lambda:manager.launch("Kết nối",[{"sku":""}])))
        row.addStretch()
        self.connection=QLabel("Chưa kiểm tra kết nối")
        self.connection.setTextFormat(Qt.PlainText)
        box.addWidget(self.connection)
        self.note=QLabel()
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        layout.addWidget(heading("Dữ liệu và bảo mật"))
        row=QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(btn("Sao lưu cơ sở dữ liệu",manager.backup_databases))
        self.move=btn("Chuyển khóa .env vào Windows",manager.move_credentials)
        row.addWidget(self.move)
        row.addStretch()
        layout.addWidget(QLabel("Giờ Việt Nam · UTC+7    /    Gemini 10 yêu cầu/phút    /    Website 15 yêu cầu/phút"))
        layout.addStretch()
        self.refresh()

    def edit(self,new):
        if self.manager.free():
            dialog=ChannelDialog(self,new)
            dialog.exec()
            dialog.deleteLater()

    def switch(self):
        m=self.manager
        if not m.free() or self.picker.currentData()==m.channels.current:return
        try:m.channels.use(self.picker.currentData())
        except OSError:return QMessageBox.warning(self,"Chưa chuyển được","Kiểm tra quyền ghi thư mục dữ liệu.")
        self.apply()

    def apply(self):
        m=self.manager
        p=m.channels.items[m.channels.current]
        m.site=m.store.site=p["url"]
        m.user=p["user"]
        m.woo_categories=[]
        m.selected.clear()
        m.latest_links.clear()
        m.links_button.setText("Link bài đăng")
        self.refresh()
        if m.index:m.reload()
        m.gen_log.history(m.store.project_events((r["sku"] for r in m.items),limit=50,writing=True))
        m.status.setText("Đang dùng "+m.site+" · Chưa kiểm tra kết nối")

    def refresh(self):
        m=self.manager
        c=m.channels
        self.picker.clear()
        for k,p in c.items.items():self.picker.addItem(p["name"]+"   ·   "+p["url"],k)
        self.picker.setCurrentIndex(self.picker.findData(c.current))
        p=c.items[c.current]
        self.change.setEnabled(False)
        m.site_label.setTextFormat(Qt.PlainText)
        m.site_label.setText(p["url"].removeprefix("https://") or "Chưa cấu hình website")
        self.current.setText("Đang dùng · "+p["name"])
        self.details.setText(p["url"]+"     /     "+p["user"]+"     /     "+("WooCommerce" if p["mode"]=="woo" else "WordPress"))
        m.model.clear()
        m.model.addItems(model_order(p["model"],p["fallback"]))
        m.fallbacks.setText(p["fallback"])
        self.connection.setText("Chưa kiểm tra kết nối")
        self.move.setVisible(not c.current)
        self.note.setText("Bài viết trên máy dùng chung theo dự án. Giá tùy chỉnh, duyệt bài và lịch trên web được tách theo website." if p["mode"]=="woo" else
                          "Kênh WordPress hỗ trợ kiểm tra kết nối. Đăng sản phẩm và hẹn giờ trong ứng dụng cần WooCommerce.")
