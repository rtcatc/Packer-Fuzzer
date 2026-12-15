"""--request-file (a raw request from Burp) and --url-file (issues #10 and #25)."""
import glob
import os
import sqlite3

import pytest

from lib.common.cmdline import parse_args, read_targets
from lib.common.requestfile import RequestFileError, parse_request

RAW = ("POST /api/login?x=1 HTTP/1.1\r\nHost: demo.example:8443\r\nUser-Agent: Mozilla/5.0 Test\r\nCookie: a=b; c=d\r\n"
       "Authorization: Bearer T0K\r\nOrigin: https://demo.example:8443\r\nContent-Length: 9\r\nContent-Type: application/json\r\n"
       "Accept-Encoding: gzip\r\nConnection: close\r\n\r\n{\"a\":\"b\"}")


def test_a_burp_request_gives_url_cookie_and_headers():
    request = parse_request(RAW)
    assert request["method"] == "POST" and request["url"] == "https://demo.example:8443/api/login?x=1"
    assert request["cookie"] == "a=b; c=d"
    assert dict(request["headers"]) == {"User-Agent": "Mozilla/5.0 Test", "Authorization": "Bearer T0K", "Origin": "https://demo.example:8443"}
    assert request["body"] == '{"a":"b"}'


@pytest.mark.parametrize("raw,url", [
    ("GET /a HTTP/1.1\nHost: h.test\n\n", "http://h.test/a"),                                    # LF only, no scheme hint
    ("GET /a HTTP/1.1\r\nHost: h.test:443\r\n\r\n", "https://h.test:443/a"),                     # port 443
    ("GET /a HTTP/1.1\r\nHost: h.test\r\nReferer: https://h.test/x\r\n\r\n", "https://h.test/a"),  # scheme from the Referer
    ("GET http://other.test/p?q=1 HTTP/1.1\r\nHost: h.test\r\n\r\n", "http://other.test/p?q=1"),  # absolute form
    ("﻿GET /a\r\nHost: h.test\r\n", "http://h.test/a"),                                      # BOM, no protocol, no blank line
    ("GET /a HTTP/2\r\n:authority: x\r\nHost: h.test\r\n\r\n", "http://h.test/a"),               # HTTP/2 pseudo header ignored
])
def test_request_shapes(raw, url):
    assert parse_request(raw)["url"] == url


@pytest.mark.parametrize("raw", ["", "not a request line\r\nHost: h\r\n\r\n", "GET /a HTTP/1.1\r\nAccept: */*\r\n\r\n"])
def test_unusable_files_are_reported_clearly(raw):
    with pytest.raises(RequestFileError):
        parse_request(raw)


def test_cookie_headers_are_joined_and_the_command_line_wins(tmp_path):
    f = tmp_path / "r.txt"
    f.write_text("GET / HTTP/1.1\r\nHost: from.file\r\nCookie: a=1\r\nCookie: b=2\r\nX-Token: t\r\n\r\n", encoding="utf-8")
    options = parse_args(["--request-file", str(f)])
    assert (options.url, options.cookie, options.extra_headers) == ("http://from.file/", "a=1; b=2", [("X-Token", "t")])
    options = parse_args(["--request-file", str(f), "-u", "http://typed.test/", "-c", "mine=1"])
    assert (options.url, options.cookie) == ("http://typed.test/", "mine=1")


def test_a_missing_request_file_is_an_error_not_a_traceback(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        parse_args(["--request-file", str(tmp_path / "nope.txt")])
    assert stop.value.code == 2 and "--request-file" in capsys.readouterr().err


def test_read_targets_skips_comments_blank_lines_and_duplicates(tmp_path):
    f = tmp_path / "urls.txt"
    f.write_text("# my targets\n\nhttp://a.test/\nb.test/path\nhttp://a.test/\n  http://c.test   # trailing words\n", encoding="utf-8")
    assert read_targets(str(f)) == ["http://a.test/", "http://b.test/path", "http://c.test"]


# ---------------------------------------------------------------------------------------------- end to end
def test_a_scan_started_from_a_request_file_uses_its_cookie_and_headers(site, fixture_site, run_cli, tmp_path):
    host = site.replace("http://", "").rstrip("/")
    f = tmp_path / "req.txt"
    f.write_text("GET /index.html HTTP/1.1\r\nHost: %s\r\nCookie: sid=burp123\r\nAuthorization: Bearer from-burp\r\nX-Trace: a:b\r\n\r\n" % host, encoding="utf-8")
    proc, work = run_cli("--request-file", str(f), "-l", "en", "-r", "txt", "-s", "rf")           # no -u at all
    assert proc.returncode == 0 and "[Err]" not in proc.stdout + proc.stderr, proc.stdout + proc.stderr
    api = [h for (m, p), h in zip(fixture_site.requests, fixture_site.headers_seen) if p.startswith("/api/")]
    assert api and all(h.get("Cookie") == "sid=burp123" and h.get("Authorization") == "Bearer from-burp" and h.get("X-Trace") == "a:b" for h in api)


def test_a_url_file_scans_every_target_and_a_dead_one_does_not_stop_the_rest(site, fixture_site, run_cli, tmp_path):
    f = tmp_path / "urls.txt"
    f.write_text("# three targets\n%s\nhttp://127.0.0.1:9/\n%sindex.html\n" % (site, site), encoding="utf-8")
    proc, work = run_cli("--url-file", str(f), "-l", "en", "-r", "txt", "-s", "batch")
    assert proc.returncode == 2 and "Traceback" not in proc.stderr                                # one target was unreachable
    assert "(1/3)" in proc.stdout and "(3/3)" in proc.stdout
    reports = sorted(os.listdir(os.path.join(str(work), "reports")))
    assert "batch_1.txt" in reports and "batch_3.txt" in reports and "batch_2.txt" not in reports   # one report per scanned target
    projects = sqlite3.connect(os.path.join(str(work), "main.db")).execute("select count(*) from project").fetchone()[0]
    assert projects == 3                                                                          # the dead one left its row, no report
