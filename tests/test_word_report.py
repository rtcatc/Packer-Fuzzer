"""The Word report: complete, stable, current, and readable by a real word processor."""
import os
import re
import shutil
import subprocess

import pytest
from docx import Document

from lib.common import about


def paragraphs(path):
    document = Document(path)
    texts = [p.text for p in document.paragraphs]
    for table in document.tables:
        texts += [cell.text for row in table.rows for cell in row.cells]
    return document, texts


@pytest.fixture(scope="module")
def adv_report(tmp_path_factory, fixture_site):
    """One adv scan in English with a Word report; shared by the tests below."""
    import sys
    from tests.conftest import ROOT
    work = tmp_path_factory.mktemp("word")
    env = dict(os.environ, PACKER_FUZZER_WORKDIR=str(work), PACKER_FUZZER_OFFLINE="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "PackerFuzzer.py"), "-u", fixture_site.url, "-l", "en",
                           "-t", "adv", "-r", "doc", "-s", "w"], capture_output=True, text=True, timeout=600, env=env, cwd=str(work))
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and "[Err]" not in log, log
    return os.path.join(str(work), "reports", "w.docx")


def test_every_kind_of_finding_is_described_even_after_a_response_that_is_not_json(adv_report):
    """/api/plain/text answers with text: the detail section used to stop right there (issue #60)."""
    _, texts = paragraphs(adv_report)
    joined = "\n".join(texts)
    assert "/api/plain/text" in joined                                     # the unauthorised access of the text answer
    for needle in ("Unauthorized Access", "Sensitive", "CORS", "Weak", "Unauthorized Access Vulnerability",):
        assert needle in joined, needle
    # the types that come after the unauthorised ones in the detail section
    for kind in ("Sensitive Information", "SQL", "upload", "password"):
        assert re.search(kind, joined, re.I), kind


