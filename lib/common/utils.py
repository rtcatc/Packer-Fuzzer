# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import hashlib
import locale
import os
import random
import shutil
import string
import time

from lib.common import paths, readConfig
from lib.common.cmdline import peek_options

_TAG_CHARS = string.ascii_letters + string.digits
_lang_cache = {}


def _system_language():
    """Two letter language code of the OS locale, ``en`` when unknown."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        value = os.environ.get(var)
        if value and value not in ("C", "POSIX"):
            return value[:2].lower()
    try:
        value = locale.getlocale()[0]
        if value:
            return value[:2].lower()
    except (ValueError, TypeError):
        pass
    return "en"


class Utils():

    def creatTag(self, num):  # 生成随机tag
        return ''.join(random.choices(_TAG_CHARS, k=num))

    def getFilename(self, url):
        return url.split('#')[0].split('?')[0].split('/')[-1]

    def creatSometing(self, choice, path):
        """choice 1: make the folder ``path``; choice 2: make the parent folder of file ``path``.

        Relative paths are resolved against the work directory (input always uses '/').
        Returns 0 already exists, 1 created, 2 failed.
        """
        parts = path.split('/')  # 输入统一用 /
        if choice == 2:
            parts = parts[:-1]
        target = paths.work(*parts)
        try:
            if os.path.isdir(target):
                return 0
            os.makedirs(target)
            return 1
        except OSError:
            return 2

    def getMiddleStr(self, content, startStr, endStr):  # 获取中间字符串通用函数
        startIndex = content.index(startStr) + len(startStr)
        endIndex = content.index(endStr, startIndex)
        return content[startIndex:endIndex]

    def _language(self):
        options = peek_options()
        lang = getattr(options, "language", None) if options is not None else None
        return (lang or _system_language()).lower()

    def getMyWord(self, someWord):
        lang = self._language()
        key = (lang, someWord)
        word = _lang_cache.get(key)
        if word is None:
            reader = readConfig.ReadConfig()
            for candidate in (lang, 'en'):  # 找不到就回退到英语
                try:
                    word = reader.getLang(candidate, someWord)[-1]
                    break
                except KeyError:
                    continue
            else:
                word = someWord
            _lang_cache[key] = word
        return word

    def tellTime(self):  # 时间输出
        return "[" + time.strftime('%H:%M:%S', time.localtime()) + "] "

    def getMD5(self, file_path):
        digest = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def copyPath(self, path, out):
        """Copy folder ``path`` to ``out/<folder name>``, only touching changed files."""
        target = os.path.join(out, os.path.basename(os.path.normpath(path)))
        for parent, dirnames, filenames in os.walk(path):
            rel = os.path.relpath(parent, path)
            dest_dir = target if rel == os.curdir else os.path.join(target, rel)
            os.makedirs(dest_dir, exist_ok=True)
            for name in filenames:
                src, dst = os.path.join(parent, name), os.path.join(dest_dir, name)
                if not os.path.isfile(dst) or self.getMD5(src) != self.getMD5(dst):
                    shutil.copy(src, dst)


def ask(prompt, default=""):
    """``input()`` that survives a missing terminal (a pipe, CI, a background job): the default is the answer.

    The questions of the interactive mode ended in an ``EOFError`` traceback when nobody could answer."""
    try:
        return input(prompt)
    except EOFError:
        return default
