"""教師名單與代課調度（幹部）＋教師自填可上課時段。

- 👥 教師名單：等級、授課範圍、本週堂數、最高帶班人數、可接代課、呈報時段；本週排課總覽。
- 🔎 找代課：選要代的那堂課或自訂時段 → 分成「有空且在呈報時段」「沒有團隊課程但不在呈報時段（可詢問）」
  「已有課」「不接代課」；可直接指派（建立已核准的代課）或發詢問通知。
- ✏️ 教師資料：幹部編輯等級、帶班經歷、地區、電話、可上課時段。
判斷邏輯在 calc.py（sub_status、in_slots、level_of），之後手機 App 的 API 直接沿用。
"""
from __future__ import annotations
from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import streamlit as st

import calc
import store
from perms import GRADES, role_label

STATUS = {"ok": ("✅", "有空，且在呈報的可上課時段"), "ask": ("🟡", "沒有團隊課程，但不在呈報時段（可詢問）"),
          "busy": ("❌", "該時段已有課"), "no": ("⛔", "設定不接代課")}


def profile(u: dict) -> dict:
    return u.get("profile") or {}


def slots_text(p: dict) -> str:
    s = sorted(p.get("slots") or [], key=lambda x: (x["weekday"], x["start"]))
    if s and all("period" in x for x in s):
        return "、".join(calc.slot_label(x["weekday"], x["period"]) for x in s)
    return "、".join(f"{calc.WEEKDAYS[x['weekday']]} {x['start']}–{x['end']}" for x in s) or "未呈報"


def teacher_stats(h: SimpleNamespace, u: dict, evs: list[dict], ref: date) -> dict:
    mine = [c for c in h.sch["classes"] if c["teacher_id"] == u["user_id"]]
    sizes = [calc.class_size(c, len(h.class_students(c))) for c in mine]
    mx = calc.max_size(profile(u), sizes)
    mon = ref - timedelta(days=ref.weekday())
    week = [e for e in evs if e["teacher_id"] == u["user_id"] and mon <= e["date"] < mon + timedelta(days=7) and not e["off"]]
    return {"classes": mine, "max": mx, "level": calc.level_of(profile(u), mx), "week": week}


def slots_editor(u: dict, key: str) -> list[dict] | None:
    """可上課時段：只有 11 段可選——平日只有晚上，週末可選早／午／晚。按儲存回傳新清單，否則 None。"""
    cur = {(s["weekday"], s.get("period") or period_of(s)) for s in profile(u).get("slots") or []}
    days = calc.WEEKDAYS[:5]
    wk = st.pills("平日（只有晚上）", days, selection_mode="multi", key=f"{key}_wk",
                  default=[calc.WEEKDAYS[w] for w in range(5) if (w, "晚") in cur])
    c = st.columns(2)
    we = {}
    for col, w in zip(c, (5, 6)):
        we[w] = col.pills(calc.WEEKDAYS[w], calc.PERIODS, selection_mode="multi", key=f"{key}_{w}",
                          default=[p for p in calc.PERIODS if (w, p) in cur])
    picked = [(days.index(d), "晚") for d in (wk or [])] + [(w, p) for w in (5, 6) for p in (we[w] or [])]
    st.caption("已選：" + ("、".join(calc.slot_label(w, p) for w, p in sorted(picked)) or "（尚未選擇）"))
    if not st.button("儲存時段", key=f"{key}_save", type="primary", width="stretch"):
        return None
    out = []
    for w, p in sorted(picked):
        s, e = calc.DEFAULT_SLOT_TIME[p]
        out.append({"weekday": w, "period": p, "start": s, "end": e})
    return out


def period_of(s: dict) -> str:
    """舊資料（只有開始時間）換算成早／午／晚。"""
    return "早" if s["start"] < "12:00" else ("午" if s["start"] < "17:00" else "晚")


def my_availability(me: dict, users_doc: dict) -> None:
    """教師自填：可上課時段與是否接代課（放在「我的課表與薪資」頁）。"""
    with st.expander("🗓️ 我的可上課時段與代課意願"):
        st.caption("幹部找代課時會參考這裡。不在時段內但沒有團隊課程的時間，幹部仍可能來詢問。")
        p = me.setdefault("profile", {})
        can = st.toggle("願意接代課", value=p.get("can_sub", True), key="my_can_sub")
        if can != p.get("can_sub", True):
            p["can_sub"] = can
            store.save_users(users_doc); st.rerun()
        new = slots_editor(me, "my_slots")
        if new is not None:
            p["slots"] = new
            store.save_users(users_doc); st.success("已儲存"); st.rerun()


