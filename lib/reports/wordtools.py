#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Helpers of the Word report that are about *content*: text that is safe and readable in a docx.

Problems these exist for (all seen in real reports):

* a response that is not JSON used to raise inside ``json.loads`` and, because one ``try`` surrounded the whole detail
  section, every finding after it lost its description (issue #60);
* a request body with binary data (an upload test posts a real file) printed as ``�PNG`` and ``IH��6EVI``;
* a multi-megabyte response in one table cell makes Word crawl and the file huge;
* the placeholders of the cover page live in text boxes, which ``python-docx`` does not reach through
  ``document.paragraphs``.
"""

import json
import re
from datetime import datetime

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from lib.reports.dbconn import xml_safe

MAX_CELL_CHARS = 2500          # one response / request in one table cell ...
MAX_CELL_LINES = 40            # ... and never more lines than this (a long text answer would fill pages)
BINARY_LINE_RATIO = 0.15       # share of control or U+FFFD characters that makes a line "binary"
BINARY_PLACEHOLDER = "[binary data omitted]"
_CONTROL = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f\\ufffd]")


def split_pair(text, sep="\u00a7\u00a7\u00a7"):
    """``"outlier§§§baseline"`` -> ``(outlier, baseline)``; a value without the separator is ``(value, "")``."""
    first, _, second = ("" if text is None else str(text)).partition(sep)
    return first, second


def pretty_json(text):
    """Indented JSON of ``text``; the text itself when it is not JSON (never raises, nothing to log)."""
    if text is None:
        return ""
    try:
        return json.dumps(json.loads(text), sort_keys=True, indent=4, ensure_ascii=False)
    except (ValueError, TypeError):
        return text if isinstance(text, str) else str(text)


def collapse_binary(text):
    """Replace the lines of ``text`` that are mostly control characters / decoding errors by one marker line."""
    if not _CONTROL.search(text):
        return text
    out = []
    for line in text.split("\n"):
        bad = len(_CONTROL.findall(line))
        if bad and (bad >= 4 or bad / float(max(len(line), 1)) >= BINARY_LINE_RATIO):
            if not out or out[-1] != BINARY_PLACEHOLDER:
                out.append(BINARY_PLACEHOLDER)
        else:
            out.append(line)
    return "\n".join(out)


def cell_limits():
    """``(max characters, max lines)`` from ``[report]`` of config.ini (the built-in numbers when missing)."""
    from lib.common.readConfig import ReadConfig
    reader = ReadConfig()
    return reader.getInt("report", "word_max_cell_chars", MAX_CELL_CHARS), reader.getInt("report", "word_max_cell_lines", MAX_CELL_LINES)


def docx_text(value, limit=None, truncated_note=None, max_lines=None):
    """``value`` as text for a table cell: no XML-illegal characters, binary lines collapsed, length bounded."""
    if limit is None or max_lines is None:
        configured_chars, configured_lines = cell_limits()
        limit = configured_chars if limit is None else limit
        max_lines = configured_lines if max_lines is None else max_lines
    text = xml_safe(collapse_binary("" if value is None else "%s" % (value,)))
    keep = text
    if max_lines:
        lines = keep.split("\n")
        if len(lines) > max_lines:
            keep = "\n".join(lines[:max_lines])
    if limit and len(keep) > limit:
        keep = keep[:limit]
    if len(keep) < len(text):
        note = (truncated_note or "... [truncated, {n} more characters]").replace("{n}", str(len(text) - len(keep)))
        keep = keep.rstrip() + "\n" + note
    return keep


def keep_rows_together(table):
    """Ask Word not to break a table row over two pages (a code block cut in half is hard to read).

    A row taller than a page is split anyway, whatever the flag says."""
    for row in table.rows:
        properties = row._tr.get_or_add_trPr()
        if properties.find(qn("w:cantSplit")) is None:
            properties.append(OxmlElement("w:cantSplit"))


def replace_placeholders(element, mapping):
    """Replace ``{placeholders}`` in every text node below ``element`` - text boxes, headers and footers included."""
    count = 0
    for node in element.iter(qn("w:t")):
        text = node.text
        if text and "{" in text:
            new = text
            for key, value in mapping.items():
                if key in new:
                    new = new.replace(key, xml_safe(value))
            if new != text:
                node.text = new
                count += 1
    return count


def replace_everywhere(document, mapping):
    count = replace_placeholders(document.element.body, mapping)
    for section in document.sections:
        for part in (section.header, section.footer, section.first_page_header, section.first_page_footer,
                     section.even_page_header, section.even_page_footer):
            try:
                count += replace_placeholders(part._element, mapping)
            except (AttributeError, KeyError):
                continue
    return count


def stamp_properties(document, title, now=None):
    """Author, title and dates of the file properties (the templates still said 2020 and a former author)."""
    now = now or datetime.now()
    core = document.core_properties
    core.author = core.last_modified_by = "Packer Fuzzer"
    core.title = xml_safe(title)[:250]
    core.subject = "Packer Fuzzer"
    core.created = core.modified = now
    core.revision = 1


def month_label(pattern, now=None):
    """``"{y}年{m}月"`` / ``"{y}/{m:02d}"`` ... filled with the current year and month."""
    now = now or datetime.now()
    try:
        return pattern.format(y=now.year, m=now.month)
    except (KeyError, IndexError, ValueError):
        return "%d/%02d" % (now.year, now.month)
