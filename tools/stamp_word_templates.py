#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""One-off (and idempotent) edit of ``doc/template/*.docx``: stale dates, versions and years become placeholders.

What the five Word templates carried since 2020, and what they carry now:

* cover page text boxes: ``Version 1.2`` / ``2020年12月`` / ``© 2020 Packer FuzzeR团队``
  -> ``Version {tool_version}`` / ``{report_month}`` / ``© {copyright_year} Packer Fuzzer团队``
* revision history table: ``2020/8/5``, ``2020/12/18`` -> ``{revision_date}``
* the six section titles (``一．报告摘要`` ...) get an outline level, so Word's navigation pane and an inserted table
  of contents see them.

``lib/reports/CreatWord.py`` fills the placeholders at report time (also inside text boxes).  Run it again after
changing a template by hand: it does nothing to what is already converted.

    python tools/stamp_word_templates.py
"""
import glob
import os
import re
import sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_RE = re.compile(r"^\s*Version\s+1\.2\s*$")
MONTH_RE = re.compile(r"^\s*(?:2020\s*年\s*12\s*月|2020\s*/\s*12|12\s*/\s*2020)\s*$")
DATE_RE = re.compile(r"^\s*20\d\d/\d{1,2}/\d{1,2}\s*$")
HEADING_STYLE = "正文Poc Sir"


def set_text(paragraph, text):
    """Put ``text`` into the first run of the paragraph (keeps its formatting) and empty the others."""
    runs = list(paragraph.iter(qn("w:t")))
    if not runs:
        return False
    runs[0].text = text
    runs[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for run in runs[1:]:
        run.text = ""
    return True


def text_of(paragraph):
    return "".join(t.text or "" for t in paragraph.iter(qn("w:t")))


def stamp(path):
    document = Document(path)
    changed = 0
    for paragraph in document.element.body.iter(qn("w:p")):  # also reaches the text boxes of the cover page
        text = text_of(paragraph)
        if VERSION_RE.match(text):
            changed += set_text(paragraph, "Version {tool_version}")
        elif MONTH_RE.match(text):
            changed += set_text(paragraph, "{report_month}")
        elif re.search(r"©\s*2020", text):
            # the paragraph is "(c) year team" + line break + the member names: change the text nodes in place
            for node in paragraph.iter(qn("w:t")):
                if node.text and ("2020" in node.text or "FuzzeR" in node.text):
                    node.text = node.text.replace("2020", "{copyright_year}").replace("FuzzeR", "Fuzzer")
                    changed += 1
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if DATE_RE.match(paragraph.text):
                        changed += set_text(paragraph._p, "{revision_date}")
    headings = 0
    for index, paragraph in enumerate(document.paragraphs):
        if index > 40 and paragraph.style.name == HEADING_STYLE and paragraph.text.strip():
            properties = paragraph._p.get_or_add_pPr()
            if properties.find(qn("w:outlineLvl")) is None:
                level = OxmlElement("w:outlineLvl")
                level.set(qn("w:val"), "0")
                properties.append(level)
                headings += 1
    core = document.core_properties
    core.author = core.last_modified_by = "Packer Fuzzer"
    core.title = "Packer Fuzzer report template"
    document.save(path)
    return changed, headings


def main():
    for path in sorted(glob.glob(os.path.join(ROOT, "doc", "template", "*.docx"))):
        changed, headings = stamp(path)
        print("%-10s %d text(s) converted, %d heading(s) outlined" % (os.path.basename(path), changed, headings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
