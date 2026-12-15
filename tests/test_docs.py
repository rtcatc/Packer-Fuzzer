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
        install = text.split("## 🧬")[0]
        assert "npm" not in install and "brew install node" not in install
