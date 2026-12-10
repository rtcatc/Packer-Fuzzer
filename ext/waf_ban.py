#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

from lib.common.CreatLog import creatLog
from lib.common.http import HttpClient
from lib.common.utils import Utils


class ext():

    def __init__(self, projectTag, options):
        self.projectTag = projectTag
        self.options = options
        self.statut = 1   #0 disable  1 enable
        self.log = creatLog().get_logger()
        self.ban_title = ["您的访问请求可能对网站造成安全威胁","您的请求包含恶意行为","已被服务器拒绝拦截时间","Request blocked",
                          "The incident ID is","非法操作！","网站防火墙","已被网站管理员设置拦截","拦截提示","入侵防御系统",
                          "可能托管恶意活动","您正在试图非法攻击","玄武盾","检测到可疑访问","当前访问疑似黑客攻击","创宇盾","安全拦截",
                          "您的访问可能对网站造成威胁","此次访问可能会对网站造成安全威胁","have been blocked","您的访问被阻断",
                          "可能对网站造成安全威胁","您的请求是黑客攻击","WAF拦截"]

    def start(self):
        if self.statut == 1:
            self.run()

    def run(self):
        # HttpClient applies the cookie / extra header / proxy / ssl options (and copes with header values
        # that contain a colon, which ``head.split(':')[1]`` used to cut off)
        try:
            testWeb = HttpClient(self.options, timeout=7).get(self.options.url).text.strip()
        except Exception as e:  # a dead target is the scanner's business, not this extension's
            self.log.error("[Err] waf_ban: %s" % e)
            return
        for ban in self.ban_title:
            if ban in testWeb:
                print(Utils().tellTime() + "After a SaoCaoZuo your IP seems to be blocked by GeZhong 666666 de WAF !")
                return
