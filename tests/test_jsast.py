"""AST based request discovery (needs the optional tree-sitter packages)."""
import os

import pytest

pytest.importorskip("tree_sitter_javascript")
pytestmark = pytest.mark.skipif(bool(os.environ.get("PACKER_FUZZER_NO_AST")), reason="the AST path is switched off")
from lib.common import jsast  # noqa: E402
from lib.ApiCollect import Apicollect  # noqa: E402
from lib.common.cmdline import parse_args  # noqa: E402
from lib.FuzzParam import FuzzerParam  # noqa: E402


def endpoints(code):
    return {(e.method, e.url): e for e in jsast.analyze(code.encode()).endpoints}


def names(endpoint, group):
    return [n for n, _ in endpoint.params.get(group, [])]


def test_verb_calls_keep_method_and_payload_names():
    eps = endpoints('s.get("/api/user/list",{params:{page:e.page,size:10}});s.post("/api/user/add",{name:e.n,age:e.a});'
                    's.put("/api/user/edit",{id:1});s.delete("/api/user/del",{params:{id:2}})')
    assert names(eps[("GET", "/api/user/list")], "query") == ["page", "size"]
    assert dict(eps[("GET", "/api/user/list")].params["query"])["size"] == "10"
    assert names(eps[("POST", "/api/user/add")], "body") == ["name", "age"]
    assert ("PUT", "/api/user/edit") in eps and ("DELETE", "/api/user/del") in eps


def test_template_and_concatenation_are_folded():
    eps = endpoints('var BASE="/gateway";'
                    's.post(`/api/user/${e.id}/save`,{x:1});s.get(BASE+"/order/list");s.get("/api/a/"+e.id+"/detail");'
                    's.get("/api/".concat(e.kind,"/list"))')
    assert ("POST", "/api/user/") in eps and eps[("POST", "/api/user/")].template == "/api/user/{}/save"
    assert ("GET", "/gateway/order/list") in eps                       # file level constant
    assert ("GET", "/api/a/") in eps                                   # certain part of a partial url
    assert ("GET", "/api/") in eps


def test_base_url_variable_in_front_is_dropped():
    """``a.b.post(a.a+"/parkingAdmin/x/y", data)``: the variable is the host, the literal is the API."""
    eps = endpoints('var u=function(n){return a.b.post(a.a+"/parkingAdmin/parkingBillC/addParkingLot",o.a.stringify(n))}')
    assert ("POST", "/parkingAdmin/parkingBillC/addParkingLot") in eps


def test_request_configs():
    eps = endpoints('request({url:"/api/login",method:"post",data:{username:e.u,password:e.p}});'
                    '$.ajax({url:"/api/menu/tree",type:"GET",data:{pid:e.pid}});'
                    'fetch("/api/order/create",{method:"POST",body:JSON.stringify({sku:e.sku,qty:1})});'
                    'axios({url:"/api/x/y",params:{a:1}})')
    assert names(eps[("POST", "/api/login")], "body") == ["username", "password"]
    assert names(eps[("GET", "/api/menu/tree")], "query") == ["pid"]       # the data of a GET is its query string
    assert names(eps[("POST", "/api/order/create")], "body") == ["sku", "qty"]
    assert names(eps[("GET", "/api/x/y")], "query") == ["a"]


def test_xhr_open_and_query_string():
    eps = endpoints('x.open("DELETE","/api/cache/clear?force=1&scope=all");http.get("/api/search?kw="+e.kw+"&page=1")')
    assert names(eps[("DELETE", "/api/cache/clear?force=1&scope=all")], "query") == ["force", "scope"]
    assert names(eps[("GET", "/api/search?kw=")], "query") == ["kw", "page"]


def test_config_object_without_a_call_needs_request_like_siblings():
    eps = endpoints('var cfg={url:"/api/conf/load",method:"get",params:{env:1}};var slide={url:"/img/a.png",alt:"x"}')
    assert ("GET", "/api/conf/load") in eps
    assert not any(url == "/img/a.png" for _, url in eps)


def test_base_url_of_axios_create():
    result = jsast.analyze(b'axios.create({baseURL:"/biz/api"});s.get("/user/list")')
    assert result.base_urls == ["/biz/api"]


def test_url_stored_in_a_variable_is_found_without_a_method():
    eps = endpoints('var c=r.a+"/parkingAdmin/oss/private/upload",d={importUserUrl:i.a.config.host+"/api/users/import"};'
                    'var s=""+i+"/page";x.get("/api/real/one")')
    assert eps[("", "/parkingAdmin/oss/private/upload")].kind == "url"
    assert ("", "/api/users/import") in eps
    assert not any(url == "/page" for _, url in eps)                    # one segment and a string on the left


