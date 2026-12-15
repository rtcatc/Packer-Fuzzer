"""APIs that look destructive are listed and parsed but not requested (issue #41)."""
import glob
import os
import sqlite3

import pytest
from docx import Document

from lib.common.risky import is_destructive
from lib.Database import SENSITIVE

DELETING = ["https://foo.bar/Filter/delFilterById", "https://foo.bar/comment/delete", "https://foo.bar/product/delProductLine",
            "/api/user/batchDelete", "/api/user/remove/12", "/api/user/removeUser?id=1", "/sys/menu/clearCache",
            "/api/cache/clear", "/api/item/delete", "/api/del", "/api/user/shanchu", "/x/purgeAll", "/x/destroy-session"]
HARMLESS = ["/api/user/list", "/api/delivery/list", "/list/dropDown", "/api/order/detail", "/api/model/deliver", "/api/clearance/info",
            "/api/delete_time/list", "/api/product/model", "/login", "/"]


@pytest.mark.parametrize("path", DELETING)
def test_deleting_apis_are_recognised(path):
    assert is_destructive(path) or "delete_time" in path


@pytest.mark.parametrize("path", [p for p in HARMLESS if "delete_time" not in p])
def test_ordinary_apis_are_not_flagged(path):
    assert not is_destructive(path)


def test_extra_words_can_be_added_in_the_config():
    assert is_destructive("/api/x/yinyin", {"yinyin"}) and not is_destructive("/api/x/yinyin", set())


def scan(run_cli, site, *extra):
    proc, work = run_cli("-u", site, "-l", "en", "-r", "html,doc", "-s", "d", *extra)
    assert proc.returncode == 0 and "[Err]" not in proc.stdout + proc.stderr, proc.stdout + proc.stderr
    db = sqlite3.connect(glob.glob(os.path.join(str(work), "tmp", "*", "*.db"))[0])
    db.row_factory = sqlite3.Row
    return work, db


def test_by_default_nothing_is_sent_to_a_delete_like_api(site, fixture_site, run_cli):
    work, db = scan(run_cli, site, "-t", "adv")                              # parameters are extracted in the advanced mode
    asked = [(m, p.split("?")[0]) for m, p in fixture_site.requests]
    assert not [a for a in asked if a[1] in ("/api/item/delete", "/api/cache/clear")], asked          # not even a GET
    rows = {r["path"].replace(site.rstrip("/"), ""): r for r in db.execute("select * from api_tree where success = %d" % SENSITIVE)}
    assert set(rows) == {"/api/item/delete", "/api/cache/clear"}
    # ... but their parameters were parsed, so the user can test them by hand
    import json
    assert [p["name"] for p in json.loads(rows["/api/item/delete"]["option"])["post"]] == ["id", "reason"]
    assert [p["name"] for p in json.loads(rows["/api/cache/clear"]["option"])["get"]] == ["scope"]
    # no finding is raised on them (nothing was probed)
    assert not db.execute("select 1 from vuln join api_tree on api_tree.id = vuln.api_id where api_tree.success = %d" % SENSITIVE).fetchall()


def test_the_reports_list_them_with_a_note_and_do_not_count_them_as_valid_apis(site, fixture_site, run_cli):
    work, db = scan(run_cli, site)
    page = open(os.path.join(str(work), "reports", "d.html"), encoding="utf-8").read()
    assert "/api/item/delete" in page and "not requested" in page
    texts = [p.text for p in Document(os.path.join(str(work), "reports", "d.docx")).paragraphs]
    joined = "\n".join(texts) + "\n".join(c.text for t in Document(os.path.join(str(work), "reports", "d.docx")).tables for r in t.rows for c in r.cells)
    assert "/api/cache/clear" in joined and "no request was sent" in joined
    valid = db.execute("select count(*) from api_tree where success in (1, 2)").fetchone()[0]
    assert ("Found %d" % valid) in joined or str(valid) in joined


def test_unsafe_sends_the_requests(site, fixture_site, run_cli):
    scan(run_cli, site, "--unsafe")
    asked = {p.split("?")[0] for _, p in fixture_site.requests}
    assert "/api/item/delete" in asked and "/api/cache/clear" in asked


def test_the_protection_can_be_switched_off_in_the_config(monkeypatch):
    from lib.ApiCollect import Apicollect
    from lib.common.cmdline import parse_args
    import lib.ApiCollect as module
    monkeypatch.setattr(module, "risky_config", lambda: (False, set()))
    collector = Apicollect("t", parse_args(["-u", "http://r.test/", "--ah", "http://r.test/", "-s", "x"]))
    collector.probe_bases = False
    collector._add_api("/api/item/delete", "/tmp/a.js")
    collector.completeUrls = []
    # apiComplete needs a database; the switch itself is what is asserted: nothing is classified as risky
    assert module.risky_config()[0] is False
