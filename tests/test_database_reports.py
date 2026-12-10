"""SQL safety, the weak-password bookkeeping and report escaping."""
import json
import sqlite3

import pytest

from lib.PostDataText import PostsDataText
from lib.reports.dbconn import html_connect

HOSTILE = '<script>alert(1)</script>"\'&'


def test_html_connect_escapes_every_text_column(tmp_path):
    path = str(tmp_path / "t.db")
    db = sqlite3.connect(path)
    db.execute("create table t(a text, b integer, c text)")
    db.execute("insert into t values (?,?,?)", (HOSTILE, 7, None))
    db.commit()
    db.close()
    row = html_connect(path).execute("select a, b, c from t").fetchone()
    assert "<script>" not in row[0] and "&lt;script&gt;" in row[0] and "&quot;" in row[0]
    assert row[1] == 7 and row[2] is None  # numbers / NULL are untouched


def test_posts_data_text_pairs_form_and_json_bodies(monkeypatch):
    """datas[i] and jsondatas[i] are ONE request: the old ``product`` sent every combination."""
    sent = []

    class Response:
        status_code = 200
        text = "ok"

    class Client:
        def __init__(self, options):
            pass

        def headers(self, content_type=None):
            return {}

        def post(self, url, **kwargs):
            sent.append(kwargs.get("data"))
            return Response()

    import lib.PostDataText as module
    monkeypatch.setattr(module, "HttpClient", Client)

    class Options:
        contenttype = None

    poster = PostsDataText("http://x/api", Options())
    result = poster.run(["u=a&p=1", "u=b&p=2", "u=c&p=3"], [{"u": "a"}, {"u": "b"}, {"u": "c"}])
    assert sorted(sent) == ["u=a&p=1", "u=b&p=2", "u=c&p=3"]  # 3 requests, not 9
    assert set(result) == {json.dumps({"u": "a"}), json.dumps({"u": "b"}), json.dumps({"u": "c"})}
    with pytest.raises(ValueError):
        poster.run(["a"], [{"a": 1}, {"a": 2}])
