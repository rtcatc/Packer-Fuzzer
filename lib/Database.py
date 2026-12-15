# !/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""SQLite access for the scanner.

Every statement is parameterised (the old code glued URLs, JS snippets and HTTP
responses into SQL strings, so a single ``'`` in the data broke the insert and a
hostile target could inject SQL).  Connections are opened once per database file
and shared; writers take a lock, bulk work runs inside a single transaction.

``DatabaseType`` keeps the public method names the rest of the code base (and
user extensions in ``ext/``) already call.
"""

import contextlib
import os
import sqlite3
import threading
import time
from urllib.parse import urlparse

from lib.common import paths
from lib.common.CreatLog import creatLog
from lib.common.readConfig import ReadConfig
from lib.common.utils import Utils

NO_API = 7777777
SENSITIVE = 3  # api_tree.success of an API that looks destructive: listed and parsed, never requested (issue #41)  # api_id / js_id used by findings that do not belong to one API / JS file

_connections = {}
_connections_lock = threading.Lock()
_project_dirs = {}  # tag -> absolute project directory (with trailing separator)


class Sqlite(object):
    """A connection that can be shared between threads (all access is serialised)."""

    def __init__(self, path):
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self._in_tx = False

    def execute(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            return cur.lastrowid, cur.rowcount

    def executemany(self, sql, seq):
        with self.lock:
            cur = self.conn.executemany(sql, seq)
            return cur.rowcount

    def query(self, sql, params=()):
        with self.lock:
            return self.conn.execute(sql, params).fetchall()

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    @contextlib.contextmanager
    def transaction(self):
        with self.lock:
            if self._in_tx:  # nested: the outer transaction owns commit / rollback
                yield self
                return
            self.conn.execute("BEGIN")
            self._in_tx = True
            try:
                yield self
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")
            finally:
                self._in_tx = False

    def close(self):
        with self.lock:
            self.conn.close()


def _connect(path):
    path = os.path.abspath(path)
    with _connections_lock:
        db = _connections.get(path)
        if db is None:
            db = _connections[path] = Sqlite(path)
        return db


def close_all():
    """Close every cached connection (tests / long running embedders)."""
    with _connections_lock:
        for db in _connections.values():
            db.close()
        _connections.clear()
        _project_dirs.clear()


def host_dir(host):
    """Directory-safe host name (``:`` is not legal in Windows file names)."""
    return host.replace(":", "_")


def main_db_path():
    return paths.work("main.db")


def api_name(api_path):
    """Last non-empty path segment (``/api/login/`` -> ``login``, ``/`` -> ``/``).  A trailing slash used to give an
    empty name, which no name based check (login / upload) could ever match."""
    parts = [p for p in api_path.split("?")[0].split("/") if p]
    return parts[-1] if parts else "/"


class DatabaseType():

    def __init__(self, project_tag):
        self.projectTag = project_tag
        self.log = creatLog().get_logger()

    # ------------------------------------------------------------------ setup
    def _main(self):
        return _connect(main_db_path())

    def createDatabase(self):
        try:
            os.makedirs(os.path.dirname(main_db_path()), exist_ok=True)
            self._main().execute('''CREATE TABLE if not exists project(
                         id         INTEGER PRIMARY KEY     autoincrement,
                         tag        TEXT                    NOT NULL,
                         host       TEXT                            ,
                         time       INT                             ,
                         process    TEXT                            ,
                         finish     INT                             );''')
            self.log.debug("主数据库创建成功")
        except Exception as e:
            self.log.error("[Err] %s" % e)

    def createProjectDatabase(self, url, type, cloneTag):
        typeValue = "simple" if type == 1 else "adv"
        unixTime = int(time.time())
        domain = host_dir(urlparse(url).netloc)
        project_dir = paths.work("tmp", self.projectTag + "_" + domain)
        try:
            os.makedirs(project_dir, exist_ok=True)
            db = _connect(os.path.join(project_dir, self.projectTag + ".db"))
            with db.transaction():
                db.execute('''CREATE TABLE if not exists info(
                             name       TEXT    PRIMARY KEY     NOT NULL,
                             vaule      TEXT                            );''')
                db.execute('''CREATE TABLE if not exists js_file(
                             id         INTEGER PRIMARY KEY     autoincrement,
                             name       TEXT                    NOT NULL,
                             path       TEXT                            ,
                             local      TEXT                            ,
                             success    INT                             ,
                             spilt      INT                             );''')
                db.execute('''CREATE TABLE if not exists js_split_tree(
                             id         INTEGER PRIMARY KEY     autoincrement,
                             jsCode    TEXT                            ,
                             js_name    TEXT                            ,
                             js_result  TEXT                            ,
                             success    INT                             );''')
                db.execute('''CREATE TABLE if not exists api_tree(
                             id         INTEGER PRIMARY KEY     autoincrement,
                             path       TEXT                            ,
                             name       TEXT                    NOT NULL,
                             option     TEXT                            ,
                             result     TEXT                            ,
                             success    INT                             ,
                             from_js    INT                             );''')
                db.execute('''CREATE TABLE if not exists vuln(
                             id         INTEGER PRIMARY KEY     autoincrement,
                             api_id     INT                     NOT NULL,
                             js_id      INT                     NOT NULL,
                             type       TEXT                            ,
                             sure       INT                             ,
                             request_b  TEXT                            ,
                             response_b TEXT                            ,
                             response_h TEXT                            ,
                             des        TEXT                            );''')
                db.execute("CREATE INDEX IF NOT EXISTS idx_api_path ON api_tree(path)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_js_local ON js_file(local)")
                db.execute("CREATE INDEX IF NOT EXISTS idx_js_path ON js_file(path)")
                info = [('time', str(unixTime)), ('url', url), ('host', domain),
                        ('type', typeValue), ('tag', self.projectTag)]
                db.executemany("INSERT OR REPLACE INTO info(name, vaule) VALUES (?, ?)", info)
                db.execute("INSERT OR IGNORE INTO info(name) VALUES ('clone')")
            self._main().execute("INSERT into project (tag,host,time) VALUES (?,?,?)",
                                 (self.projectTag, domain, unixTime))
            _project_dirs.pop(self.projectTag, None)
            self.log.debug("数据库创建成功")
        except Exception as e:
            self.log.error("[Err] %s" % e)

    # ------------------------------------------------------------ project info
    def getPathfromDB(self):
        """Project directory, with a trailing path separator."""
        cached = _project_dirs.get(self.projectTag)
        if cached is None:
            row = self._main().one("select host from project where tag = ?", (self.projectTag,))
            if row is None:
                raise LookupError("unknown project tag: %s" % self.projectTag)
            cached = paths.work("tmp", self.projectTag + "_" + row["host"]) + os.sep
            _project_dirs[self.projectTag] = cached
        return cached

    def projectDBPath(self):
        return self.getPathfromDB() + self.projectTag + ".db"

    def db(self):
        return _connect(self.projectDBPath())

    def getURLfromDB(self):
        row = self.db().one("select vaule from info where name = 'url'")
        return row["vaule"]

    def getInfo(self, name, default=None):
        row = self.db().one("select vaule from info where name = ?", (name,))
        return row["vaule"] if row and row["vaule"] is not None else default

    def projectFiles(self):
        """Every downloaded file of the project (the database itself excluded)."""
        project_path = self.getPathfromDB()
        for parent, dirnames, filenames in os.walk(project_path, followlinks=True):
            for filename in sorted(filenames):
                if filename != self.projectTag + ".db" and not filename.startswith(self.projectTag + ".db"):
                    yield os.path.join(parent, filename)

    # ---------------------------------------------------------------- js files
    def getJsUrlFromDB(self, localFileName, projectPath=None):
        row = self.db().one("select path from js_file where local = ?", (localFileName,))
        return row["path"] if row else None

    def getJsIDFromDB(self, localFileName, projectPath=None):
        row = self.db().one("select id from js_file where local = ?", (localFileName,))
        return row["id"] if row else None

    def jsFileKnown(self, path):
        return self.db().one("select 1 from js_file where path = ?", (path,)) is not None

    def addJsFile(self, name, path, local, spilt=None, success=None):
        lastrowid, _ = self.db().execute(
            "insert into js_file(name,path,local,success,spilt) values (?,?,?,?,?)",
            (name, path, local, success, spilt))
        return lastrowid

    def setJsSuccess(self, local):
        self.db().execute("UPDATE js_file SET success = 1 WHERE local = ?", (local,))

    def addJsSplitTree(self, jsCode, js_name):
        lastrowid, _ = self.db().execute(
            "insert into js_split_tree(jsCode,js_name) values (?,?)", (jsCode, js_name))
        return lastrowid

    # --------------------------------------------------------------------- api
    def apiRecordToDB(self, js_path, api_path):
        localFileName = js_path.split(os.sep)[-1]
        jsFileID = self.getJsIDFromDB(localFileName)
        self.db().execute("insert into api_tree(path,name,from_js) values (?,?,?)",
                          (api_path, api_name(api_path), jsFileID))

    def apiRecordManyToDB(self, items):
        """items: iterable of (api_path, local_js_filename); skips APIs already stored."""
        db = self.db()
        with db.transaction():
            ids = {}
            for api_path, local in items:
                if local not in ids:
                    ids[local] = self.getJsIDFromDB(local)
                db.execute(
                    "insert into api_tree(path,name,from_js) select ?,?,? "
                    "where not exists (select 1 from api_tree where path = ?)",
                    (api_path, api_name(api_path), ids[local], api_path))

    # 判断API在数据库内是否已经存在
    def apiHaveOrNot(self, api_path):
        return self.db().one("select 1 from api_tree where path = ?", (api_path,)) is None

    def _paths_where(self, where, params=()):
        return [row["path"] for row in self.db().query("select path from api_tree where " + where, params)]

    # 获取数据库里面的path
    def apiPathFromDB(self):
        """Every path that may be requested (the destructive-looking ones are left out)."""
        return [row["path"] for row in self.db().query("select path from api_tree where success is null or success <> ?", (SENSITIVE,))]

    def markSensitive(self, paths):
        """Flag APIs as destructive-looking: they stay in the tree (with their parameters) but are not requested."""
        with self.db().transaction():
            for path in paths:
                self.db().execute("UPDATE api_tree SET success = ? WHERE path = ?", (SENSITIVE, path))

    def sensitiveApis(self):
        return self.db().query("select * from api_tree where success = ? order by id", (SENSITIVE,))

    # 获取success为1的路径
    def sucesssPathFromDB(self):
        return self._paths_where("success=1")

    # 获取sucess为2的路径 post请求
    def wrongMethodFromDB(self):
        return self._paths_where("success=2")

    # 获取sucess为1和2的所有存在路径
    def allPathFromDB(self):
        return self._paths_where("success=1 or success=2")

    def liveApis(self):
        """Rows (id, path, name, option, result, success, from_js) of the APIs that answered."""
        return self.db().query("select * from api_tree where success = 1 or success = 2 order by id")

    def apiIdAndJs(self, path):
        row = self.db().one("select id,from_js from api_tree where path = ? order by id limit 1", (path,))
        return (int(row["id"]), int(row["from_js"])) if row and row["from_js"] is not None else None

    def setApiOption(self, api_id, option):
        self.db().execute("UPDATE api_tree set option = ? where id = ?", (option, api_id))

    def insertResultFrom(self, res):
        """res: {url: success code}"""
        db = self.db()
        with db.transaction():
            db.executemany("UPDATE api_tree SET success = ? WHERE path = ?",
                           [(int(suc), path) for path, suc in res.items()])

    # 更新请求类型 POST或GET
    def updatePathsMethod(self, code):
        if code == 1:
            sql = "UPDATE api_tree SET success = 1 WHERE success = 2"
        else:
            sql = "UPDATE api_tree SET success = 2 WHERE success = 1"
        self.db().execute(sql)

    # 将结果写入数据库
    def insertTextFromDB(self, res):
        """res: {url: response text}.  Pages that are not API answers get success=0."""
        black_ext = set(ReadConfig().getList("blacklist", "apiExts"))
        db = self.db()
        with db.transaction():
            for url, text in res.items():
                tail = url.split("?")[0].split("/")[-1]
                ext = "." + tail.split(".")[-1] if "." in tail else ""
                if looks_like_page(text) or tail == "favicon.ico" or ext in black_ext:
                    db.execute("UPDATE api_tree SET success=0 WHERE path = ?", (url,))
                else:
                    db.execute("UPDATE api_tree SET result = ? WHERE path = ?", (text, url))
        self.log.debug("数据库插入成功")

    # ------------------------------------------------------------------- vulns
    def addVuln(self, type, api_id, js_id, request_b=None, response_b=None, response_h=None, des=None, sure=1):
        lastrowid, _ = self.db().execute(
            "insert into vuln(api_id,js_id,type,sure,request_b,response_b,response_h,des) values (?,?,?,?,?,?,?,?)",
            (api_id, js_id, type, sure, request_b, response_b, response_h, des))
        return lastrowid

    def vulns(self):
        return self.db().query("select * from vuln order by id")

    def insertCorsInfoIntoDB(self, request_b, response_h):
        request_b = "Origin: " + request_b['Origin']
        response_h = ("Access-Control-Allow-Origin: " + response_h['Access-Control-Allow-Origin'] +
                      ", Access-Control-Allow-Credentials: " + response_h['Access-Control-Allow-Credentials'])
        self.addVuln('CORS', NO_API, NO_API, request_b=request_b, response_h=response_h)

    # 将弱口令成功的写入数据库
    def insertWeakPassInfoIntoDB(self, api_id, js_id, request_b, response_h):
        self.addVuln('passWord', api_id, js_id, request_b=request_b, response_b=response_h)

    def insertBacInfoIntoDB(self, api_id, js_id, request_b, response_h):
        self.addVuln('BAC', api_id, js_id, request_b=request_b, response_b=response_h)

    def insertUploadInfoIntoDB(self, api_id, js_id, request_b, response_h):
        self.addVuln('upLoad', api_id, js_id, request_b=request_b, response_b=response_h)

    def insertSQLInfoIntoDB(self, api_id, js_id, request_b, response_h):
        self.addVuln('SQL', api_id, js_id, request_b=request_b, response_b=response_h)


def looks_like_page(text):
    """Is this answer an HTML page / image / nothing at all rather than an API response?"""
    if not text:
        return True
    head = text[:512].lower()
    return "<!doctype html" in head or "<html" in head or "PNG" in text[:8]
