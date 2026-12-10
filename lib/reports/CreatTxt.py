#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

from docx2txt import process
from lib.common import paths
from lib.common.CreatLog import creatLog


class CreatTxt():

    def __init__(self, projectTag, nameTxt):
        self.new_filepath = paths.work("reports", "tmp_" + projectTag + ".docx")
        self.txt_filepath = nameTxt
        self.log = creatLog().get_logger()

    def CreatMe(self):
        """Plain text copy of the word report (the report builder produced it just before)."""
        try:
            text = process(self.new_filepath)
        except Exception as e:  # noqa: BLE001
            self.log.error("[Err] %s" % e)
            return
        text = text.replace("\n\n\n\n\n", "\n")  # the converter leaves runs of blank lines
        with open(self.txt_filepath, "w", encoding="utf-8", errors="ignore") as f:
            f.write(text)
