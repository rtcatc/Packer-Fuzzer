#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient, map_parallel


class ApiText(object):
    """GET every URL and return ``{url: response text}`` (unreachable URLs are left out)."""

    def __init__(self, urls, options):
        self.log = creatLog().get_logger()
        self.urls = list(urls)
        self.options = options
        self.http = HttpClient(options)
        self.res = {}

    def check(self, url):
        try:
            self.res[url] = self.http.get(url, headers=self.http.form_headers()).text
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def run(self):
        map_parallel(self.check, self.urls, log=self.log)
        return self.res
