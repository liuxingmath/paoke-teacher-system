"""手機 App 用的後端 API（FastAPI）。資料與規則沿用 store.py、calc.py、security.py、comm_ui.py，與網頁版共用同一個資料庫。

啟動：python -X utf8 -m uvicorn api:app --host 0.0.0.0 --port 8600
文件：啟動後開 http://<主機>:8600/docs 可看到所有 API 並直接試用。

登入：POST /api/login 取得 token，之後每個請求帶 Header「Authorization: Bearer <token>」。
token 有效 30 天；改密碼後舊 token 自動失效。
推播：App 呼叫 /api/push/register 登記裝置；背景每 30 秒把未推播的通知送到 Expo 推播服務（未實測）。
"""
from __future__ import annotations
import base64, datetime, hashlib, hmac, json, os, secrets, threading, time
os.environ["TZ"] = "Asia/Taipei"  # 主機若是 UTC，一律改用台灣時間
if hasattr(time, "tzset"):
    time.tzset()
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

import calc
import comm_ui
import security
import store
from perms import GRADES, PERMS, effective, has, role_label

HERE = Path(__file__).resolve().parent
SECRET_FILE = HERE / "data" / "api_secret.key"
TOKEN_DAYS = 30

app = FastAPI(title="劉星數學教師系統 API", version="0.1")


