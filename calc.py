"""日期、薪資與備課開放時間的計算（純函式，不碰介面）。

薪資口徑：
- 一個班級每週固定一個上課日；學期起訖之間每遇到該星期幾就是一堂。
- 已核准的異動依序套用：
  1. 調課（含補課）：該堂移到新日期／時段，照常計薪（原日期是國定假日也可以補課）。
  2. 國定假日：當天停課，不計薪；補假、彈性放假照常上課。
  3. 停課：不計薪。
  4. 代課：該堂薪資改算給代課教師（代課鐘點可另訂），原教師記為「代出」。
- 待審核或被駁回的申請不影響薪資。
- 月份依「實際上課日期」歸屬（調課到下個月就算下個月）。

備課開放口徑（DEC-002）：
- 第 1 次段考範圍：學期開始即開放。
- 第 k 次段考範圍（k≥2）：第 k-1 次段考日期往前推 N 天開放（N 預設 14，可設定）。
"""
from __future__ import annotations
from datetime import date, datetime, timedelta

WEEKDAYS = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
TIMES = [f"{h:02d}:{m:02d}" for h in range(8, 23) for m in (0, 30)]


# 派課時段：平日只有晚上（5 段），週末早／午／晚（6 段），共 11 段。實際時間由各補習班在資料庫設定。
PERIODS = ["早", "午", "晚"]
SLOTS = [(wd, "晚") for wd in range(5)] + [(wd, p) for wd in (5, 6) for p in PERIODS]
DEFAULT_SLOT_TIME = {"早": ("09:00", "12:00"), "午": ("13:30", "16:30"), "晚": ("19:00", "21:00")}


def slot_key(wd: int, period: str) -> str:
    return f"{wd}|{period}"


def slot_label(wd: int, period: str) -> str:
    return f"{WEEKDAYS[wd]}{period}"


def slot_time(school: dict | None, wd: int, period: str) -> tuple[str, str]:
    t = ((school or {}).get("slot_times") or {}).get(slot_key(wd, period))
    return tuple(t) if t else DEFAULT_SLOT_TIME[period]


def d(s: str) -> date:
    return date.fromisoformat(s)


def holiday_map(holidays: list[dict]) -> dict[date, str]:
    """會停課的國定假日。補習班只停「當天」，補假、彈性放假照常上課（2026-11-11 使用者確認）。"""
    return {d(h["date"]): h["name"] for h in holidays if "補假" not in h["name"] and "彈性" not in h["name"]}


def session_dates(cls: dict, sem: dict) -> list[date]:
    start, end = d(sem["start"]), d(sem["end"])
    first = start + timedelta(days=(cls["weekday"] - start.weekday()) % 7)
    out, cur = [], first
    while cur <= end:
        out.append(cur)
        cur += timedelta(days=7)
    return out


def closure_of(school: dict | None, x: date) -> str | None:
    """補習班停課週：x 落在某段停課期間內就回傳原因。"""
    for c in (school or {}).get("closures", []):
        if d(c["start"]) <= x <= d(c["end"]):
            return c.get("reason") or "補習班停課"
    return None


def events(classes: list[dict], sem: dict, holidays: list[dict], changes: list[dict],
           schools: list[dict] | None = None) -> list[dict]:
    """所有班級每一堂的實際狀況（已套用核准的調課、補習班停課週、停課、代課）。"""
    hm = holiday_map(holidays)
    kby = {k["id"]: k for k in (schools or [])}
    ch = {(c["class_id"], c["date"]): c for c in changes if c.get("status") == "approved"}
    out = []
    for cls in classes:
        for x in session_dates(cls, sem):
            e = {"class_id": cls["id"], "orig_date": x, "date": x, "start": cls["start"], "end": cls["end"],
                 "teacher_id": cls["teacher_id"], "orig_teacher": cls["teacher_id"],
                 "pay": int(cls["pay_per_session"]), "off": False, "kind": "正常", "note": ""}
            c = ch.get((cls["id"], x.isoformat()))
            if c and c["type"] == "調課":
                e.update(date=d(c["new_date"]), start=c["new_start"], end=c["new_end"], kind="調課",
                         note=f"原 {x:%m/%d}" + (f"（{hm[x]}補課）" if x in hm else ""))
            elif x in hm:
                e.update(off=True, kind="國定假日", note=hm[x])
            elif why := closure_of(kby.get(cls.get("school_id")), x):
                e.update(off=True, kind="補習班停課", note=why)
            elif c and c["type"] == "停課":
                e.update(off=True, kind="停課", note=c.get("reason", ""))
            elif c and c["type"] == "代課":
                e.update(teacher_id=c["substitute_id"], kind="代課", pay=int(cls["pay_per_session"]))  # 代課鐘點固定跟著這堂課
            out.append(e)
    return out


