#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

import importlib.util
import os

from lib.common import paths
from lib.common.CreatLog import creatLog


class loadExtensions():
    """Runs every ``ext/*.py`` module: each one defines a class ``ext(projectTag, options)`` with ``start()``."""

    def __init__(self, projectTag, options):
        self.projectTag = projectTag
        self.options = options
        self.log = creatLog().get_logger()

    def extension_files(self):
        folder = paths.resource("ext")
        for root, dirs, files in os.walk(folder):
            dirs.sort()
            for file in sorted(files):
                if file.endswith(".py") and file != "__init__.py":
                    yield os.path.join(root, file)

    def runExt(self):
        for path in self.extension_files():
            name = os.path.splitext(os.path.basename(path))[0]
            try:
                spec = importlib.util.spec_from_file_location("packer_fuzzer_ext_" + name, path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.ext(self.projectTag, self.options).start()
            except Exception as e:  # a broken extension must not abort the scan
                self.log.error("[Err] extension %s: %s" % (name, e))
