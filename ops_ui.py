"""營運頁面：🧾 薪資確認、📜 操作紀錄、📊 儀表板、📥 資料匯入。"""
from __future__ import annotations
import datetime, io
from types import SimpleNamespace

import pandas as pd
import streamlit as st

import audit
import calc
import security
import services
import store
from perms import GRADES, ROLES, has, role_label

PAY_DAY_HINT = "發薪約每月 10～15 日；請在每月 10 日前確認上個月的堂數。"


# ================= 🧾 薪資確認 =================
def _months(sch: dict, today: datetime.date) -> list[str]:
    s, e = calc.d(sch["semester"]["start"]), min(calc.d(sch["semester"]["end"]), today)
    out, y, m = [], s.year, s.month
    while (y, m) <= (e.year, e.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y + (m == 12), m % 12 + 1)
    return out[::-1]


def _summary_table(sm: dict):
    if not sm["lines"]:
        st.caption("這個月沒有課。")
        return
    st.dataframe(pd.DataFrame([{"班級": x["class"], "計薪堂數": x["paid"], "停課": x["off"], "代入": x["sub_in"],
                                "代出": x["sub_out"], "金額": x["amount"], "備註": x["notes"]} for x in sm["lines"]]),
                 hide_index=True, width="stretch")


def page_payroll(h: SimpleNamespace) -> None:
    st.title("薪資確認")
    st.caption(PAY_DAY_HINT + "　金額為依課表推算的預估，實際以團隊發放為準。")
    me, sch = h.me, h.sch
    reviewer = has(me, "salary_all")
    tabs = st.tabs(["我的確認"] + (["審核"] if reviewer else []))
    with tabs[0]:
        if not has(me, "schedule_own"):
            st.caption("您沒有排課，不需確認。")
        else:
            months = _months(sch, h.today)
            m = st.selectbox("月份", months, key="pay_m")
            sm = services.month_summary(sch, me["user_id"], m)
            rec = services.payroll_record(sch, me["user_id"], m)
            c = st.columns(4)
            c[0].metric("計薪堂數", sm["paid"]); c[1].metric("停課", sm["off"])
            c[2].metric("代課（入／出）", f"{sm['sub_in']}／{sm['sub_out']}"); c[3].metric("預估金額", f"NT$ {sm['amount']:,}")
            _summary_table(sm)
            st.markdown(f"**狀態：{rec['status']}**")
            if rec.get("issue"):
                st.caption(f"我反映的問題：{rec['issue']}")
            if rec.get("review_note"):
                st.caption(f"審核說明（{h.name(rec.get('reviewer', ''))}）：{rec['review_note']}")
            if not services.month_closed(m, h.today):
                st.info("這個月的課還沒全部上完，下個月 1 日起才能確認。")
            elif rec["status"] in ("未確認", "有問題"):
                c1, c2 = st.columns(2)
                if c1.button("✅ 確認無誤", type="primary", width="stretch", key=f"pay_ok_{m}"):
                    rec.update(status="老師已確認", confirmed_at=datetime.datetime.now().isoformat(timespec="seconds"),
                               snapshot={"paid": sm["paid"], "amount": sm["amount"]}, issue="")
                    services.upsert_payroll(sch, rec); store.save_school(sch); st.rerun()
                with c2.expander("⚠️ 有問題"):
                    txt = st.text_area("請說明哪一堂、哪裡有問題", key=f"pay_issue_{m}")
                    if st.button("送出問題", key=f"pay_issue_go_{m}", disabled=not txt.strip()):
                        rec.update(status="有問題", issue=txt.strip()[:1000],
                                   issued_at=datetime.datetime.now().isoformat(timespec="seconds"))
                        services.upsert_payroll(sch, rec)
                        revs = [u["user_id"] for u in h.users if u.get("active", True) and has(u, "salary_all")]
                        h.notify(sch, revs, "薪資堂數有問題", f"{me['name']}｜{m}：{txt.strip()[:60]}", "🧾 薪資確認")
                        store.save_school(sch); st.rerun()
            elif rec["status"] == "老師已確認":
                st.success("已確認，等待審核。若發現問題請聯絡審核人員。")
    if reviewer:
        with tabs[1]:
            closed = [m for m in _months(sch, h.today) if services.month_closed(m, h.today)]
            if not closed:
                st.caption("目前沒有已結束的月份。")
                return
            m = st.selectbox("月份", closed, key="payr_m")
            ts = [u for u in h.users if u.get("active", True) and u["role"] != "sysadmin"]
            rows = []
            for u in ts:
                sm = services.month_summary(sch, u["user_id"], m)
                if not sm["lines"]:
                    continue
                rec = services.payroll_record(sch, u["user_id"], m)
                changed = rec.get("snapshot") and rec["snapshot"].get("amount") != sm["amount"]
                rows.append((u, sm, rec, changed))
            cnt = {s: sum(r[2]["status"] == s for r in rows) for s in services.PAY_STATUS}
            st.markdown("　".join(f"{k} **{v}**" for k, v in cnt.items()))
            st.dataframe(pd.DataFrame([{"教師": u["name"], "計薪堂數": sm["paid"], "預估金額": sm["amount"], "狀態": rec["status"],
                                        "老師反映": rec.get("issue", ""), "確認後資料有變動": "⚠️" if ch else ""}
                                       for u, sm, rec, ch in rows]), hide_index=True, width="stretch")
            for u, sm, rec, ch in rows:
                if rec["status"] == "審核通過":
                    continue
                with st.expander(f"{u['name']}｜{rec['status']}｜NT$ {sm['amount']:,}"):
                    _summary_table(sm)
                    if ch:
                        st.warning(f"老師確認時金額為 NT$ {rec['snapshot']['amount']:,}，之後課表有變動（現為 NT$ {sm['amount']:,}），建議退回重新確認。")
                    if rec.get("issue"):
                        st.error(f"老師反映：{rec['issue']}")
                    note = st.text_input("審核說明", key=f"payr_note_{u['user_id']}_{m}")
                    c1, c2 = st.columns(2)
                    if c1.button("審核通過", type="primary", key=f"payr_ok_{u['user_id']}_{m}",
                                 disabled=rec["status"] != "老師已確認" or bool(ch)):
                        rec.update(status="審核通過", reviewer=me["user_id"], review_note=note.strip(),
                                   reviewed_at=datetime.datetime.now().isoformat(timespec="seconds"))
                        services.upsert_payroll(sch, rec)
                        h.notify(sch, [u["user_id"]], "薪資堂數審核通過", f"{m}｜NT$ {sm['amount']:,}", "🧾 薪資確認")
                        store.save_school(sch); st.rerun()
                    if c2.button("回覆並請老師重新確認", key=f"payr_back_{u['user_id']}_{m}", disabled=not note.strip()):
                        rec.update(status="未確認", reviewer=me["user_id"], review_note=note.strip(), snapshot=None,
                                   reviewed_at=datetime.datetime.now().isoformat(timespec="seconds"))
                        services.upsert_payroll(sch, rec)
                        h.notify(sch, [u["user_id"]], "薪資確認：請重新確認", f"{m}｜{note.strip()[:60]}", "🧾 薪資確認")
                        store.save_school(sch); st.rerun()
                    if rec["status"] != "老師已確認":
                        st.caption("老師確認後才能審核通過。")


