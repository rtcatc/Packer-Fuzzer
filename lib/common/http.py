#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""One HTTP client for the whole scanner.

Before this module existed every scanning module carried its own copy of the
User-Agent list, the header building and the ``if sslFlag == 1`` branching, created
a brand new ``requests.Session`` per request (no connection reuse), and sometimes
sent the very same request twice just to read ``.text`` and ``.status_code``.
"""

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
import urllib3
from requests.adapters import HTTPAdapter

urllib3.disable_warnings()  # 禁止跳出来对warning

DEFAULT_TIMEOUT = 6
DEFAULT_ACCEPT = 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
FORM = 'application/x-www-form-urlencoded'

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 6.1; WOW64; rv:34.0) Gecko/20100101 Firefox/34.0",
    "Mozilla/4.0 (compatible; MSIE 6.0; Windows NT 5.1; en) Opera 9.50",
    "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/534.57.2 (KHTML, like Gecko) Version/5.1.7 Safari/534.57.2",
    "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/39.0.2171.71 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.11 (KHTML, like Gecko) Chrome/23.0.1271.64 Safari/537.11",
    "Mozilla/5.0 (Windows; U; Windows NT 6.1; en-US) AppleWebKit/534.16 (KHTML, like Gecko) Chrome/10.0.648.133 Safari/534.16",
    "Mozilla/5.0 (Windows NT 6.1; WOW64; Trident/7.0; rv:11.0) like Gecko",
    "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/536.11 (KHTML, like Gecko) Chrome/20.0.1132.11 TaoBrowser/2.0 Safari/536.11",
    "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Maxthon/4.4.3.4000 Chrome/30.0.1599.101 Safari/537.36",
    "Mozilla/4.0 (compatible; MSIE 7.0; Windows NT 5.1; Trident/4.0; SV1; QQDownload 732; .NET4.0C; .NET4.0E; SE 2.X MetaSr 1.0)",
    "Mozilla/4.0 (compatible; MSIE 6.0; Windows NT 5.1; SV1; QQDownload 732; .NET4.0C; .NET4.0E; LBBROWSER)",
    "Mozilla/5.0 (Windows; U; Windows NT 6.1; en-us) AppleWebKit/534.50 (KHTML, like Gecko) Version/5.1 Safari/534.50",
    "Mozilla/5.0 (compatible; MSIE 9.0; Windows NT 6.1; Trident/5.0",
    "Opera/9.80 (Windows NT 6.1; U; en) Presto/2.8.131 Version/11.11",
    "Mozilla/4.0 (compatible; MSIE 7.0; Windows NT 5.1; TencentTraveler 4.0)",
]
FIXED_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:78.0) Gecko/20100101 Firefox/78.0"

DEFAULT_HEAD = 'Cache-Control:no-cache'


def parse_head(head):
    """``"Name: value"`` -> ``("Name", "value")``.

    The old ``head.split(':')[1]`` silently cut values containing a colon
    (``Referer:https://a.b/``) and crashed on a value without one.
    """
    name, sep, value = (head or DEFAULT_HEAD).partition(':')
    name = name.strip()
    if not sep or not name:
        return None
    return name, value.strip()


def user_setting(name):
    """A pacing value (``threads`` / ``timeout`` / ``delay``): the command line, else ``[scan]`` of config.ini, else ``None``
    (the module's own default)."""
    from lib.common.cmdline import peek_options
    options = peek_options()
    value = getattr(options, name, None) if options is not None else None
    if value is None:
        try:
            from lib.common.readConfig import ReadConfig
            value = float(ReadConfig().getOptional("scan", name, 0) or 0)
        except (TypeError, ValueError):
            value = 0
    return value if value else None


def cap_workers(requested):
    """Concurrency of one pool: the module's own number, never more than ``--threads`` (issues #27, #61: targets that
    rate limit answer nothing to twenty parallel requests)."""
    limit = user_setting("threads")
    return max(1, min(requested, int(limit))) if limit else requested


class HttpClient(object):
    """Thin wrapper over ``requests`` that applies the user's global options."""

    def __init__(self, options, timeout=DEFAULT_TIMEOUT, fixed_ua=False):
        self.options = options
        self.timeout = timeout
        self.fixed_ua = fixed_ua
        proxy = getattr(options, "proxy", None)
        # explicit ``None`` means "no proxy"; this deliberately ignores HTTP(S)_PROXY from the environment
        self.proxies = {'http': proxy, 'https': proxy}
        self.verify = int(getattr(options, "ssl_flag", 0) or 0) != 1
        self._extra = parse_head(getattr(options, "head", None))
        self._local = threading.local()

    # -- headers -----------------------------------------------------------
    def headers(self, content_type=None, accept=DEFAULT_ACCEPT, extra=None):
        headers = {'User-Agent': FIXED_UA if self.fixed_ua else random.choice(USER_AGENTS)}
        if content_type:
            headers['Content-Type'] = content_type
        if accept:
            headers['Accept'] = accept
        cookie = getattr(self.options, "cookie", None)
        if cookie:
            headers['Cookie'] = cookie
        for name, value in getattr(self.options, "extra_headers", None) or ():  # --request-file
            headers[name] = value
        if self._extra:
            headers[self._extra[0]] = self._extra[1]
        if extra:
            headers.update(extra)
        return headers

    def form_headers(self, extra=None):
        """Headers for API probing: honours ``--ct`` and defaults to a form post."""
        return self.headers(getattr(self.options, "contenttype", None) or FORM, extra=extra)

    # -- requests ----------------------------------------------------------
    def session(self):
        """A pooled session per thread (sessions are not meant to be shared blindly)."""
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            adapter = HTTPAdapter(pool_connections=32, pool_maxsize=32)
            s.mount("http://", adapter)
            s.mount("https://", adapter)
            self._local.session = s
        return s

    def request(self, method, url, headers=None, timeout=None, **kwargs):
        kwargs.setdefault("proxies", self.proxies)
        kwargs.setdefault("verify", self.verify)
        delay = user_setting("delay")
        if delay:
            time.sleep(float(delay))  # --delay: pause before every request of every worker
        return self.session().request(
            method, url,
            headers=self.headers() if headers is None else headers,
            timeout=user_setting("timeout") or timeout or self.timeout,  # --timeout beats the defaults of the modules
            **kwargs)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def head(self, url, **kwargs):
        kwargs.setdefault("allow_redirects", False)
        return self.request("HEAD", url, **kwargs)


def map_parallel(func, items, workers=20, log=None):
    """Run ``func(item)`` for every item on a thread pool and return the results in order.

    The original code submitted the tasks and only ``wait()``ed for them, so an exception
    inside a worker was thrown away silently.  Here every future is inspected: a failing
    item is logged and yields ``None`` instead of aborting (or silently vanishing from) the run.
    """
    items = list(items)
    if not items:
        return []
    results = []
    with ThreadPoolExecutor(max_workers=min(cap_workers(workers), len(items))) as pool:
        futures = [pool.submit(func, item) for item in items]
        for item, future in zip(items, futures):
            try:
                results.append(future.result())
            except Exception as e:  # noqa: BLE001 - a single bad target must not stop the scan
                if log is not None:
                    log.error("[Err] %s: %s" % (item, e))
                results.append(None)
    return results
