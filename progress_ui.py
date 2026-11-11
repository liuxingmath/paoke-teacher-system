"""📈 教學進度：每次段考前的進度預排、日誌實際進度對照、考前懶人包複習。

- 預排：每個班、每次段考設定「從哪一節上到哪一節」與考前複習週數（0～2 週）。
  系統把段考前「實際可上的堂次」（已扣國定假日、補習班停課週、停課）扣掉複習週後，平均分配各節。
- 實際：課後日誌多一個「📍 上到哪一節」欄位，存檔後自動同步到這裡。
- 判斷：最近一次填了進度的日誌，和那一堂的預定進度比，超前／落後幾節。
"""
from __future__ import annotations
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import streamlit as st

import calc
import store

HERE = Path(__file__).resolve().parent
REVIEW = "📦 考前懶人包複習"


@st.cache_data(show_spinner=False)
def _chapters() -> dict:
    return json.loads((HERE / "qbank" / "chapters.json").read_text(encoding="utf-8"))


def term(sem: dict) -> str:
    return "下" if "第二" in sem.get("name", "") else "上"


def sections_for(cls: dict, sem: dict) -> list[tuple[str, str]]:
    """這個班本學期的所有小節：[(code, "1-2 正負數的加減"), ...]，依課本順序。"""
    key = f"{cls['grade']}{term(sem)}"
    gs = _chapters()["grades"]
    # 高二分 A／B、高三分甲／乙：班級有設定 track 就用，否則用第一個版本
    g = next((g for g in gs if g["key"] == key + (cls.get("track") or "")), None) or         next((g for g in gs if g["key"] == key), None) or next((g for g in gs if g["key"].startswith(key)), None)
    out = []
    for c in (g or {}).get("chapters", []):
        for i, s in enumerate(c["sections"], 1):
            out.append((s["code"], f"{c['no'] or ''}-{i} {s['name']}"))
    return out


def windows(sem: dict) -> list[dict]:
    """每次段考的上課區間：上一次段考隔天（或開學）～ 段考前一天。"""
    out, start = [], calc.d(sem["start"])
    for w in calc.segment_windows(sem):
        out.append({"no": w["no"], "start": start, "end": w["exam_date"] - timedelta(days=1), "exam": w["exam_date"]})
        start = w["exam_date"] + timedelta(days=1)
    return out


