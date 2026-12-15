"""The Markdown format shared by the library, editing tools and Pages."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from .metadata_service import normalize_doi

SECTIONS = ("Notes", "Highlights", "Research gap/question", "Discussion/Conclusion",
            "Graph/Table interested", "Resources")
STATUS = {"unread": "待读", "reading": "阅读中", "partial": "待补充",
          "needs-source": "待补原文", "reviewed": "已完成"}
FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", re.S)
HEADING = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.M)


def metadata(text: str) -> dict[str, str]:
    match = FRONT.match(text)
    values = {}
    if match:
        for line in match[1].splitlines():
            key, sep, value = line.partition(":")
            if sep and key.isidentifier():
                try:
                    parsed = json.loads(value)
                    value = ", ".join(map(str, parsed)) if isinstance(parsed, list) else str(parsed or "")
                except ValueError:
                    value = value.strip().strip("\"'")
                values[key] = value.strip()
    return values


def doi_in(text: str) -> str:
    value = metadata(text).get("doi")
    if not value:
        match = re.search(r"^[-*]?[ \t]*doi[ \t]*[:：][ \t]*(.+?)$", text, re.I | re.M)
        value = match[1] if match else ""
    return normalize_doi(value.strip().strip("\x60<>"))


def publisher_url(text: str) -> str:
    doi = doi_in(text)
    if doi:
        return "https://doi.org/" + quote(doi, safe="/")
    link = re.search(r"^(?:- )?(?:Link|URL)[ \t]*[:：][ \t]*(?:\[[^\]]*\]\()?(https?://[^\s)]+)", text, re.I | re.M)
    return link[1] if link else metadata(text).get("url", "")


def with_status(text: str, status: str) -> str:
    match = FRONT.match(text)
    if not match or status not in STATUS:
        raise ValueError("缺少有效的笔记头信息。")
    header, count = re.subn(r"^status:.*$", "status: " + status, match[1], flags=re.M)
    if not count:
        header += "\nstatus: " + status
    return "---\n" + header + "\n---\n" + text[match.end():]


def section_ranges(text: str) -> dict[str, tuple[int, int]]:
    headings = list(HEADING.finditer(text))
    result = {}
    for i, heading in enumerate(headings):
        name = heading[1]
        if name in SECTIONS and name not in result:
            end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
            result[name] = (heading.end(), end)
    return result


def sections(text: str) -> dict[str, str]:
    return {key: text[a:b].strip() for key, (a, b) in section_ranges(text).items()}


def insert_section(text: str, section: str, fragment: str, *, append=False) -> str:
    if section not in SECTIONS or not fragment.strip():
        return text
    span = section_ranges(text).get(section)
    if span is None:
        return text.rstrip() + f"\n\n## {section}\n\n{fragment.strip()}\n"
    start, end = span
    current = text[start:end].rstrip()
    if current and not append:
        return text
    return text[:start] + current + "\n\n" + fragment.strip() + "\n\n" + text[end:]


def merge_draft(text: str, selected: dict[str, str]) -> str:
    if metadata(text).get("status") == "reviewed":
        return text
    for name in SECTIONS:
        if name in selected:
            text = insert_section(text, name, selected[name])
    return text


def draft_sections(text: str) -> dict[str, str]:
    clean = re.sub(r"^\s*\x60{3}(?:markdown|md)?\s*\n|\n\x60{3}\s*$", "", text.strip())
    for name in SECTIONS:
        clean = re.sub(r"^(?:#{1,4}\s*)?(?:\*\*)?" + re.escape(name) + r"(?:\*\*)?[：:]?[ \t]*$",
                       "## " + name, clean, flags=re.M | re.I)
    return {k: v for k, v in sections(clean).items() if v and v not in {"待核对", "未提及", "暂无证据"}}


def public_note(path: Path, text: str) -> bool:
    info = metadata(text)
    return (path.suffix == ".md" and bool(info.get("title")) and info.get("status") == "reviewed"
            and info.get("publish", "true").casefold() in {"true", "yes", "1"})
