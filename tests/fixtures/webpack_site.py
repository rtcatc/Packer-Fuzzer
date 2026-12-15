#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""A tiny local "webpack SPA" used as a scan target by the test-suite.

It serves
  * an index page that references a webpack runtime bundle,
  * code-split chunks (some listed in the runtime's chunk map, one hidden chunk
    that is only reachable by brute-forcing ``<n>.<hash>.js``),
  * a few deliberately weak JSON endpoints (no auth, weak login, IDOR, naive SQL
    error, extension-blacklist upload, reflected CORS).

Only ever bind it to 127.0.0.1.  Run manually with::

    python tests/fixtures/webpack_site.py --port 8765
"""

import argparse
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

CHUNK_HASH = "aaa111"

INDEX_HTML = """<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>fixture</title></head>
<body>
<noscript>enable js</noscript>
<div id="app"></div>
<script src="/static/js/app.7a9c.js"></script>
<script>window.__CFG__={"entry":"main"};</script>
</body>
</html>
"""

# webpack-4 style runtime + some application code (kept on separate lines on purpose)
APP_JS = r"""!function(e){
function r(r){for(var t,o,i=r[0],a=r[1],c=r[2],s=0,l=[];s<i.length;s++)o=i[s],u[o]&&l.push(u[o][0]),u[o]=0;}
var t={},u={app:0};
function o(r){if(t[r])return t[r].exports;var u=t[r]={i:r,l:!1,exports:{}};return e[r].call(u.exports,u,u.exports,o),u.l=!0,u.exports}
o.e=function(e){var r=[],t=u[e];if(0!==t){var i=new Promise(function(r,o){t=u[e]=[r,o]});var a,c=document.createElement("script");c.charset="utf-8",c.timeout=120,c.src=function(e){return o.p+"static/js/"+({}[e]||e)+"."+{0:"aaa111",1:"aaa111"}[e]+".js"}(e),document.head.appendChild(c)}return Promise.all(r)},o.p="/";
}([]);
var cfg={host:"/gateway/",AccessKeyId:"LTAI5tFixtureKeyForTests",appSecret:"s3cr3tFixtureValue"};
var s=axios.create({baseURL:"/",timeout:5e3});
function listUsers(e){return s.get("/api/user/list",{params:e})}
function login(e){return s.post("/api/login",e)}
function detail(e){return s.get("/api/item/detail",{params:{id:e}})}
function search(e){return s.get("/api/search",{params:{id:e}})}
function upload(e){return s.post("/api/file/upload",e)}
function onSubmit(a){return login({username:a.user,password:a.pass})}
"""

CHUNK_0 = r"""(window.webpackJsonp=window.webpackJsonp||[]).push([[0],{
"abcd":function(e,t,n){
var s=n("zzzz");
function ping(){return s.get("/api/chunk0/ping",{params:{}})}
function notices(){return s.get("/api/notice/list",{params:{}})}
function plain(){return s.get("/api/plain/text",{params:{}})}
function big(){return s.get("/api/big/dump",{params:{}})}
}}]);
"""

CHUNK_1 = r"""(window.webpackJsonp=window.webpackJsonp||[]).push([[1],{
"efgh":function(e,t,n){
var s=n("zzzz");
function stats(){return s.get("/api/chunk1/stats",{params:{}})}
function removeItem(){return s.post("/api/item/delete",{id:1,reason:"x"})}
function clearCache(){return s.get("/api/cache/clear",{params:{scope:"all"}})}
}}]);
"""

# reachable only via brute force: <n>.<hash>.js is NOT in the runtime chunk map
CHUNK_HIDDEN = r"""(window.webpackJsonp=window.webpackJsonp||[]).push([[5],{
"ijkl":function(e,t,n){
var s=n("zzzz");
function hidden(){return s.get("/api/hidden/report",{params:{}})}
}}]);
"""

STATIC = {
    "/static/js/app.7a9c.js": APP_JS,
    "/static/js/0.%s.js" % CHUNK_HASH: CHUNK_0,
    "/static/js/1.%s.js" % CHUNK_HASH: CHUNK_1,
    "/static/js/5.%s.js" % CHUNK_HASH: CHUNK_HIDDEN,
}

GET_ONLY = {
    "/api/user/list": lambda q: (200, {"code": 200, "msg": "ok", "data": [{"id": 1, "name": "alice"}]}),
    "/api/chunk0/ping": lambda q: (200, {"code": 200, "msg": "pong"}),
    # hostile content: markup for the HTML report, control characters for the Word report
    "/api/notice/list": lambda q: (200, {"code": 200, "msg": "ok", "data": [
        {"title": "<script>alert(1)</script><img src=x onerror=alert(2)>", "body": "ctl\u0000\u001a\u0008end"}]}),
    "/api/chunk1/stats": lambda q: (200, {"code": 200, "msg": "stats", "data": {"n": 3}}),
    "/api/cache/clear": lambda q: (200, {"code": 200, "msg": "cache cleared"}),
    "/api/hidden/report": lambda q: (200, {"code": 200, "msg": "hidden report", "data": [1, 2, 3]}),
}

# --- a Vite / Rollup style build: no webpack loader, chunks are named in plain string literals -----------
VITE_INDEX = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>vite fixture</title>
<script type="module" crossorigin src="/vite/assets/index-AAAA1111.js"></script></head>
<body><div id="app"></div></body></html>
"""

