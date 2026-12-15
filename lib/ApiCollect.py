#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os
import re
from collections import Counter
from urllib.parse import urlparse

from lib.common import jsast, readConfig
from lib.common.CreatLog import creatLog
from lib.common.utils import Utils
from lib.common.http import HttpClient, map_parallel
from lib.Database import DatabaseType, looks_like_page

SEP = "§§§"  # api path §§§ file it came from

# Every capture is "no quote inside", never ``.*?``: on a minified bundle (one line, several MB) a lazy
# dot that has to hunt for its terminator makes each failed start scan the whole rest of the line, which
# is quadratic.  A partial capture such as ``"/a/"+id+"/b"`` -> ``/a/`` is also a better result than the
# whole expression the lazy form used to return.
API_REGEXES = [re.compile(r) for r in (
    r'\w\.get\(\"([^\"]*)\"\,',
    r'\w\.post\(\"([^\"]*)\"\,',
    r'\w\.post\(\"([^\"]*)\"',
    r'\w\.get\(\"([^\"]*)\"',
    r'\w\+\"([^\"]*)\"\,',
    r'\:{url\:\"([^\"]*)\"\,',
    r'return\s[^;]{0,120}?\[\".\"\]\.post\(\"([^\"]*)\"',
    r'return\s[^;]{0,120}?\[\".\"\]\.get\(\"([^\"]*)\"')]
BASE_URL_REGEXES = [re.compile(r) for r in (
    r'url.?\s?\:\s?\"([^\"]*)\"',
    r'url.?\s?\+\s?\"([^\"]*)\"',
    r'url.?\s?\=\s?\"([^\"]*)\"',
    r'host\s?\:\s?\"([^\"]*)\"')]
VIOLENT_REGEX = re.compile(r'"([^"]+)')

# strings that contain a slash but are certainly not request paths
MIME_RE = re.compile(
    r'^(?:application|text|image|audio|video|multipart|font|message|model)/'
    r'(?:x-[\w.+-]+|[\w.-]+\+[\w.-]+|json|xml|html|plain|css|csv|javascript|ecmascript|octet-stream|form-data|'
    r'mixed|related|alternative|pdf|zip|gzip|png|jpe?g|gif|webp|bmp|tiff|avif|svg|mpeg|mp4|ogg|wav|webm|'
    r'woff2?|ttf|otf|eot|markdown|calendar|event-stream|\*)$|^x/[\w-]+$', re.I)
DATE_FORMAT_RE = re.compile(r'^(?:[YMDHhmsdyaA]{1,4}[/.:-]){1,2}[YMDHhmsdyaA]{1,4}$')
# whitespace, regex / markup / quoting characters, and CJK or full-width text (UI labels like "展开/折叠")
NOT_PATH_CHARS = re.compile(r'[\s\\<>|^()\[\]*,;"\'`\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]')
MAX_API_LENGTH = 200
# default of ``[blacklist] staticExts``: files that are never an API; matched with ``endswith`` (``apiExts`` is matched
# as a substring and cannot take short entries such as ".map" without rejecting ".mapper")
STATIC_FILE_EXTS = (".afm", ".webp", ".ico", ".map", ".wasm", ".swf", ".pdf", ".avi", ".mov", ".wav", ".ogg",
                    ".webm", ".m4a", ".apk", ".exe", ".dmg", ".zip", ".rar", ".7z", ".gz", ".tar", ".html", ".htm")


def is_plausible_api(path):
    """False for strings that merely contain a slash: MIME types, ``//``, regex or date-format fragments..."""
    if not path or len(path) > MAX_API_LENGTH:
        return False
    if path.startswith(("data:", "javascript:", "blob:", "#")):
        return False
    if not re.search(r'[A-Za-z0-9_]', path):  # "/", "//", "/./", "/$", "/&"
        return False
    if NOT_PATH_CHARS.search(path) or MIME_RE.match(path) or DATE_FORMAT_RE.match(path):
        return False
    return True


