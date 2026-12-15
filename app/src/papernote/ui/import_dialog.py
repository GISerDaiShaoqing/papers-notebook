from __future__ import annotations

from pathlib import Path
import re

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from ..services.library import identify_pdf, suggest_category
from ..services.metadata_service import PaperMetadata, fetch_crossref, normalize_doi
from .lookup import Lookup


class ImportDialog(QDialog):
    def __init__(self, categories, parent):
        super().__init__(parent)
        self.setWindowTitle("添加论文")
        self.setMinimumWidth(530)
        self.categories = categories
        self.pdf = None
        self.source = None
        self.suggested = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        intro = QLabel("导入本地 PDF、通过 DOI 获取信息，或直接填写标题和分类。")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.file = QLineEdit()
        self.file.setReadOnly(True)
        self.file.setPlaceholderText("可选 · 只在本机保存关联")
        file_row = QHBoxLayout()
        file_row.addWidget(self.file)
        choose = QPushButton("选择 PDF")
        choose.setAutoDefault(False)
        choose.clicked.connect(self._choose)
        file_row.addWidget(choose)
        form.addRow("本地原文", file_row)
        doi_row = QHBoxLayout()
        self.doi = QLineEdit()
        self.doi.setPlaceholderText("10.… 或 https://doi.org/…")
        self.doi.textChanged.connect(self._reset_metadata)
        doi_row.addWidget(self.doi)
        self.fetch = QPushButton("获取信息")
        self.fetch.clicked.connect(self._fetch)
        self.fetch.setAutoDefault(False)
        doi_row.addWidget(self.fetch)
        form.addRow("DOI", doi_row)
        self.title = QLineEdit()
        self.title.textChanged.connect(self._suggest)
        form.addRow("论文标题", self.title)
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(categories)
        self.category.setCurrentIndex(-1)
        self.category.lineEdit().setPlaceholderText("选择或输入分类")
        self.category.setMinimumContentsLength(22)
        self.category.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        form.addRow("研究分类", self.category)
        self.authors = QLineEdit()
        self.authors.setPlaceholderText("多位作者用分号分隔")
        self.year = QLineEdit()
        self.venue = QLineEdit()
        form.addRow("作者", self.authors)
        form.addRow("发表年份", self.year)
        form.addRow("期刊 / 会议", self.venue)
        layout.addLayout(form)
        self.hint = QLabel("选取 PDF 后将自动用识别的 DOI 查询 Crossref。请核对匹配结果后创建。")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("创建笔记")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.doi.returnPressed.connect(self._fetch)
        for button in buttons.buttons():
            button.setAutoDefault(False)
            button.setDefault(False)
        layout.addWidget(buttons)

    def _suggest(self, title):
        if self.category.currentText() in ("", self.suggested):
            self.suggested = suggest_category(title, self.categories)
            self.category.setCurrentText(self.suggested)

    def _reset_metadata(self):
        if self.source:
            for field in (self.authors, self.venue, self.year):
                field.clear()
            self.source = None

    def _choose(self):
        filename, _ = QFileDialog.getOpenFileName(self, "导入 PDF", str(Path.home()), "PDF (*.pdf)")
        if not filename:
            return
        path = Path(filename)
        try:
            title, doi = identify_pdf(path)
        except Exception as exc:
            QMessageBox.warning(self, "无法识别论文", str(exc))
            return
        self.pdf = path
        self.file.setText(path.name)
        self.file.setToolTip(filename)
        self.doi.setText(doi)
        self.title.setText(title)
        if doi:
            self._fetch()
        else:
            self.hint.setText("首页没有识别到 DOI，请核对文件标题或手动输入 DOI。")

    def _fetch(self):
        doi = normalize_doi(self.doi.text())
        if not doi:
            self.hint.setText("请先输入 DOI。")
            return
        self.hint.setText("正在从 Crossref 获取文献信息…")
        self.previous_title = self.title.text()
        self.fetch.setEnabled(False)
        self.worker = Lookup(fetch_crossref, doi)
        self.worker.result.connect(self._received)
        self.worker.error.connect(self._failed)
        self.worker.start()

    def _received(self, paper):
        if self.sender() is not self.worker:
            return
        self.fetch.setEnabled(True)
        if normalize_doi(self.doi.text()) != paper.doi:
            self.hint.setText("DOI 已更改，请重新获取。")
            return
        self.source = paper
        if paper.title and self.title.text() == self.previous_title:
            self.title.setText(paper.title)
        for field, value in ((self.authors, "; ".join(paper.authors)),
                             (self.venue, paper.venue), (self.year, str(paper.year or ""))):
            if not field.isModified() or not field.text().strip():
                field.setText(value)
        self.hint.setText("已匹配 Crossref 记录，请核对标题和分类。可编辑后创建。")

    def _failed(self, message):
        if self.sender() is self.worker:
            self.fetch.setEnabled(True)
            self.hint.setText(f"可手动填写。{message[:160]}")

    def accept(self):
        if not self.fetch.isEnabled():
            self.hint.setText("正在获取信息，请稍候。")
            return
        doi = normalize_doi(self.doi.text())
        title = self.title.text().strip()
        year = self.year.text().strip()
        if not title or not self.category.currentText().strip():
            self.hint.setText("请填写标题和研究分类。")
            return
        if doi and not re.fullmatch(r"10\.\d{4,9}/[^\s<>]+", doi):
            self.hint.setText("请检查 DOI 格式，也可留空。")
            return
        if year and not re.fullmatch(r"[0-9]{4}", year):
            self.hint.setText("年份应为四位数字。")
            return
        authors = tuple(a.strip() for a in re.split("[;；]", self.authors.text()) if a.strip())
        self.paper = PaperMetadata(doi, title, authors, int(year) if year else None, self.venue.text().strip(),
                                   self.source.url if self.source else "", self.source.abstract if self.source else "")
        super().accept()
