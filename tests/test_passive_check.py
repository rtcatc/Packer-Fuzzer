"""tools/passive_check.py: parsing of shell-history lines and the "only GET, only the site itself" guard."""
import pytest

import passive_check as pc


@pytest.mark.parametrize("line,url,js", [
    ("https://a.example/", "https://a.example/", []),
    ("  431  python3 PackerFuzzer.py -u https://a.example/ -l zh -f 1", "https://a.example/", []),
    ("python3 PackerFuzzer.py -u a.example -j x.js,y.js", "http://a.example", ["x.js", "y.js"]),
    ("python3 PackerFuzzer.py --url=https://a.example/app -js 1.js", "https://a.example/app", ["1.js"]),
    ("python3 PackerFuzzer.py -l zh -u 'https://a.example/' --js https://cdn.example/a.js,b.js -t adv",
     "https://a.example/", ["https://cdn.example/a.js", "b.js"]),
    ("python3 PackerFuzzer.py -u https://a.example/ -j", "https://a.example/", []),
    ("python3 PackerFuzzer.py -u \"https://a.example/ -l zh", "https://a.example/", []),   # unbalanced quote
])
def test_parse_line_targets(line, url, js):
    assert pc.parse_line(line) == (url, js)


@pytest.mark.parametrize("line", ["", "   ", "# comment", "ls -la", "python3 PackerFuzzer.py -l zh"])
def test_parse_line_without_target(line):
    assert pc.parse_line(line) == (None, [])


def test_credentials_in_history_lines_are_never_picked_up():
    secret = "SECRET-TOKEN-VALUE"
    line = ("python3 PackerFuzzer.py -u https://a.example/ -c 'sid=%s' -d 'Authorization: Bearer %s' "
            "-h 'X-Api-Key: %s' -j a.js" % (secret, secret, secret))
    result = pc.parse_line(line)
    assert result == ("https://a.example/", ["a.js"])
    assert secret not in repr(result)


def test_load_targets_merges_duplicates(tmp_path):
    f = tmp_path / "hist.txt"
    f.write_text("python3 PackerFuzzer.py -u https://a.example/ -j a.js\n"
                 "https://b.example/\n"
                 "python3 PackerFuzzer.py -u https://a.example/ -j a.js,b.js\n", encoding="utf-8")
    assert pc.load_targets([str(f)]) == [("https://a.example/", ["a.js", "b.js"]), ("https://b.example/", [])]


def make_guard(allow_script_hosts=False, cap=3, host="a.example"):
    guard = pc.Guard(allow_script_hosts, cap)
    guard.reset(host)
    return guard


def test_guard_allows_get_on_the_site_only():
    g = make_guard()
    assert g.check("GET", "https://a.example/index.html")
    assert not g.check("POST", "https://a.example/api/login")
    assert not g.check("PUT", "https://a.example/api/x")
    assert not g.check("GET", "https://other.example/x")
    assert not g.check("GET", "https://cdn.example/a.js")  # off-site scripts need the explicit flag


def test_guard_script_hosts_flag_only_opens_js_files():
    g = make_guard(allow_script_hosts=True)
    assert g.check("GET", "https://cdn.example/a.js")
    assert g.check("GET", "https://cdn.example/a.mjs")
    assert not g.check("GET", "https://cdn.example/api/user/list")
    assert not g.check("POST", "https://cdn.example/a.js")


def test_guard_request_cap_and_reset():
    g = make_guard(cap=2)
    assert g.check("GET", "https://a.example/1") and g.check("GET", "https://a.example/2")
    assert not g.check("GET", "https://a.example/3")
    assert any(k.startswith("request cap") for k in g.refused)
    g.reset("b.example")
    assert g.check("GET", "https://b.example/1")


def test_install_guard_limits_requests_in_flight(monkeypatch):
    import threading
    import time
    import lib.common.http as http_module

    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    def slow(self, method, url, headers=None, timeout=None, **kwargs):
        with lock:
            state["now"] += 1
            state["peak"] = max(state["peak"], state["now"])
        time.sleep(0.05)
        with lock:
            state["now"] -= 1
        return "ok"

    monkeypatch.setattr(http_module.HttpClient, "request", slow)
    guard = pc.Guard(False, 1000)
    guard.reset("a.example")
    pc.install_guard(guard, concurrency=3)
    client = http_module.HttpClient.__new__(http_module.HttpClient)
    threads = [threading.Thread(target=lambda: client.request("GET", "https://a.example/x")) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 1 <= state["peak"] <= 3
