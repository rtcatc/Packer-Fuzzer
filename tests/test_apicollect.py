"""API candidate filtering and the ReDoS regression of the regex extraction."""
import time

import pytest

from lib.ApiCollect import API_REGEXES, BASE_URL_REGEXES, is_plausible_api, join_url


@pytest.mark.parametrize("path", [
    "/api/user/list", "user/login", "/v1/orders/{id}", "api/getUserInfo?id=1", "/sys/menu/list.do", "/a/b-c_d/e.json",
])
def test_real_looking_paths_are_kept(path):
    assert is_plausible_api(path)


@pytest.mark.parametrize("junk", [
    "", "/", "//", "/./", "/$", "/&",                      # slashes only
    "application/json", "text/html", "image/png", "x/foo",  # MIME types
    "M/D/yy", "YYYY/MM/DD",                               # date formats
    "展开/折叠", "新增/修改",                              # UI labels
    "a/b|c/d", "(a|b)/c", "[a-z]/x",                       # regex fragments
    "data:image/png;base64,AAAA", "javascript:void(0)", "#/home",
    "a" * 300 + "/b",
])
def test_junk_is_rejected(junk):
    assert not is_plausible_api(junk)


def test_join_url_uses_exactly_one_slash():
    assert join_url("http://h/", "/a") == "http://h/a"
    assert join_url("http://h", "a") == "http://h/a"


def _scan(text):
    return [m for rx in API_REGEXES + BASE_URL_REGEXES for m in rx.findall(text)]


def test_regexes_find_calls_in_minified_code():
    code = 'a.get("/api/user/list",{params:t});b.post("/api/user/add",e);var c={url:"/api/x/y",m:1};'
    found = _scan(code)
    assert {"/api/user/list", "/api/user/add"} <= set(found)


@pytest.mark.parametrize("filler", [
    'x=a.get("' + "b" * 50 + ',',                # never closes the quote
    "url:" + ' ' * 40,                           # url keyword without a value
    "return " + "ab.c.d," * 20,                  # `return` with no matching post/get
])
def test_extraction_is_linear_on_huge_single_line_files(filler):
    """The lazy ``.*?`` versions took ~50 s on a 3 MB bundle; the bounded ones must stay well below 2 s."""
    text = (filler + "z") * (3_000_000 // (len(filler) + 1))
    started = time.time()
    _scan(text)
    assert time.time() - started < 5
