"""End-to-end runs against the local fixture on 127.0.0.1 (the only place active tests may point at)."""
import glob
import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter

import pytest

from lib.common import about
from tests.conftest import ROOT


def project_db(workdir):
    found = glob.glob(os.path.join(str(workdir), "tmp", "*", "*.db"))
    assert len(found) == 1, found
    db = sqlite3.connect(found[0])
    db.row_factory = sqlite3.Row
    return db


def vuln_types(db):
    return Counter(r["type"] for r in db.execute("select type from vuln"))


# --------------------------------------------------------------------------- passive mode
def test_passive_check_only_issues_get_requests_and_finds_the_chunks(site, fixture_site, tmp_path):
    targets = tmp_path / "targets.txt"
    # the credentials of the history line must be ignored; the -j list is only used to compute the recall
    targets.write_text("python3 PackerFuzzer.py -u %s -l zh -c 'sid=abc' -j %sstatic/js/0.aaa111.js,"
                       "%sstatic/js/1.aaa111.js,%sstatic/js/5.aaa111.js\n" % ((site,) * 4), encoding="utf-8")
    out = tmp_path / "out.json"
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "passive_check.py"), "--urls", str(targets),
                           "--delay", "0", "--workdir", str(tmp_path / "work"), "--out", str(out)],
                          capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (result,) = json.loads(out.read_text(encoding="utf-8"))
    assert result["errors"] == []
    assert result["chunks_ok"] == 2 and result["chunks_failed"] == 0
    assert result["recall"] == pytest.approx(0.667, abs=0.001)          # the hidden chunk 5 is NOT brute-forced
    assert result["api_candidates"] >= 9
    assert {m for m, _ in fixture_site.requests} == {"GET"}
    assert not any("/static/js/5." in p for _, p in fixture_site.requests)
    assert not any(p.startswith("/api/") for _, p in fixture_site.requests)  # discovered APIs are never requested
    assert "sid=abc" not in proc.stdout + out.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- full scans
def test_simple_scan(site, run_cli):
    proc, work = run_cli("-u", site, "-l", "zh", "-r", "html,txt", "-s", "simple_run")
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0, log
    assert "[Err]" not in log and "Traceback" not in log, log
    db = project_db(work)
    types = vuln_types(db)
    assert types["unAuth"] >= 5 and types["INFO"] >= 1 and types["CORS"] == 1, types
    assert not {"passWord", "BAC", "upLoad", "SQL"} & set(types)   # advanced modules stay off in simple mode
    chunk_names = {r["path"] for r in db.execute("select path from js_file")}
    assert any("/static/js/5." in p for p in chunk_names), chunk_names   # hidden chunk found by probing
    reports = os.listdir(os.path.join(str(work), "reports"))
    assert "simple_run.html" in reports and "simple_run.txt" in reports


def test_scan_writes_nothing_into_the_code_tree(site, run_cli):
    before = set(os.listdir(os.path.join(ROOT, "reports")))
    run_cli("-u", site, "-l", "en", "-r", "html", "-s", "tree_check")
    assert set(os.listdir(os.path.join(ROOT, "reports"))) == before
    assert not os.path.exists(os.path.join(ROOT, "main.db")) or os.environ["PACKER_FUZZER_WORKDIR"] == ROOT


def test_adv_scan_finds_every_planted_weakness(site, run_cli):
    proc, work = run_cli("-u", site, "-l", "zh", "-t", "adv", "-r", "html,txt", "-s", "adv_run", timeout=600)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0, log
    assert "[Err]" not in log and "Traceback" not in log, log
    types = vuln_types(project_db(work))
    for kind in ("unAuth", "INFO", "CORS", "passWord", "BAC", "upLoad", "SQL"):
        assert types[kind] >= 1, (kind, types)
    reports = os.listdir(os.path.join(str(work), "reports"))
    assert {"adv_run.html", "adv_run.txt"} <= set(reports), reports


def test_unreachable_target_exits_cleanly(run_cli):
    proc, _ = run_cli("-u", "http://127.0.0.1:9/", "-l", "en", timeout=120)
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr


def test_hostile_responses_cannot_break_or_inject_into_the_reports(site, run_cli):
    """/api/notice/list answers with markup and control characters: both report builders must cope."""
    proc, work = run_cli("-u", site, "-l", "zh", "-t", "adv", "-r", "html,doc,txt", "-s", "hostile", timeout=600)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and "[Err]" not in log, log
    reports = os.path.join(str(work), "reports")
    page = open(os.path.join(reports, "hostile.html"), encoding="utf-8").read()
    assert "/api/notice/list" in page
    assert "<script>alert(1)" not in page and "<img src=x" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "{vuln_" not in page and "{api_" not in page      # no placeholder left behind
    assert os.path.getsize(os.path.join(reports, "hostile.txt")) > 0
    assert "© 2027 Packer Fuzzer" in page and "{copyright_year}" not in page
    assert "Version %s (" % about.VERSION in page and "Version 1.4" not in page and "{tool_version}" not in page
    from docx import Document
    word = [f for f in os.listdir(reports) if f.endswith(".docx")]
    assert word, os.listdir(reports)
    texts = [p.text for p in Document(os.path.join(reports, word[0])).paragraphs]
    assert any(t.startswith("© 2027 ") for t in texts) and not any("{copyright_year}" in t for t in texts)
    assert any(f.endswith((".docx", ".doc")) for f in os.listdir(reports)), os.listdir(reports)


def test_extensions_run_without_breaking_the_scan(site, run_cli):
    proc, work = run_cli("-u", site, "-l", "en", "-e", "on", "-r", "txt", "-s", "ext_run")
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and "[Err]" not in log and "Traceback" not in log, log


def test_vite_style_chunks_are_recovered_from_literals_without_guessing(site, fixture_site, tmp_path):
    """No webpack loader here: import() calls and Vite's mapDeps name the chunks; the unlinked one stays unfetched."""
    targets = tmp_path / "targets.txt"
    targets.write_text("%svite/\n" % site, encoding="utf-8")
    out = tmp_path / "out.json"
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "passive_check.py"), "--urls", str(targets),
                           "--delay", "0", "--workdir", str(tmp_path / "work"), "--out", str(out)],
                          capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (result,) = json.loads(out.read_text(encoding="utf-8"))
    assert result["errors"] == []
    assert result["chunks_ok"] == 3 and result["chunks_failed"] == 0, result      # page, util, and util's deep import
    requested = [p for _, p in fixture_site.requests]
    assert "/vite/assets/page-BBBB2222.js" in requested and "/vite/assets/deep-DDDD4444.js" in requested
    assert not any("hidden-EEEE5555" in p for p in requested)                      # never guessed
    assert not any(p.endswith(".css") for p in requested)
    assert result["api_candidates"] >= 4
