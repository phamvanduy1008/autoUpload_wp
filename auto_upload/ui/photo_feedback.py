"""Review one image again without changing saved research until confirmed."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QPlainTextEdit,QCheckBox
from auto_upload.ui.import_pane import ResearchJob,action,label
from auto_upload.content.gemini_content import check_public


def summary(data):
    lines=[data.get("name") or "Chưa xác định tên"]
    for key in ("brand","variant","code"):
        if data.get(key):lines.append(data[key])
    for key in ("facts","visual"):
        lines.extend(data.get(key,[]))
    if data.get("uncertainty"):lines.append("Cần kiểm tra · "+data["uncertainty"])
    return "\n".join(dict.fromkeys(lines))


class PhotoFeedback(QDialog):
    def __init__(self,board,photo,number):
        super().__init__(board)
        self.board,self.photo,self.number=board,photo,number
        self.job=self.report=None
        self.setWindowTitle(f"Góp ý cho Gemini · Ảnh {number}")
        self.resize(820,min(650,self.screen().availableGeometry().height()-80))
        layout=QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(label(f"Ảnh {number}   ·   Viết lại thông tin sản phẩm","sectionTitle"))
        top=QHBoxLayout()
        layout.addLayout(top)
        thumb=label("")
        image=QPixmap()
        image.loadFromData(photo.photos[0])
        thumb.setPixmap(image.scaled(145,130,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        thumb.setAlignment(Qt.AlignCenter)
        top.addWidget(thumb)
        entry=QVBoxLayout()
        top.addLayout(entry,1)
        entry.addWidget(label("Gemini cần sửa điều gì?","fieldLabel"))
        self.note=QPlainTextEdit()
        self.note.setMaximumHeight(108)
        self.note.setPlaceholderText("Ví dụ: Đây là hộp đựng thực phẩm, không phải nồi. Kiểm tra lại nắp và hai quai. Chỉ ghi dung tích nếu đọc được trên nhãn.")
        entry.addWidget(self.note)
        self.search=QCheckBox("Tra cứu thêm trên Google theo kết quả mới")
        layout.addWidget(self.search)
        layout.addWidget(label("Gemini nhận ảnh, kết quả nhận diện và góp ý. Không nhập giá nội bộ hoặc thông tin riêng tư."))
        current=dict(photo.report.get("label") or {})
        current["name"]=photo.name.text().strip()
        self.previous=current
        old=summary(current)
        notes=photo.notes.toPlainText().strip()
        if notes and notes not in old:old+="\n\nThông tin đã lưu\n"+notes
        panels=QHBoxLayout()
        layout.addLayout(panels,1)
        for title in ("Đang dùng","Gemini đề xuất"):
            column=QVBoxLayout()
            panels.addLayout(column,1)
            column.addWidget(label(title,"fieldLabel"))
            box=QPlainTextEdit()
            box.setReadOnly(True)
            column.addWidget(box)
            if title=="Đang dùng":box.setPlainText(old)
            else:self.result=box
        self.result.setPlaceholderText("Kết quả mới sẽ hiện ở đây để bạn so sánh.")
        self.keep_notes=QCheckBox("Giữ nguyên mô tả đã lưu, chỉ sửa tên và kết quả nhận diện")
        self.keep_notes.setVisible(bool(photo.record and notes))
        self.keep_notes.setChecked(bool(photo.record and notes))
        layout.addWidget(self.keep_notes)
        self.status=label("Chưa lưu thay đổi. SKU và giá đã lưu sẽ được giữ nguyên.")
        layout.addWidget(self.status)
        buttons=QHBoxLayout()
        layout.addLayout(buttons)
        self.cancel=action("Giữ bản cũ",self.reject)
        self.send=action("Viết lại theo góp ý",self.start,"primary")
        self.use=action("Kiểm tra bản mới",self.accept,"primary")
        buttons.addWidget(self.cancel)
        buttons.addStretch()
        buttons.addWidget(self.send)
        buttons.addWidget(self.use)
        self.note.textChanged.connect(self.invalidate)
        self.search.toggled.connect(self.invalidate)
        self.invalidate()

    def invalidate(self):
        self.report=None
        self.use.setEnabled(False)
        self.result.clear()
        n=len(self.note.toPlainText().strip())
        self.send.setEnabled(not self.job and 0<n<=1500)
        self.status.setText("Góp ý tối đa 1.500 ký tự." if n>1500 else
                            "Chưa lưu thay đổi. SKU và giá đã lưu sẽ được giữ nguyên.")

    def reject(self):
        if not self.job:super().reject()

    def start(self):
        if self.job or not self.send.isEnabled():return
        feedback=self.note.toPlainText().strip()
        try:check_public(feedback)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.invalidate()
        self.note.setReadOnly(True)
        self.search.setEnabled(False)
        self.send.setEnabled(False)
        self.cancel.setEnabled(False)
        revision=dict(previous=self.previous,feedback=feedback,search=self.search.isChecked())
        self.job=ResearchJob(self.photo.photos,"",*self.photo.config(),revision=revision)
        self.job.progress.connect(self.status.setText)
        self.job.finished.connect(self.finished_job)
        self.status.setText("Đang đọc lại ảnh gốc…")
        self.job.start()

    def finished_job(self):
        job,self.job=self.job,None
        job.deleteLater()
        self.cancel.setEnabled(True)
        self.note.setReadOnly(False)
        self.search.setEnabled(True)
        self.send.setEnabled(True)
        report=job.report
        if not report or not report["label"]["name"].strip():
            message=job.error or "Chưa nhận diện được tên. Hãy bổ sung gợi ý."
            self.status.setText(message)
        else:
            self.report=report
            self.result.setPlainText(summary(report["label"]))
            self.use.setEnabled(True)
            message=f'{report["model"]} · {report["tokens"]} token · {len(report["sources"])} trích dẫn'
            self.status.setText(message+"  "+report["warning"]+"\nBạn có thể chỉnh sửa trước khi xác nhận lưu.")
        self.board.message(f"Ảnh {self.number} · Góp ý Gemini · {message}")
