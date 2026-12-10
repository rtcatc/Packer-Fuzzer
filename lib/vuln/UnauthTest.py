# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Unauthenticated access: does a live API answer without ever saying "please log in"?

For every API that answered (success 1/2) the stored response text is checked against two
word lists from config.ini: ``resultFilter`` (any hit means the response IS an auth
rejection, so the API is not a finding) and ``unauth_not_sure`` (a hit here means the
response looks like a generic error rather than real data, so the finding is marked
"not certain" - ``sure=2`` - instead of confirmed - ``sure=1``).
"""

from lib.common import readConfig
from lib.common.CreatLog import creatLog
from lib.Database import DatabaseType


class UnAuthTest():

    def __init__(self, projectTag):
        self.projectTag = projectTag
        self.api_UnAuth_result = []
        self.resultFilters = readConfig.ReadConfig().getList('vulnTest', 'resultFilter')
        self.unauth_not_sure = readConfig.ReadConfig().getList('vulnTest', 'unauth_not_sure')
        self.log = creatLog().get_logger()

    def apiUnAuthTest(self):
        db = DatabaseType(self.projectTag)
        for api in db.liveApis():
            result = api["result"]
            if not result:  # no response body stored (e.g. page filtered out) -> nothing to judge
                continue
            if any(word in result for word in self.resultFilters):  # looks like an auth rejection
                continue
            self.api_UnAuth_result.append(result)
            sure = 2 if any(word in result for word in self.unauth_not_sure) else 1
            try:
                db.addVuln('unAuth', api["id"], api["from_js"], response_b=result, sure=sure)
            except Exception as e:
                self.log.error("[Err] %s" % e)
