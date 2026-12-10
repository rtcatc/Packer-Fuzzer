# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import sys

from lib.Controller import Project, TargetUnreachable
from lib.TestProxy import testProxy
from lib.common.banner import RandomBanner
from lib.common.cmdline import CommandLines


class Program():
    def __init__(self, options):
        self.options = options

    def check(self):
        url = self.options.url
        t = Project(url, self.options)
        t.parseStart()


def main():
    cmd = CommandLines().cmd()
    RandomBanner()
    testProxy(cmd, 1)
    try:
        Program(cmd).check()
    except TargetUnreachable as e:
        print("[!] Target unreachable: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[!] Interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == '__main__':
    sys.exit(main())