def pending_payroll(h: SimpleNamespace) -> list[str]:
    """已結束、但我還沒確認的月份（首頁提醒用）。"""
    if not has(h.me, "schedule_own"):
        return []
    out = []
    for m in _months(h.sch, h.today)[:3]:
        if services.month_closed(m, h.today) and services.month_summary(h.sch, h.me["user_id"], m)["lines"] \
                and services.payroll_record(h.sch, h.me["user_id"], m)["status"] in ("未確認",):
            out.append(m)
    return out


# ================= 📜 操作紀錄 =================
def page_audit(h: SimpleNamespace) -> None:
    st.title("操作紀錄")
    admin = has(h.me, "perm_admin")
    st.caption("所有人（含幹部）的登入、資料新增／修改／刪除、查看備課內容都會記錄，紀錄只新增、不可修改或刪除。"
               "此頁只有系統管理者可看；主管請看「📈 教師活動彙總」。")
    c = st.columns(4)
    who = h.me["user_id"]
    if admin:
        ids = [""] + [u["user_id"] for u in h.users]
        who = c[0].selectbox("人員", ids, format_func=lambda i: "全部" if not i else h.name(i), key="au_who")
    since = c[1].date_input("起", h.today - datetime.timedelta(days=30), key="au_s")
    until = c[2].date_input("迄", h.today, key="au_e")
    kw = c[3].text_input("關鍵字", key="au_kw", placeholder="例：成績、登入")
    rows = audit.query(actor=who or None, since=since.isoformat(), until=(until + datetime.timedelta(days=1)).isoformat(),
                       keyword=kw.strip(), limit=2000)
    df = pd.DataFrame([{"時間": r["ts"].replace("T", " "), "人員": h.name(r["actor"]), "動作": r["action"],
                        "對象": r["target"], "內容": r["detail"]} for r in rows])
    st.markdown(f"共 {len(df)} 筆（最多顯示 2000 筆）")
    st.dataframe(df, hide_index=True, width="stretch")
    if len(df):
        st.download_button("下載 CSV", df.to_csv(index=False).encode("utf-8-sig"), f"操作紀錄_{since}_{until}.csv", "text/csv")


