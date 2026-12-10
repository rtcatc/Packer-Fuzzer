#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

import logging
import os

from lib.common import paths
from lib.common.cmdline import peek_options
from lib.common.utils import Utils

"""
1.from lib.common.CreatLog import creatLog
2._init_()里加入self.log = creatLog().get_logger()
3.self.log.debug("这里输入日志信息如api接口正常这样的")
4.self.log.info("这里输入print信息")
例如：
try:
    self.log.debug("正常输出信息")
except Exception as e:
    self.log.error("[Err] %s" %e)
需要使用日志记录的地方大致有一下几处：
    输入输出处，无论是从文件输入还是从网络等其他地方输入
    执行命令处
    调用函数处
"""

LOGGER_NAME = "PackerFuzzer"

logs = Utils().creatTag(6)  # 项目tag
log_name = "logs" + os.sep + Utils().creatTag(6) + ".log"  # 日志文件（相对工作目录）

_state = {"fh": None, "chd": None}


def _log_file():
    return paths.work(*log_name.split(os.sep))


class creatLog():

    def __init__(self, logger=None):
        # a dedicated logger: the old code configured the *root* logger, which also
        # funnelled every urllib3/requests debug line into the scan log
        self.logger = logging.getLogger(logger or LOGGER_NAME)

    def set_logger(self):
        if _state["fh"] is not None:
            return
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        os.makedirs(os.path.dirname(_log_file()), exist_ok=True)
        fh = logging.FileHandler(_log_file(), "w", encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter(
            "[%(levelname)s]--%(asctime)s-%(filename)s->%(funcName)s line:%(lineno)d: %(message)s\n"))
        chd = logging.StreamHandler()
        options = peek_options()
        silent = options is not None and options.silent is not None
        chd.setLevel(logging.ERROR if silent else logging.INFO)  # 静默模式不显示INFO
        chd.setFormatter(logging.Formatter())
        self.logger.addHandler(fh)
        self.logger.addHandler(chd)
        _state["fh"], _state["chd"] = fh, chd

    def get_logger(self):
        self.set_logger()
        return self.logger

    def info(self, message):
        self.get_logger().info(message)

    def remove_log_handler(self):
        for key in ("fh", "chd"):
            handler = _state[key]
            if handler is not None:
                self.logger.removeHandler(handler)
                handler.close()
                _state[key] = None
