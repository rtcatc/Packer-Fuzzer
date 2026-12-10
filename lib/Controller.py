# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os

import requests

from lib.ParseJs import ParseJs
from lib.vulnTest import vulnTest
from lib.common.utils import Utils
from lib.getApiText import ApiText
from lib.ApiCollect import Apicollect
from lib.Database import DatabaseType
from lib.FuzzParam import FuzzerParam
from lib.CheckPacker import CheckPacker
from lib.PostApiText import PostApiText
from lib.common.beautyJS import BeautyJs
from lib.Recoverspilt import RecoverSpilt
from lib.CreateReport import CreateReport
from lib.getApiResponse import ApiResponse
from lib.LoadExtensions import loadExtensions
from lib.reports.stats import vuln_stats
from lib.common import paths
from lib.common.CreatLog import creatLog, log_name, logs


class TargetUnreachable(Exception):
    """The start page of the target could not be fetched at all."""


class Project():

    def __init__(self, url, options):
        self.url = url
        self.codes = {}
        self.options = options
        self.log = creatLog().get_logger()

    def collectResponses(self, db, responder):
        """Fetch the response text of every API that answered (default: GET, 405/401 ones with POST)."""
        sendtype = (self.options.sendtype or "").upper()
        cached = responder.texts

        def get_texts(urls):
            # the probe already downloaded these pages: only ask again for what is missing
            texts = {u: cached[u] for u in urls if u in cached}
            missing = [u for u in urls if u not in cached]
            if missing:
                texts.update(ApiText(missing, self.options).run())
            return texts

        if sendtype == "GET":
            texts = get_texts(db.allPathFromDB())
            db.updatePathsMethod(1)
            db.insertTextFromDB(texts)
        elif sendtype == "POST":
            texts = PostApiText(db.allPathFromDB(), self.options).run()
            db.updatePathsMethod(2)
            db.insertTextFromDB(texts)
        else:
            get_results = get_texts(db.sucesssPathFromDB())
            post_paths = db.wrongMethodFromDB()  # 获取post请求的path
            if post_paths:
                db.insertTextFromDB(PostApiText(post_paths, self.options).run())
            db.insertTextFromDB(get_results)

    def parseStart(self):
        log = self.log
        projectTag = logs
        if self.options.silent is not None:
            print("[TAG]" + projectTag)
        db = DatabaseType(projectTag)
        db.createDatabase()
        parser = ParseJs(projectTag, self.url, self.options)
        try:
            parser.parseJsStart()
        except requests.RequestException as e:
            raise TargetUnreachable("%s: %s" % (self.url, e))
        path_log = paths.work(*log_name.split(os.sep))
        path_db = os.path.abspath(db.getPathfromDB() + projectTag + ".db")
        log.info("[!] " + Utils().getMyWord("{db_path}") + path_db)  # 显示数据库文件路径
        log.info("[!] " + Utils().getMyWord("{log_path}") + path_log)  # 显示log文件路径
        checkResult = CheckPacker(projectTag, self.url, self.options, parser.html).checkStart()
        if checkResult == 1 or checkResult == 777:  # 打包器检测模块
            if checkResult != 777:  # 确保检测报错也能运行
                log.info("[!] " + Utils().getMyWord("{check_pack_s}"))
            RecoverSpilt(projectTag, self.options).recoverStart()
        else:
            log.info("[!] " + Utils().getMyWord("{check_pack_f}"))
        Apicollect(projectTag, self.options).apireCoverStart()
        responder = ApiResponse(db.apiPathFromDB(), self.options)
        self.codes = responder.run()
        db.insertResultFrom(self.codes)
        self.collectResponses(db, responder)
        if self.options.type == "adv":
            log.info("[!] " + Utils().getMyWord("{adv_start}"))
            log.info(Utils().tellTime() + Utils().getMyWord("{fuzzer_param}"))
            FuzzerParam(projectTag).FuzzerCollect()
            log.info(Utils().tellTime() + Utils().getMyWord("{beauty_js}"))
            BeautyJs(projectTag).rewrite_js()  # (after the parameter extraction: it works on the pristine code)
        log.info(Utils().tellTime() + Utils().getMyWord("{response_end}"))
        tests = vulnTest(projectTag, self.options)
        tests.testStart(self.url)
        if self.options.type == "adv":
            tests.advtestStart(self.options)
        if self.options.ext == "on":
            log.info("[+] " + Utils().getMyWord("{ext_start}"))
            loadExtensions(projectTag, self.options).runExt()
            log.info("[-] " + Utils().getMyWord("{ext_end}"))
        stats = vuln_stats(projectTag)
        log.info("[!] " + Utils().getMyWord("{co_discovery}") + str(stats.total) + Utils().getMyWord("{effective_vuln}") +
                 ": " + Utils().getMyWord("{r_l_h}") + str(stats.high) + Utils().getMyWord("{ge}") +
                 ", " + Utils().getMyWord("{r_l_m}") + str(stats.medium) + Utils().getMyWord("{ge}") +
                 ", " + Utils().getMyWord("{r_l_l}") + str(stats.low) + Utils().getMyWord("{ge}"))
        CreateReport(projectTag).create_repoter()
        log.info("[-] " + Utils().getMyWord("{all_end}"))
