# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Database access for the report builders."""
import html
import re
import sqlite3


def _escaped(raw):
    return html.escape(raw.decode("utf-8", errors="replace"), quote=True)


def html_connect(path):
    """Connection whose text columns come back HTML-escaped.

    Responses, parameters and file names are stored exactly as the target sent them (the old code
    percent-encoded some of them), and the HTML report is built with plain ``str.replace``: escaping
    every text value at read time keeps a hostile response from becoming markup of the report.
    """
    connection = sqlite3.connect(path)
    connection.text_factory = _escaped
    return connection


# characters XML 1.0 cannot carry: python-docx refuses them ("All strings must be XML compatible")
_XML_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def xml_safe(value):
    """``value`` as text that can be written into a docx run / table cell."""
    return _XML_ILLEGAL.sub("", "%s" % (value,))


def docx_connect(path):
    """Connection for the Word builders: text columns come back free of XML-illegal control characters.

    A response or request body that contains binary data (an upload test posts a real file) used to make
    the whole Word / txt / pdf report fail.
    """
    connection = sqlite3.connect(path)
    connection.text_factory = lambda raw: xml_safe(raw.decode("utf-8", errors="replace"))
    return connection
