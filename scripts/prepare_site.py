from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
NOTES_ROOT = ROOT / "notes"
SITE_DOCS = ROOT / "webdocs"
sys.path.insert(0, str(ROOT / "app" / "src"))

from papernote.services.index_service import load_categories, render_index, scan_individual_notes
from papernote.services.note_document import FRONT, STATUS
from papernote.services.note_migration import slugify


def _groups():
    groups = {name: [] for name in load_categories(NOTES_ROOT)}
    for note in scan_individual_notes(NOTES_ROOT, published=True):
        groups.setdefault(note.category or "Uncategorized", []).append(note)
    return groups


def _category_paths(groups):
    paths = {}
    used = set()
    for category in groups:
        stem = slugify(category)
        filename = stem
        number = 2
        while filename in used:
            filename = f"{stem}-{number}"
            number += 1
        used.add(filename)
        paths[category] = f"notes/categories/{filename}.md"
    return paths


def on_config(config, **kwargs):
    """MkDocs hook. Keep all topic pages, including empty research directions."""
    groups = _groups()
    paths = _category_paths(groups)
    topics = []
    for category, entries in groups.items():
        links = [{note.title: note.path.relative_to(ROOT).as_posix()} for note in entries]
        overview = paths[category]
        topics.append({category: [{"分类概览": overview}, *links] if links else overview})
    config.nav = [{"首页": "index.md"}, {"分类索引": "notes/INDEX.md"}, {"按主题浏览": topics}]
    return config


def _article_markdown(note):
    body = FRONT.sub("", note.text, count=1).lstrip()
    first, _, rest = body.partition("\n")
    if first.strip().casefold() == ("# " + note.title).casefold():
        body = rest.lstrip()
    return f"# {note.title}\n\n_{note.category} · {STATUS[note.status]}_\n\n---\n\n{body}"


def _copy_figures(note):
    pictures = (ROOT / "Picture").resolve()
    for match in re.finditer(r"!\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s)]+))", note.text):
        link = unquote(match[1] or match[2])
        if "://" in link or link.startswith(("data:", "/")):
            continue
        source = (note.path.parent / link).resolve()
        if (source.is_relative_to(pictures) and source.is_file()
                and source.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}):
            dest = SITE_DOCS / "Picture" / source.relative_to(pictures)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)


def prepare_site() -> None:
    if SITE_DOCS.is_symlink() or SITE_DOCS.resolve() != ROOT / "webdocs":
        raise RuntimeError(f"Unexpected generated site directory: {SITE_DOCS}")
    if SITE_DOCS.exists():
        shutil.rmtree(SITE_DOCS)
    (SITE_DOCS / "notes" / "categories").mkdir(parents=True)
    (SITE_DOCS / "styles").mkdir()
    shutil.copy2(ROOT / "website" / "index.md", SITE_DOCS / "index.md")
    shutil.copy2(ROOT / "website" / "paper-notes.css", SITE_DOCS / "styles" / "paper-notes.css")
    (SITE_DOCS / "notes" / "INDEX.md").write_text(render_index(NOTES_ROOT), encoding="utf-8")
    groups = _groups()
    paths = _category_paths(groups)
    for category, entries in groups.items():
        lines = [f"# {category}", ""]
        for note in entries:
            relative = note.path.relative_to(NOTES_ROOT)
            target = SITE_DOCS / "notes" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(_article_markdown(note), encoding="utf-8", newline="\n")
            _copy_figures(note)
            lines.append(f"- [{note.title}](../{relative.as_posix()})")
        if not entries:
            lines.append("该主题暂时没有已发布的笔记。")
        (SITE_DOCS / paths[category]).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    prepare_site()
