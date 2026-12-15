from __future__ import annotations

import html
import hashlib
import re
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QTextBrowser,
    QVBoxLayout,
)

from .. import APP_NAME
from ..services import magpie
from .lookup import Lookup
from ..services.llm_service import LLMPreferences, LLMRequestError, chat_result, start_chat


PROVIDER_PRESETS = (
    ("自定义兼容接口", "", ""),
    ("Magpie（本机网关）", "", ""),
    ("OpenAI", "https://api.openai.com/v1", "gpt-4o-mini"),
    ("DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat"),
    ("通义千问", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    ("Kimi", "https://api.moonshot.cn/v1", "kimi-k2-turbo-preview"),
    ("智谱 GLM", "https://open.bigmodel.cn/api/paas/v4", "glm-4-flash"),
    ("Ollama（本地）", "http://localhost:11434/v1", "qwen2.5:7b"),
)

KEYRING_SERVICE = "PaperNote"
KEYRING_USER = "openai-compatible"


def _key_user(url):
    return "endpoint-" + hashlib.sha256(url.rstrip("/").encode()).hexdigest()


def load_preferences() -> LLMPreferences:
    settings = QSettings("PaperNote", "PaperNote")
    url = str(settings.value("ai/base_url", "https://api.openai.com/v1"))
    model = str(settings.value("ai/model", "gpt-4o-mini"))
    if settings.value("ai/magpie", False, type=bool):
        return LLMPreferences(url, model, magpie=True)
    try:
        import keyring

        api_key = keyring.get_password(KEYRING_SERVICE, _key_user(url)) or ""
        if not api_key and settings.value("ai/legacy_url", url) == url:
            api_key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER) or ""
    except Exception:
        api_key = ""
    return LLMPreferences(url, model, api_key)


class AISettingsDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI 助手设置")
        self.setMinimumWidth(460)
        self._preferences = load_preferences()

        layout = QVBoxLayout(self)
        intro = QLabel("配置兼容 OpenAI Chat Completions 接口的模型服务。Ollama 等本地服务可不填密钥。")
        intro.setWordWrap(True)
        intro.setObjectName("paneHint")
        layout.addWidget(intro)

        form = QFormLayout()
        self.provider_combo = QComboBox()
        for label, _url, _model in PROVIDER_PRESETS:
            self.provider_combo.addItem(label)
        self.base_url = QLineEdit(self._preferences.base_url)
        self.base_url.setPlaceholderText("https://api.example.com/v1")
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setEditText(self._preferences.model)
        self.model.setMinimumContentsLength(22)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.refresh = QPushButton("读取模型")
        self.refresh.clicked.connect(self._lookup)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("密钥保存在系统钥匙串；留空则不修改")
        self.clear_key = QCheckBox("清除已保存的密钥")
        form.addRow("服务商", self.provider_combo)
        form.addRow("API 地址", self.base_url)
        row = QHBoxLayout()
        row.addWidget(self.model, 1)
        row.addWidget(self.refresh)
        form.addRow("模型", row)
        form.addRow("", self.hint)
        form.addRow("API 密钥", self.api_key)
        form.addRow("", self.clear_key)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        initial = 1 if self._preferences.magpie else next(
            (i for i, (_, url, _) in enumerate(PROVIDER_PRESETS) if url and url == self._preferences.base_url), 0)
        self.provider_combo.setCurrentIndex(initial)
        self._show_options(initial)
        self.provider_combo.currentIndexChanged.connect(self._apply_preset)
        self.base_url.textEdited.connect(lambda: self.api_key.clear())
        if initial == 1:
            self._lookup()

    def _show_options(self, index):
        local = index == 1
        self.refresh.setVisible(local)
        self.hint.setVisible(local)
        self.api_key.setEnabled(not local)
        self.clear_key.setEnabled(not local)
        if local:
            self.hint.setText("使用本机 Magpie 中启用的模型，无需填写供应商密钥。")

    def _apply_preset(self, index: int) -> None:
        self.api_key.clear()
        self.clear_key.setChecked(False)
        self.model.clear()
        self._show_options(index)
        _, url, model = PROVIDER_PRESETS[index]
        if index == 1:
            self.base_url.setText(magpie.local_url())
            self._lookup()
        else:
            self.base_url.setText(url)
            self.model.setEditText(model)

    def _lookup(self):
        self.refresh.setEnabled(False)
        self.hint.setText("正在读取 Magpie 模型…")
        self.lookup = Lookup(magpie.models, self.base_url.text().strip())
        self.lookup.result.connect(self._models_ready)
        self.lookup.error.connect(self._lookup_error)
        self.lookup.start()

    def _lookup_error(self, message):
        if self.sender() is self.lookup:
            self.refresh.setEnabled(True)
            self.hint.setText(message)

    def _models_ready(self, names):
        if self.sender() is not self.lookup:
            return
        self.refresh.setEnabled(True)
        if self.provider_combo.currentIndex() != 1 or self.lookup.value != self.base_url.text().strip():
            return
        previous = self.model.currentText()
        self.model.clear()
        self.model.addItems(names)
        if previous in names:
            self.model.setCurrentText(previous)
        self.hint.setText(f"已读取 {len(names)} 个模型。请求由本机 Magpie 转发。")

    def _save(self) -> None:
        base_url = self.base_url.text().strip()
        model = self.model.currentText().strip()
        local = self.provider_combo.currentIndex() == 1
        if local:
            try:
                base_url = magpie.validate_url(base_url)
            except LLMRequestError as exc:
                QMessageBox.warning(self, "地址有误", str(exc))
                return
        if not base_url or not model:
            QMessageBox.warning(self, "信息不完整", "请填写 API 地址和模型名称。")
            return
        try:
            parts = urlsplit(base_url)
            if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
                raise ValueError
            _ = parts.port
        except ValueError:
            QMessageBox.warning(self, "地址有误", "请检查模型服务的 HTTP 或 HTTPS 地址。")
            return
        settings = QSettings("PaperNote", "PaperNote")
        legacy = settings.value("ai/legacy_url", self._preferences.base_url)
        if not local and (self.clear_key.isChecked() or self.api_key.text().strip()):
            try:
                import keyring
                if self.clear_key.isChecked():
                    for user in [_key_user(base_url)] + ([KEYRING_USER] if legacy == base_url else []):
                        try:
                            keyring.delete_password(KEYRING_SERVICE, user)
                        except keyring.errors.PasswordDeleteError:
                            pass
                else:
                    keyring.set_password(KEYRING_SERVICE, _key_user(base_url), self.api_key.text().strip())
            except Exception as exc:
                QMessageBox.critical(self, "无法访问系统钥匙串", f"密钥没有保存。{exc}")
                return
        settings.setValue("ai/legacy_url", legacy)
        settings.setValue("ai/magpie", local)
        settings.setValue("ai/base_url", base_url)
        settings.setValue("ai/model", model)
        settings.sync()
        self.accept()


