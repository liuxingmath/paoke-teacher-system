"""角色與權限。

有效權限 = 角色預設權限，再套用系統管理員對個人做的覆寫（勾選／取消）。
所有頁面與資料讀寫都先經過 has()；介面只是不顯示，真正的檢查在這裡。
"""
from __future__ import annotations

# 權限代碼 → 說明（順序即權限設定頁的顯示順序）
PERMS: dict[str, str] = {
    "schedule_own": "查看自己的課表與薪資預估",
    "schedule_all": "查看所有教師課表",
    "schedule_edit": "排課（新增／修改／刪除班級）",
    "salary_all": "查看所有教師薪資",
    "roster_own": "管理自己班級的學生名單與成績",
    "roster_all": "管理所有班級的學生名單與成績",
    "prep_view": "查看備課內容（依授課範圍與開放時間）",
    "prep_all": "備課不受授課範圍與開放時間限制",
    "prep_manage": "管理備課影片與講義",
    "scope_assign": "指派教師授課範圍",
    "calendar_edit": "設定學期、段考日期與國定假日",
    "qbank": "使用題庫系統",
    "school_db": "補習班資料庫（新增／編輯補習班、年級與學生名單）",
    "qbank_admin": "題庫上傳建檔（管理員）",
    "chat_admin": "聯絡平台：建立群組、決定成員、置頂公告",
    "teacher_admin": "教師名單與代課調度（看全體排課、找代課、編輯教師資料）",
    "dashboard_view": "效益儀表板",
    "data_import": "批次匯入資料（教師、補習班、班級、學生）",
    "report_review": "審核講義錯誤回報並發布勘誤",
    "handout_edit": "講義編輯負責人（接收已確認的勘誤、標記已修正）",
    "perm_admin": "系統管理：調整帳號角色與個人權限",
}

ACADEMIC = ["schedule_own", "schedule_all", "schedule_edit", "roster_own", "roster_all",
            "prep_view", "prep_all", "prep_manage", "scope_assign", "calendar_edit", "qbank"]

# 角色 → 預設權限。分工未定，先依使用者描述設定，之後由系統管理員逐人調整。
ROLES: dict[str, dict] = {
    "owner":    {"label": "老闆", "perms": list(PERMS)},
    "ceo":      {"label": "執行長", "perms": [p for p in PERMS if p != "perm_admin"]},
    "academic": {"label": "教務長", "perms": ACADEMIC + ["school_db", "chat_admin", "report_review", "handout_edit", "teacher_admin",
                                                   "dashboard_view"]},
    "teacher":  {"label": "跑課教師", "perms": ["schedule_own", "roster_own", "prep_view", "qbank"]},
    "sysadmin": {"label": "系統管理員", "perms": ["perm_admin", "school_db", "qbank_admin", "data_import"]},
}

GRADES = ["國一", "國二", "國三", "高一", "高二", "高三"]


def effective(user: dict) -> set[str]:
    base = set(ROLES.get(user.get("role"), {"perms": []})["perms"])
    for p, on in (user.get("overrides") or {}).items():
        if p in PERMS:
            (base.add if on else base.discard)(p)
    return base


def has(user: dict, perm: str) -> bool:
    return perm in effective(user)


def role_label(role: str) -> str:
    return ROLES.get(role, {"label": role})["label"]


class Denied(Exception):
    pass


def require(user: dict, perm: str) -> None:
    if not has(user, perm):
        raise Denied(f"沒有權限：{PERMS.get(perm, perm)}")
