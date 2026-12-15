"""Small helpers: option parsing, header parsing, language files, status classification."""
import re
from configparser import ConfigParser

import pytest

from lib.common import paths
from lib.common.cmdline import build_parser, normalize, normalize_url
from lib.common.http import parse_head
from lib.getApiResponse import GET_OK, MISSING, NEED_POST, classify
from lib.vuln.BacTest import pick_representative


@pytest.mark.parametrize("head,expected", [
    ("Referer:https://a.b/x", ("Referer", "https://a.b/x")),      # the colon of the value survives
    ("X-Token: abc", ("X-Token", "abc")),
    (None, ("Cache-Control", "no-cache")),
    ("novalue", None),
    (": nothing", None),
])
def test_parse_head(head, expected):
    assert parse_head(head) == expected


def test_normalize_url_and_options():
    assert normalize_url("example.com/a") == "http://example.com/a"
    assert normalize_url(" https://e.com ") == "https://e.com"
    opts, _ = build_parser().parse_args(["-u", "e.com", "-t", "ADV", "--st", "post", "-r", "HTML,Doc"])
    opts = normalize(opts)
    assert (opts.url, opts.type, opts.sendtype, opts.report) == ("http://e.com", "adv", "POST", "html,doc")
    opts, _ = build_parser().parse_args(["-u", "e.com", "-t", "bogus"])
    assert normalize(opts).type == "simple"


def test_every_language_has_the_same_keys():
    parser = ConfigParser(interpolation=None)
    parser.read(paths.resource("doc", "lang.ini"), encoding="utf-8")
    assert set(parser.sections()) == {"zh", "fr", "en", "es", "ja"}
    reference = set(parser["en"])
    for language in parser.sections():
        assert set(parser[language]) == reference, language


def test_the_vulnerability_summary_line_reads_well_in_every_language():
    """The console line used to be glued together from five fragments ("Total discovery18security hole: high risk3 ...")."""
    parser = ConfigParser(interpolation=None)
    parser.read(paths.resource("doc", "lang.ini"), encoding="utf-8")
    for language in parser.sections():
        line = parser[language]["{vuln_summary}"]
        assert all(field in line for field in ("{total}", "{high}", "{medium}", "{low}")), language
        text = line.format(total=18, high=3, medium=14, low=1)
        assert "{" not in text and all(str(n) in text for n in (18, 3, 14, 1)), language
    assert parser["zh"]["{vuln_summary}"].format(total=18, high=3, medium=14, low=1) == "共发现18个安全漏洞: 高危3个, 中危14个, 低危1个"
    assert parser["en"]["{vuln_summary}"].format(total=18, high=3, medium=14, low=1) == \
        "Found 18 security vulnerabilities: 3 high, 14 medium, 1 low"


def test_placeholders_used_by_the_code_exist_in_every_language():
    parser = ConfigParser(interpolation=None)
    parser.read(paths.resource("doc", "lang.ini"), encoding="utf-8")
    used = set()
    for module in ("Controller", "CreateReport", "ParseJs", "Recoverspilt", "ApiCollect", "FuzzParam", "vulnTest"):
        with open(paths.resource("lib", module + ".py"), encoding="utf-8") as f:
            used.update(re.findall(r'getMyWord\("(\{[a-z_0-9]+\})"\)', f.read()))
    assert used, "no getMyWord call found - the pattern is stale"
    for language in parser.sections():
        missing = {w for w in used if w not in parser[language]}
        assert not missing, (language, missing)


@pytest.mark.parametrize("code,expected", [(404, MISSING), (405, NEED_POST), (401, NEED_POST),
                                           (200, GET_OK), (500, GET_OK), (403, GET_OK), (302, GET_OK)])
def test_classify(code, expected):
    assert classify(code) == expected


def test_pick_representative():
    # one response differs from the common one and there are enough distinct lengths: pick (odd, common)
    pair = pick_representative({"id=1": "a" * 10, "id=2": "a" * 10, "id=3": "b" * 40, "id=4": "c" * 90})
    assert pair is not None
    (odd_req, _), (base_req, base_text) = pair
    assert base_text == "a" * 10 and odd_req in ("id=3", "id=4")
    # the same error page for every id -> nothing to compare
    assert pick_representative({"id=1": "x", "id=2": "x", "id=3": "x"}) is None
    assert pick_representative({"id=1": "x"}) is None


def test_waf_ban_extension_runs_through_http_client(site, capsys):
    """ext/waf_ban.py used to build its own headers with ``head.split(':')[1]`` and requests.get."""
    import importlib.util
    from lib.common.cmdline import parse_args

    spec = importlib.util.spec_from_file_location("waf_ban_ext", paths.resource("ext", "waf_ban.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    options = parse_args(["-u", site, "-d", "Referer:https://a.b/x", "-c", "a=b"])
    ext = module.ext("tag", options)
    ext.start()                                    # the fixture's index page is not a WAF block page
    assert "WAF" not in capsys.readouterr().out
    ext.ban_title = ["fixture"]                    # ... but a page containing a ban phrase is reported
    ext.start()
    assert "WAF" in capsys.readouterr().out
