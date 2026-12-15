# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os

import requests

from lib.common.utils import Utils

IP_ECHO_URL = "http://api.ipify.org/?format=txt"  # 备用 Backup: https://api.my-ip.io/ip
LOCAL_IP = "127.0.0.1"
_cache = {}


LOOKUP_TIMEOUT = 4  # seconds; a network that drops the packets used to make every run wait 7 s, three times
_warned = set()


def lookup_enabled():
    from lib.common import readConfig
    return str(readConfig.ReadConfig().getOptional("scan", "exit_ip_lookup", "on")).strip().lower() not in ("off", "0", "no", "false")


def testProxy(options, show):
    """Return the public IP the scanner appears from (``127.0.0.1`` when it cannot be determined).

    The lookup is made once per proxy setting - a failure is remembered as well (the report builders ask again, and
    each unanswered request used to cost another timeout) - and can be switched off with ``PACKER_FUZZER_OFFLINE=1``
    or ``[scan] exit_ip_lookup = off``.
    """
    proxy = options.proxy
    ipAddr = _cache.get(proxy)
    quiet = options.silent is not None
    if ipAddr is None:
        ipAddr = LOCAL_IP
        failed = False
        if os.environ.get("PACKER_FUZZER_OFFLINE") != "1" and lookup_enabled():
            try:
                ipAddr = requests.get(IP_ECHO_URL, proxies={'http': proxy, 'https': proxy},
                                      timeout=LOOKUP_TIMEOUT, verify=False).text.strip()
            except requests.RequestException:
                failed = True
        _cache[proxy] = ipAddr
        if failed and show == 1 and not quiet and proxy not in _warned:
            _warned.add(proxy)
            print("[!] " + Utils().getMyWord("{connect_f}"))
        if not failed and show == 1 and not quiet and ipAddr != LOCAL_IP:
            print("[+] " + Utils().getMyWord("{connect_s}") + ipAddr)
    elif show == 1 and not quiet and ipAddr != LOCAL_IP:
        print("[+] " + Utils().getMyWord("{connect_s}") + ipAddr)
    return ipAddr
