# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import traceback

from lib.common.CreatLog import creatLog
from lib.common.utils import Utils
from lib.Database import DatabaseType
from lib.vuln.BacTest import BacTest
from lib.vuln.CorsTest import CorsTest
from lib.vuln.InfoTest import InfoTest
from lib.vuln.PasswordTest import PasswordTest
from lib.vuln.SqlTest import SqlTest
from lib.vuln.UnauthTest import UnAuthTest
from lib.vuln.UploadTest import UploadTest


class vulnTest():

    def __init__(self, projectTag, options):
        self.projectTag = projectTag
        self.options = options
        self.log = creatLog().get_logger()

    def _run(self, title, module, action):
        """Announce one module and run it; a crashing module never stops the ones after it."""
        self.log.info(Utils().tellTime() + Utils().getMyWord(title))
        try:
            action()
            self.log.debug("%s finished" % module)
        except Exception as e:  # noqa: BLE001 - the report must still be produced
            self.log.error("[Err] %s: %s" % (module, e))
            self.log.debug(traceback.format_exc())

    def testStart(self, url):
        """Checks of the default mode: unauthorised access, information leaks, CORS."""
        self._run("{unauth_test}", "UnAuthTest", lambda: UnAuthTest(self.projectTag).apiUnAuthTest())
        self._run("{info_test}", "InfoTest", lambda: InfoTest(self.projectTag).startInfoTest())

        def cors():
            test = CorsTest(url, self.options)
            test.testStart()
            if test.flag == 1:
                DatabaseType(self.projectTag).insertCorsInfoIntoDB(test.header, test.res)

        self._run("{cors_test}", "CorsTest", cors)

    def advtestStart(self, options):
        """Checks that only run in the advanced mode (they send parameters to the discovered APIs)."""
        def password():
            test = PasswordTest(self.projectTag)
            test.passwordTest()
            test.vulntestStart(options)

        self._run("{password_test}", "PasswordTest", password)
        self._run("{bac_test}", "BacTest", lambda: BacTest(self.projectTag, self.options).bacTest())
        self._run("{upload_test}", "UploadTest", lambda: UploadTest(self.projectTag, self.options).uploadTest())
        self._run("{sql_test}", "SqlTest", lambda: SqlTest(self.projectTag, self.options).sqlTest())
