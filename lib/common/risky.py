#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Which APIs look like they destroy data?  (issue #41)

A JavaScript file can name ``/comment/delete`` or ``/product/delProductLine``; if such an API happens to lack
authentication, *probing* it (the unauthorised access check, the weak password or SQL tests ...) deletes real data.
These APIs are therefore still extracted and their parameters parsed, but by default nothing is sent to them: they
are listed in the report so the user can test them by hand.  ``--unsafe`` switches the protection off.

The rule leans towards over-reporting (the issue asks for exactly that): a false alarm only means one request less.
"""
import re

TOKEN = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
EXACT = {"del", "rm", "drop", "delete", "remove", "destroy", "truncate", "purge", "wipe", "erase", "clear", "dele"}
COMPOUND = ("delete", "remove", "destroy", "truncate", "purge", "wipe", "erase")   # batchdelete, userremove, ...
HARMLESS = re.compile(r"drop[-_ ]?(?:down|box|zone)|clearance|remover[-_ ]?list", re.I)


def tokens(segment):
    segment = HARMLESS.sub("", segment)
    return [t.lower() for t in TOKEN.findall(segment)]


def configured():
    """``(protection on?, extra words)`` from ``[scan]`` of config.ini."""
    from lib.common.readConfig import ReadConfig
    reader = ReadConfig()
    on = str(reader.getOptional("scan", "destructive_protection", "on")).strip().lower() not in ("off", "0", "no", "false")
    words = {w.strip().lower() for w in str(reader.getOptional("scan", "destructive_words", "") or "").split(",") if w.strip()}
    return on, words


def is_destructive(path, extra_words=None):
    """True when one of the last two path segments names a deleting operation."""
    if extra_words is None:
        extra_words = configured()[1]
    segments = [s for s in re.split(r"/", path.split("?")[0].split("#")[0]) if s and not s.isdigit()]
    for segment in segments[-2:]:
        for token in tokens(segment):
            if token in EXACT or token in extra_words or (len(token) > 6 and token.endswith(COMPOUND)) or token.startswith(("delete", "remove")):
                return True
    return False
