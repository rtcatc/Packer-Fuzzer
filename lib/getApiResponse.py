#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient, map_parallel
from lib.common.utils import Utils

MISSING, GET_OK, NEED_POST = 0, 1, 2


def classify(status_code):
    """HTTP status of a GET probe -> ``api_tree.success`` value.

    404 -> 0 (not there), 405/401 -> 2 (exists, wants another method / credentials), else 1.
    """
    if status_code == 404:
        return MISSING
    if status_code in (405, 401):
        return NEED_POST
    return GET_OK


class ApiResponse(object):
    """Which of the collected API URLs exist?  ``run()`` returns ``{url: 0|1|2}``.

    The body of every answer that is not a 404 is kept in ``self.texts``, so the
    controller does not have to request the very same URLs a second time.
    """

    def __init__(self, urls, options):
        self.log = creatLog().get_logger()
        self.urls = list(urls)
        self.options = options
        self.http = HttpClient(options)
        self.res = {}
        self.texts = {}

    def check(self, url):
        try:
            response = self.http.get(url, headers=self.http.form_headers())
            code = response.status_code
        except Exception as e:
            self.log.error("[Err] %s" % e)
            return None
        self.res[url] = classify(code)
        if code != 404:
            self.texts[url] = response.text
        return code

    def run(self):
        self.log.info(Utils().tellTime() + Utils().getMyWord("{response_start}"))
        map_parallel(self.check, self.urls, log=self.log)
        return self.res
