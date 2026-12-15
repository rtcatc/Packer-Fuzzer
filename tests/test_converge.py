"""Site root x base directory guesses: browser rules for the roots, a few probes to tell the real ones."""
import pytest

import lib.ApiCollect as module
from lib.ApiCollect import Apicollect
from lib.common.cmdline import parse_args

PAGE = "http://h.test/app/"
JSON = '{"code":200}'
INDEX = "<!DOCTYPE html><html><body>app</body></html>"


class Response(object):
    def __init__(self, status, text=JSON):
        self.status_code, self.text = status, text


def collector(page=PAGE, **kw):
    c = Apicollect("t", parse_args(["-u", page, "--ah", page, "-s", "x"]))
    for name, value in kw.items():
        setattr(c, name, value)
    return c


def add(c, *paths, source="ast", method="GET"):
    for p in paths:
        c._add_api(p, "/tmp/a.js", source, method)


def serve(monkeypatch, answer):
    """Replace the HTTP client by ``answer(url) -> Response``; returns the list of requested urls."""
    asked = []

    class Client(object):
        def __init__(self, options, timeout=None):
            pass

        def form_headers(self):
            return {}

        def get(self, url, headers=None, allow_redirects=True):
            asked.append(url)
            return answer(url)

    monkeypatch.setattr(module, "HttpClient", Client)
    return asked


# ----------------------------------------------------------------------------- roots
def test_without_evidence_both_roots_stay_for_every_path():
    """No rule drops the page folder: an app mounted at /app/ may keep its API there although its code says "/api/x"."""
    c = collector()
    add(c, "/api/a", "api/b")
    assert c.hypotheses(["/"]) == [("http://h.test/", "/"), ("http://h.test/app/", "/")]
    urls = {u for u, _ in c.build_urls(["/"])}
    assert urls == {"http://h.test/api/a", "http://h.test/app/api/a", "http://h.test/api/b", "http://h.test/app/api/b"}
    assert {u for u, _ in c.build_urls(["/", "gw"])} >= {"http://h.test/gw/api/a", "http://h.test/app/gw/api/a"}


def test_a_page_at_the_site_root_has_just_one_root():
    assert collector("http://h.test/").hypotheses(["/", "api"]) == [("http://h.test/", "/"), ("http://h.test/", "api")]


# ----------------------------------------------------------------------------- evidence
def test_the_best_evidence_wins_and_samples_are_the_most_trustworthy_get_calls():
    c = collector()
    add(c, "/junk/one", "/junk/two", source="violent")
    add(c, "/api/user/list", "/api/user/add", "/api/user/del", "/api/order/list", "/sys/menu", source="ast", method="GET")
    add(c, "/api/post/only", source="ast", method="POST")
    add(c, "/junk/one", source="regex")
    assert c.sources["/junk/one"] == "regex" and c.sources["/junk/two"] == "violent"
    c.probe_samples = 4
    samples = c.probe_samples_for([])
    assert all(c.sources[p] == "ast" for p in samples) and "/api/post/only" not in samples
    assert sum(p.startswith("/api/user/") for p in samples) <= 2               # spread over the application


# ----------------------------------------------------------------------------- probing
def test_only_the_guess_that_answers_is_kept(monkeypatch):
    c = collector()
    add(c, "/user/list", "/order/list", "/menu/tree")
    asked = serve(monkeypatch, lambda u: Response(200) if "/api/" in u else Response(404, "nf"))
    guesses = c.hypotheses(["/", "api"])
    kept = c.confirm_hypotheses(guesses)
    assert kept == [("http://h.test/", "api"), ("http://h.test/app/", "api")]
    assert 0 < len(asked) <= len(guesses) * 3
    assert len(c.build_urls(["/", "api"], kept)) == 6                          # not 3 x 4 = 12


def test_a_spa_that_answers_everything_with_its_index_page_proves_nothing_and_is_not_believed(monkeypatch):
    c = collector("http://h.test/")
    add(c, "/user/list", "/order/list")
    serve(monkeypatch, lambda u: Response(200, JSON) if "/api/" in u else Response(200, INDEX))
    assert c.confirm_hypotheses(c.hypotheses(["/", "api"])) == [("http://h.test/", "api")]


@pytest.mark.parametrize("answer", [
    lambda u: Response(404, "nf"),                         # nothing answers: no information
    lambda u: Response(401, "{}"),                         # a gateway that wants a login for anything: no information
    lambda u: Response(302, ""),                           # redirects prove nothing
])
def test_when_the_answers_cannot_tell_the_guesses_apart_nothing_is_dropped(monkeypatch, answer):
    c = collector("http://h.test/")
    add(c, "/user/list", "/order/list")
    serve(monkeypatch, answer)
    guesses = c.hypotheses(["/", "api"])
    assert c.confirm_hypotheses(guesses) == guesses


