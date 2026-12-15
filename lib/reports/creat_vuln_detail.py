#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os,sqlite3,time,json
from docx import Document   #用来建立一个word对象
from copy import deepcopy
from docx.shared import Pt  #用来设置字体的大小
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import RGBColor
from urllib.parse import urlparse
from lib.common.utils import Utils
from lib.reports.dbconn import docx_connect, xml_safe
from lib.reports.wordtools import docx_text, keep_rows_together, pretty_json, split_pair
from lib.Database import DatabaseType
from lib.common.CreatLog import creatLog
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement  # (docx.oxml.xmlchemy.OxmlElement is gone since python-docx 1.0: issue #86)
from lib.common.cmdline import CommandLines


def label(key, number=None):
    """A translated caption without its trailing colon, then ``: `` (or `` 1: `` for a numbered one)."""
    text = Utils().getMyWord(key).rstrip("：: ")
    return text + (" %d" % number if number else "") + ": "


class Creat_vuln_detail(): # 表格首行背景色设置

    def __init__(self,projectTag):
        self.projectTag = projectTag
        self.creat_num = 1
        self.creat_num1 = 1
        self.log = creatLog().get_logger()

    def copy_table_after(self,table, paragraph):
        tbl, p = table._tbl, paragraph._p
        new_tbl = deepcopy(tbl)
        p.addnext(new_tbl)

    def insert_paragraph_after(self,paragraph, text=None, style=None):
        new_p = OxmlElement("w:p")
        paragraph._p.addnext(new_p)
        new_para = Paragraph(new_p, paragraph._parent)
        if text:
            new_para.add_run(text)
        if style is not None:
            new_para.style = style
        return new_para

    def move_table_after(self, table, paragraph):
        tbl, p = table._tbl, paragraph._p
        p.addnext(tbl)

    def tabBgColor(self,table, cols, colorStr):
        shading_list = locals()
        for i in range(cols):
            shading_list['shading_elm_' + str(i)] = parse_xml(
                r'<w:shd {} w:fill="{bgColor}"/>'.format(nsdecls('w'), bgColor=colorStr))
            table.rows[0].cells[i]._tc.get_or_add_tcPr().append(shading_list['shading_elm_' + str(i)])

    def locat_detail(self,document):
        for para in document.paragraphs:
            for i in range(len(para.runs)):
                if "{vuln_deta}" in para.runs[i].text:
                    para.runs[i].text = para.runs[i].text.replace('{vuln_deta}', '')
                    para1 = para.insert_paragraph_before("")
        return para1

    def creat_table(self,document,vuln_info,para2):
        colorStr = 'F5F5F5'
        row = col = 1
        table = document.add_table(row, col)
        table.rows[0].cells[0].text = docx_text(vuln_info, truncated_note=Utils().getMyWord("{text_truncated}"))
        keep_rows_together(table)
        Creat_vuln_detail(self.projectTag).tabBgColor(table, col, colorStr)
        Creat_vuln_detail(self.projectTag).move_table_after(table, para2)

    def creat_detail(self,document):
        para1 = Creat_vuln_detail(self.projectTag).locat_detail(document)
        projectDBPath = DatabaseType(self.projectTag).getPathfromDB() + self.projectTag + ".db"
        connect = docx_connect(os.sep.join(projectDBPath.split('/')))
        cursor = connect.cursor()
        connect.isolation_level = None
        sql = "select * from vuln"
        cursor.execute(sql)
        vuln_infos = cursor.fetchall()
        k = len(vuln_infos)
        try:
            for vuln_info in vuln_infos:
                try:  # one odd finding must not cost the following ones their description
                    if vuln_info[3] == "unAuth" and vuln_info[4] == 1:
                        sql = "select * from api_tree where id='%s'" % (vuln_info[1])
                        cursor.execute(sql)
                        api_infos = cursor.fetchall()
                        for api_info in api_infos:
                            para2 = para1.insert_paragraph_before("")
                            UserLogin = api_info[2]
                            api_path = api_info[1]
                            run = para2.add_run("2."+ str(self.creat_num) + " " + str(UserLogin) + Utils().getMyWord("{r_vuln_unauth}") + "\n")
                            run.font.name = "Arial"
                            run.font.size = Pt(16)
                            run.font.bold = True
                            sql = "select path from js_file where id='%s'" % (vuln_info[2])
                            cursor.execute(sql)
                            js_paths = cursor.fetchall()
                            for js_path in js_paths:
                                run2 = para2.add_run(Utils().getMyWord("{r_api_addr}"))
                                run2.font.name = "Arial"
                                run2.font.size = Pt(10)
                                run2.font.bold = True
                                run3 = para2.add_run(api_path)
                                run3.font.name = "Arial"
                                run3.font.size = Pt(10)
                                run4 = para2.add_run("\n" + Utils().getMyWord("{r_api_js}"))
                                run4.font.name = "Arial"
                                run4.font.size = Pt(10)
                                run4.font.bold = True
                                run5 = para2.add_run(js_path[0])
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5 = para2.add_run("\n" + Utils().getMyWord("{r_api_res}"))
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5.font.bold = True
                                self.creat_num = self.creat_num + 1
                                vuln_info_js_unicode = pretty_json(vuln_info[6])
                                Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info_js_unicode, para2)
                    elif vuln_info[3] == "unAuth" and vuln_info[4] == 2:
                        sql = "select * from api_tree where id='%s'" % (vuln_info[1])
                        cursor.execute(sql)
                        api_infos = cursor.fetchall()
                        for api_info in api_infos:
                            para2 = para1.insert_paragraph_before("")
                            UserLogin = api_info[2]
                            api_path = api_info[1]
                            run = para2.add_run("2." + str(self.creat_num) + " " + str(UserLogin) + Utils().getMyWord("{r_vuln_unauth_maybe}") + "\n")
                            run.font.name = "Arial"
                            run.font.size = Pt(16)
                            run.font.bold = True
                            sql = "select path from js_file where id='%s'" % (vuln_info[2])
                            cursor.execute(sql)
                            js_paths = cursor.fetchall()
                            for js_path in js_paths:
                                run2 = para2.add_run(Utils().getMyWord("{r_api_addr}"))
                                run2.font.name = "Arial"
                                run2.font.size = Pt(10)
                                run2.font.bold = True
                                run3 = para2.add_run(api_path)
                                run3.font.name = "Arial"
                                run3.font.size = Pt(10)
                                run4 = para2.add_run("\n" + Utils().getMyWord("{r_api_js}"))
                                run4.font.name = "Arial"
                                run4.font.size = Pt(10)
                                run4.font.bold = True
                                run5 = para2.add_run(js_path[0])
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5 = para2.add_run("\n" + Utils().getMyWord("{r_api_res}"))
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5.font.bold = True
                                self.creat_num = self.creat_num + 1
                                vuln_info_js_unicode = pretty_json(vuln_info[6])
                                Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info_js_unicode, para2)
                    elif vuln_info[3] == "INFO":
                        sql = "select * from js_file where id='%s'" % (vuln_info[2])
                        cursor.execute(sql)
                        js_infos = cursor.fetchall()
                        for js_info in js_infos:
                            js_name = js_info[1]
                            js_path = js_info[2]
                            para2 = para1.insert_paragraph_before("")
                            run = para2.add_run("2." + str(self.creat_num) + " " + str(js_name) + Utils().getMyWord("{r_vuln_info}") + "\n")
                            run.font.name = "Arial"
                            run.font.size = Pt(16)
                            run.font.bold = True
                            run2 = para2.add_run(Utils().getMyWord("{r_js_path}"))
                            run2.font.name = "Arial"
                            run2.font.size = Pt(10)
                            run2.font.bold = True
                            run3 = para2.add_run(js_path)
                            run3.font.name = "Arial"
                            run3.font.size = Pt(10)
                            run4 = para2.add_run("\n" + Utils().getMyWord("{r_js_des}"))
                            run4.font.name = "Arial"
                            run4.font.size = Pt(10)
                            run4.font.bold = True
                            run5 = para2.add_run(vuln_info[8])
                            run5.font.name = "Arial"
                            run5.font.size = Pt(10)
                            run6 = para2.add_run("\n" + Utils().getMyWord("{r_js_detial}"))
                            run6.font.name = "Arial"
                            run6.font.size = Pt(10)
                            run6.font.bold = True
                            self.creat_num = self.creat_num + 1
                            Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[7], para2)
                    elif vuln_info[3] == "CORS":
                        sql = "select vaule from info where name='%s'" % ("host")
                        cursor.execute(sql)
                        infos = cursor.fetchall()
                        for info in infos:
                            api_path = info[0]
                        para2 = Creat_vuln_detail(self.projectTag).insert_paragraph_after(para1)
                        para3 = para2.insert_paragraph_before("")
                        run5 = para3.add_run("2." + str(self.creat_num) + " " + str(api_path) + Utils().getMyWord("{r_vuln_CORS}") + "\n")
                        run5.font.name = "Arial"
                        run5.font.size = Pt(16)
                        run5.font.bold = True
                        run6 = para3.add_run(label("{vuln_path}"))
                        run6.font.name = "Arial"
                        run6.font.size = Pt(10)
                        run6.font.bold = True
                        run7 = para3.add_run(api_path)
                        run7.font.name = "Arial"
                        run7.font.size = Pt(10)
                        run8 = para3.add_run("\n" + Utils().getMyWord("{response_head}"))
                        run8.font.name = "Arial"
                        run8.font.size = Pt(10)
                        run8.font.bold = True
                        Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[7], para2)
                        run9 = para2.add_run("\n" + Utils().getMyWord("{request_head}"))
                        run9.font.name = "Arial"
                        run9.font.size = Pt(10)
                        run9.font.bold = True
                        Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[5], para3)
                except Exception as e:
                    self.log.error("[Err] finding %s: %s" % (vuln_info[0], e))
            for vuln_info in vuln_infos:
                try:  # one odd finding must not cost the following ones their description
                    if vuln_info[3] == "passWord":
                        sql = "select * from api_tree where id='%s'" % (vuln_info[1])
                        cursor.execute(sql)
                        api_infos = cursor.fetchall()
                        for api_info in api_infos:
                            para2 = Creat_vuln_detail(self.projectTag).insert_paragraph_after(para1)
                            para3 = para2.insert_paragraph_before("")
                            UserLogin = api_info[2]
                            api_path = api_info[1]
                            run = para3.add_run("2." + str(k - self.creat_num1 + 1) + " " + str(UserLogin) + Utils().getMyWord(
                                "{r_vuln_passWord}") + "\n")
                            run.font.name = "Arial"
                            run.font.size = Pt(16)
                            run.font.bold = True
                            sql = "select path from js_file where id='%s'" % (vuln_info[2])
                            cursor.execute(sql)
                            js_paths = cursor.fetchall()
                            for js_path in js_paths:
                                run2 = para3.add_run(Utils().getMyWord("{r_api_addr}"))
                                run2.font.name = "Arial"
                                run2.font.size = Pt(10)
                                run2.font.bold = True
                                run3 = para3.add_run(api_path)
                                run3.font.name = "Arial"
                                run3.font.size = Pt(10)
                                run4 = para3.add_run("\n" + Utils().getMyWord("{r_api_js}"))
                                run4.font.name = "Arial"
                                run4.font.size = Pt(10)
                                run4.font.bold = True
                                run5 = para3.add_run(js_path[0])
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5 = para3.add_run("\n" + Utils().getMyWord("{r_api_res}"))
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5.font.bold = True
                                self.creat_num1 = self.creat_num1 + 1
                                vuln_info_js_unicode = pretty_json(vuln_info[6])
                                Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info_js_unicode, para2)
                                run6 = para2.add_run(Utils().getMyWord("{request_info}"))
                                run6.font.name = "Arial"
                                run6.font.size = Pt(10)
                                run6.font.bold = True
                                vuln_info_js_unicode = pretty_json(vuln_info[5])
                                Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info_js_unicode, para3)

                        # sql = "select vaule from info where name='%s'" % ("url")
                        # cursor.execute(sql)
                        # infos = cursor.fetchall()
                        # for info in infos:
                        #     para2 = para1.insert_paragraph_before("")
                        #     api_path = info[0]
                        #     run = para2.add_run("2." + str(self.creat_num1) + " " + str(api_path) + Utils().getMyWord("{r_vuln_CORS}") + "\n")
                        #     run.font.name = "Arial"
                        #     run.font.size = Pt(16)
                        #     run.font.bold = True
                        #     run2 = para2.add_run("网址:")
                        #     run2.font.name = "Arial"
                        #     run2.font.size = Pt(10)
                        #     run2.font.bold = True
                        #     run3 = para2.add_run(api_path)
                        #     run3.font.name = "Arial"
                        #     run3.font.size = Pt(10)
                        #     run4 = para2.add_run("\n" + "请求头:")
                        #     run4.font.name = "Arial"
                        #     run4.font.size = Pt(10)
                        #     run4.font.bold = True
                        #     self.creat_num1 = self.creat_num1 + 1
                        #     Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[5], para2)
                        #     para4 = para2.insert_paragraph_before("")
                        #     run5 = para4.add_run("\n" + "响应头:")
                        #     run5.font.name = "Arial"
                        #     run5.font.size = Pt(10)
                        #     run5.font.bold = True
                        #     Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[7], para4)
                    elif vuln_info[3] == "BAC":
                        sql = "select * from api_tree where id='%s'" % (vuln_info[1])
                        cursor.execute(sql)
                        api_infos = cursor.fetchall()
                        for api_info in api_infos:
                            para2 = Creat_vuln_detail(self.projectTag).insert_paragraph_after(para1)
                            para3 = para2.insert_paragraph_before("")
                            UserLogin = api_info[2]
                            api_path = api_info[1]
                            run = para3.add_run("2." + str(k - self.creat_num1 + 1) + " " + str(UserLogin) + Utils().getMyWord("{r_vuln_bac}") + "\n")
                            run.font.name = "Arial"
                            run.font.size = Pt(16)
                            run.font.bold = True
                            sql = "select path from js_file where id='%s'" % (vuln_info[2])
                            cursor.execute(sql)
                            js_paths = cursor.fetchall()
                            for js_path in js_paths:
                                run2 = para3.add_run(Utils().getMyWord("{r_api_addr}"))
                                run2.font.name = "Arial"
                                run2.font.size = Pt(10)
                                run2.font.bold = True
                                run3 = para3.add_run(api_path)
                                run3.font.name = "Arial"
                                run3.font.size = Pt(10)
                                run4 = para3.add_run("\n" + Utils().getMyWord("{r_api_js}"))
                                run4.font.name = "Arial"
                                run4.font.size = Pt(10)
                                run4.font.bold = True
                                run5 = para3.add_run(js_path[0])
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5 = para3.add_run("\n" + Utils().getMyWord("{request_info}"))
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5.font.bold = True
                                self.creat_num1 = self.creat_num1 + 1
                                requests, responses = split_pair(vuln_info[5]), split_pair(vuln_info[6])
                                info1 = (label("{request_info}", 1) + requests[0] + "\n\n" +
                                         label("{request_info}", 2) + requests[1])
                                info2 = (label("{respons_info}", 1) + responses[0] + "\n\n" +
                                         label("{respons_info}", 2) + responses[1])
                                Creat_vuln_detail(self.projectTag).creat_table(document, info2 ,para2)
                                run6 = para2.add_run("\n" + Utils().getMyWord("{r_api_res}"))
                                run6.font.name = "Arial"
                                run6.font.size = Pt(10)
                                run6.font.bold = True
                                Creat_vuln_detail(self.projectTag).creat_table(document, info1, para3)
                    elif vuln_info[3] == "upLoad":
                        sql = "select * from api_tree where id='%s'" % (vuln_info[1])
                        cursor.execute(sql)
                        api_infos = cursor.fetchall()
                        for api_info in api_infos:
                            para2 = Creat_vuln_detail(self.projectTag).insert_paragraph_after(para1)
                            para3 = para2.insert_paragraph_before("")
                            UserLogin = api_info[2]
                            api_path = api_info[1]
                            run = para3.add_run(
                                "2." + str(k - self.creat_num1 + 1) + " " + str(UserLogin) + Utils().getMyWord("{r_vuln_upload}") + "\n")
                            run.font.name = "Arial"
                            run.font.size = Pt(16)
                            run.font.bold = True
                            sql = "select path from js_file where id='%s'" % (vuln_info[2])
                            cursor.execute(sql)
                            js_paths = cursor.fetchall()
                            for js_path in js_paths:
                                run2 = para3.add_run(Utils().getMyWord("{r_api_addr}"))
                                run2.font.name = "Arial"
                                run2.font.size = Pt(10)
                                run2.font.bold = True
                                run3 = para3.add_run(api_path)
                                run3.font.name = "Arial"
                                run3.font.size = Pt(10)
                                run4 = para3.add_run("\n" + Utils().getMyWord("{r_api_js}"))
                                run4.font.name = "Arial"
                                run4.font.size = Pt(10)
                                run4.font.bold = True
                                run5 = para3.add_run(js_path[0])
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5 = para3.add_run("\n" + Utils().getMyWord("{request_info}"))
                                run5.font.name = "Arial"
                                run5.font.size = Pt(10)
                                run5.font.bold = True
                                self.creat_num1 = self.creat_num1 + 1
                                Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[6], para2)
                                run6 = para2.add_run("\n" + Utils().getMyWord("{r_api_res}"))
                                run6.font.name = "Arial"
                                run6.font.size = Pt(10)
                                run6.font.bold = True
                                Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[5], para3)
                    elif vuln_info[3] == "SQL":
                        # this branch never looked its API up and printed the one an earlier branch had left behind:
                        # the SQL injection found on /api/search was listed under /api/file/upload
                        sql = "select * from api_tree where id='%s'" % (vuln_info[1])
                        cursor.execute(sql)
                        api_info = cursor.fetchone() or (vuln_info[1], "?", "?")
                        para2 = Creat_vuln_detail(self.projectTag).insert_paragraph_after(para1)
                        para3 = para2.insert_paragraph_before("")
                        UserLogin = api_info[2]
                        api_path = api_info[1]
                        run = para3.add_run(
                            "2." + str(k - self.creat_num1 + 1) + " " + str(UserLogin) + Utils().getMyWord("{r_vuln_sql}") + "\n")
                        run.font.name = "Arial"
                        run.font.size = Pt(16)
                        run.font.bold = True
                        sql = "select path from js_file where id='%s'" % (vuln_info[2])
                        cursor.execute(sql)
                        js_paths = cursor.fetchall()
                        for js_path in js_paths:
                            run2 = para3.add_run(Utils().getMyWord("{r_api_addr}"))
                            run2.font.name = "Arial"
                            run2.font.size = Pt(10)
                            run2.font.bold = True
                            run3 = para3.add_run(api_path)
                            run3.font.name = "Arial"
                            run3.font.size = Pt(10)
                            run4 = para3.add_run("\n" + Utils().getMyWord("{r_api_js}"))
                            run4.font.name = "Arial"
                            run4.font.size = Pt(10)
                            run4.font.bold = True
                            run5 = para3.add_run(js_path[0])
                            run5.font.name = "Arial"
                            run5.font.size = Pt(10)
                            run5 = para3.add_run("\n" + Utils().getMyWord("{request_info}"))
                            run5.font.name = "Arial"
                            run5.font.size = Pt(10)
                            run5.font.bold = True
                            self.creat_num1 = self.creat_num1 + 1
                            Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[6], para2)
                            run6 = para2.add_run("\n" + Utils().getMyWord("{r_api_res}"))
                            run6.font.name = "Arial"
                            run6.font.size = Pt(10)
                            run6.font.bold = True
                            Creat_vuln_detail(self.projectTag).creat_table(document, vuln_info[5], para3)
                except Exception as e:
                    self.log.error("[Err] finding %s: %s" % (vuln_info[0], e))
            self.log.debug("vuln_detail模块正常")
        except Exception as e:
            self.log.error("[Err] %s" % e)
