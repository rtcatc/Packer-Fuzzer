#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Recover the lazily loaded (code split) chunks of webpack bundles."""

import os
import re
from urllib.parse import urljoin, urlparse

from lib.Database import DatabaseType
from lib.DownloadJs import DownloadJs
from lib.common.CreatLog import creatLog
from lib.common.groupBy import GroupBy
from lib.common.readConfig import ReadConfig
from lib.common.jsexpr import JSExprError, chunk_id_values, evaluate, object_keys, tokenize
from lib.common.utils import Utils

BRUTE_FORCE_RANGE = 500  # chunk ids 0..499 are probed per known chunk file
PROBE_RANGE = 1000       # ids probed when the loader expression does not list every chunk
MAX_EXPRESSION = 30000

CREATE_SCRIPT_RE = re.compile(r'createElement\(\s*["\']script["\']\s*\)')
# webpack 4:  <runtime>.p+"static/js/"+({}[e]||e)+"."+{0:"a1b2"}[e]+".js"    (also the unminified "p + ""  + ...")
W4_HEAD_RE = re.compile(r'[\w$]\.p\s*\+\s*(?=["\'`(\w])')
# webpack 5:  <runtime>.u=function(e){return "static/js/"+e+"."+{...}[e]+".js"}   /   .u=e=>"..."
# whitespace and comments (unminified bundles keep "// return url for filenames based on template" between "{" and "return")
GAP = r'(?:\s+|//[^\n]*(?:\n|$)|/\*[^*]*\*+(?:[^/*][^*]*\*+)*/)*'
W5_HEAD_RE = re.compile(r'\.u\s*=\s*(?:function\s*\(\s*(\w+)\s*\)\s*\{' + GAP + r'return\s*|\(\s*(\w+)\s*\)\s*=>\s*(\{' + GAP + r'return\s*)?|(\w+)\s*=>\s*(\{' + GAP + r'return\s*)?)')
PUBLIC_PATH_RE = re.compile(r'[\w$]\.p\s*=\s*"([^"]*)"')
CHUNK_FILE_RE = re.compile(r'^(?:[^.]+\.)?(\d+)(\.[\w-]+(?:\.chunk)?\.js)$')
ENDS_WITH_JS_RE = re.compile(r'\.js\s*["\'`]\s*\)*\s*$')
# ids the code asks for:  n.e(314)   __webpack_require__.e("src_a_js")   n.e(/* import() */ "vendors~c")
CHUNK_CALL_RE = re.compile(r'[\w$]\.e\(\s*(?:/\*.*?\*/\s*)?("(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|\d+)\s*\)')
UNKNOWN_ID = 987654321  # an id no real chunk has: used to tell "complete map" from "open expression"

# Vite / Rollup / esbuild: no loader function, the code simply names its chunks in string literals
#   import("./util-Ab12Cd.js")      import{a as b}from"./vendor-Ef34.js"
#   const __vite__mapDeps=(i,m=__vite__mapDeps,d=(m.f||(m.f=["assets/a-X1.js","assets/b-Y2.css"])))=>i.map(i=>d[i])
DYNAMIC_IMPORT_RE = re.compile(r'\bimport\(\s*(?:/\*.*?\*/\s*)?["\']([^"\'\s\\$`]{1,200}\.m?js)(?:\?[^"\'\s]*)?["\']')
STATIC_IMPORT_RE = re.compile(r'\bfrom\s*["\'](\.{0,2}/[^"\'\s\\$`]{1,200}\.m?js)(?:\?[^"\'\s]*)?["\']')
MAP_DEPS_RE = re.compile(r'__vite__mapDeps\s*=')
LITERAL_JS_RE = re.compile(r'"([^"\\\s$`]{1,200}?\.m?js)"')
MAX_STATIC_REFS = 1500  # per scan: a safety net, real sites name a few hundred chunks at most


def static_chunk_refs(text):
    """Script files the code names in plain string literals (import() calls, ESM imports, Vite's mapDeps)."""
    found = {}
    for m in DYNAMIC_IMPORT_RE.finditer(text):
        found[m.group(1)] = None
    for m in STATIC_IMPORT_RE.finditer(text):
        found[m.group(1)] = None
    for m in MAP_DEPS_RE.finditer(text):
        window = text[m.end():m.end() + 600]
        start = window.find("[")
        if start < 0:
            continue
        begin = m.end() + start
        end = scan_expression(text, begin)
        for literal in LITERAL_JS_RE.findall(text[begin:end]):
            found[literal] = None
    return list(found)


