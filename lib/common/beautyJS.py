# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os

from lib.Database import DatabaseType


class BeautyJs():
    """Puts minified JS on several lines so the downloaded files can be read by a human."""

    def __init__(self, projectTag):
        self.projectTag = projectTag

    @staticmethod
    def beautify(text):
        """Line breaks after ``;``, ``{`` and ``}`` with tab indentation.

        Quote aware: braces and semicolons inside string literals are left alone
        (the previous version split strings such as ``"a;b"`` and ``"{x}"`` in half).
        """
        out = []
        indent = 0
        quote = None
        i = 0
        n = len(text)
        while i < n:
            c = text[i]
            out.append(c)
            if quote:
                if c == "\\" and i + 1 < n:
                    i += 1
                    out.append(text[i])
                elif c == quote:
                    quote = None
            elif c in "\"'`":
                quote = c
            elif c == "{":
                indent += 1
                out.append("\n" + "\t" * indent)
            elif c == "}":
                indent = max(0, indent - 1)
                out.append("\n" + "\t" * indent)
            elif c == ";":
                out.append("\n" + "\t" * indent)
            i += 1
        return "".join(out)

    def beauty_js(self, filePath):
        with open(filePath, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
        tmp = filePath + ".tmp"
        with open(tmp, "w", encoding="utf-8", errors="ignore") as f:
            f.write(self.beautify(text))
        os.replace(tmp, filePath)  # never leave a half written JS file behind

    def rewrite_js(self):
        for filePath in DatabaseType(self.projectTag).projectFiles():
            self.beauty_js(filePath)
