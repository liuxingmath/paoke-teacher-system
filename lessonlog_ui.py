"""本週課表（行事曆格式）＋課後教師日誌（一鍵複製／LINE 分享給補習班群組）。

資料：school 的 lesson_logs 清單，一堂課一筆，id = "<班級>|<日期>"。
欄位：class_id、date、teacher_id、progress（今日進度）、homework（作業）、absent（缺席學生 id）、
      situation（課堂狀況）、preview（下次預告）、ts、updated_by
"""
from __future__ import annotations
import html, json
from datetime import date, datetime, timedelta
from urllib.parse import quote

import streamlit as st
import streamlit.components.v1 as components

import calc
import store

LOOKBACK = 14  # 幾天內上過、還沒寫日誌的課要提醒


def log_id(class_id: str, d) -> str:
    return f"{class_id}|{d}"


def logs(sch: dict) -> dict:
    return {x["id"]: x for x in sch.get("lesson_logs", [])}


def _mine(e: dict, uid: str) -> bool:
    return not e["off"] and e["teacher_id"] == uid


# ---------------- 本週課表 ----------------
WK_CSS = """<style>
[class*="st-key-wkday_today"] {border:2px solid #1f4e8c !important;}
[class*="st-key-wkev_"] button {justify-content:flex-start; text-align:left; padding:.35rem .5rem; min-height:0;
  border-left:4px solid #1f4e8c !important; border-radius:8px;}
[class*="st-key-wkev_"] button p {font-size:.8rem !important; line-height:1.35; text-align:left;}
[class*="st-key-wkev_off"] button {opacity:.55; border-left-color:#adb5bd !important;}
[class*="st-key-wkev_chg"] button {border-left-color:#f4a261 !important;}
</style>"""
CSS = """<style>
.wk {display:grid; grid-template-columns:repeat(7, minmax(110px, 1fr)); gap:6px; overflow-x:auto; padding-bottom:4px;}
.wk .day {border:1px solid rgba(128,128,128,.3); border-radius:10px; min-height:120px; padding:6px;}
.wk .day.today {border:2px solid #1f4e8c;}
.wk .hd {font-weight:700; font-size:.9rem; margin-bottom:4px;}
.wk .hd small {font-weight:400; opacity:.7;}
.wk .ev {border-radius:8px; padding:4px 6px; margin:4px 0; font-size:.8rem; line-height:1.3;
         background:rgba(31,78,140,.14); border-left:4px solid #1f4e8c;}
.wk .ev.off {opacity:.55; border-left-color:#adb5bd; background:rgba(128,128,128,.12); text-decoration:line-through;}
.wk .ev.chg {border-left-color:#f4a261;}
.wk .ev .st {font-size:.72rem; opacity:.85;}
.wk .empty {font-size:.75rem; opacity:.45;}
</style>"""