VITE_ENTRY = r"""const __vite__mapDeps=(i,m=__vite__mapDeps,d=(m.f||(m.f=["assets/page-BBBB2222.js","assets/style-ZZZZ9999.css"])))=>i.map(i=>d[i]);
const lazyUtil=()=>import("./util-CCCC3333.js");
const http=axios.create({baseURL:"/"});
function entryList(e){return http.get("/api/vite/entry",{params:{page:e}})}
"""

VITE_PAGE = r"""import{http as t}from"./index-AAAA1111.js";
function pageData(){return t.get("/api/vite/page",{params:{}})}
"""

VITE_UTIL = r"""const deeper=()=>import("./deep-DDDD4444.js");
function utilData(){return http.get("/api/vite/util",{params:{}})}
"""

VITE_DEEP = r"""function deepData(){return http.get("/api/vite/deep",{params:{}})}
"""

# never referenced by any file: only a brute-force / guessing scanner could find it
VITE_UNLINKED = r"""function secret(){return http.get("/api/vite/unlinked",{params:{}})}
"""

STATIC.update({
    "/vite/assets/index-AAAA1111.js": VITE_ENTRY,
    "/vite/assets/page-BBBB2222.js": VITE_PAGE,
    "/vite/assets/util-CCCC3333.js": VITE_UTIL,
    "/vite/assets/deep-DDDD4444.js": VITE_DEEP,
    "/vite/assets/hidden-EEEE5555.js": VITE_UNLINKED,
})
GET_ONLY.update({
    "/api/vite/entry": lambda q: (200, {"code": 200, "msg": "entry"}),
    "/api/vite/page": lambda q: (200, {"code": 200, "msg": "page"}),
    "/api/vite/util": lambda q: (200, {"code": 200, "msg": "util"}),
    "/api/vite/deep": lambda q: (200, {"code": 200, "msg": "deep"}),
    "/api/vite/unlinked": lambda q: (200, {"code": 200, "msg": "unlinked"}),
})

ITEMS = {
    "1": {"id": 1, "owner": "alice", "note": "a"},
    "2": {"id": 2, "owner": "bob", "note": "b" * 60},
    "3": {"id": 3, "owner": "carol", "note": "c" * 120},
    "4": {"id": 4, "owner": "dave", "note": "d" * 5},
    "5": {"id": 5, "owner": "erin", "note": "e" * 90},
}

LOGIN_USER, LOGIN_PASS = "admin", "admin888"
UPLOAD_ACCEPTED_EXT = "php3"


def _first(q, key, default=""):
    return q.get(key, [default])[0]


