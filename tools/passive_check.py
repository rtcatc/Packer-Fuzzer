#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Passive batch check of the JS download / chunk recovery / API extraction / parameter extraction stages.

For every target the tool

  1. GETs the start page and the scripts it references (ParseJs),
  2. recovers webpack code-split chunks *named by the code itself* (RecoverSpilt, ``probe=False``),
  3. extracts API candidates and their parameters from the downloaded files (ApiCollect / FuzzParam),

and prints one line per target.  It is read-only by construction:

  * only ``GET`` is ever sent, no API candidate is requested and no ``lib/vuln`` module is imported;
  * no cookie / Authorization header / proxy of the input is used (``-d -c -h`` tokens are ignored);
  * requests to other hosts are refused, except ``GET`` of ``*.js`` files when ``--allow-script-hosts`` is
    given (pages that load their bundles from a CDN);
  * at most ``--max-requests`` requests per target (default 400).

Input (``--history`` / ``--urls``): one target per line.  A plain URL works, and so does a whole shell
history line such as ``  431  python3 PackerFuzzer.py -u https://x/ -l zh -f 1 -j a.js,b.js``.  The ``-j``
list of such a line is *not downloaded*: it is treated as the ground truth of the chunks the page really
loads and reported as ``recall`` (how many of them the recovery found on its own).

    python tools/passive_check.py --history ~/old_commands.txt --allow-script-hosts --out result.json
"""
import argparse
import json
import logging
import os
import re
import shlex
import sys
import tempfile
import time
import traceback
from collections import Counter
from urllib.parse import urlparse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

URL_RE = re.compile(r'https?://[^\s\'"]+')
URL_FLAGS = ("-u", "--url")
JS_FLAGS = ("-j", "-js", "--js")


def parse_line(line):
    """``(url, [expected js urls])`` of one input line, ``(None, [])`` when it names no target."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None, []
    try:
        tokens = shlex.split(re.sub(r'^\s*\d+\s+', '', line))
    except ValueError:  # unbalanced quote in an old history line: drop the stray quote characters
        tokens = [t.strip("'\"") for t in line.split()]
    url, js = None, []
    for i, token in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token in URL_FLAGS and nxt:
            url = nxt
        elif token.startswith("--url="):
            url = token.split("=", 1)[1]
        elif token in JS_FLAGS and nxt and not nxt.startswith("-"):
            js.extend(p for p in nxt.split(",") if p)
    if url is None and tokens:
        m = URL_RE.search(line)
        url = m.group(0) if m and "PackerFuzzer" not in line else None
    if url is None:
        return None, []
    if "://" not in url:
        url = "http://" + url
    return url, js


def load_targets(paths):
    """Ordered ``[(url, expected js)]``; the same url on several lines is merged."""
    merged = {}
    for path in paths:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                url, js = parse_line(line)
                if url:
                    merged.setdefault(url, [])
                    merged[url].extend(j for j in js if j not in merged[url])
    return list(merged.items())


class Guard:
    """Decides, for every request of the pipeline, whether it may leave the machine."""

    def __init__(self, allow_script_hosts, max_requests):
        self.allow_script_hosts = allow_script_hosts
        self.max_requests = max_requests
        self.reset(None)

    def reset(self, host):
        self.host = host
        self.sent = 0
        self.refused = Counter()

    def check(self, method, url):
        parts = urlparse(url)
        reason = None
        if method.upper() != "GET":
            reason = "non-GET"
        elif parts.netloc != self.host and not (
                self.allow_script_hosts and parts.path.lower().endswith((".js", ".mjs"))):
            reason = "off-site"
        elif self.sent >= self.max_requests:
            reason = "request cap"
        if reason:
            self.refused["%s:%s" % (reason, parts.netloc)] += 1
            return False
        self.sent += 1
        return True


def install_guard(guard, concurrency=4):
    """Route every request of the pipeline through ``guard`` and never have more than ``concurrency`` in flight."""
    import threading
    import requests
    import lib.common.http as http_module
    original = http_module.HttpClient.request
    slots = threading.BoundedSemaphore(max(1, concurrency))  # the pipeline fetches with 20 threads: too rude for a third party

    def guarded(self, method, url, headers=None, timeout=None, **kwargs):
        if not guard.check(method, url):
            raise requests.ConnectionError("request refused by passive_check: %s %s" % (method, urlparse(url).netloc))
        with slots:
            return original(self, method, url, headers=headers, timeout=timeout, **kwargs)

    http_module.HttpClient.request = guarded


def api_stats(db):
    names, with_params, rows = Counter(), 0, db.liveApis()
    for api in rows:
        try:
            option = json.loads(api["option"] or "{}")
            entries = option.get(option.get("type"), [])
        except ValueError:
            entries = []
        with_params += bool(entries)
        names.update(e["name"] for e in entries)
    return len(rows), with_params, names.most_common(5)


