"""網頁版與 App API 共用、與畫面無關的功能：行事曆訂閱、薪資確認、講義版本與浮水印頁面。"""
from __future__ import annotations
import datetime, io, secrets
from pathlib import Path

import calc
import store

HERE = Path(__file__).resolve().parent
HANDOUT_DIR = HERE / "data" / "handouts"  # 講義原始 PDF（不對外提供下載）
PAGE_CACHE = HERE / "data" / "handout_pages"  # 轉好的頁面圖（無浮水印）


def school_of(sch: dict, c: dict) -> dict:
    return next((k for k in sch["cram_schools"] if k["id"] == c["school_id"]), {})


def students_of(sch: dict, c: dict) -> list:
    return [s for s in school_of(sch, c).get("students", []) if s["grade"] == c["grade"]]


def all_events(sch: dict) -> list[dict]:
    return calc.events(sch["classes"], sch["semester"], sch["holidays"], sch.get("changes", []), sch.get("cram_schools", []))


# ---------------- 行事曆訂閱 ----------------
def cal_token(users_doc: dict, uid: str, renew: bool = False) -> str:
    """取得（或重新產生）個人行事曆連結的密鑰；重新產生後舊連結失效。"""
    u = next(x for x in users_doc["users"] if x["user_id"] == uid)
    p = u.setdefault("profile", {})
    if renew or not p.get("cal_token"):
        p["cal_token"] = secrets.token_urlsafe(24)
        store.save_users(users_doc)
    return p["cal_token"]


def user_by_cal_token(token: str) -> dict | None:
    if not token or len(token) < 20:
        return None
    return next((u for u in store.load_users()["users"] if u.get("active", True)
                 and (u.get("profile") or {}).get("cal_token") == token), None)


def calendar_ics(uid: str) -> str:
    sch, users = store.load_school(), {u["user_id"]: u for u in store.load_users()["users"]}
    cls_by = {c["id"]: c for c in sch["classes"]}

    def describe(e):
        c = cls_by[e["class_id"]]
        k = school_of(sch, c)
        title = f"{k.get('name', '')} {c['grade']}{c['subject']}"
        if e["kind"] == "代課":
            title = f"【代課】{title}（原 {users.get(e['orig_teacher'], {'name': ''})['name']}）"
        elif e["kind"] == "調課":
            title = f"【調課】{title}"
        desc = "\n".join(x for x in [
            f"學生 {calc.class_size(c, len(students_of(sch, c)))} 人",
            f"窗口：{k.get('contact', '')} {k.get('contact_phone', '')}".strip() if k.get("contact") else "",
            f"注意：{k['site_notes']}" if k.get("site_notes") else "",
            e["note"] if e["kind"] == "調課" else ""] if x)
        return title, k.get("address", ""), desc

    return calc.ics_for(uid, all_events(sch), describe)


# ---------------- 薪資（堂數）確認 ----------------
def month_closed(month: str, today: datetime.date | None = None) -> bool:
    """該月份的課是否已全部上完（今天已是下個月或之後）。"""
    y, m = map(int, month.split("-"))
    first_next = datetime.date(y + (m == 12), m % 12 + 1, 1)
    return (today or datetime.date.today()) >= first_next


def month_summary(sch: dict, uid: str, month: str) -> dict:
    rows = [r for r in calc.teacher_month_rows(uid, all_events(sch)) if r["month"] == month]
    cls_by = {c["id"]: c for c in sch["classes"]}
    return {"month": month, "paid": sum(r["paid"] for r in rows), "off": sum(r["off"] for r in rows),
            "sub_in": sum(r["sub_in"] for r in rows), "sub_out": sum(r["sub_out"] for r in rows),
            "amount": sum(r["amount"] for r in rows),
            "lines": [{"class": f"{school_of(sch, cls_by[r['class_id']]).get('name', '')} {cls_by[r['class_id']]['grade']}"
                                f"{cls_by[r['class_id']]['subject']}", "paid": r["paid"], "off": r["off"],
                       "sub_in": r["sub_in"], "sub_out": r["sub_out"], "amount": r["amount"], "notes": r["notes"]}
                      for r in rows]}


PAY_STATUS = ["未確認", "老師已確認", "有問題", "審核通過"]


