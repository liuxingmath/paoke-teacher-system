"""講義線上閱讀（左上、右下「劉星數學」浮水印，不提供下載）與版本管理。

防外流的實際能力（請如實告知使用者）：
- 網頁／iPhone：無法阻止截圖（作業系統功能）。做法：不提供原始 PDF、「劉星數學」品牌浮水印、
  停用右鍵與列印、記錄誰看了哪一頁。
- Android App：可用系統的 FLAG_SECURE 真正擋住截圖與錄影（App 端實作）。
- 用另一支手機翻拍：任何方式都擋不住，浮水印用於嚇阻與追查。
"""
from __future__ import annotations
from types import SimpleNamespace

import pandas as pd
import streamlit as st

import audit
import services
import store

NO_SAVE_CSS = """<style>
[data-testid="stImage"] img {pointer-events:none; -webkit-user-select:none; user-select:none; -webkit-touch-callout:none;}
[data-testid="stImage"] button, [data-testid="StyledFullScreenButton"], [data-testid="stElementToolbar"] {display:none !important;}
@media print { body * {visibility:hidden !important;} body::after {content:"講義僅供線上備課，不提供列印"; visibility:visible;} }
</style>"""


def viewer(h: SimpleNamespace, hd: dict) -> None:
    """閱讀一份講義：逐頁顯示加浮水印的圖片。"""
    n = services.page_count(hd)
    if not n:
        st.caption("此講義尚未上傳電子檔。")
        return
    st.markdown(NO_SAVE_CSS, unsafe_allow_html=True)
    key = f"hv_page_{hd['id']}"
    c1, c2, c3 = st.columns([1, 2, 1])
    page = st.session_state.get(key, 1)
    if c1.button("◀ 上一頁", key=f"{key}_prev", disabled=page <= 1, width="stretch"):
        st.session_state[key] = page - 1; st.rerun()
    c2.markdown(f"<div style='text-align:center;padding-top:.5rem'>第 {page} / {n} 頁　{hd.get('version', '')}</div>",
                unsafe_allow_html=True)
    if c3.button("下一頁 ▶", key=f"{key}_next", disabled=page >= n, width="stretch"):
        st.session_state[key] = page + 1; st.rerun()
    st.image(services.page_png(hd, page - 1, f"{h.me['name']}（{h.me['user_id']}）"), width="stretch")
    st.caption("講義有「劉星數學」浮水印；誰在何時讀了哪一頁都會記錄。講義僅供備課，請勿外傳。")
    seen = st.session_state.setdefault("hv_seen", set())
    if (hd["id"], page) not in seen:  # 同一次登入同一頁只記一次
        seen.add((hd["id"], page))
        audit.log(h.me["user_id"], "閱讀講義", f"handouts/{hd['id']}", f"{hd['title']} {hd.get('version', '')} 第 {page} 頁")
        services.record_view(store.set_actor(store.load_school(), h.me["user_id"]), h.me["user_id"], hd["id"])


def manage(h: SimpleNamespace, grade: str) -> None:
    """教務／講義編輯：上傳新版 PDF、版本紀錄、誰還沒看過最新版。"""
    hs = [x for x in h.sch.get("handouts", []) if x["grade"] == grade]
    if not hs:
        return
    hid = st.selectbox("講義", [x["id"] for x in hs], format_func=lambda i: next(
        f"第{x['segment']}次｜{x['title']}｜{x.get('version') or '未上傳'}" for x in hs if x["id"] == i), key=f"hm_{grade}")
    hd = next(x for x in hs if x["id"] == hid)
    with st.form(f"hm_up_{hid}", clear_on_submit=True):
        f = st.file_uploader("上傳 PDF（新版本）", type=["pdf"])
        note = st.text_input("這版改了什麼", placeholder="例：修正第 2 頁例題 1 答案")
        go = st.form_submit_button("發布新版本", type="primary")
    if go:
        if f is None or not f.getvalue().startswith(b"%PDF"):
            st.error("請上傳 PDF 檔")
        else:
            ver = services.save_handout_version(h.sch, hid, f.getvalue(), note.strip(), h.me["user_id"], [])
            users = h.handout_users(hd["grade"])
            h.notify(h.sch, users, "講義更新", f"{hd['title']} 更新到 {ver}：{note.strip() or '（未說明）'}", "📚 備課模組")
            store.save_school(h.sch); st.success(f"已發布 {ver}，並通知使用此講義的老師"); st.rerun()
    vers = hd.get("versions") or []
    if vers:
        st.markdown("**版本紀錄**")
        st.dataframe(pd.DataFrame([{"版本": v["version"], "時間": v["ts"].replace("T", " "), "發布者": h.name(v["by"]),
                                    "說明": v["note"]} for v in reversed(vers)]), hide_index=True, width="stretch")
        views = {v["user_id"]: v for v in h.sch.get("handout_views", []) if v["handout_id"] == hid}
        rows = [{"老師": h.name(u), "看過的版本": views.get(u, {}).get("version", "尚未閱讀"),
                 "是否最新": "✅" if views.get(u, {}).get("version") == hd.get("version") else "⚠️"}
                for u in sorted(h.handout_users(hd["grade"]))]
        if rows:
            st.markdown("**使用此講義的老師**")
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

