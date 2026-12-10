# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""Central place for every filesystem location the tool touches.

Resources that ship with the tool (config.ini, doc/, ext/) are resolved from the
project root, so the scanner works no matter which directory it is started from.
Everything the tool *writes* (tmp/, logs/, reports/, main.db) goes below the
work directory, which defaults to the project root and can be redirected with the
``PACKER_FUZZER_WORKDIR`` environment variable (used by the test-suite).
"""

import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))


def workdir():
    return os.path.abspath(os.environ.get("PACKER_FUZZER_WORKDIR") or ROOT)


def resource(*parts):
    """Read-only files shipped with the tool."""
    return os.path.join(ROOT, *parts)


def work(*parts):
    """Files produced by a scan (created on demand by the callers)."""
    return os.path.join(workdir(), *parts)
