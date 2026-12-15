"""The READMEs: no dead community block, and the English one follows the Chinese one."""
import re

from lib.common import paths


def read(*parts):
    return open(paths.resource(*parts), encoding="utf-8").read()


ZH, EN = read("README.md"), read("doc", "kiwi", "README.en.md")


def test_no_dead_wechat_block_in_either_language():
    for text in (ZH, EN):
        assert "QR-code" not in text and "PF-QRcode" not in text and "DMT-QRcode" not in text
    assert "微信讨论群" not in ZH


def test_english_readme_has_the_same_sections_in_the_same_order():
    emoji = lambda text: [re.match(r"## +(\S+)", h).group(1) for h in re.findall(r"(?m)^## .+$", text)]
    assert len(emoji(ZH)) == len(emoji(EN))
    assert emoji(ZH) == emoji(EN)


def test_nodejs_is_no_longer_an_installation_step():
    for text in (ZH, EN):
        install = text.split("## 🎸")[1].split("\n## ")[0]
        assert "pip3 install -r requirements.txt" in install                      # the section really is the installation one
        assert "npm" not in install and "brew install node" not in install


def test_the_screenshots_exist_and_the_badge_shows_the_current_version():
    import os
    from lib.common import about
    for text, base in ((ZH, paths.resource()), (EN, paths.resource("doc", "kiwi"))):
        images = re.findall(r'<img src="(?!http)([^"]+)"', text)
        assert len(images) >= 3, images                                             # terminal, HTML report, Word report
        for image in images:
            assert os.path.isfile(os.path.join(base, image)), image
        assert "Version-%s-red" % about.VERSION in text


def test_every_command_line_option_is_documented_in_both_languages():
    from lib.common.cmdline import build_parser
    options = [o for option in build_parser().option_list for o in option._long_opts + option._short_opts]
    for text in (ZH, EN):
        missing = [o for o in options if o not in text and o != "--help"]
        assert missing == [], missing


def test_the_changelog_of_the_current_version_is_in_both_languages():
    from lib.common import about
    for text in (ZH, EN):
        assert re.search(r"(?m)^- v%s \d{4}/\d{2}/\d{2}$" % re.escape(about.VERSION), text)
    count = lambda text: len(re.findall(r"(?m)^  \d+\. ", text.split("- v%s " % about.VERSION)[1]))
    assert count(ZH) == count(EN)                                                   # the same items in both


def test_the_config_keys_named_in_the_readmes_exist():
    from configparser import ConfigParser
    parser = ConfigParser(interpolation=None)
    parser.read(paths.resource("config.ini"), encoding="utf-8")
    for text in (ZH, EN):
        for section, key in re.findall(r"\| `\[(\w+)\]` \| `(\w+)`", text):
            assert parser.has_option(section, key), (section, key)
