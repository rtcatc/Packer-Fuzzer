# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Horizontal privilege escalation (BAC/IDOR): does a numeric id parameter return different
data for different ids, with no apparent per-id access check?

For every live API with a numeric-looking parameter, ids 1..5 are tried while every other
parameter is kept at its extracted default. If the five responses fall into at least three
distinct lengths (i.e. the server is not just returning the same "not found"/"forbidden"
page for every id), one differing response and one representative baseline response are
stored side by side for the report.
"""

import json
from collections import Counter

from lib.Database import DatabaseType
from lib.common.CreatLog import creatLog
from lib.getApiText import ApiText
from lib.PostDataText import PostsDataText

ID_PROBE_VALUES = range(1, 6)
MIN_DISTINCT_LENGTHS = 3  # fewer than this and the responses are probably all the same error page


def pick_representative(responses):
    """``responses``: ``{request: text}``.  ``((odd request, text), (common request, text))`` or ``None``."""
    if len(responses) < 2:
        return None
    lengths = {req: len(text) for req, text in responses.items()}
    if len(set(lengths.values())) < MIN_DISTINCT_LENGTHS:
        return None
    baseline_len = Counter(lengths.values()).most_common(1)[0][0]
    baseline = next((req for req, l in lengths.items() if l == baseline_len), None)
    outlier = next((req for req, l in lengths.items() if l != baseline_len), None)
    if baseline is None or outlier is None:
        return None
    return (outlier, responses[outlier]), (baseline, responses[baseline])


class BacTest():

    def __init__(self, projectTag, options):
        self.projectTag = projectTag
        self.options = options
        self.log = creatLog().get_logger()

    def bacTest(self):
        db = DatabaseType(self.projectTag)
        for api in db.liveApis():
            if not api["option"]:
                continue
            try:
                option = json.loads(api["option"])
                entries = option.get(option.get("type"), [])
            except (ValueError, KeyError) as e:
                self.log.error("[Err] %s" % e)
                continue
            target = next((e["name"] for e in entries if str(e.get("default", "")).isdigit()), None)
            if target:
                try:
                    self.startTest(api, entries, option["type"], target)
                except Exception as e:
                    self.log.error("[Err] %s" % e)

    def _payload(self, entries, name, value):
        return [(e["name"], str(value) if e["name"] == name else e["default"]) for e in entries]

    def _record(self, api, representative):
        (outlier_req, outlier_text), (baseline_req, baseline_text) = representative
        try:
            DatabaseType(self.projectTag).insertBacInfoIntoDB(
                api["id"], api["from_js"],
                str(outlier_req) + "§§§" + str(baseline_req),
                str(outlier_text) + "§§§" + str(baseline_text))
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def startTest(self, api, entries, method, name):
        path = api["path"]
        if method == "get":
            domain = path.split("?")[0]
            urls = [domain + "?" + "&".join("%s=%s" % kv for kv in self._payload(entries, name, value))
                    for value in ID_PROBE_VALUES]
            representative = pick_representative(ApiText(urls, self.options).run())
        elif method == "post":
            datas, jsondatas = [], []
            for value in ID_PROBE_VALUES:
                payload = self._payload(entries, name, value)
                datas.append("&".join("%s=%s" % kv for kv in payload))
                jsondatas.append(dict(payload))
            representative = pick_representative(PostsDataText(path, self.options).run(datas, jsondatas))
        else:
            return
        if representative:
            self._record(api, representative)