def sessions(cls: dict, sem: dict, holidays: list[dict], changes: list[dict] | None = None) -> list[dict]:
    return [e for e in events([cls], sem, holidays, changes or [])]


def teacher_events(teacher_id: str, evs: list[dict]) -> list[dict]:
    """與某位教師有關的堂次：自己上的、別人幫他代的。"""
    return [e for e in evs if e["teacher_id"] == teacher_id or e["orig_teacher"] == teacher_id]


def teacher_month_rows(teacher_id: str, evs: list[dict]) -> list[dict]:
    """依月份 × 班級彙總某位教師的堂數與薪資。"""
    agg: dict[tuple, dict] = {}
    for e in teacher_events(teacher_id, evs):
        k = (e["date"].strftime("%Y-%m"), e["class_id"])
        r = agg.setdefault(k, {"month": k[0], "class_id": k[1], "scheduled": 0, "off": 0, "sub_out": 0,
                               "sub_in": 0, "paid": 0, "amount": 0, "notes": []})
        mine = e["teacher_id"] == teacher_id
        if mine:
            r["scheduled"] += 1
        if e["off"]:
            r["off"] += 1
            r["notes"].append(f"{e['date']:%m/%d} {e['kind']}{'：' + e['note'] if e['note'] else ''}")
        elif mine:
            r["paid"] += 1
            r["amount"] += e["pay"]
            if e["kind"] == "代課":
                r["sub_in"] += 1
                r["notes"].append(f"{e['date']:%m/%d} 代課")
            elif e["kind"] == "調課":
                r["notes"].append(f"{e['date']:%m/%d} 調課（{e['note']}）")
        else:
            r["sub_out"] += 1
            r["notes"].append(f"{e['date']:%m/%d} 由他人代課")
    rows = sorted(agg.values(), key=lambda r: (r["month"], r["class_id"]))
    for r in rows:
        r["notes"] = "、".join(r["notes"])
    return rows


def conflicts(teacher_id: str, day: date, start: str, end: str, evs: list[dict],
              skip: tuple | None = None) -> list[dict]:
    """某教師在某日某時段是否已有課（skip=(class_id, orig_date) 排除正在異動的那一堂）。"""
    return [e for e in evs if e["teacher_id"] == teacher_id and e["date"] == day and not e["off"]
            and (e["class_id"], e["orig_date"]) != skip and not (end <= e["start"] or start >= e["end"])]


# ---------------- 教師資料、等級、可上課時段（之後 App 的 API 直接沿用） ----------------
LEVELS = [(100, "S｜大班講師（100 人以上）"), (50, "A｜50 人以上"), (20, "B｜20 人以上"), (0, "C｜20 人以下")]


def class_size(cls: dict, roster_count: int) -> int:
    """班級人數：排課時填的人數（團課可能未逐一建檔）與名單人數取大者。"""
    return max(int(cls.get("size") or 0), roster_count)


def max_size(profile: dict, sizes_now: list[int]) -> int:
    """最高帶班人數：教師資料中填的經歷，與目前帶的班取大者。"""
    return max([int(profile.get("max_size") or 0)] + sizes_now)


