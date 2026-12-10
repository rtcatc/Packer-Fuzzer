# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os
import threading
from configparser import ConfigParser

from lib.common import paths

_cache = {}
_lock = threading.Lock()


def _load(path):
    """Parse an ini file once per process (the files are static at run time)."""
    with _lock:
        parser = _cache.get(path)
        if parser is None:
            parser = ConfigParser(interpolation=None)
            parser.read(path, encoding="utf-8")
            _cache[path] = parser
        return parser


def clear_cache():
    with _lock:
        _cache.clear()


class ReadConfig(object):

    def __init__(self):
        self.path = paths.resource("config.ini")  # 配置文件地址
        self.langPath = paths.resource("doc", "lang.ini")  # 语言文件地址
        self.res = []

    def getValue(self, sections, key):
        value = _load(self.path)[sections][key]
        self.res.append(value)
        return self.res

    def getLang(self, sections, key):
        value = _load(self.langPath)[sections][key]
        self.res.append(value)
        return self.res

    def getList(self, sections, key, sep=","):
        """Comma separated config value -> list.

        Items are NOT stripped: a lone space is a legal blacklist entry.
        Only empty items (e.g. from a trailing comma) are dropped, because an empty
        string would match everything.
        """
        value = _load(self.path)[sections][key]
        return [item for item in value.split(sep) if item != ""]
