"""示範資料（帳號、補習班、班級、學生、假日、備課單元）。

資料庫（data/system.sqlite）第一次建立時會自動載入這些資料（若沒有舊的 JSON 檔可匯入）。
執行：python seed.py --reset  → 清空資料庫並載入示範資料（會清掉已輸入的成績等，請先備份 data/system.sqlite）
所有人名以外的補習班、學生、備課單元都是虛構的示意資料。
示範帳號沿用舊格式密碼雜湊，第一次登入成功時會自動升級成 PBKDF2。
"""
from __future__ import annotations
import hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

DEMO_PASSWORD = "1234"  # 示範用，正式使用前請由系統管理員逐一重設


def pw_hash(salt: str, password: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


def _user(uid, name, role, grades, salt):
    return {"user_id": uid, "name": name, "role": role, "grades": grades, "overrides": {},
            "salt": salt, "password_hash": pw_hash(salt, DEMO_PASSWORD), "active": True}


USERS = {"users": [
    _user("liu", "劉星", "owner", [], "t1"),
    _user("ru", "儒星", "ceo", [], "t2"),
    _user("kai", "凱星", "academic", [], "t3"),
    _user("ming", "明星", "teacher", ["高二", "高三"], "t4"),
    _user("zhen", "鎮星", "teacher", ["國一", "高一"], "t5"),
    _user("admin", "系統管理員", "sysadmin", [], "t6"),
    # 以下為代課調度示範用的虛構教師
    _user("chen", "晨星（示範）", "teacher", ["國二", "國三"], "t7"),
    _user("yun", "雲星（示範）", "teacher", ["國一", "國二"], "t8"),
    _user("xiao", "曉星（示範）", "teacher", ["國二", "高一"], "t9"),
]}

# 教師資料：等級（未指定則依最高帶班人數）、帶班經歷、地區、可上課時段、是否接代課
PROFILES = {
    "ming": {"max_size": 60, "region": "台北", "can_sub": True,
             "slots": [{"weekday": 2, "start": "18:00", "end": "22:00"}, {"weekday": 3, "start": "18:00", "end": "22:00"}]},
    "zhen": {"max_size": 30, "region": "新北", "can_sub": True,
             "slots": [{"weekday": 1, "start": "18:00", "end": "22:00"}, {"weekday": 2, "start": "18:00", "end": "21:00"}]},
    "chen": {"max_size": 120, "region": "台中", "can_sub": True, "slots": [{"weekday": 2, "start": "13:00", "end": "22:00"}]},
    "yun": {"max_size": 40, "region": "新北", "can_sub": True, "slots": [{"weekday": 2, "start": "18:00", "end": "22:00"}]},
    "xiao": {"max_size": 45, "region": "台北", "can_sub": True, "slots": [{"weekday": 0, "start": "18:00", "end": "22:00"}]},
}
for _u in USERS["users"]:
    if _u["user_id"] in PROFILES:
        _u["profile"] = PROFILES[_u["user_id"]]

# 國定假日：依《紀念日及節日實施條例》與補假規則推算，尚未與人事行政總處公告的行事曆逐日核對。
HOLIDAYS = [
    {"date": "2026-09-25", "name": "中秋節"},
    {"date": "2026-09-28", "name": "教師節"},
    {"date": "2026-10-09", "name": "國慶日補假"},
    {"date": "2026-10-10", "name": "國慶日"},
    {"date": "2026-10-25", "name": "臺灣光復節"},
    {"date": "2026-10-26", "name": "臺灣光復節補假"},
    {"date": "2026-12-25", "name": "行憲紀念日"},
    {"date": "2027-01-01", "name": "元旦"},
]


def _students(school_id, grade, start, names):
    return [{"id": f"{school_id}S{start + i:03d}", "grade": grade, "name": n, "school": s, "note": ""}
            for i, (n, s) in enumerate(names)]


ASSESS = ["第一次段考", "第二次段考", "第三次段考"]

# 補習班資料庫（名稱為真實合作補習班；地址、聯絡人待填，學生為虛構示意）。學生名單以「補習班 × 年級」為單位，班級名單由此帶出。
CRAM_SCHOOLS = [
    {"id": "K001", "name": "正典", "status": "合作中", "address": "（待填）", "phone": "",
     "contact": "李主任", "contact_phone": "", "start_date": "2025-09-01",
     "site_notes": "", "notes": "", "grades": ["高一", "高二", "高三"],
     "students": _students("K001", "高二", 1, [("王小明", "成功高中"), ("李佳穎", "中山女高"), ("陳柏宇", "建國中學"),
                                              ("林雨晴", "北一女中"), ("張家豪", "成功高中")])
                 + _students("K001", "高一", 6, [("江承翰", "建國中學"), ("曾郁婷", "北一女中"), ("潘家銘", "成功高中"),
                                                ("范芷瑄", "中山女高")])},
    {"id": "K002", "name": "萬勝", "status": "合作中", "address": "（待填）", "phone": "",
     "contact": "高主任", "contact_phone": "", "start_date": "2026-02-01",
     "site_notes": "", "notes": "", "grades": ["高一", "高二", "高三"],
     "students": _students("K002", "高三", 1, [("黃子軒", "師大附中"), ("吳欣怡", "景美女中"), ("劉冠廷", "松山高中"),
                                              ("蔡宜蓁", "中正高中")])},
    {"id": "K003", "name": "上陞", "status": "合作中", "address": "（待填）", "phone": "",
     "contact": "曹媽", "contact_phone": "", "start_date": "2026-09-01",
     "site_notes": "", "notes": "", "grades": ["國一", "國二"],
     "students": _students("K003", "國一", 1, [("鄭宇翔", "大安國中"), ("許詩涵", "仁愛國中"), ("謝承恩", "大安國中"),
                                              ("周品妤", "金華國中"), ("楊子晴", "仁愛國中"), ("賴俊宏", "金華國中")])},
    {"id": "K004", "name": "華薪", "status": "合作中", "address": "（待填）", "phone": "", "contact": "", "contact_phone": "",
     "start_date": "2026-09-01", "site_notes": "", "notes": "", "grades": ["高一", "高二", "高三"], "students": []},
    {"id": "K005", "name": "大成", "status": "合作中", "address": "（待填）", "phone": "", "contact": "", "contact_phone": "",
     "start_date": "2026-09-01", "site_notes": "", "notes": "", "grades": ["國一", "國二", "國三"], "students": []},
]

CLASSES = [
    {"id": "C001", "teacher_id": "ming", "school_id": "K001", "grade": "高二", "subject": "數學",
     "weekday": 1, "start": "19:00", "end": "21:00", "pay_per_session": 1800, "assessments": list(ASSESS),
     "scores": {"K001S001": {"第一次段考": 78}, "K001S002": {"第一次段考": 85}, "K001S003": {"第一次段考": 92}}},
    {"id": "C002", "teacher_id": "ming", "school_id": "K002", "grade": "高三", "subject": "數學",
     "weekday": 5, "start": "13:30", "end": "16:30", "pay_per_session": 2400, "assessments": list(ASSESS), "scores": {}},
    {"id": "C003", "teacher_id": "zhen", "school_id": "K003", "grade": "國一", "subject": "數學",
     "weekday": 0, "start": "18:30", "end": "20:30", "pay_per_session": 1500, "assessments": list(ASSESS),
     "scores": {"K003S001": {"第一次段考": 88}, "K003S002": {"第一次段考": 95}}},
    {"id": "C004", "teacher_id": "zhen", "school_id": "K001", "grade": "高一", "subject": "數學",
     "weekday": 4, "start": "19:00", "end": "21:00", "pay_per_session": 1800, "assessments": list(ASSESS), "scores": {}},
    {"id": "C005", "teacher_id": "chen", "school_id": "K003", "grade": "國二", "subject": "數學", "size": 40,
     "weekday": 2, "start": "19:00", "end": "21:00", "pay_per_session": 1800, "assessments": list(ASSESS), "scores": {}},
]

# 調課代課示意：一筆已核准的補課、一筆待審核的代課
CHANGES = [
    {"id": "X001", "class_id": "C003", "date": "2026-09-28", "type": "調課", "new_date": "2026-10-03",
     "new_start": "10:00", "new_end": "12:00", "substitute_id": "", "pay": 0, "reason": "教師節停課補課",
     "status": "approved", "created_by": "zhen", "created_at": "2026-09-20", "reviewed_by": "kai"},
    {"id": "X002", "class_id": "C004", "date": "2026-11-27", "type": "代課", "new_date": "", "new_start": "", "new_end": "",
     "substitute_id": "kai", "pay": 1800, "reason": "家中有事", "status": "pending", "created_by": "zhen",
     "created_at": "2026-11-10", "reviewed_by": ""},
]

# 備課單元：示意內容（以數學為例），影片尚未上傳
UNITS = {
    "國一": [["整數的運算", "分數的運算"], ["指數律與科學記號", "一元一次式"], ["一元一次方程式", "應用問題"]],
    "國二": [["乘法公式", "多項式的運算"], ["二次方根", "畢氏定理"], ["因式分解", "一元二次方程式"]],
    "國三": [["比例線段", "相似形"], ["圓的性質", "圓與直線"], ["幾何證明", "三角形的心"]],
    "高一": [["實數與絕對值", "指數與根式"], ["直線方程式", "圓與直線"], ["多項式函數", "多項式不等式"]],
    "高二": [["三角比與單位圓", "正弦餘弦定理"], ["三角函數圖形", "和角公式"], ["平面向量", "向量內積"]],
    "高三": [["數列與極限", "函數的極限"], ["導數與微分", "微分的應用"], ["定積分", "積分的應用"]],
}


def _prep():
    videos, handouts, n, h = [], [], 0, 0
    for g, segs in UNITS.items():
        for si, units in enumerate(segs, start=1):
            for u in units:
                n += 1
                videos.append({"id": f"V{n:03d}", "grade": g, "segment": si, "subject": "數學", "unit": u,
                               "title": f"{g}數學｜{u} 備課說明", "video_url": "", "minutes": 20,
                               "note": "示意資料，影片待上傳"})
            h += 1
            handouts.append({"id": f"H{h:03d}", "grade": g, "segment": si, "subject": "數學",
                             "title": f"{g}數學 第{si}次段考範圍講義", "status": "待建檔", "file": ""})
    return videos, handouts


def school():
    videos, handouts = _prep()
    return {
        "semester": {"name": "115 學年度第一學期", "start": "2026-09-01", "end": "2027-01-20",
                     "exams": [{"no": 1, "date": "2026-10-15"}, {"no": 2, "date": "2026-12-03"},
                               {"no": 3, "date": "2027-01-19"}],
                     "release_offset_days": 14},
        "holidays": HOLIDAYS,
        "subjects": ["數學", "英文", "國文", "自然", "物理", "化學", "生物", "社會"],
        "cram_schools": CRAM_SCHOOLS,
        "classes": CLASSES,
        "changes": CHANGES,
        "videos": videos,
        "handouts": handouts,
    }


if __name__ == "__main__":
    if "--reset" not in sys.argv:
        print("用法：python seed.py --reset（清空資料庫並載入示範資料）")
        sys.exit(1)
    import store
    store.reset_from_seed()
    print("已重設為示範資料：", store.DB)
