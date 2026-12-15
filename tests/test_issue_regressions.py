"""One regression test per issue that was fixed (the number of the issue is in the name of the test)."""
import glob
import os
import re
import sqlite3

import pytest

from lib.common.cmdline import parse_args, set_options
from lib.Database import DatabaseType, api_name
from lib.Recoverspilt import chunk_expressions, evaluate_chunks


# ------------------------------------------------------------------------------------------------- #82
def test_issue_82_chunk_names_come_from_the_object_literal_not_from_the_code_before_it():
    """``pattern1 = r"\\{(.*?)\\:"`` returned ``js_url="static/js/"+e+"."+{"chunk-06983978"`` as the first "name"."""
    expression = ('"static/js/"+e+"."+{"chunk-06983978":"b0d3c4a1","chunk-2d0c8bf7":"071bb4c1","chunk-2d0cfaef":"b3ae4a29",'
                  '"chunk-2d0d0f79":"608eaa0e","chunk-3fa7be4f":"41b57439","chunk-94d3c3c4":"50d75ee9","chunk-9ea35268":"e3a3a06a"}[e]+".js"')
    names = evaluate_chunks("e", expression)
    assert names[0] == "static/js/chunk-06983978.b0d3c4a1.js"
    assert len(names) == 7 and all(re.fullmatch(r"static/js/chunk-[0-9a-f]{8}\.[0-9a-f]{8}\.js", n) for n in names)
    assert not any("js_url" in n or '"' in n for n in names)


def test_issue_82_the_same_shape_inside_a_runtime_function():
    runtime = ('function f(e){return n.p+"static/js/"+e+"."+{"chunk-06983978":"b0d3c4a1","chunk-2d0c8bf7":"071bb4c1"}[e]+".js"}'
               'var s=document.createElement("script");')
    found = list(chunk_expressions(runtime))
    assert found and sorted(evaluate_chunks(*found[0])) == ["static/js/chunk-06983978.b0d3c4a1.js", "static/js/chunk-2d0c8bf7.071bb4c1.js"]


# ------------------------------------------------------------------------------------------------- #76 / #39
@pytest.fixture()
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("PACKER_FUZZER_WORKDIR", str(tmp_path))
    from lib.Database import close_all
    from lib.common import readConfig
    close_all()
    readConfig.clear_cache()
    db = DatabaseType("Tiss")
    db.createDatabase()
    db.createProjectDatabase("http://i.test/", 1, "")
    yield db
    close_all()


NASTY = ['/api/it\'s/"quoted"/list', "/api/back\\slash/a", "/api/100%/done", "/api/semi;colon/--comment", "/api/中文/列表?x=1",
         "/api/user/'; drop table api_tree; --", "/api/a b/c\td", "/", "/api/login/", "//double//slash//"]


def test_issue_76_paths_with_special_characters_are_stored_unchanged(project):
    """The old insert glued the path into the SQL text: a quote broke it (and could inject)."""
    project.addJsFile("a.js", "http://i.test/a.js", "x.a.js", success=1)
    project.apiRecordManyToDB([(path, "x.a.js") for path in NASTY])
    stored = [r["path"] for r in project.db().query("select path from api_tree order by id")]
    assert stored == NASTY
    assert project.db().one("select count(*) c from api_tree")["c"] == len(NASTY)      # api_tree is still there
    for path in NASTY:                                                                  # ... and can be looked up again
        assert project.db().one("select 1 from api_tree where path = ?", (path,)) is not None


def test_issue_76_a_trailing_slash_gives_a_real_name_not_an_empty_one(project):
    assert [api_name(p) for p in ("/api/login/", "/", "/a/b?x=1", "/x//", "/api/user/list")] == ["login", "/", "b", "x", "list"]
    project.apiRecordManyToDB([("/api/login/", "x.a.js")])
    assert project.db().one("select name from api_tree")["name"] == "login"


def test_issue_39_an_api_of_an_unknown_js_file_is_stored_without_crashing(project):
    """``cursor.fetchone()[0]`` on a missing row: 'NoneType' object is not subscriptable."""
    project.apiRecordManyToDB([("/api/a/b", "never-downloaded.js")])
    row = project.db().one("select path, from_js from api_tree")
    assert row["path"] == "/api/a/b" and row["from_js"] is None
    project.apiRecordToDB("/some/where/never-downloaded.js", "/api/c/d")
    assert project.db().one("select count(*) c from api_tree")["c"] == 2


def test_issue_39_typing_a_new_base_dir_at_the_prompt_works(monkeypatch):
    """The traceback of the issue came right after ``请输入新的BaseDir ... other``."""
    from lib.ApiCollect import Apicollect
    options = parse_args(["-u", "http://i.test/", "--ah", "http://i.test/"])          # not silent: the tool asks
    collector = Apicollect("Tiss2", options)
    collector._add_api("/api/a/b", "/tmp/a.js")
    monkeypatch.setattr("builtins.input", lambda prompt="": "other")
    assert collector.baseUrlDevelop(["api", "v1", "v2", "v3"]) == ["/", "other"]
    monkeypatch.setattr("builtins.input", lambda prompt="": "")                         # Enter keeps what was found
    assert collector.baseUrlDevelop(["api", "v1", "v2", "v3"]) == ["/", "api", "v1", "v2", "v3"]
    def eof(prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)                                          # no terminal: a default, not a crash
    assert collector.baseUrlDevelop(["api", "v1", "v2", "v3"])[0] == "/"


# ------------------------------------------------------------------------------------------------- #95
def test_issue_95_the_options_object_is_never_subscripted():
    """optparse's Values has no __getitem__: ``options['x']`` is "'Values' object is not subscriptable"."""
    from lib.common import paths
    offenders = []
    for path in glob.glob(paths.resource("lib", "**", "*.py"), recursive=True) + glob.glob(paths.resource("ext", "*.py")) + \
            [paths.resource("PackerFuzzer.py")]:
        for number, line in enumerate(open(path, encoding="utf-8"), 1):
            if re.search(r"\b(?:options|opts|cmd\(\)|self\.options)\[", line) and not line.lstrip().startswith("#"):
                offenders.append("%s:%d" % (os.path.relpath(path, paths.resource()), number))
    assert offenders == []


def test_issue_95_the_documented_options_are_attributes():
    options = parse_args(["-u", "http://i.test/", "-t", "adv", "-j", "a.js", "-b", "x", "--ah", "http://api/", "--fe", ".json"])
    assert (options.url, options.type, options.js, options.baseurl, options.apihost, options.filenameextension) == \
        ("http://i.test/", "adv", "a.js", "x", "http://api/", ".json")
