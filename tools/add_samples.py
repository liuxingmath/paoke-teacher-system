"""在示範資料裡補上範例內容，讓目前空白的頁面有東西可看（可重複執行，不會重複新增）。

python -X utf8 tools/add_samples.py
範例資料都標記 sample=True，正式上線前可用 `--remove` 全部移除。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import store  # noqa: E402

S = {"sample": True}
HERE = Path(__file__).resolve().parents[1]
FONT = "C:/Windows/Fonts/msjhbd.ttc"


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default()


def _png(img) -> bytes:
    import io
    b = io.BytesIO(); img.save(b, "PNG"); return b.getvalue()


def photo_report(page: int, box: tuple, label: str) -> bytes:
    """講義頁截圖＋紅框圈出問題處＋說明標籤（模擬老師用手機拍照回報）。"""
    from PIL import Image, ImageDraw
    src = HERE / "data" / "handout_pages" / f"H001_v1_p{page}.png"
    if src.exists():
        im = Image.open(src).convert("RGB")
        w, h = im.size
        im = im.crop((0, int(h * .12), w, int(h * .55)))
    else:
        im = Image.new("RGB", (1000, 600), "white")
    d = ImageDraw.Draw(im)
    w, h = im.size
    x0, y0, x1, y1 = (int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h))
    for k in range(6):
        d.ellipse((x0 - k, y0 - k, x1 + k, y1 + k), outline=(220, 30, 30))
    f = _font(max(22, w // 30))
    tw = d.textlength(label, font=f)
    lx, ly = x1 + 16, (y0 + y1) // 2 - (f.size + 16) // 2  # 標籤放在圈的右邊，不蓋到文字
    if lx + tw + 24 > w:
        lx, ly = x1 - tw - 24, y1 + 8
    d.rectangle((lx, ly, lx + tw + 24, ly + f.size + 16), fill=(220, 30, 30))
    d.text((lx + 12, ly + 6), label, font=f, fill="white")
    return _png(im)


def photo_page(lines: list, hit: int, label: str) -> bytes:
    """模擬講義照片：白底文字，第 hit 行圈起來並加說明標籤。"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1100, 90 + 70 * len(lines)), "white")
    d = ImageDraw.Draw(im)
    f = _font(34)
    for i, s in enumerate(lines):
        d.text((70, 50 + 70 * i), s, font=_font(34) if FONT else f, fill=(30, 30, 30))
    y = 50 + 70 * hit
    w = d.textlength(lines[hit], font=f)
    for k in range(6):
        d.ellipse((40 - k, y - 18 - k, 100 + w + k, y + 58 + k), outline=(220, 30, 30))
    lf = _font(34)
    tw = d.textlength(label, font=lf)
    d.rectangle((120 + w, y - 6, 120 + w + tw + 24, y + 46), fill=(220, 30, 30))
    d.text((132 + w, y), label, font=lf, fill="white")
    return _png(im)


def photo_board(lines: list) -> bytes:
    """黑板版書示意圖。"""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1200, 700), (34, 72, 52))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 1199, 699), outline=(120, 85, 50), width=22)
    y = 60
    for txt, color, size in lines:
        d.text((70, y), txt, font=_font(size), fill=color); y += size + 34
    return _png(im)


def put_photo(name: str, data: bytes) -> str:
    import filestore
    rel = f"uploads/sample_{name}.png"
    filestore.put(rel, data)
    return rel


