"""Issues #96 (egress IP lookup) and #97 (untrusted certificates)."""
import glob
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest
import requests

import lib.TestProxy as testproxy
from lib.common.cmdline import parse_args
from tests.conftest import ROOT
from tests.fixtures.webpack_site import FixtureSite


# ----------------------------------------------------------------------------------- #96
@pytest.fixture()
def lookup(monkeypatch):
    monkeypatch.delenv("PACKER_FUZZER_OFFLINE", raising=False)
    monkeypatch.setattr(testproxy, "_cache", {})
    monkeypatch.setattr(testproxy, "_warned", set())
    calls = []
    return calls


def test_a_failed_egress_lookup_is_remembered_and_warned_about_once(lookup, monkeypatch, capsys):
    def blocked(*args, **kwargs):
        lookup.append(kwargs.get("timeout"))
        raise requests.ConnectTimeout("dropped")

    monkeypatch.setattr(testproxy.requests, "get", blocked)
    options = parse_args(["-u", "http://x.test/", "-l", "en"])
    results = [testproxy.testProxy(options, show) for show in (1, 0, 0, 1)]     # the banner, then every report builder
    assert results == ["127.0.0.1"] * 4
    assert len(lookup) == 1 and lookup[0] <= 4                                  # one request, a short timeout
    out = capsys.readouterr().out
    assert out.count("could not be determined") == 1 and "does not affect the scan" in out


def test_the_lookup_can_be_switched_off(lookup, monkeypatch):
    monkeypatch.setattr(testproxy, "lookup_enabled", lambda: False)
    monkeypatch.setattr(testproxy.requests, "get", lambda *a, **k: lookup.append(1))
    assert testproxy.testProxy(parse_args(["-u", "http://x.test/", "-l", "en"]), 0) == "127.0.0.1" and lookup == []


def test_a_successful_lookup_is_used_for_every_caller(lookup, monkeypatch, capsys):
    class Answer(object):
        text = "203.0.113.9\n"

    monkeypatch.setattr(testproxy.requests, "get", lambda *a, **k: lookup.append(1) or Answer())
    options = parse_args(["-u", "http://x.test/", "-l", "en"])
    assert [testproxy.testProxy(options, s) for s in (1, 0, 0)] == ["203.0.113.9"] * 3 and len(lookup) == 1
    assert "203.0.113.9" in capsys.readouterr().out


# ----------------------------------------------------------------------------------- #97
@pytest.fixture(scope="module")
def tls_site(tmp_path_factory):
    if not shutil.which("openssl"):
        pytest.skip("openssl is not installed")
    folder = tmp_path_factory.mktemp("tls")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(folder / "k.pem"), "-out",
                    str(folder / "c.pem"), "-days", "2", "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"],
                   capture_output=True, check=True)
    with FixtureSite(tls=(str(folder / "c.pem"), str(folder / "k.pem"))) as running:
        yield running


def scan(url, workdir, *extra):
    env = dict(os.environ, PACKER_FUZZER_WORKDIR=str(workdir), PACKER_FUZZER_OFFLINE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, os.path.join(ROOT, "PackerFuzzer.py"), "-u", url, "-l", "en", "-r", "txt", "-s", "tls"] + list(extra),
                          capture_output=True, text=True, timeout=300, env=env, cwd=str(workdir), stdin=subprocess.DEVNULL)


def test_a_self_signed_certificate_is_refused_with_a_hint_not_a_traceback(tls_site, tmp_path):
    proc = scan(tls_site.url, tmp_path)
    assert proc.returncode == 2 and "Traceback" not in proc.stdout + proc.stderr
    assert "CERTIFICATE_VERIFY_FAILED" in proc.stderr or "certificate" in proc.stderr.lower()
    assert "-f 1" in proc.stderr                                                # tells what to do about it


def test_with_the_ssl_flag_an_untrusted_certificate_is_scanned_normally(tls_site, tmp_path):
    proc = scan(tls_site.url, tmp_path, "-f", "1")
    assert proc.returncode == 0 and "[Err]" not in proc.stdout + proc.stderr and "Traceback" not in proc.stderr, proc.stderr[-400:]
    db = sqlite3.connect(glob.glob(str(tmp_path / "tmp" / "*" / "*.db"))[0])
    assert db.execute("select count(*) from js_file where success = 1").fetchone()[0] >= 5
    assert db.execute("select count(*) from vuln").fetchone()[0] >= 10
    assert "-f 1" not in proc.stderr                                            # no hint when the flag is already there
