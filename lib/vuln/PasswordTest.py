# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Weak-login check: try a small username/password dictionary against every login-looking API.

An API is a candidate when its last path segment is one of ``[vuln] passwordtest_list``
(login, signin, ...) and its extracted parameters contain both a username-looking field
(``passworduser_list``) and a password-looking one (``passwordpass_list``). Every
username x password pair is sent and a response is a finding when it contains one of the
``[vulnTest] login`` success phrases.
"""

import itertools
import json

from lib.common import paths, readConfig
from lib.common.CreatLog import creatLog
from lib.Database import DatabaseType
from lib.getApiText import ApiText
from lib.PostDataText import PostsDataText


def load_dict(name):
    with open(paths.resource("doc", "dict", name), "r", encoding="utf-8", errors="ignore") as f:
        return [line.strip() for line in f if line.strip()]


def pick_field(entries, candidates):
    """First entry whose name is one of ``candidates`` (in the config's priority order)."""
    names = {e["name"] for e in entries}
    for candidate in candidates:
        if candidate in names:
            return candidate
    return None


def credential_pairs(usernames, passwords):
    return list(itertools.product(usernames, passwords))


class PasswordTest():

    def __init__(self, projectTag):
        self.projectTag = projectTag
        reader = readConfig.ReadConfig()
        self.passwordtest_list = set(reader.getList('vuln', 'passwordtest_list'))
        self.passworduser_list = reader.getList('vuln', 'passworduser_list')
        self.passwordpass_list = reader.getList('vuln', 'passwordpass_list')
        self.login_markers = readConfig.ReadConfig().getList('vulnTest', 'login')
        self.log = creatLog().get_logger()
        self.usernames = load_dict("username.dic")
        self.passwords = load_dict("password.dic")
        self.candidates = []  # [(api, entries, username_field, password_field)] found by passwordTest()

    def passwordTest(self):
        """Finds the candidate login APIs (does not send any request yet)."""
        db = DatabaseType(self.projectTag)
        for api in db.liveApis():
            if api["name"] not in self.passwordtest_list or not api["option"]:
                continue
            try:
                option = json.loads(api["option"])
                entries = option.get(option.get("type"), [])
            except (ValueError, KeyError) as e:
                self.log.error("[Err] %s" % e)
                continue
            if not entries:
                continue
            username_field = pick_field(entries, self.passworduser_list)
            password_field = pick_field(entries, self.passwordpass_list)
            if username_field and password_field:
                self.candidates.append((api, entries, option["type"], username_field, password_field))

    def _payload(self, entries, name, value):
        return [(e["name"], value if e["name"] == name else e["default"]) for e in entries]

    def _record(self, api, request_text, response_text):
        try:
            DatabaseType(self.projectTag).insertWeakPassInfoIntoDB(
                api["id"], api["from_js"], str(request_text), str(response_text))
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def vulntestStart(self, options):
        """Sends the dictionary against every candidate found by ``passwordTest()``."""
        for api, entries, method, username_field, password_field in self.candidates:
            pairs = credential_pairs(self.usernames, self.passwords)
            try:
                if method == "post":
                    datas, jsondatas = [], []
                    for user, passwd in pairs:
                        payload = self._payload(entries, username_field, user)
                        payload = [(k, passwd if k == password_field else v) for k, v in payload]
                        datas.append("&".join("%s=%s" % kv for kv in payload))
                        jsondatas.append(dict(payload))
                    res = PostsDataText(api["path"], options).run(datas, jsondatas)
                else:
                    urls = []
                    for user, passwd in pairs:
                        payload = self._payload(entries, username_field, user)
                        payload = [(k, passwd if k == password_field else v) for k, v in payload]
                        urls.append(api["path"] + "?" + "&".join("%s=%s" % kv for kv in payload))
                    res = ApiText(urls, options).run()
                for request_text, response_text in res.items():
                    if any(marker in str(response_text) for marker in self.login_markers):
                        self._record(api, request_text, response_text)
            except Exception as e:
                self.log.error("[Err] %s" % e)
