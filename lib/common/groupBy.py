# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

from concurrent.futures import ThreadPoolExecutor

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient, cap_workers

BATCH = 20
WORKERS = 20


class GroupBy(object):
    """Which of the candidate script URLs really exist on the target?

    URLs are probed ``BATCH`` at a time in parallel.  Chunk ids are contiguous, so once
    a whole batch yields no hit the remaining candidates are skipped (this is what the
    original implementation intended - its ``check()`` call never worked, so no
    brute-forced chunk was ever found).
    """

    def __init__(self, urls, options):
        self.log = creatLog().get_logger()
        self.urls = list(urls)
        self.options = options
        self.http = HttpClient(options)
        self.res = []

    def exists(self, url):
        """A script exists when it answers 200 with something that is not an HTML page."""
        try:
            response = self.http.head(url)
            if response.status_code in (405, 501):  # HEAD not supported
                response = self.http.get(url, stream=True, allow_redirects=False)
                response.close()
            if response.status_code != 200:
                return False
            return "text/html" not in response.headers.get("Content-Type", "").lower()
        except Exception as e:
            self.log.debug("probe %s failed: %s" % (url, e))
            return False

    def start(self, early_stop=True):
        with ThreadPoolExecutor(max_workers=cap_workers(WORKERS)) as pool:
            for i in range(0, len(self.urls), BATCH):
                group = self.urls[i:i + BATCH]
                hits = [url for url, ok in zip(group, pool.map(self.exists, group)) if ok]
                self.res.extend(hits)
                if early_stop and not hits:
                    break
        return self.res
