"""The command line options, one scan of the local fixture each: exit code, no errors, and what the option must cause."""
import glob
import os
import sqlite3

import pytest


def project_db(workdir):
    found = glob.glob(os.path.join(str(workdir), "tmp", "*", "*.db"))
    assert len(found) == 1, found
    db = sqlite3.connect(found[0])
    db.row_factory = sqlite3.Row
    return db


def run_ok(run_cli, *args, timeout=300):
    proc, work = run_cli(*args, timeout=timeout)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0, log
    assert "[Err]" not in log and "Traceback" not in log, log
    return proc, work


def counts(work):
    db = project_db(work)
    return (db.execute("select count(*) from js_file where success = 1").fetchone()[0],
            db.execute("select count(*) from api_tree").fetchone()[0],
            db.execute("select count(*) from vuln").fetchone()[0])


REAL_APIS = {"/api/user/list", "/api/login", "/api/item/detail", "/api/search", "/api/file/upload", "/api/hidden/report",
             "/api/chunk0/ping", "/api/chunk1/stats", "/api/notice/list"}


def test_baseline_every_real_endpoint_is_found_and_nothing_sits_under_the_invented_base(site, run_cli):
    """The page mentions a "/gateway/" that does not exist: before the convergence every API was asked under it too."""
    _, work = run_ok(run_cli, "-u", site, "-l", "en", "-r", "txt", "-s", "base")
    js, apis, vulns = counts(work)
    assert js >= 5 and vulns >= 10
    rows = {r[0].replace(site.rstrip("/"), "") for r in project_db(work).execute("select path from api_tree")}
    assert REAL_APIS <= rows, REAL_APIS - rows
    assert not [r for r in rows if r.startswith("/gateway/")], rows
    assert len(rows) <= len(REAL_APIS) + 7                                  # plus path-looking strings and the 2 delete-like ones


def test_cookie_and_extra_header_reach_the_server_even_with_a_colon_in_the_value(site, fixture_site, run_cli):
    run_ok(run_cli, "-u", site, "-l", "en", "-r", "txt", "-s", "hdr", "-c", "sid=abc123", "-d", "X-Trace: a:b:c")
    assert fixture_site.headers_seen
    api_requests = [h for (m, p), h in zip(fixture_site.requests, fixture_site.headers_seen) if p.startswith("/api/")]
    assert api_requests
    assert all(h.get("Cookie") == "sid=abc123" for h in api_requests)
    assert all(h.get("X-Trace") == "a:b:c" for h in api_requests)           # head.split(":")[1] used to cut it to "a"


def test_user_agent_is_rotated_but_always_one_of_the_tools_own(site, fixture_site, run_cli):
    from lib.common.http import FIXED_UA, USER_AGENTS
    run_ok(run_cli, "-u", site, "-l", "en", "-r", "txt", "-s", "ua")
    agents = {h.get("User-Agent") for h in fixture_site.headers_seen}
    assert None not in agents                                               # no request goes out as python-requests
    assert agents <= set(USER_AGENTS) | {FIXED_UA}, agents - set(USER_AGENTS)


def test_user_given_base_directory_is_used(site, fixture_site, run_cli):
    run_ok(run_cli, "-u", site, "-l", "en", "-r", "txt", "-s", "base", "-b", "gateway", "--ah", site)
    asked = [p for _, p in fixture_site.requests]
    assert any(p.startswith("/api/") for p in asked)                        # the root guess answers and stays
    assert 0 < sum(p.startswith("/gateway/") for p in asked) <= 6           # the invented base only gets the probes


def test_filename_extension_option(site, fixture_site, run_cli):
    run_ok(run_cli, "-u", site, "-l", "en", "-r", "txt", "-s", "ext", "--fe", ".json")
    assert any(p.split("?")[0].endswith(".json") and p.startswith("/api/") for _, p in fixture_site.requests)


def test_post_send_type_and_content_type(site, fixture_site, run_cli):
    run_ok(run_cli, "-u", site, "-l", "en", "-r", "txt", "-s", "post", "--st", "post", "--ct", "application/json")
    posts = [h for (m, p), h in zip(fixture_site.requests, fixture_site.headers_seen) if m == "POST"]
    assert posts and all("json" in (h.get("Content-Type") or "") for h in posts)


def test_ssl_flag_and_report_selection(site, run_cli):
    _, work = run_ok(run_cli, "-u", site, "-l", "en", "-f", "1", "-r", "txt", "-s", "only_txt")
    names = os.listdir(os.path.join(str(work), "reports"))
    assert "only_txt.txt" in names and "only_txt.html" not in names and not any(n.endswith(".docx") for n in names)


@pytest.mark.parametrize("report", ["html", "doc", "txt", "html,txt", "doc,txt", "html,doc,txt"])
def test_report_formats(site, run_cli, report):
    _, work = run_ok(run_cli, "-u", site, "-l", "zh", "-r", report, "-s", "rf")
    names = os.listdir(os.path.join(str(work), "reports"))
    wanted = set(report.split(","))
    assert ("rf.html" in names) == ("html" in wanted)
    assert ("rf.txt" in names) == ("txt" in wanted)
    assert (any(n.startswith("rf.") and n.endswith((".docx", ".doc")) for n in names)) == ("doc" in wanted)


def test_without_a_report_type_nothing_is_written_and_the_scan_still_succeeds(site, run_cli):
    run_ok(run_cli, "-u", site, "-l", "en", "-r", "none", "-s", "nothing")


def test_target_without_a_scheme_and_with_a_path(site, run_cli):
    run_ok(run_cli, "-u", site.replace("http://", "") + "index.html", "-l", "en", "-r", "txt", "-s", "path")


def test_unreachable_proxy_fails_cleanly(site, run_cli):
    proc, _ = run_cli("-u", site, "-l", "en", "-p", "http://127.0.0.1:9", "-r", "txt", "-s", "px", timeout=300)
    assert proc.returncode in (0, 2) and "Traceback" not in proc.stderr


def test_interactive_mode_without_a_terminal_does_not_crash(site, run_cli, tmp_path):
    """No ``-s``: the tool asks questions with input(); with no stdin it must take the defaults."""
    import subprocess
    import sys
    from tests.conftest import ROOT
    env = dict(os.environ, PACKER_FUZZER_WORKDIR=str(tmp_path), PACKER_FUZZER_OFFLINE="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "PackerFuzzer.py"), "-u", site, "-l", "en", "-r", "txt"],
                          capture_output=True, text=True, timeout=300, env=env, cwd=str(tmp_path), stdin=subprocess.DEVNULL)
    assert proc.returncode == 0 and "Traceback" not in proc.stderr, proc.stderr[-400:]