# ---------------- token ----------------
def _secret() -> bytes:
    SECRET_FILE.parent.mkdir(exist_ok=True)
    if not SECRET_FILE.exists():
        SECRET_FILE.write_text(secrets.token_hex(32), encoding="utf-8")
    return bytes.fromhex(SECRET_FILE.read_text(encoding="utf-8").strip())


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(u: dict) -> str:
    exp = int(time.time()) + TOKEN_DAYS * 86400
    body = _b64(json.dumps({"uid": u["user_id"], "exp": exp, "pwv": u["password_hash"][-12:]}).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def current_user(authorization: str = Header(default="")) -> dict:
    tok = authorization.removeprefix("Bearer ").strip()
    try:
        body, sig = tok.split(".")
        good = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        data = json.loads(_unb64(body))
    except Exception:
        raise HTTPException(401, "請重新登入")
    if not hmac.compare_digest(sig, good) or data["exp"] < time.time():
        raise HTTPException(401, "登入已過期，請重新登入")
    u = next((x for x in store.load_users()["users"] if x["user_id"] == data["uid"]), None)
    if not u or not u.get("active", True) or u["password_hash"][-12:] != data["pwv"]:
        raise HTTPException(401, "請重新登入")
    return u


def users_as(me: dict) -> dict:
    return store.set_actor(store.load_users(), me["user_id"])  # 存檔時記錄操作者


def school_as(me: dict) -> dict:
    return store.set_actor(store.load_school(), me["user_id"])


def ctx_for(me: dict) -> comm_ui.Ctx:
    users_doc = users_as(me)
    users = users_doc["users"]
    me = next(u for u in users if u["user_id"] == me["user_id"])
    return comm_ui.Ctx(me=me, users=users, uby={u["user_id"]: u for u in users}, sch=school_as(me),
                       has=has, grades_all=GRADES)


def need(me: dict, *perms: str) -> None:
    if not any(has(me, p) for p in perms):
        raise HTTPException(403, "沒有權限")


def save(doc: dict, users: bool = False) -> None:
    try:
        (store.save_users if users else store.save_school)(doc)
    except store.Conflict:
        raise HTTPException(409, "資料剛被其他人修改，請重新整理後再試")


# ---------------- 共用小工具 ----------------
def school_of(sch: dict, c: dict) -> dict:
    return next((k for k in sch["cram_schools"] if k["id"] == c["school_id"]), {})


def students_of(sch: dict, c: dict) -> list:
    return [s for s in school_of(sch, c).get("students", []) if s["grade"] == c["grade"]]


def photo_url(rel: str) -> str:
    return f"/api/uploads/{Path(rel).name}" if rel else ""


# ---------------- 登入與個人 ----------------
class LoginIn(BaseModel):
    user_id: str
    password: str


@app.get("/api/health")
def health():
    return {"ok": True, "time": datetime.datetime.now().isoformat(timespec="seconds")}


@app.post("/api/login")
def login(body: LoginIn):
    u, msg = security.authenticate(body.user_id.strip(), body.password)
    if not u:
        raise HTTPException(401, msg)
    return {"token": make_token(u), "must_change": bool(u.get("must_change")), "user": me_view(u)}


class PasswordIn(BaseModel):
    old: str
    new: str


@app.post("/api/password")
def change_password(body: PasswordIn, me: dict = Depends(current_user)):
    doc = users_as(me)
    u = next(x for x in doc["users"] if x["user_id"] == me["user_id"])
    if not security.verify(u, body.old)[0]:
        raise HTTPException(400, "目前密碼不正確")
    err = security.policy_error(u["user_id"], body.new)
    if err:
        raise HTTPException(400, err)
    security.set_password(u, body.new, must_change=False)
    save(doc, users=True)
    return {"token": make_token(u)}


def me_view(u: dict) -> dict:
    return {"user_id": u["user_id"], "name": u["name"], "role": u["role"], "role_label": role_label(u["role"]),
            "grades": u.get("grades") or [], "perms": sorted(effective(u)), "must_change": bool(u.get("must_change"))}


@app.get("/api/me")
def get_me(me: dict = Depends(current_user)):
    return me_view(me)


# ---------------- 今日 ----------------
@app.get("/api/today")
def today(days: int = 7, me: dict = Depends(current_user)):
    c = ctx_for(me)
    sch, uid = c.sch, me["user_id"]
    evs = calc.events(sch["classes"], sch["semester"], sch["holidays"], sch.get("changes", []), sch.get("cram_schools", []))
    t0 = datetime.date.today()
    cls_by = {x["id"]: x for x in sch["classes"]}
    out = []
    for e in sorted(calc.teacher_events(uid, evs), key=lambda e: (e["date"], e["start"])):
        if not (t0 <= e["date"] <= t0 + datetime.timedelta(days=min(days, 31))):
            continue
        x = cls_by[e["class_id"]]
        k = school_of(sch, x)
        if e["off"]:
            status = f"停課（{e['kind']}{'：' + e['note'] if e['note'] else ''}）"
        elif e["teacher_id"] != uid:
            status = f"由 {c.uby.get(e['teacher_id'], {'name': ''})['name']} 代課"
        elif e["kind"] == "代課":
            status = f"幫 {c.uby.get(e['orig_teacher'], {'name': ''})['name']} 代課"
        elif e["kind"] == "調課":
            status = f"調課（{e['note']}）"
        else:
            status = "上課"
        out.append({"date": e["date"].isoformat(), "weekday": calc.WEEKDAYS[e["date"].weekday()], "start": e["start"],
                    "end": e["end"], "class_id": x["id"], "school": k.get("name", ""), "grade": x["grade"],
                    "subject": x["subject"], "students": calc.class_size(x, len(students_of(sch, x))),
                    "status": status, "off": e["off"] or e["teacher_id"] != uid,
                    "address": k.get("address", ""), "contact": f"{k.get('contact', '')} {k.get('contact_phone', '')}".strip(),
                    "site_notes": k.get("site_notes", "")})
    return {"events": out, "unread": {"messages": comm_ui.chat_unread(c), "notifications": comm_ui.notif_unread(c)}}


# ---------------- 通知 ----------------
@app.get("/api/notifications")
def notifications(me: dict = Depends(current_user)):
    sch = store.load_school()
    mine = sorted([n for n in sch.get("notifs", []) if n["user_id"] == me["user_id"]], key=lambda n: n["ts"], reverse=True)
    return [{k: n[k] for k in ("id", "ts", "title", "body", "page", "read")} for n in mine[:100]]


class ReadIn(BaseModel):
    ids: list[str] = []
    all: bool = False


@app.post("/api/notifications/read")
def notifications_read(body: ReadIn, me: dict = Depends(current_user)):
    sch = school_as(me)
    n = 0
    for x in sch.get("notifs", []):
        if x["user_id"] == me["user_id"] and not x["read"] and (body.all or x["id"] in body.ids):
            x["read"] = True; n += 1
    if n:
        save(sch)
    return {"marked": n}


# ---------------- 聯絡 ----------------
@app.get("/api/groups")
def groups(me: dict = Depends(current_user)):
    c = ctx_for(me)
    comm_ui.ensure_all_group(c)
    out = []
    for g in comm_ui.visible_groups(c):
        member = g["kind"] == "all" or me["user_id"] in g["members"]
        out.append({"id": g["id"], "name": g["name"], "kind": g["kind"], "member": member,
                    "unread": comm_ui.unread_in(c, g["id"]) if member else 0,
                    "members": len(g["members"]) if g["kind"] != "all" else None})
    return out


def _group(c: comm_ui.Ctx, gid: str, write: bool = False) -> dict:
    g = next((x for x in comm_ui.visible_groups(c) if x["id"] == gid), None)
    if not g:
        raise HTTPException(404, "找不到群組")
    if write and not (g["kind"] == "all" or c.me["user_id"] in g["members"]):
        raise HTTPException(403, "您不是這個群組的成員")
    return g


@app.get("/api/groups/{gid}/messages")
def messages(gid: str, after: str = "", me: dict = Depends(current_user)):
    c = ctx_for(me)
    g = _group(c, gid)
    msgs = sorted([m for m in c.sch.get("messages", []) if m["group_id"] == gid and m["ts"] > after], key=lambda m: m["ts"])
    pinned = next((m for m in c.sch.get("messages", []) if m["id"] == g.get("pinned")), None)
    return {"pinned": {"name": c.uby.get(pinned["user_id"], {"name": ""})["name"], "text": pinned["text"]} if pinned else None,
            "messages": [{"id": m["id"], "user_id": m["user_id"], "name": c.uby.get(m["user_id"], {"name": m["user_id"]})["name"],
                          "text": m["text"], "ts": m["ts"], "photo": photo_url(m.get("photo", "")),
                          "mine": m["user_id"] == me["user_id"]} for m in msgs[-100:]]}


class MsgIn(BaseModel):
    text: str


@app.post("/api/groups/{gid}/messages")
def post_message(gid: str, body: MsgIn, me: dict = Depends(current_user)):
    c = ctx_for(me)
    _group(c, gid, write=True)
    if not body.text.strip():
        raise HTTPException(400, "訊息不可空白")
    m = {"id": store.uid("M"), "group_id": gid, "user_id": me["user_id"], "text": body.text.strip()[:2000], "ts": comm_ui.now()}
    c.sch.setdefault("messages", []).append(m)
    save(c.sch)
    return {**m, "name": me["name"], "mine": True, "photo": ""}


class ReadTs(BaseModel):
    ts: str


@app.post("/api/groups/{gid}/read")
def group_read(gid: str, body: ReadTs, me: dict = Depends(current_user)):
    c = ctx_for(me)
    _group(c, gid)
    comm_ui.mark_read(c.sch, me["user_id"], gid, body.ts)
    return {"ok": True}


# ---------------- 成績快速登記 ----------------
def _my_classes(c: comm_ui.Ctx) -> list:
    if has(c.me, "roster_all"):
        return c.sch["classes"]
    if has(c.me, "roster_own"):
        return [x for x in c.sch["classes"] if x["teacher_id"] == c.me["user_id"]]
    return []


@app.get("/api/classes")
def classes(me: dict = Depends(current_user)):
    c = ctx_for(me)
    return [{"id": x["id"], "label": f"{school_of(c.sch, x).get('name', '')}｜{x['grade']}{x['subject']}｜{calc.WEEKDAYS[x['weekday']]}",
             "assessments": x.get("assessments", []), "students": len(students_of(c.sch, x))} for x in _my_classes(c)]


def _class(c: comm_ui.Ctx, cid: str) -> dict:
    x = next((x for x in _my_classes(c) if x["id"] == cid), None)
    if not x:
        raise HTTPException(404, "找不到班級或沒有權限")
    return x


@app.get("/api/classes/{cid}/grades")
def grades(cid: str, assessment: str, me: dict = Depends(current_user)):
    c = ctx_for(me)
    x = _class(c, cid)
    sc = x.get("scores", {})
    return {"assessment": assessment,
            "students": [{"id": s["id"], "name": s["name"], "school": s.get("school", ""),
                          "score": sc.get(s["id"], {}).get(assessment)} for s in students_of(c.sch, x)]}


class GradesIn(BaseModel):
    assessment: str
    scores: dict[str, float | None]


@app.put("/api/classes/{cid}/grades")
def put_grades(cid: str, body: GradesIn, me: dict = Depends(current_user)):
    c = ctx_for(me)
    x = _class(c, cid)
    if body.assessment not in x.get("assessments", []):
        raise HTTPException(400, "沒有這個測驗，請先新增")
    valid = {s["id"] for s in students_of(c.sch, x)}
    scores = x.setdefault("scores", {})
    for sid, v in body.scores.items():
        if sid not in valid:
            continue
        if v is not None and not 0 <= v <= 100:
            raise HTTPException(400, "分數需在 0～100 之間")
        row = scores.setdefault(sid, {})
        if v is None:
            row.pop(body.assessment, None)
        else:
            row[body.assessment] = int(v) if float(v).is_integer() else v
    x["scores"] = {k: v for k, v in scores.items() if v}
    save(c.sch)
    got = [v for v in body.scores.values() if v is not None]
    return {"saved": len(got), "average": round(sum(got) / len(got), 1) if got else None}


class NameIn(BaseModel):
    name: str


@app.post("/api/classes/{cid}/assessments")
def add_assessment(cid: str, body: NameIn, me: dict = Depends(current_user)):
    c = ctx_for(me)
    x = _class(c, cid)
    nm = body.name.strip()
    if not nm or nm in x.get("assessments", []):
        raise HTTPException(400, "名稱不可空白或重複")
    x.setdefault("assessments", []).append(nm)
    save(c.sch)
    return {"assessments": x["assessments"]}


# ---------------- 講義回報 ----------------
@app.get("/api/handouts")
def handouts(me: dict = Depends(current_user)):
    grades_ = GRADES if has(me, "prep_all") else (me.get("grades") or [])
    sch = store.load_school()
    open_seg = calc.open_segments(sch["semester"], datetime.date.today())
    return [{"id": h["id"], "label": comm_ui.handout_label(h), "version": h.get("version", ""),
             "readable": bool(h.get("file")) and (has(me, "prep_all") or h["segment"] in open_seg)}
            for h in sch.get("handouts", []) if h["grade"] in grades_]


@app.post("/api/reports")
async def post_report(handout_id: str = Form(...), where: str = Form(""), rtype: str = Form(...), text: str = Form(...),
                      photo: UploadFile | None = File(None), me: dict = Depends(current_user)):
    need(me, "prep_view", "report_review", "handout_edit")
    c = ctx_for(me)
    hs = {h["id"]: h for h in c.sch.get("handouts", [])}
    if handout_id not in hs or rtype not in comm_ui.REPORT_TYPES or not text.strip():
        raise HTTPException(400, "講義、問題類型、說明為必填")
    rel = ""
    if photo is not None and photo.filename:
        data = await photo.read()
        ext = Path(photo.filename).suffix.lower()
        if len(data) > comm_ui.MAX_PHOTO or ext not in (".jpg", ".jpeg", ".png", ".webp"):
            raise HTTPException(400, "照片需為 jpg／png／webp，且 5 MB 以內")
        import filestore
        data, ext = filestore.shrink_image(data, ext)
        rel = f"uploads/{store.uid('R')}{ext}"
        filestore.put(rel, data)
    r = {"id": store.uid("R"), "handout_id": handout_id, "grade": hs[handout_id]["grade"], "where": where.strip(),
         "rtype": rtype, "text": text.strip()[:2000], "photo": rel, "user_id": me["user_id"], "ts": comm_ui.now(),
         "status": "待審核"}
    c.sch.setdefault("reports", []).append(r)
    revs = [u["user_id"] for u in comm_ui.active_users(c) if has(u, "report_review") and u["user_id"] != me["user_id"]]
    comm_ui.notify(c.sch, revs, "新的講義回報待審核", f"{comm_ui.handout_label(hs[handout_id])}：{rtype}", "📮 講義回報")
    save(c.sch)
    return {"id": r["id"], "status": r["status"]}


@app.get("/api/reports/mine")
def my_reports(me: dict = Depends(current_user)):
    sch = store.load_school()
    hs = {h["id"]: h for h in sch.get("handouts", [])}
    return [{"id": r["id"], "handout": comm_ui.handout_label(hs[r["handout_id"]]) if r["handout_id"] in hs else "",
             "where": r["where"], "rtype": r["rtype"], "text": r["text"], "status": r["status"], "ts": r["ts"],
             "review_note": r.get("review_note", ""), "fixed_note": r.get("fixed_note", "")}
            for r in sorted(sch.get("reports", []), key=lambda r: r["ts"], reverse=True) if r["user_id"] == me["user_id"]]


@app.get("/api/report_types")
def report_types(me: dict = Depends(current_user)):
    return comm_ui.REPORT_TYPES


@app.get("/api/uploads/{name}")
def uploads(name: str, me: dict = Depends(current_user)):
    import filestore
    p = filestore.local_path(f"uploads/{Path(name).name}")
    if not p:
        raise HTTPException(404, "找不到檔案")
    return FileResponse(p)


# ---------------- 可上課時段 ----------------
class Slot(BaseModel):
    weekday: int
    start: str
    end: str


class AvailIn(BaseModel):
    can_sub: bool
    slots: list[Slot]


@app.get("/api/availability")
def get_availability(me: dict = Depends(current_user)):
    p = me.get("profile") or {}
    return {"can_sub": p.get("can_sub", True), "slots": p.get("slots") or []}


@app.put("/api/availability")
def put_availability(body: AvailIn, me: dict = Depends(current_user)):
    for s in body.slots:
        if not (0 <= s.weekday <= 6) or s.start not in calc.TIMES or s.end not in calc.TIMES or s.end <= s.start:
            raise HTTPException(400, "時段格式錯誤或結束早於開始")
    doc = users_as(me)
    u = next(x for x in doc["users"] if x["user_id"] == me["user_id"])
    p = u.setdefault("profile", {})
    p["can_sub"] = body.can_sub
    p["slots"] = [s.model_dump() for s in body.slots]
    save(doc, users=True)
    return {"ok": True}


# ---------------- 行事曆訂閱（不需登入，連結本身即密鑰） ----------------
from fastapi.responses import Response  # noqa: E402
import audit  # noqa: E402
import services  # noqa: E402


@app.get("/cal/{token}.ics")
def calendar_feed(token: str):
    u = services.user_by_cal_token(token)
    if not u:
        raise HTTPException(404, "找不到行事曆")
    return Response(services.calendar_ics(u["user_id"]), media_type="text/calendar; charset=utf-8")


@app.get("/api/calendar")
def calendar_link(me: dict = Depends(current_user)):
    doc = users_as(me)
    base = (doc.get("settings") or {}).get("api_base", "")
    return {"token": services.cal_token(doc, me["user_id"]), "url": f"{base}/cal/{services.cal_token(doc, me['user_id'])}.ics" if base else ""}


# ---------------- 忘記密碼 ----------------
class ForgotIn(BaseModel):
    ident: str


@app.post("/api/forgot")
def forgot(body: ForgotIn):
    return {"message": security.request_reset(body.ident.strip())}


# ---------------- 薪資（堂數）確認 ----------------
@app.get("/api/payroll")
def payroll(month: str, me: dict = Depends(current_user)):
    sch = store.load_school()
    rec = services.payroll_record(sch, me["user_id"], month)
    return {"summary": services.month_summary(sch, me["user_id"], month), "record": rec,
            "can_confirm": services.month_closed(month) and rec["status"] in ("未確認", "有問題")}


class IssueIn(BaseModel):
    text: str = ""


@app.post("/api/payroll/{month}/confirm")
def payroll_confirm(month: str, me: dict = Depends(current_user)):
    sch = school_as(me)
    rec = services.payroll_record(sch, me["user_id"], month)
    if not services.month_closed(month) or rec["status"] not in ("未確認", "有問題"):
        raise HTTPException(400, "這個月還不能確認，或已確認")
    sm = services.month_summary(sch, me["user_id"], month)
    rec.update(status="老師已確認", confirmed_at=comm_ui.now(), snapshot={"paid": sm["paid"], "amount": sm["amount"]}, issue="")
    services.upsert_payroll(sch, rec)
    save(sch)
    return rec


@app.post("/api/payroll/{month}/issue")
def payroll_issue(month: str, body: IssueIn, me: dict = Depends(current_user)):
    if not body.text.strip():
        raise HTTPException(400, "請說明問題")
    c = ctx_for(me)
    rec = services.payroll_record(c.sch, me["user_id"], month)
    if not services.month_closed(month):
        raise HTTPException(400, "這個月的課還沒上完")
    rec.update(status="有問題", issue=body.text.strip()[:1000], issued_at=comm_ui.now())
    services.upsert_payroll(c.sch, rec)
    revs = [u["user_id"] for u in comm_ui.active_users(c) if has(u, "salary_all")]
    comm_ui.notify(c.sch, revs, "薪資堂數有問題", f"{me['name']}｜{month}：{body.text.strip()[:60]}", "🧾 薪資確認")
    save(c.sch)
    return rec


# ---------------- 講義線上閱讀（加浮水印的頁面圖） ----------------
def _readable_handout(me: dict, hid: str) -> dict:
    sch = store.load_school()
    h = next((x for x in sch.get("handouts", []) if x["id"] == hid), None)
    grades_ = GRADES if has(me, "prep_all") else (me.get("grades") or [])
    if not h or h["grade"] not in grades_ or not h.get("file"):
        raise HTTPException(404, "找不到講義或沒有權限")
    if not has(me, "prep_all") and h["segment"] not in calc.open_segments(sch["semester"], datetime.date.today()):
        raise HTTPException(403, "此範圍尚未開放")
    return h


@app.get("/api/handouts/{hid}")
def handout_meta(hid: str, me: dict = Depends(current_user)):
    h = _readable_handout(me, hid)
    services.record_view(school_as(me), me["user_id"], hid)
    return {"id": hid, "label": comm_ui.handout_label(h), "version": h.get("version", ""), "pages": services.page_count(h)}


@app.get("/api/handouts/{hid}/pages/{page}")
def handout_page(hid: str, page: int, me: dict = Depends(current_user)):
    h = _readable_handout(me, hid)
    n = services.page_count(h)
    if not 1 <= page <= n:
        raise HTTPException(404, "頁碼超出範圍")
    audit.log(me["user_id"], "閱讀講義", f"handouts/{hid}", f"{h['title']} {h.get('version', '')} 第 {page} 頁（App）")
    return Response(services.page_png(h, page - 1, f"{me['name']}（{me['user_id']}）"), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


class ShotIn(BaseModel):
    where: str = ""


@app.post("/api/screenshot")
def screenshot_detected(body: ShotIn, me: dict = Depends(current_user)):
    """App 偵測到截圖（iPhone 無法阻止，只能偵測）時回報，寫入操作紀錄。"""
    audit.log(me["user_id"], "偵測到截圖", body.where[:100], "App 回報")
    return {"ok": True}


# ---------------- 推播（Expo Push） ----------------
class PushIn(BaseModel):
    token: str


@app.post("/api/push/register")
def push_register(body: PushIn, me: dict = Depends(current_user)):
    if not body.token.startswith("ExponentPushToken["):
        raise HTTPException(400, "推播 token 格式不正確")
    doc = users_as(me)
    u = next(x for x in doc["users"] if x["user_id"] == me["user_id"])
    toks = u.setdefault("profile", {}).setdefault("push_tokens", [])
    if body.token not in toks:
        toks.append(body.token)
        save(doc, users=True)
    return {"ok": True}


def push_once() -> int:
    """把尚未推播的通知送到 Expo 推播服務；回傳送出的則數。網路錯誤時保留下次再送。"""
    import urllib.request
    sch = store.load_school()
    users = {u["user_id"]: u for u in store.load_users()["users"]}
    pending = [n for n in sch.get("notifs", []) if not n.get("pushed") and not n["read"]]
    msgs = []
    for n in pending:
        for t in (users.get(n["user_id"], {}).get("profile") or {}).get("push_tokens", []):
            msgs.append({"to": t, "title": n["title"], "body": n["body"][:180], "data": {"page": n["page"], "id": n["id"]},
                         "sound": "default"})
    if msgs:
        req = urllib.request.Request("https://exp.host/--/api/v2/push/send", json.dumps(msgs).encode(),
                                     {"Content-Type": "application/json", "Accept": "application/json"})
        urllib.request.urlopen(req, timeout=15).read()
    for n in pending:
        n["pushed"] = True
    if pending:
        try:
            store.save_school(sch)
        except store.Conflict:
            pass
    return len(msgs)


def _push_loop():
    while True:
        try:
            push_once()
        except Exception:
            pass  # 沒網路或推播服務錯誤：下一輪再試
        time.sleep(30)


@app.on_event("startup")
def _start_push():
    if os.environ.get("TS_PUSH", "1") == "1":
        threading.Thread(target=_push_loop, daemon=True).start()

