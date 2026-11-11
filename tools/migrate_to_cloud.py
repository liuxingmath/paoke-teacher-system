"""把本機資料搬上雲端：data/*.sqlite → PostgreSQL（DATABASE_URL），data/uploads、data/handouts → Cloudflare R2。

用法（先在同一個視窗設好環境變數，見 cloud.py）：
  python -X utf8 tools/migrate_to_cloud.py            # 只檢查：列出要搬多少筆、雲端目前有多少筆
  python -X utf8 tools/migrate_to_cloud.py --apply    # 實際搬
  python -X utf8 tools/migrate_to_cloud.py --apply --replace   # 雲端已有資料時先清空再搬（會覆蓋雲端！）

- 本機資料不會被改動。
- 雲端已有資料、又沒加 --replace 時會停下來，避免蓋掉老師們在雲端輸入的資料。
"""
from __future__ import annotations
import argparse, sqlite3, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import cloud, db, filestore  # noqa: E402

DATA = HERE / "data"
# (本機檔, 表, 建表語法, 欄位)
TABLES = [
    ("system.sqlite", "records",
     """create table if not exists records (seq bigserial, coll text not null, id text not null, data text not null,
        ver integer not null default 1, updated_at text, primary key (coll, id))""",
     ["coll", "id", "data", "ver", "updated_at"], "rowid"),
    ("qbank.sqlite", "questions", db.QUESTIONS_SCHEMA,
     ["id", "grade_key", "chapter_code", "section_code", "qtype", "difficulty", "literacy", "source",
      "source_detail", "status", "search_text", "json", "updated_at"], "rowid"),
    ("qbank.sqlite", "qr_links",
     """create table if not exists qr_links (code text primary key, question_id text unique, video_url text,
        enabled integer default 1, scans integer default 0, last_scan text, updated_at text, note text)""",
     ["code", "question_id", "video_url", "enabled", "scans", "last_scan", "updated_at", "note"], "rowid"),
    ("qbank.sqlite", "qr_scans",
     """create table if not exists qr_scans (id bigserial primary key, ts text not null, code text, question_id text,
        class_tag text)""",
     ["ts", "code", "question_id", "class_tag"], "id"),
    ("qbank.sqlite", "settings", "create table if not exists settings (key text primary key, value text)",
     ["key", "value"], "rowid"),
    ("audit.sqlite", "audit",
     """create table if not exists audit (id bigserial primary key, ts text not null, actor text, action text not null,
        target text, detail text)""",
     ["ts", "actor", "action", "target", "detail"], "id"),
]
FOLDERS = ["uploads", "handouts"]


def local_rows(fname, table, cols, order):
    p = DATA / fname
    if not p.exists():
        return []
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        if not con.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone():
            return []
        return con.execute(f"select {', '.join(cols)} from {table} order by {order}").fetchall()
    finally:
        con.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args()
    if not db.is_pg():
        print("沒有設定 DATABASE_URL，無法搬資料庫。"); return 1
    print(cloud.mode())
    con = db.connect("system")
    plan, busy = [], False
    for fname, table, schema, cols, order in TABLES:
        con.execute(schema)
        rows = local_rows(fname, table, cols, order)
        n_cloud = con.execute(f"select count(*) from {table}").fetchone()[0]
        busy |= n_cloud > 0
        plan.append((table, cols, rows))
        print(f"  {table:10s} 本機 {len(rows):6d} 筆　雲端目前 {n_cloud:6d} 筆")
    files = [rel for f in FOLDERS for rel in filestore.list_local(f)]
    print(f"  檔案　　　 本機 {len(files):6d} 個　→ {'R2' if cloud.r2_on() else '（未設定 R2，略過）'}")
    if not a.apply:
        print("只檢查，未搬移。確認無誤後加 --apply。"); return 0
    if busy and not a.replace:
        print("雲端已有資料，停止（避免覆蓋）。確定要以本機為準請加 --replace。"); return 2
    with con:
        for table, cols, rows in plan:
            con.execute(f"delete from {table}")
            if rows:
                marks = ",".join("?" * len(cols))
                con.executemany(f"insert into {table} ({', '.join(cols)}) values ({marks})", rows)
    print("資料庫搬移完成。")
    if cloud.r2_on():
        for i, rel in enumerate(files, 1):
            filestore.put(rel, (DATA / rel).read_bytes())
            if i % 50 == 0:
                print(f"  已上傳 {i}/{len(files)}")
        print(f"檔案上傳完成：{len(files)} 個。")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