def static_ref_urls(importer_url, literal, page_url=None):
    """Candidate URLs of one literal, most likely first (the browser resolves ``./x.js`` against the importer).

    A bare ``assets/x.js`` (Vite's mapDeps) is relative to the site's ``base``: when the importer lives inside
    the same folder name (``/app/assets/index.js``) the base is everything before it.
    """
    importer = urlparse(importer_url)
    if literal.startswith(("./", "../")) or (literal.startswith("/") and not literal.startswith("//")):
        return [urljoin(importer_url, literal)]
    if "://" in literal or literal.startswith("//"):
        return []  # a library on someone else's CDN: nothing of the target's own code in it
    candidates = []
    first = literal.split("/", 1)[0]
    cut = importer.path.rfind("/" + first + "/")
    if cut >= 0:
        candidates.append(urljoin(importer_url, importer.path[:cut + 1] + literal))
    candidates.append(urljoin(importer_url, literal))
    if page_url:
        candidates.append(urljoin(page_url if page_url.endswith("/") else page_url.rsplit("/", 1)[0] + "/", literal))
    return list(dict.fromkeys(candidates))


def scan_expression(text, start):
    """End index of the JS expression that begins at ``start`` (quote and bracket aware)."""
    depth = 0
    quote = None
    i = start
    while i < len(text) and i - start < MAX_EXPRESSION:
        c = text[i]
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
            if depth == 0:
                return i
            depth -= 1
        elif depth == 0 and c in ";,":
            return i
        elif depth == 0 and c == "\n" and not text[start:i].rstrip().endswith(("+", "?", ":", "|", "&")):
            return i  # a line break ends the expression, unless it is a formatted "a +\n b"
        i += 1
    return i


def infer_variable(expression):
    """Name of the chunk-id parameter used inside ``expression``."""
    index = re.search(r'\[\s*([A-Za-z_$][\w$]*)\s*\]', expression)
    if index:
        return index.group(1)
    try:
        tokens = tokenize(expression)
    except JSExprError:
        return "e"
    names = []
    for n, (kind, val) in enumerate(tokens):
        if kind != "id" or val in ("undefined", "null", "true", "false", "NaN", "String", "Number"):
            continue
        is_key = n + 1 < len(tokens) and tokens[n + 1] == ("op", ":") and tokens[n - 1] in (("op", "{"), ("op", ","))
        is_method = n > 0 and tokens[n - 1] == ("op", ".")
        if not is_key and not is_method and val not in names:
            names.append(val)
    return names[0] if names else "e"


def chunk_expressions(text):
    """Yield ``(variable, expression)`` for every chunk-url expression found in a loader."""
    for m in W4_HEAD_RE.finditer(text):
        expression = text[m.end():scan_expression(text, m.end())].strip()
        if ENDS_WITH_JS_RE.search(expression) and len(expression) < MAX_EXPRESSION:
            yield infer_variable(expression), expression
    for m in W5_HEAD_RE.finditer(text):
        variable = m.group(1) or m.group(2) or m.group(4)
        expression = text[m.end():scan_expression(text, m.end())].strip()
        if ".js" in expression:
            yield variable, expression


def evaluate_chunks(variable, expression, extra_ids=()):
    """Relative chunk file names produced by ``expression`` (e.g. ``static/js/0.a1b2.js``).

    Ids come from the object literals inside the expression plus ``extra_ids`` (the ids
    the code passes to ``n.e(...)``).
    """
    ids = {}
    for chunk_id in list(chunk_id_values(object_keys(expression))) + list(extra_ids):
        ids.setdefault(str(chunk_id), chunk_id)
    names = []
    for chunk_id in ids.values():
        try:
            name = evaluate(expression, {variable: chunk_id})
        except JSExprError:
            continue
        if isinstance(name, str) and "undefined" not in name and name not in names:
            names.append(name)
    return names


def is_open(variable, expression):
    """True when the expression yields a file name for ids it does not list.

    ``"js/"+e+".85be2d.js"`` or ``({11:"group-x"}[e]||e)+".js"`` do not enumerate their
    chunks (numeric ids simply pass through), whereas a ``{4:"68229fc2",...}[e]`` hash
    map lists every chunk and evaluates to ``undefined`` for any other id.
    """
    try:
        name = evaluate(expression, {variable: UNKNOWN_ID})
    except JSExprError:
        return False
    return isinstance(name, str) and "undefined" not in name


def probe_names(variable, expression, exclude=()):
    """File names for the ids ``0..PROBE_RANGE-1`` (to be checked against the server)."""
    names = []
    for chunk_id in range(ReadConfig().getInt("recover", "probe_range", PROBE_RANGE)):
        try:
            name = evaluate(expression, {variable: chunk_id})
        except JSExprError:
            return []
        if isinstance(name, str) and name not in exclude and name not in names:
            names.append(name)
    return names


