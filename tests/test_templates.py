"""Report templates and banner: one copyright year, no leftover placeholders."""
import glob
import re

import pytest
from docx import Document

from lib.common import about, paths
from lib.common.cmdline import parse_args, set_options

LANGUAGES = ("zh", "en", "fr", "es", "ja")


def test_the_year_lives_in_one_place():
    assert about.COPYRIGHT_YEAR == "2027"


@pytest.mark.parametrize("lang", LANGUAGES)
def test_html_templates_use_the_placeholder_for_the_project_footer(lang):
    page = open(paths.resource("doc", "template", "html", lang + ".html"), encoding="utf-8").read()
    assert re.search(r"<strong>© \{copyright_year\} Packer Fuzzer", page)
    assert not re.search(r"©\s*20\d\d\s*Packer Fuzzer", page)               # no hard coded year left
    assert "© 2023 Mobile Security Framework - MobSF" in page              # somebody else's notice keeps its year


@pytest.mark.parametrize("lang", LANGUAGES)
def test_html_templates_take_the_version_from_one_place_and_lay_the_risk_box_out_with_flex(lang):
    page = open(paths.resource("doc", "template", "html", lang + ".html"), encoding="utf-8").read()
    assert re.search(r"Version \{tool_version\} \(", page) and not re.search(r"Version \d", page)
    css = re.search(r"\.info2-row \{[^}]*display:\s*flex", page, re.S)
    assert css                                                                  # cookies / headers and the risk level sit side by side
    assert not re.search(r"\.(?:left|right)-info2 \{[^}]*(?:float|margin-left)", page, re.S)   # the old floats overlapped (50% + 8% > 45%)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_word_templates_carry_the_copyright_line_right_after_the_notice(lang):
    texts = [p.text for p in Document(paths.resource("doc", "template", lang + ".docx")).paragraphs]
    hits = [i for i, t in enumerate(texts) if t.startswith("© {copyright_year} ")]
    assert len(hits) == 1
    assert len(texts[hits[0] - 1]) > 60                                    # the notice paragraph is just above it


def test_banner_prints_the_configured_year(capsys):
    from lib.common.banner import RandomBanner
    set_options(parse_args(["-u", "http://example.test/", "-l", "en"]))
    RandomBanner()
    out = capsys.readouterr().out
    assert "©%s " % about.COPYRIGHT_YEAR in out and "2023" not in out


def test_no_source_file_still_hard_codes_an_old_project_year():
    offenders = []
    for path in glob.glob(paths.resource("lib", "**", "*.py"), recursive=True):
        text = open(path, encoding="utf-8").read()
        if re.search(r"©\s*20(1\d|2[0-6])", text):
            offenders.append(path)
    assert offenders == []


# ------------------------------------------------------------------------- generated reports, every language
import os
import shutil
import subprocess
import tempfile

HTML_LANG = {"zh": "zh-CN", "en": "en", "fr": "fr", "es": "es", "ja": "ja"}
CJK = re.compile(r"[一-鿿]")
STALE = ("网址:", "当前网站资源树", "请求内容1", "响应内容1", "{request_head}", "{response_head}", "{site_tree}")


def inline_scripts(page):
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", page, re.S)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_reports_of_every_language_are_well_formed(lang, site, run_cli):
    proc, work = run_cli("-u", site, "-l", lang, "-t", "adv", "-r", "html,doc", "-s", "rep", timeout=600)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and "[Err]" not in log, log
    reports = os.path.join(str(work), "reports")
    page = open(os.path.join(reports, "rep.html"), encoding="utf-8").read()

    assert '<html lang="%s"' % HTML_LANG[lang] in page
    assert "<title>Packer Fuzzer - 127.0.0.1" in page
    assert not re.findall(r"\{(?:[a-z]+_)+[a-z]+\}", page), re.findall(r"\{(?:[a-z]+_)+[a-z]+\}", page)[:5]  # no placeholder left

    # the pie chart data: every entry separated by a comma, names are valid JavaScript strings (fr/es labels hold apostrophes)
    chart = re.search(r"var data = \[(.*?)\];", page, re.S).group(1)
    entries = re.findall(r'\{name: ("(?:[^"\\]|\\.)*"), value: (\d+)\}', chart)
    assert len(entries) >= 5 and re.fullmatch(r'\s*(?:\{name: "(?:[^"\\]|\\.)*", value: \d+\},\s*)*\{name: "(?:[^"\\]|\\.)*", value: \d+\}\s*', chart)
    if shutil.which("node"):
        for number, code in enumerate(inline_scripts(page)):
            handle = tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8")
            handle.write(code)
            handle.close()
            checked = subprocess.run(["node", "--check", handle.name], capture_output=True, text=True)
            os.unlink(handle.name)
            assert checked.returncode == 0, "inline script #%d: %s" % (number, checked.stderr[:300])

    texts = []
    document = Document(os.path.join(reports, "rep.docx"))
    texts += [p.text for p in document.paragraphs]
    for table in document.tables:
        texts += [cell.text for row in table.rows for cell in row.cells]
    joined = "\n".join(texts)
    for stale in STALE:
        if lang == "zh" and stale in ("网址:", "当前网站资源树", "请求内容1", "响应内容1"):
            continue  # genuinely Chinese in the Chinese report (checked below)
        assert stale not in joined, stale
    if lang in ("en", "fr", "es"):                                  # (Japanese legitimately uses Han characters)
        labels = [t for t in texts if CJK.search(t) and not t.lstrip().startswith(("{", "[", "HTTP", "<"))]
        # what remains Chinese is the target's own data (the fixture answers "登录成功"); no caption of ours
        assert not [t for t in labels if t.rstrip().endswith((":", "：")) and len(t) < 30], labels[:5]


def test_html_resources_are_lean_and_local():
    res = paths.resource("doc", "template", "html", "res")
    assert sum(os.path.getsize(os.path.join(res, f)) for f in os.listdir(res)) < 3_000_000
    css = open(os.path.join(res, "all.min.css"), encoding="utf-8").read()
    assert not re.search(r"\.(eot|ttf|svg)\b", css)
    for f in os.listdir(res):
        if f.endswith((".css", ".js")):
            assert not re.search(r"""(?:src|href)=["']https?://|@import\s+url\(https?://""", open(os.path.join(res, f), encoding="utf-8", errors="ignore").read()[:200000]), f
    for lang in LANGUAGES:
        page = open(paths.resource("doc", "template", "html", lang + ".html"), encoding="utf-8").read()
        assert not re.search(r"""<(?:script|link)[^>]+(?:src|href)=["']https?://""", page)      # nothing is loaded from the internet
        assert 'rel="icon" href=""' not in page
        # every local file a template points to exists (a link without an extension - "./res/css" - was missed once)
        for ref in re.findall(r"""(?:src|href)=["']\.?/?(res/[^"'#?]+)""", page):
            assert os.path.exists(paths.resource("doc", "template", "html", ref)), (lang, ref)