def sample_logs(sch: dict) -> list:
    """幫明星、鎮星已經上過的課預先填好日誌（依課本順序一堂往前一節）。"""
    import calc
    import datetime as _dt
    import progress_ui
    today = _dt.date.today()
    evs = calc.events(sch["classes"], sch["semester"], sch["holidays"], sch.get("changes", []), sch.get("cram_schools", []))
    have = {x["id"] for x in sch.get("lesson_logs", [])}
    hw = ["講義 p.{p}～{q} 第 1～8 題", "習作 p.{p} 全", "講義 p.{p} 例題重做＋第 {p} 題", "考卷訂正，下次上課前交"]
    sit = ["整體專注，觀念吸收不錯", "前半段較吵，後半段狀況好", "計算速度偏慢，下次多練基本題", "兩位同學較跟不上，課後有個別說明",
           "互動熱絡，搶答踴躍", "小考平均 78 分，粗心錯誤多"]
    out = []
    for cls in sch["classes"]:
        secs = progress_ui.sections_for(cls, sch["semester"])
        if not secs:
            continue
        past = sorted([e for e in evs if e["class_id"] == cls["id"] and not e["off"] and e["teacher_id"] == cls["teacher_id"]
                       and e["date"] < today], key=lambda e: e["date"])
        studs = [s["id"] for k in sch["cram_schools"] if k["id"] == cls["school_id"] for s in k["students"] if s["grade"] == cls["grade"]]
        for i, e in enumerate(past):
            lid = f"{cls['id']}|{e['date']}"
            if lid in have:
                continue
            code, lab = secs[min(i, len(secs) - 1)]
            nxt = secs[min(i + 1, len(secs) - 1)][1]
            out.append({**S, "id": lid, "class_id": cls["id"], "date": str(e["date"]), "teacher_id": cls["teacher_id"],
                        "section": code, "progress": f"（範例）{lab}，講完例題 1～{3 + i % 4}",
                        "homework": hw[i % len(hw)].format(p=10 + 2 * i, q=11 + 2 * i), "absent": studs[i % 5:i % 5 + 1] if i % 3 == 0 and studs else [],
                        "situation": sit[i % len(sit)], "preview": nxt.split(" ", 1)[-1],
                        "ts": f"{e['date']}T21:10:00", "updated_by": cls["teacher_id"]})
    return out


