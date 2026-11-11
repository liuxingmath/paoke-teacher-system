"""資料存取：SQLite 資料庫（data/system.sqlite），逐筆存放、逐筆更新。

為什麼這樣做（取代原本整份 JSON 覆寫）：
- 每一筆資料（一個帳號、一間補習班、一位學生、一個班級、一位學生在一個班的成績、一筆調課代課、
  一部備課影片…）各自是資料庫裡的一列，並帶有版本號 ver。
- 讀取時記下每一列的內容與版本；存檔時只寫入「這次有變動」的列。
  → 兩個人同時改不同的東西（例如一個登成績、一個核准代課），互不影響。
- 寫入前檢查版本：如果那一列在你讀取之後已被別人改過，整次存檔取消並丟出 Conflict，
  不會默默蓋掉別人的資料；畫面會請使用者重新整理後再做一次。
- 寫入在同一個交易（transaction）內完成：要嘛全部成功，要嘛全部不生效。

對外介面與舊版相同：load_users / save_users / load_school / save_school / next_id，
各頁面程式不需改動。第一次執行時，若有舊的 data/*.json 會自動匯入，否則載入示範資料。
"""
from __future__ import annotations
import datetime, json, sqlite3
from pathlib import Path

import db

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
DB = DATA / "system.sqlite"
LEGACY_USERS = DATA / "users.json"
LEGACY_SCHOOL = DATA / "school.json"

SNAP = "_snap"  # 讀取時的快照（各列內容與版本），存檔時用來比對


class Conflict(Exception):
    """存檔時發現資料已被他人修改。"""


# ---------------- 連線與初始化 ----------------
def _conn() -> sqlite3.Connection:
    """本機：data/system.sqlite；雲端（DATABASE_URL）：PostgreSQL 的 records 表（seq 欄位保留寫入順序，等同 rowid）。"""
    con = db.connect("system", timeout=15, autocommit=True, path=DB)  # 自行控制交易
    con.execute("pragma busy_timeout=15000")
    key = ("pg" if db.is_pg() else str(DB))
    if key not in _READY:  # 建表只在程式啟動後第一次做，省下每次的往返
        con.execute("pragma journal_mode=wal")
        seq = "seq bigserial, " if db.is_pg() else ""
        con.execute(f"""create table if not exists records ({seq}
            coll text not null, id text not null, data text not null, ver integer not null default 1,
            updated_at text, primary key (coll, id))""")
        _READY.add(key)
    return con


_READY: set = set()


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _dump(v) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def _ensure(con: sqlite3.Connection) -> None:
    if con.execute("select 1 from records limit 1").fetchone():
        return
    if LEGACY_USERS.exists() and LEGACY_SCHOOL.exists():
        users = json.loads(LEGACY_USERS.read_text(encoding="utf-8"))
        school = json.loads(LEGACY_SCHOOL.read_text(encoding="utf-8"))
    else:
        import seed
        users, school = seed.USERS, seed.school()
    _import(con, users, school)


def _import(con: sqlite3.Connection, users: dict, school: dict) -> None:
    rows = _flat_users(users) | _flat_school(school)
    con.execute("begin immediate")
    try:
        con.execute("delete from records")
        con.executemany("insert into records (coll, id, data, ver, updated_at) values (?,?,?,1,?)",
                        [(c, i, d, _now()) for (c, i), d in rows.items()])
        con.execute("commit")
    except Exception:
        con.execute("rollback")
        raise


def reset_from_seed() -> None:
    """清空資料庫並載入示範資料（seed.py --reset 用）。"""
    import seed
    con = _conn()
    try:
        _import(con, seed.USERS, seed.school())
    finally:
        con.close()


# ---------------- 結構 ↔ 逐筆資料 ----------------
SCHOOL_LISTS = ("changes", "videos", "handouts",  # 直接一項一列的清單
                "groups", "messages", "reads", "reports", "notifs", "notes",
                "payroll", "handout_views", "pw_requests", "lesson_logs", "group_notes")


def set_actor(doc: dict, uid: str | None) -> dict:
    """標記這份資料是誰在操作，存檔時寫進操作紀錄（不會存進資料本身）。"""
    doc["_actor"] = uid
    return doc


