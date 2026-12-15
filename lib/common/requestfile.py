#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Read a raw HTTP request, as Burp Suite's "Copy to file" / "Save item" or a browser's "copy as raw" writes it.

Issue #10: setting every header and the cookie by hand is tedious; ``sqlmap -r request.txt`` takes them from a file.
Here ``--request-file`` gives the target url, the cookies and the extra headers of the scan.  The body is not used (it
belongs to that one request, the scan sends its own); the headers the tool must decide itself are dropped.
"""
import re

# derived from the target / set by the HTTP library or per request by the scanner
SKIPPED_HEADERS = {"host", "content-length", "content-type", "connection", "accept-encoding", "transfer-encoding",
                   "upgrade-insecure-requests", "te", "keep-alive", "proxy-connection", "expect"}
REQUEST_LINE = re.compile(r"^\s*([A-Za-z]+)\s+(\S+)(?:\s+HTTP/[\d.]+)?\s*$")


class RequestFileError(ValueError):
    pass


def _scheme(headers, host):
    for name in ("origin", "referer"):
        for key, value in headers:
            if key.lower() == name and re.match(r"^https?://", value or "", re.I):
                return value.split(":", 1)[0].lower()
    return "https" if host.endswith(":443") else "http"


def parse_request(text):
    """``{"method", "url", "cookie", "headers": [(name, value)], "body"}`` of a raw request."""
    text = (text or "").lstrip("\ufeff").lstrip()
    parts = re.split(r"(?:\r?\n){2}", text, maxsplit=1)
    head, body = parts[0], (parts[1] if len(parts) > 1 else "")
    lines = head.splitlines()
    if not lines:
        raise RequestFileError("the request file is empty")
    first = REQUEST_LINE.match(lines[0])
    if not first:
        raise RequestFileError("the first line is not a request line (METHOD /path HTTP/1.1): %r" % lines[0][:60])
    method, target = first.group(1).upper(), first.group(2)
    headers = []
    for line in lines[1:]:
        if not line.strip() or line.startswith(":"):      # HTTP/2 pseudo headers
            continue
        name, sep, value = line.partition(":")
        if sep and name.strip():
            headers.append((name.strip(), value.strip()))
    host = next((v for k, v in headers if k.lower() == "host"), "")
    if re.match(r"^https?://", target, re.I):               # absolute form: "GET http://h/p HTTP/1.1"
        url = target
    elif host:
        url = "%s://%s%s" % (_scheme(headers, host), host, target if target.startswith("/") else "/" + target)
    else:
        raise RequestFileError("no Host header and the request line has no absolute url")
    cookie = "; ".join(v for k, v in headers if k.lower() == "cookie") or None
    extra = [(k, v) for k, v in headers if k.lower() not in SKIPPED_HEADERS and k.lower() != "cookie"]
    return {"method": method, "url": url, "cookie": cookie, "headers": extra, "body": body}


def read_request_file(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return parse_request(handle.read())
    except OSError as e:
        raise RequestFileError("cannot read %s: %s" % (path, e))