MIN_APIS_BEFORE_VIOLENT = 30  # fewer regex hits than this switches the brute-force extraction on automatically
SILENT_BASE_LIMIT = 2         # silent mode: keep "/" and the most frequent guess
ASK_BASE_LIMIT = 7
# how much a candidate is trusted: a call the syntax tree read (method known) > a ``host + "/a/b"`` string > a regex hit
# > any path-looking string.  Used to pick the probe samples of the base directory check.
SOURCE_RANK = {"ast": 3, "url": 2, "regex": 1, "violent": 0}
PROBE_TIMEOUT = 6
PROBE_HIT_CODES = {201, 202, 204, 400, 401, 403, 405, 415, 422, 500}  # an answer of a real route (200 is judged by the body)
PROBE_MAX_PER_SEGMENT = 2  # samples sharing the first path segment: spread the evidence over the application
AST_BASE_WEIGHT = 100  # a ``baseURL: "..."`` read from the syntax tree outranks what ``url: "..."`` regexes guess


def has_scheme(path):
    return path.startswith(("http://", "https://", "//"))


def join_url(base, path):
    """Glue two parts with exactly one slash."""
    return base.rstrip("/") + "/" + path.lstrip("/")


class Apicollect():

    def __init__(self, projectTag, options):
        self.options = options
        self.projectTag = projectTag
        reader = readConfig.ReadConfig()
        self.apiExts = reader.getList('blacklist', 'apiExts')
        configured = reader.getOptional('blacklist', 'staticExts')  # older config files lack the key: built-in list
        extra = tuple(e for e in configured.split(",") if e) if configured is not None else STATIC_FILE_EXTS
        self.static_exts = tuple(e for e in self.apiExts if len(e) > 1 and e.startswith(".")) + extra
        self.log = creatLog().get_logger()
        self.baseUrlPaths = []  # in order of discovery, "/" always first
        self.baseUrlCounts = Counter()
        self.apiPaths = []      # "path§§§file", in order of discovery, without duplicates
        self.sources = {}       # path -> best evidence ("ast" / "url" / "regex" / "violent")
        self.methods = {}       # path -> HTTP method the syntax tree saw
        self.probe_bases = True  # False: never send a request (passive checks)
        self.probe_samples = reader.getInt('scan', 'base_probe_samples', 6)
        self.kept_hypotheses = []
        self._seen = set()
        self.completeUrls = []

    # ------------------------------------------------------------ extraction
    def is_clean(self, text):
        """True when ``text`` contains none of the blacklisted fragments."""
        return not any(ext in text for ext in self.apiExts)

    def _add_api(self, api_path, file_path, source="regex", method=""):
        item = api_path + SEP + file_path
        if item not in self._seen:
            self._seen.add(item)
            self.apiPaths.append(item)
        if SOURCE_RANK[source] > SOURCE_RANK.get(self.sources.get(api_path), -1):
            self.sources[api_path] = source
        if method and api_path not in self.methods:
            self.methods[api_path] = method

    def extract_apis(self, text):
        """API-looking strings of one JS file (regex based, blacklist filtered)."""
        found = []
        for regx in API_REGEXES:
            for api_path in regx.findall(text):
                if '/' not in api_path or not is_plausible_api(api_path):
                    continue
                if self.is_clean(api_path):
                    found.append(api_path)
                else:
                    # e.g. a whole expression was captured: look for calls inside the match
                    found.extend(self.apiTwiceCollect(api_path))
        return found

    def apiTwiceCollect(self, api_str, filePath=None):
        found = []
        for regx in API_REGEXES:
            for api_path in regx.findall(api_str):
                if '/' in api_path and is_plausible_api(api_path) and self.is_clean(api_path):
                    found.append(api_path)
        if filePath is not None:
            for api_path in found:
                self._add_api(api_path, filePath)
        return found

    def extract_violent(self, text):
        """Every double quoted string that looks like a path."""
        return [s for s in VIOLENT_REGEX.findall(text)
                if '/' in s and is_plausible_api(s) and self.is_clean(s)]

    def normalize_base(self, base):
        """The base directory a ``baseURL`` / ``url =`` value stands for, or ``None`` when it is no base."""
        if base == '' or '/' not in base or base == "/" or not 3 < len(base) < 20:
            return None
        if not self.is_clean(base):
            return None
        base = base.lstrip("/") if base[0] == "/" else base
        return base.split("?")[0]

    def extract_base_urls(self, text):
        found = []
        for regx in BASE_URL_REGEXES:
            for base in regx.findall(text):
                base = self.normalize_base(base)
                if base is not None:
                    found.append(base)
        return found

    def astCollect(self, filePath):
        """Add the requests the syntax tree of ``filePath`` shows (method and parameters are used later by
        FuzzParam).  Returns ``True`` when the file parsed cleanly, i.e. the regular expressions are not needed:
        in a real-site comparison everything they found beyond the tree's result was a route name, a JSON-schema
        keyword or an image."""
        if not jsast.available():
            return False
        analysis = jsast.analyze_file(filePath)
        for endpoint in analysis.endpoints:
            path = endpoint.url.split("?")[0].split("#")[0]
            if "/" not in path or not is_plausible_api(path) or path.lower().endswith(self.static_exts):
                continue
            self._add_api(path, filePath, "ast" if endpoint.method else "url", endpoint.method)
        if self.options.baseurl is None:
            for base in analysis.base_urls:
                base = self.normalize_base(base)
                if base is not None:
                    self.baseUrlCounts[base] += AST_BASE_WEIGHT
        return analysis.ok

    def apiCollect(self, filePath, text=None):
        if text is None:
            text = self._read(filePath)
        for api_path in self.extract_apis(text):
            self._add_api(api_path, filePath)

    def apiViolentCollect(self, filePath, text=None):
        if text is None:
            text = self._read(filePath)
        self.log.info(Utils().tellTime() + Utils().getMyWord("{api_violent_file}") + Utils().getFilename(filePath))
        for api_path in self.extract_violent(text):
            self._add_api(api_path, filePath, "violent")

    def getBaseurl(self, filePath, text=None):
        if self.options.baseurl is not None:
            return
        if text is None:
            text = self._read(filePath)
        self.baseUrlCounts.update(self.extract_base_urls(text))

    @staticmethod
    def _read(filePath):
        with open(filePath, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    # ------------------------------------------------------------- base urls
    def _user_base_urls(self):
        return [b.strip() for b in self.options.baseurl.split(',') if b.strip()]

    def _candidate_base_urls(self):
        if self.options.baseurl is not None:
            return self._user_base_urls()
        # most frequently seen first: the real base dir is referenced by many requests
        return [base for base, _ in self.baseUrlCounts.most_common() if base != "/"]

    def baseUrlDevelop(self, candidates):
        """Settle the final list of base directories (the user may be asked)."""
        if self.options.baseurl is not None:
            return ["/"] + candidates
        if len(candidates) + 1 > 3:
            if self.options.silent is not None:
                return ["/"] + candidates[:SILENT_BASE_LIMIT - 1]
            candidates = candidates[:ASK_BASE_LIMIT]
            self.log.info(Utils().tellTime() + Utils().getMyWord("{base_dir_list}"))
            print(", ".join(candidates))
            self.log.info(Utils().tellTime() + Utils().getMyWord("{api_top5_list}"))
            print(", ".join(api.split(SEP)[0] for api in self.apiPaths[:5]))
            answer = input("[!] " + Utils().getMyWord("{new_base_dir}")).strip()
            if answer:  # an empty answer keeps what was found
                typed = []
                for base in answer.split(","):  # (a string without comma used to be iterated char by char)
                    base = base.strip()
                    if base and base not in typed:
                        typed.append(base)
                return ["/"] + typed
            return ["/"] + candidates
        self.log.info(Utils().tellTime() + Utils().getMyWord("{base_dir_list}"))
        self.log.info(Utils().tellTime() + Utils().getMyWord("{api_top5_list}"))
        if self.options.silent is None:
            print(", ".join(candidates))
            print(", ".join(api.split(SEP)[0] for api in self.apiPaths[:5]))
        return ["/"] + candidates

    # ------------------------------------------------------- url completion
    def _site_roots(self):
        """``(directory url of the page, host root url)``, both with a trailing slash."""
        url = self.options.apihost if self.options.apihost is not None else DatabaseType(self.projectTag).getURLfromDB()
        url = url.split("#")[0]
        res = urlparse(url)
        parts = res.path.split("/")
        if "." in parts[-1]:
            del parts[-1]
        host_url = res.scheme + "://" + res.netloc + "/"
        page_dir = res.scheme + "://" + res.netloc + "/".join(parts)
        if not page_dir.endswith("/"):
            page_dir += "/"
        return page_dir, host_url

    @staticmethod
    def _tidy(url):
        """Collapse ``//`` inside the path (never the one after the scheme)."""
        scheme, sep, rest = url.partition("://")
        if not sep:
            return url
        return scheme + "://" + re.sub(r"/{2,}", "/", rest)

    # ------------------------------------------------- site root x base directory guesses
    def hypotheses(self, base_urls):
        """Every ``(root url, base directory)`` guess, e.g. ``("https://h/", "/")`` or ``("https://h/app/", "api")``."""
        page_dir, host_url = self._site_roots()
        roots = [host_url] if page_dir == host_url else [host_url, page_dir]
        found = []
        for base in base_urls:
            for root in roots:
                if (root, base) not in found:
                    found.append((root, base))
        return found

    def applies(self, hypothesis, api_path):
        """Would a browser build the URL of ``api_path`` from this guess?

        Without a base directory ``axios.get("/api/x")`` asks the *host root* (a leading slash ignores the page's
        folder) and ``axios.get("api/x")`` asks the *page's folder*; a base directory (``baseURL``) is glued in front
        of both, and its own root is not known, so every root stays possible there."""
        root, base = hypothesis
        page_dir, host_url = self._site_roots()
        if base != "/" or page_dir == host_url or has_scheme(api_path):
            return True
        return (root == host_url) == api_path.startswith("/")

    def url_for(self, hypothesis, api_path):
        root, base = hypothesis
        full = join_url(root, api_path) if base == "/" else join_url(join_url(root, base), api_path)
        fileext = self.options.filenameextension or ""
        return self._tidy(full[:-1] + fileext if full.endswith("/") else full + fileext)

    def build_urls(self, base_urls, hypotheses=None):
        """``[(complete url, local js file path)]`` for every API path under every (kept) guess."""
        page_dir, host_url = self._site_roots()
        netloc = urlparse(host_url).netloc
        guesses = self.hypotheses(base_urls) if hypotheses is None else hypotheses
        result = {}
        for item in self.apiPaths:
            api_path, file_path = item.split(SEP)
            if has_scheme(api_path):
                parsed = urlparse(api_path if not api_path.startswith("//") else "http:" + api_path)
                if parsed.netloc != netloc:  # never probe hosts the user did not point us at
                    continue
                fulls = [self._tidy(api_path)]
            else:
                fulls = [self.url_for(g, api_path) for g in guesses if self.applies(g, api_path)]
            for full in fulls:
                result.setdefault(full, file_path)
        return list(result.items())

    # ------------------------------------------------- which guesses are real: a handful of requests
    def probe_samples_for(self, guesses):
        """The most trustworthy candidate paths (the syntax tree saw the call, GET first), spread over the app."""
        pool = [p for p in self.sources if not has_scheme(p)]
        if not pool:
            return []
        best = max(SOURCE_RANK[self.sources[p]] for p in pool)
        # only the best tier and the one below it: padding with regex / violent guesses (mostly not routes at all)
        # would cost requests and prove nothing
        ranked = sorted(
            (p for p in pool if SOURCE_RANK[self.sources[p]] >= best - 1),
            key=lambda p: (-SOURCE_RANK[self.sources[p]], 0 if self.methods.get(p, "GET") == "GET" else 1, len(p), p))
        chosen, per_segment = [], Counter()
        for path in ranked:
            first = path.strip("/").split("/")[0]
            if per_segment[first] >= PROBE_MAX_PER_SEGMENT:
                continue
            per_segment[first] += 1
            chosen.append(path)
            if len(chosen) >= self.probe_samples:
                break
        return chosen

    @staticmethod
    def is_route_answer(status, text):
        """A real route answers (even with 401 / 405 / 500); a missing one gives 404, a redirect or the SPA's index page."""
        if status == 200:
            return not looks_like_page(text)
        return status in PROBE_HIT_CODES

    def confirm_hypotheses(self, guesses):
        """Keep the guesses that answer; fall back to all of them when the answers cannot tell them apart.

        The old code asked every API under every guess (thousands of requests, nearly all of them 404).  A few sure
        paths per guess are enough to see which ones are real.  No answer at all, or every guess answering alike
        (a gateway that returns 401 for anything), means no information: nothing is dropped."""
        # a guess that builds no URL for any candidate (page folder + root-level paths) is not worth a question
        useful = [g for g in guesses if any(self.applies(g, p) for p in self.sources)] or guesses
        guesses = useful
        if not self.probe_bases or self.probe_samples <= 0 or len(guesses) < 2:
            return guesses
        samples = self.probe_samples_for(guesses)
        if not samples:
            return guesses
        http = HttpClient(self.options, timeout=PROBE_TIMEOUT)
        jobs = [(g, p) for g in guesses for p in samples if self.applies(g, p)]

        def probe(job):
            guess, path = job
            try:
                response = http.get(self.url_for(guess, path), headers=http.form_headers(), allow_redirects=False)
                return self.is_route_answer(response.status_code, response.text)
            except Exception:  # noqa: BLE001 - a dead probe is simply no evidence
                return False

        answers = map_parallel(probe, jobs, workers=6, log=self.log)
        hits, asked = Counter(), Counter()
        for (guess, _), answered in zip(jobs, answers):
            asked[guess] += 1
            hits[guess] += bool(answered)
        best = max(hits.values(), default=0)
        if best == 0:
            return guesses
        kept = [g for g in guesses if not asked[g] or hits[g] >= max(1, best / 2.0)]  # unprobed guesses stay
        return kept or guesses

    def apiComplete(self):
        candidates = self._candidate_base_urls()
        base_urls = self.baseUrlDevelop(candidates)
        self.baseUrlPaths = base_urls
        guesses = self.hypotheses(base_urls)
        kept = self.confirm_hypotheses(guesses)
        self.kept_hypotheses = kept
        if len(kept) != len(guesses):
            message = Utils().getMyWord("{base_converge}")
            self.log.info(Utils().tellTime() + message + ("" if message.endswith(("：", " ")) else " ") + "%d / %d" % (len(kept), len(guesses)))
        urls = self.build_urls(base_urls, kept)
        self.completeUrls = [u for u, _ in urls]
        DatabaseType(self.projectTag).apiRecordManyToDB([(u, os.path.basename(f)) for u, f in urls])
        self.log.info(Utils().tellTime() + Utils().getMyWord("{total_api_num}") + str(len(self.completeUrls)))

    # ------------------------------------------------------------- main flow
    def apireCoverStart(self):
        db = DatabaseType(self.projectTag)
        texts = {}  # each file is read once (the original read every file two or three times)
        jsast.prefetch(list(db.projectFiles()))  # syntax trees of all files in parallel; the loop below hits the cache
        for file_path in db.projectFiles():
            try:
                texts[file_path] = self._read(file_path)
                if not self.astCollect(file_path):  # no tree-sitter / the file did not parse: regular expressions
                    self.apiCollect(file_path, texts[file_path])
                self.getBaseurl(file_path, texts[file_path])
            except Exception as e:
                self.log.error("[Err] %s" % e)
        if len(self.apiPaths) < MIN_APIS_BEFORE_VIOLENT:  # 提取结果过少时暴力破解
            self.log.info(Utils().tellTime() + Utils().getMyWord("{total_api_auto}"))
            violent = True
        else:
            self.log.info(Utils().tellTime() + Utils().getMyWord("{total_api_1}") + str(len(self.apiPaths)) + Utils().getMyWord("{total_api_2}"))
            if self.options.silent is not None:
                violent = True
            else:
                answer = input(Utils().tellTime() + Utils().getMyWord("{open_violent_input}"))
                violent = answer in ("Y", "y")
        if violent:
            for file_path, text in texts.items():
                try:
                    self.apiViolentCollect(file_path, text)
                except Exception as e:
                    self.log.error("[Err] %s" % e)
        self.apiComplete()