def payroll_record(sch: dict, uid: str, month: str) -> dict:
    rid = f"{uid}|{month}"
    return next((p for p in sch.get("payroll", []) if p["id"] == rid),
                {"id": rid, "user_id": uid, "month": month, "status": "未確認"})


def upsert_payroll(sch: dict, rec: dict) -> None:
    lst = sch.setdefault("payroll", [])
    for i, p in enumerate(lst):
        if p["id"] == rec["id"]:
            lst[i] = rec
            return
    lst.append(rec)


# ---------------- 講義 PDF：頁面圖＋浮水印 ----------------
def handout_pdf(h: dict) -> Path | None:
    import filestore
    f = h.get("file")
    return filestore.local_path(f"handouts/{f}") if f else None


def page_count(h: dict) -> int:
    pdf = handout_pdf(h)
    if not pdf:
        return 0
    import pymupdf
    with pymupdf.open(pdf) as doc:
        return doc.page_count


WATERMARK = "劉星數學"  # 使用者指定：左上、右下各一個大浮水印，不影響閱讀


def page_png(h: dict, page: int, viewer: str = "", zoom: float = 1.6) -> bytes:
    """回傳加上品牌浮水印（左上、右下）的頁面 PNG。原始 PDF 不對外提供。
    誰看了哪一頁由操作紀錄追查（viewer 參數保留給之後若要加回個人浮水印）。"""
    import pymupdf
    from PIL import Image, ImageDraw, ImageFont
    pdf = handout_pdf(h)
    if not pdf:
        raise FileNotFoundError
    PAGE_CACHE.mkdir(parents=True, exist_ok=True)
    cache = PAGE_CACHE / f"{pdf.stem}_p{page}.png"
    if not cache.exists():
        with pymupdf.open(pdf) as doc:
            doc[page].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(cache)
    img = Image.open(cache).convert("RGBA")
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    size = max(28, img.width // 9)  # 大字
    font = None
    for name in ("msjhbd.ttc", "msjh.ttc", "NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc"):
        try:
            font = ImageFont.truetype(name, size)
            break
        except OSError:
            continue
    font = font or ImageFont.load_default()
    box = draw.textbbox((0, 0), WATERMARK, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    margin = img.width // 30
    color = (31, 78, 140, 40)  # 系統主色、淡淡的
    draw.text((margin, margin), WATERMARK, fill=color, font=font)  # 左上
    draw.text((img.width - tw - margin, img.height - th - margin * 2), WATERMARK, fill=color, font=font)  # 右下
    out = Image.alpha_composite(img, layer).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def save_handout_version(sch: dict, hid: str, pdf_bytes: bytes, note: str, by: str, report_ids: list[str]) -> str:
    """上傳新版講義 PDF：版本號＋1、留存歷史、清除舊頁面快取。回傳新版本號。"""
    h = next(x for x in sch["handouts"] if x["id"] == hid)
    hist = h.setdefault("versions", [])
    ver = f"v{len(hist) + 1}"
    import filestore
    fn = f"{hid}_{ver}.pdf"
    filestore.put(f"handouts/{fn}", pdf_bytes)
    hist.append({"version": ver, "ts": datetime.datetime.now().isoformat(timespec="seconds"), "by": by, "note": note,
                 "file": fn, "reports": report_ids})
    h.update(file=fn, version=ver, status="已完成")
    return ver


def record_view(sch: dict, uid: str, hid: str) -> None:
    """記錄某老師看過某講義的哪個版本（供「誰還在用舊版」查詢）。"""
    h = next(x for x in sch["handouts"] if x["id"] == hid)
    vid = f"{uid}|{hid}"
    lst = sch.setdefault("handout_views", [])
    rec = next((v for v in lst if v["id"] == vid), None)
    now = datetime.datetime.now().isoformat(timespec="seconds")
    if rec is None:
        lst.append({"id": vid, "user_id": uid, "handout_id": hid, "version": h.get("version", ""), "ts": now})
    elif rec["version"] != h.get("version", ""):
        rec.update(version=h.get("version", ""), ts=now)
    else:
        return
    try:
        store.save_school(sch)
    except store.Conflict:
        pass