def week_calendar(h, events: list[dict], cls_by: dict, school_name, today: date) -> None:
    """events：這位老師相關的課（calc.teacher_events）。"""
    if "wk_off" not in st.session_state:
        st.session_state.wk_off = 0
    c = st.columns([1, 2, 1])
    if c[0].button("◀ 上週", key="wk_prev", width="stretch"):
        st.session_state.wk_off -= 1
    if c[2].button("下週 ▶", key="wk_next", width="stretch"):
        st.session_state.wk_off += 1
    mon = today - timedelta(days=today.weekday()) + timedelta(weeks=st.session_state.wk_off)
    c[1].markdown(f"<div style='text-align:center;padding-top:.4rem'><b>{mon:%m/%d} – {mon + timedelta(days=6):%m/%d}</b>"
                  + ("" if st.session_state.wk_off == 0 else "　<small>（非本週）</small>") + "</div>", unsafe_allow_html=True)
    lg = logs(h.sch)
    st.markdown(WK_CSS, unsafe_allow_html=True)
    cols = st.columns(7, gap="small")
    for i, col in enumerate(cols):
        d = mon + timedelta(days=i)
        evs = sorted([e for e in events if e["date"] == d], key=lambda e: e["start"])
        with col.container(border=True, key=f"wkday_{'today' if d == today else 'x'}_{d}"):
            st.markdown(f"**{calc.WEEKDAYS[i]}** <small style='opacity:.7'>{d:%m/%d}</small>", unsafe_allow_html=True)
            if not evs:
                st.caption("—")
            for e in evs:
                cl = cls_by[e["class_id"]]
                tag, kind = "", "n"
                if e["off"]:
                    tag, kind = "停課", "off"
                elif e["teacher_id"] != h.me["user_id"]:
                    tag, kind = f"{h.name(e['teacher_id'])} 代課", "off"
                elif e["kind"] in ("代課", "調課"):
                    tag, kind = e["kind"], "chg"
                k = log_id(e["class_id"], d)
                if _mine(e, h.me["user_id"]):
                    if lg.get(k):
                        tag = (tag + "・" if tag else "") + "✅ 日誌已填"
                    elif d <= today:
                        tag = (tag + "・" if tag else "") + "📝 日誌待填"
                br = "  \n"
                label = f"**{e['start']}–{e['end']}**{br}{school_name(cl)}{br}{cl['grade']}{cl['subject']}" + (f"{br}{tag}" if tag else "")
                if st.button(label, key=f"wkev_{kind}_{k}", width="stretch",
                             type="primary" if st.session_state.get("wk_pick") == k else "secondary"):
                    st.session_state["wk_pick"] = None if st.session_state.get("wk_pick") == k else k
                    st.rerun()
    st.caption("點課程卡片就能看那堂的日誌；手機上往下滑看整週。")
    pick = st.session_state.get("wk_pick")
    e = next((x for x in events if log_id(x["class_id"], x["date"]) == pick), None)
    if e:
        rec = lg.get(pick)
        with st.container(border=True):
            st.markdown(f"**{e['date']:%m/%d}（{calc.WEEKDAYS[e['date'].weekday()]}）{e['start']}–{e['end']}　"
                        f"{school_name(cls_by[e['class_id']])}｜{cls_by[e['class_id']]['grade']}{cls_by[e['class_id']]['subject']}**")
            if not rec:
                st.caption("這堂還沒有日誌。" + ("可在「課後日誌」補填。" if e["date"] <= today else "（還沒上課）"))
            else:
                import progress_ui
                sec = dict(progress_ui.sections_for(cls_by[e["class_id"]], h.sch["semester"])).get(rec.get("section", ""), "")
                for icon, kk, lab in (("📍", None, "上到"), ("📖", "progress", "今日進度"), ("📝", "homework", "回家作業"),
                                      ("💬", "situation", "課堂狀況"), ("📅", "preview", "下次預告")):
                    v = sec if kk is None else rec.get(kk, "")
                    if v:
                        st.markdown(f"{icon} **{lab}**：{v}")
                if rec.get("absent"):
                    st.markdown("🙋 **缺席**：" + "、".join(rec["absent"]))
                st.caption(f"填寫：{h.name(rec.get('updated_by', ''))}｜{rec.get('ts', '').replace('T', ' ')}")

# ---------------- 教師日誌 ----------------
def next_class(events: list[dict], class_id: str, after: date) -> dict | None:
    return next((e for e in sorted(events, key=lambda e: (e["date"], e["start"]))
                 if e["class_id"] == class_id and e["date"] > after and not e["off"]), None)


def message(log: dict, cl: dict, school: str, studs: list, ev: dict, nxt: dict | None, teacher: str) -> str:
    d = date.fromisoformat(log["date"])
    names = {s["id"]: s["name"] for s in studs}
    absent = [names.get(i, i) for i in log.get("absent", [])]
    lines = [f"【{school}｜{cl['grade']}{cl['subject']}】{d:%m/%d}（{calc.WEEKDAYS[d.weekday()]}）{ev['start']}–{ev['end']} 課後報告"]
    if log.get("progress"):
        lines.append(f"📖 今日進度：{log['progress']}")
    if log.get("homework"):
        lines.append(f"📝 回家作業：{log['homework']}")
    lines.append(f"🙋 出席：應到 {len(studs)} 人，實到 {len(studs) - len(absent)} 人"
                 + (f"；缺席：{'、'.join(absent)}" if absent else "（全到）"))
    if log.get("situation"):
        lines.append(f"💬 課堂狀況：{log['situation']}")
    if nxt:
        nd = nxt["date"]
        lines.append(f"📅 下次上課：{nd:%m/%d}（{calc.WEEKDAYS[nd.weekday()]}）{nxt['start']}"
                     + (f"，預告：{log['preview']}" if log.get("preview") else ""))
    elif log.get("preview"):
        lines.append(f"📅 下次預告：{log['preview']}")
    lines.append(f"— {teacher} 老師")
    return "\n".join(lines)


def copy_box(text: str, key: str) -> None:
    """一鍵複製＋用 LINE 分享（手機會直接開 LINE 選群組）。"""
    import hashlib
    sk = f"txt_{key}_{hashlib.md5(text.encode()).hexdigest()[:8]}"  # 日誌內容變了就重新帶入
    st.text_area("要貼到補習班群組的內容（可先修改再複製）", text, height=230, key=sk)
    final = st.session_state.get(sk, text)
    js_text = json.dumps(final)
    line_url = "https://line.me/R/share?text=" + quote(final)
    components.html(f"""
<div style="display:flex;gap:8px;font-family:sans-serif">
  <button id="cp" style="flex:1;padding:12px;border:0;border-radius:8px;background:#1f4e8c;color:#fff;font-size:16px;font-weight:700;cursor:pointer">📋 一鍵複製</button>
  <a href="{html.escape(line_url)}" target="_blank" rel="noopener" style="flex:1;padding:12px;border-radius:8px;background:#06c755;color:#fff;
     font-size:16px;font-weight:700;text-align:center;text-decoration:none">LINE 分享</a>
</div>
<div id="msg" style="font-family:sans-serif;font-size:13px;color:#2a9d8f;margin-top:6px;height:18px"></div>
<script>
const t = {js_text};
document.getElementById('cp').onclick = async () => {{
  const m = document.getElementById('msg');
  try {{ await navigator.clipboard.writeText(t); m.textContent = '已複製，到 LINE 群組長按貼上即可'; }}
  catch (e) {{
    const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a); a.select();
    try {{ document.execCommand('copy'); m.textContent = '已複製，到 LINE 群組長按貼上即可'; }}
    catch (e2) {{ m.style.color = '#e63946'; m.textContent = '這個瀏覽器不允許自動複製，請長按上方文字框全選複製'; }}
    a.remove();
  }}
}};
</script>""", height=80)


