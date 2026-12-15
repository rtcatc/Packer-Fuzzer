"""Reports built from awkward data: one kind of finding alone, a missing JS record, malformed stored responses.

Issue #98: the HTML detail of BAC / upload / SQL findings read ``js_path`` without ever assigning it (it only worked
when an earlier section happened to have run its loop), so a scan with just those findings produced no report at all.
"""
import json
import logging
import os

import pytest
from docx import Document

from lib.common.cmdline import parse_args, set_options
from lib.Database import DatabaseType, NO_API

API = "http://r.test/api/user/list"
JS = "http://r.test/static/app.js"


class ErrorLog(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.records = []

    def emit(self, record):
        self.records.append(record.getMessage())


def build(tag, findings, with_js=True, with_api=True):
    """A project database with one api / js pair and ``findings``: ``[(type, request_b, response_b, response_h, sure)]``."""
    db = DatabaseType(tag)
    db.createDatabase()
    db.createProjectDatabase("http://r.test/", 2, "")
    js_id = db.addJsFile("app.js", JS, "x.app.js", success=1) if with_js else 987654
    if with_api:
        _, _ = db.db().execute("insert into api_tree(path,name,option,result,success,from_js) values (?,?,?,?,?,?)",
                               (API, "list", json.dumps({"type": "get", "get": [{"name": "id", "default": "1"}], "post": []}),
                                '{"code":200}', 1, js_id))
        api_id = db.db().one("select id from api_tree where path = ?", (API,))["id"]
    else:
        api_id = 987654
    for kind, request_b, response_b, response_h, sure in findings:
        no_api = kind in ("INFO", "CORS")
        db.addVuln(kind, NO_API if no_api else api_id, js_id if kind != "CORS" else NO_API, request_b=request_b,
                   response_b=response_b, response_h=response_h, des="x", sure=sure)
    return db


FINDINGS = {
    "unauth-sure": [("unAuth", None, '{"code":200}', None, 1)],
    "unauth-unsure": [("unAuth", None, "plain text answer", None, 2)],
    "info": [("INFO", None, "AccessKeyId-value", "snippet around it", 1)],
    "cors": [("CORS", "Origin: https://a.example", None, "Access-Control-Allow-Origin: https://a.example, Access-Control-Allow-Credentials: true", 1)],
    "password": [("passWord", "user=admin&pass=admin888", '{"msg":"login ok"}', None, 1)],
    "bac": [("BAC", "id=1§§§id=2", '{"a":1}§§§{"a":2}', None, 1)],
    "upload": [("upLoad", "multipart body", '{"url":"/files/a.php3"}', None, 1)],
    "sql": [("SQL", "id=1'", "You have an error in your SQL syntax", None, 1)],
}
FINDINGS["bac-malformed"] = [("BAC", "no separator at all", "none here either", None, 1)]
FINDINGS["everything"] = [f for key in ("unauth-sure", "unauth-unsure", "info", "cors", "password", "bac", "upload", "sql") for f in FINDINGS[key]]
FINDINGS["nothing"] = []


def generate(tag, work, formats="html,doc"):
    set_options(parse_args(["-u", "http://r.test/", "-l", "en", "-s", "rob", "-r", formats]))
    handler = ErrorLog()
    logger = logging.getLogger("PackerFuzzer")
    logger.addHandler(handler)
    try:
        from lib.CreateReport import CreateReport
        CreateReport(tag).create_repoter()
    finally:
        logger.removeHandler(handler)
    return handler.records


@pytest.fixture()
def workdir(tmp_path, monkeypatch):
    monkeypatch.setenv("PACKER_FUZZER_WORKDIR", str(tmp_path))
    from lib.Database import close_all
    from lib.common import readConfig
    close_all()
    readConfig.clear_cache()
    yield tmp_path
    close_all()


@pytest.mark.parametrize("name", sorted(FINDINGS))
def test_html_and_word_are_produced_from_any_single_kind_of_finding(name, workdir):
    tag = "T" + name.replace("-", "")[:5]
    build(tag, FINDINGS[name])
    errors = generate(tag, workdir)
    assert errors == [], errors
    reports = os.listdir(workdir / "reports")
    assert "rob.html" in reports and any(r.endswith(".docx") for r in reports), reports
    page = (workdir / "reports" / "rob.html").read_text(encoding="utf-8")
    assert "{vuln_" not in page
    if name not in ("nothing",):
        assert "http://r.test/static/app.js" in page or name in ("info", "cors")          # the related JS is the right one


@pytest.mark.parametrize("name", ["unauth-sure", "bac", "upload", "sql", "password", "everything"])
def test_a_finding_whose_js_record_or_api_row_is_gone_does_not_stop_the_report(name, workdir):
    tag = "G" + name.replace("-", "")[:5]
    build(tag, FINDINGS[name], with_js=False)
    errors = generate(tag, workdir)
    assert (workdir / "reports" / "rob.html").exists(), errors
    assert any(r.endswith(".docx") for r in os.listdir(workdir / "reports"))


def test_the_related_js_of_each_finding_is_its_own_not_a_leftover_of_an_earlier_section(workdir):
    """unAuth gets JS A, the BAC finding JS B: the BAC section used to print A."""
    db = build("Tlefto", [])
    other = db.addJsFile("other.js", "http://r.test/static/other.js", "y.other.js", success=1)
    api_id = db.db().one("select id from api_tree where path = ?", (API,))["id"]
    db.addVuln("unAuth", api_id, db.db().one("select id from js_file where local = 'x.app.js'")["id"], response_b='{"a":1}', sure=1)
    db.addVuln("BAC", api_id, other, request_b="id=1§§§id=2", response_b="a§§§bb", sure=1)
    errors = generate("Tlefto", workdir, "html")
    assert errors == []
    page = (workdir / "reports" / "rob.html").read_text(encoding="utf-8")
    bac_block = page[page.index("vuln_2"):]
    assert "http://r.test/static/other.js" in bac_block


def test_word_lists_each_finding_under_its_own_api(workdir):
    """The SQL injection branch never looked its API up: it printed the API of the finding before it."""
    db = build("Twordo", [])
    js = db.db().one("select id from js_file")["id"]
    other = "http://r.test/api/search"
    db.db().execute("insert into api_tree(path,name,option,result,success,from_js) values (?,?,?,?,?,?)",
                    (other, "search", json.dumps({"type": "get", "get": [{"name": "id", "default": "1"}], "post": []}), "{}", 1, js))
    first = db.db().one("select id from api_tree where path = ?", (API,))["id"]
    second = db.db().one("select id from api_tree where path = ?", (other,))["id"]
    db.addVuln("upLoad", first, js, request_b="body", response_b='{"ok":1}', sure=1)
    db.addVuln("SQL", second, js, request_b=other + "?id=1'", response_b="You have an error in your SQL syntax", sure=1)
    errors = generate("Twordo", workdir, "doc")
    assert errors == []
    document = Document(str(next((workdir / "reports").glob("*.docx"))))
    texts = [p.text for p in document.paragraphs]
    sql_heading = next(i for i, t in enumerate(texts) if "SQL" in t and t.strip().startswith("2."))
    block = "\n".join(texts[max(0, sql_heading - 1):sql_heading + 3])
    assert other in block and API not in block
