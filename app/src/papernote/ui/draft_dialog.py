from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout)

from ..services.note_document import SECTIONS, draft_sections, metadata, sections


class DraftDialog(QDialog):
    """Keep edits in memory until a specific set of empty sections is accepted."""

    def __init__(self, original: str, generated: str, pdf, parent):
        super().__init__(parent)
        self.setWindowTitle("审核精读草稿")
        self.resize(800, 540)
        self.pdf = pdf
        self.content = draft_sections(generated)
        self.active = None
        existing = sections(original)
        locked = metadata(original).get("status") == "reviewed"
        layout = QVBoxLayout(self)
        heading = QLabel("这篇笔记已完成，仅供对照查看。" if locked else
                         "勾选要采纳的空白栏目，可先编辑草稿。已有文字会保留。")
        layout.addWidget(heading)
        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMaximumWidth(244)
        self.editor = QPlainTextEdit()
        body.addWidget(self.list)
        body.addWidget(self.editor, 1)
        layout.addLayout(body, 1)
        for name in SECTIONS:
            filled = bool(existing.get(name))
            item = QListWidgetItem(name + (" · 已有内容" if filled else ""))
            item.setData(Qt.ItemDataRole.UserRole, name)
            if self.content.get(name) and not filled and not locked:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                if not self.content.get(name):
                    item.setText(name + " · 无草稿")
            self.list.addItem(item)
        self.sources = QHBoxLayout()
        layout.addLayout(self.sources)
        self.evidence = QPlainTextEdit()
        self.evidence.setReadOnly(True)
        self.evidence.setPlaceholderText("按草稿页码核对原文。没有页码时，请回到 PDF 核对。")
        self.evidence.setMaximumHeight(125)
        layout.addWidget(self.evidence)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText("采纳所选栏目")
        self.apply.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.list.currentItemChanged.connect(self._display)
        self.list.itemChanged.connect(self._changed)
        self.list.setCurrentRow(0)

    def _changed(self):
        self.apply.setEnabled(any(self.list.item(i).checkState() == Qt.CheckState.Checked
                                  for i in range(self.list.count())))

    def _display(self, item, previous):
        if item is None:
            return
        if self.active is not None:
            self.content[self.active] = self.editor.toPlainText()
        self.active = item.data(Qt.ItemDataRole.UserRole)
        text = self.content.get(self.active, "")
        self.editor.setPlainText(text)
        self.editor.setReadOnly(not bool(item.flags() & Qt.ItemFlag.ItemIsUserCheckable))
        self.evidence.clear()
        while self.sources.count():
            control = self.sources.takeAt(0).widget()
            if control:
                control.deleteLater()
        pages = re.findall(r"(?:第\s*|[Pp](?:age)?\.?\s*)(\d+)(?:\s*页)?", text)
        for page in list(dict.fromkeys(int(n) for n in pages if len(n) < 6 and 0 < int(n) <= self.pdf.page_count))[:6]:
            button = QPushButton(f"第 {page} 页")
            button.clicked.connect(lambda _, p=page: self._source(p))
            self.sources.addWidget(button)
        self.sources.addStretch()

    def _source(self, number):
        self.pdf.page_number.setValue(number)
        self.evidence.setPlainText(self.pdf._text_page.get_text_range().strip() or "这页没有可提取的文字。")

    def selection(self):
        self.content[self.active] = self.editor.toPlainText()
        return {name: self.content.get(name, "") for i, name in enumerate(SECTIONS)
                if self.list.item(i).checkState() == Qt.CheckState.Checked}
