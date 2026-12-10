"""Parameter extraction from minified call sites."""
import json

import pytest

from lib.FuzzParam import FuzzerParam


def option(code, path, success=1):
    fp = FuzzerParam("unit")
    fp.add_text(code)
    result = fp.option_for(path, success)
    return json.loads(result) if isinstance(result, str) else result


def names(opt, kind=None):
    kind = kind or opt["type"]
    return [p["name"] for p in opt[kind]]


def test_axios_config_post():
    opt = option('function f(e){return n.default.post("/api/user/update",{name:e.name,id:e.id,age:e.age})}', "/api/user/update")
    assert opt["type"] == "post"
    assert set(names(opt)) == {"name", "id", "age"}


def test_params_object_makes_a_get():
    opt = option('t.get("/api/user/detail",{params:{id:e.id}})', "/api/user/detail")
    assert opt["type"] == "get" and names(opt) == ["id"]


def test_query_string_literal():
    opt = option('t.get("/api/list?page=1&size=10")', "/api/list")
    assert set(names(opt, "get")) >= {"page", "size"}


def test_wrapper_function_call_site():
    code = ('function login(e){return request.post("/api/login",e)}'
            'function onSubmit(a){return login({username:a.user,password:a.pass})}')
    opt = option(code, "/api/login", 2)
    assert {"username", "password"} <= set(names(opt))


def test_empty_params_is_a_known_empty_set():
    assert names(option('t.get("/api/ping",{params:{}})', "/api/ping")) == []


def test_sidebar_config_path_yields_no_params():
    code = 'var nav=[{path:"/docs/guide/intro",title:"Intro",children:[{path:"/docs/guide/setup",title:"Setup"}]}]'
    assert names(option(code, "/docs/guide/intro")) == []


@pytest.mark.parametrize("code", [
    'h("a",{attrs:{href:"/docs/x/y"},staticClass:"link"},[e._v("x")])',
    'e._c("router-link",{attrs:{to:"/docs/x/y"}})',
    'createElement("a",{domProps:{href:"/docs/x/y"}})',
])
def test_render_functions_are_not_requests(code):
    assert names(option(code, "/docs/x/y")) == []