def main(remove: bool = False) -> None:
    sch = store.set_actor(store.load_school(), "system")
    for k in ("changes", "reports", "notes", "notifs", "messages", "lesson_logs", "groups", "group_notes", "payroll"):
        sch[k] = [x for x in sch.get(k, []) if not x.get("sample")]
    for k in sch.get("cram_schools", []):
        k["closures"] = [c for c in k.get("closures", []) if not c.get("sample")]
    sch["classes"] = [c for c in sch["classes"] if not c.get("sample")]
    for k in sch.get("cram_schools", []):
        k["students"] = [x for x in k.get("students", []) if not x.get("sample")]
    for c in sch["classes"]:
        q = c.pop("sample_quiz", None)
        c["scores"] = {sid: {a: v for a, v in row.items() if a != q} for sid, row in c.get("scores", {}).items()}
        c["scores"] = {sid: row for sid, row in c["scores"].items() if row}
        if isinstance(c.get("plan"), dict):
            c["plan"] = {n: p for n, p in c["plan"].items() if not p.get("sample")}
    if remove:
        store.save_school(sch); print("已移除所有範例資料"); return

    ph_r1 = put_photo("RS01", photo_report(0, (.07, .70, .45, .84), "這裡要改"))
    ph_r2 = put_photo("RS02", photo_page(["習題", "1. 絕對直不大於 7 的整數有幾個？", "2. 若 |a| < |b|，在數線上 A、B、O 的位置可能為何？",
                                          "3. 甲的相反數等於甲本身，則甲 = ？"], 1, "錯字：絕對直→絕對值"))
    W, Y = (245, 245, 235), (250, 220, 90)
    ph_n1 = put_photo("TS01", photo_board([("絕對值＝到 0 的距離", Y, 56), ("<──•────•────•──>", W, 48),
                                           ("    -3            0            3", W, 44), ("|-3| = 3　　|3| = 3", Y, 52)]))
    ph_n2 = put_photo("TS02", photo_board([("√(a²) = |a|　別忘了絕對值！", Y, 54), ("例：√((-5)²) = |-5| = 5", W, 46),
                                           ("✗ 常見錯誤：√((-5)²) = -5", (255, 140, 140), 46)]))
    # 主管也各帶一個範例班，讓課表、日誌、成績在每種身分都看得到
    for cid, tid, kid, grade, wd, start, end, pay in [("CS1", "liu", "K002", "高一", 5, "09:00", "12:00", 2000),
                                                       ("CS2", "ru", "K004", "高二", 2, "19:00", "21:00", 2000),
                                                       ("CS3", "kai", "K005", "國二", 3, "19:00", "21:00", 1800),
                                                       ("CS4", "yun", "K003", "國一", 1, "19:00", "21:00", 1500),
                                                       ("CS5", "xiao", "K001", "高一", 0, "18:30", "20:30", 1800)]:
        if any(c["id"] == kid for c in sch["cram_schools"]):
            sch["classes"].append({**S, "id": cid, "teacher_id": tid, "school_id": kid, "grade": grade, "subject": "數學",
                                   "weekday": wd, "slot": "早" if start < "12:00" else "晚", "start": start, "end": end,
                                   "pay_per_session": pay, "size": 20, "assessments": ["第一次段考", "第二次段考", "第三次段考"],
                                   "scores": {}})
    # 名單還空的補習班補幾位範例學生（姓名＋學校），成績頁才有東西可以登記
    for k in sch["cram_schools"]:
        for g in k.get("grades", []):
            if not any(s["grade"] == g for s in k["students"]) and any(c["school_id"] == k["id"] and c["grade"] == g for c in sch["classes"]):
                for i, nm in enumerate(["林小晴", "陳柏翰", "張語彤"]):
                    k["students"].append({**S, "id": f"{k['id']}SX{g}{i}", "grade": g, "name": f"{nm}（範例）", "school": "", "note": ""})
    # 每個班：一次範例小考成績、第 2 次段考的進度預排
    import progress_ui
    for c in sch["classes"]:
        studs = [s for k in sch["cram_schools"] if k["id"] == c["school_id"] for s in k["students"] if s["grade"] == c["grade"]]
        import calc as _calc, datetime as _dt
        past = [e["date"] for e in _calc.sessions(c, sch["semester"], sch["holidays"], sch.get("changes", []))
                if not e["off"] and e["date"] < _dt.date.today()]
        if past and studs and not any(f"{past[-1]:%m/%d} 小考" in row for row in c.get("scores", {}).values()):
            q = f"{past[-1]:%m/%d} 小考"
            c["sample_quiz"] = q
            for i, s in enumerate(studs):
                c.setdefault("scores", {}).setdefault(s["id"], {})[q] = [88, 72, 95, 64, 80, 91][i % 6]
        secs = [code for code, _ in progress_ui.sections_for(c, sch["semester"])]
        if len(secs) > 8 and not (c.get("plan") or {}).get("2"):
            c.setdefault("plan", {})["2"] = {"from": secs[3], "to": secs[8], "review_weeks": 1, "sample": True}
    # 薪資確認：同一個月有人已審核通過、有人待審核、有人反映有問題、有人還沒確認（審核頁才看得出流程）
    import services
    for uid, month, status, extra in [
            ("ming", "2026-10", "審核通過", {"reviewer": "kai", "review_note": "（範例）堂數無誤", "reviewed_at": "2026-11-05T10:00:00"}),
            ("zhen", "2026-10", "老師已確認", {}),
            ("chen", "2026-10", "有問題", {"issue": "（範例）10/14 那堂我有上，系統顯示停課"}),
            ("ming", "2026-09", "審核通過", {"reviewer": "kai", "review_note": "", "reviewed_at": "2026-10-06T10:00:00"}),
            ("zhen", "2026-09", "審核通過", {"reviewer": "kai", "review_note": "", "reviewed_at": "2026-10-06T10:00:00"})]:
        if any(x["id"] == f"{uid}|{month}" for x in sch.get("payroll", [])):
            continue  # 已有真實確認紀錄就不放範例
        sm = services.month_summary(sch, uid, month)
        sch.setdefault("payroll", []).append({**S, "id": f"{uid}|{month}", "user_id": uid, "month": month, "status": status,
                                              "confirmed_at": f"{month[:5]}{int(month[5:]) + 1:02d}-03T21:00:00",
                                              "snapshot": {"paid": sm["paid"], "amount": sm["amount"]}, **extra})
    k3 = next((k for k in sch["cram_schools"] if k["id"] == "K003"), None)
    if k3:
        k3["closures"].append({**S, "id": "ZS1", "start": "2026-11-23", "end": "2026-11-29", "reason": "（範例）段考週"})
    c3 = next((c for c in sch["classes"] if c["id"] == "C003"), None)
    if c3:
        c3.setdefault("plan", {})["2"] = {"from": "國一上/2/1", "to": "國一上/3/2", "review_weeks": 1}
    hid = next((h["id"] for h in sch["handouts"] if h.get("file")), "H001")
    sch["changes"] += [
        # 鎮星 12/04 高一課請明星代課 → 鎮星「代出」1、明星「代入」1
        {**S, "id": "XS01", "class_id": "C004", "date": "2026-12-04", "type": "代課", "new_date": "", "new_start": "", "new_end": "",
         "substitute_id": "ming", "pay": 1800, "reason": "（範例）參加研習", "status": "approved", "created_by": "zhen",
         "created_at": "2026-11-05", "reviewed_by": "kai", "school_notified": True, "school_notified_by": "zhen"},
        {**S, "id": "XS02", "class_id": "C001", "date": "2026-11-24", "type": "停課", "new_date": "", "new_start": "", "new_end": "",
         "substitute_id": "", "pay": 0, "reason": "（範例）補習班模擬考", "status": "approved", "created_by": "kai",
         "created_at": "2026-11-02", "reviewed_by": "kai", "school_notified": True, "school_notified_by": "kai"},
        {**S, "id": "XS03", "class_id": "C002", "date": "2026-12-05", "type": "調課", "new_date": "2026-12-06", "new_start": "13:30",
         "new_end": "16:30", "substitute_id": "", "pay": 0, "reason": "（範例）學校活動", "status": "pending", "created_by": "ming",
         "created_at": "2026-11-10", "reviewed_by": "", "school_notified": False, "school_notified_by": ""},
    ]
    sch["reports"] += [
        {**S, "id": "RS01", "handout_id": hid, "grade": "國一", "where": "第 1 頁 例題 1", "rtype": "答案錯誤",
         "text": "（範例）例題 1 的答案少了等號說明，建議改成「由小到大：-2 < -1/3 < 3又1/2 < 4.6」", "photo": ph_r1, "user_id": "zhen", "ts": "2026-11-10T21:05:00", "status": "待審核"},
        {**S, "id": "RS02", "handout_id": hid, "grade": "國一", "where": "第 2 頁 習題 1", "rtype": "錯字",
         "text": "（範例）「絕對直」應為「絕對值」", "photo": ph_r2, "user_id": "zhen", "ts": "2026-11-08T20:40:00",
         "status": "已發布", "review_note": "已確認", "reviewed_by": "kai"},
    ]
    sch["notes"] += [
        {**S, "id": "TS03", "grade_key": "高一上", "chapter_code": "高一上/1", "title": "（範例）數線與絕對值的不等式",
         "text": "|x-a|<r 讀成「x 到 a 的距離小於 r」，畫數線比代公式快。", "photo": "", "user_id": "ming", "ts": "2026-11-08T21:00:00"},
        {**S, "id": "TS04", "grade_key": "國二上", "chapter_code": "國二上/1", "title": "（範例）乘法公式口訣",
         "text": "(a+b)² 先平方、再兩倍、再平方；學生用顏色標三項最不容易漏。", "photo": "", "user_id": "chen", "ts": "2026-11-07T20:30:00"},
    ]
    sch["notes"] += [
        {**S, "id": "TS01", "grade_key": "國一上", "chapter_code": "國一上/1", "title": "（範例）絕對值用數線講",
         "text": "先畫數線標出 0，再問「離 0 多遠」。|−3| 和 |3| 一起畫，學生很快懂。", "photo": ph_n1, "user_id": "zhen",
         "ts": "2026-11-06T22:10:00"},
        {**S, "id": "TS02", "grade_key": "高一上", "chapter_code": "高一上/1", "title": "（範例）根號化簡易錯點",
         "text": "√(a²)=|a| 很多人忘記絕對值，出 2 題負數的例子當場練。", "photo": ph_n2, "user_id": "ming",
         "ts": "2026-11-07T21:30:00"},
    ]
    sch["messages"] += [
        {**S, "id": "MS01", "group_id": "G-ALL", "user_id": "kai", "ts": "2026-11-11T09:00:00",
         "text": "（範例公告）下週一起高一講義改用 v2，請大家到備課模組下載。"},
        {**S, "id": "MS02", "group_id": "G-ALL", "user_id": "ming", "ts": "2026-11-11T09:12:00", "text": "（範例）收到！"},
    ]
    # ---- 示範群組（LINE 風格聊天：文字、照片、檔案） ----
    import filestore
    pdf = filestore.get("handouts/H001_v1.pdf") or b"%PDF-1.4"
    filestore.put("uploads/sample_F01.pdf", pdf)
    xls = "\n".join(["班級,學生,第一次段考", "國一數學,王小明,78", "國一數學,李佳穎,85", "國一數學,陳柏宇,92"]).encode("utf-8-sig")
    filestore.put("uploads/sample_F02.csv", xls)
    ph_board = put_photo("P01", photo_board([("1-2 正負數加減", Y, 56), ("(-3) + (-5) = -8", W, 50),
                                             ("(-3) - (-5) = +2", W, 50), ("減負＝加正！", (255, 140, 140), 52)]))
    G = lambda gid, nm, kind, mem: {**S, "id": gid, "name": nm, "kind": kind, "members": mem, "created_by": "kai",
                                    "created_at": "2026-11-01T09:00:00", "archived": False, "pinned": ""}
    sch["groups"] += [G("GS1", "（範例）國一教學組", "group", ["liu", "ru", "kai", "zhen"]),
                      G("GS2", "（範例）鎮星・聯絡", "teacher", ["liu", "ru", "kai", "zhen"]),
                      G("GS3", "（範例）高中數學組", "group", ["liu", "ru", "kai", "ming", "zhen"])]
    sch["groups"][-3]["pinned"] = "MS10"

    def M(i, gid, uid, ts, text="", **kw):
        return {**S, "id": f"MS{i}", "group_id": gid, "user_id": uid, "ts": f"2026-11-{ts}", "text": text, **kw}
    sch["messages"] += [
        M(10, "GS1", "kai", "09T20:00:00", "📌 國一第 2 次段考範圍：1-1～2-2，講義 H002 這週會上傳"),
        M(11, "GS1", "zhen", "09T21:10:00", "今天國一的板書，正負數加減這樣講學生比較懂"),
        M(12, "GS1", "zhen", "09T21:10:30", "（照片）", photo=ph_board),
        M(13, "GS1", "liu", "09T21:30:00", "很清楚👍 這張可以放進教學筆記"),
        M(14, "GS1", "kai", "10T10:05:00", "📚 國一第 1 次段考講義已派到各位的「備課模組」，請到那邊查看，不再另外傳檔"),
        M(15, "GS1", "kai", "10T10:06:00", "有問題請直接用「講義回報」，比較好追蹤"),
        M(16, "GS1", "zhen", "10T12:20:00", "收到！"),
        M(20, "GS2", "kai", "10T18:00:00", "鎮星老師，12/04 高一那堂找明星代課，已經跟補習班說了"),
        M(21, "GS2", "zhen", "10T18:15:00", "謝謝主任🙏 進度我會寫在課後日誌"),
        M(22, "GS2", "zhen", "11T20:40:00", "（檔案）國一成績_第一次段考.csv", file="uploads/sample_F02.csv",
          file_name="國一成績_第一次段考.csv", file_size=len(xls)),
        M(23, "GS2", "zhen", "11T20:41:00", "這是國一第一次段考成績，再麻煩確認"),
        M(24, "GS2", "ru", "11T21:00:00", "OK，平均比上學期高 5 分，辛苦了"),
        M(30, "GS3", "ming", "08T22:00:00", "高三模考卷第 12 題答案好像有爭議，大家看一下"),
        M(31, "GS3", "ming", "08T22:00:30", "（照片）", photo=ph_r1),
        M(32, "GS3", "kai", "08T22:30:00", "我明天跟題庫組確認"),
    ]
    sch.setdefault("group_notes", [])
    sch["group_notes"] += [
        {**S, "id": "GNS1", "group_id": "GS1", "user_id": "kai", "ts": "2026-11-01T09:30:00", "title": "國一組上課須知",
         "text": "1. 上課前 10 分鐘到班\n2. 每堂課後寫課後日誌\n3. 講義一律從備課模組下載最新版", "photo": ""},
        {**S, "id": "GNS2", "group_id": "GS1", "user_id": "liu", "ts": "2026-11-03T12:00:00", "title": "段考日期",
         "text": "第 1 次：10/14\n第 2 次：12/01\n第 3 次：01/12", "photo": ""},
        {**S, "id": "GNS3", "group_id": "GS2", "user_id": "kai", "ts": "2026-11-02T18:00:00", "title": "（範例）補習班聯絡窗口",
         "text": "王主任 0900-000-000（課務）\n櫃台 02-0000-0000", "photo": ""},
    ]
    sch["lesson_logs"] += sample_logs(sch)
    sch["lesson_logs"] += [
        {**S, "id": "C003|2026-11-09", "class_id": "C003", "date": "2026-11-09", "teacher_id": "zhen", "absent": [],
         "section": "國一上/2/4", "progress": "（範例）2-4 指數律，例題 1～6", "homework": "習作 p.12 全", "preview": "1-3 絕對值",
         "situation": "多數學生跟得上，負負得正還要再練", "ts": "2026-11-09T21:00:00", "updated_by": "zhen"},
    ]
    for uid, title, body, page in [
        ("zhen", "代課申請已核准", "（範例）12/04 高一數學 找 明星 老師代課", "🔁 調課代課"),
        ("ming", "您被指派代課", "（範例）12/04 19:00–21:00 高一數學（鎮星的課）", "📅 我的課表與薪資"),
        ("kai", "新的調課申請待審核", "（範例）明星｜12/05 高三數學 → 12/06 13:30–16:30", "🔁 調課代課"),
        ("kai", "新的講義回報待審核", "（範例）國一講義 第 3 頁：答案錯誤", "📮 講義回報"),
        ("liu", "新的講義回報待審核", "（範例）國一講義 第 3 頁：答案錯誤", "📮 講義回報"),
    ]:
        sch["notifs"].append({**S, "id": f"NS-{uid}-{len(sch['notifs'])}", "user_id": uid, "ts": "2026-11-11T10:00:00",
                              "title": title, "body": body, "page": page, "read": False})
    # 每類只留一個範例（2026-11-11 使用者要求）
    # 每個班留最近一篇日誌；審核類各留一筆「待審」可以操作
    last_log = {}
    for x in sorted((x for x in sch["lesson_logs"] if x.get("sample")), key=lambda x: x["date"]):
        last_log[x["class_id"]] = x["id"]
    KEEP = {"changes": {"XS01", "XS03"}, "reports": {"RS01", "RS02"}, "notes": {"TS01", "TS03", "TS04"}, "group_notes": {"GNS1"},
            "groups": {"GS1", "GS2", "GS3"}, "lesson_logs": set(last_log.values()) | {"C003|2026-11-09"}}
    for k, ids in KEEP.items():
        sch[k] = [x for x in sch.get(k, []) if not x.get("sample") or x["id"] in ids]
    # 通知：每個帳號各一則（每種身分登入都看得到示範）
    sch["notifs"] = [x for x in sch["notifs"] if not x.get("sample")]
    NOTE = {"liu": ("新的講義回報待審核", "（範例）國一講義 第 2 頁：錯字", "📮 講義回報"),
            "ru": ("新的調課申請待審核", "（範例）明星｜12/05 高三數學 → 12/06 13:30–16:30", "🔁 調課代課"),
            "kai": ("新的代課申請待審核", "（範例）鎮星｜12/04 高一數學 找明星老師代課", "🔁 調課代課"),
            "ming": ("您被指派代課", "（範例）12/04 19:00–21:00 正典｜高一數學（鎮星的課）", "📅 我的課表與薪資"),
            "zhen": ("代課申請已核准", "（範例）12/04 高一數學 找明星老師代課", "🔁 調課代課"),
            "admin": ("忘記密碼申請", "（範例）曉星（示範）申請重設密碼", "🔐 系統管理（權限）")}
    for u in [x["user_id"] for x in store.load_users()["users"]]:
        t, b, pg = NOTE.get(u, ("補習班停課", "（範例）上陞｜11/23～11/29｜段考週", "📅 我的課表與薪資"))
        sch["notifs"].append({**S, "id": f"NS-{u}", "user_id": u, "ts": "2026-11-11T10:00:00",
                              "title": t, "body": b, "page": pg, "read": False})
    store.save_school(sch)
    print("已加入範例（每類一個）：調課代課、講義回報、教學筆記、群組（含對話）、記事本、課後日誌、通知、停課週、進度預排各 1")


if __name__ == "__main__":
    main("--remove" in sys.argv)
