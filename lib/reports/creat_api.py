#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

import os,sqlite3,time,json
from docx import Document   #用来建立一个word对象
from docx.shared import Pt  #用来设置字体的大小
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from urllib.parse import urlparse
from lib.common.utils import Utils
from lib.reports.dbconn import docx_connect, xml_safe
from lib.reports.wordtools import docx_text, keep_rows_together, pretty_json
from lib.Database import DatabaseType
from lib.common.CreatLog import creatLog
from lib.common.cmdline import CommandLines


class Creat_api():

    def __init__(self, projectTag):
        self.projectTag = projectTag
        self.creat_num = 1
        self.log = creatLog().get_logger()

    def move_table_after(self, table, paragraph):
        tbl, p = table._tbl, paragraph._p
        p.addnext(tbl)

    def tabBgColor(self,table, cols, colorStr):
        shading_list = locals()
        for i in range(cols):
            shading_list['shading_elm_' + str(i)] = parse_xml(
                r'<w:shd {} w:fill="{bgColor}"/>'.format(nsdecls('w'), bgColor=colorStr))
            table.rows[0].cells[i]._tc.get_or_add_tcPr().append(shading_list['shading_elm_' + str(i)])

    def locat_api(self,document):
        for para in document.paragraphs:
            for i in range(len(para.runs)):
                if "{api_list}" in para.runs[i].text:
                    para.runs[i].text = para.runs[i].text.replace('{api_list}', '')
                    para1 = para.insert_paragraph_before("")
        return para1

    def creat_table(self,document,vuln_info,para2):
        colorStr = 'F5F5F5'
        row = col = 1
        table = document.add_table(row, col)
        table.rows[0].cells[0].text = docx_text(vuln_info, truncated_note=Utils().getMyWord("{text_truncated}"))
        keep_rows_together(table)
        para3 = para2.insert_paragraph_before("")
        Creat_api(self.projectTag).tabBgColor(table, col, colorStr)
        Creat_api(self.projectTag).move_table_after(table, para2)

    def creat_api(self,document):
        para1 = Creat_api(self.projectTag).locat_api(document)
        projectDBPath = DatabaseType(self.projectTag).getPathfromDB() + self.projectTag + ".db"
        connect = docx_connect(os.sep.join(projectDBPath.split('/')))
        cursor = connect.cursor()
        connect.isolation_level = None
        sql = "select * from api_tree"
        cursor.execute(sql)
        api_infos = cursor.fetchall()
        for api_info in api_infos:
            if api_info[5] in (1, 2, 3):  # 3: destructive-looking, listed but never requested
                para2 = para1.insert_paragraph_before("")
                api_path = api_info[1]
                sql = "select path from js_file where id='%s'" % (api_info[6])
                cursor.execute(sql)
                js_paths = cursor.fetchall()
                for js_path in js_paths:
                    run2 = para2.add_run(Utils().getMyWord("{r_api_addr}") + "\n")
                    run2.font.name = "Arial"
                    run2.font.size = Pt(11)
                    run2.font.bold = True
                    run3 = para2.add_run(api_path)
                    run3.font.name = "Arial"
                    run3.font.size = Pt(11)
                    run4 = para2.add_run("\n" + Utils().getMyWord("{r_api_r_js}") + "\n")
                    run4.font.name = "Arial"
                    run4.font.size = Pt(11)
                    run4.font.bold = True
                    run5 = para2.add_run(js_path[0])
                    run5.font.name = "Arial"
                    run5.font.size = Pt(11)
                    run6 = para2.add_run("\n" + Utils().getMyWord("{r_api_res}") + "")
                    run6.font.name = "Arial"
                    run6.font.size = Pt(11)
                    run6.font.bold = True
                    try:
                        if api_info[5] == 3:  # never requested: say so instead of an empty answer
                            Creat_api(self.projectTag).creat_table(document, Utils().getMyWord("{risky_note}"), para2)
                        elif api_info[4] == None:
                            api_info1 = "\" \""
                            api_info_unicode = pretty_json(api_info1)
                            Creat_api(self.projectTag).creat_table(document, api_info_unicode, para2)
                        else:
                            api_info_unicode = pretty_json(api_info[4])
                            Creat_api(self.projectTag).creat_table(document, api_info_unicode, para2)
                        self.log.debug("api_info正常")
                    except Exception as e:
                        if api_info[4] == None:
                            api_info1 = "\" \""
                            Creat_api(self.projectTag).creat_table(document, api_info1, para2)
                        else:
                            Creat_api(self.projectTag).creat_table(document, api_info[4], para2)
                        self.log.error("[Err] %s" % e)
