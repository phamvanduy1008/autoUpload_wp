"""Explicit scope and budget for a sequential Gemini batch."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QDialog,QHBoxLayout,QLabel,QPushButton,
                               QSpinBox,QVBoxLayout,QComboBox)


class WritingDialog(QDialog):
    def __init__(self,parent,scope,rows):
        super().__init__(parent)
        self.setWindowTitle("Viết tự động")
        self.setMinimumWidth(520)
        self.rows=rows
        layout=QVBoxLayout(self)
        layout.setContentsMargins(22,20,22,20)
        layout.setSpacing(12)
        def label(text,role=""):
            widget=QLabel(text)
            widget.setTextFormat(Qt.PlainText)
            widget.setWordWrap(True)
            widget.setObjectName(role)
            layout.addWidget(widget)
            return widget
        label(scope,"sectionTitle")
        label("Viết theo thứ tự nhóm. Tự kiểm tra nguồn, bổ sung độ dài và SEO trước khi lưu. Sửa câu chữ sau lượt viết. Tối đa 120 giây xử lý mỗi bài. Không phụ thuộc ô tìm kiếm hoặc dấu tích.")
        from auto_upload.job_queue import outside_range
        self.groups={id(r):("length" if outside_range(r) else "failed" if r["error"] else "missing") for r in rows}
        errors=list(self.groups.values()).count("failed")
        lengths=list(self.groups.values()).count("length")
        missing=len(rows)-errors-lengths
        self.length=QCheckBox(f"Biên tập bài ngoài 1.000–1.200 từ ({lengths})")
        self.missing=QCheckBox(f"Chưa có nội dung ({missing})")
        self.failed=QCheckBox(f"Thử lại bài lỗi ({errors})")
        for box,count in [(self.missing,missing),(self.failed,errors),(self.length,lengths)]:
            box.setChecked(bool(count))
            box.setEnabled(bool(count))
            layout.addWidget(box)
        count_row=QHBoxLayout()
        layout.addLayout(count_row)
        count_row.addWidget(QLabel("Số bài"))
        self.limit=QSpinBox()
        self.limit.setRange(1,len(rows))
        self.limit.setValue(min(5,len(rows)))
        count_row.addWidget(self.limit)
        for n in (5,10,25,None):
            b=QPushButton(str(n or "Tất cả"))
            b.clicked.connect(lambda checked=False,num=n:self.limit.setValue(num or len(rows)))
            count_row.addWidget(b)
        label(f"Model chính · {parent.model.currentText()}")
        opts=QHBoxLayout()
        layout.addLayout(opts)
        opts.addWidget(QLabel("Lượt sửa câu chữ sau khi lưu"))
        self.repairs=QComboBox()
        self.repairs.addItems(["0","1","2"])
        self.repairs.setCurrentIndex(2)
        opts.addWidget(self.repairs)
        self.backup=QCheckBox("Dùng model dự phòng khi lỗi tạm thời")
        self.backup.setChecked(bool(parent.fallbacks.text().strip()))
        self.backup.setEnabled(self.backup.isChecked())
        layout.addWidget(self.backup)
        self.estimate=label("","summary")
        self.stats=[r for r in parent.items if r["valid"] and r["usage"].get("total")]
        footer=QHBoxLayout()
        layout.addLayout(footer)
        footer.addStretch()
        cancel=QPushButton("Hủy")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.submit=QPushButton()
        self.submit.setObjectName("primary")
        self.submit.clicked.connect(self.accept)
        footer.addWidget(self.submit)
        for sig in (self.missing.toggled,self.length.toggled,self.failed.toggled,self.limit.valueChanged,
                    self.repairs.currentIndexChanged,self.backup.toggled):
            sig.connect(self.refresh)
        self.refresh()

    def refresh(self,*args):
        candidates=[r for r in self.rows if getattr(self,self.groups[id(r)]).isChecked()]
        self.limit.setMaximum(max(1,len(candidates)))
        self.chosen=[dict(r,repairs=self.repairs.currentIndex(),use_fallback=self.backup.isChecked())
                     for r in candidates[:self.limit.value()]]
        n=len(self.chosen)
        self.submit.setText(f"Bắt đầu viết ({n})")
        self.submit.setEnabled(bool(n))
        if not n:
            self.estimate.setText("Chọn ít nhất một nhóm bài.")
            return
        text="STT "+", ".join(str(r["stt"] or r["sku"]) for r in self.chosen[:8])
        if n>8:text+=f" và {n-8} bài khác"
        if self.stats:
            tokens=n*sum(r["usage"]["total"] for r in self.stats)/len(self.stats)
            samples=[r["seconds"] for r in self.stats if r["seconds"]>0]
            text+=f"\nƯớc tính theo {len(self.stats)} bài đã lưu · {tokens:,.0f} token"
            if samples:text+=f" · {n*sum(samples)/len(samples)/60:.1f} phút gọi API, chưa tính thời gian chờ"
        self.estimate.setText(text)
