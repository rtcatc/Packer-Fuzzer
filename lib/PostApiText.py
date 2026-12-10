#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient, map_parallel

# (content type, default body) tried in turn when the server answers 415/401 to the previous attempt
FALLBACK_BODIES = (
    ('application/json', '{"a": "1"}'),
    ('application/xml', '<a>1</a>'),
)
RETRY_CODES = (401, 415)


class PostApiText(object):
    """POST to every URL and return ``{url: response text}``.

    A form post is tried first; when the server rejects the content type (415) or
    answers 401, JSON and then XML bodies are tried.  Every attempt is ONE request
    (the original sent each request twice, once for the text and once for the status).
    """

    def __init__(self, urls, options):
        self.log = creatLog().get_logger()
        self.urls = list(urls)
        self.options = options
        self.http = HttpClient(options)
        self.res = {}

    def _post(self, url, content_type, default_body, allow_redirects=True):
        data = self.options.postdata if self.options.postdata is not None else default_body
        headers = self.http.headers(self.options.contenttype or content_type)
        return self.http.post(url, headers=headers, data=data, allow_redirects=allow_redirects)

    def check(self, url):
        try:
            response = self._post(url, 'application/x-www-form-urlencoded', 'a=1')
            code = response.status_code
            if code not in (404, 415):
                self.res[url] = response.text
            if code in RETRY_CODES:
                for content_type, body in FALLBACK_BODIES:
                    response = self._post(url, content_type, body, allow_redirects=False)
                    if response.status_code == 200:
                        self.res[url] = response.text
                        break
                    if response.status_code not in RETRY_CODES:
                        break
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def run(self):
        map_parallel(self.check, self.urls, log=self.log)
        return self.res