# ================= 📊 儀表板 =================
def page_dashboard(h: SimpleNamespace) -> None:
    st.title("效益儀表板")
    sch = h.sch
    months = _months(sch, h.today)
    m = st.selectbox("月份", months, key="db_m")
    in_m = lambda ts: (ts or "").startswith(m)  # noqa: E731

    def days(a, b):
        try:
            return (datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds() / 86400
        except (TypeError, ValueError):
            return None

    reps = [r for r in sch.get("reports", []) if in_m(r["ts"])]
    pub = [days(r["ts"], r.get("reviewed_at")) for r in reps if r.get("reviewed_at")]
    fix = [days(r.get("reviewed_at"), r.get("fixed_at")) for r in reps if r.get("fixed_at")]
    avg = lambda xs: f"{sum(xs) / len(xs):.1f} 天" if xs else "—"  # noqa: E731
    st.subheader("講義回報")
    c = st.columns(4)
    c[0].metric("回報數", len(reps)); c[1].metric("已修正", sum(r["status"] == "已修正" for r in reps))
    c[2].metric("回報→發布 平均", avg([x for x in pub if x is not None]))
    c[3].metric("發布→修正 平均", avg([x for x in fix if x is not None]))

    chg = [x for x in sch.get("changes", []) if x["status"] == "approved" and x["date"].startswith(m)]
    st.subheader("課務調度")
    c = st.columns(4)
    c[0].metric("代課", sum(x["type"] == "代課" for x in chg))
    c[1].metric("其中由「找代課」指派", sum(x["type"] == "代課" and x.get("reason") == "幹部找代課指派" for x in chg))
    c[2].metric("調課／補課", sum(x["type"] == "調課" for x in chg))
    c[3].metric("停課", sum(x["type"] == "停課" for x in chg))

    st.subheader("溝通與知識")
    msgs = [x for x in sch.get("messages", []) if in_m(x["ts"])]
    c = st.columns(3)
    c[0].metric("訊息數", len(msgs)); c[1].metric("發言人數", len({x["user_id"] for x in msgs}))
    c[2].metric("新增教學筆記", sum(in_m(x["ts"]) for x in sch.get("notes", [])))

    st.subheader("薪資確認")
    pr = [p for p in sch.get("payroll", []) if p["month"] == m]
    c = st.columns(3)
    c[0].metric("老師已確認／審核通過", sum(p["status"] in ("老師已確認", "審核通過") for p in pr))
    c[1].metric("有問題", sum(p["status"] == "有問題" for p in pr))
    c[2].metric("10 日前完成確認", sum(bool(p.get("confirmed_at")) and p["confirmed_at"][:10] <= f"{_next(m)}-10" for p in pr))

    st.subheader("系統使用")
    y, mo = map(int, m.split("-"))
    logs = audit.query(since=f"{m}-01", until=f"{_next(m)}-01", limit=100000)
    logins = [r for r in logs if r["action"] == "登入"]
    c = st.columns(3)
    c[0].metric("登入次數", len(logins)); c[1].metric("登入人數", len({r["actor"] for r in logins}))
    c[2].metric("成績登記筆數", sum(r["action"] in ("新增成績", "修改成績") for r in logs))
    if logins:
        daily = pd.Series([r["ts"][:10] for r in logins]).value_counts().sort_index()
        st.bar_chart(daily, x_label="日期", y_label="登入次數")
    st.caption("數據來自系統紀錄，可作為每半年薪資檢討時的效益依據。")


def _next(m: str) -> str:
    y, mo = map(int, m.split("-"))
    return f"{y + (mo == 12)}-{mo % 12 + 1:02d}"


# ================= 📥 資料匯入 =================
TEMPLATES = {
    "教師": (["帳號", "姓名", "角色", "授課範圍", "手機", "地區", "初始密碼"],
             ["wang", "王老師", "跑課教師", "國一、國二", "0912-345-678", "台中", "Temp2026pw"]),
    "補習班": (["名稱", "狀態", "合作年級", "地址", "電話", "窗口", "窗口電話", "現場注意事項"],
              ["範例補習班", "合作中", "國一、國二", "台中市北區（示意）", "04-0000-0000", "李主任", "0900-000-000", "需換證入場"]),
    "班級": (["教師帳號", "補習班名稱", "年級", "科目", "星期", "開始", "結束", "每堂鐘點費", "班級人數"],
             ["wang", "範例補習班", "國一", "數學", "週三", "19:00", "21:00", "1800", "40"]),
    "學生": (["補習班名稱", "年級", "姓名", "就讀學校", "備註"],
             ["範例補習班", "國一", "範例學生", "範例國中", ""]),
}
ROLE_BY_LABEL = {v["label"]: k for k, v in ROLES.items()}


def _read_table(f) -> pd.DataFrame | None:
    raw = f.getvalue()
    try:
        if f.name.lower().endswith((".xlsx", ".xlsm")):
            return pd.read_excel(io.BytesIO(raw), dtype=str).fillna("")
        for enc in ("utf-8-sig", "cp950"):
            try:
                return pd.read_csv(io.BytesIO(raw), dtype=str, encoding=enc).fillna("")
            except UnicodeDecodeError:
                continue
    except Exception:
        return None
    return None


def _split(s: str) -> list[str]:
    return [x.strip() for x in str(s).replace(",", "、").replace("，", "、").split("、") if x.strip()]


def validate_rows(kind: str, df: pd.DataFrame, users_doc: dict, sch: dict) -> list[dict]:
    """逐列檢查，回傳 [{列, 結果, 說明, data}]；結果為「新增」才會匯入。"""
    users = users_doc["users"]
    uids = {u["user_id"] for u in users}
    schools = {k["name"]: k for k in sch["cram_schools"]}
    out = []
    for i, r in df.iterrows():
        r = {k: str(v).strip() for k, v in r.items()}
        err = ""
        if kind == "教師":
            role = ROLE_BY_LABEL.get(r.get("角色", ""), "")
            grades = _split(r.get("授課範圍", ""))
            if not r.get("帳號", "").isalnum():
                err = "帳號需為英數"
            elif r["帳號"] in uids:
                err = "帳號已存在，略過"
            elif not r.get("姓名"):
                err = "姓名必填"
            elif not role:
                err = f"角色需為：{'、'.join(ROLE_BY_LABEL)}"
            elif any(g not in GRADES for g in grades):
                err = "授課範圍有無效年級"
            else:
                err = security.policy_error(r["帳號"], r.get("初始密碼", "")) or ""
        elif kind == "補習班":
            if not r.get("名稱"):
                err = "名稱必填"
            elif r["名稱"] in schools:
                err = "已存在，略過"
            elif r.get("狀態", "合作中") not in ("合作中", "暫停", "已結束"):
                err = "狀態需為 合作中／暫停／已結束"
            elif any(g not in GRADES for g in _split(r.get("合作年級", ""))):
                err = "合作年級有無效年級"
        elif kind == "班級":
            k = schools.get(r.get("補習班名稱", ""))
            if r.get("教師帳號") not in uids:
                err = "教師帳號不存在（請先匯入教師）"
            elif not k:
                err = "補習班不存在（請先匯入補習班）"
            elif r.get("年級") not in k["grades"]:
                err = "該補習班沒有合作此年級"
            elif r.get("星期") not in calc.WEEKDAYS:
                err = "星期需為 週一～週日"
            elif r.get("開始") not in calc.TIMES or r.get("結束") not in calc.TIMES or r["結束"] <= r["開始"]:
                err = "時間格式需為 HH:MM（半小時為單位），且結束晚於開始"
            elif not r.get("每堂鐘點費", "").isdigit():
                err = "每堂鐘點費需為數字"
        elif kind == "學生":
            k = schools.get(r.get("補習班名稱", ""))
            if not k:
                err = "補習班不存在"
            elif r.get("年級") not in k["grades"]:
                err = "該補習班沒有合作此年級"
            elif not r.get("姓名"):
                err = "姓名必填"
            elif any(s["grade"] == r["年級"] and s["name"] == r["姓名"] for s in k["students"]):
                err = "已存在，略過"
        out.append({"列": i + 2, "結果": "新增" if not err else ("略過" if "略過" in err else "錯誤"), "說明": err, "data": r})
    return out


def apply_rows(kind: str, rows: list[dict], users_doc: dict, sch: dict) -> int:
    n = 0
    for x in rows:
        if x["結果"] != "新增":
            continue
        r = x["data"]
        if kind == "教師":
            u = {"user_id": r["帳號"], "name": r["姓名"], "role": ROLE_BY_LABEL[r["角色"]], "grades": _split(r.get("授課範圍", "")),
                 "overrides": {}, "active": True, "profile": {"phone": r.get("手機", ""), "region": r.get("地區", ""), "can_sub": True}}
            security.set_password(u, r["初始密碼"], must_change=True)
            users_doc["users"].append(u)
        elif kind == "補習班":
            sch["cram_schools"].append({"id": store.next_id(sch["cram_schools"], "K"), "name": r["名稱"],
                                        "status": r.get("狀態") or "合作中", "grades": _split(r.get("合作年級", "")),
                                        "address": r.get("地址", ""), "phone": r.get("電話", ""), "contact": r.get("窗口", ""),
                                        "contact_phone": r.get("窗口電話", ""), "site_notes": r.get("現場注意事項", ""),
                                        "notes": "", "start_date": datetime.date.today().isoformat(), "students": []})
        elif kind == "班級":
            k = next(k for k in sch["cram_schools"] if k["name"] == r["補習班名稱"])
            sch["classes"].append({"id": store.next_id(sch["classes"], "C"), "teacher_id": r["教師帳號"], "school_id": k["id"],
                                   "grade": r["年級"], "subject": r.get("科目") or "數學", "weekday": calc.WEEKDAYS.index(r["星期"]),
                                   "start": r["開始"], "end": r["結束"], "pay_per_session": int(r["每堂鐘點費"]),
                                   "size": int(r["班級人數"]) if r.get("班級人數", "").isdigit() else 0,
                                   "assessments": ["第一次段考", "第二次段考", "第三次段考"], "scores": {}})
        elif kind == "學生":
            k = next(k for k in sch["cram_schools"] if k["name"] == r["補習班名稱"])
            used = {s["id"] for s in k["students"]}
            i = 1
            while f"{k['id']}S{i:03d}" in used:
                i += 1
            k["students"].append({"id": f"{k['id']}S{i:03d}", "grade": r["年級"], "name": r["姓名"], "school": r.get("就讀學校", ""),
                                  "note": r.get("備註", "")})
        n += 1
    return n


def page_import(h: SimpleNamespace) -> None:
    st.title("資料匯入")
    st.caption("上線時一次匯入真實資料。建議順序：教師 → 補習班 → 班級 → 學生。先下載範本、依格式填寫（CSV 或 Excel），上傳後會逐列檢查，確認無誤才寫入。")
    tabs = st.tabs(list(TEMPLATES))
    for tab, kind in zip(tabs, TEMPLATES):
        with tab:
            cols, example = TEMPLATES[kind]
            tpl = pd.DataFrame([example], columns=cols)
            st.download_button(f"下載「{kind}」範本（CSV）", tpl.to_csv(index=False).encode("utf-8-sig"), f"{kind}範本.csv",
                               "text/csv", key=f"imp_tpl_{kind}")
            st.caption("範本第一列是示意資料，填寫時請刪除或覆蓋。" + ("初始密碼至少 8 碼；老師第一次登入時必須改密碼。" if kind == "教師" else ""))
            f = st.file_uploader(f"上傳{kind}資料", type=["csv", "xlsx"], key=f"imp_up_{kind}")
            if f is None:
                continue
            df = _read_table(f)
            if df is None or not set(cols[:2]) <= set(df.columns):
                st.error(f"讀不到欄位，請使用範本格式（需要欄位：{'、'.join(cols)}）")
                continue
            rows = validate_rows(kind, df, h.users_doc, h.sch)
            st.dataframe(pd.DataFrame([{k: v for k, v in x.items() if k != "data"} | {"內容": "、".join(f"{a}:{b}" for a, b in list(x["data"].items())[:3])}
                                       for x in rows]), hide_index=True, width="stretch")
            ok = sum(x["結果"] == "新增" for x in rows)
            st.markdown(f"可新增 **{ok}** 筆；略過 {sum(x['結果'] == '略過' for x in rows)}；錯誤 {sum(x['結果'] == '錯誤' for x in rows)}")
            if st.button(f"確認匯入 {ok} 筆", type="primary", disabled=ok == 0, key=f"imp_go_{kind}"):
                n = apply_rows(kind, rows, h.users_doc, h.sch)
                if kind == "教師":
                    store.save_users(h.users_doc)
                else:
                    store.save_school(h.sch)
                st.success(f"已匯入 {n} 筆"); st.rerun()


# ================= 📈 教師活動彙總（主管看，不看逐筆紀錄） =================
PREP_ACTIONS = ("查看備課", "閱讀講義")
SESSION_GAP = datetime.timedelta(minutes=15)  # 兩次備課動作相隔 15 分鐘以上，視為另一段
SESSION_TAIL = datetime.timedelta(minutes=5)  # 每段最後一個動作之後，估計再看 5 分鐘


def prep_hours(times: list) -> float:
    """依「查看備課／閱讀講義」的時間點估算備課時數。"""
    if not times:
        return 0.0
    times = sorted(times)
    total, start, last = datetime.timedelta(), times[0], times[0]
    for t in times[1:]:
        if t - last > SESSION_GAP:
            total += last - start + SESSION_TAIL; start = t
        last = t
    total += last - start + SESSION_TAIL
    return round(total.total_seconds() / 3600, 1)


def page_activity(h: SimpleNamespace) -> None:
    st.title("教師活動彙總")
    st.caption("每位老師在期間內的使用情形統計。逐筆操作紀錄只有系統管理者看得到。")
    c = st.columns([1, 1, 2])
    first = h.today.replace(day=1)
    since = c[0].date_input("起", first, key="ac_s")
    until = c[1].date_input("迄", h.today, key="ac_e")
    s, e = since.isoformat(), (until + datetime.timedelta(days=1)).isoformat()
    rows = audit.query(since=s, until=e, limit=200000)
    sch = h.sch

    def in_range(ts: str) -> bool:
        return s <= (ts or "") < e

    teachers = [u for u in h.users if u.get("active", True) and u["role"] in ("teacher", "academic", "ceo", "owner")]
    out = []
    for u in teachers:
        uid = u["user_id"]
        mine = [r for r in rows if r["actor"] == uid]
        prep_t = [datetime.datetime.fromisoformat(r["ts"]) for r in mine if r["action"] in PREP_ACTIONS]
        out.append({
            "老師": u["name"],
            "登入次數": sum(r["action"] == "登入" for r in mine),
            "備課時數（hr）": prep_hours(prep_t),
            "閱讀講義頁數": sum(r["action"] == "閱讀講義" for r in mine),
            "課後日誌": sum(x.get("teacher_id") == uid and in_range(x.get("ts", "")) for x in sch.get("lesson_logs", [])),
            "講義回報": sum(x["user_id"] == uid and in_range(x["ts"]) for x in sch.get("reports", [])),
            "教學筆記": sum(x["user_id"] == uid and in_range(x["ts"]) for x in sch.get("notes", [])),
            "調課代課申請": sum(x["created_by"] == uid and s <= x["created_at"] < e for x in sch.get("changes", [])),
            "聊天訊息": sum(x["user_id"] == uid and in_range(x["ts"]) for x in sch.get("messages", [])),
        })
    df = pd.DataFrame(out)
    st.dataframe(df, hide_index=True, width="stretch")
    st.caption("備課時數為估計值：依查看備課模組、翻閱講義的時間點計算，間隔超過 15 分鐘算另一段。")

    st.subheader("一句話摘要")
    for r in out:
        parts = [f"{k}：{v}{'' if k.startswith('備課') else ' 次'}" for k, v in r.items()
                 if k not in ("老師", "閱讀講義頁數") and v]
        st.markdown(f"**{r['老師']}**　" + ("、".join(parts) if parts else ":gray[期間內沒有活動]"))
    if len(df):
        st.download_button("下載 CSV", df.to_csv(index=False).encode("utf-8-sig"), f"教師活動彙總_{since}_{until}.csv", "text/csv")
