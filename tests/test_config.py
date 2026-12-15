"""config.ini: well formed, no duplicates, every key the code reads exists, and the lists do what they are for."""
import glob
import re
from collections import Counter
from configparser import ConfigParser

import pytest

from lib.common import paths, readConfig
from lib.DownloadJs import DownloadJs

PARSER = ConfigParser(interpolation=None)
PARSER.read(paths.resource("config.ini"), encoding="utf-8")


def items(section, key):
    return [i for i in PARSER[section][key].split(",") if i != ""]


LISTS = [(s, k) for s in PARSER.sections() for k in PARSER[s] if (s, k) != ("scan", "base_probe_samples")]


@pytest.mark.parametrize("section,key", LISTS)
def test_lists_have_no_duplicates_and_no_empty_value(section, key):
    values = items(section, key)
    assert values, (section, key)
    assert [v for v, n in Counter(values).items() if n > 1] == []


def test_every_key_read_by_the_code_exists():
    wanted = set()
    for path in glob.glob(paths.resource("lib", "**", "*.py"), recursive=True):
        text = open(path, encoding="utf-8").read()
        wanted.update(re.findall(r'''get(?:List|Value|Optional|Int)\(\s*['"](\w+)['"]\s*,\s*['"](\w+)['"]''', text))
    assert wanted, "the pattern is stale"
    missing = [(s, k) for s, k in wanted if not PARSER.has_option(s, k)]
    assert missing == []


def test_info_markers_are_marker_label_pairs_and_domains_are_bare_hosts():
    assert all("§§§" in i and all(i.split("§§§", 1)) for i in items("infoTest", "info"))
    for domain in items("blacklist", "domain"):
        assert domain == domain.lower() and not re.search(r"[/:\s]", domain), domain


def test_getlist_drops_repeated_items(tmp_path):
    reader = readConfig.ReadConfig()
    assert reader.getList("vulnTest", "resultFilter").count("need token") == 1
    assert reader.getOptional("nope", "nothing", "fallback") == "fallback"
    assert reader.getInt("scan", "base_probe_samples", 3) == 6
    assert reader.getInt("scan", "missing", 3) == 3


@pytest.mark.parametrize("url", [
    "https://cdn.jsdelivr.net/npm/vue@2/dist/vue.js", "https://x.com/static/jquery.min.js", "https://x.com/lib/echarts.min.js",
    "https://res.wx.qq.com/open/js/jweixin-1.6.0.js", "https://hm.baidu.com/hm.js?abc", "https://x.com/js/polyfills.123.js",
    "https://x.com/ruxitagentjs_ICA7NVfqrux_10351.js", "https://x.com/_Incapsula_Resource?SWJIYLWA=1",
])
def test_libraries_and_analytics_are_not_downloaded(url):
    assert DownloadJs([], None).isBlacklisted(url)


@pytest.mark.parametrize("url", [
    "https://x.com/static/js/app.7a9c.js", "https://x.com/js/chunk-vendors.123.js", "https://x.com/assets/index-DJEvdFqb.js",
    "https://x.com/umi.649dd8a1.js", "https://g.alicdn.com/cn-ncp/web/index.js", "https://x.com/js/chunk-libs.39356e0b.js",
    "https://x.com/static/js/vendor.19ecdb.js", "https://cdn.example.com/app/main.js",
])
def test_application_bundles_stay_downloadable(url):
    assert not DownloadJs([], None).isBlacklisted(url)


def test_every_key_of_the_config_is_read_somewhere():
    """A key nothing reads is a setting that does nothing: the config and the code must not drift apart."""
    source = ""
    for path in glob.glob(paths.resource("lib", "**", "*.py"), recursive=True) + [paths.resource("PackerFuzzer.py")]:
        source += open(path, encoding="utf-8").read()
    unread = [(s, k) for s in PARSER.sections() for k in PARSER[s]
              if not re.search(r"""['"]%s['"]""" % re.escape(k), source, re.I)]
    assert unread == [], unread
