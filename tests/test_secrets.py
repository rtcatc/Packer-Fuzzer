"""Credential detection: real secrets are found, the false positives seen on real bundles are not."""
import pytest

from lib.vuln import secrets
from lib.vuln.InfoTest import InfoTest

MARKERS = secrets.compile_markers([
    ("password", "Password Info"), ("email", "email address"), ("AccessKeyId", "Access Key Id"),
    ("secret", "secret Key"), ("token", "token"), ("appSecret", "App Secret"), ("client_id", "Client id"),
    ("accesstoken", "Access Token"), ("APP_KEY", "Third APP Key"), ("MQTT", "MQTT"),
])


def scan(code):
    return [(label, value) for value, _, label in secrets.scan(code, MARKERS)]


@pytest.mark.parametrize("label,secret", [
    ("Aliyun AccessKey Id", "LTAI5tAbCdEfGhIjKlMnOpQr"),
    ("AWS Access Key Id", "AKIA" + "IOSFODNN7EXAMPLE"),
    ("Tencent Cloud SecretId", "AKID" + "a1B2c3D4" * 4),
    ("Google API Key", "AIza" + "SyD-9tSrke72PouQMnMX-a7eZSW0jkFMBWY"),
    ("GitHub Token", "ghp_" + "a1B2c3D4e5" * 4),
    ("Stripe Live Key", "sk_live_" + "a1B2c3D4e5F6g7H8i9J0k1L2"),
    ("JWT", "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "dBjftJeZ4CVPmB92K27uhbUJU1p1r"),
    # assembled at run time: a literal in this shape is (rightly) refused by GitHub's push protection
    ("Slack Webhook", "https://hooks." + "slack.com/services/" + "T0123ABCD/" + "B0123ABCD/" + "abcdefghijklmnopqrstuvwx"),
    ("Credentials in URL", "mysql://" + "root:Sup3rS3cret@" + "db.internal.example.org"),
])
def test_value_shapes_are_found_whatever_the_key_is(label, secret):
    assert (label, secret) in scan('var cfg={whatever:"%s"};' % secret)


def test_private_key_needs_a_body_not_just_the_header():
    body = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC" * 3
    assert scan('k="-----BEGIN RSA PRIVATE KEY-----\\n%s\\n-----END RSA PRIVATE KEY-----"' % body)
    assert scan('var t="-----BEGIN RSA PRIVATE KEY-----\\n"+n.join("\\n")+"\\n-----END RSA PRIVATE KEY-----"') == []  # JSEncrypt


@pytest.mark.parametrize("code,label", [
    ('{appSecret:"s3cr3tFixtureValue"}', "App Secret"),
    ('{"AccessKeyId":"LTAI5tFixtureKey1234"}', "Aliyun AccessKey Id"),
    ('this.wxAppSecret="d41d8cd98f00b204e9800998ecf8427e"', "App Secret"),
    ('const dbPassword="Pr0dPassw0rd!"', "Password Info"),
    ('{client_id:"0b8bbd1c-5f0e-4a0c-9d1e-2f3a4b5c6d7e"}', "Client id"),
    ('{contactEmail:"support@acme-corp.com"}', "email address"),
    ('{appKey:"PRDizS4fIx8IUTiRk3"}', "Third APP Key"),
])
def test_key_value_pairs(code, label):
    assert label in [l for l, _ in scan(code)]


@pytest.mark.parametrize("code", [
    'e.token="__reservation_token__"',                       # identifier
    '{token:"keyword.$0",next:"@pop"}',                     # Monaco lexer token class
    '{token:"@brackets"}',
    'var m="Syntax error at token: "+a.value.toString()',    # the key is inside a sentence
    'var e="OldPassword=".concat(o.model.oldPassword,"&x=")',  # the key is inside a string
    'a="?client_id="+encodeURIComponent(t)',                 # ... a query string
    '{password:"Password",email:"邮箱",secret:"秘钥"}',      # placeholders and UI labels
    '{accessToken:"accessToken",tokenKey:"Admin-Token",refreshToken:"refresh_token"}',
    '{token:"xxxxxxxxxxxx",secret:"************",password:""}',
    'localStorage.setItem("token",res.token)',
    '{token:"abcdefgh"}',                                     # letters only and short: a word
    '{messagePassword:"Key:",icon:{password:"ly-icbc-icon--password"}}',
    '{name:"Fedor Indutny",email:"fedor@indutny.com"}',     # metadata of a bundled library
    '{email:"user@example.com",mail:"name@domain.com"}',     # placeholders
    'var t=this.$t("login.password"),s={secret:t}',
])
def test_false_positives_seen_on_real_bundles_stay_quiet(code):
    assert scan(code) == []


def test_a_value_is_reported_once_even_if_two_rules_see_it():
    found = scan('{AccessKeyId:"LTAI5tFixtureKey1234"}')
    assert [v for _, v in found].count("LTAI5tFixtureKey1234") == 1


def test_infotest_uses_the_config_markers():
    info = InfoTest("t")
    found = info.findings('var cfg={host:"/gw/",AccessKeyId:"LTAI5tFixtureKey1234",appSecret:"s3cr3tFixtureValue"};')
    assert {v for v, _, _ in found} == {"LTAI5tFixtureKey1234", "s3cr3tFixtureValue"}
    value, snippet, label = found[0]
    assert "AccessKeyId" in snippet and "'" not in snippet


def test_scan_is_fast_on_a_huge_one_line_file():
    import time
    text = ('a={token:"keyword.$0",key:1};' * 40000) + 'x="LTAI5tFixtureKey1234"'   # ~1 MB, thousands of candidates
    started = time.time()
    assert scan(text) == [("Aliyun AccessKey Id", "LTAI5tFixtureKey1234")]
    assert time.time() - started < 5
