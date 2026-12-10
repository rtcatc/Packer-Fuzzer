"""The chunk-url expression evaluator must handle webpack's loaders and execute nothing."""
import pytest

from lib.common.jsexpr import JSExprError, chunk_id_values, evaluate, object_keys


def test_webpack4_loader_expression():
    expr = '"static/js/"+({}[e]||e)+"."+{0:"a1b2",1:"c3d4"}[e]+".js"'
    assert evaluate(expr, {"e": 1}) == "static/js/1.c3d4.js"
    assert evaluate(expr, {"e": 0}) == "static/js/0.a1b2.js"


def test_named_chunks_and_ternary():
    expr = '"js/"+({7:"login"}[e]||e)+(7===e?".min":"")+".js"'
    assert evaluate(expr, {"e": 7}) == "js/login.min.js"
    assert evaluate(expr, {"e": 12}) == "js/12.js"


@pytest.mark.parametrize("hostile", [
    'require("child_process").execSync("id")',
    '(function(){return 1})()',
    'e.constructor.constructor("return process")()',
    'this.process',
    'a=1',
    '[].map.call(1)',
    'import("x")',
])
def test_refuses_anything_that_is_not_a_plain_expression(hostile):
    with pytest.raises(JSExprError):
        evaluate(hostile, {"e": 1})


def test_runaway_input_is_bounded():
    with pytest.raises(JSExprError):
        evaluate("(" * 5000 + "1" + ")" * 5000, {})
    with pytest.raises(JSExprError):
        evaluate('"a"+' * 20000 + '"b"', {})


def test_object_keys_and_ids():
    keys = object_keys('{0:"a",1:"b","c-d":"e"}')
    assert [str(k) for k in keys][:2] == ["0", "1"] and "c-d" in [str(k) for k in keys]
    assert chunk_id_values(["0", "1"]) and len(chunk_id_values(["0", "1"])) == 2
