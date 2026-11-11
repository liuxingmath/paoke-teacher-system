"""單題講解影片短網址（DEC-005）：QR code → 系統短網址（不需登入）→ 播放 YouTube 講解。

- 每題一個短代碼 code（6 碼，不含易混淆字元），QR 內容為 <公開網址>/?q=<code>
- 可隨時換影片（講義不用重印）、停用單題、統計掃描次數
- 分班印製：QR 加上 &c=<班級代號>，掃描明細記在 qr_scans，可統計到補習班／老師／班級（學生免登入，所以不到個人）
- 存在 data/qbank.sqlite 的 qr_links 表
"""
from __future__ import annotations
import datetime, io, re, secrets, sqlite3, zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DB = Path(__file__).resolve().parent / "data" / "qbank.sqlite"
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # 去掉 0/O、1/I

SCHEMA = """create table if not exists qr_links (
  code text primary key, question_id text unique, video_url text, enabled integer default 1,
  scans integer default 0, last_scan text, updated_at text, note text)"""


SCANS_SCHEMA = """create table if not exists qr_scans (
  id integer primary key autoincrement, ts text not null, code text, question_id text, class_tag text)"""


def connect() -> sqlite3.Connection:
    import db
    con = db.connect("qbank", path=DB)
    con.execute(SCHEMA)
    con.execute(SCANS_SCHEMA)
    con.execute("create table if not exists settings (key text primary key, value text)")
    return con


def get_setting(key: str, default: str = "") -> str:
    con = connect()
    try:
        r = con.execute("select value from settings where key=?", (key,)).fetchone()
        return r[0] if r else default
    finally:
        con.close()


def set_setting(key: str, value: str) -> None:
    con = connect()
    con.execute("insert or replace into settings values (?,?)", (key, value))
    con.commit(); con.close()


def youtube_id(url: str) -> str | None:
    """接受 youtube.com/watch?v=、youtu.be/、youtube.com/shorts/、/embed/；回傳影片 ID，格式不符回傳 None。"""
    u = urlparse(url.strip())
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if u.path == "/watch":
            vid = (parse_qs(u.query).get("v") or [None])[0]
        else:
            m = re.match(r"^/(shorts|embed|live)/([^/?]+)", u.path)
            vid = m.group(2) if m else None
    return vid if vid and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None


def get(question_id: str) -> dict | None:
    con = connect()
    try:
        r = con.execute("select code, question_id, video_url, enabled, scans, last_scan, note from qr_links where question_id=?",
                        (question_id,)).fetchone()
        return dict(zip(["code", "question_id", "video_url", "enabled", "scans", "last_scan", "note"], r)) if r else None
    finally:
        con.close()


def by_code(code: str) -> dict | None:
    con = connect()
    try:
        r = con.execute("select code, question_id, video_url, enabled from qr_links where code=?", (code.strip().upper(),)).fetchone()
        return dict(zip(["code", "question_id", "video_url", "enabled"], r)) if r else None
    finally:
        con.close()


def all_for(question_ids: list[str]) -> dict:
    if not question_ids:
        return {}
    con = connect()
    try:
        rows = con.execute(f"select question_id, code, video_url, enabled, scans from qr_links where question_id in "
                           f"({','.join('?' * len(question_ids))})", question_ids).fetchall()
        return {r[0]: {"code": r[1], "video_url": r[2], "enabled": r[3], "scans": r[4]} for r in rows}
    finally:
        con.close()


def ensure(question_id: str) -> str:
    """取得（沒有就建立）此題的短代碼。代碼一經建立就不變，印出去的 QR 永遠有效。"""
    con = connect()
    try:
        r = con.execute("select code from qr_links where question_id=?", (question_id,)).fetchone()
        if r:
            return r[0]
        while True:
            code = "".join(secrets.choice(ALPHABET) for _ in range(6))
            if not con.execute("select 1 from qr_links where code=?", (code,)).fetchone():
                break
        con.execute("insert into qr_links (code, question_id, video_url, enabled, scans, updated_at) values (?,?,?,?,0,?)",
                    (code, question_id, "", 1, now()))
        con.commit()
        return code
    finally:
        con.close()


def set_video(question_id: str, url: str, enabled: bool = True) -> str:
    if url and not youtube_id(url):
        raise ValueError("不是可辨識的 YouTube 影片網址")
    code = ensure(question_id)
    con = connect()
    con.execute("update qr_links set video_url=?, enabled=?, updated_at=? where code=?", (url.strip(), int(enabled), now(), code))
    con.commit(); con.close()
    return code


def class_tag(class_id: str) -> str:
    """班級的 4 碼代號（由班級編號算出、固定不變），印在分班 QR 的 &c= 後面。"""
    import hashlib
    h = int(hashlib.sha1(class_id.encode()).hexdigest(), 16)
    return "".join(ALPHABET[(h >> (5 * i)) % len(ALPHABET)] for i in range(4))


def record_scan(code: str, tag: str = "") -> None:
    """記一次掃描：總次數＋一筆明細（哪一題、哪一班的講義、何時）。"""
    tag = re.sub(r"[^0-9A-Z]", "", (tag or "").upper())[:8]
    con = connect()
    rec = con.execute("select question_id from qr_links where code=?", (code,)).fetchone()
    con.execute("update qr_links set scans=scans+1, last_scan=? where code=?", (now(), code))
    con.execute("insert into qr_scans (ts, code, question_id, class_tag) values (?,?,?,?)",
                (now(), code, rec[0] if rec else "", tag))
    con.commit(); con.close()


def scans(since: str = "", until: str = "") -> list[dict]:
    con = connect()
    try:
        sql, args = "select ts, code, question_id, class_tag from qr_scans where 1=1", []
        if since:
            sql += " and ts>=?"; args.append(since)
        if until:
            sql += " and ts<?"; args.append(until)
        return [dict(zip(["ts", "code", "question_id", "class_tag"], r)) for r in con.execute(sql, args)]
    finally:
        con.close()


def now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def link(base_url: str, code: str, tag: str = "") -> str:
    return f"{base_url.rstrip('/')}/?q={code}" + (f"&c={tag}" if tag else "")


def qr_png(text: str) -> bytes:
    import qrcode
    img = qrcode.make(text, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def mode() -> str:
    """basic＝QR 直接連 YouTube（不需網域）；addon＝加值：自有網域短網址＋掃描統計。"""
    return get_setting("qr_mode", "basic")


def target(question_id: str, base_url: str, tag: str = "") -> str | None:
    """依目前模式回傳這題 QR 要放的網址；基本模式沒有影片時回傳 None。tag＝班級代號（分班印製，用於分班統計）。"""
    rec = get(question_id)
    if mode() == "addon":
        return link(base_url, rec["code"] if rec else ensure(question_id), tag)
    vid = youtube_id((rec or {}).get("video_url") or "")
    return f"https://youtu.be/{vid}" if vid and (rec or {}).get("enabled", 1) else None


def qr_zip(items: list[tuple[str, str]]) -> bytes:
    """items: [(題號, QR 網址)] → ZIP（每題一張 PNG＋對照表 CSV）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        rows = ["檔名,題號,網址"]
        for name, url in items:
            fn = f"{name}.png"
            z.writestr(fn, qr_png(url))
            rows.append(f"{fn},{name},{url}")
        z.writestr("對照表.csv", ("\n".join(rows)).encode("utf-8-sig"))
    return buf.getvalue()