class AIWorker(QObject):
    """Advance the request sequence only after the current reply has succeeded."""

    finished = Signal()
    completed = Signal(str)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(
        self,
        preferences: LLMPreferences,
        prompt: str,
        context: str,
        mode: str,
        history: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__()
        self.preferences = preferences
        self.prompt = prompt
        self.context = context
        self.mode = mode
        self.history = history or []
        self.network = QNetworkAccessManager(self)
        self.reply: QNetworkReply | None = None
        self.steps = self._messages()
        self.done = False

    def start(self):
        self._advance(None)

    def cancel(self):
        if self.done:
            return
        self.done = True
        reply, self.reply = self.reply, None
        # abort() can emit finished synchronously. Detach first so it cannot
        # deliver an error or start another PDF chunk while cancelling.
        if reply is not None:
            reply.abort()
            reply.deleteLater()
        self.steps.close()
        self.finished.emit()

    def _advance(self, response):
        if self.done:
            return
        try:
            messages = self.steps.send(response)
            self.reply = start_chat(self.network, self.preferences, messages)
            self.reply.finished.connect(self._reply_finished)
        except StopIteration as result:
            self.done = True
            self.completed.emit(result.value)
            self.finished.emit()
        except Exception as exc:
            self._fail(exc)

    def _reply_finished(self):
        reply = self.reply
        if self.done or reply is None or self.sender() is not reply:
            return
        self.reply = None
        reply.deleteLater()
        try:
            response = chat_result(reply, self.preferences)
        except Exception as exc:
            self._fail(exc)
            return
        self._advance(response)

    def _fail(self, error):
        self.done = True
        self.steps.close()
        self.failed.emit(str(error))
        self.finished.emit()

    @staticmethod
    def _chunks(text: str, limit: int = 10000) -> list[str]:
        paragraphs = re.split(r"(?<=\n)", text)
        chunks: list[str] = []
        current = ""
        for paragraph in paragraphs:
            if current and len(current) + len(paragraph) > limit:
                chunks.append(current)
                current = ""
            if len(paragraph) > limit:
                if current:
                    chunks.append(current)
                    current = ""
                chunks.extend(paragraph[index : index + limit] for index in range(0, len(paragraph), limit))
            else:
                current += paragraph
        if current:
            chunks.append(current)
        return chunks

    def _messages(self):
        if self.mode == "translate":
            return (yield [
                {"role": "system", "content": (
                    "准确翻译用户提供的选区。英文翻译为简体中文，中文翻译为英文。"
                    "保留专业术语、缩写、公式和引文，不补写原文没有的信息。"
                )},
                {"role": "user", "content": f"{self.prompt}\n\n待翻译内容：\n{self.context}"},
            ])
        if self.mode in {"paper", "fill"} or (self.mode in {"ideas", "method"} and len(self.context) > 16000):
            return (yield from self._read_paper())
        if self.mode == "figure":
            return (yield [{"role": "user", "content": [
                {"type": "text", "text": self.prompt},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + self.context}},
            ]}])
        messages = [
            {"role": "system", "content": "你是严谨的论文阅读助手。依据用户提供的材料回答；区分原文结论和推断，信息不足时明确说明。"},
            *self.history,
        ]
        if self.context:
            messages.append({"role": "user", "content": f"参考材料：\n{self.context}"})
        messages.append({"role": "user", "content": self.prompt})
        return (yield messages)

    def _read_paper(self):
        if not self.context.strip():
            raise LLMRequestError("当前 PDF 没有可提取的文字，请检查它是否为扫描图片。")
        if len(self.context) > 300000:
            raise LLMRequestError("PDF 可提取文字超过 300,000 字符；请拆分论文或先选择需要阅读的部分。")
        chunks = self._chunks(self.context)
        summaries: list[str] = []
        for index, chunk in enumerate(chunks, start=1):
            self.progress.emit(f"正在阅读 PDF：第 {index}/{len(chunks)} 部分")
            summary = yield [
                {"role": "system", "content": (
                    "阅读论文片段并用中文提取可核对的信息：研究问题、数据与尺度、方法、结果、"
                    "作者提到的局限。保留原文页码标记；不在片段中出现的信息写‘本段未提及’。"
                )},
                {"role": "user", "content": f"片段 {index}/{len(chunks)}：\n{chunk}"},
            ]
            summaries.append(summary)

        self.progress.emit("正在整理整篇论文的论证脉络…")
        synthesis = "\n\n".join(f"片段 {index}:\n{text}" for index, text in enumerate(summaries, start=1))
        if self.mode in {"ideas", "method"}:
            return (yield [
                {"role": "system", "content": "只依据提供的材料作答，保留页码，区分原文结论和推断。"},
                {"role": "user", "content": f"{self.prompt}\n\n{synthesis}"},
            ])
        return (yield [
            {
                "role": "system",
                "content": (
                    "你是严谨的论文精读助手，只依据提供的 PDF 内容作答；缺少证据时明确写出，不要猜测。"
                    "使用中文，保留必要的英文专业术语，并按以下笔记范例的栏目组织草稿："
                    "Notes、Highlights、Research gap/question、Discussion/Conclusion、"
                    "Graph/Table interested、Resources。Notes 中解释问题、数据、方法和主要结果；"
                    "图表部分说明图表展示什么以及它支持什么结论。保留页码线索，区分作者结论和归纳。"
                    "只返回 Markdown，以上每个要求的栏目均用独立二级标题（如 ## Notes），"
                    "没有证据的栏目留空。每项关键结论用 [PDF 第 N 页] 标注依据，不编造页码。"
                    "不要输出一级标题、代码围栏、外部图片链接、HTML 或元数据。"
                    "不要代写读者个人评价；可以列出供读者自己补充的问题。"
                ),
            },
            {
                "role": "user",
                "content": f"用户关注点：{self.prompt}\n\n按片段整理的论文信息：\n{synthesis}",
            },
        ])


