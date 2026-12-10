# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import warnings

from lib.Database import DatabaseType
from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient


class CheckPacker():

    def __init__(self, projectTag, url, options, html=None):
        warnings.filterwarnings('ignore')  # 不显示警告
        self.fingerprint_html = ['<noscript', 'webpackJsonp', '<script id=\"__NEXT_DATA__', 'webpack-',
                                 '<style id=\"gatsby-inlined-css', '<div id=\"___gatsby',
                                 '<meta name=\"generator\" content=\"phoenix',
                                 '<meta name=\"generator\" content=\"Gatsby',
                                 '<meta name=\"generator\" content=\"Docusaurus']
        self.fingerprint_js = ['webpackJsonp', 'gulp']
        self.url = url
        self.projectTag = projectTag
        self.options = options
        self.html = html  # the page ParseJs already downloaded (saves a second request)
        self.http = HttpClient(options, fixed_ua=True)
        self.log = creatLog().get_logger()

    def checkJS(self):
        for filePath in DatabaseType(self.projectTag).projectFiles():
            with open(filePath, 'r', encoding='UTF-8', errors="ignore") as f:  # 防编码报错
                text = f.read()
            if any(i in text for i in self.fingerprint_js):
                return 1
        return 0

    def checkHTML(self):
        demo = self.html
        if demo is None:
            demo = self.http.get(self.url, headers=self.http.headers()).text
        return 1 if any(i in demo for i in self.fingerprint_html) else 0

    def checkStart(self):
        """1: a packer was recognised, 0: not recognised, 777: the check itself failed."""
        try:
            flag = self.checkHTML()
            if flag != 1:
                flag = self.checkJS()
        except Exception as e:
            self.log.debug("CheckPacker failed: %s" % e)
            flag = 777
        return flag
