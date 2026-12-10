# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import optparse
import sys

_options = None


def build_parser():
    parse = optparse.OptionParser()
    parse.add_option('-u', '--url', dest='url', help='Please Enter the Target Site')
    parse.add_option('-c', '--cookie', dest='cookie', help='Please Enter the Site Cookies')
    parse.add_option('-d', '--head', dest='head', default='Cache-Control:no-cache', help='Please Enter the extra HTTP head')
    parse.add_option('-l', '--lang', dest='language', help='Please Select Language')
    parse.add_option('-t', '--type', dest='type', default='simple', help='Please Select Scan Mode')
    parse.add_option('-p', '--proxy', dest='proxy', type=str, help='Please Enter your own Proxy Address')
    parse.add_option('-j', '--js', dest='js', type=str, help='Extra JS Files')
    parse.add_option('-b', '--base', dest='baseurl', type=str, help='Please Enter the baseurl')
    parse.add_option('-r', '--report', dest='report', default='html,doc', type=str, help='Choose your report\'s type')
    parse.add_option('-e', '--ext', dest='ext', default='off', type=str, help='Enable Extensions')
    parse.add_option('-f', '--flag', dest='ssl_flag', default='0', type=str, help='SSL SEC FLAG')
    parse.add_option('-s', '--silent', dest='silent', type=str, help='Silent Mode (Custom Report Name)')
    parse.add_option('--st', '--sendtype', dest='sendtype', type=str, help='HTTP Request Type POST or GET')
    parse.add_option('--ct', '--contenttype', dest='contenttype', type=str, help='HTTP Request Header Content-Type')
    parse.add_option('--pd', '--postdata', dest='postdata', type=str, help='HTTP Request PostData (When Scanning)')
    parse.add_option('--ah', '--apihost', dest='apihost', type=str, help='ApiHost like: https://pocsir.com:777/')
    parse.add_option('--fe', '--fileext', dest='filenameextension', type=str, help='Api Filename Extension such as: .json')
    return parse


def normalize_url(url):
    """``example.com`` -> ``http://example.com`` (the scanner needs a scheme)."""
    url = url.strip()
    if "://" not in url:
        url = "http://" + url
    return url


def normalize(options):
    """Tidy up the raw option values once, so no other module has to."""
    if options.url:
        options.url = normalize_url(options.url)
    options.type = (options.type or "simple").lower()
    if options.type not in ("simple", "adv"):
        options.type = "simple"
    if options.sendtype:
        options.sendtype = options.sendtype.upper()
    options.report = (options.report or "").lower()
    options.ext = (options.ext or "off").lower()
    return options


def parse_args(argv=None, require_url=True):
    parse = build_parser()
    (options, args) = parse.parse_args(argv)
    if require_url and options.url is None:
        parse.print_help()
        sys.exit(0)
    return normalize(options)


def set_options(options):
    """Install an already built options object (used by tests / embedders)."""
    global _options
    _options = options
    return options


def peek_options():
    """Options if they were parsed already, otherwise ``None`` (never parses)."""
    return _options


class CommandLines():

    def cmd(self):
        global _options
        if _options is None:
            _options = parse_args()
        return _options


if __name__ == '__main__':
    print(CommandLines().cmd().cookie)
