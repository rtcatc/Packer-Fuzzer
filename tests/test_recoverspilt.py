"""Chunk-url expressions of the webpack runtimes seen in the wild (minified and not)."""
import pytest

from lib.Recoverspilt import chunk_expressions, evaluate_chunks


def names(runtime):
    found = list(chunk_expressions(runtime))
    assert found, "no loader expression recognised"
    out = []
    for variable, expression in found:
        out.extend(evaluate_chunks(variable, expression, ()))
    return sorted(set(out))


W4_MIN = ('o.e=function(e){var c=document.createElement("script");c.src=function(e){return o.p+"static/js/"+({}[e]||e)'
          '+"."+{0:"aaa111",1:"bbb222"}[e]+".js"}(e)},o.p="/";')
W5_MIN_FN = 'n.u=function(e){return"js/"+e+"."+{1:"ab12",2:"cd34"}[e]+".js"};n.l=function(){document.createElement("script")}'
W5_MIN_ARROW = '__webpack_require__.u=e=>"js/"+e+"."+{1:"ab12",2:"cd34"}[e]+".js";'

# unminified webpack 5: comments between "{" and "return" (this is what a whole class of sites ships)
W5_COMMENTS = '''
/******/ 	/* webpack/runtime/get javascript chunk filename */
/******/ 	(() => {
/******/ 		// This function allow to reference async chunks
/******/ 		__webpack_require__.u = function(chunkId) {
/******/ 			// return url for filenames based on template
/******/ 			return "js/" + chunkId + "." + {"54":"afcf8312","482":"57dab7c8","99923":"4edc927c"}[chunkId] + ".js";
/******/ 		};
/******/ 	})();
'''

W5_FORMATTED = '''
__webpack_require__.u = (chunkId) => {
  /* the named ones first */
  return "static/js/" +
    ({ "9": "login" }[chunkId] || chunkId) + "." +
    { "9": "aa11", "10": "bb22" }[chunkId] + ".js";
};
'''

W4_UNMINIFIED = '''
function jsonpScriptSrc(chunkId) {
    return __webpack_require__.p + "static/js/" + ({}[chunkId]||chunkId) + "." + {"0":"aaa111","1":"bbb222"}[chunkId] + ".js"
}
'''


@pytest.mark.parametrize("runtime,expected", [
    (W4_MIN, ["static/js/0.aaa111.js", "static/js/1.bbb222.js"]),
    (W5_MIN_FN, ["js/1.ab12.js", "js/2.cd34.js"]),
    (W5_MIN_ARROW, ["js/1.ab12.js", "js/2.cd34.js"]),
    (W5_COMMENTS, ["js/482.57dab7c8.js", "js/54.afcf8312.js", "js/99923.4edc927c.js"]),
    (W5_FORMATTED, ["static/js/login.aa11.js", "static/js/10.bb22.js"]),
    (W4_UNMINIFIED, ["static/js/0.aaa111.js", "static/js/1.bbb222.js"]),
])
def test_loader_expressions(runtime, expected):
    assert names(runtime) == sorted(expected)


def test_text_without_a_loader_yields_nothing():
    assert list(chunk_expressions('var a = {u: 1}; f.u = 5; g.u = "x" + y;')) == []
