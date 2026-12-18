"""Confirm unknown layouts before extraction. No network calls here."""
from PySide6.QtCore import QThread,Qt
from PySide6.QtWidgets import (QPlainTextEdit,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QTableWidget,
    QTableWidgetItem,QHeaderView,QComboBox,QPushButton,QAbstractItemView,QMessageBox)
from auto_upload.pdf.layouts import ROLES,private,mapping_path,validate_roles
from auto_upload.pdf.product_json import write_record


class ColumnDialog(QDialog):
    def __init__(self,header,example,parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ghép cột PDF")
        self.resize(880,540)
        self.labels=header["labels"]
        self.path=mapping_path(self.labels)
        layout=QVBoxLayout(self)
        title=QLabel("Ghép cột · "+("Mẫu đã lưu" if self.path.exists() else "Mẫu mới"))
        title.setObjectName("heading")
        layout.addWidget(title)
        note=QLabel("Chọn cột mã và tên sản phẩm. Với thông số riêng, chọn “Thông tin công khai cho Gemini”. "
                    "Cột chưa rõ chỉ lưu trên máy. Khi viết bài lần đầu, Gemini tạo một prompt dùng chung cho mẫu này.")
        note.setWordWrap(True)
        layout.addWidget(note)
        table=QTableWidget(len(self.labels),3)
        table.setHorizontalHeaderLabels(["Cột trong PDF","Ví dụ dòng đầu","Dùng làm"])
        table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        table.setColumnWidth(0,190)
        table.setColumnWidth(2,275)
        table.verticalHeader().setDefaultSectionSize(44)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        layout.addWidget(table)
        self.boxes=[]
        for i,(label,role) in enumerate(zip(self.labels,header["roles"])):
            for col,text in enumerate((label or f"Cột {i+1}",example[i] if i<len(example) else "")):
                item=QTableWidgetItem(text)
                item.setToolTip(text)
                table.setItem(i,col,item)
            box=QComboBox()
            for key,name in ROLES.items():box.addItem(name,key)
            box.setCurrentIndex(box.findData(role))
            box.setEnabled(not private(label))
            self.boxes.append(box)
            table.setCellWidget(i,2,box)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        bar.addStretch()
        back=QPushButton("Quay lại")
        back.clicked.connect(self.reject)
        bar.addWidget(back)
        go=QPushButton("Lưu mẫu và cắt")
        go.setObjectName("primary")
        go.clicked.connect(self.confirm)
        bar.addWidget(go)

    def confirm(self):
        roles=[box.currentData() for box in self.boxes]
        try:
            validate_roles(self.labels,roles)
            write_record(self.path,dict(labels=self.labels,roles=roles))
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Kiểm tra cột",str(exc))
            return
        self.accept()

class PromptWorker(QThread):
    error=""

    def run(self):
        from auto_upload.catalogue_jobs import secret,friendly
        from auto_upload.content.batch_rate import BatchRate
        from auto_upload.content.template_prompt import ensure
        from google import genai
        from google.genai import types
        self.error=""
        rate=BatchRate()
        client=None
        try:
            opts=types.HttpOptions(timeout=45000,retry_options=types.HttpRetryOptions(attempts=1))
            client=genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=opts)
            ensure(self.product,client,rate,self.model,self.fallback)
        except Exception as exc:
            self.error=friendly(exc)
        finally:
            rate.close(client)
            if client:client.close()


class PromptDialog(QDialog):
    def __init__(self,product,model,fallback,parent=None):
        super().__init__(parent)
        from auto_upload.content.template_prompt import load,fields
        self.product=product
        self.setWindowTitle("Prompt dùng chung theo mẫu PDF")
        self.resize(700,430)
        layout=QVBoxLayout(self)
        title=QLabel("Prompt mẫu")
        title.setObjectName("heading")
        layout.addWidget(title)
        labels=QLabel("Trường dùng viết bài  ·  "+"  ·  ".join(c["label"] for c in fields(product)))
        labels.setTextFormat(Qt.PlainText)
        labels.setWordWrap(True)
        layout.addWidget(labels)
        self.editor=QPlainTextEdit()
        self.editor.setPlaceholderText("Gemini tự tạo khi viết dòng đầu tiên. Bạn cũng có thể tạo ngay hoặc tự nhập hướng dẫn.")
        layout.addWidget(self.editor)
        self.info=QLabel("Áp dụng cho các lần viết sau của cùng mẫu. Bài đã lưu được giữ nguyên.")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.worker=PromptWorker(self)
        self.worker.product,self.worker.model,self.worker.fallback=product,model,fallback
        self.worker.finished.connect(self.finished_prompt)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        self.create=QPushButton("Tạo bằng Gemini")
        self.create.clicked.connect(self.start_prompt)
        bar.addWidget(self.create)
        bar.addStretch()
        self.save=QPushButton("Lưu prompt")
        self.save.setObjectName("primary")
        self.save.clicked.connect(self.save_prompt)
        bar.addWidget(self.save)
        data=load(product)
        if data:
            self.editor.setPlainText(data["prompt"])
            self.create.hide()

    def start_prompt(self):
        self.create.setEnabled(False)
        self.save.setEnabled(False)
        self.editor.setReadOnly(True)
        self.info.setText("Đang tạo prompt từ tên các trường công khai…")
        self.worker.start()

    def finished_prompt(self):
        from auto_upload.content.template_prompt import load
        self.save.setEnabled(True)
        self.editor.setReadOnly(False)
        self.create.setEnabled(True)
        if self.worker.error:
            self.info.setText(self.worker.error)
            return
        self.editor.setPlainText(load(self.product)["prompt"])
        self.info.setText("Đã lưu prompt. Bạn có thể sửa trước khi viết bài.")
        self.create.hide()

    def reject(self):
        if not self.worker.isRunning():super().reject()

    def save_prompt(self):
        from auto_upload.content.template_prompt import save_template
        try:
            save_template(self.product,self.editor.toPlainText(),"manual")
        except (ValueError,OSError):
            self.info.setText("Không lưu được. Dùng 25–1600 ký tự, không chèn giá, liên kết hoặc HTML.")
            return
        self.accept()