def test_dates_version_and_properties_are_current_not_2020(adv_report):
    from datetime import datetime
    document, texts = paragraphs(adv_report)
    joined = "\n".join(texts)
    xml_text = "".join(t.text or "" for t in document.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
    now = datetime.now()
    assert "2020" not in xml_text                                           # cover, revision table, everything
    assert "{" + "tool_version}" not in xml_text and "{report_month}" not in xml_text and "{revision_date}" not in xml_text
    assert "Version %s" % about.VERSION in xml_text                         # the cover names the tool version
    assert "%d/%02d" % (now.year, now.month) in xml_text                    # ... and the month of this report (English format)
    assert now.strftime("%Y/%m/%d") in joined                               # revision history
    assert "© %s Packer Fuzzer" % about.COPYRIGHT_YEAR in xml_text
    core = document.core_properties
    assert core.author == "Packer Fuzzer" and core.last_modified_by == "Packer Fuzzer"
    assert core.created.year == now.year and core.modified.year == now.year
    assert core.title.startswith("Packer Fuzzer - 127.0.0.1")


def test_summary_counts_sql_injection_like_the_terminal_does(adv_report):
    """The Word summary used to leave SQL injection out of the high / medium / low totals."""
    from lib.reports.stats import VulnStats
    _, texts = paragraphs(adv_report)
    line = next(t for t in texts if re.search(r"\d+ security", t) or "high risk" in t.lower() or "high-risk" in t.lower())
    numbers = [int(n) for n in re.findall(r"\d+", line)]
    assert numbers, line
    # the totals in the sentence are total, high, medium, low: they add up
    assert numbers[0] == sum(numbers[1:4]), line


def test_binary_request_bodies_are_collapsed_and_huge_responses_truncated(adv_report):
    _, texts = paragraphs(adv_report)
    joined = "\n".join(texts)
    assert "�" not in joined                                           # no "�PNG" garbage
    assert "[binary data omitted]" in joined
    assert "row 00000" in joined and "row 00041" not in joined              # /api/big/dump is cut after 40 lines ...
    assert re.search(r"\[truncated, \d+ more characters\]", joined)         # ... and says so
    assert os.path.getsize(adv_report) < 120_000                            # not 60 KB per table cell


def test_the_upload_advice_lists_each_recommendation_once(adv_report):
    """The Word advice printed the whitelist line twice and never the OSS one (the HTML report had all of them)."""
    from configparser import ConfigParser
    from lib.common import paths
    parser = ConfigParser(interpolation=None)
    parser.read(paths.resource("doc", "lang.ini"), encoding="utf-8")
    _, texts = paragraphs(adv_report)
    joined = "\n".join(texts)
    for n in (2, 3, 4):
        line = parser["en"]["{r_sug_upload_%d}" % n]
        assert joined.count(line) == 1, line


def test_every_finding_still_appears_when_one_has_a_text_answer(adv_report):
    document, texts = paragraphs(adv_report)
    headings = [t for t in texts if re.match(r"^2\.\d+ ", t.strip())]
    assert len(headings) >= 14, headings[:3]


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
@pytest.mark.parametrize("lang", ["zh", "en", "fr", "es", "ja"])
def test_a_real_word_processor_opens_the_report_of_every_language(lang, fixture_site, tmp_path):
    import sys
    from tests.conftest import ROOT
    work = tmp_path / "w"
    env = dict(os.environ, PACKER_FUZZER_WORKDIR=str(work), PACKER_FUZZER_OFFLINE="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "PackerFuzzer.py"), "-u", fixture_site.url, "-l", lang, "-t", "adv",
                           "-r", "doc", "-s", "lo"], capture_output=True, text=True, timeout=600, env=env, cwd=str(tmp_path))
    assert proc.returncode == 0 and "[Err]" not in proc.stdout + proc.stderr, proc.stdout + proc.stderr
    docx = str(work / "reports" / "lo.docx")
    out = tmp_path / "pdf"
    out.mkdir()
    profile = tmp_path / "lo-profile"                                       # LibreOffice instances share one profile (and fail
    done = subprocess.run(["soffice", "-env:UserInstallation=" + profile.as_uri(), "--headless",   # when two start at once)
                           "--convert-to", "pdf", "--outdir", str(out), docx], capture_output=True, text=True, timeout=240)
    pdf = out / "lo.pdf"
    assert pdf.exists() and pdf.stat().st_size > 5000, done.stdout + done.stderr
    if shutil.which("pdftotext"):
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
        assert "2020" not in text and "{" + "copyright_year}" not in text
        assert "Version %s" % about.VERSION in text and "© %s" % about.COPYRIGHT_YEAR in text.replace("©  ", "© ")
        assert not re.search(r"\{(?:[a-z]+_)+[a-z]+\}", text)               # no placeholder survived into the rendering
    if shutil.which("pdfinfo"):
        pages = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout).group(1))
        assert 8 <= pages <= 30, pages                                      # a sensible length, not one page per cell


def test_docx_text_helpers():
    from lib.reports.wordtools import collapse_binary, docx_text, pretty_json
    assert pretty_json('{"b":1,"a":[1,2]}').splitlines()[0] == "{"
    assert pretty_json("not json {") == "not json {" and pretty_json(None) == "" and pretty_json('"x"') == '"x"'
    assert collapse_binary("ok line\n�PNG\n\x1a\nIH��6EVI\nlast") == "ok line\n[binary data omitted]\nlast"
    assert collapse_binary("plain text with one � inside a long enough line of readable words") .count("�") == 1
    assert docx_text("plain readable text\x00 with a stray nul") == "plain readable text with a stray nul"   # kept, NUL stripped
    assert docx_text("\x00\x01\x02") == "[binary data omitted]"                                           # nothing readable at all
    long = "\n".join("line %d" % i for i in range(100))
    cut = docx_text(long, truncated_note="... [{n} more]").split("\n")
    assert len(cut) == 41 and cut[39] == "line 39" and cut[40].startswith("... [") and cut[40].endswith(" more]")
    assert len(docx_text("x" * 10000)) < 2600
