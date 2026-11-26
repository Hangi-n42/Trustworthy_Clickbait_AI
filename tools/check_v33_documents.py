"""Verify current published documents and trace links from a clean checkout."""

import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
from zipfile import ZipFile


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.hrefs = []

    def handle_starttag(self, name, attrs):
        m = dict(attrs)
        if "id" in m:
            if m["id"] in self.ids:
                raise ValueError("duplicate HTML anchor " + m["id"])
            self.ids.add(m["id"])
        if "href" in m:
            self.hrefs.append(m["href"])


def main():
    base = Path(__file__).resolve().parents[1] / "docs/final_round"
    pdf = base / "CLUE_v3.3_설계서.pdf"
    if (
        hashlib.sha256(pdf.read_bytes()).hexdigest()
        != "cc4d2b8cb261bbe6e9155108896bd005a00751d34e63e47c7be9cdfd705d1ce6"
    ):
        raise ValueError("design PDF mismatch")
    docs = sorted((base / "basekit").glob("BK*.docx"))
    if [x.name[:4] for x in docs] != [f"BK{i:02d}" for i in range(1, 8)]:
        raise ValueError("missing or duplicate Word")
    for path in docs:
        with ZipFile(path) as archive:
            if archive.testzip():
                raise ValueError(path)
            for n in archive.namelist():
                if n.endswith(".xml"):
                    ElementTree.fromstring(archive.read(n))
    page = Links()
    page.feed((base / "TRACEABILITY.html").read_text())
    for href in page.hrefs:
        u = urlsplit(href)
        if u.scheme or u.netloc:
            continue
        if u.path and not (base / unquote(u.path)).exists():
            raise ValueError(href)
        if not u.path and u.fragment and unquote(u.fragment) not in page.ids:
            raise ValueError(href)
    trace = json.loads((base / "traceability.json").read_text())
    for rec in trace["evidence_register"]:
        if not (base / rec["path"]).is_file():
            raise ValueError(rec["path"])
    for md in [*base.glob("*.md"), *(base / "evidence").glob("*.md")]:
        for href in re.findall(r"\]\(([^)\s]+)\)", md.read_text()):
            u = urlsplit(href)
            if (
                not u.scheme
                and not u.netloc
                and u.path
                and not (md.parent / unquote(u.path)).exists()
            ):
                raise ValueError(f"{md.name} {href}")
    print(
        f"{len(docs)} Word files; {len(page.hrefs)} HTML links; {len(page.ids)} anchors; all local targets present"
    )


if __name__ == "__main__":
    main()
