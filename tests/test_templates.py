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
