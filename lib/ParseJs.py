# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import re
import warnings
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from lib.Database import DatabaseType, host_dir
from lib.DownloadJs import DownloadJs
from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient
from lib.common.utils import Utils

# ``document.write('<script src="x.js?v=1">')`` inside an inline script; the old ``src="(.*?)\.js`` happily
# swallowed everything up to the next ".js" in the code, e.g. a "cdn" variable name -> the host "cdn.js"
SCRIPT_SRC_RE = re.compile(r'src=\\?["\']([^"\'\s<>\\]+?\.js)(?:\?[^"\'\s<>\\]*)?\\?["\']')


def page_base_url(url):
    """Directory URL that relative ``src`` values are resolved against.

    A path without trailing slash is treated as a folder (many sites redirect
    ``/app`` to ``/app/``) unless it clearly names an html file.
    """
    res = urlparse(url)
    if res.path == "":
        return res.scheme + "://" + res.netloc + "/"
    base = res.scheme + "://" + res.netloc + res.path
    if not res.path.endswith("/"):
        if res.path.endswith(("htm", "html")):
            base = base.rsplit("/", 1)[0] + "/"
        else:
            base += "/"
    return base


def resolve_js_urls(page_url, js_paths):
    """Turn the raw ``src`` / ``href`` values of a page into absolute URLs (order kept, no duplicates)."""
    base = page_base_url(page_url)
    result = {}
    for path in js_paths:
        path = path.strip()
        if not path or path.startswith(("data:", "javascript:", "blob:", "#")):
            continue
        result[urljoin(base, path)] = None
    return list(result)


class ParseJs():  # 获取js进行提取

    def __init__(self, projectTag, url, options):
        warnings.filterwarnings('ignore')  # 不显示警告
        self.url = url
        self.jsPaths = []
        self.jsRealPaths = []
        self.jsPathList = []
        self.html = ""
        self.projectTag = projectTag
        self.options = options
        self.http = HttpClient(options, fixed_ua=True)
        self.db = DatabaseType(self.projectTag)
        self.db.createProjectDatabase(self.url, 2 if options.type == "adv" else 1, "0")
        self.log = creatLog().get_logger()

    @property
    def domain(self):
        return host_dir(urlparse(self.url).netloc)

    def requestUrl(self):
        self.log.info(Utils().tellTime() + Utils().getMyWord("{target_url}") + self.url)
        self.log.info(Utils().tellTime() + Utils().getMyWord("{pares_js}"))
        demo = self.http.get(self.url, headers=self.http.headers(), timeout=15).text
        demo = demo.replace("<!--", "").replace("-->", "")  # 删去html注释
        self.html = demo
        soup = BeautifulSoup(demo, "html.parser")
        for item in soup.find_all("script"):
            src = item.get("src")
            if src:  # 处理src空情况
                self.jsPaths.append(src)
        for item in soup.find_all("link"):  # 防止使用link标签情况
            href = item.get("href")
            if href and urlparse(href).path.endswith((".js", ".mjs")):  # 防止提取css
                self.jsPaths.append(href)
        try:
            self.jsPaths.extend(self.scriptCrawling(demo, soup))
            self.log.debug("scriptCrawling模块正常")
        except Exception as e:
            self.log.error("[Err] %s" % e)
        try:
            self.dealJs(self.jsPaths)
            self.log.debug("dealjs函数正常")
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def dealJs(self, js_paths):  # 生成js绝对路径
        self.jsRealPaths = resolve_js_urls(self.url, js_paths)
        self.log.info(Utils().tellTime() + Utils().getMyWord("{pares_js_fini_1}") + str(len(self.jsRealPaths)) + Utils().getMyWord("{pares_js_fini_2}"))
        DownloadJs(self.jsRealPaths, self.options).downloadJs(self.projectTag, self.domain, 0)
        extJS = self.options.js
        if extJS:
            extJSs = resolve_js_urls(self.url, extJS.split(','))
            DownloadJs(extJSs, self.options).downloadJs(self.projectTag, self.domain, 0)

    def scriptCrawling(self, demo, soup=None):  # 处理动态生成的js内容及html内的script
        soup = soup or BeautifulSoup(demo, "html.parser")
        inline = []
        for item in soup.find_all("script"):
            content = item.string
            if not content:
                continue
            inline.append(content)
            for src in SCRIPT_SRC_RE.findall(content):  # document.write('<script src="x.js">')
                self.jsPathList.append(src)
        if inline:
            DownloadJs(self.jsRealPaths, self.options).creatInsideJs(
                self.projectTag, self.domain, "\n".join(inline), self.url)
        return self.jsPathList

    def parseJsStart(self):
        self.requestUrl()
