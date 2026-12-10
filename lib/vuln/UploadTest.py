# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Upload-filter bypass: does an upload endpoint accept a file whose extension should be blocked?

A tiny (fake) PNG is uploaded under a list of extension tricks (``asp;.jpg``, double
extensions, null-byte variants, ...). A response is a finding only when NONE of the
``[vuln] upload_fail`` phrases appear and at least one ``upload_success`` phrase does -
the previous version never reset its "already failed" flag between attempts, so once the
first extension was rejected every later (possibly successful) one was ignored too.
"""

import os
import random
import time

from urllib.parse import quote

from lib.common import readConfig
from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient
from lib.Database import DatabaseType

PNG_HEADER = b"\x89\x50\x4E\x47\x0D\x0A\x1A\x0A\x00\x00\x00\x0D\x49\x48\xD7"

EXT_FUZZ = [
    'asp;.jpg', 'asp.jpg', 'asp;jpg', 'asp/1.jpg', 'asp{}.jpg'.format(quote('%00')), 'asp .jpg',
    'asp_.jpg', 'asa', 'cer', 'cdx', 'ashx', 'asmx', 'xml', 'htr', 'asax', 'asaspp', 'asp;+2.jpg',
    'asPx', 'aspx .jpg', 'aspx_.jpg', 'aspx;+2.jpg', 'asaspxpx',
    'php1', 'php2', 'php3', 'php4', 'php5', 'pHp', 'php .jpg', 'php_.jpg', 'php.jpg', 'php.  .jpg',
    'jpg/.php', 'php.123', 'jpg/php', 'jpg/1.php', 'jpg{}.php'.format(quote('%00')),
    'php{}.jpg'.format(quote('%00')), 'php:1.jpg', 'php::$DATA', 'php::$DATA......', 'ph\np',
    '.jsp.jpg.jsp', 'jspa', 'jsps', 'jspx', 'jspf', 'jsp .jpg', 'jsp_.jpg',
]


class UploadTest():

    def __init__(self, projectTag, options):
        self.projectTag = projectTag
        self.options = options
        reader = readConfig.ReadConfig()
        self.uploadtest_list = set(reader.getList('vuln', 'uploadtest_list'))
        self.upload_fail = reader.getList('vuln', 'upload_fail')
        self.upload_success = reader.getList('vuln', 'upload_success')
        self.log = creatLog().get_logger()
        self.http = HttpClient(options)

    def uploadTest(self):
        db = DatabaseType(self.projectTag)
        for api in db.liveApis():
            if api["name"] in self.uploadtest_list:
                try:
                    self.startTest(api)
                except Exception as e:
                    self.log.error("[Err] %s" % e)

    def random_payload(self):
        rand_hex = "".join(str(time.time()).split("."))[:12]
        return bytes.fromhex(rand_hex)

    def startTest(self, api):
        headers = self.http.form_headers()
        for ext in EXT_FUZZ:
            filename = "%d.%s" % (random.randint(1, 100), ext)
            files = {"file": (filename, PNG_HEADER + self.random_payload())}
            try:
                resp = self.http.post(api["path"], files=files, headers=headers)
            except Exception as e:
                self.log.error("[Err] %s" % e)
                continue
            text = resp.text
            if any(word in text for word in self.upload_fail):
                continue  # this extension was blocked: try the next one
            if any(word in text for word in self.upload_success):
                body = resp.request.body
                if isinstance(body, bytes):
                    body = body.decode("utf-8", errors="replace")
                try:  # stored as sent / received; the reports escape at render time
                    DatabaseType(self.projectTag).insertUploadInfoIntoDB(
                        api["id"], api["from_js"], str(body), text)
                except Exception as e:
                    self.log.error("[Err] %s" % e)
                return  # one confirmed bypass is enough for this endpoint
