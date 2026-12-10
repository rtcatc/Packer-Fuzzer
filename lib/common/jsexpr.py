# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""A tiny, side-effect free evaluator for webpack's "chunk id -> file name" expressions.

webpack's async loader builds the URL of a lazy chunk with an expression such as::

    "static/js/"+({}[e]||e)+"."+{0:"a1b2",1:"c3d4"}[e]+".js"

The old implementation fed that snippet (taken from the *scanned site*) to the
deprecated ``node_vm2`` sandbox, one RPC round-trip per chunk.  vm2 is
discontinued after several sandbox-escape CVEs, so running untrusted JS in it from a
security scanner is a bad idea.  The expressions only ever need strings, numbers,
object literals, indexing, ``+``, ``||``, ``&&``, comparison and ``?:`` - this module
implements exactly that subset and refuses everything else (function calls,
property access, assignments ...), so nothing from the target is ever executed.
"""

import re

MAX_DEPTH = 60
MAX_LENGTH = 30000


class JSExprError(Exception):
    pass


class _Undefined(object):
    def __repr__(self):
        return "undefined"

    def __bool__(self):
        return False


UNDEFINED = _Undefined()
_KEYWORDS = {"undefined": UNDEFINED, "null": None, "true": True, "false": False, "NaN": float("nan")}

_TOKEN = re.compile(r'''\s*(?:
    (?P<num>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|
    (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|
    (?P<tpl>`(?:[^`\\]|\\.)*`)|
    (?P<id>[A-Za-z_$][\w$]*)|
    (?P<op>===|!==|==|!=|\|\||&&|[+\-?:(){}\[\],!<>.])
)''', re.X | re.S)

_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def _unescape(raw):
    out = []
    i = 0
    while i < len(raw):
        c = raw[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= len(raw):
            break
        c = raw[i]
        if c == "u" and re.fullmatch(r"[0-9a-fA-F]{4}", raw[i + 1:i + 5] or ""):
            out.append(chr(int(raw[i + 1:i + 5], 16)))
            i += 5
        elif c == "x" and re.fullmatch(r"[0-9a-fA-F]{2}", raw[i + 1:i + 3] or ""):
            out.append(chr(int(raw[i + 1:i + 3], 16)))
            i += 3
        else:
            out.append(_ESCAPES.get(c, c))
            i += 1
    return "".join(out)


def tokenize(text):
    if len(text) > MAX_LENGTH:
        raise JSExprError("expression too long")
    tokens = []
    pos = 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise JSExprError("unsupported syntax near %r" % text[pos:pos + 20])
        kind = m.lastgroup
        tokens.append((kind, m.group(kind)))
        pos = m.end()
    return tokens


def to_str(value):
    if value is UNDEFINED:
        return "undefined"
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float):
        if value != value:
            return "NaN"
        return str(int(value)) if value == int(value) else repr(value)
    if isinstance(value, dict):
        return "[object Object]"
    if isinstance(value, list):
        return ",".join("" if v in (None, UNDEFINED) else to_str(v) for v in value)
    return str(value)


def _to_num(value):
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return 0.0
    if isinstance(value, str):
        try:
            return float(value) if value.strip() else 0.0
        except ValueError:
            return float("nan")
    return float("nan")


def _truthy(value):
    if value is UNDEFINED or value is None or value is False:
        return False
    if isinstance(value, (int, float)):
        return value == value and value != 0
    if isinstance(value, str):
        return value != ""
    return True


def _norm_number(value):
    return int(value) if isinstance(value, float) and value == value and value == int(value) else value


def _strict_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) == type(b) and a == b


def _int_arg(value, default=None):
    n = _to_num(value) if value is not UNDEFINED else default
    if n is None or n != n:
        return default
    return int(n)


def _slice(obj, start=UNDEFINED, end=UNDEFINED):
    return to_str(obj)[_int_arg(start, 0):_int_arg(end, None)]


def _substring(obj, start=UNDEFINED, end=UNDEFINED):
    text = to_str(obj)
    a = min(max(_int_arg(start, 0), 0), len(text))
    b = len(text) if end is UNDEFINED else min(max(_int_arg(end, 0), 0), len(text))
    return text[min(a, b):max(a, b)]


_METHODS = {
    "concat": lambda obj, *args: to_str(obj) + "".join(to_str(a) for a in args),
    "toString": lambda obj, *args: to_str(obj),
    "toLowerCase": lambda obj: to_str(obj).lower(),
    "toUpperCase": lambda obj: to_str(obj).upper(),
    "slice": _slice,
    "substring": _substring,
    "substr": lambda obj, start=UNDEFINED, length=UNDEFINED: to_str(obj)[_int_arg(start, 0):][:_int_arg(length, 1 << 30)],
    "replace": lambda obj, a, b: to_str(obj).replace(to_str(a), to_str(b), 1) if isinstance(a, str) else (_ for _ in ()).throw(JSExprError("regex replace unsupported")),
    "padStart": lambda obj, n, fill=" ": to_str(obj).rjust(_int_arg(n, 0), to_str(fill)[:1] or " "),
    "join": lambda obj, sep=",": to_str(sep).join("" if v in (None, UNDEFINED) else to_str(v) for v in obj) if isinstance(obj, list) else (_ for _ in ()).throw(JSExprError("join on non-array")),
}


class _Parser(object):

    def __init__(self, tokens, env, depth=0):
        self.t = tokens
        self.i = 0
        self.env = env
        self.depth = depth

    # -- token helpers ----------------------------------------------------
    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def accept(self, op):
        if self.peek() == ("op", op):
            self.i += 1
            return True
        return False

    def expect(self, op):
        if not self.accept(op):
            raise JSExprError("expected %r" % op)

    def parse(self):
        value = self.conditional()
        if self.i != len(self.t):
            raise JSExprError("unexpected token %r" % (self.peek(),))
        return value

    # -- grammar ------------------------------------------------------------
    def conditional(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise JSExprError("expression too deeply nested")
        cond = self.logical_or()
        if self.accept("?"):
            a = self.conditional()
            self.expect(":")
            b = self.conditional()
            result = a if _truthy(cond) else b
        else:
            result = cond
        self.depth -= 1
        return result

    def logical_or(self):
        left = self.logical_and()
        while self.accept("||"):
            right = self.logical_and()
            left = left if _truthy(left) else right
        return left

    def logical_and(self):
        left = self.equality()
        while self.accept("&&"):
            right = self.equality()
            left = right if _truthy(left) else left
        return left

    def equality(self):
        left = self.additive()
        while True:
            if self.accept("==="):
                left = _strict_equal(left, self.additive())
            elif self.accept("!=="):
                left = not _strict_equal(left, self.additive())
            elif self.accept("=="):
                right = self.additive()
                left = to_str(left) == to_str(right)
            elif self.accept("!="):
                right = self.additive()
                left = to_str(left) != to_str(right)
            else:
                return left

    def additive(self):
        left = self.unary()
        while True:
            if self.accept("+"):
                right = self.unary()
                if isinstance(left, str) or isinstance(right, str) or isinstance(left, (dict, list)) or isinstance(right, (dict, list)):
                    left = to_str(left) + to_str(right)
                else:
                    left = _norm_number(_to_num(left) + _to_num(right))
            elif self.accept("-"):
                left = _norm_number(_to_num(left) - _to_num(self.unary()))
            else:
                return left

    def unary(self):
        if self.accept("!"):
            return not _truthy(self.unary())
        if self.accept("-"):
            return _norm_number(-_to_num(self.unary()))
        if self.accept("+"):
            return _norm_number(_to_num(self.unary()))
        return self.postfix()

    def postfix(self):
        value = self.primary()
        while True:
            if self.accept("["):
                key = self.conditional()
                self.expect("]")
                value = self.index(value, key)
            elif self.accept("."):
                kind, name = self.take()
                if kind != "id":
                    raise JSExprError("bad property name")
                if self.accept("("):
                    value = self.call_method(value, name, self.arguments())
                elif name == "length" and isinstance(value, (str, list)):
                    value = len(value)
                else:
                    raise JSExprError("unsupported property %r" % name)
            else:
                return value

    def arguments(self):
        args = []
        while not self.accept(")"):
            args.append(self.conditional())
            if not self.accept(","):
                self.expect(")")
                break
        return args

    @staticmethod
    def call_method(obj, name, args):
        """Pure string / number helpers only (Babel emits ``"".concat(e)`` for template strings)."""
        method = _METHODS.get(name)
        if method is None:
            raise JSExprError("unsupported method %r" % name)
        return method(obj, *args)

    @staticmethod
    def index(obj, key):
        if isinstance(obj, dict):
            return obj.get(to_str(key), UNDEFINED)
        if isinstance(obj, list):
            try:
                n = int(_to_num(key))
            except (ValueError, OverflowError):
                return UNDEFINED
            return obj[n] if 0 <= n < len(obj) else UNDEFINED
        if isinstance(obj, str):
            try:
                n = int(_to_num(key))
            except (ValueError, OverflowError):
                return UNDEFINED
            return obj[n] if 0 <= n < len(obj) else UNDEFINED
        raise JSExprError("cannot index %s" % to_str(obj))

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return _norm_number(float(val))
        if kind == "str":
            return _unescape(val[1:-1])
        if kind == "tpl":
            return self.template(val[1:-1])
        if kind == "id":
            if val in self.env:
                return self.env[val]
            if val in _KEYWORDS:
                return _KEYWORDS[val]
            if val in ("String", "Number") and self.accept("("):
                args = self.arguments()
                arg = args[0] if args else ("" if val == "String" else 0)
                return to_str(arg) if val == "String" else _norm_number(_to_num(arg))
            raise JSExprError("unknown identifier %r" % val)
        if (kind, val) == ("op", "("):
            value = self.conditional()
            self.expect(")")
            return value
        if (kind, val) == ("op", "{"):
            return self.object_literal()
        if (kind, val) == ("op", "["):
            return self.array_literal()
        raise JSExprError("unexpected token %r" % (val,))

    def object_literal(self):
        result = {}
        while not self.accept("}"):
            kind, key = self.take()
            if kind == "str":
                key = _unescape(key[1:-1])
            elif kind == "num":
                key = to_str(_norm_number(float(key)))
            elif kind != "id":
                raise JSExprError("bad object key")
            self.expect(":")
            result[key] = self.conditional()
            if not self.accept(","):
                self.expect("}")
                break
        return result

    def array_literal(self):
        result = []
        while not self.accept("]"):
            result.append(self.conditional())
            if not self.accept(","):
                self.expect("]")
                break
        return result

    def template(self, raw):
        out = []
        i = 0
        while i < len(raw):
            if raw.startswith("${", i):
                depth, j = 1, i + 2
                while j < len(raw) and depth:
                    depth += {"{": 1, "}": -1}.get(raw[j], 0)
                    j += 1
                if depth:
                    raise JSExprError("unterminated template")
                inner = raw[i + 2:j - 1]
                out.append(to_str(_Parser(tokenize(inner), self.env, self.depth + 1).parse()))
                i = j
            elif raw[i] == "\\" and i + 1 < len(raw):
                out.append(_unescape(raw[i:i + 2]))
                i += 2
            else:
                out.append(raw[i])
                i += 1
        return "".join(out)


def evaluate(expression, env=None):
    """Evaluate ``expression``; raises :class:`JSExprError` for anything outside the subset."""
    return _Parser(tokenize(expression), dict(env or {})).parse()


def _template_expressions(raw):
    """The ``${...}`` parts of a template literal body."""
    parts, i = [], 0
    while i < len(raw):
        if raw.startswith("${", i):
            depth, j = 1, i + 2
            while j < len(raw) and depth:
                depth += {"{": 1, "}": -1}.get(raw[j], 0)
                j += 1
            parts.append(raw[i + 2:j - 1])
            i = j
        else:
            i += 2 if raw[i] == "\\" else 1
    return parts


def object_keys(expression):
    """Keys of every object literal in the expression (these are the chunk ids)."""
    try:
        tokens = tokenize(expression)
    except JSExprError:
        return []
    keys = []

    def add(key):
        if key not in keys:
            keys.append(key)

    for n, (kind, val) in enumerate(tokens):
        if kind == "tpl":
            for inner in _template_expressions(val[1:-1]):
                for key in object_keys(inner):
                    add(key)
        elif kind in ("str", "num", "id") and 0 < n < len(tokens) - 1:
            if tokens[n - 1] in (("op", "{"), ("op", ",")) and tokens[n + 1] == ("op", ":"):
                add(_unescape(val[1:-1]) if kind == "str" else val)
    return keys


def chunk_id_values(keys):
    """Chunk ids as JS would pass them: numeric ids as numbers, named ids as strings."""
    return [int(k) if re.fullmatch(r"\d+", k) else k for k in keys]