def referenced_chunk_ids(text):
    """Chunk ids that the code loads (``n.e(314)``); numeric ones as int, named ones as str."""
    ids = []
    for raw in CHUNK_CALL_RE.findall(text):
        value = int(raw) if raw.isdigit() else raw[1:-1]
        if value not in ids:
            ids.append(value)
    return ids


def public_path(text):
    m = PUBLIC_PATH_RE.search(text)
    return m.group(1) if m else None


def chunk_urls(loader_url, relative_name, public=None):
    """Candidate URLs for one chunk, most likely first.

    1. webpack's ``publicPath`` + the path in the expression,
    2. the loader's own folder + the path (``publicPath: 'auto'``),
    3. the loader's folder + the bare file name (all chunks next to the loader).
    """
    candidates = []
    if public is not None:
        candidates.append(urljoin(urljoin(loader_url, public or "."), relative_name))
    candidates.append(urljoin(loader_url, relative_name))
    candidates.append(urljoin(loader_url, os.path.basename(relative_name)))
    return list(dict.fromkeys(candidates))


MAX_ROUNDS = 10


class Loader(object):
    """One chunk-url expression found in a webpack runtime file."""

    def __init__(self, path, variable, expression, public):
        self.path = path
        self.variable = variable
        self.expression = expression
        self.public = public
        self.seen = set()  # relative chunk names already handled
        self.split_id = None