def page_staff(h: SimpleNamespace) -> None:
    st.title("教師與代課")
    evs = h.all_events()
    ts = [u for u in h.users if u["role"] != "sysadmin" and u.get("active", True)]
    t_list, t_find, t_edit = st.tabs(["👥 教師名單", "🔎 找代課", "✏️ 教師資料"])

    with t_list:
        ref = st.date_input("週次（選任一天）", h.today, key="st_week")
        stats = {u["user_id"]: teacher_stats(h, u, evs, ref) for u in ts}
        st.dataframe(pd.DataFrame([{
            "姓名": u["name"], "角色": role_label(u["role"]), "等級": stats[u["user_id"]]["level"],
            "授課範圍": "、".join(u.get("grades") or []) or "—", "帶班數": len(stats[u["user_id"]]["classes"]),
            "本週堂數": len(stats[u["user_id"]]["week"]), "最高帶班人數": stats[u["user_id"]]["max"],
            "接代課": "否" if profile(u).get("can_sub") is False else "是", "地區": profile(u).get("region", ""),
            "電話": profile(u).get("phone", ""), "呈報可上課時段": slots_text(profile(u))} for u in ts]),
            hide_index=True, width="stretch")
        st.subheader("本週排課總覽")
        mon = ref - timedelta(days=ref.weekday())
        cls_by = {c["id"]: c for c in h.sch["classes"]}
        grid = []
        for u in ts:
            row = {"教師": u["name"]}
            for i in range(7):
                d = mon + timedelta(days=i)
                items = sorted([e for e in stats[u["user_id"]]["week"] if e["date"] == d], key=lambda e: e["start"])
                row[f"{calc.WEEKDAYS[i]} {d:%m/%d}"] = "\n".join(
                    f"{e['start']}–{e['end']} {cls_by[e['class_id']]['grade']}" + ("（代）" if e["kind"] == "代課" else "")
                    for e in items)
            grid.append(row)
        st.dataframe(pd.DataFrame(grid), hide_index=True, width="stretch")
        st.caption("（代）＝代其他老師的課；停課與被代走的堂次不列入。")

    with t_find:
        mode = st.radio("方式", ["選要代的那堂課", "自訂時段"], horizontal=True, key="sf_mode")
        day = st.date_input("日期", h.today, key="sf_day")
        target, skip, orig = None, None, None
        if mode == "選要代的那堂課":
            today_evs = sorted([e for e in evs if e["date"] == day and not e["off"]], key=lambda e: e["start"])
            if not today_evs:
                st.info("這一天沒有團隊課程。")
                return
            keys = [f"{e['class_id']}|{e['orig_date']}" for e in today_evs]
            k = st.selectbox("要代的課", keys, key="sf_cls", format_func=lambda x: (lambda e: (
                f"{e['start']}–{e['end']}｜{h.class_label(h.cls_by[e['class_id']])}｜{h.name(e['teacher_id'])}"))(
                today_evs[keys.index(x)]))
            target = today_evs[keys.index(k)]
            c = h.cls_by[target["class_id"]]
            start, end, grade = target["start"], target["end"], c["grade"]
            need = calc.class_size(c, len(h.class_students(c)))
            skip, orig = (target["class_id"], target["orig_date"]), target["teacher_id"]
            st.caption(f"班級人數約 {need} 人")
        else:
            c1, c2, c3 = st.columns(3)
            start = c1.selectbox("開始", h.TIMES, index=h.TIMES.index("19:00"), key="sf_s")
            end = c2.selectbox("結束", h.TIMES, index=h.TIMES.index("21:00"), key="sf_e")
            grade = c3.selectbox("年級", ["不限"] + GRADES, key="sf_g")
            grade = None if grade == "不限" else grade
            need = 0
            if end <= start:
                st.error("結束必須晚於開始"); return
        c1, c2 = st.columns(2)
        # 篩選條件的 key 綁定「模式＋那堂課」，換課或換模式時重新帶入預設值
        fk = f"{mode}_{target['class_id'] if target else ''}_{grade or ''}"
        only_scope = c1.toggle("只列授課範圍包含此年級者", value=bool(grade), key=f"sf_scope_{fk}", disabled=not grade)
        min_n = c2.number_input("最高帶班人數至少", 0, 500, int(need), step=10, key=f"sf_min_{fk}")
        rows = []
        for u in ts:
            if u["user_id"] == orig:
                continue
            if only_scope and grade and u["role"] == "teacher" and grade not in (u.get("grades") or []):
                continue
            stt = teacher_stats(h, u, evs, day)
            if stt["max"] < min_n:
                continue
            status, clash = calc.sub_status(u["user_id"], profile(u), day, start, end, evs, skip=skip)
            rows.append((u, stt, status, clash))
        order = {"ok": 0, "ask": 1, "busy": 2, "no": 3}
        rows.sort(key=lambda r: (order[r[2]], -r[1]["max"]))
        st.markdown(f"**{day:%m/%d}（{calc.WEEKDAYS[day.weekday()]}）{start}–{end}**　共 {len(rows)} 位符合條件")
        if not rows:
            st.info("沒有符合條件的老師，可放寬篩選。")
        for u, stt, status, clash in rows:
            icon, desc = STATUS[status]
            with st.container(border=True):
                st.markdown(f"{icon} **{u['name']}**　{stt['level']}　最高帶班 {stt['max']} 人")
                st.caption(f"{desc}｜範圍：{'、'.join(u.get('grades') or []) or '—'}｜"
                           f"地區：{profile(u).get('region') or '—'}｜呈報時段：{slots_text(profile(u))}"
                           + (f"｜電話：{profile(u)['phone']}" if profile(u).get("phone") else ""))
                if clash:
                    st.caption("已有：" + "；".join(f"{e['start']}–{e['end']} {h.class_label(h.cls_by[e['class_id']])}" for e in clash))
                if status in ("ok", "ask"):
                    b1, b2 = st.columns(2)
                    if b1.button("📩 詢問", key=f"sf_ask_{u['user_id']}", width="stretch"):
                        h.notify(h.sch, [u["user_id"]], "代課詢問",
                                 f"{day:%m/%d}（{calc.WEEKDAYS[day.weekday()]}）{start}–{end}"
                                 + (f"｜{h.class_label(h.cls_by[target['class_id']])}" if target else (f"｜{grade}" if grade else ""))
                                 + f"｜{h.me['name']} 詢問您是否方便代課，請到「聯絡」回覆", "💬 聯絡")
                        store.save_school(h.sch); st.success(f"已通知 {u['name']}")
                    if target and b2.button("✅ 指派代課", key=f"sf_go_{u['user_id']}", type="primary", width="stretch"):
                        dup = [x for x in h.sch.get("changes", []) if x["class_id"] == target["class_id"]
                               and x["date"] == target["orig_date"].isoformat() and x["status"] in ("pending", "approved")]
                        if dup:
                            st.error("這堂課已有調課代課紀錄，請到「調課代課」處理")
                        else:
                            c = h.cls_by[target["class_id"]]
                            h.sch.setdefault("changes", []).append({
                                "id": store.next_id(h.sch.get("changes", []), "X"), "class_id": c["id"],
                                "date": target["orig_date"].isoformat(), "type": "代課", "new_date": "", "new_start": "",
                                "new_end": "", "substitute_id": u["user_id"], "pay": int(c["pay_per_session"]),
                                "reason": "幹部找代課指派", "status": "approved", "created_by": h.me["user_id"],
                                "created_at": h.today.isoformat(), "reviewed_by": h.me["user_id"]})
                            info = f"{target['orig_date']:%m/%d} {start}–{end}｜{h.class_label(c)}"
                            h.notify(h.sch, [u["user_id"]], "您被指派代課", info, "📅 我的課表與薪資")
                            h.notify(h.sch, [orig], "您的課已安排代課", f"{info}｜代課：{u['name']}", "📅 我的課表與薪資")
                            store.save_school(h.sch); st.success(f"已指派 {u['name']} 代課，並通知雙方"); st.rerun()

    with t_edit:
        uid = st.selectbox("教師", [u["user_id"] for u in ts], format_func=h.name, key="se_u")
        u = next(x for x in h.users if x["user_id"] == uid)
        p = u.setdefault("profile", {})
        stt = teacher_stats(h, u, evs, h.today)
        with st.form(f"se_form_{uid}"):
            opts = ["自動（依最高帶班人數）"] + [lab for _, lab in calc.LEVELS]
            lv = st.selectbox("等級", opts, index=opts.index(p["level"]) if p.get("level") in opts else 0)
            c1, c2 = st.columns(2)
            mx = c1.number_input("最高帶班人數（經歷）", 0, 1000, int(p.get("max_size") or 0), step=10,
                                 help=f"目前帶的班最多 {max([0] + [calc.class_size(c, len(h.class_students(c))) for c in stt['classes']])} 人；兩者取大")
            region = c2.text_input("地區", p.get("region", ""), placeholder="例：台中北區")
            phone = st.text_input("聯絡電話", p.get("phone", ""))
            can = st.toggle("接代課", value=p.get("can_sub", True))
            note = st.text_area("備註", p.get("note", ""))
            go = st.form_submit_button("儲存教師資料", type="primary", width="stretch")
        if go:
            p.update(level="" if lv.startswith("自動") else lv, max_size=int(mx), region=region.strip(),
                     phone=phone.strip(), can_sub=can, note=note.strip())
            store.save_users(h.users_doc); st.success("已儲存"); st.rerun()
        st.markdown("**可上課時段**（老師也可以自己在「我的課表與薪資」填寫）")
        new = slots_editor(u, f"se_slots_{uid}")
        if new is not None:
            p["slots"] = new
            store.save_users(h.users_doc); st.success("已儲存"); st.rerun()
