#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

import json

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient, map_parallel

RETRY_CODES = (401, 415)


class PostsDataText(object):
    """POST every (form body, JSON body) combination to ONE url.

    ``run(datas, jsondatas)`` returns ``{str(json body): response text}``: the form body is
    sent first, and when the server wants JSON (415/401) the JSON body is sent instead.
    """

    def __init__(self, url, options):
        self.log = creatLog().get_logger()
        self.url = url
        self.options = options
        self.http = HttpClient(options)
        self.res = {}

    def _headers(self, content_type):
        return self.http.headers(self.options.contenttype or content_type)

    def check(self, data, jsondata):
        try:
            response = self.http.post(self.url, headers=self._headers('application/x-www-form-urlencoded'), data=data)
            code = response.status_code
            if code not in (404, 415):
                self.res[str(jsondata)] = response.text
            if code in RETRY_CODES:
                response = self.http.post(self.url, headers=self._headers('application/json'), data=jsondata,
                                          allow_redirects=False)
                if response.status_code == 200:
                    self.res[str(jsondata)] = response.text
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def run(self, datas, jsondatas):
        """``datas[i]`` (form) and ``jsondatas[i]`` (the same payload as a dict) describe ONE request."""
        if len(datas) != len(jsondatas):
            raise ValueError("datas and jsondatas must be parallel lists (%d != %d)" % (len(datas), len(jsondatas)))
        jobs = [(data, json.dumps(jsondata)) for data, jsondata in zip(datas, jsondatas)]
        map_parallel(lambda job: self.check(*job), jobs, log=self.log)
        return self.res
