"""Vite / Rollup / esbuild chunk references: plain string literals instead of a webpack loader."""
import pytest

from lib.Recoverspilt import static_chunk_refs, static_ref_urls

VITE = ('const __vite__mapDeps=(i,m=__vite__mapDeps,d=(m.f||(m.f=["assets/a-X1.js","assets/b-Y2.css","assets/c-Z3.js"])))'
        '=>i.map(i=>d[i]);x=()=>import("./util-Ab12.js");y=()=>import("./p.js?v=1");import{a as b}from"./vendor-Ef34.js";'
        'import(/* @vite-ignore */"./w.js");')


def test_finds_dynamic_static_and_mapdeps_references():
    refs = static_chunk_refs(VITE)
    assert {"./util-Ab12.js", "./p.js", "./vendor-Ef34.js", "./w.js", "assets/a-X1.js", "assets/c-Z3.js"} <= set(refs)
    assert not any(r.endswith(".css") for r in refs)           # stylesheets are not scripts


@pytest.mark.parametrize("code", [
    'import(`./t${name}.js`)',                    # computed: nothing to fetch statically
    'var docs="docs/readme.js"',                  # a literal that is not a module import
    'import(variable)',
    '',
])
def test_ignores_what_is_not_a_static_reference(code):
    assert static_chunk_refs(code) == []


def test_relative_literals_resolve_against_the_importer():
    assert static_ref_urls("https://h.com/s/js/index-1.js", "./FundName-2.js") == ["https://h.com/s/js/FundName-2.js"]
    assert static_ref_urls("https://h.com/s/js/index-1.js", "../x.js") == ["https://h.com/s/x.js"]
    assert static_ref_urls("https://h.com/s/js/index-1.js", "/lib/y.js") == ["https://h.com/lib/y.js"]


def test_mapdeps_paths_are_relative_to_the_site_base():
    # entry lives in <base>/assets/: the bare "assets/x.js" is <base>/assets/x.js
    assert static_ref_urls("https://h.com/assets/index-1.js", "assets/x.js", "https://h.com/")[0] == "https://h.com/assets/x.js"
    assert static_ref_urls("https://h.com/app/assets/index-1.js", "assets/x.js", "https://h.com/app/")[0] == \
        "https://h.com/app/assets/x.js"


def test_other_hosts_are_never_followed():
    assert static_ref_urls("https://h.com/a/i.js", "https://cdn.other.com/lib.js") == []
    assert static_ref_urls("https://h.com/a/i.js", "//cdn.other.com/lib.js") == []