@pytest.mark.parametrize("code", [
    'map.get("a/b");cache.get("x/y");localStorage.get("k/v");store.get("m/n")',   # containers, not clients
    's.get(e)',                                                                   # nothing known about the url
    'a.get("noslash")',
    'var n="x";var n="/api/a/b";s.get(n)',                                        # ambiguous (minified) names are no constants
])
def test_things_that_are_not_requests(code):
    assert endpoints(code) == {}


def test_syntax_errors_are_reported_not_raised():
    result = jsast.analyze(b's.get("/api/a/b"); function ((( {')
    assert result.ok is False


def test_nothing_to_find_means_nothing_is_parsed():
    assert jsast.analyze(b"var a = 1; function f(){return a}") == jsast.Analysis([], [], True)


def test_switch_off(monkeypatch):
    monkeypatch.setenv("PACKER_FUZZER_NO_AST", "1")
    assert not jsast.available() and jsast.analyze(b's.get("/api/a/b")') == jsast.Analysis([], [], False)


def test_analyze_file_is_cached(tmp_path):
    f = tmp_path / "a.js"
    f.write_bytes(b's.get("/api/a/b")')
    first = jsast.analyze_file(str(f))
    assert jsast.analyze_file(str(f)) is first
    f.write_bytes(b's.get("/api/a/b");s.get("/api/c/d")')
    assert len(jsast.analyze_file(str(f)).endpoints) == 2


# ---------------------------------------------------------------- the two consumers
def test_apicollect_uses_the_tree_and_skips_regex_noise(tmp_path):
    f = tmp_path / "app.js"
    f.write_text('s.post(`/api/user/${e}/save`,{a:1});var t=[{path:"/guide/intro"}];s.get(a.a+"/api/order/list");'
                 'x=a.get("/images/logo.png");s.get("/data/Courier.afm")', encoding="utf-8")
    collector = Apicollect("t", parse_args(["-u", "http://x.test/"]))
    assert collector.astCollect(str(f)) is True
    found = {p.split("§§§")[0] for p in collector.apiPaths}
    assert {"/api/user/", "/api/order/list"} <= found
    assert "/guide/intro" not in found and not any(p.endswith((".png", ".afm")) for p in found)


def test_apicollect_falls_back_to_regex_when_the_file_does_not_parse(tmp_path):
    f = tmp_path / "broken.js"
    f.write_text('function ((( {  s.get("/api/a/b",{});', encoding="utf-8")
    assert Apicollect("t", parse_args(["-u", "http://x.test/"])).astCollect(str(f)) is False


def test_fuzzparam_takes_method_and_payload_from_the_tree():
    fp = FuzzerParam("t")
    fp.add_endpoints(jsast.analyze(b's.put(`/api/user/${e.id}/save`,{name:e.name,age:7})').endpoints)
    fp.add_endpoints(jsast.analyze(b's.get("/api/ping/now",{params:{}})').endpoints)
    option = fp.option_for("http://h/api/user/", 1)
    assert option["type"] == "post" and [p["name"] for p in option["post"]] == ["name", "age"]
    assert option["post"][1]["default"] == "7"
    assert fp.option_for("http://h/api/ping/now", 1) == {"type": "get", "post": [], "get": []}   # {} is a fact


def test_prefetch_fills_the_cache_in_parallel_and_never_raises(tmp_path):
    files = []
    for i in range(6):
        f = tmp_path / ("f%d.js" % i)
        f.write_bytes(('s.get("/api/item%d/list");' % i).encode())
        files.append(str(f))
    files.append(str(tmp_path / "missing.js"))
    jsast.clear_cache()
    jsast.prefetch(files, workers=3)
    assert all(p in jsast._CACHE for p in files[:6])
    assert [e.url for e in jsast.analyze_file(files[2]).endpoints] == ["/api/item2/list"]
    assert jsast.analyze_file(files[6]) == jsast.Analysis([], [], False)


def test_parser_is_per_thread():
    from concurrent.futures import ThreadPoolExecutor
    code = b's.get("/api/a/b");' * 2000
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: len(jsast.analyze(code).endpoints), range(8)))
    assert results == [1] * 8


def test_base_url_from_the_tree_outranks_regex_guesses(tmp_path):
    """The ``url: "..."`` regexes also report API paths (``uaa/user/login``) as base dirs; a real ``baseURL`` must win."""
    f = tmp_path / "app.js"
    f.write_text('var http=axios.create({baseURL:"/api"});var a={url:"uaa/user/login",x:1},b={url:"uaa/oauth/token",y:2};'
                 'http.get("/user/list")', encoding="utf-8")
    collector = Apicollect("t", parse_args(["-u", "http://x.test/"]))
    collector.astCollect(str(f))
    collector.getBaseurl(str(f), f.read_text(encoding="utf-8"))
    assert collector._candidate_base_urls()[0] == "api"
