from __future__ import annotations

import json
from datetime import date
from urllib.parse import quote

from .metadata_service import PaperMetadata
from .note_document import SECTIONS


LEGACY_TEMPLATE = """**Title:** {title}

**Link:** [原文链接]()

**Doi:** 

**Notes:** 

**Highlights:** 

**Research gap/question:** 

**Discussion/Conclusion:** 

**Graph/Table interested:** 

**Resources:** 
"""


def new_note_template(title: str, category: str, paper: PaperMetadata | None = None,
                      *, crossref=False) -> str:
    paper = paper or PaperMetadata("", title)
    url = paper.url or ("https://doi.org/" + quote(paper.doi, safe="/") if paper.doi else "")
    info = {"title": title, "category": category, "status": "unread", "source": url}
    if crossref:
        info.update(metadata_source="Crossref", metadata_retrieved=date.today().isoformat())
    lines = ["---", *(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in info.items()),
             "---", "", f"# {title}", "", "## Bibliographic information", "",
             "- Link: " + (f"[原文链接]({url})" if url else ""), f"- DOI: {paper.doi}"]
    for field, value in (("Authors", ", ".join(paper.authors)), ("Year", paper.year),
                         ("Venue", paper.venue), ("Abstract", paper.abstract)):
        if value:
            lines.append(f"- {field}: {value}")
    for name in SECTIONS:
        lines.extend(["", f"## {name}", ""])
    return "\n".join(lines) + "\n"


def legacy_template(title: str) -> str:
    return LEGACY_TEMPLATE.format(title=title)