def _flat_users(doc: dict) -> dict:
    out = {("users", u["user_id"]): _dump(u) for u in doc.get("users", [])}
    meta = {k: v for k, v in doc.items() if k != "users" and not k.startswith("_")}
    if meta:
        out[("users_meta", "meta")] = _dump(meta)
    return out


def _flat_school(s: dict) -> dict:
    out = {}
    for k, v in s.items():
        if k.startswith("_"):  # _snap、_actor 等內部欄位
            continue
        if k == "cram_schools":
            for school in v:
                out[("cram_schools", school["id"])] = _dump({kk: vv for kk, vv in school.items() if kk != "students"})
                for st in school.get("students", []):
                    out[("students", st["id"])] = _dump({**st, "school_id": school["id"]})
        elif k == "classes":
            for c in v:
                out[("classes", c["id"])] = _dump({kk: vv for kk, vv in c.items() if kk != "scores"})
                for sid, sc in (c.get("scores") or {}).items():
                    out[("scores", f"{c['id']}|{sid}")] = _dump({"class_id": c["id"], "student_id": sid, "v": sc})
        elif k in SCHOOL_LISTS:
            for item in v:
                out[(k, item["id"])] = _dump(item)
        else:  # semester、holidays、subjects 等整體設定
            out[("school_meta", k)] = _dump(v)
    return out


def _rows(con: sqlite3.Connection, colls: tuple) -> dict:
    """{(coll, id): (data, ver)}，依寫入先後（rowid）排序，保留原本的排列順序。"""
    marks = ",".join("?" * len(colls))
    return {(c, i): (d, v) for c, i, d, v in
            con.execute(f"select coll, id, data, ver from records where coll in ({marks}) order by rowid", colls)}


def _build_users(rows: dict) -> dict:
    users = [json.loads(d) for (c, _), (d, _) in rows.items() if c == "users"]
    doc = json.loads(rows[("users_meta", "meta")][0]) if ("users_meta", "meta") in rows else {}
    doc["users"] = users
    return doc


def _build_school(rows: dict) -> dict:
    s: dict = {}
    by = {}
    for (c, i), (d, _) in rows.items():
        by.setdefault(c, []).append(json.loads(d))
        if c == "school_meta":
            s[i] = json.loads(d)
    students: dict = {}
    for st in by.get("students", []):
        students.setdefault(st.pop("school_id"), []).append(st)
    s["cram_schools"] = [{**k, "students": students.get(k["id"], [])} for k in by.get("cram_schools", [])]
    scores: dict = {}
    for r in by.get("scores", []):
        scores.setdefault(r["class_id"], {})[r["student_id"]] = r["v"]
    s["classes"] = [{**c, "scores": scores.get(c["id"], {})} for c in by.get("classes", [])]
    for k in SCHOOL_LISTS:
        s[k] = by.get(k, [])
    return s


USER_COLLS = ("users", "users_meta")
SCHOOL_COLLS = ("school_meta", "cram_schools", "students", "classes", "scores") + SCHOOL_LISTS


# ---------------- 讀取 ----------------
_ROW_CACHE: dict = {}  # colls → (指紋, rows)：資料沒變就不重新從資料庫整批下載


CHANGE_KEY = ("_meta", "change_counter")  # 每次存檔 +1；讀取時比對它，就知道資料有沒有被任何人改過


def _fingerprint(con, colls: tuple) -> tuple:
    marks = ",".join("?" * len(colls))
    row = con.execute("select ver from records where coll=? and id=?", CHANGE_KEY).fetchone()
    cnt = con.execute(f"select count(*) from records where coll in ({marks})", colls).fetchone()[0]
    return (row[0] if row else -1, cnt)


def _bump(con) -> None:
    """在存檔的同一個交易裡把變更計數器 +1（沒有就建立）。"""
    if con.execute("update records set ver=ver+1, updated_at=? where coll=? and id=?", (_now(), *CHANGE_KEY)).rowcount != 1:
        con.execute("insert into records (coll, id, data, ver, updated_at) values (?,?,?,1,?)", (*CHANGE_KEY, "{}", _now()))


FRESH_SECONDS = 30  # 30 秒內重複讀取直接用快取，少跑資料庫（自己存檔會立刻清快取；寫入仍有版本檢查，不會互蓋）


