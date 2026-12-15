"""Short network requests that may outlive the dialog that started them."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication


class Lookup(QThread):
    result = Signal(object)
    error = Signal(str)

    def __init__(self, operation, value):
        super().__init__(QApplication.instance())
        self.operation = operation
        self.value = value
        self.finished.connect(self.deleteLater)
        QApplication.instance().aboutToQuit.connect(self.wait_for_exit)

    def wait_for_exit(self):
        self.wait()

    def run(self):
        try:
            self.result.emit(self.operation(self.value))
        except Exception as exc:
            self.error.emit(str(exc))
