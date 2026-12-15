"""Shared pytest setup.

Everything the tool writes goes below a throw-away work directory (``PACKER_FUZZER_WORKDIR``), the proxy
probe is switched off, and the local "webpack SPA" fixture is started once per session on a free port.
"""
import os
import sys
import tempfile
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("PACKER_FUZZER_WORKDIR", tempfile.mkdtemp(prefix="pf_tests_"))
os.environ["PACKER_FUZZER_OFFLINE"] = "1"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))


@pytest.fixture(scope="session")
def fixture_site():
    """The running fixture (``.url``, ``.requests``) shared by the whole session."""
    from tests.fixtures.webpack_site import FixtureSite

    with FixtureSite() as running:
        yield running


@pytest.fixture()
def site(fixture_site):
    """Base URL of the fixture; the request log is cleared for every test."""
    fixture_site.requests.clear()
    fixture_site.headers_seen.clear()
    return fixture_site.url


@pytest.fixture()
def run_cli(tmp_path):
    """``run_cli(*args)`` -> (CompletedProcess, work dir): the real command line in its own work dir."""
    import subprocess

    def run(*args, timeout=300):
        env = dict(os.environ, PACKER_FUZZER_WORKDIR=str(tmp_path), PACKER_FUZZER_OFFLINE="1", PYTHONIOENCODING="utf-8")
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "PackerFuzzer.py")] + list(args),
                              capture_output=True, text=True, timeout=timeout, env=env, cwd=str(tmp_path))
        return proc, tmp_path

    return run
