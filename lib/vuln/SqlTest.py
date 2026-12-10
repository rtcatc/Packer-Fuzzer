# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""SQL injection probing: error-based, boolean-based and time-based, against a numeric parameter.

For every live API with a numeric-looking parameter, three checks run in turn (stopping at
the first that fires):

* error based - append ``'"`` to the parameter and look for a database error signature;
* boolean based - compare the response length for ``AND 1=1`` / ``AND 1=2`` / the plain default;
* time based - compare the response time for ``AND SLEEP(n)`` against an un-injected baseline.

Every attempt keeps the other parameters at their extracted defaults, and a JSON body is
retried whenever the form-encoded one is rejected with 415/401 (a single request per
attempt; the original code sent the same request twice - once for ``.text``, once for
``.status_code`` - and compared the status code to a string, so that retry never ran).
"""

import json

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient
from lib.Database import DatabaseType

ERROR_SIGNATURES = (  # 有待改进: a short, generic list - room for more signatures later
    "You have an error in your SQL syntax", "Oracle Text error", "Microsoft SQL Server")
ERROR_SUFFIX = "'\""
BOOL_TRUE_SUFFIX = " and 1=1"
BOOL_FALSE_SUFFIX = " and 1=2"
SLEEP_SECONDS = 6
TIME_PAYLOAD_SUFFIX = " and sleep(%d)" % SLEEP_SECONDS
TIME_TIMEOUT = SLEEP_SECONDS + 10           # must outlast the injected sleep
BASELINE_MAX_SECONDS = 2.0                  # the un-injected request should be fast
INJECTED_MIN_SECONDS = SLEEP_SECONDS - 1.0  # ... and the injected one should be clearly slower
RETRY_CODES = (401, 415)


def payload(entries, name, make_value):
    """``[(param name, value)]`` with ``name``'s default run through ``make_value``."""
    return [(e["name"], make_value(e["default"]) if e["name"] == name else e["default"]) for e in entries]


def as_form(pairs):
    return "&".join("%s=%s" % kv for kv in pairs)


class SqlTest():

    def __init__(self, projectTag, options):
        self.projectTag = projectTag
        self.options = options
        self.log = creatLog().get_logger()
        self.http = HttpClient(options, timeout=10)
        self.path = ""
        self.api_id = None
        self.from_js = None

    # ------------------------------------------------------------- discovery
    def sqlTest(self):
        db = DatabaseType(self.projectTag)
        for api in db.liveApis():
            if not api["option"]:
                continue
            try:
                option = json.loads(api["option"])
                entries = option.get(option.get("type"), [])
            except (ValueError, AttributeError) as e:
                self.log.error("[Err] %s" % e)
                continue
            target = next((e["name"] for e in entries if str(e.get("default", "")).isdigit()), None)
            if target:
                try:
                    self.startTest(api, entries, option["type"], target)
                except Exception as e:
                    self.log.error("[Err] %s" % e)

    def startTest(self, api, entries, method, name):
        self.api_id, self.from_js = api["id"], api["from_js"]
        self.path = api["path"]
        if self.errorSQLInjection(entries, method, name):
            return
        if self.boolenSQLInjection(entries, method, name):
            return
        self.timeSQLInjction(entries, method, name)

    def _record(self, request_text, response_text):
        try:
            DatabaseType(self.projectTag).insertSQLInfoIntoDB(self.api_id, self.from_js, request_text, response_text)
        except Exception as e:
            self.log.error("[Err] %s" % e)

    # -------------------------------------------------------------- requests
    def _get(self, pairs, timeout=None):
        url = self.path + "?" + as_form(pairs)
        resp = self.http.get(url, headers=self.http.form_headers(), timeout=timeout)
        return url, resp

    def _post(self, pairs, timeout=None):
        """POST ``pairs`` form-encoded and retry as JSON on 401/415.

        Returns ``(request text, response)``, or ``None`` when neither encoding was accepted.
        """
        form = as_form(pairs)
        resp = self.http.post(self.path, headers=self.http.form_headers(), data=form, timeout=timeout)
        if resp.status_code not in RETRY_CODES:
            return form, resp
        body = json.dumps(dict(pairs))
        resp = self.http.post(self.path, headers=self.http.headers('application/json'),
                              data=body, timeout=timeout, allow_redirects=False)
        if resp.status_code in RETRY_CODES:
            return None
        return body, resp

    def _send(self, method, pairs, timeout=None):
        return self._get(pairs, timeout) if method == "get" else self._post(pairs, timeout)

    # ----------------------------------------------------------- error based
    def errorSQLInjection(self, entries, method, name):
        try:
            sent = self._send(method, payload(entries, name, lambda v: v + ERROR_SUFFIX))
            if sent is not None and any(sig in sent[1].text for sig in ERROR_SIGNATURES):
                self._record(sent[0], sent[1].text)
                return True
        except Exception as e:
            self.log.error("[Err] %s" % e)
        return False

    # --------------------------------------------------------- boolean based
    def boolenSQLInjection(self, entries, method, name):
        try:
            true_sent = self._send(method, payload(entries, name, lambda v: v + BOOL_TRUE_SUFFIX))
            false_sent = self._send(method, payload(entries, name, lambda v: v + BOOL_FALSE_SUFFIX))
            default_sent = self._send(method, [(e["name"], e["default"]) for e in entries])
            if not (true_sent and false_sent and default_sent):
                return False
            true_len, false_len, default_len = (len(s[1].text) for s in (true_sent, false_sent, default_sent))
            if true_len == default_len and false_len != default_len:
                self._record(default_sent[0], true_sent[1].text)
                return True
        except Exception as e:
            self.log.error("[Err] %s" % e)
        return False

    # ------------------------------------------------------------ time based
    def timeSQLInjction(self, entries, method, name):
        try:
            baseline = self.http.get(self.path, headers=self.http.form_headers())
            if baseline.elapsed.total_seconds() >= BASELINE_MAX_SECONDS:
                return False  # already slow: a slow injected answer would prove nothing
            sent = self._send(method, payload(entries, name, lambda v: v + TIME_PAYLOAD_SUFFIX), TIME_TIMEOUT)
            if sent is not None and sent[1].elapsed.total_seconds() >= INJECTED_MIN_SECONDS:
                self._record(sent[0], sent[1].text)
                return True
        except Exception as e:
            self.log.error("[Err] %s" % e)
        return False
