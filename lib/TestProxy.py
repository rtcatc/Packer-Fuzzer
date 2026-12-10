# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os

import requests

from lib.common.utils import Utils

IP_ECHO_URL = "http://api.ipify.org/?format=txt"  # 备用 Backup: https://api.my-ip.io/ip
LOCAL_IP = "127.0.0.1"
_cache = {}


def testProxy(options, show):
    """Return the public IP the scanner appears from (``127.0.0.1`` when it cannot be determined).

    The lookup is made once per proxy setting (the report asks again) and can be switched
    off with ``PACKER_FUZZER_OFFLINE=1`` (used by the offline test-suite).
    """
    proxy = options.proxy
    ipAddr = _cache.get(proxy)
    if ipAddr is None:
        ipAddr = LOCAL_IP
        failed = False
        if os.environ.get("PACKER_FUZZER_OFFLINE") != "1":
            try:
                ipAddr = requests.get(IP_ECHO_URL, proxies={'http': proxy, 'https': proxy},
                                      timeout=7, verify=False).text.strip()
            except requests.RequestException:
                failed = True
        if failed and show == 1 and options.silent is None:
            print("[!] " + Utils().getMyWord("{connect_f}"))
        if not failed:
            _cache[proxy] = ipAddr
        if not failed and show == 1 and options.silent is None and ipAddr != LOCAL_IP:
            print("[+] " + Utils().getMyWord("{connect_s}") + ipAddr)
    elif show == 1 and options.silent is None and ipAddr != LOCAL_IP:
        print("[+] " + Utils().getMyWord("{connect_s}") + ipAddr)
    return ipAddr