class AIAssistantDrawer(QFrame):
    request = Signal(str, str, str)
    configure = Signal()
    translate_selection = Signal()
    read_paper = Signal()
    extra_action = Signal(str)
    review = Signal()
    stop_requested = Signal()
    clear_requested = Signal()
    close_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("aiDrawer")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumWidth(328)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 15, 16, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("AI 助手")
        title.setObjectName("sidebarTitle")
        settings_button = QPushButton("设置")
        settings_button.clicked.connect(self.configure.emit)
        close_button = QPushButton("收起")
        close_button.clicked.connect(self.close_requested.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(settings_button)
        header.addWidget(close_button)
        layout.addLayout(header)

        privacy = QLabel("按需发送选区、PDF 文字或框选的图表至所选模型。精读结果需审核后采纳。")
        privacy.setObjectName("paneHint")
        privacy.setWordWrap(True)
        layout.addWidget(privacy)

        actions = QHBoxLayout()
        self.translate_button = QPushButton("翻译选区")
        self.translate_button.clicked.connect(self.translate_selection.emit)
        self.read_button = QPushButton("全文精读")
        self.read_button.clicked.connect(self.read_paper.emit)
        actions.addWidget(self.translate_button)
        actions.addWidget(self.read_button)
        self.clear_button = QPushButton("清空")
        self.clear_button.clicked.connect(self._clear_chat)
        actions.addWidget(self.clear_button)
        layout.addLayout(actions)
        more = QHBoxLayout()
        more.setSpacing(4)
        self.extra_buttons = []
        for label, mode in (("解析方法", "method"), ("解读图表", "figure"),
                            ("提炼创新", "ideas"), ("补全笔记", "fill")):
            button = QPushButton(label)
            button.setObjectName("compact")
            button.clicked.connect(lambda _, key=mode: self.extra_action.emit(key))
            self.extra_buttons.append(button)
            more.addWidget(button)
        layout.addLayout(more)
        self.review_button = QPushButton("审核精读草稿")
        self.review_button.setVisible(False)
        self.review_button.clicked.connect(self.review.emit)
        layout.addWidget(self.review_button)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.chat.append(
            "<p style='color:#71828a'>可以翻译当前选区、精读已打开的 PDF，或在下方输入问题。使用前请在“设置”中填写模型服务。</p>"
        )
        layout.addWidget(self.chat, 1)

        self.prompt = QPlainTextEdit()
        self.prompt.setMaximumHeight(96)
        self.prompt.setPlaceholderText("输入关于当前论文的问题…")
        layout.addWidget(self.prompt)
        self.send_button = QPushButton("发送")
        self.send_button.setObjectName("primaryButton")
        self.send_button.clicked.connect(self._send_prompt)
        layout.addWidget(self.send_button)
        self.stop_button = QPushButton("停止生成")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setToolTip("停止当前请求和后续精读步骤（Esc）")
        self.stop_button.clicked.connect(lambda: self.stop_requested.emit())
        self.stop_button.hide()
        layout.addWidget(self.stop_button)

    def _send_prompt(self) -> None:
        prompt = self.prompt.toPlainText().strip()
        if prompt:
            self.prompt.clear()
            self.request.emit(prompt, "", "chat")

    def add_message(self, role: str, text: str) -> None:
        label = "你" if role == "user" else f"{APP_NAME} AI"
        color = "#2d6876" if role == "user" else "#445f68"
        safe_text = html.escape(text).replace("\n", "<br>")
        self.chat.append(
            f"<p style='margin:12px 0 3px;color:{color};font-weight:600'>{label}</p>"
            f"<p style='margin:0 0 12px;line-height:1.65'>{safe_text}</p>"
        )

    def set_busy(self, busy: bool) -> None:
        for button in [*self.extra_buttons, self.clear_button, self.review_button]:
            button.setEnabled(not busy)
        self.send_button.setVisible(not busy)
        self.stop_button.setVisible(busy)
        self.read_button.setEnabled(not busy)
        self.translate_button.setEnabled(not busy)
        self.prompt.setEnabled(not busy)

    def set_progress(self, text: str) -> None:
        self.chat.append(f"<p style='color:#7a8b91'><i>{html.escape(text)}</i></p>")

    def clear_chat(self) -> None:
        self.chat.clear()
        self.chat.append(
            "<p style='color:#71828a'>可以翻译当前选区、精读已打开的 PDF，或在下方输入问题。使用前请在“设置”中填写模型服务。</p>"
        )

    def _clear_chat(self) -> None:
        self.clear_chat()
        self.clear_requested.emit()