def check_site(url, expected_js, proxy, guard, modules):
    from lib.common.cmdline import parse_args, set_options
    from lib.common.utils import Utils
    ParseJs, CheckPacker, RecoverSpilt, Apicollect, SEP, FuzzerParam, DatabaseType = modules
    result = {"url": url, "errors": [], "seconds": {}}
    argv = ["-u", url, "-s", "x"] + (["-p", proxy] if proxy else [])
    options = set_options(parse_args(argv))
    guard.reset(urlparse(options.url).netloc)
    tag = Utils().creatTag(6)
    db = DatabaseType(tag)
    db.createDatabase()

    def stage(name, fn):
        started = time.time()
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - the whole point is to see whether a stage crashes
            result["errors"].append("%s: %s: %s" % (name, type(e).__name__, str(e)[:100]))
            result.setdefault("traceback", traceback.format_exc()[-500:])
        finally:
            result["seconds"][name] = round(time.time() - started, 2)

    parser = ParseJs(tag, url, options)
    stage("parse", parser.parseJsStart)
    result["scripts"] = len(parser.jsPaths)
    result["packer"] = stage("packer", lambda: CheckPacker(tag, url, options, parser.html).checkStart())
    stage("recover", lambda: RecoverSpilt(tag, options, probe=False).recoverStart())
    collector = Apicollect(tag, options)
    collector.probe_bases = False  # passive: not even a handful of requests to the APIs it discovered
    stage("apicollect", collector.apireCoverStart)
    result["api_candidates"] = len(collector.apiPaths)
    result["api_samples"] = [p.split(SEP)[0] for p in collector.apiPaths[:5]]
    db.db().execute("UPDATE api_tree SET success = 1")  # nothing is probed: pretend every candidate lives
    stage("fuzzparam", FuzzerParam(tag).FuzzerCollect)

    files = db.db().query("select spilt, success, path from js_file")
    result["js_ok"] = sum(1 for r in files if not r["spilt"] and r["success"] == 1)
    result["js_failed"] = sum(1 for r in files if not r["spilt"] and r["success"] != 1)
    result["chunks_ok"] = sum(1 for r in files if r["spilt"] and r["success"] == 1)
    result["chunks_failed"] = sum(1 for r in files if r["spilt"] and r["success"] != 1)
    result["api_rows"], result["rows_with_params"], result["top_params"] = api_stats(db)
    if expected_js:
        known = {r["path"].split("?")[0] for r in files}
        hit = [j for j in expected_js if j.split("?")[0] in known]
        result["expected_js"] = len(expected_js)
        result["recall"] = round(len(hit) / len(expected_js), 3)
        result["missed_samples"] = [j for j in expected_js if j not in hit][:3]
    result["requests"] = guard.sent
    result["refused"] = dict(guard.refused)
    return result


def line_for(r):
    flag = "FAIL" if r["errors"] else "ok  "
    recall = "recall %3.0f%% (%d)" % (r["recall"] * 100, r["expected_js"]) if "recall" in r else "recall   -    "
    return ("%s %-48s js %2d/%-2d chunks %3d/%-3d %s apis %4d rows %4d params %3d req %4d refused %d %s" % (
        flag, r["url"][:48], r.get("js_ok", 0), r.get("js_ok", 0) + r.get("js_failed", 0),
        r.get("chunks_ok", 0), r.get("chunks_ok", 0) + r.get("chunks_failed", 0), recall,
        r.get("api_candidates", 0), r.get("api_rows", 0), r.get("rows_with_params", 0), r.get("requests", 0),
        sum(r.get("refused", {}).values()), "; ".join(r["errors"])[:90]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--history", "--urls", dest="inputs", action="append", required=True, metavar="FILE",
                    help="file with one target per line (plain URL or a PackerFuzzer command line); repeatable")
    ap.add_argument("--allow-script-hosts", action="store_true", help="also GET *.js files hosted on other hosts (CDN)")
    ap.add_argument("--max-requests", type=int, default=400, help="request cap per target (default 400)")
    ap.add_argument("--concurrency", type=int, default=4, help="requests in flight at the same time (default 4)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds to wait between targets (default 1)")
    ap.add_argument("--proxy", help="HTTP(S) proxy to use, e.g. http://127.0.0.1:8080")
    ap.add_argument("--workdir", help="directory for downloaded files (default: a fresh temporary one)")
    ap.add_argument("--out", help="write the full results as JSON")
    args = ap.parse_args(argv)

    os.environ["PACKER_FUZZER_WORKDIR"] = args.workdir or tempfile.mkdtemp(prefix="packer_fuzzer_passive_")
    os.environ["PACKER_FUZZER_OFFLINE"] = "1"  # no "is the proxy alive" probe
    sys.path.insert(0, REPO)
    from lib.common.CreatLog import creatLog
    from lib.Database import DatabaseType, close_all
    from lib.ParseJs import ParseJs
    from lib.CheckPacker import CheckPacker
    from lib.Recoverspilt import RecoverSpilt
    from lib.ApiCollect import Apicollect, SEP
    from lib.FuzzParam import FuzzerParam

    guard = Guard(args.allow_script_hosts, args.max_requests)
    install_guard(guard, args.concurrency)
    creatLog().get_logger()
    logging.getLogger("PackerFuzzer").setLevel(logging.ERROR)
    modules = (ParseJs, CheckPacker, RecoverSpilt, Apicollect, SEP, FuzzerParam, DatabaseType)

    targets = load_targets(args.inputs)
    print("%d targets, passive mode (GET only, no credentials, cap %d requests each)" % (len(targets), args.max_requests))
    results = []
    for url, expected in targets:
        try:
            result = check_site(url, expected, args.proxy, guard, modules)
        except Exception as e:  # noqa: BLE001
            result = {"url": url, "errors": ["fatal: %s: %s" % (type(e).__name__, str(e)[:100])]}
        results.append(result)
        print(line_for(result), flush=True)
        time.sleep(args.delay)
    close_all()

    done = [r for r in results if not r["errors"]]
    recalls = [r["recall"] for r in results if "recall" in r]
    print("\n%d/%d targets without errors, %d chunks recovered (%d failed)%s" % (
        len(done), len(results), sum(r.get("chunks_ok", 0) for r in results),
        sum(r.get("chunks_failed", 0) for r in results),
        ", mean recall %.0f%% over %d targets with a -j list" % (100 * sum(recalls) / len(recalls), len(recalls)) if recalls else ""))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    return 0 if len(done) == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
