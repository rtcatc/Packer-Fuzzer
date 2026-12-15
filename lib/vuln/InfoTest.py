# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Sensitive strings left in the downloaded JS (API keys, tokens, passwords, private key headers, ...).

``config.ini``'s ``[infoTest] info`` is a list of ``marker§§§label`` pairs naming the *words* of sensitive keys
(``appSecret``, ``access_token`` ...); ``infoFilter`` lists placeholder values to ignore.  The matching itself
lives in :mod:`lib.vuln.secrets` (value shapes such as ``LTAI...`` / JWT / private key headers, plus key/value
pairs whose value is validated) - the old ``marker = "anything"`` expression reported code fragments and UI labels.
"""

import os
import re

from lib.common import readConfig
from lib.common.CreatLog import creatLog
from lib.Database import DatabaseType, NO_API
from lib.vuln import secrets

SNIPPET_RADIUS = 77


class InfoTest():

    def __init__(self, projectTag):
        self.projectTag = projectTag
        reader = readConfig.ReadConfig()
        self.markers = secrets.compile_markers(tuple(item.split("§§§", 1)) for item in reader.getList('infoTest', 'info')
                                               if "§§§" in item)
        self.info_filters = reader.getList('infoTest', 'infoFilter')
        self.log = creatLog().get_logger()

    def findings(self, text):
        """``[(value, snippet, label)]`` for every credential found in ``text``."""
        found = []
        for value, start, label in secrets.scan(text, self.markers, self.info_filters):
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
