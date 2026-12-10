# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Sensitive strings left in the downloaded JS (API keys, tokens, private key headers, ...).

``config.ini``'s ``[infoTest] info`` is a list of ``marker§§§label`` pairs; each marker is
looked for as ``marker\\s?[=:]\\s?['"](value)['"]`` and every match is reported unless the
captured value trips the ``infoFilter`` word list (placeholders such as ``xxx``, or a line
that is itself a comment/error string rather than a real secret).
"""

import os
import re

from lib.common import readConfig
from lib.common.CreatLog import creatLog
from lib.Database import DatabaseType, NO_API

SNIPPET_RADIUS = 77


class InfoTest():

    def __init__(self, projectTag):
        self.projectTag = projectTag
        reader = readConfig.ReadConfig()
        self.markers = [tuple(item.split("§§§", 1)) for item in reader.getList('infoTest', 'info')]
        self.info_filters = reader.getList('infoTest', 'infoFilter')
        self.log = creatLog().get_logger()

    def findings(self, text):
        """``[(value, snippet, label)]`` for every marker that matches ``text`` and is not filtered out."""
        found = []
        for marker, label in self.markers:
            regex = re.compile(re.escape(marker) + r"""\s?[=:]\s?['"](.*?)['"]""")
            m = regex.search(text)
            if not m:
                continue
            value = m.group(1)
            if not value or any(word in value for word in self.info_filters):
                continue
            start = m.start()
            snippet = text[max(0, start - SNIPPET_RADIUS):start + SNIPPET_RADIUS].replace("'", '"')
            found.append((value, snippet, label))
        return found

    def startInfoTest(self):
        db = DatabaseType(self.projectTag)
        for file_path in db.projectFiles():
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except OSError as e:
                self.log.error("[Err] %s" % e)
                continue
            findings = self.findings(text)
            if not findings:
                continue
            js_id = db.getJsIDFromDB(os.path.basename(file_path))
            for value, snippet, label in findings:
                try:
                    db.addVuln('INFO', NO_API, js_id, response_b=value, response_h=snippet, des=label)
                except Exception as e:
                    self.log.error("[Err] %s" % e)
