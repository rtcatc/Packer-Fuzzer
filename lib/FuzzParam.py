#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Work out which request parameters every API takes by looking at the JS around its URL.

For each live API the JS files are searched for the string literal that holds its path;
the code around that literal is then mined for the parameter names:

* an object literal handed to the call: ``s.post("/api/x", {name: e.name})``
* a request config: ``{url: "/api/x", method: "post", data: {...}}`` / ``params: {...}``
* a query string inside the literal: ``"/api/x?id="``
* a wrapper function whose payload is a bare variable (``function login(e){return s.post("/api/login", e)}``):
  the call sites ``login({username: ..., password: ...})`` are used instead

The result is stored in ``api_tree.option`` as ``{"type": "get|post", "post": [{name, default}], "get": [...]}``.
When nothing at all is found the quoted words near the URL are used as a last resort.

Compared with the original implementation this reads every file once (it was
O(APIs x files x lines)), treats API names literally (they were used as regular expressions),
builds the stored JSON with ``json.dumps`` and parameterised SQL (a quote in the JS broke the
UPDATE statements) and has no artificial ``sleep`` calls.
"""

import json
import random
import re
import string
from collections import defaultdict

from lib.common import jsast, readConfig
from lib.common.CreatLog import creatLog
from lib.common.cmdline import peek_options
from lib.Database import DatabaseType

MAX_HITS = 12       # JS locations examined per API
MAX_VIOLENT = 8     # words taken over by the last-resort extraction
MAX_CALL_SITES = 3  # wrapper call sites examined per API
MAX_SITE_CANDIDATES = 60  # ``name({`` positions remembered per name (the first MAX_CALL_SITES that parse are used)
CALL_OPEN_RE = re.compile(r'(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(\s*\{')

STRING_RE = re.compile(r'"([^"\\\n]{2,300})"|\'([^\'\\\n]{2,300})\'|`([^`\\]{2,300})`')
IDENT_RE = re.compile(r'^[A-Za-z_$][\w$]*$')
KEY_RE = re.compile(r'^[\w$.\-]+$')
CONFIG_KEYS = {"url", "method", "data", "params", "body", "query", "form", "headers", "timeout", "baseURL",
               "responseType", "withCredentials", "dataType", "contentType", "success", "error", "async"}
PAYLOAD_KEYS = ("data", "params", "body", "query", "form")
JS_NOISE = {"function", "return", "undefined", "object", "string", "number", "boolean", "length", "prototype",
            "constructor", "exports", "default", "use", "strict", "this", "null", "true", "false", "then", "catch",
            # Vue / React render options: the keys of ``h("a", {attrs: {href: "/x"}})`` are not request parameters
            "attrs", "domprops", "staticclass", "staticstyle", "nativeon", "scopedslots", "slot", "refinfor"}
# calls whose arguments describe markup or module loading, never an HTTP request
NON_REQUEST_CALLEES = {"h", "createElement", "createVNode", "createElementVNode", "createElementBlock", "_c", "_h",
                       "_jsx", "_jsxs", "jsx", "jsxs", "require", "import", "t", "$t", "setAttribute", "getAttribute",
                       "querySelector", "querySelectorAll", "addEventListener", "removeEventListener", "log", "warn",
                       "error", "info", "debug"}
POST_CALL_RE = re.compile(r'\bpost\w*\s*\(\s*$', re.I)
GET_CALL_RE = re.compile(r'\b(?:get|fetch)\w*\s*\(\s*$', re.I)
FUNC_NAME_RES = [re.compile(p) for p in (
    r'function\s+([\w$]+)\s*\([^)]*\)\s*\{[^{}]*$',
    r'([\w$]+)\s*[:=]\s*function\s*\([^)]*\)\s*\{[^{}]*$',
    r'([\w$]+)\s*[:=]\s*(?:async\s*)?\(?[\w$,\s]*\)?\s*=>\s*\{?[^{}]*$')]


# ----------------------------------------------------------------- JS helpers
def balanced(text, start, opener="{", closer="}"):
    """Index of the bracket closing ``text[start]``, quote aware; ``-1`` when it never closes."""
    depth = 0
    quote = None
    i = start
    n = len(text)
    while i < n:
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'`":
            quote = c
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def split_top(body, sep):
    """Split on ``sep`` outside quotes and brackets."""
    parts, depth, quote, last, i = [], 0, None, 0, 0
    while i < len(body):
        c = body[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'`":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == sep and depth == 0:
            parts.append(body[last:i])
            last = i + 1
        i += 1
    parts.append(body[last:])
    return parts


def object_pairs(body):
    """Inner text of an object literal -> ``[(key, value expression)]``."""
    pairs = []
    for item in split_top(body, ","):
        item = item.strip()
        if not item or item.startswith("...") or item.startswith("["):
            continue
        halves = split_top(item, ":")
        key = halves[0].strip().strip("\"'`")
        value = key if len(halves) == 1 else ":".join(halves[1:]).strip()  # {id} is shorthand for {id: id}
        if KEY_RE.match(key):
            pairs.append((key, value))
    return pairs


def object_at(text, index):
    """Pairs of the object literal starting at ``text[index] == '{'`` (``None`` when unbalanced)."""
    end = balanced(text, index)
    if end < 0:
        return None
    return object_pairs(text[index + 1:end])


def enclosing_object(text, pos, limit=400):
    """Index of the ``{`` that encloses ``pos`` (looking back at most ``limit`` characters), or ``-1``."""
    depth = 0
    i = pos - 1
    stop = max(0, pos - limit)
    while i >= stop:
        c = text[i]
        if c == "}":
            depth += 1
        elif c == "{":
            if depth == 0:
                return i
            depth -= 1
        i -= 1
    return -1


def enclosing_call(text, pos, limit=300):
    """The ``( ... )`` argument list that contains ``pos`` (``None`` when there is no such call nearby,
    or when the call is a markup / logging call and not a request)."""
    depth = 0
    i = pos - 1
    stop = max(0, pos - limit)
    while i >= stop:
        c = text[i]
        if c == ")":
            depth += 1
        elif c == "(":
            if depth == 0:
                end = balanced(text, i, "(", ")")
                if end <= 0:
                    return None
                callee = re.search(r'([\w$]+)\s*$', text[max(0, i - 40):i])
                if callee and callee.group(1) in NON_REQUEST_CALLEES:
                    return None
                return text[i:end + 1]
            depth -= 1
        i -= 1
    return None


def query_pairs(literal):
    """``/x?a=1&b=`` -> ``[("a", '"1"'), ("b", "b")]``"""
    if "?" not in literal:
        return []
    pairs = []
    for item in literal.split("?", 1)[1].split("#")[0].split("&"):
        key, _, value = item.partition("=")
        if key and KEY_RE.match(key):
            pairs.append((key, '"%s"' % value if value else key))
    return pairs


class FuzzerParam():

    def creatAlpha(self, num):
        return ''.join(random.choices(string.ascii_letters, k=num))

    def creatNum(self, num):
        # no leading zero: "0482" would be read back as 482 by most backends
        return random.choice("123456789") + ''.join(random.choices(string.digits, k=num - 1))

    def __init__(self, projectTag):
        self.projectTag = projectTag
        reader = readConfig.ReadConfig()
        self.blacklist_param = {w.lower() for w in reader.getList('FuzzerParam', 'param')}
        self.default_judges = [w.lower() for w in reader.getList('FuzzerParam', 'default')]
        self.log = creatLog().get_logger()
        self.texts = []
        self.index = defaultdict(list)  # "last/two segments" -> [(file no, start, end, literal)]
        self.endpoints = defaultdict(list)  # "last/two segments" -> [jsast.Endpoint] seen by the syntax tree
        self._sites = None  # function name -> [(text number, position of "{")] of its ``name({`` calls, built once
        self.fileext = ""

    # --------------------------------------------------------------- defaults
    def default_for(self, name, value):
        """Value used when the scanner sends this parameter itself."""
        value = value.strip()
        literal = re.fullmatch(r'"([^"]*)"|\'([^\']*)\'', value)
        if literal:
            return literal.group(1) if literal.group(1) is not None else literal.group(2)
        if re.fullmatch(r'-?\d+(\.\d+)?', value):
            return value
        lowered = name.lower()
        if any(j in lowered for j in self.default_judges):  # id / num / code ... are looked up as numbers
            return self.creatNum(3)
        return self.creatAlpha(3)

    # ------------------------------------------------------------------ index
    def add_text(self, text):
        """Index the path-looking string literals of one JS file."""
        number = len(self.texts)
        self.texts.append(text)
        self._sites = None
        for m in STRING_RE.finditer(text):
            literal = m.group(1) or m.group(2) or m.group(3)
            if "/" not in literal:
                continue
            parts = [p for p in re.split(r"[?#]", literal)[0].split("/") if p]
            if not parts:
                continue
            entry = (number, m.start(), m.end(), literal)
            self.index["/".join(parts[-2:])].append(entry)
            self.index[parts[-1]].append(entry)

    @staticmethod
    def _key(path):
        parts = [p for p in path.split("?")[0].split("#")[0].split("/") if p]
        return parts, "/".join(parts[-2:])

    def add_endpoints(self, endpoints):
        """Index the requests found by the syntax tree (method, payload names) by the end of their path."""
        for endpoint in endpoints:
            parts, key = self._key(endpoint.url)
            if parts:
                self.endpoints[key].append(endpoint)

    def ast_hits(self, api_path):
        parts, key = self._key(api_path)
        if not parts:
            return []
        if self.fileext and parts[-1].endswith(self.fileext):
            parts[-1] = parts[-1][:-len(self.fileext)]
            key = "/".join(parts[-2:])
        return (self.endpoints.get(key) or self.endpoints.get(parts[-1]) or [])[:MAX_HITS]

    def load(self):
        """Read every project file once and index it."""
        self.texts = []
        self.index.clear()
        self.endpoints.clear()
        for file_path in DatabaseType(self.projectTag).projectFiles():
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    self.add_text(f.read())
                if jsast.available():
                    self.add_endpoints(jsast.analyze_file(file_path).endpoints)  # cached by ApiCollect already
            except OSError as e:
                self.log.error("[Err] %s" % e)

    def hits_for(self, api_path):
        path = api_path.split("?")[0].split("#")[0]
        parts = [p for p in path.split("/") if p]
        if not parts:
            return []
        if self.fileext and parts[-1].endswith(self.fileext):
            parts[-1] = parts[-1][:-len(self.fileext)]
        hits = self.index.get("/".join(parts[-2:])) or self.index.get(parts[-1]) or []
        return hits[:MAX_HITS]

    # ------------------------------------------------------------- extraction
    def result_method_1(self, text):
        """Parameters of a request config such as ``{method:..,url:..,data:{...}}`` -> ``[names, values]``."""
        names, values = [], []
        for m in re.finditer(r'\b(?:%s)\s*:\s*\{' % "|".join(PAYLOAD_KEYS), text):
            for key, value in object_at(text, m.end() - 1) or []:
                names.append(key)
                values.append(value)
            break
        return [names, values]

    def params_at(self, text, begin, end, literal):
        """``(kind or None, [(name, value expression)], structured, segment)`` for the URL literal at ``text[begin:end]``.

        ``structured`` is true when the call spells its payload out (even as an empty ``{}``), in which
        case "no parameters" is a fact and not a gap to be filled by guessing.  ``segment`` is the
        code of the call itself, used for the last-resort word extraction.
        """
        kind = None
        structured = "?" in literal
        pairs = list(query_pairs(literal))
        before = text[max(0, begin - 60):begin]
        if POST_CALL_RE.search(before):
            kind = "post"
        elif GET_CALL_RE.search(before):
            kind = "get"

        # {url: "...", method: "...", data: {...}}: the siblings of the literal tell the method and the payload
        outer = enclosing_object(text, begin)
        if outer >= 0:
            siblings = object_at(text, outer)
            if siblings and any(k in ("url", "method") for k, _ in siblings):
                for key, value in siblings:
                    if key == "method":
                        m = re.fullmatch(r'["\'](\w+)["\']', value)
                        if m:
                            kind = "post" if m.group(1).lower() == "post" else "get"
                    elif key in PAYLOAD_KEYS:
                        if value.startswith("{") and value.endswith("}"):
                            structured = True
                            pairs.extend(object_pairs(value[1:-1]))
                        elif IDENT_RE.match(value):
                            pairs.extend(self.call_site_params(text, outer))

        # call(url, {...}) / call(url, {params: {...}}) / call(url, payloadVariable)
        after = re.match(r'\s*(?:\+[^,)]*)?,\s*', text[end:end + 200])
        if after:
            idx = end + after.end()
            if text[idx:idx + 1] == "{":
                inner = object_at(text, idx) or []
                if any(k in CONFIG_KEYS for k, _ in inner):  # an axios style config: the payload is nested
                    for key, value in inner:
                        if key in PAYLOAD_KEYS and value.startswith("{") and value.endswith("}"):
                            structured = True
                            pairs.extend(object_pairs(value[1:-1]))
                else:
                    structured = True
                    pairs.extend(inner)
            elif re.match(r'[A-Za-z_$][\w$]*\s*[,)]', text[idx:idx + 80]):
                pairs.extend(self.call_site_params(text, begin))
        if pairs:
            structured = True
        # Last-resort word extraction only looks inside a request-like call.  A path that is not an argument
        # of any call is data (a sidebar config, a route table, an i18n message) and its neighbours are not
        # parameters: ``{text: "x", link: "/guide/", children: [...]}`` used to yield link/text/children.
        segment = enclosing_call(text, begin)
        return kind, pairs, structured, segment

    def call_site_params(self, text, pos):
        """The payload is a bare variable: use the ``wrapper({...})`` call sites of the enclosing function."""
        head = text[max(0, pos - 300):pos]
        name = None
        for regx in FUNC_NAME_RES:
            m = regx.search(head)
            if m:
                name = m.group(1)
                break
        if not name or name in ("function", "return"):
            return []
        pairs, sites = [], 0
        for number, brace in self.call_sites(name):
            found = object_at(self.texts[number], brace)
            if found:
                pairs.extend(found)
                sites += 1
                if sites >= MAX_CALL_SITES:
                    break
        return pairs

    def call_sites(self, name):
        """``[(text number, position of "{")]`` of the calls ``name({...})``.

        One pass over all files builds the index: the per-API search compiled a new expression for every API and
        scanned every file again (982 APIs x 3 MB = 6 minutes on one real site)."""
        if self._sites is None:
            self._sites = defaultdict(list)
            for number, text in enumerate(self.texts):
                for m in CALL_OPEN_RE.finditer(text):
                    bucket = self._sites[m.group(1)]
                    if len(bucket) < MAX_SITE_CANDIDATES:
                        bucket.append((number, m.end() - 1))
        return self._sites.get(name, ())

    def violent_method(self, text):
        """Last resort: quoted object keys (``"id":``) inside the call -> ``[names, values]``.

        Only keys are taken: a quoted word that is a *value* (``token:"abc"``) or a module id
        (``n("zzzz")``) says nothing about parameter names."""
        names = []
        for word in re.findall(r'"([A-Za-z_]\w{1,29})"\s*:', text):
            lowered = word.lower()
            if lowered not in self.blacklist_param and lowered not in JS_NOISE and word not in names:
                names.append(word)
        names = names[:MAX_VIOLENT]
        return [names, [self.creatAlpha(3) for _ in names]]

    # -------------------------------------------------------------- per API
    def option_for(self, path, success):
        kinds, params, segments = [], [], []
        known_empty = False  # some call spells out its payload, so "no parameters" is a fact
        for number, begin, end, literal in self.hits_for(path):
            text = self.texts[number]
            kind, pairs, structured, segment = self.params_at(text, begin, end, literal)
            if kind:
                kinds.append(kind)
            params.extend(pairs)
            known_empty = known_empty or structured
            if segment:
                segments.append(segment)
        for endpoint in self.ast_hits(path):  # what the syntax tree read from the call itself
            if endpoint.method:
                kinds.append("post" if endpoint.method in ("POST", "PUT", "PATCH") else "get")
            for group in ("query", "body"):
                for name, literal in endpoint.params.get(group, []):
                    params.append((name, "v" if literal is None else (literal if re.fullmatch(r"-?\d+(\.\d+)?", literal) else '"%s"' % literal)))
            known_empty = known_empty or endpoint.structured
        kind = "post" if "post" in kinds else ("get" if kinds else ("post" if success == 2 else "get"))

        seen, entries = set(), []
        for name, value in params:
            if name not in seen:
                seen.add(name)
                entries.append({"name": name, "default": self.default_for(name, value)})
        if not entries and segments and not known_empty:
            names, values = self.violent_method("\n".join(segments))
            entries = [{"name": n, "default": v} for n, v in zip(names, values)]
        return {"type": kind, "post": entries if kind == "post" else [], "get": entries if kind == "get" else []}

    def FuzzerCollect(self):
        options = peek_options()
        self.fileext = (getattr(options, "filenameextension", None) or "") if options is not None else ""
        db = DatabaseType(self.projectTag)
        try:
            self.load()
        except Exception as e:
            self.log.error("[Err] %s" % e)
            return
        apis = list(db.liveApis()) + list(db.sensitiveApis())  # the destructive-looking ones are parsed, not requested
        with db.db().transaction():
            for api in apis:
                try:
                    option = self.option_for(api["path"], api["success"])
                except Exception as e:  # one odd file must not cost the other APIs their parameters
                    self.log.error("[Err] %s" % e)
                    option = {"type": "post" if api["success"] == 2 else "get", "post": [], "get": []}
                db.setApiOption(api["id"], json.dumps(option, indent=4, ensure_ascii=False))
        self.log.debug("FuzzerParam: %d APIs processed" % len(apis))
