# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import sys

from lib.Controller import Project, TargetUnreachable
from lib.TestProxy import testProxy
from lib.common.banner import RandomBanner
from lib.common.cmdline import CommandLines
from lib.common.utils import Utils


class Program():
    def __init__(self, options):
        self.options = options

    def check(self):
        url = self.options.url
        t = Project(url, self.options)
        t.parseStart()


def scan_one(cmd):
    """One target: 0 = done, 2 = unreachable."""
    try:
        Program(cmd).check()
    except TargetUnreachable as e:
        print("[!] Target unreachable: %s" % e, file=sys.stderr)
        if "SSL" in str(e) and str(getattr(cmd, "ssl_flag", "0")) != "1":  # issue #97: say what to do about it
            print("[!] " + Utils().getMyWord("{ssl_hint}"), file=sys.stderr)
        return 2
    return 0


def main():
    cmd = CommandLines().cmd()
    RandomBanner()
    testProxy(cmd, 1)
    targets = getattr(cmd, "targets", None) or [cmd.url]        # --url-file: every line is a scan of its own
    base_name, status = cmd.silent, 0
    try:
        for number, url in enumerate(targets, 1):
            cmd.url = url
            if len(targets) > 1:
                print("[*] (%d/%d) %s" % (number, len(targets), url))
                if base_name is not None:                          # one report name per target
                    cmd.silent = "%s_%d" % (base_name, number)
            status = max(status, scan_one(cmd))
    except KeyboardInterrupt:
        print("\n[!] Interrupted", file=sys.stderr)
        return 130
    return status


if __name__ == '__main__':
    sys.exit(main())
