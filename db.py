"""資料庫連線：本機 SQLite 或雲端 PostgreSQL，各模組用同一套寫法。

    con = db.connect("system")   # system / qbank / audit
    con.execute("select ... where id=?", (x,))

- 本機：data/<name>.sqlite（與之前完全相同）。
- 雲端（設定了 DATABASE_URL）：所有表放在同一個 PostgreSQL 資料庫；這裡負責把 SQLite 寫法轉成 PostgreSQL：
  ? → %s、insert or replace → on conflict、autoincrement → bigserial、pragma 略過、
  like → ilike（與 SQLite 一樣不分大小寫）、order by rowid → order by seq、begin immediate → begin＋鎖表。
"""
from __future__ import annotations
import re, sqlite3
from pathlib import Path

import cloud

DATA = Path(__file__).resolve().parent / "data"

# insert or replace 需要知道主鍵與欄位
UPSERT = {
    "settings": ("key", ["key", "value"]),
    "questions": ("id", ["id", "grade_key", "chapter_code", "section_code", "qtype", "difficulty", "literacy",
                         "source", "source_detail", "status", "search_text", "json", "updated_at"]),
}


QUESTIONS_SCHEMA = """create table if not exists questions (
  id text primary key, grade_key text, chapter_code text, section_code text, qtype text, difficulty text,
  literacy integer, source text, source_detail text, status text, search_text text, json text, updated_at text)"""


def is_pg() -> bool:
    return bool(cloud.db_url())


def connect(name: str, timeout: float = 15, autocommit: bool = False, path: Path | None = None):
    """path：本機模式的 SQLite 檔（各模組的 DB 常數，測試會改它）；預設 data/<name>.sqlite。雲端模式忽略。"""
    if is_pg():
        return PgConn()
    p = Path(path) if path else DATA / f"{name}.sqlite"
    p.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(p, timeout=timeout, **({"isolation_level": None} if autocommit else {}))


def exists(name: str, path: Path | None = None) -> bool:
    return is_pg() or (Path(path) if path else DATA / f"{name}.sqlite").exists()


Error = (sqlite3.Error, Exception)  # 給「紀錄失敗不影響主要操作」之類的寬鬆捕捉用


# ---------------- PostgreSQL ----------------
def translate(sql: str) -> str | None:
    """SQLite 寫法 → PostgreSQL；回傳 None 表示略過（pragma）。"""
    s = sql.strip()
    low = s.lower()
    if low.startswith("pragma"):
        return None
    if low == "begin immediate":
        return "begin; lock table records in share row exclusive mode"
    m = re.match(r"insert or replace into (\w+)\s*(?:\(([^)]*)\))?\s*values", s, re.I)
    if m:
        table = m.group(1)
        pk, cols = UPSERT[table]
        if m.group(2):
            cols = [c.strip() for c in m.group(2).split(",")]
        rest = s[m.end():]
        sets = ", ".join(f"{c}=excluded.{c}" for c in cols if c != pk)
        s = f"insert into {table} ({', '.join(cols)}) values{rest} on conflict ({pk}) do update set {sets}"
    s = re.sub(r"integer primary key autoincrement", "bigserial primary key", s, flags=re.I)
    s = re.sub(r"\border by rowid\b", "order by seq", s, flags=re.I)
    s = re.sub(r"\blike\b", "ilike", s, flags=re.I)
    return s


def _params(s: str) -> str:
    return s.replace("%", "%%").replace("?", "%s")


class _Empty:
    rowcount = 0

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def __iter__(self):
        return iter(())


_POOL = None


def _pool():
    global _POOL
    if _POOL is None:
        from psycopg_pool import ConnectionPool
        # Neon 閒置會睡著並關掉連線：借出前先檢查（check），閒置超過 4 分鐘的連線直接汰換（max_idle），
        # 並開 TCP keepalive，避免拿到已斷線的連線
        _POOL = ConnectionPool(cloud.db_url(), min_size=1, max_size=8, open=True, max_idle=240,
                               check=ConnectionPool.check_connection,
                               kwargs={"autocommit": True, "keepalives": 1, "keepalives_idle": 30,
                                       "keepalives_interval": 10, "keepalives_count": 3})
    return _POOL


class PgConn:
    """模仿 sqlite3.Connection 的常用介面。一律 autocommit；需要交易時用 execute('begin immediate') ... 'commit'，
    或 with con: 區塊。commit() 在沒有進行中的交易時不做事。"""

    def __init__(self):
        self._ctx = _pool().connection()
        self._con = self._ctx.__enter__()
        self._in_tx = False

    def execute(self, sql: str, args=()):
        t = translate(sql)
        if t is None:
            return _Empty()
        low = t.lower()
        if low.startswith("begin"):
            self._in_tx = True
        elif low in ("commit", "rollback"):
            self._in_tx = False
        import psycopg
        for attempt in (1, 2):
            try:
                cur = self._con.cursor()
                for part in (t.split("; ") if low.startswith("begin;") else [t]):
                    if args:
                        cur.execute(_params(part), tuple(args))
                    else:
                        cur.execute(part)
                return cur
            except psycopg.OperationalError:
                # 連線被資料庫關掉（例如 Neon 睡醒）：不在交易中才可安全重試一次，換一條新連線
                if attempt == 2 or self._in_tx or low.startswith("begin"):
                    raise
                try:
                    self._ctx.__exit__(None, None, None)
                except Exception:
                    pass
                _pool().check()
                self._ctx = _pool().connection()
                self._con = self._ctx.__enter__()

    def executemany(self, sql: str, seq):
        cur = self._con.cursor()
        cur.executemany(_params(translate(sql)), [tuple(a) for a in seq])
        return cur

    def commit(self):
        if self._in_tx:
            self.execute("commit")

    def rollback(self):
        if self._in_tx:
            self.execute("rollback")

    def close(self):
        if self._in_tx:
            self.rollback()
        self._ctx.__exit__(None, None, None)

    def __enter__(self):
        self.execute("begin")
        return self

    def __exit__(self, et, ev, tb):
        self.execute("rollback" if et else "commit")
        return False
