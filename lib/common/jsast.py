#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""AST based discovery of the HTTP calls inside (minified) JavaScript.

The regular expressions of ``ApiCollect`` only see ``x.get("/a",`` shaped text.  Real bundles write the same
thing as ``` x.post(`/api/${e}/save`, {id:t.id}) ```, ``fetch(base+"/a", {method:"POST", body:JSON.stringify({a:1})})``,
``request({url:"/a", method:"post", data:{...}})``, ``$.ajax({...})`` or ``xhr.open("POST", "/a")``.

How it works - fast and without ever running the target's code:

1. a few *bounded* regular expressions only locate **seeds** (``.post(``, ``fetch(``, ``url:`` ...), so a multi-MB
   one-line bundle costs one linear scan;
2. ``tree-sitter`` parses the file once (about 0.1 s per MB) and each seed is turned into the call or
   config object around it;
3. a small constant folder evaluates the URL argument (string literals, ``+``, template strings, ``.concat``,
   file level ``var x = "..."`` constants); what cannot be known becomes the placeholder ``{}``;
4. the HTTP method and the parameter names come from the call itself (``post`` / ``{method:"PUT"}``,
   the data object, ``{params:{...}}``, ``JSON.stringify({...})``, the query string of the URL).

``tree-sitter`` is optional: without it :func:`available` is ``False`` and :func:`analyze` returns nothing,
so the regular expression pipeline keeps working exactly as before.
"""

import os
import re
import threading
from collections import namedtuple

try:  # optional dependency
    import tree_sitter_javascript as _tsjs
    from tree_sitter import Language, Parser, Query, QueryCursor
    _LANGUAGE = Language(_tsjs.language())
    _CONST_QUERY = Query(_LANGUAGE, '(variable_declarator name: (identifier) @n '
                                    'value: [(string) (template_string) (binary_expression)] @v)')
    AVAILABLE = True
except Exception:  # noqa: BLE001 - any import problem simply disables the AST path
    _LANGUAGE = None
    AVAILABLE = False

MAX_BYTES = 40 * 1024 * 1024  # never parse something bigger than this
MAX_SEEDS = 20000             # per file
PLACEHOLDER = "{}"
MAX_FOLD_DEPTH = 24
MAX_FOLD_LENGTH = 600

# A discovered request.  ``params`` maps a group ("query" / "body") to ``[(name, literal default or None)]``.
# ``structured``: the call spells its payload out (even as ``{}``), so "no parameters" is a fact, not a gap.
Endpoint = namedtuple("Endpoint", "method url template params kind structured")
# ``ok`` is false when the file did not parse cleanly: the caller should then also use its regular expressions.
Analysis = namedtuple("Analysis", "endpoints base_urls ok")

HTTP_VERBS = {"get": "GET", "post": "POST", "put": "PUT", "delete": "DELETE", "del": "DELETE", "patch": "PATCH",
              "head": "HEAD", "options": "OPTIONS", "getjson": "GET", "postjson": "POST"}
GENERIC_CALLS = {"request", "ajax", "fetch", "axios", "http", "$http", "$ajax", "xhr", "send", "api", "fly", "ky"}
METHOD_NAMES = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}
CONFIG_SIBLINGS = {"method", "type", "data", "params", "body", "headers", "responsetype", "datatype",
                   "contenttype", "timeout", "query", "json", "withcredentials"}
# ``map.get("a/b")``, ``storage.get(...)``: containers, not HTTP clients
NOT_CLIENTS = {"map", "cache", "store", "storage", "localstorage", "sessionstorage", "cookies", "cookie", "params",
               "searchparams", "headers", "formdata", "urlsearchparams", "weakmap", "set", "state", "getters",
               "$store", "route", "$route", "query", "env", "i18n", "$t", "config", "options", "settings", "refs",
               "$refs", "dataset", "attrs", "props", "meta", "mapcache", "registry", "history"}
DATA_KEYS = ("data", "body", "json", "form", "payload")
QUERY_KEYS = ("params", "query", "qs", "searchparams")

# seeds: ``.get(`` / ``.post(`` ..., a bare ``fetch(`` / ``axios(`` / ``request(``, and ``url:`` / ``baseURL:``
CALL_SEED_RE = re.compile(rb'(?:\.\s*(get|post|put|delete|del|patch|head|options|request|ajax|open|getJSON|postJSON)'
                          rb'|(?<![\w$.])(fetch|axios|request|ajax|\$http|\$ajax|http|api))\s*\(')
CONFIG_SEED_RE = re.compile(rb'(?<![\w$])(?:url|baseURL|baseUrl)["\']?\s*:')
# ``host + "/api/users/export"`` that is NOT an argument of a request call: stored in a variable / property
# (an upload ``action``, a download link, ``url: host + "/a/b"`` of a wrapper).  Left side must be a name, a member or a
# call result - never a string literal - and the path needs two segments so ``""+i+"/page"`` is left alone.
CONCAT_PATH_RE = re.compile(rb'[\w$\])]\s*\+\s*(["\'])(/[\w\-.~]+(?:/[\w\-.~:{}]+)+/?(?:\?[^"\'\s\\]{0,100})?)\1')

_ESCAPE_RE = re.compile(r'\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(.))', re.S)
_SIMPLE_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_LOCAL = threading.local()  # a tree-sitter Parser must not be used by two threads at once


def available():
    """``False`` without tree-sitter, or when ``PACKER_FUZZER_NO_AST=1`` switches the AST path off."""
    return AVAILABLE and not os.environ.get("PACKER_FUZZER_NO_AST")


def _parser():
    parser = getattr(_LOCAL, "parser", None)
    if parser is None:
        parser = _LOCAL.parser = Parser(_LANGUAGE)
    return parser


def _unescape(raw):
    if "\\" not in raw:
        return raw

    def one(m):
        if m.group(1) or m.group(2) or m.group(3):
            try:
                return chr(int(m.group(1) or m.group(2) or m.group(3), 16))
            except (ValueError, OverflowError):
                return ""
        char = m.group(4)
        return _SIMPLE_ESCAPES.get(char, char)

    return _ESCAPE_RE.sub(one, raw)


def _text(node):
    return node.text.decode("utf-8", "replace")


class _Folder(object):
    """Evaluates the URL-ish expressions of one file.  Unknown parts become ``{}``."""

    def __init__(self, root):
        self.root = root
        self._consts = None

    # --- file level constants:  var BASE = "/api";  const A = BASE + "/x"
    def consts(self):
        """``{name: value node}`` of the declarations whose value is a string / template / concatenation.

        A tree-sitter *query* does the filtering inside the C library (about 10x faster than walking every
        node from Python on a multi-MB bundle).  A name that is declared more than once is dropped: a minified
        ``n`` is declared a hundred times and is not a constant."""
        if self._consts is None:
            self._consts = {}
            captures = QueryCursor(_CONST_QUERY).captures(self.root)
            seen, ambiguous = set(), set()
            for name, value in zip(captures.get("n", []), captures.get("v", [])):
                key = name.text.decode("utf-8", "replace")
                if key in seen:
                    ambiguous.add(key)
                else:
                    seen.add(key)
                    self._consts[key] = value
            for key in ambiguous:
                self._consts.pop(key, None)
        return self._consts

    def fold(self, node, depth=0):
        """Folded string of ``node`` or ``None`` when nothing of it is known."""
        if node is None or depth > MAX_FOLD_DEPTH:
            return None
        kind = node.type
        if kind == "string":
            return _unescape(_text(node)[1:-1])
        if kind == "number":
            return _text(node)
        if kind == "template_string":
            parts = []
            for child in node.children:
                if child.type in ("string_fragment", "string_content"):
                    parts.append(_text(child))
                elif child.type == "escape_sequence":
                    parts.append(_unescape(_text(child)))
                elif child.type == "template_substitution":
                    inner = child.named_children[0] if child.named_children else None
                    parts.append(self.fold(inner, depth + 1) or PLACEHOLDER)
            return "".join(parts)
        if kind == "parenthesized_expression":
            return self.fold(node.named_children[0], depth + 1) if node.named_children else None
        if kind == "sequence_expression":
            return self.fold(node.named_children[-1], depth + 1) if node.named_children else None
        if kind == "binary_expression":
            op = node.child_by_field_name("operator")
            if op is not None and _text(op) == "+":
                left = self.fold(node.child_by_field_name("left"), depth + 1)
                right = self.fold(node.child_by_field_name("right"), depth + 1)
                if left is None and right is None:
                    return None
                return (left if left is not None else PLACEHOLDER) + (right if right is not None else PLACEHOLDER)
            return None
        if kind == "identifier":
            value = self.consts().get(_text(node))
            return self.fold(value, depth + 1) if value is not None else None
        if kind == "call_expression":  # "a".concat(b, "c")
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type == "member_expression":
                prop = fn.child_by_field_name("property")
                if prop is not None and _text(prop) == "concat":
                    base = self.fold(fn.child_by_field_name("object"), depth + 1)
                    if base is None:
                        return None
                    args = node.child_by_field_name("arguments")
                    return base + "".join((self.fold(a, depth + 1) or PLACEHOLDER) for a in (args.named_children if args else []))
            return None
        if kind == "conditional_expression":
            return self.fold(node.child_by_field_name("consequence"), depth + 1) or \
                self.fold(node.child_by_field_name("alternative"), depth + 1)
        return None


def _key_name(node):
    if node.type in ("property_identifier", "identifier", "shorthand_property_identifier"):
        return _text(node)
    if node.type == "string":
        return _unescape(_text(node)[1:-1])
    if node.type == "number":
        return _text(node)
    return None


def _pairs(obj):
    """``{lowercase key: value node}`` of an object literal (spreads and computed keys are skipped)."""
    result = {}
    for child in obj.named_children:
        if child.type == "pair":
            key = child.child_by_field_name("key")
            name = _key_name(key) if key is not None else None
            if name is not None:
                result.setdefault(name.lower(), (name, child.child_by_field_name("value")))
        elif child.type == "shorthand_property_identifier":
            result.setdefault(_text(child).lower(), (_text(child), None))
    return result


def _object_params(node, folder):
    """``[(name, literal)]`` of an object literal / ``JSON.stringify({...})`` / ``qs.stringify({...})``."""
    if node is None:
        return []
    if node.type == "call_expression":
        fn = node.child_by_field_name("function")
        args = node.child_by_field_name("arguments")
        if fn is not None and args is not None and fn.type == "member_expression" and args.named_children:
            prop = fn.child_by_field_name("property")
            if prop is not None and _text(prop) in ("stringify", "serialize", "from", "assign"):
                return _object_params(args.named_children[0], folder)
        return []
    if node.type == "new_expression":  # new URLSearchParams({a:1}) / new FormData()
        args = node.child_by_field_name("arguments")
        if args is not None and args.named_children:
            return _object_params(args.named_children[0], folder)
        return []
    if node.type == "parenthesized_expression" and node.named_children:
        return _object_params(node.named_children[0], folder)
    if node.type != "object":
        return []
    out = []
    for name, value in _pairs(node).values():
        literal = None
        if value is not None and value.type in ("string", "number"):
            literal = folder.fold(value)
        out.append((name, literal))
    return out


def _query_string_params(url):
    """Names in the literal query string of a folded url (``/a?id=1&b=`` -> ``id``, ``b``)."""
    if "?" not in url:
        return []
    query = url.split("?", 1)[1].split("#")[0]
    names = []
    for part in query.split("&"):
        name = part.split("=", 1)[0]
        if name and PLACEHOLDER not in name and re.fullmatch(r"[\w\-.\[\]]+", name) and name not in names:
            names.append(name)
    return names


def _merge(params, group, items):
    seen = {n for n, _ in params.get(group, [])}
    for name, literal in items:
        if name not in seen:
            seen.add(name)
            params.setdefault(group, []).append((name, literal))


def _config(obj, folder):
    """``(url, method, params, base)`` read from a request config object ``{url, method, data, params, baseURL}``."""
    pairs = _pairs(obj)
    url = method = base = None
    params = {}
    if "url" in pairs and pairs["url"][1] is not None:
        url = folder.fold(pairs["url"][1])
    for key in ("method", "type"):
        if key in pairs and pairs[key][1] is not None:
            value = folder.fold(pairs[key][1])
            if value and value.upper() in METHOD_NAMES:
                method = value.upper()
                break
    for key in ("baseurl",):
        if key in pairs and pairs[key][1] is not None:
            base = folder.fold(pairs[key][1])
    for key in DATA_KEYS:
        if key in pairs:
            _merge(params, "body", _object_params(pairs[key][1], folder))
    for key in QUERY_KEYS:
        if key in pairs:
            _merge(params, "query", _object_params(pairs[key][1], folder))
    return url, method, params, base


def _looks_like_url(url):
    if not url or PLACEHOLDER == url:
        return False
    stripped = url.replace(PLACEHOLDER, "")
    if "/" not in stripped and not stripped.startswith(("http", "?")):
        return False
    return bool(re.search(r"[A-Za-z0-9_]", stripped))


def _callee(fn):
    """``(property or identifier name, lowercase)`` of the callee of a call."""
    if fn.type == "member_expression":
        prop = fn.child_by_field_name("property")
        return _text(prop) if prop is not None else ""
    if fn.type == "identifier":
        return _text(fn)
    return ""


def _from_call(call, folder):
    fn = call.child_by_field_name("function")
    args_node = call.child_by_field_name("arguments")
    if fn is None or args_node is None:
        return None
    args = args_node.named_children
    name = _callee(fn)
    lowered = name.lower()
    if not args:
        return None
    if fn.type == "member_expression":
        receiver = fn.child_by_field_name("object")
        if receiver is not None and _text(receiver).lower().split(".")[-1] in NOT_CLIENTS:
            return None
    method, params, kind, url_node = None, {}, "call", None
    config = None
    structured = False

    if lowered == "open" and fn.type == "member_expression":  # xhr.open("POST", "/a")
        verb = folder.fold(args[0])
        if not verb or verb.upper() not in METHOD_NAMES or len(args) < 2:
            return None
        method, url_node, kind = verb.upper(), args[1], "xhr"
    elif lowered in HTTP_VERBS:
        method = HTTP_VERBS[lowered]
        url_node = args[0]
        if url_node.type == "object":  # api.get({url: ..., params: ...})
            config = url_node
        rest = args[1:]
        if method in ("GET", "HEAD", "DELETE", "OPTIONS"):
            # axios: get(url, {params}) / jQuery: $.get(url, {a: 1})
            if rest:
                structured = structured or rest[0].type == "object"
                if rest[0].type == "object":
                    pairs = _pairs(rest[0])
                    if QUERY_KEYS[0] in pairs or "headers" in pairs or "responsetype" in pairs or "timeout" in pairs \
                            or "data" in pairs:
                        cfg = _config(rest[0], folder)
                        _merge(params, "query", cfg[2].get("query", []))
                        _merge(params, "body", cfg[2].get("body", []))
                    else:
                        _merge(params, "query", _object_params(rest[0], folder))
        else:
            if rest:
                structured = structured or rest[0].type in ("object", "call_expression")
                _merge(params, "body", _object_params(rest[0], folder))
            if len(rest) > 1 and rest[1].type == "object":
                cfg = _config(rest[1], folder)
                _merge(params, "query", cfg[2].get("query", []))
    elif lowered in GENERIC_CALLS or lowered == "request":
        kind = "fetch" if lowered == "fetch" else "call"
        if args[0].type == "object":
            config = args[0]
        else:
            url_node = args[0]
            if len(args) > 1 and args[1].type == "object":
                config = args[1]
    else:
        return None

    base = None
    if config is not None:
        url, cfg_method, cfg_params, base = _config(config, folder)
        structured = structured or bool(set(_pairs(config)) & set(DATA_KEYS + QUERY_KEYS))
        method = cfg_method or method
        for group, items in cfg_params.items():
            _merge(params, group, items)
        if config.type == "object" and "body" in _pairs(config):
            pass
        if url_node is None or url_node is config:
            folded = url
        else:
            folded = folder.fold(url_node)
        kind = kind if url_node is not None and url_node is not config else "config"
    else:
        folded = folder.fold(url_node) if url_node is not None else None
    if folded is None or not _looks_like_url(folded):
        return None
    if base and not folded.startswith(("http", "//")):
        folded = base.rstrip("/") + "/" + folded.lstrip("/")
    method = method or "GET"
    if method in ("GET", "HEAD") and "body" in params:  # jQuery / fetch: the data of a GET is the query string
        _merge(params, "query", params.pop("body"))
    _merge(params, "query", [(n, None) for n in _query_string_params(folded)])
    return folded, method, params, kind, structured


def _enclosing(root, pos, node_type):
    node = root.descendant_for_byte_range(pos, pos + 1)
    while node is not None and node.type != node_type:
        node = node.parent
    return node


def analyze(data):
    """Find the HTTP calls of one JS file (``bytes``): ``Analysis(endpoints, base_urls)``."""
    if not available() or not data or len(data) > MAX_BYTES:
        return Analysis([], [], False)
    if isinstance(data, str):
        data = data.encode("utf-8", "replace")
    call_seeds = [m for m in CALL_SEED_RE.finditer(data)]
    config_seeds = [m for m in CONFIG_SEED_RE.finditer(data)]
    concat = [m.group(2).decode("utf-8", "replace") for m in CONCAT_PATH_RE.finditer(data)]
    if not call_seeds and not config_seeds:
        return Analysis(_url_endpoints(concat, {}), [], True)
    tree = _parser().parse(data)
    root = tree.root_node
    folder = _Folder(root)
    found, bases, seen_nodes = {}, [], set()

    def record(folded, method, params, kind, structured=False):
        key = (method, folded)
        if key not in found:
            found[key] = Endpoint(method, _cut_template(folded), folded, params, kind, structured)
        else:  # the same endpoint called from several places: keep every parameter name
            for group, items in params.items():
                _merge(found[key].params, group, items)

    for m in call_seeds[:MAX_SEEDS]:
        pos = m.start(1) if m.group(1) else m.start(2)
        call = _enclosing(root, pos, "call_expression")
        if call is None or call.id in seen_nodes:
            continue
        fn = call.child_by_field_name("function")
        if fn is None or not (fn.start_byte <= pos < fn.end_byte):
            continue
        seen_nodes.add(call.id)
        result = _from_call(call, folder)
        if result:
            record(*result)
    for m in config_seeds[:MAX_SEEDS]:
        pair = _enclosing(root, m.end() - 1, "pair")
        if pair is None:
            continue
        obj = pair.parent
        if obj is None or obj.type != "object":
            continue
        key = pair.child_by_field_name("key")
        key_name = (_key_name(key) or "").lower() if key is not None else ""
        if key_name in ("baseurl",):
            value = folder.fold(pair.child_by_field_name("value"))
            if value and value not in bases and 0 < len(value) < 120:
                bases.append(value)
            continue
        if key_name != "url" or obj.id in seen_nodes:
            continue
        parent = obj.parent
        in_call = parent is not None and parent.type == "arguments"
        if in_call:  # handled (or rejected) by the call it belongs to
            continue
        pairs = _pairs(obj)
        if not (set(pairs) & CONFIG_SIBLINGS):
            continue  # a plain {url: "/img.png"} data object
        url, method, params, base = _config(obj, folder)
        if url and _looks_like_url(url):
            if base and not url.startswith(("http", "//")):
                url = base.rstrip("/") + "/" + url.lstrip("/")
            method = method or "GET"
            if method in ("GET", "HEAD") and "body" in params:
                _merge(params, "query", params.pop("body"))
            _merge(params, "query", [(n, None) for n in _query_string_params(url)])
            record(url, method, params, "config", bool(set(pairs) & set(DATA_KEYS + QUERY_KEYS)))
    return Analysis(list(found.values()) + _url_endpoints(concat, found), bases, not root.has_error)


def _url_endpoints(paths, found):
    """Endpoints (method unknown) for the ``host + "/a/b"`` strings that no request call already explains."""
    known = {url for (_, url) in found}
    out = {}
    for raw in paths:
        path = _unescape(raw)
        if path in known or path in out or not _looks_like_url(path):
            continue
        out[path] = Endpoint("", _cut_template(path), path, {"query": [(n, None) for n in _query_string_params(path)]}, "url", False)
    return list(out.values())


def _cut_template(folded):
    """The part of a folded url that is certain.

    A leading placeholder is the base address variable (``baseUrl + "/a/b"``) and is dropped; the rest is cut at
    the next placeholder (``{}/a/{}/b`` -> ``/a/``, ``/a/{}`` -> ``/a/``)."""
    while folded.startswith(PLACEHOLDER):
        folded = folded[len(PLACEHOLDER):]
    cut = folded.find(PLACEHOLDER)
    return folded if cut < 0 else folded[:cut]


_CACHE = {}


def analyze_file(path):
    """:func:`analyze` of a file on disk, remembered by (path, size, mtime): ApiCollect and FuzzParam read the
    same downloaded files one after the other and must not parse them twice.  Never raises: a file that cannot
    be read or analysed yields ``Analysis([], [], False)`` and the caller falls back to its regular expressions."""
    try:
        stat = os.stat(path)
        key = (stat.st_size, stat.st_mtime_ns)
    except OSError:
        return Analysis([], [], False)
    hit = _CACHE.get(path)
    if hit is not None and hit[0] == key:
        return hit[1]
    try:
        with open(path, "rb") as f:
            result = analyze(f.read())
    except Exception:  # noqa: BLE001 - one odd file must not cost the other files their analysis
        result = Analysis([], [], False)
    _CACHE[path] = (key, result)
    return result


def prefetch(paths, workers=None):
    """Analyse many files in parallel (tree-sitter parses outside the GIL: about 2x on four cores)."""
    if not available():
        return
    todo = [p for p in paths if p not in _CACHE]
    if len(todo) < 2:
        return
    workers = workers or min(4, os.cpu_count() or 1)
    if workers < 2:
        return
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # biggest first: the long jobs start early and the pool is not left waiting for one huge file at the end
        list(pool.map(analyze_file, sorted(todo, key=_size, reverse=True)))


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def clear_cache():
    _CACHE.clear()
