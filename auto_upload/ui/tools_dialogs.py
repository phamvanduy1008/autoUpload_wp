"""Review a batch of changes before saving it."""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QTableWidget, QTableWidgetItem,
                               QAbstractItemView, QHeaderView, QDialogButtonBox)


def confirm_rows(parent, title, headings, rows, action):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(850, 500)
    layout = QVBoxLayout(dialog)
    table = QTableWidget(len(rows), len(headings))
    table.setHorizontalHeaderLabels(headings)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            table.setItem(i, j, QTableWidgetItem(str(value)))
    layout.addWidget(table)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(action)
    buttons.button(QDialogButtonBox.Cancel).setText("Quay lại")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return dialog.exec() == QDialog.Accepted