class RecoverSpilt():

    def __init__(self, projectTag, options, probe=True):
        """``probe=False`` is the passive mode: only the chunks the code itself names (runtime map,
        ``n.e(id)`` calls) are fetched - exactly what a browser would load - and the id guessing
        (``probeOpenLoader`` / ``checkSpiltingTwice``, up to ~1500 requests) is skipped."""
        self.projectTag = projectTag
        self.options = options
        self.probe = probe
        self.db = DatabaseType(projectTag)
        self.remoteFileURLs = []
        self._ids_cache = {}
        self.log = creatLog().get_logger()

    # ------------------------------------------------------------- map based
    def findLoaders(self, jsFilePath):
        with open(jsFilePath, 'r', encoding='UTF-8', errors="ignore") as f:  # 防编码报错
            text = f.read()
        if not CREATE_SCRIPT_RE.search(text):
            return []
        self.log.info(Utils().tellTime() + Utils().getMyWord("{maybe_have_codesplit}") + Utils().getFilename(jsFilePath))
        public = public_path(text)
        return [Loader(jsFilePath, variable, expression, public)
                for variable, expression in dict.fromkeys(chunk_expressions(text))]

    def referencedIds(self):
        """Every chunk id requested by any downloaded file (cached per file)."""
        ids = {}
        for path in self.db.projectFiles():
            if path not in self._ids_cache:
                with open(path, 'r', encoding='UTF-8', errors="ignore") as f:
                    self._ids_cache[path] = referenced_chunk_ids(f.read())
            for chunk_id in self._ids_cache[path]:
                ids.setdefault(str(chunk_id), chunk_id)
        return list(ids.values())

    def jsCodeCompile(self, loader, ids=()):
        """Download the chunks ``loader`` yields for ``ids`` that were not fetched yet; returns how many."""
        try:
            jsUrlPath = self.db.getJsUrlFromDB(os.path.basename(loader.path))
            if not jsUrlPath:
                return 0
            base = jsUrlPath.split('§§§')[0]
            names = [n for n in evaluate_chunks(loader.variable, loader.expression, ids) if n not in loader.seen]
            return self._download(loader, base, names)
        except Exception as e:
            self.log.error("[Err] %s" % e)
            return 0

    def _download(self, loader, base, names):
        if not names:
            return 0
        self.log.info(Utils().tellTime() + Utils().getMyWord("{get_codesplit}"))
        loader.seen.update(names)
        if loader.split_id is None:
            loader.split_id = self.db.addJsSplitTree(loader.expression, os.path.basename(loader.path))
        groups = [chunk_urls(base, name, loader.public) for name in names]
        self.log.info(Utils().tellTime() + Utils().getMyWord("{run_codesplit_s}") + str(len(groups)))
        DownloadJs([], self.options).downloadAlternatives(groups, self.projectTag, loader.split_id)
        self.log.debug("jscodecomplie模块正常")
        return len(groups)

    def probeOpenLoader(self, loader):
        """Last resort for ``"js/"+e+".hash.js"`` loaders whose code never names a chunk id."""
        jsUrlPath = self.db.getJsUrlFromDB(os.path.basename(loader.path))
        if not jsUrlPath or not is_open(loader.variable, loader.expression):
            return 0
        base = jsUrlPath.split('§§§')[0]
        guesses = probe_names(loader.variable, loader.expression, exclude=loader.seen)
        urls = {chunk_urls(base, n, loader.public)[0]: n for n in guesses}
        hits = GroupBy(list(urls), self.options).start(early_stop=False)
        return self._download(loader, base, [urls[u] for u in hits])

    def recoverStart(self):
        loaders = []
        for filePath in list(self.db.projectFiles()):
            try:
                loaders.extend(self.findLoaders(filePath))
            except Exception as e:
                self.log.error("[Err] %s" % e)
        for _ in range(MAX_ROUNDS):  # chunks can lazily load further chunks
            ids = self.referencedIds()
            if not sum(self.jsCodeCompile(loader, ids) for loader in loaders):
                break
        try:
            self.recoverStaticRefs()
        except Exception as e:
            self.log.error("[Err] %s" % e)
        for loader in loaders:
            if not loader.seen:
                if self.probe:
                    try:
                        self.probeOpenLoader(loader)
                    except Exception as e:
                        self.log.error("[Err] %s" % e)
                if not loader.seen:
                    self.log.warning("[Warn] no chunk could be derived from the loader expression in %s: %s"
                                     % (os.path.basename(loader.path), loader.expression[:120]))
        if self.probe:
            try:
                self.checkSpiltingTwice()
                self.log.debug("checkSpiltingTwice模块正常")
            except Exception as e:
                self.log.error("[Err] %s" % e)
        self.log.info(Utils().tellTime() + Utils().getMyWord("{check_js_fini}"))

    # ------------------------------------------------------- static references
    def recoverStaticRefs(self):
        """Fetch the chunks that downloaded files name in string literals (Vite / Rollup / esbuild builds).

        Only files the code itself points at are requested - what a browser loads when the user clicks
        around - so this is part of the passive mode too.  New files are scanned in the next round."""
        page_url = self.db.getInfo("url")
        scanned, asked, split_id = set(), 0, None
        for _ in range(MAX_ROUNDS):
            groups = []
            for path in list(self.db.projectFiles()):
                if path in scanned:
                    continue
                scanned.add(path)
                importer = self.db.getJsUrlFromDB(os.path.basename(path))
                if not importer:
                    continue
                importer = importer.split('§§§')[0]
                if urlparse(importer).path.endswith("/") or ".js" not in importer.split("?")[0]:
                    continue  # the html page itself (inline scripts): relative literals mean nothing there
                try:
                    with open(path, 'r', encoding='UTF-8', errors="ignore") as f:
                        refs = static_chunk_refs(f.read())
                except OSError as e:
                    self.log.error("[Err] %s" % e)
                    continue
                groups.extend(static_ref_urls(importer, ref, page_url) for ref in refs)
            groups = groups[:max(0, ReadConfig().getInt("recover", "max_static_refs", MAX_STATIC_REFS) - asked)]
            if not groups:
                break
            if split_id is None:
                split_id = self.db.addJsSplitTree("static chunk references", "import()")
            self.log.info(Utils().tellTime() + Utils().getMyWord("{get_codesplit}"))
            asked += len(groups)
            DownloadJs([], self.options).downloadAlternatives(groups, self.projectTag, split_id)
        return asked

    # ----------------------------------------------------------- brute force
    def seeds(self):
        """``(base url, suffix)`` of every downloaded ``<id>.<hash>.js`` style chunk."""
        seeds = []
        for row in self.db.db().query("select path,local from js_file where success = 1"):
            local = row["local"] or ""
            name = local.split(".", 1)[1] if "." in local else local  # strip the random tag
            m = CHUNK_FILE_RE.match(name)
            if m and row["path"]:
                base = row["path"].rsplit("/", 1)[0] + "/"
                seed = (base, m.group(2))
                if seed not in seeds:
                    seeds.append(seed)
        return seeds

    def checkSpiltingTwice(self, projectPath=None):
        self.log.info(Utils().tellTime() + Utils().getMyWord("{check_codesplit_twice}"))
        seeds = self.seeds()
        if len(seeds) > 3:  # 一切随缘
            seeds = seeds[:1]
        known = {row["path"] for row in self.db.db().query("select path from js_file")}
        for base, suffix in seeds:
            candidates = [base + str(i) + suffix for i in range(ReadConfig().getInt("recover", "brute_force_range", BRUTE_FORCE_RANGE))]
            candidates = [u for u in candidates if u not in known]
            self.remoteFileURLs.extend(GroupBy(candidates, self.options).start())
        if self.remoteFileURLs:
            self.remoteFileURLs = list(dict.fromkeys(self.remoteFileURLs))
            self.log.info(Utils().tellTime() + Utils().getMyWord("{check_codesplit_twice_fini_1}") +
                          str(len(self.remoteFileURLs)) + Utils().getMyWord("{check_codesplit_twice_fini_2}"))
            DownloadJs(self.remoteFileURLs, self.options).downloadJs(self.projectTag, "", 999)  # 999表示爆破