def build(cls: dict, sem: dict, evs: list[dict], logs: dict, win: dict) -> dict:
    """算出某班某次段考的預排表與目前狀態。"""
    secs = sections_for(cls, sem)
    codes = [c for c, _ in secs]
    plan = (cls.get("plan") or {}).get(str(win["no"])) or {}
    sess = sorted([e for e in evs if e["class_id"] == cls["id"] and not e["off"]
                   and win["start"] <= e["date"] <= win["end"]], key=lambda e: e["date"])
    review_from = win["exam"] - timedelta(days=7 * int(plan.get("review_weeks", 1)))
    teach = [e for e in sess if e["date"] < review_from]
    rng = []
    if plan.get("from") in codes and plan.get("to") in codes:
        a, b = codes.index(plan["from"]), codes.index(plan["to"])
        rng = codes[min(a, b):max(a, b) + 1]
    label = dict(secs)
    rows, target_idx, prev = [], {}, -1
    for i, e in enumerate(sess):
        if e in teach and rng:
            k = min(len(rng) - 1, -(-(i + 1) * len(rng) // len(teach)) - 1)  # 平均分配，四捨五入往上
            s0 = min(prev + 1, k)
            want = label[rng[k]] if s0 == k else f"{label[rng[s0]].split(' ')[0]} ~ {label[rng[k]]}"
            target_idx[e["date"]] = k
            prev = k
        elif e in teach:
            want = "（尚未設定範圍）"
        else:
            want = REVIEW
        log = logs.get(f"{cls['id']}|{e['date']}") or {}
        got = label.get(log.get("section", ""), "")
        rows.append({"堂": i + 1, "日期": f"{e['date']:%m/%d}（{calc.WEEKDAYS[e['date'].weekday()]}）", "_d": e["date"],
                     "預定進度": want, "日誌：上到": got or ("（日誌未填節次）" if log else ""),
                     "日誌摘要": (log.get("progress") or "")[:30]})
    # 狀態：最近一次有填節次的日誌 vs 該堂預定
    status, diff = "尚無日誌進度", None
    done = [r for r in rows if r["_d"] in target_idx and logs.get(f"{cls['id']}|{r['_d']}", {}).get("section") in rng]
    if done:
        last = done[-1]
        actual = rng.index(logs[f"{cls['id']}|{last['_d']}"]["section"])
        diff = actual - target_idx[last["_d"]]
        status = "✅ 進度正常" if diff == 0 else (f"⏩ 超前 {diff} 節" if diff > 0 else f"⚠️ 落後 {-diff} 節")
    return {"rows": rows, "plan": plan, "n_teach": len(teach), "n_review": len(sess) - len(teach), "n_secs": len(rng),
            "status": status, "diff": diff, "secs": secs}


def page_progress(h: SimpleNamespace) -> None:
    st.title("教學進度")
    st.caption("設定每次段考前要上到哪裡；課後日誌選了「上到哪一節」就會自動同步，看得出進度超前或落後。考前預留 1～2 週做懶人包複習。")
    sem, sch, me = h.sch["semester"], h.sch, h.me
    manager = h.has(me, "prep_manage") or h.has(me, "schedule_edit")
    pool = sch["classes"] if manager else [c for c in sch["classes"] if c["teacher_id"] == me["user_id"]]
    if not pool:
        st.info("目前沒有班級。"); return
    evs = h.all_events()
    logs = {x["id"]: x for x in sch.get("lesson_logs", [])}
    wins = windows(sem)
    cur_w = next((w for w in wins if w["exam"] >= h.today), wins[-1])

    # 總覽：每個班這次段考的進度狀態
    st.subheader(f"總覽：第 {cur_w['no']} 次段考（{cur_w['exam']:%m/%d}）")
    ov = []
    for c in pool:
        r = build(c, sem, evs, logs, cur_w)
        ov.append({"班級": h.class_label(c), "教師": h.name(c["teacher_id"]), "範圍": (
            f"{dict(r['secs']).get(r['plan'].get('from'), '?').split(' ')[0]} ~ {dict(r['secs']).get(r['plan'].get('to'), '?').split(' ')[0]}"
            if r["plan"].get("from") else "未設定"), "上課堂數": r["n_teach"], "複習堂數": r["n_review"], "狀態": r["status"]})
    st.dataframe(pd.DataFrame(ov).style.map(lambda v: "color:#e53935;font-weight:700" if "落後" in str(v) else
                                            ("color:#2e7d32" if "正常" in str(v) else ""), subset=["狀態"]),
                 hide_index=True, width="stretch")

    st.divider()
    c1, c2 = st.columns(2)
    cid = c1.selectbox("班級", [c["id"] for c in pool], format_func=lambda i: h.class_label(next(c for c in pool if c["id"] == i)),
                       key="pg_cls")
    cls = next(c for c in pool if c["id"] == cid)
    wn = c2.selectbox("段考", [w["no"] for w in wins], index=wins.index(cur_w),
                      format_func=lambda n: f"第 {n} 次段考（{next(w for w in wins if w['no'] == n)['exam']:%m/%d}）", key="pg_w")
    win = next(w for w in wins if w["no"] == wn)
    secs = sections_for(cls, sem)
    if not secs:
        st.warning(f"題庫章節表還沒有「{cls['grade']}{term(sem)}」的章節，無法預排。"); return
    r = build(cls, sem, evs, logs, win)
    can_edit = manager or cls["teacher_id"] == me["user_id"]
    with st.expander("✏️ 設定這次段考的範圍", expanded=not r["plan"].get("from")):
        codes = [c for c, _ in secs]
        lab = dict(secs)
        p = r["plan"]
        c = st.columns([2, 2, 1])
        f = c[0].selectbox("從", codes, index=codes.index(p["from"]) if p.get("from") in codes else 0, format_func=lab.get,
                           key=f"pg_f_{cid}_{wn}", disabled=not can_edit)
        t = c[1].selectbox("上到", codes, index=codes.index(p["to"]) if p.get("to") in codes else min(len(codes) - 1, 5),
                           format_func=lab.get, key=f"pg_t_{cid}_{wn}", disabled=not can_edit)
        rv = c[2].selectbox("考前複習", [0, 1, 2], index=int(p.get("review_weeks", 1)), format_func=lambda x: f"{x} 週",
                            key=f"pg_r_{cid}_{wn}", disabled=not can_edit)
        if can_edit and st.button("儲存範圍", type="primary", key=f"pg_go_{cid}_{wn}"):
            if codes.index(t) < codes.index(f):
                st.error("「上到」要在「從」之後")
            else:
                cls.setdefault("plan", {})[str(wn)] = {"from": f, "to": t, "review_weeks": rv}
                store.save_school(sch); st.success("已儲存"); st.rerun()

    m = st.columns(4)
    m[0].metric("可上課堂數", r["n_teach"], help="段考前實際可上的堂數，已扣國定假日、補習班停課週、停課，以及複習週")
    m[1].metric("要上的節數", r["n_secs"] or "—")
    m[2].metric("懶人包複習", f"{r['n_review']} 堂")
    m[3].metric("目前進度", r["status"])
    if r["n_secs"] and r["n_teach"] and r["n_secs"] / r["n_teach"] > 2:
        st.warning(f"平均每堂要上 {r['n_secs'] / r['n_teach']:.1f} 節，偏趕；可考慮縮小範圍、減少複習週，或申請補課。")
    if r["diff"] is not None and r["diff"] < 0:
        st.error("進度落後：建議下次課調整節奏，或在「調課代課」申請補課。")
    df = pd.DataFrame(r["rows"]).drop(columns="_d") if r["rows"] else pd.DataFrame()
    if df.empty:
        st.caption("這段期間沒有可上的課。")
    else:
        st.dataframe(df.style.map(lambda v: "background-color:rgba(124,77,255,.18)" if v == REVIEW else "", subset=["預定進度"]),
                     hide_index=True, width="stretch")
