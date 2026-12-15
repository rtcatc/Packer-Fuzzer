# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os
import re
import warnings
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from lib.Database import DatabaseType
from lib.common import readConfig
from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient, cap_workers
from lib.common.utils import Utils

DOWNLOAD_WORKERS = 8
DOWNLOAD_TIMEOUT = 20
INLINE_NAME = "inline-scripts.html.js"


def safe_filename(name):
    """File name that is legal on every OS (URLs may contain ``:``, ``*`` ...)."""
    name = re.sub(r'[^\w.\-]', '_', name)[:100].strip(".")
    return name or "index.js"


def is_html_page(response):
    """A 200 answer that is really an HTML page (SPA fallback for a missing script)."""
    ctype = response.headers.get("Content-Type", "").lower()
    return "text/html" in ctype and response.content.lstrip()[:1] == b"<"


class DownloadJs():

    def __init__(self, jsRealPaths, options):
        # 传入的js文件的路径
        warnings.filterwarnings('ignore')
        self.jsRealPaths = list(jsRealPaths)
        config = readConfig.ReadConfig()
        self.blacklist_domains = [d.lower() for d in config.getList('blacklist', 'domain')]
        self.blacklistFilenames = [f.lower() for f in config.getList('blacklist', 'filename')]
        self.options = options
        self.http = HttpClient(options, timeout=DOWNLOAD_TIMEOUT)
        self.log = creatLog().get_logger()

    def isBlacklisted(self, url):
        domain = urlparse(url).netloc.lower()
        filename = Utils().getFilename(url).lower()
        return (any(d in domain for d in self.blacklist_domains) or
                any(f in filename for f in self.blacklistFilenames))

    def jsBlacklist(self):
        return [url for url in self.jsRealPaths if not self.isBlacklisted(url)]

    def _fetch(self, url):
        """Download one script; ``None`` when it is missing, not a script or the request failed."""
        try:
            response = self.http.get(url, headers=self.http.headers(content_type=None))
        except Exception as e:
            self.log.error("[Err] %s" % e)
            return None
        if not response.ok or is_html_page(response):
            self.log.debug("skip %s (HTTP %s)" % (url, response.status_code))
            return None
        return response.content

    def _store(self, db, tag, url, data, spiltId):
        jsFilename = safe_filename(Utils().getFilename(url))
        local = Utils().creatTag(6) + "." + jsFilename
        with open(os.path.join(db.getPathfromDB(), local), "wb") as js_file:
            js_file.write(data)
        db.addJsFile(Utils().getFilename(url) or jsFilename, url, local,
                     spilt=spiltId or None, success=1)
        return local

    def downloadJs(self, tag, host, spiltId):  # 下载js文件
        """Download every URL that is not stored yet.  ``host`` is kept for compatibility."""
        return self.downloadAlternatives([[url] for url in self.jsBlacklist()], tag, spiltId)

    def downloadAlternatives(self, groups, tag, spiltId):
        """Each group lists URLs of the *same* script; the first one that answers wins."""
        db = DatabaseType(tag)
        todo = []
        seen = set()
        for group in groups:
            group = [u for u in dict.fromkeys(group) if not self.isBlacklisted(u)]
            if not group or any(u in seen for u in group):
                continue
            seen.update(group)
            known = next((u for u in group if db.jsFileKnown(u)), None)
            if known:
                self.log.info(Utils().tellTime() + Utils().getMyWord("{have_it}") + Utils().getFilename(known))
                continue
            todo.append(group)

        def fetch_group(group):
            for url in group:
                data = self._fetch(url)
                if data is not None:
                    return url, data
            return group[0], None

        stored = []
        with ThreadPoolExecutor(max_workers=cap_workers(DOWNLOAD_WORKERS)) as pool:
            for url, data in pool.map(fetch_group, todo):  # results come back in input order
                self.log.info(Utils().tellTime() + Utils().getMyWord("{downloading}") + Utils().getFilename(url))
                if data is None:
                    db.addJsFile(Utils().getFilename(url), url, "", spilt=spiltId or None)
                    continue
                stored.append(self._store(db, tag, url, data, spiltId))
        return stored

    def creatInsideJs(self, tag, host, scriptInside, url):  # 生成html的script的文件
        try:
            db = DatabaseType(tag)
            local = Utils().creatTag(6) + "." + INLINE_NAME
            self.log.info(Utils().tellTime() + Utils().getMyWord("{downloading}") + INLINE_NAME)
            with open(os.path.join(db.getPathfromDB(), local), "wb") as js_file:
                js_file.write(scriptInside.encode("utf-8", "replace"))
            db.addJsFile(INLINE_NAME, url, local, success=1)
        except Exception as e:
            self.log.error("[Err] %s" % e)
