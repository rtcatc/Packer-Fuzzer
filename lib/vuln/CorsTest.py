# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Reflected-origin CORS: does the target answer an untrusted ``Origin`` with
``Access-Control-Allow-Origin`` set to that origin AND ``Access-Control-Allow-Credentials: true``?

That combination lets any other site read the victim's authenticated responses from a
browser, which is why both headers are required before this is reported.
"""

from urllib.parse import urlparse

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient


class CorsTest(object):

    def __init__(self, url, options):
        self.url = url
        self.options = options
        self.log = creatLog().get_logger()
        self.http = HttpClient(options)
        netloc = urlparse(url).netloc
        self.expUrl = "https://" + netloc + ".example.org/" + netloc  # an origin the target should NOT trust
        self.header = self.http.headers(extra={'Origin': self.expUrl})
        self.res = {}
        self.flag = 0

    def testStart(self):
        try:
            response = self.http.get(self.url, headers=self.header, allow_redirects=False)
        except Exception as e:
            self.log.debug("CORS probe failed: %s" % e)
            return
        self.res = response.headers
        allow_origin = self.res.get('Access-Control-Allow-Origin', '')
        allow_creds = self.res.get('Access-Control-Allow-Credentials', '')
        if 'example.org' in allow_origin and allow_creds == 'true':
            self.flag = 1
