"""操作紀錄（只新增、不提供修改或刪除）：data/audit.sqlite。

記錄方式：
- 自動：store.save_school／save_users 每次寫入時，逐筆記錄「誰、何時、新增／修改／刪除了哪一筆、改了哪些欄位」。
  （不記錄密碼內容，只記「密碼變更」；已讀標記、通知送達等大量雜訊不記）
- 手動：登入成功／失敗、查看備課內容與講義頁面等「讀取」行為由各頁呼叫 log()。
所有人（含幹部、老闆）一視同仁記錄。
"""
from __future__ import annotations
import datetime, sqlite3
from pathlib import Path

import db

DB = Path(__file__).resolve().parent / "data" / "audit.sqlite"

LABEL = {  # 資料類別的中文名稱
    "users": "帳號", "users_meta": "系統設定", "school_meta": "學期／假日設定", "cram_schools": "補習班", "students": "學生",
    "classes": "班級", "scores": "成績", "changes": "調課代課", "videos": "備課影片", "handouts": "講義",
    "groups": "群組", "messages": "訊息", "reports": "講義回報", "notes": "教學筆記", "payroll": "薪資確認",
    "pw_requests": "忘記密碼申請", "lesson_logs": "教師日誌", "group_notes": "群組記事本",
}
SKIP = {"reads", "notifs", "handout_views"}  # 不記錄的雜訊
SENSITIVE = {"password_hash": "密碼變更", "salt": None, "failed": None, "locked_until": "登入鎖定狀態",
             "cal_token": "行事曆連結重設", "push_tokens": "推播裝置", "ui": None, "sessions": None}  # ui＝個人顯示設定，不記


def _conn() -> sqlite3.Connection:
    con = db.connect("audit", timeout=15, path=DB)
    con.execute("""create table if not exists audit (
        id integer primary key autoincrement, ts text not null, actor text, action text not null,
        target text, detail text)""")
    con.execute("create index if not exists ix_audit_ts on audit(ts)")
    con.execute("create index if not exists ix_audit_actor on audit(actor)")
    return con


def log(actor: str | None, action: str, target: str = "", detail: str = "") -> None:
    try:
        con = _conn()
        with con:
            con.execute("insert into audit (ts, actor, action, target, detail) values (?,?,?,?,?)",
                        (datetime.datetime.now().isoformat(timespec="seconds"), actor or "（系統）", action, target, detail[:500]))
        con.close()
    except db.Error:
        pass  # 紀錄失敗不影響主要操作


def changed_fields(old: dict, new: dict) -> str:
    keys = sorted(set(old) | set(new))
    out = []
    for k in keys:
        if old.get(k) == new.get(k):
            continue
        if k in SENSITIVE:
            if SENSITIVE[k]:
                out.append(SENSITIVE[k])
            continue
        out.append(k)
    return "、".join(dict.fromkeys(out))


def log_changes(actor: str | None, changes: list[tuple]) -> None:
    """changes: [(op, coll, id, old_dict_or_None, new_dict_or_None)]"""
    rows = []
    now = datetime.datetime.now().isoformat(timespec="seconds")
    for op, coll, rid, old, new in changes:
        if coll in SKIP:
            continue
        what = LABEL.get(coll, coll)
        if op == "insert":
            detail = (new or {}).get("text", "")[:80] if coll == "messages" else ""
            rows.append((now, actor or "（系統）", f"新增{what}", f"{coll}/{rid}", detail))
        elif op == "update":
            fields = changed_fields(old or {}, new or {})
            if not fields:
                continue
            rows.append((now, actor or "（系統）", f"修改{what}", f"{coll}/{rid}", f"變更欄位：{fields}"))
        else:
            rows.append((now, actor or "（系統）", f"刪除{what}", f"{coll}/{rid}", ""))
    if not rows:
        return
    try:
        con = _conn()
        with con:
            con.executemany("insert into audit (ts, actor, action, target, detail) values (?,?,?,?,?)", rows)
        con.close()
    except db.Error:
        pass


def query(actor: str | None = None, since: str = "", until: str = "", keyword: str = "", limit: int = 1000) -> list[dict]:
    sql, args = "select ts, actor, action, target, detail from audit where 1=1", []
    if actor:
        sql += " and actor=?"; args.append(actor)
    if since:
        sql += " and ts>=?"; args.append(since)
    if until:
        sql += " and ts<?"; args.append(until)
    if keyword:
        sql += " and (action like ? or target like ? or detail like ?)"; args += [f"%{keyword}%"] * 3
    sql += " order by id desc limit ?"; args.append(limit)
    con = _conn()
    try:
        return [dict(zip(["ts", "actor", "action", "target", "detail"], r)) for r in con.execute(sql, args)]
    finally:
        con.close()