def level_of(profile: dict, max_n: int) -> str:
    if profile.get("level"):  # 幹部手動指定
        return profile["level"]
    return next(label for th, label in LEVELS if max_n >= th)


def in_slots(profile: dict, day: date, start: str, end: str) -> bool:
    """是否落在教師自己呈報的可上課時段內。"""
    per = "早" if start < "12:00" else ("午" if start < "17:00" else "晚")
    return any(s["weekday"] == day.weekday() and (s["period"] == per if s.get("period") else s["start"] <= start and end <= s["end"])
               for s in profile.get("slots") or [])


def sub_status(teacher_id: str, profile: dict, day: date, start: str, end: str, evs: list[dict],
               skip: tuple | None = None) -> tuple[str, list[dict]]:
    """代課可行性：
    ok      有空，且在呈報的可上課時段內
    ask     沒有團隊課程，但不在呈報時段（或沒有呈報）→ 可詢問
    busy    該時段已有團隊課程
    no      本人設定不接代課
    """
    clash = conflicts(teacher_id, day, start, end, evs, skip=skip)
    if clash:
        return "busy", clash
    if profile.get("can_sub") is False:
        return "no", []
    return ("ok" if in_slots(profile, day, start, end) else "ask"), []


# ---------------- 行事曆訂閱（iCalendar .ics） ----------------
def _ics_text(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """iCalendar 每行不超過 75 bytes，超過以「換行＋空白」接續。"""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > 74:
            out.append(cur.decode("utf-8"))
            cur = b" " + b
        else:
            cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n".join(out)


def ics_for(teacher_id: str, evs: list[dict], describe) -> str:
    """產生某教師的課表行事曆。describe(event) 回傳 (標題, 地點, 說明)。
    包含：自己上的課（含代別人的課、調課後的新時間）；不含：停課、被別人代走的堂次。"""
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//teacher-system//ZH-TW", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:跑課課表", "X-WR-TIMEZONE:Asia/Taipei",
             "BEGIN:VTIMEZONE", "TZID:Asia/Taipei", "BEGIN:STANDARD", "DTSTART:19700101T000000",
             "TZOFFSETFROM:+0800", "TZOFFSETTO:+0800", "TZNAME:CST", "END:STANDARD", "END:VTIMEZONE"]
    for e in sorted(evs, key=lambda e: (e["date"], e["start"])):
        if e["teacher_id"] != teacher_id or e["off"]:
            continue
        title, where, desc = describe(e)
        d = e["date"].strftime("%Y%m%d")
        lines += ["BEGIN:VEVENT", f"UID:{e['class_id']}-{e['orig_date']:%Y%m%d}@teacher-system", f"DTSTAMP:{stamp}",
                  f"DTSTART;TZID=Asia/Taipei:{d}T{e['start'].replace(':', '')}00",
                  f"DTEND;TZID=Asia/Taipei:{d}T{e['end'].replace(':', '')}00",
                  _fold(f"SUMMARY:{_ics_text(title)}"), _fold(f"LOCATION:{_ics_text(where)}"),
                  _fold(f"DESCRIPTION:{_ics_text(desc)}"),
                  "BEGIN:VALARM", "TRIGGER:-PT60M", "ACTION:DISPLAY", "DESCRIPTION:一小時後上課", "END:VALARM",
                  "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def segment_windows(sem: dict) -> list[dict]:
    """三次段考範圍各自的開放日。"""
    exams = sorted(sem["exams"], key=lambda e: e["no"])
    offset = int(sem.get("release_offset_days", 14))
    out = []
    for i, e in enumerate(exams):
        opens = d(sem["start"]) if i == 0 else d(exams[i - 1]["date"]) - timedelta(days=offset)
        out.append({"no": e["no"], "exam_date": d(e["date"]), "opens": opens})
    return out


def open_segments(sem: dict, today: date) -> set[int]:
    return {w["no"] for w in segment_windows(sem) if today >= w["opens"]}
