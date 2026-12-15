from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from uuid import uuid4

from .index_service import load_categories, save_categories, scan_individual_notes, sync_index
from .metadata_service import PaperMetadata, normalize_doi
from .note_migration import slugify
from .template_service import new_note_template


def identify_pdf(path: Path) -> tuple[str, str]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    try:
        info = reader.metadata or {}
        title = " ".join(str(info.get("/Title") or "").split())
        if title.lower() in {"untitled", "microsoft word"} or title.lower().endswith((".doc", ".docx")):
            title = ""
        text = str(info.get("/doi", "")) + "\n" + str(info.get("/Subject", ""))
        if len(reader.pages):
            text += "\n" + (reader.pages[0].extract_text() or "")
        match = re.search(r"\b10\.\d{4,9}/[-._;()/:a-z0-9]+", text, re.I)
        doi = match[0].rstrip(".,;:") if match else ""
        if doi.count("(") < doi.count(")"):
            doi = doi.rstrip(")")
        return title or path.stem, doi
    finally:
        reader.close()


def suggest_category(title: str, categories: list[str]) -> str:
    rules = (("urban blue", r"green(?:space| space)|blue space|urban park"),
             ("public health", r"exposure|public health|pollut|mortality"),
             ("urban resilience", r"disaster|resilien|flood|typhoon"),
             ("carbon emissions", r"carbon|co2|emission"),
             ("forest", r"forest|landscape|ecosystem"),
             ("remote sensing data", r"assimilat|ndvi"),
             ("urban analytics", r"mobility|urban|building|land use"),
             ("gis,", r"spatial|remote sensing|geograph|\bgis\b"))
    return next((c for prefix, pattern in rules if re.search(pattern, title, re.I)
                 for c in categories if c.lower().startswith(prefix)), "")


def existing_paper(root: Path, doi: str) -> Path | None:
    if doi:
        for note in scan_individual_notes(root):
            if note.doi.casefold() == normalize_doi(doi).casefold():
                return note.path
    return None


def create_note(root: Path, category: str, paper: PaperMetadata, crossref: bool) -> Path:
    categories = load_categories(root)
    category = next((name for name in categories if name.casefold() == category.casefold()), category)
    path = root / slugify(category) / (slugify(paper.title) + ".md")
    if existing_paper(root, paper.doi):
        raise ValueError("已存在相同 DOI 的笔记。")
    if path.exists():
        raise FileExistsError(f"已存在同名笔记\n{path}")
    if category not in categories:
        save_categories(root, [*categories, category])
    path.parent.mkdir(parents=True, exist_ok=True)
    content = new_note_template(paper.title, category, paper, crossref=crossref)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    return path


def refresh_index(root: Path):
    if (root / "categories.json").is_file():
        sync_index(root, root / "INDEX.md", apply=True)


def note_id(path: Path) -> str:
    return hashlib.sha256(os.fsencode(os.path.normcase(path.resolve()))).hexdigest()


def save_figure(pictures: Path, note: Path, page: int, caption: str, png: bytes) -> str:
    directory = pictures / slugify(note.stem)
    directory.mkdir(parents=True, exist_ok=True)
    image = directory / f"p{page}-{uuid4().hex[:10]}.png"
    link = Path(os.path.relpath(image, note.parent)).as_posix()
    with image.open("xb") as stream:
        stream.write(png)
    caption = caption.replace("[", "【").replace("]", "】")
    return f"![{caption}]({link})\n\n{caption} · PDF 第 {page} 页"


def page_quote(text: str, page: int) -> str:
    lines = "\n".join("> " + line for line in text.strip().splitlines())
    return f"\n\n{lines}\n>\n> — PDF 第 {page} 页\n\n"
