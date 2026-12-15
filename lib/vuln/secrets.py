#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Finding credentials left in JavaScript with few false positives.

The old rule was ``marker\\s?[=:]\\s?['"](.*?)['"]``: the marker could be the tail of any word
(``endpoints.token()`` matched ``token``), the "value" was whatever code lay between two quotes, UI labels such
as ``密码`` / ``邮箱`` counted as passwords and e-mail addresses, and a real finding had to share the file with
nothing else.  On 3000 real bundles it produced 119 findings of which essentially none was a secret.

Two layers now:

* **value shapes** that identify themselves (an Aliyun ``LTAI...`` id, ``AKIA...``, a JWT, a private key header, a
  chat-robot webhook, ``user:pass@host``) are reported wherever they are - the key name is irrelevant;
* **key / value pairs**: a quoted or bare key whose *words* contain a sensitive marker (``appSecret``,
  ``access_token``, ``db-password``) followed by ``:`` or ``=`` and ONE string literal.  The literal must then
  look like a credential for the kind of key (length, entropy, not an identifier, not a placeholder, not UI text).
"""

import math
import re

# (label, regex) - the match itself is the value; each pattern is anchored by a distinctive prefix
# (label, needle, regex): ``needle`` must occur in the text for the regex to be worth running
VALUE_SHAPES = [
    ("Aliyun AccessKey Id", "LTAI", re.compile(r'(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{12,24}(?![A-Za-z0-9])')),
    ("AWS Access Key Id", "AKIA|ASIA", re.compile(r'(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])')),
    ("Tencent Cloud SecretId", "AKID", re.compile(r'(?<![A-Za-z0-9])AKID[A-Za-z0-9]{32}(?![A-Za-z0-9])')),
    ("Google API Key", "AIza", re.compile(r'(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])')),
    ("GitHub Token", "ghp_|gho_|ghu_|ghs_|ghr_|github_pat_", re.compile(r'(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})')),
    ("Slack Token", "xox", re.compile(r'(?<![A-Za-z0-9-])xox[abprs]-[A-Za-z0-9-]{10,}')),
    ("Stripe Live Key", "_live_", re.compile(r'(?<![A-Za-z0-9_])[sr]k_live_[0-9a-zA-Z]{24,}')),
    ("JWT", "eyJ", re.compile(r'(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}')),
    # the header alone is in every PEM-building library (JSEncrypt ...): a key has a long base64 body behind it
    ("RSA/EC/OpenSSH Private Key", "PRIVATE KEY", re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----'
                                              r'(?:\\n|\\r|\s|"\s*\+\s*")*[A-Za-z0-9+/=]{64,}')),
    ("Slack Webhook", "hooks.slack.com", re.compile(r'https://hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/[A-Za-z0-9]+')),
    ("DingTalk Robot Token", "dingtalk.com/robot", re.compile(r'oapi\.dingtalk\.com/robot/send\?access_token=[0-9a-f]{64}')),
    ("WeCom Robot Key", "webhook/send", re.compile(r'qyapi\.weixin\.qq\.com/cgi-bin/webhook/send\?key=[0-9a-f-]{36}')),
    ("Credentials in URL", "://", re.compile(r'(?<![\w/])[a-z][a-z0-9+.-]{1,10}://[^/\s:@"\'`<>\\]{1,40}:[^/\s:@"\'`<>\\]{3,60}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')),
]

# ``"key": "value"`` (JSON / object literal) or ``key: "value"`` / ``obj.key = "value"``.  An unquoted key must not follow a
# quote: in ``var e="OldPassword=".concat(x,"...")`` the "key" is part of a string and the "value" is code.
PAIR_RE = re.compile(r'''(?:(["'])([A-Za-z_$][\w$-]{1,60})\1\s*:|(?<=[{,;(\s.])([A-Za-z_$][\w$-]{1,60})\s*[:=])\s*(["'])([^"'\\\n]{1,200})\4'''  )

PLACEHOLDER_WORDS = {
    "", "xxx", "xxxx", "xxxxxx", "your", "yourpassword", "yoursecret", "yourtoken", "password", "passwd", "pwd", "secret",
    "token", "null", "undefined", "none", "true", "false", "changeme", "change_me", "example", "demo", "test", "admin",
    "bearer", "basic", "authorization", "access_token", "refresh_token", "client_secret", "client_id", "appsecret",
    "appid", "app_secret", "secretkey", "accesskey", "accesstoken", "string", "text", "number", "required", "input",
    "密码", "请输入密码", "邮箱", "请输入邮箱", "秘钥", "密钥", "令牌", "口令", "确认密码", "新密码", "旧密码", "原密码",
}
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]{1,64}@([A-Za-z0-9-]+\.)+[A-Za-z]{2,10}$')
EXAMPLE_DOMAINS = ("example.", "test.", "domain.", "email.com", "mail.com", "xxx.", "company.", "yourcompany", "localhost",
                   "sentry.", "abc.com", "foo.", "bar.")
ASSET_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js", "ico", "woff", "woff2", "ttf", "eot", "map", "json"}
CJK_RE = re.compile(r'[⺀-鿿豈-﫿＀-￯]')
CAMEL_RE = re.compile(r'^[a-z]+(?:[A-Z][a-z0-9]*)+$')
WORDS_RE = re.compile(r'^[_.-]*[A-Za-z]+(?:[-_. ]+[A-Za-z]+)*[_.-]*$')
HEXISH_RE = re.compile(r'^[0-9a-fA-F-]{16,}$')

# a file without any of these words cannot hold a sensitive key (checked on the lower-cased text, C speed)
KEY_ROOTS = ("secret", "passw", "pwd", "token", "key", "mqtt", "redis", "mail", "client", "credential")
CODE_START = ("+", ".", "&", "?", ",", ")", "(", "=", "@")
TOKEN_TYPE_RE = re.compile(r'^[A-Za-z@][\w$-]*(?:\.[\w$-]+)+$')   # keyword.$0, comment.line.doc: lexer token classes
CSS_MODULE_RE = re.compile(r'^[A-Za-z][\w-]*__[\w-]{4,}$')   # password__yDbr3CWL: a CSS-modules class name, not a value
# Algolia DocSearch: the ``apiKey`` next to its ``indexName`` / ``appId`` is a search-only key that is public by design
PUBLIC_KEY_CONTEXT_RE = re.compile(r'docsearch|indexName|algolia', re.I)
AUTHOR_BEFORE_RE = re.compile(r'(?:name|author|maintainer|contributor)s?["\']?\s*:\s*["\'][^"\']{2,60}["\']\s*,\s*["\']?$', re.I)
MIN_SECRET_LENGTH = 8
MIN_ENTROPY = 3.0
MAX_FINDINGS_PER_FILE = 60


def normalize_key(key):
    """``access_Key-Id`` -> ``accesskeyid``"""
    return re.sub(r'[^a-z0-9]', '', key.lower())


def entropy(value):
    """Shannon entropy in bits per character."""
    if not value:
        return 0.0
    counts = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    size = float(len(value))
    return -sum(c / size * math.log(c / size, 2) for c in counts.values())


def kind_of(label):
    low = label.lower()
    if "email" in low or "mail" in low:
        return "email"
    if "password" in low:
        return "password"
    return "secret"


def plausible_value(kind, key, value, filters=()):
    """Does ``value`` look like the real thing for a key of this ``kind``?"""
    stripped = value.strip()
    low = stripped.lower()
    if not stripped or low in PLACEHOLDER_WORDS or low == normalize_key(key):
        return False
    for word in filters:  # user supplied: exact placeholders, or phrases (anything with a space) anywhere
        if low == word.lower() or (" " in word and word.lower() in low):
            return False
    if CSS_MODULE_RE.match(stripped):
        return False
    if CJK_RE.search(stripped) or "${" in stripped or "{{" in stripped or stripped.startswith(("<", "/", "./", "#", "%")):
        return False
    if re.fullmatch(r'[*xX•·]+', stripped) or len(set(stripped)) < 3:
        return False
    if kind == "email":
        match = EMAIL_RE.match(stripped)
        if not match:
            return False
        domain = stripped.rsplit("@", 1)[1].lower()
        return not domain.startswith(EXAMPLE_DOMAINS) and not any(d in domain for d in EXAMPLE_DOMAINS) \
            and domain.rsplit(".", 1)[-1] not in ASSET_TLDS
    if " " in stripped or "\t" in stripped or stripped.startswith(CODE_START) or "(" in stripped or ")" in stripped \
            or ";" in stripped or "$" in stripped:
        return False  # a code fragment between two string literals, not a value
    if kind == "password":
        return 4 <= len(stripped) <= 64 and not stripped.startswith(("http://", "https://")) and not stripped.endswith(":") \
            and not CAMEL_RE.match(stripped) and not WORDS_RE.match(stripped)
    # secret / key / token / id
    if len(stripped) < MIN_SECRET_LENGTH or stripped.startswith(("http://", "https://", "data:", "application/", "text/")):
        return False
    if CAMEL_RE.match(stripped) or WORDS_RE.match(stripped) or TOKEN_TYPE_RE.match(stripped):
        return False  # accessToken, x-access-token, refresh_token, keyword.tag ...
    if not any(c.isdigit() for c in stripped) and len(stripped) < 24:
        return False  # a secret without one digit and shorter than 24 characters is nearly always a word
    if stripped.isdigit() and len(stripped) < 16:
        return False
    if HEXISH_RE.match(stripped):  # hex digests and UUIDs have a low-ish entropy but are exactly what keys look like
        return True
    return entropy(stripped) >= MIN_ENTROPY or (len(stripped) >= 20 and any(c.isdigit() for c in stripped)
                                                 and any(c.isalpha() for c in stripped))


def compile_markers(pairs):
    """``[(marker, label)]`` from config -> ``[(normalized marker, label, kind)]`` (longest marker first)."""
    out = []
    for marker, label in pairs:
        norm = normalize_key(marker)
        if norm:
            out.append((norm, label, kind_of(label)))
    out.sort(key=lambda item: -len(item[0]))
    return out


def label_for_key(key, markers):
    """The marker whose words end the normalized key (``wxAppSecret`` ends with ``appsecret``), else ``None``."""
    norm = normalize_key(key)
    for marker, label, kind in markers:
        if norm == marker or (len(marker) >= 5 and norm.endswith(marker)):
            return label, kind
    return None


def scan(text, markers, filters=()):
    """``[(value, start offset, label)]`` for every credential-looking thing in ``text`` (deduplicated)."""
    found, seen = [], set()

    def add(value, start, label):
        if value not in seen and len(found) < MAX_FINDINGS_PER_FILE:  # a value found by a shape is not reported again
            seen.add(value)
            found.append((value, start, label))

    for label, needle, regex in VALUE_SHAPES:
        if not any(n in text for n in needle.split("|")):
            continue
        for m in regex.finditer(text):
            add(m.group(0), m.start(), label)
    lowered = text.lower()
    if any(root in lowered for root in KEY_ROOTS):
        for m in PAIR_RE.finditer(text):
            key = m.group(2) or m.group(3)
            hit = label_for_key(key, markers)
            if hit is None:
                continue
            label, kind = hit
            value = m.group(5)
            if not plausible_value(kind, key, value, filters):
                continue
            if kind == "email" and AUTHOR_BEFORE_RE.search(text, max(0, m.start() - 90), m.start()):
                continue  # {name: "Jane Doe", email: "jane@..."}: the metadata of a bundled library
            if label == "API Key" and PUBLIC_KEY_CONTEXT_RE.search(text, max(0, m.start() - 200), m.end() + 200):
                continue  # a search-only DocSearch key sits right beside its index name
            add(value, m.start(), label)
    found.sort(key=lambda item: item[1])
    return found