class Handler(BaseHTTPRequestHandler):
    server_version = "FixtureSite/1.0"
    protocol_version = "HTTP/1.1"

    # keep the test output quiet
    def log_message(self, fmt, *args):  # noqa: D401
        self.server.request_log.append((self.command, self.path))
        self.server.header_log.append(dict(self.headers))

    # -- helpers ---------------------------------------------------------
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _not_found(self):
        if self.server.spa_fallback:
            self._send(200, INDEX_HTML, "text/html; charset=utf-8")
        else:
            self._send(404, "<html>not found</html>", "text/html; charset=utf-8")

    # -- routing ---------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def _tracked(self, handler):
        server = self.server
        with server.lock:
            server.inflight += 1
            server.max_inflight = max(server.max_inflight, server.inflight)
        try:
            return handler()
        finally:
            with server.lock:
                server.inflight -= 1

    def do_GET(self):
        return self._tracked(self._get)

    def _get(self):
        u = urlparse(self.path)
        q = parse_qs(u.query, keep_blank_values=True)
        path = u.path
        if path in ("/", "/index.html"):
            origin = self.headers.get("Origin")
            extra = {}
            if origin:  # reflected CORS with credentials
                extra = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true"}
            return self._send(200, INDEX_HTML, "text/html; charset=utf-8", extra)
        if path in ("/vite/", "/vite/index.html"):
            return self._send(200, VITE_INDEX, "text/html; charset=utf-8")
        if path in STATIC:
            return self._send(200, STATIC[path], "application/javascript")
        if path == "/slow":
            time.sleep(float(_first(q, "s", "1")))
            return self._send(200, {"slept": True})
        if path.startswith("/api/"):
            time.sleep(0.03)  # long enough for parallel requests to overlap in --threads tests
        if path == "/api/big/dump":  # 60 KB of text: a Word table cell must not carry all of it
            return self._send(200, "\n".join("row %05d %s" % (i, "x" * 40) for i in range(1100)), "text/plain; charset=utf-8")
        if path == "/api/plain/text":
            return self._send(200, "plain text answer, not json: {broken", "text/plain; charset=utf-8")
        if path in GET_ONLY:
            code, body = GET_ONLY[path](q)
            return self._send(code, body)
        if path in ("/api/login", "/api/file/upload"):
            return self._send(405, {"code": 405, "msg": "Method Not Allowed"}, extra={"Allow": "POST"})
        if path == "/api/item/detail":
            item = ITEMS.get(_first(q, "id"))
            if item is None:
                return self._send(200, {"code": 404, "msg": "no such item"})
            return self._send(200, {"code": 200, "data": item})
        if path == "/api/search":
            val = _first(q, "id")
            if "'" in val:
                return self._send(200, "You have an error in your SQL syntax; check the manual near '%s'" % val,
                                  "text/plain; charset=utf-8")
            if "1=2" in val:
                return self._send(200, {"code": 200, "data": []})
            return self._send(200, {"code": 200, "data": [{"id": 1, "title": "row-one"}, {"id": 2, "title": "row-two"}]})
        return self._not_found()

    def do_POST(self):
        return self._tracked(self._post)

    def _post(self):
        u = urlparse(self.path)
        raw = self._body()
        ctype = self.headers.get("Content-Type", "")
        if u.path == "/api/item/delete":
            return self._send(200, {"code": 200, "msg": "deleted"})
        if u.path == "/api/login":
            user = pw = ""
            if "json" in ctype:
                try:
                    d = json.loads(raw.decode("utf-8") or "{}")
                    user, pw = str(d.get("username", "")), str(d.get("password", ""))
                except ValueError:
                    return self._send(400, {"code": 400, "msg": "bad json"})
            else:
                d = parse_qs(raw.decode("utf-8", "ignore"), keep_blank_values=True)
                user, pw = _first(d, "username"), _first(d, "password")
            if user == LOGIN_USER and pw == LOGIN_PASS:
                return self._send(200, {"code": 200, "msg": "登录成功", "token": "tok-123"})
            return self._send(200, {"code": 401, "msg": "用户名或密码错误"})
        if u.path == "/api/file/upload":
            m = re.search(rb'filename="([^"]*)"', raw)
            name = m.group(1).decode("utf-8", "ignore") if m else ""
            if name.endswith("." + UPLOAD_ACCEPTED_EXT):
                return self._send(200, {"code": 200, "msg": "上传成功", "url": "/files/" + name})
            return self._send(200, {"code": 500, "msg": "上传失败: 不允许的文件类型"})
        if u.path in GET_ONLY or u.path in ("/api/item/detail", "/api/search"):
            return self._send(405, {"code": 405, "msg": "Method Not Allowed"}, extra={"Allow": "GET"})
        return self._not_found()


class _Server(ThreadingHTTPServer):
    request_queue_size = 128  # the default (5) makes 20 parallel scanner threads wait for SYN retries
    daemon_threads = True


class FixtureSite(object):
    """Context manager running the fixture on 127.0.0.1:<free port>."""

    def __init__(self, port=0, spa_fallback=False, tls=None):
        """``tls=(certfile, keyfile)`` serves https (the tests use a self-signed certificate)."""
        self.scheme = "https" if tls else "http"
        self.httpd = _Server(("127.0.0.1", port), Handler)
        if tls:
            import ssl
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*tls)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.httpd.daemon_threads = True
        self.httpd.spa_fallback = spa_fallback
        self.httpd.request_log = []
        self.httpd.header_log = []  # the headers of every request, parallel to request_log
        self.httpd.lock = threading.Lock()
        self.httpd.inflight = self.httpd.max_inflight = 0  # most requests being served at the same moment
        self._thread = None

    @property
    def port(self):
        return self.httpd.server_address[1]

    @property
    def url(self):
        return "%s://127.0.0.1:%d/" % (self.scheme, self.port)

    @property
    def requests(self):
        return self.httpd.request_log

    @property
    def headers_seen(self):
        return self.httpd.header_log

    def start(self):
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread:
            self._thread.join(timeout=5)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--spa-fallback", action="store_true")
    a = ap.parse_args()
    site = FixtureSite(a.port, a.spa_fallback)
    print("serving", site.url)
    site.httpd.serve_forever()
