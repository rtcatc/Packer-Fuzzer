import pytest

from lib.ParseJs import SCRIPT_SRC_RE, page_base_url, resolve_js_urls


@pytest.mark.parametrize("snippet,expected", [
    ('<script src="/static/js/app.1a2b.js"></script>', ["/static/js/app.1a2b.js"]),
    ("document.write('<script src=\"//cdn.x.com/lib.js?v=3\"></script>')", ["//cdn.x.com/lib.js"]),
    ('"<script src=\\"a/b.js\\">"', ["a/b.js"]),
    # a variable called "cdn" followed by later ".js" text must not become the host "cdn.js"
    ('var u=cdn,src="x";load("a.js")', []),
    ('src="notjs.css"', []),
])
def test_script_src_regex(snippet, expected):
    assert SCRIPT_SRC_RE.findall(snippet) == expected


@pytest.mark.parametrize("url,base", [
    ("http://h.com", "http://h.com/"),
    ("http://h.com/app", "http://h.com/app/"),
    ("http://h.com/app/", "http://h.com/app/"),
    ("http://h.com/app/index.html", "http://h.com/app/"),
])
def test_page_base_url(url, base):
    assert page_base_url(url) == base


def test_resolve_js_urls_dedupes_and_skips_non_files():
    urls = resolve_js_urls("http://h.com/app/", ["a.js", "/b.js", "//cdn.com/c.js", "https://d.com/d.js",
                                                 "a.js", "data:text/javascript,1", "#", ""])
    assert urls == ["http://h.com/app/a.js", "http://h.com/b.js", "http://cdn.com/c.js", "https://d.com/d.js"]
