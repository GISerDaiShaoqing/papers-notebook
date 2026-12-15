from __future__ import annotations

import os
import base64
import sys
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QFontDatabase, QIcon, QKeySequence, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QTabWidget,
    QSizePolicy,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .ai_assistant import AIAssistantDrawer, AISettingsDialog, AIWorker, load_preferences
from .about_dialog import AboutDialog
from .pdf_reader import PDFReader
from .draft_dialog import DraftDialog
from .import_dialog import ImportDialog
from .reading_state import ReadingState
from .. import APP_DISPLAY_NAME, APP_NAME, APP_TAGLINE, __version__
from ..config import ProjectPaths
from ..resources import bundled_asset
from ..services.index_service import IndividualNote, load_categories, scan_individual_notes
from ..services.markdown_service import read_text, render_html, write_text
from ..services.library import create_note, existing_paper, refresh_index, save_figure
from ..services.note_document import (SECTIONS, STATUS, draft_sections, insert_section, merge_draft,
                                      metadata, publisher_url, sections, with_status)
from .theme import apply_theme


class MainWindow(QMainWindow):
    """Modern, cross-platform Markdown editor for the paper notebook."""

    def __init__(self, paths: ProjectPaths) -> None:
        super().__init__()
        self.paths = paths
        self.current_file: Path | None = None
        self.current_pdf: PDFReader | None = None
        self.reading = False
        self.state = ReadingState()
        self.draft_text = ""
        self.recovery_timer = QTimer(self)
        self.recovery_timer.setSingleShot(True)
        self.recovery_timer.setInterval(1400)
        self.recovery_timer.timeout.connect(self._backup)
        self.last_pdf_selection = ""
        self.ai_worker: AIWorker | None = None
        self.ai_history: list[dict[str, str]] = []
        self._drawer_open = False
        self.saved_text = ""
        self.notes: list[IndividualNote] = []

        self.setWindowTitle(f"{APP_DISPLAY_NAME}[*]")
        self.setWindowModified(False)
        self._set_initial_size()
        self._set_icon()
        self._build_menus()
        self._build_ui()
        self._build_ai_drawer()
        self.refresh_notes()

    def _set_initial_size(self) -> None:
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        if available:
            width = min(1360, max(900, int(available.width() * 0.90)))
            height = min(840, max(600, int(available.height() * 0.88)))
            self.resize(width, height)
            self.move(available.center() - self.rect().center())
        else:
            self.resize(1200, 760)
        self.setMinimumSize(820, 580)

    def _set_icon(self) -> None:
        icon_path = self.paths.assets / "papernote.png"
        if not icon_path.is_file():
            icon_path = bundled_asset("papernote.png")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        self.new_action = QAction("添加论文…", self)
        self.new_action.setShortcut(QKeySequence.StandardKey.New)
        self.new_action.triggered.connect(lambda: self.new_note())
        file_menu.addAction(self.new_action)

        self.open_action = QAction("打开 Markdown…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(lambda: self.open_file())
        file_menu.addAction(self.open_action)
        file_menu.addAction("选择或更换 PDF…", self.replace_pdf)
        file_menu.addAction("解除 PDF 关联", self._forget_pdf)

        self.save_action = QAction("保存", self)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(lambda: self.save_file())
        file_menu.addAction(self.save_action)

        self.save_as_action = QAction("另存为…", self)
        self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.save_as_action.triggered.connect(lambda: self.save_as())
        file_menu.addAction(self.save_as_action)

        file_menu.addSeparator()
        exit_action = QAction("退出", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = self.menuBar().addMenu("编辑")
        self.undo_action = QAction("撤销", self)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(lambda: self.editor.undo())
        edit_menu.addAction(self.undo_action)
        self.redo_action = QAction("重做", self)
        self.redo_action.setShortcut(QKeySequence.StandardKey.Redo)
        self.redo_action.triggered.connect(lambda: self.editor.redo())
        edit_menu.addAction(self.redo_action)

        help_menu = self.menuBar().addMenu("帮助")
        about_action = QAction(f"关于 {APP_NAME}", self)
        about_action.triggered.connect(lambda: AboutDialog(self).exec())
        help_menu.addAction(about_action)

    def _build_ui(self) -> None:
        central = QWidget(self)
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("topHeader")
        header.setFixedHeight(72)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(22, 10, 22, 10)
        header_layout.setSpacing(12)

        brand = QVBoxLayout()
        brand.setSpacing(1)
        brand_title = QLabel(APP_NAME)
        brand_title.setObjectName("brandMark")
        brand_subtitle = QLabel(APP_TAGLINE)
        brand_subtitle.setObjectName("brandSubtitle")
        brand.addWidget(brand_title)
        brand.addWidget(brand_subtitle)
        header_layout.addLayout(brand)
        header_layout.addStretch(1)

        self.new_button = QPushButton("＋  添加论文")
        self.new_button.setObjectName("primaryButton")
        self.new_button.clicked.connect(lambda: self.new_note())
        header_layout.addWidget(self.new_button)

        self.publisher_button = QPushButton("出版社原文")
        self.publisher_button.setEnabled(False)
        self.publisher_button.clicked.connect(self.open_publisher)
        header_layout.addWidget(self.publisher_button)

        self.pdf_button = QPushButton("PDF 精读")
        self.pdf_button.clicked.connect(self._mode_clicked)
        header_layout.addWidget(self.pdf_button)

        self.ai_button = QPushButton("AI 助手")
        self.ai_button.clicked.connect(self.toggle_ai_drawer)
        header_layout.addWidget(self.ai_button)

        self.save_button = QPushButton("保存")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(lambda: self.save_file())
        header_layout.addWidget(self.save_button)

        central_layout.addWidget(header)

        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter = main_splitter
        main_splitter.setChildrenCollapsible(False)
        main_splitter.setHandleWidth(6)

        sidebar = QWidget()
        self.sidebar = sidebar
        sidebar.setObjectName("sidebarPanel")
        sidebar.setMinimumWidth(205)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(17, 20, 13, 16)
        side_layout.setSpacing(10)

        eyebrow = QLabel("LIBRARY")
        eyebrow.setObjectName("sectionEyebrow")
        title_row = QHBoxLayout()
        title = QLabel("我的笔记")
        title.setObjectName("sidebarTitle")
        self.note_count = QLabel("0 篇")
        self.note_count.setObjectName("noteCount")
        title_row.addWidget(title)
        title_row.addStretch(1)
        title_row.addWidget(self.note_count)

        self.search_box = QLineEdit()
        self.search_box.setObjectName("searchBox")
        self.search_box.setPlaceholderText("搜索标题、作者、DOI 或正文…")
        self.search_box.textChanged.connect(self._filter_notes)
        self.filter_box = QComboBox()
        self.filter_box.addItem("全部阅读状态", "")
        for key, label in STATUS.items():
            self.filter_box.addItem(label, key)
        self.filter_box.currentIndexChanged.connect(self._filter_notes)

        self.note_tree = QTreeWidget()
        self.note_tree.setObjectName("noteTree")
        self.note_tree.setHeaderHidden(True)
        self.note_tree.setIndentation(15)
        self.note_tree.setAnimated(True)
        self.note_tree.itemClicked.connect(self._tree_selected)

        side_layout.addWidget(eyebrow)
        side_layout.addLayout(title_row)
        side_layout.addWidget(self.search_box)
        side_layout.addWidget(self.filter_box)
        side_layout.addWidget(self.note_tree, 1)
        main_splitter.addWidget(sidebar)

        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.workspace_splitter.setChildrenCollapsible(False)
        self.workspace_splitter.setHandleWidth(6)
        self.editor_panel = self._build_editor_panel()
        self.preview_panel = self._build_preview_panel()
        self.workspace_splitter.addWidget(self.editor_panel)
        self.workspace_splitter.addWidget(self.preview_panel)
        main_splitter.addWidget(self.workspace_splitter)
        self.pdf_panel = QFrame()
        self.pdf_panel.setObjectName("paneCard")
        QVBoxLayout(self.pdf_panel).setContentsMargins(0, 0, 0, 0)
        self.read_tabs = QTabWidget()
        main_splitter.addWidget(self.pdf_panel)
        main_splitter.addWidget(self.read_tabs)
        self.pdf_panel.hide()
        self.read_tabs.hide()
        main_splitter.setStretchFactor(0, 0)
        main_splitter.setStretchFactor(1, 1)
        main_splitter.setSizes([260, max(600, self.width() - 260), 0, 0])
        self.workspace_splitter.setStretchFactor(0, 1)
        self.workspace_splitter.setStretchFactor(1, 1)
        self.workspace_splitter.setSizes([540, 540])
        central_layout.addWidget(main_splitter, 1)

        self.setCentralWidget(central)
        self.statusBar().showMessage("准备就绪")

    def _build_ai_drawer(self) -> None:
        self.ai_drawer = AIAssistantDrawer(self)
        self.ai_drawer.configure.connect(self.configure_ai)
        self.ai_drawer.request.connect(self._start_ai_request)
        self.ai_drawer.stop_requested.connect(self._stop_ai)
        self.stop_ai_action = QAction("停止生成", self)
        self.stop_ai_action.setShortcut(QKeySequence("Esc"))
        self.stop_ai_action.setEnabled(False)
        self.stop_ai_action.triggered.connect(self._stop_ai)
        self.addAction(self.stop_ai_action)
        self.ai_drawer.translate_selection.connect(self.translate_selected_text)
        self.ai_drawer.read_paper.connect(self._read_current_pdf)
        self.ai_drawer.extra_action.connect(self._paper_action)
        self.ai_drawer.review.connect(self._review_draft)
        self.ai_drawer.clear_requested.connect(self._clear_ai_history)
        self.ai_drawer.close_requested.connect(self.close_ai_drawer)
        self.ai_drawer.hide()
        self.drawer_animation = QPropertyAnimation(self.ai_drawer, b"geometry", self)
        self.drawer_animation.setDuration(180)
        self.drawer_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.drawer_animation.finished.connect(self._drawer_animation_finished)

    def _drawer_rect(self) -> QRect:
        central = self.centralWidget()
        top_left = central.mapTo(self, central.rect().topLeft())
        top = top_left.y() + 72
        width = min(440, max(340, self.width() // 3))
        height = max(280, central.height() - 72)
        return QRect(self.width() - width - 8, top, width, height)

    def toggle_ai_drawer(self) -> None:
        if self.reading:
            self.read_tabs.setCurrentWidget(self.ai_drawer)
            return
        if self._drawer_open:
            self.close_ai_drawer()
            return
        self._drawer_open = True
        target = self._drawer_rect()
        start = QRect(target)
        start.moveLeft(self.width())
        self.ai_drawer.setGeometry(start)
        self.ai_drawer.show()
        self.ai_drawer.raise_()
        self.drawer_animation.stop()
        self.drawer_animation.setStartValue(start)
        self.drawer_animation.setEndValue(target)
        self.drawer_animation.start()

    def close_ai_drawer(self) -> None:
        if self.reading:
            self.read_tabs.setCurrentIndex(0)
            return
        if not self._drawer_open or not self.ai_drawer.isVisible():
            return
        self._drawer_open = False
        start = self.ai_drawer.geometry()
        end = QRect(start)
        end.moveLeft(self.width())
        self.drawer_animation.stop()
        self.drawer_animation.setStartValue(start)
        self.drawer_animation.setEndValue(end)
        self.drawer_animation.start()

    def _drawer_animation_finished(self) -> None:
        if not self._drawer_open:
            self.ai_drawer.hide()

    def configure_ai(self) -> None:
        dialog = AISettingsDialog(self)
        if dialog.exec() == AISettingsDialog.DialogCode.Accepted:
            self.statusBar().showMessage("AI 模型配置已保存")

    def _start_ai_request(self, prompt: str, context: str, mode: str) -> None:
        if self.ai_worker:
            return
        preferences = load_preferences()
        if not preferences.base_url or not preferences.model:
            self.configure_ai()
            preferences = load_preferences()
        if not preferences.base_url or not preferences.model:
            return
        local_endpoint = urlsplit(preferences.base_url).hostname in {"localhost", "127.0.0.1", "::1"}
        if not preferences.api_key and not local_endpoint:
            QMessageBox.information(self, "需要 API 密钥", "请先在 AI 助手设置中配置 API 密钥。")
            self.configure_ai()
            preferences = load_preferences()
            if not preferences.api_key and urlsplit(preferences.base_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
                return

        self.ai_drawer.add_message("user", prompt)
        self.ai_drawer.set_busy(True)
        self.stop_ai_action.setEnabled(True)
        self.ai_button.setText("AI 处理中")
        self.ai_button.setToolTip("打开助手查看进度，按 Esc 停止生成")
        self.statusBar().showMessage("AI 正在处理，按 Esc 停止生成")
        self.ai_drawer.set_progress("正在连接模型服务…")
        history = self.ai_history[-12:] if mode == "chat" else []
        worker = AIWorker(preferences, prompt, context, mode, history)
        worker.setParent(self)
        worker.completed.connect(self._ai_completed)
        worker.failed.connect(self._ai_failed)
        worker.progress.connect(self._show_progress)
        worker.finished.connect(self._ai_worker_finished)
        worker.finished.connect(worker.deleteLater)
        self.ai_worker = worker
        worker.start()

    def _stop_ai(self) -> None:
        worker = self.ai_worker
        if worker is None:
            return
        worker.cancel()
        if worker.mode == "chat" and not self.ai_drawer.prompt.toPlainText():
            self.ai_drawer.prompt.setPlainText(worker.prompt)
            self.ai_drawer.prompt.moveCursor(QTextCursor.MoveOperation.End)
        self.ai_drawer.set_progress("已停止生成")
        self.statusBar().showMessage("已停止生成，可重新发送")

    def _show_progress(self, text):
        if self.sender() is self.ai_worker:
            self.ai_drawer.set_progress(text)

    def _ai_completed(self, text: str) -> None:
        worker = self.ai_worker
        if not worker or self.sender() is not worker:
            return
        if worker.mode in ("paper", "fill"):
            self.draft_text = text
            self.ai_drawer.review_button.setVisible(bool(self.current_file))
            self.ai_history = [
                {"role": "user", "content": worker.prompt},
                {"role": "assistant", "content": text},
            ]
        elif worker and worker.mode == "chat":
            self.ai_history.extend(
                [
                    {"role": "user", "content": worker.prompt},
                    {"role": "assistant", "content": text},
                ]
            )
            self.ai_history = self.ai_history[-12:]
        self.ai_drawer.add_message("assistant", text)
        self.statusBar().showMessage("AI 回复完成")

    def _ai_failed(self, message: str) -> None:
        if self.sender() is not self.ai_worker:
            return
        self.ai_drawer.add_message("assistant", f"请求失败：{message}")
        self.statusBar().showMessage("AI 请求失败")

    def _ai_worker_finished(self) -> None:
        if self.sender() is not self.ai_worker:
            return
        self.ai_worker = None
        self.stop_ai_action.setEnabled(False)
        self.ai_button.setText("AI 助手")
        self.ai_button.setToolTip("")
        self.ai_drawer.set_busy(False)

    def _show_assistant(self):
        if self.reading:
            self.read_tabs.setCurrentWidget(self.ai_drawer)
        elif not self._drawer_open:
            self.toggle_ai_drawer()

    def _reset_conversation(self):
        if self.ai_worker:
            self.ai_worker.cancel()
            self.statusBar().clearMessage()
        self.ai_drawer.clear_chat()
        self.ai_drawer.prompt.clear()
        self._clear_ai_history()

    def _clear_ai_history(self) -> None:
        self.ai_history.clear()
        self.draft_text = ""
        self.ai_drawer.review_button.hide()

    def _request_translation(self, text: str) -> None:
        if not text.strip():
            QMessageBox.information(self, "没有选中文字", "请先在笔记或 PDF 中选择要翻译的内容。")
            return
        self._show_assistant()
        self._start_ai_request("请翻译选中文字。", text, "translate")

    def translate_selected_text(self) -> None:
        selected = self.editor.textCursor().selectedText().replace("\u2029", "\n")
        self._request_translation((self.last_pdf_selection if self.reading else selected) or selected or self.last_pdf_selection)

    def translate_text_with_ai(self, text: str) -> None:
        self.last_pdf_selection = text
        self._request_translation(text)

    def _read_current_pdf(self) -> None:
        self._paper_action("paper")

    def _paper_action(self, mode):
        if not self.current_pdf:
            if not self.open_pdf():
                return
        if self.ai_worker:
            self.statusBar().showMessage("已有请求正在处理，按 Esc 停止生成")
            return
        editor_text = self.editor.toPlainText()
        if mode == "fill":
            if not self.current_file or not metadata(editor_text).get("title"):
                QMessageBox.information(self, "补全笔记", "请先打开一篇论文笔记。")
                return
            values = sections(editor_text)
            missing = [key for key in SECTIONS if not values.get(key)]
            if not missing or metadata(editor_text).get("status") == "reviewed":
                QMessageBox.information(self, "补全笔记", "已完成或没有空白栏目，可以使用全文精读对照原文。")
                return
            prompt = "只起草以下空白栏目，其他栏目省略。" + "、".join(missing)
        elif mode == "paper":
            prompt = ("按精读模板分析论文，说明研究问题、数据和尺度、方法与假设、结果、"
                      "图表证据和局限。地理研究请关注研究区、时空分辨率、验证和不确定性。")
        elif mode == "method":
            prompt = "请根据下列材料用中文解析数据、研究尺度、模型与假设、计算步骤、验证及复现难点，标明页码。"
        elif mode == "ideas":
            prompt = "请根据下列材料用中文提炼研究空白、创新、支持证据及局限，区分原文与推断，标明页码。"
        else:
            prompt = (f"请解读 PDF 第 {self.current_pdf.page_number.value()} 页框选图表的轴、图例、"
                      "趋势及其可支持的结论。只描述可见信息，看不清的部分请注明。")
        try:
            if mode == "figure":
                context = base64.b64encode(self.current_pdf.page_view.capture_png()).decode("ascii")
            elif mode in ("method", "ideas") and self.last_pdf_selection:
                context = f"[PDF 第 {self.current_pdf.page_number.value()} 页]\n{self.last_pdf_selection}"
            else:
                context = self.current_pdf.document_text()
                if not context:
                    raise ValueError("此 PDF 未提取到正文。可框选图表，使用支持图片的模型解读。")
        except Exception as exc:
            QMessageBox.information(self, "读取 PDF", str(exc))
            return
        self._show_assistant()
        self._start_ai_request(prompt, context, mode)

    def _review_draft(self):
        if not self.current_pdf or not self.draft_text:
            return
        text = self.editor.toPlainText()
        if not self.current_file or not metadata(text).get("title"):
            QMessageBox.information(self, "审核精读草稿", "请在论文笔记中使用此功能。")
            return
        if not draft_sections(self.draft_text):
            QMessageBox.information(self, "未识别到栏目", "模型没有返回标准栏目，请在对话中手动核对。")
            return
        dialog = DraftDialog(text, self.draft_text, self.current_pdf, self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            updated = merge_draft(self.editor.toPlainText(), dialog.selection())
            self._apply_edit(updated)
            self.statusBar().showMessage("已将所选内容放入编辑器，请核对后保存")

    def open_publisher(self) -> None:
        url = publisher_url(self.editor.toPlainText())
        if url.lower().startswith(("https://", "http://")):
            QDesktopServices.openUrl(QUrl(url))
        else:
            QMessageBox.information(self, "没有原文链接", "这篇笔记没有填写 DOI 或出版商链接。")

    def _mode_clicked(self):
        if self.reading:
            self._reading_mode(False)
        else:
            self.open_pdf()

    def open_pdf(self) -> bool:
        if self.current_pdf:
            self._reading_mode(True)
            return True
        path = self.state.linked(self.current_file)
        if path and path.is_file():
            return self._attach_pdf(path)
        return self.replace_pdf()

    def replace_pdf(self) -> bool:
        start = self.current_file.parent if self.current_file else self.paths.repository
        filename, _ = QFileDialog.getOpenFileName(self, "选择本地 PDF", str(start), "PDF 文件 (*.pdf)")
        return bool(filename) and self._attach_pdf(Path(filename))

    def _attach_pdf(self, path: Path) -> bool:
        if self.current_pdf and self.current_pdf.pdf_path == path.resolve():
            self._reading_mode(True)
            return True
        try:
            reader = PDFReader(path, self, self.state.page(path), self.pdf_panel)
        except Exception as exc:
            QMessageBox.critical(self, "无法打开 PDF", str(exc))
            return False
        if self.current_pdf and not self.close_pdf():
            reader.close()
            reader.deleteLater()
            return False
        self._reset_conversation()
        self.current_pdf = reader
        self.pdf_panel.layout().addWidget(reader)
        if self.current_file:
            self.state.link(self.current_file, path)
        self._reading_mode(True)
        return True

    def remember_page(self, path: Path, number: int):
        self.state.remember(path, number)

    def close_pdf(self) -> bool:
        if not self.current_pdf:
            return True
        reader = self.current_pdf
        if not reader.close():
            return False
        self._reading_mode(False)
        self.current_pdf = None
        self.last_pdf_selection = ""
        self._reset_conversation()
        reader.deleteLater()
        return True

    def _forget_pdf(self):
        if self.current_file and self.close_pdf():
            self.state.forget(self.current_file)
            self.statusBar().showMessage("已解除这篇笔记的 PDF 关联")

    def _reading_mode(self, enabled):
        if self.reading == enabled:
            return
        self.reading = enabled
        self.drawer_animation.stop()
        self._drawer_open = False
        self.ai_drawer.hide()
        self.sidebar.setVisible(not enabled)
        self.workspace_splitter.setVisible(not enabled)
        self.pdf_panel.setVisible(enabled)
        self.read_tabs.setVisible(enabled)
        self.pdf_button.setText("返回编辑" if enabled else "PDF 精读")
        if enabled:
            self.read_tabs.addTab(self.editor_panel, "笔记")
            self.read_tabs.addTab(self.preview_panel, "预览")
            self.read_tabs.addTab(self.ai_drawer, "AI 助手")
            self.read_tabs.setCurrentIndex(0)
            self.editor_panel.show()
            self.main_splitter.setSizes([0, 0, self.width() // 2, self.width() // 2])
        else:
            self.read_tabs.clear()
            self.ai_drawer.setParent(self)
            self.ai_drawer.hide()
            self.workspace_splitter.addWidget(self.editor_panel)
            self.workspace_splitter.addWidget(self.preview_panel)
            self.editor_panel.show()
            self.preview_panel.show()
            self.workspace_splitter.setSizes([500, 500])
            self.main_splitter.setSizes([245, max(550, self.width() - 245), 0, 0])

    def _set_pdf_selection(self, text: str) -> None:
        self.last_pdf_selection = text

    def _focus_editor(self):
        if self.reading:
            self.read_tabs.setCurrentWidget(self.editor_panel)
        else:
            self.close_ai_drawer()
        self.editor.setFocus()

    def paste_pdf_text(self, text: str) -> None:
        self._focus_editor()
        cursor = self.editor.textCursor()
        cursor.clearSelection()
        cursor.insertText(text)
        self.editor.setTextCursor(cursor)
        self.statusBar().showMessage("已插入摘录与 PDF 页码")

    def insert_figure(self, data: bytes, page: int):
        if not self.current_file:
            QMessageBox.information(self, "插入图表", "请先创建或保存一篇笔记。")
            return
        caption, ok = QInputDialog.getText(self, "插入图表", "图号或说明", text="图表")
        if not ok:
            return
        location, ok = QInputDialog.getItem(self, "插入位置", "插入到", ["Graph/Table interested", "当前光标"], 0, False)
        if not ok:
            return
        try:
            fragment = save_figure(self.paths.picture_directory, self.current_file, page, caption.strip() or "图表", data)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "保存图片失败", str(exc))
            return
        if location == "当前光标":
            self.paste_pdf_text("\n\n" + fragment + "\n\n")
        else:
            updated = insert_section(self.editor.toPlainText(), location, fragment, append=True)
            self._apply_edit(updated)
            self.editor.moveCursor(QTextCursor.MoveOperation.Start)
            self.editor.find(fragment.splitlines()[0])
            self.editor.moveCursor(QTextCursor.MoveOperation.EndOfBlock)
        self.statusBar().showMessage("图表已插入，请保存笔记")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "ai_drawer") and self.ai_drawer.isVisible() and self._drawer_open:
            self.ai_drawer.setGeometry(self._drawer_rect())

    def _build_editor_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("paneCard")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(18, 14, 18, 12)
        toolbar.addWidget(self._pane_heading("MARKDOWN", "自由编辑笔记内容"))
        toolbar.addStretch(1)
        self.file_label = QLabel("未打开笔记")
        self.file_label.setObjectName("paneHint")
        self.file_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(self.file_label, 1)
        self.status_box = QComboBox()
        for key, label in STATUS.items():
            self.status_box.addItem(label, key)
        self.status_box.setCurrentIndex(-1)
        self.status_box.setEnabled(False)
        self.status_box.activated.connect(self._status_changed)
        toolbar.addWidget(self.status_box)
        layout.addLayout(toolbar)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("noteEditor")
        fixed_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed_font.setPointSize(11)
        self.editor.setFont(fixed_font)
        self.editor.setPlaceholderText("从左侧选择一篇笔记，或新建一篇开始记录。")
        self.editor.textChanged.connect(self._on_editor_changed)
        layout.addWidget(self.editor, 1)
        return panel

    def _build_preview_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("paneCard")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(18, 14, 18, 12)
        toolbar.addWidget(self._pane_heading("PREVIEW", "排版实时更新"))
        toolbar.addStretch(1)
        self.preview_hint = QLabel("长文阅读排版")
        self.preview_hint.setObjectName("paneHint")
        toolbar.addWidget(self.preview_hint)
        layout.addLayout(toolbar)

        self.preview = QTextBrowser()
        self.preview.setObjectName("notePreview")
        self.preview.setOpenExternalLinks(True)
        self.preview.setOpenLinks(True)
        layout.addWidget(self.preview, 1)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(220)
        self.preview_timer.timeout.connect(self._update_preview)
        return panel

    @staticmethod
    def _pane_heading(eyebrow_text: str, title_text: str) -> QWidget:
        heading = QWidget()
        layout = QVBoxLayout(heading)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        eyebrow = QLabel(eyebrow_text)
        eyebrow.setObjectName("sectionEyebrow")
        title = QLabel(title_text)
        title.setObjectName("paneTitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        return heading

    def refresh_notes(self) -> None:
        try:
            self.notes = scan_individual_notes(self.paths.repository / "notes")
        except (OSError, ValueError) as exc:
            self.statusBar().showMessage(str(exc))
            return
        self._filter_notes()

    def _filter_notes(self, _query=None) -> None:
        query = self.search_box.text().strip().casefold()
        state = self.filter_box.currentData()
        visible = [note for note in self.notes if (not state or state == note.status)
                   and (not query or query in note.text.casefold())]
        self.note_tree.clear()

        categories: dict[str, QTreeWidgetItem] = {}
        selected_item = None
        notes_root = self.paths.repository / "notes"
        category_names = set(load_categories(notes_root))
        category_names.update(note.category for note in self.notes if note.category)
        category_names.update(note.category or "未分类" for note in visible)
        for category in sorted(category_names, key=str.casefold):
            if (query or state) and not any((note.category or "未分类") == category for note in visible):
                continue
            category_item = QTreeWidgetItem([category])
            category_item.setFlags(category_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.note_tree.addTopLevelItem(category_item)
            category_item.setExpanded(True)
            categories[category] = category_item

        for note in visible:
            category = note.category or "未分类"
            item = QTreeWidgetItem([note.title])
            item.setToolTip(0, f"{note.title}\n{STATUS.get(note.status, note.status)} · {note.doi}")
            item.setData(0, Qt.ItemDataRole.UserRole, str(note.path))
            categories[category].addChild(item)
            if self.current_file and note.path.resolve() == self.current_file.resolve():
                selected_item = item

        if selected_item:
            self.note_tree.setCurrentItem(selected_item)
        self.note_count.setText(f"{len(visible)} / {len(self.notes)} 篇")
        self.statusBar().showMessage(f"共 {len(self.notes)} 篇笔记")

    def _tree_selected(self, item: QTreeWidgetItem, _column: int) -> None:
        path_value = item.data(0, Qt.ItemDataRole.UserRole)
        if path_value:
            if not self.open_note(Path(path_value)):
                self._filter_notes()

    def _apply_edit(self, updated):
        if updated == self.editor.toPlainText():
            return
        cursor = self.editor.textCursor()
        old_position = cursor.position()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(updated)
        cursor.endEditBlock()
        cursor.setPosition(min(old_position, self.editor.document().characterCount() - 1))
        self.editor.setTextCursor(cursor)
        self._focus_editor()

    def _status_changed(self, index):
        status = self.status_box.itemData(index)
        text = self.editor.toPlainText()
        if not status or metadata(text).get("status") == status:
            return
        if status == "reviewed" and QMessageBox.question(
                self, "确认完成精读", "确认这篇笔记已完成？保存并推送后，网站默认会收录这篇笔记。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            self._sync_status()
            return
        try:
            self._apply_edit(with_status(text, status))
        except ValueError as exc:
            QMessageBox.information(self, "无法设置状态", str(exc))
        self._sync_status()

    def _sync_status(self):
        info = metadata(self.editor.toPlainText())
        self.status_box.blockSignals(True)
        self.status_box.setCurrentIndex(self.status_box.findData(info.get("status", "")))
        self.status_box.setEnabled(bool(info.get("title")))
        self.status_box.blockSignals(False)

    def _backup(self):
        if self.current_file:
            try:
                if self.editor.toPlainText() != self.saved_text:
                    self.state.backup(self.current_file, self.editor.toPlainText())
                else:
                    self.state.discard(self.current_file)
            except OSError as exc:
                self.statusBar().showMessage(f"本地草稿保存失败 · {exc}")

    def _discard_backup(self, file):
        self.recovery_timer.stop()
        if file:
            try:
                self.state.discard(file)
            except OSError as exc:
                self.statusBar().showMessage(f"本地草稿清理失败 · {exc}")

    def _update_index(self):
        try:
            refresh_index(self.paths.repository / "notes")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "笔记已保存", f"更新索引失败。\n{exc}")

    def open_note(self, path: Path) -> bool:
        path = path.expanduser().resolve()
        if self.current_file == path:
            return True
        if not self._confirm_unsaved_changes():
            return False
        try:
            text = read_text(path)
            draft = self.state.draft(path)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "无法打开笔记", str(exc))
            return False
        if not self.close_pdf():
            return False
        self._reset_conversation()
        self.recovery_timer.stop()
        self.current_file = path
        self.publisher_button.setEnabled(True)
        self.saved_text = text
        opened = text
        if draft is not None and draft != text:
            choice = QMessageBox.question(self, "恢复本地草稿", "这篇笔记有未保存的本地草稿，是否恢复到编辑器？",
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if choice == QMessageBox.StandardButton.Yes:
                opened = draft
            else:
                self._discard_backup(path)
        self.editor.blockSignals(True)
        self.editor.setPlainText(opened)
        self.editor.blockSignals(False)
        self._set_modified(opened != text)
        self._update_preview()
        linked = self.state.linked(path)
        hint = " · PDF 精读可继续上次阅读" if linked and linked.is_file() else ""
        self.statusBar().showMessage(f"已打开 {self._display_path(path)}{hint}")
        return True

    def open_file(self) -> None:
        start = self.current_file.parent if self.current_file else self.paths.repository / "notes"
        filename, _ = QFileDialog.getOpenFileName(self, "打开 Markdown 笔记", str(start), "Markdown (*.md *.markdown)")
        if filename:
            self.open_note(Path(filename))

    def save_file(self) -> bool:
        if self.current_file is None:
            return self.save_as()
        path = self.current_file
        try:
            if not path.is_file() or read_text(path) != self.saved_text:
                if QMessageBox.question(self, "文件已在外部更改", "磁盘文件有变化。另存为新文件以保留两个版本？",
                                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel
                                        ) == QMessageBox.StandardButton.Yes:
                    return self.save_as(conflict=True)
                return False
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "无法读取原文件", str(exc))
            return False
        return self._write_note(path)

    def _write_note(self, path: Path) -> bool:
        text = self.editor.toPlainText()
        try:
            write_text(path, text)
        except OSError as exc:
            QMessageBox.critical(self, "无法保存笔记", str(exc))
            return False
        self._discard_backup(self.current_file)
        if path != self.current_file:
            if self.current_pdf:
                self.state.link(path, self.current_pdf.pdf_path)
            self._reset_conversation()
        self.current_file = path
        self.publisher_button.setEnabled(True)
        self.saved_text = text
        self._set_modified(False)
        self._update_preview()
        self.refresh_notes()
        if path.is_relative_to(self.paths.repository / "notes") and path.name not in {"INDEX.md", "README.md"}:
            self._update_index()
        self.statusBar().showMessage(f"已保存 {self._display_path(path)}")
        return True

    def save_as(self, *, conflict=False) -> bool:
        start = self.current_file or self.paths.repository / "notes" / "新笔记.md"
        if conflict:
            start = start.with_stem(start.stem + "-copy")
        filename, _ = QFileDialog.getSaveFileName(self, "另存为 Markdown 笔记", str(start), "Markdown (*.md)")
        if not filename:
            return False
        path = Path(filename).expanduser().resolve()
        if path == self.current_file:
            return False if conflict else self.save_file()
        return self._write_note(path)

    def new_note(self) -> None:
        root = self.paths.repository / "notes"
        categories = load_categories(root)
        categories.extend(n.category for n in self.notes if n.category and n.category not in categories)
        dialog = ImportDialog(categories, self)
        if not dialog.exec() or not self._confirm_unsaved_changes():
            return
        try:
            existing = existing_paper(root, dialog.paper.doi)
            if existing:
                if QMessageBox.question(self, "论文已收录", "已存在相同 DOI，打开已有笔记？") == QMessageBox.StandardButton.Yes:
                    if self.open_note(existing) and dialog.pdf and not self.state.linked(existing):
                        self._attach_pdf(dialog.pdf)
                return
            if not self.close_pdf():
                return
            path = create_note(root, dialog.category.currentText().strip(), dialog.paper, dialog.source is not None)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "无法添加论文", str(exc))
            return
        self.search_box.clear()
        self.filter_box.setCurrentIndex(0)
        self._update_index()
        if self.open_note(path):
            self.refresh_notes()
            self.editor.find("## Notes")
            self.editor.moveCursor(QTextCursor.MoveOperation.NextBlock)
            self.editor.setFocus()
            if dialog.pdf:
                self._attach_pdf(dialog.pdf)

    def _on_editor_changed(self) -> None:
        self._set_modified(self.editor.toPlainText() != self.saved_text)
        self.preview_timer.start()
        self.recovery_timer.start()

    def _set_modified(self, modified: bool) -> None:
        self.setWindowModified(modified)
        self.save_button.setEnabled(modified or self.current_file is None)
        if self.current_file:
            self.file_label.setText(f"{self.current_file.name}{'  •' if modified else ''}")
            self.file_label.setToolTip(str(self.current_file))
            self.setWindowTitle(f"{self.current_file.stem}[*] · {APP_NAME}")
        elif modified:
            self.file_label.setText("未保存笔记  •")
        else:
            self.file_label.setText("未打开笔记")

    def _update_preview(self) -> None:
        self._sync_status()
        base_directory = self.current_file.parent if self.current_file else self.paths.repository / "notes"
        base_url = QUrl.fromLocalFile(str(base_directory.resolve()) + os.sep)
        self.preview.document().setBaseUrl(base_url)
        self.preview.setHtml(render_html(self.editor.toPlainText()))

    def _confirm_unsaved_changes(self) -> bool:
        if self.editor.toPlainText() == self.saved_text:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("笔记尚未保存")
        box.setText("当前笔记有未保存的修改。")
        box.setInformativeText("保存修改后再继续吗？")
        box.setIcon(QMessageBox.Icon.Warning)
        save = box.addButton("保存", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("不保存", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return self.save_file()
        if clicked is not None and clicked.text() == "不保存":
            self._discard_backup(self.current_file)
            self.editor.blockSignals(True)
            self.editor.setPlainText(self.saved_text)
            self.editor.blockSignals(False)
            self._set_modified(False)
            self._update_preview()
            return True
        return False

    def _display_path(self, path: Path) -> str:
        try:
            return path.relative_to(self.paths.repository).as_posix()
        except ValueError:
            return str(path)

    def closeEvent(self, event) -> None:
        if self._confirm_unsaved_changes() and self.close_pdf():
            if self.ai_worker:
                self.ai_worker.cancel()
            event.accept()
        else:
            event.ignore()


def run_gui(repository: Path | None = None) -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PaperNote")
    app.setOrganizationName("PaperNote")
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    apply_theme(app)

    resolved_repository = repository
    if resolved_repository is None:
        selected = QFileDialog.getExistingDirectory(
            None,
            "选择 papers-notebook 仓库文件夹",
            str(Path.home()),
        )
        if not selected:
            return
        resolved_repository = Path(selected)

    try:
        paths = ProjectPaths.from_root(resolved_repository)
    except FileNotFoundError:
        QMessageBox.critical(None, "不是笔记仓库", "所选文件夹中没有 README.md，请重新选择 papers-notebook 仓库根目录。")
        return

    icon_path = paths.assets / "papernote.png"
    if not icon_path.is_file():
        icon_path = bundled_asset("papernote.png")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow(paths)
    window.show()
    app.exec()
