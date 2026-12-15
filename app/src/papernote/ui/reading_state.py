"""Machine-local reading position and crash recovery, outside the checkout."""
from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import QSettings, QStandardPaths
from ..services.library import note_id
from ..services.markdown_service import read_text, write_text


class ReadingState:
    def __init__(self):
        self.settings = QSettings("PaperNote", "PaperNote")
        self.directory = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation)) / "recovery"

    def link(self, note: Path, pdf: Path):
        self.settings.setValue(f"pdf/{note_id(note)}", str(pdf))

    def linked(self, note: Path | None) -> Path | None:
        value = self.settings.value(f"pdf/{note_id(note)}", "") if note else ""
        return Path(value) if value else None

    def forget(self, note: Path):
        self.settings.remove(f"pdf/{note_id(note)}")

    def page(self, pdf: Path) -> int:
        return self.settings.value(f"page/{note_id(pdf)}", 1, type=int)

    def remember(self, pdf: Path, page: int):
        self.settings.setValue(f"page/{note_id(pdf)}", page)

    def draft_path(self, note: Path) -> Path:
        return self.directory / (note_id(note) + ".md")

    def draft(self, note: Path) -> str | None:
        path = self.draft_path(note)
        return read_text(path) if path.exists() else None

    def backup(self, note: Path, content: str):
        write_text(self.draft_path(note), content)

    def discard(self, note: Path):
        self.draft_path(note).unlink(missing_ok=True)