def lesson_log(h, events: list[dict], cls_by: dict, school_name, class_students, today: date) -> None:
    uid = h.me["user_id"]
    lg = logs(h.sch)
    past = sorted([e for e in events if _mine(e, uid) and today - timedelta(days=LOOKBACK) <= e["date"] <= today],
                  key=lambda e: (e["date"], e["start"]), reverse=True)
    if not past:
        st.caption(f"最近 {LOOKBACK} 天沒有已上完的課。")
        return
    todo = [e for e in past if log_id(e["class_id"], e["date"]) not in lg]
    if todo:
        st.warning(f"有 {len(todo)} 堂課的日誌還沒填。")

    def label(e):
        cl = cls_by[e["class_id"]]
        done = "✅" if log_id(e["class_id"], e["date"]) in lg else "📝"
        return f"{done} {e['date']:%m/%d}（{calc.WEEKDAYS[e['date'].weekday()]}）{school_name(cl)}｜{cl['grade']}{cl['subject']}"

    keys = [log_id(e["class_id"], e["date"]) for e in past]
    default = keys.index(log_id(todo[0]["class_id"], todo[0]["date"])) if todo else 0
    k = st.selectbox("哪一堂課", keys, index=default, format_func=lambda x: label(past[keys.index(x)]), key="ll_pick")
    ev = past[keys.index(k)]
    cl = cls_by[ev["class_id"]]
    studs = class_students(cl)
    cur = lg.get(k, {})
    with st.form(f"ll_form_{k}"):
        import progress_ui
        secs = progress_ui.sections_for(cl, h.sch["semester"])
        codes = [""] + [c for c, _ in secs]
        section = st.selectbox("📍 上到哪一節（會同步到「教學進度」）", codes,
                               index=codes.index(cur.get("section", "")) if cur.get("section", "") in codes else 0,
                               format_func=lambda c: dict(secs).get(c, "（不選）"))
        progress = st.text_area("📖 今日進度", cur.get("progress", ""), placeholder="例：2-1 多項式的除法，講完例題 1～4", height=80)
        homework = st.text_area("📝 回家作業", cur.get("homework", ""), placeholder="例：講義 p.12～13 第 1～10 題，下次上課前交", height=70)
        absent = st.multiselect("🙋 缺席學生（全到就留空）", [s["id"] for s in studs], default=[a for a in cur.get("absent", [])
                                if a in {s["id"] for s in studs}], format_func=lambda i: next(s["name"] for s in studs if s["id"] == i))
        situation = st.text_area("💬 課堂狀況（會給補習班看）", cur.get("situation", ""), placeholder="例：整體專注，因式分解較不熟，下次先複習", height=70)
        preview = st.text_input("📅 下次預告", cur.get("preview", ""), placeholder="例：2-2 餘式定理，帶計算機")
        ok = st.form_submit_button("儲存日誌", type="primary", width="stretch")
    if ok:
        if not (section or progress.strip() or homework.strip() or situation.strip()):
            st.error("進度、作業、課堂狀況至少填一項")
        else:
            rec = {"id": k, "class_id": ev["class_id"], "date": str(ev["date"]), "teacher_id": uid,
                   "section": section, "progress": progress.strip(), "homework": homework.strip(), "absent": absent,
                   "situation": situation.strip(), "preview": preview.strip(),
                   "ts": datetime.now().isoformat(timespec="seconds"), "updated_by": uid}
            lst = h.sch.setdefault("lesson_logs", [])
            lst[:] = [x for x in lst if x["id"] != k] + [rec]
            try:
                store.save_school(h.sch)
            except store.Conflict:
                st.error("資料剛被其他人更新，請重新整理頁面後再存一次"); return
            st.success("日誌已儲存")
            cur = rec
    if cur:
        st.markdown("**貼到補習班 LINE 群組**")
        txt = message(cur, cl, school_name(cl), studs, ev, next_class(h.all_events, ev["class_id"], ev["date"]), h.me["name"])
        copy_box(txt, k.replace("|", "_"))