def _load(colls: tuple, build, max_age: float | None = None) -> dict:
    import time
    hit = _ROW_CACHE.get(colls)
    if hit and time.monotonic() - hit[2] < (FRESH_SECONDS if max_age is None else max_age):
        rows = dict(hit[1])
    else:
        con = _conn()
        try:
            if (str(DB) if not db.is_pg() else "pg") + "#seeded" not in _READY:
                _ensure(con); _READY.add((str(DB) if not db.is_pg() else "pg") + "#seeded")
            fp = _fingerprint(con, colls)  # 只查兩個數字；有人新增／修改／刪除時才會變
            if hit and hit[0] == fp:
                rows = dict(hit[1])
            else:
                rows = _rows(con, colls)
            _ROW_CACHE[colls] = (fp, dict(rows), time.monotonic())
        finally:
            con.close()
    doc = build(rows)
    doc[SNAP] = {k: v for k, v in rows.items()}
    doc["_actor"] = None
    return doc


def load_users() -> dict:
    return _load(USER_COLLS, _build_users)


def load_school(max_age: float | None = None) -> dict:
    """max_age=0：一定先跟資料庫確認有沒有變（聊天室抓新訊息用；沒變時只多一個很小的查詢）。"""
    return _load(SCHOOL_COLLS, _build_school, max_age)


# ---------------- 存檔（只寫變動的列，含版本檢查） ----------------
def _save(doc: dict, flat, colls: tuple) -> int:
    snap = doc.get(SNAP, {})
    new = flat(doc)
    con = _conn()
    n = 0
    log: list[tuple] = []  # 給操作紀錄：(動作, 類別, id, 舊內容, 新內容)
    try:
        con.execute("begin immediate")  # 取得寫入鎖，其他寫入者排隊
        try:
            for key, data in new.items():
                old = snap.get(key)
                if old is None:
                    if con.execute("select 1 from records where coll=? and id=?", key).fetchone():
                        raise Conflict(f"{key[0]}/{key[1]} 已被他人新增")
                    con.execute("insert into records (coll, id, data, ver, updated_at) values (?,?,?,1,?)",
                                (*key, data, _now()))
                    n += 1
                    log.append(("insert", *key, None, json.loads(data)))
                elif old[0] != data:
                    cur = con.execute("update records set data=?, ver=ver+1, updated_at=? where coll=? and id=? and ver=?",
                                      (data, _now(), *key, old[1]))
                    if cur.rowcount != 1:
                        raise Conflict(f"{key[0]}/{key[1]} 已被他人修改")
                    n += 1
                    log.append(("update", *key, json.loads(old[0]), json.loads(data)))
            for key, (old_data, ver) in snap.items():
                if key not in new:
                    cur = con.execute("delete from records where coll=? and id=? and ver=?", (*key, ver))
                    if cur.rowcount != 1 and con.execute("select 1 from records where coll=? and id=?", key).fetchone():
                        raise Conflict(f"{key[0]}/{key[1]} 已被他人修改，無法刪除")
                    n += 1
                    log.append(("delete", *key, json.loads(old_data), None))
            if n:
                _bump(con)
            con.execute("commit")
        except Exception:
            con.execute("rollback")
            raise
        if log:
            import audit
            audit.log_changes(doc.get("_actor"), log)
        # 更新快照，讓同一次操作中連續存檔也正確
        doc[SNAP] = _rows(con, colls)
        _ROW_CACHE.pop(colls, None)
    finally:
        con.close()
    return n


def save_users(doc: dict) -> int:
    return _save(doc, _flat_users, USER_COLLS)


def save_school(doc: dict) -> int:
    return _save(doc, _flat_school, SCHOOL_COLLS)


def uid(prefix: str) -> str:
    """多人同時新增也不會撞號的編號（時間＋亂數），給訊息、通知、回報等用。"""
    import secrets
    return f"{prefix}{datetime.datetime.now():%Y%m%d%H%M%S%f}{secrets.token_hex(2)}"


def next_id(items: list[dict], prefix: str) -> str:
    n = max((int(i["id"][len(prefix):]) for i in items if i["id"].startswith(prefix) and i["id"][len(prefix):].isdigit()), default=0)
    return f"{prefix}{n + 1:03d}"