def test_a_guess_that_is_only_slightly_worse_survives(monkeypatch):
    c = collector("http://h.test/")
    add(c, "/a/one", "/b/two", "/c/three", "/d/four")
    serve(monkeypatch, lambda u: Response(200) if ("/api/" in u or u.endswith(("a/one", "b/two"))) else Response(404, "nf"))
    kept = c.confirm_hypotheses(c.hypotheses(["/", "api"]))
    assert [b for _, b in kept] == ["/", "api"]                                # 2 of 4 vs 4 of 4: both real


def test_errors_count_as_no_evidence(monkeypatch):
    c = collector("http://h.test/")
    add(c, "/user/list")

    def boom(url):
        raise OSError("down")

    serve(monkeypatch, boom)
    guesses = c.hypotheses(["/", "api"])
    assert c.confirm_hypotheses(guesses) == guesses


def test_an_app_mounted_in_a_folder_keeps_its_api_in_that_folder_when_the_probe_says_so(monkeypatch):
    """The page is /tc/, the code says "/order/list" and no baseURL was found: the API answers at /tc/order/list."""
    c = collector("http://h.test/tc/")
    add(c, "/order/list", "/user/info", "/cart/count")
    serve(monkeypatch, lambda u: Response(200) if u.startswith("http://h.test/tc/") else Response(404, "nf"))
    kept = c.confirm_hypotheses(c.hypotheses(["/"]))
    assert kept == [("http://h.test/tc/", "/")]
    urls = {u for u, _ in c.build_urls(["/"], kept)}
    assert urls == {"http://h.test/tc/order/list", "http://h.test/tc/user/info", "http://h.test/tc/cart/count"}


def test_the_site_root_wins_when_that_is_where_it_answers(monkeypatch):
    c = collector("http://h.test/tc/")
    add(c, "/order/list", "/user/info")
    serve(monkeypatch, lambda u: Response(200) if u.startswith("http://h.test/order") or u.startswith("http://h.test/user") else Response(404, "nf"))
    assert c.confirm_hypotheses(c.hypotheses(["/"])) == [("http://h.test/", "/")]


def test_passive_mode_and_config_can_switch_probing_off(monkeypatch):
    """Switched off means no request AND no guesswork: every guess stays, exactly as before the convergence existed."""
    asked = serve(monkeypatch, lambda u: Response(200))
    guesses = collector().hypotheses(["/", "api"])
    for kwargs in ({"probe_bases": False}, {"probe_samples": 0}):
        c = collector(**kwargs)
        add(c, "/user/list")
        assert c.confirm_hypotheses(guesses) == guesses and asked == []
    c = collector()
    add(c, "/user/list")
    assert c.confirm_hypotheses([("http://h.test/", "/")]) == [("http://h.test/", "/")] and asked == []  # one guess: no question


@pytest.mark.parametrize("status,text,hit", [
    (200, JSON, True), (200, INDEX, False), (200, "", False), (401, "", True), (403, "", True), (405, "", True),
    (404, "", False), (302, "", False), (502, "", False), (500, "boom", True), (400, "", True),
])
def test_what_counts_as_a_route_answer(status, text, hit):
    assert Apicollect.is_route_answer(status, text) is hit


# ----------------------------------------------------------------------------- real HTTP against the local fixture
def test_probing_against_a_real_server_keeps_only_the_base_that_exists(site, fixture_site):
    """The fixture serves /api/... at its root and answers 404 under /gateway/."""
    c = Apicollect("t", parse_args(["-u", site, "--ah", site, "-s", "x"]))
    add(c, "/api/user/list", "/api/chunk0/ping", "/api/item/detail")
    guesses = c.hypotheses(["/", "gateway"])
    assert len(guesses) == 2
    kept = c.confirm_hypotheses(guesses)
    assert [base for _, base in kept] == ["/"]
    assert {method for method, _ in fixture_site.requests} == {"GET"}
    assert 0 < len(fixture_site.requests) <= 6                                # a handful, not one per candidate


def test_a_scan_asks_the_apis_only_under_the_confirmed_base(site, fixture_site, run_cli):
    """The page names a "/gateway/" base that does not exist: only the probes (<= 6) may go there, the ~20 candidates
    are asked once, at the root where the answers came from."""
    proc, work = run_cli("-u", site, "-l", "en", "-r", "txt", "-s", "conv")
    assert proc.returncode == 0 and "[Err]" not in proc.stdout + proc.stderr, proc.stdout + proc.stderr
    asked = [p for _, p in fixture_site.requests]
    assert 1 <= sum(p.startswith("/gateway/") for p in asked) <= 6
    assert sum(p.startswith("/api/") for p in asked) >= 10
