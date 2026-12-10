#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Vulnerability statistics shared by every report format.

The Word report and the HTML report each carried their own copy of this block (and the
copies could drift apart); SQL injection findings were not counted by either of them.
"""

import time

from lib.Database import DatabaseType

HIGH, MEDIUM, LOW = "high", "medium", "low"
WEIGHTS = {HIGH: 6, MEDIUM: 2, LOW: 1}
RISK_STEPS = ((18, "{risk_h}"), (10, "{risk_m}"), (5, "{risk_l}"))  # score >= step -> language key
RISK_NONE = "{risk_n}"


def severity(vuln_type, sure):
    """Severity of one ``vuln`` row (``None`` for unknown types)."""
    if vuln_type in ("passWord", "upLoad", "SQL"):
        return HIGH
    if vuln_type in ("INFO", "BAC"):
        return MEDIUM
    if vuln_type == "unAuth":
        return MEDIUM if sure == 1 else LOW
    if vuln_type == "CORS":
        return LOW
    return None


def risk_key(score):
    for step, key in RISK_STEPS:
        if score >= step:
            return key
    return RISK_NONE


class VulnStats(object):

    def __init__(self, rows):
        self.by_type = {}
        self.count = {HIGH: 0, MEDIUM: 0, LOW: 0}
        for row in rows:
            self.by_type[row["type"]] = self.by_type.get(row["type"], 0) + 1
            level = severity(row["type"], row["sure"])
            if level:
                self.count[level] += 1

    @property
    def high(self):
        return self.count[HIGH]

    @property
    def medium(self):
        return self.count[MEDIUM]

    @property
    def low(self):
        return self.count[LOW]

    @property
    def total(self):
        return self.high + self.medium + self.low

    @property
    def score(self):
        return sum(WEIGHTS[level] * n for level, n in self.count.items())

    @property
    def risk(self):
        return risk_key(self.score)

    def as_list(self):
        """``[score, high, medium, low]`` - the shape the old ``vuln_judge()`` returned."""
        return [self.score, self.high, self.medium, self.low]


def vuln_stats(projectTag):
    return VulnStats(DatabaseType(projectTag).vulns())


def scan_seconds(projectTag, now=None):
    """Seconds between the start of the scan (stored in ``info``) and now."""
    started = DatabaseType(projectTag).getInfo("time")
    if started is None:
        return 0
    return max(0, int((now if now is not None else time.time()) - int(started)))


def format_duration(seconds):
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "%dh %dm %ds" % (hours, minutes, secs)
    if minutes:
        return "%dm %ds" % (minutes, secs)
    return "%ds" % secs
