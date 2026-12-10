# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os
from urllib.parse import urlparse

from lib.common import paths
from lib.common.CreatLog import creatLog
from lib.common.cmdline import CommandLines
from lib.common.utils import Utils
from lib.Database import DatabaseType
from lib.reports.CreatHtml import CreatHtml
from lib.reports.CreatPdf import CreatPdf
from lib.reports.CreatTxt import CreatTxt
from lib.reports.CreatWord import Docx_replace

DOCUMENT_TYPES = ("doc", "pdf", "txt")  # all of them are derived from the word report


class CreateReport():

    def __init__(self, projectTag):
        self.projectTag = projectTag
        self.log = creatLog().get_logger()

    def report_name(self, host, extension):
        """``<work dir>/reports/<silent name or host-tag>.<extension>``"""
        silent = CommandLines().cmd().silent
        base = silent if silent is not None else host + "-" + self.projectTag
        return paths.work("reports", base + "." + extension)

    def create_repoter(self):
        host = urlparse(DatabaseType(self.projectTag).getURLfromDB()).netloc.replace(':', '_')  # no ":" in file names
        wanted = CommandLines().cmd().report.split(',')
        if not any(kind in wanted for kind in ("html",) + DOCUMENT_TYPES):
            return
        self.log.info(Utils().tellTime() + Utils().getMyWord("{report_creat}"))
        os.makedirs(paths.work("reports"), exist_ok=True)
        if "html" in wanted:
            if not os.path.exists(paths.work("reports", "res")):
                Utils().copyPath(paths.resource("doc", "template", "html", "res"), paths.work("reports"))
            try:
                CreatHtml(self.projectTag, self.report_name(host, "html")).CreatMe()
            except Exception as e:  # noqa: BLE001 - the other formats are still worth producing
                self.log.error("[Err] %s" % e)
        if any(kind in wanted for kind in DOCUMENT_TYPES):
            word = Docx_replace(self.projectTag)
            word.mainReplace()
            try:
                if "doc" in wanted:
                    word.docMove(self.report_name(host, "docx"))
                if "txt" in wanted:
                    CreatTxt(self.projectTag, self.report_name(host, "txt")).CreatMe()
                if "pdf" in wanted:
                    CreatPdf(self.projectTag, self.report_name(host, "pdf")).CreatMe()
            finally:
                word.docDel()  # the intermediate docx
        self.log.info(Utils().tellTime() + Utils().getMyWord("{report_fini}"))
