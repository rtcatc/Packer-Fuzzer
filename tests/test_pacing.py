"""--threads / --timeout / --delay and their defaults in config.ini (issues #27 and #61)."""
import os
import time

import pytest
import requests

from lib.common import http as httpmodule
from lib.common.cmdline import parse_args, set_options
from lib.common.http import HttpClient, cap_workers, map_parallel, user_setting


@pytest.fixture(autouse=True)
def reset_options():
    from lib.common import cmdline
    previous = cmdline._options
    yield
    cmdline._options = previous


def options(*extra):
    return set_options(parse_args(["-u", "http://x.test/"] + list(extra)))


def test_the_command_line_values_are_read_and_validated():
    options("--threads", "3", "--timeout", "2.5", "--delay", "0.1")
    assert (user_setting("threads"), user_setting("timeout"), user_setting("delay")) == (3, 2.5, 0.1)
    for bad in (["--threads", "0"], ["--timeout", "0"], ["--delay", "-1"], ["--threads", "many"]):
        with pytest.raises(SystemExit) as stop:
            parse_args(["-u", "http://x.test/"] + bad)
        assert stop.value.code == 2


def test_without_options_the_modules_keep_their_own_values():
    options()
    assert user_setting("threads") is None and cap_workers(20) == 20 and cap_workers(8) == 8


def test_threads_caps_every_pool_but_never_raises_a_smaller_one():
    options("--threads", "4")
    assert cap_workers(20) == 4 and cap_workers(2) == 2
    seen, lock = [0, 0], __import__("threading").Lock()

    def work(_):
        with lock:
            seen[0] += 1
            seen[1] = max(seen[1], seen[0])
        time.sleep(0.02)
        with lock:
            seen[0] -= 1

    map_parallel(work, range(40), workers=20)
    assert seen[1] <= 4


def test_config_gives_the_default_and_the_command_line_wins(monkeypatch):
    from lib.common import readConfig
    original = readConfig.ReadConfig.getOptional
    monkeypatch.setattr(readConfig.ReadConfig, "getOptional",
                        lambda self, s, k, d=None: "3" if (s, k) == ("scan", "threads") else original(self, s, k, d))
    options()
    assert user_setting("threads") == 3 and cap_workers(20) == 3
    options("--threads", "5")
    assert user_setting("threads") == 5


def test_delay_pauses_before_every_request(monkeypatch):
    pauses = []
    monkeypatch.setattr(httpmodule.time, "sleep", lambda seconds: pauses.append(seconds))
    options("--delay", "0.2")
    client = HttpClient(options_obj())

    class Session:
        def request(self, *a, **k):
            return "ok"

    client.session = lambda: Session()
    assert client.get("http://x.test/") == "ok" and pauses == [0.2]


def options_obj():
    from lib.common.cmdline import peek_options
    return peek_options()


def test_timeout_overrides_the_default_of_every_module(site):
    options("--timeout", "0.4")
    client = HttpClient(options_obj(), timeout=20)                         # a module asking for 20 s
    started = time.time()
    with pytest.raises(requests.exceptions.ReadTimeout):
        client.get(site + "slow?s=3")
    assert time.time() - started < 2


def run_in_process(site, tmp_path, monkeypatch, *extra):
    """One whole scan in this process with every ``HttpClient.request`` counted: ``(most in flight, requests sent)``."""
    import threading
    from lib.Controller import Project
    from lib.Database import close_all
    from lib.common import readConfig
    monkeypatch.setenv("PACKER_FUZZER_WORKDIR", str(tmp_path))
    close_all()
    readConfig.clear_cache()
    opts = set_options(parse_args(["-u", site, "-l", "en", "-r", "txt", "-s", "pace"] + list(extra)))
    state, lock, original = {"now": 0, "peak": 0, "sent": 0}, threading.Lock(), HttpClient.request

    def counted(self, *args, **kwargs):
        with lock:
            state["now"] += 1
            state["sent"] += 1
            state["peak"] = max(state["peak"], state["now"])
        try:
            return original(self, *args, **kwargs)
        finally:
            with lock:
                state["now"] -= 1

    monkeypatch.setattr(HttpClient, "request", counted)
    Project(site, opts).parseStart()
    close_all()
    return state["peak"], state["sent"]


def test_a_scan_with_threads_one_never_has_two_requests_in_flight(site, tmp_path, monkeypatch):
    peak, sent = run_in_process(site, tmp_path, monkeypatch, "--threads", "1")
    assert peak == 1 and sent > 30                                          # a whole scan, one request at a time


def test_a_default_scan_does_use_parallel_requests(site, tmp_path, monkeypatch):
    peak, _ = run_in_process(site, tmp_path, monkeypatch)
    assert peak >= 3                                                        # the control of the test above
