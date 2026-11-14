"""把轉換好的題目（JSONL）檢查後寫入題庫（雲端資料庫或本機 data/qbank.sqlite，跟系統同一套設定；可重複執行）。

用法：python -X utf8 qbank/tools/ingest.py qbank/inbox/<批次>.jsonl [--force]
- 每行先經 validate.check；不合格的不寫入，列出原因。
- 同 id 已存在 → 覆蓋；但已是「正式」的題目不覆蓋（人工核對過），除非加 --force。
- 處理完的檔案搬到 qbank/inbox/done/，並寫一份 <檔名>.report.txt。
"""
from __future__ import annotations
import datetime, json, shutil, sqlite3, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import check, load_chapters  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "qbank.sqlite"

SCHEMA = """create table if not exists questions (
  id text primary key, grade_key text, chapter_code text, section_code text, qtype text, difficulty text,
  literacy integer, source text, source_detail text, status text, search_text text, json text, updated_at text)"""


def connect():
    """跟系統用同一套連線：有雲端設定（DATABASE_URL）就寫雲端資料庫，否則寫本機 data/qbank.sqlite。"""
    sys.path.insert(0, str(ROOT))
    import db
    DB.parent.mkdir(exist_ok=True)
    con = db.connect("qbank", path=DB)
    con.execute(SCHEMA)
    con.execute("create index if not exists ix_ch on questions(chapter_code)")
    if db.is_pg():
        print("寫入：雲端資料庫")
    return con


def search_text(item: dict) -> str:
    parts = [item.get("preamble", "")]
    for q in item["questions"]:
        parts += [q["stem"], *q["options"], *[str(a) for a in q["answer"]], q["solution"]]
    return " ".join(str(p) for p in parts if p)  # 空欄位（None）略過


def upsert(con, item: dict) -> None:
    con.execute("insert or replace into questions values (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        item["id"], item["grade_key"], item["chapter_code"], item.get("section_code", ""), item["qtype"],
        item["difficulty"], int(item["literacy"]), item["source"], item.get("source_detail", ""), item["status"],
        search_text(item), json.dumps(item, ensure_ascii=False), datetime.datetime.now().isoformat(timespec="seconds")))


def ingest(path: Path, force: bool = False) -> dict:
    chapters = load_chapters()
    con = connect()
    stat = {"ok": 0, "fail": 0, "skip_official": 0}
    lines = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as e:
            stat["fail"] += 1; lines.append(f"FAIL 第{n}行 JSON 錯誤 {e}"); continue
        err, warn = check(item, chapters)
        if err:
            stat["fail"] += 1; lines.append(f"FAIL {item.get('id')}：" + "；".join(err)); continue
        old = con.execute("select status from questions where id=?", (item["id"],)).fetchone()
        if old and old[0] == "正式" and not force:
            stat["skip_official"] += 1; lines.append(f"SKIP {item['id']}：已是正式題目"); continue
        upsert(con, item)
        stat["ok"] += 1
        lines.append(f"OK   {item['id']}" + (f"（警告 {len(warn)}）" if warn else ""))
    con.commit(); con.close()
    done = path.parent / "done"
    done.mkdir(exist_ok=True)
    (done / (path.name + ".report.txt")).write_text("\n".join(lines) + f"\n\n{stat}\n", encoding="utf-8")
    shutil.move(str(path), done / path.name)
    return stat


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for p in args:
        print(p, ingest(Path(p), force="--force" in sys.argv))
