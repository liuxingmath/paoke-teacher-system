"""劉星數學教師系統（Streamlit）：登入 → 左側功能表依權限顯示。

不連接 LLM。資料存在 data/system.sqlite（逐筆存放，見 store.py）。
執行：python -X utf8 -m streamlit run app.py
"""
from __future__ import annotations
import os as _os, time as _time
_os.environ["TZ"] = "Asia/Taipei"  # 雲端主機預設是 UTC（慢 8 小時）：一律用台灣時間算「今天」
if hasattr(_time, "tzset"):
    _time.tzset()
import base64
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from types import SimpleNamespace

import calc
import security
import staff_ui
import store
from perms import PERMS, ROLES, GRADES, effective, has, role_label

HERE = Path(__file__).resolve().parent
PRIMARY = "#1f4e8c"
ROLE_COLORS = {"owner": "#7b2cbf", "ceo": "#9d4edd", "academic": "#2a9d8f", "teacher": "#1f4e8c", "sysadmin": "#6c757d"}
TIMES = [f"{h:02d}:{m:02d}" for h in range(8, 23) for m in (0, 30)]

st.set_page_config(page_title="劉星數學教師系統", page_icon="📘", layout="wide")
# 雲端主機（Streamlit Cloud 的程式放在 /mount/src）卻沒有資料庫設定：主機硬碟重開就清空，資料會不見 → 直接停住
import cloud as _cloud  # noqa: E402
if str(Path(__file__).resolve()).startswith("/mount/src") and not _cloud.db_url():
    st.error("⚠️ 雲端設定尚未完成：找不到資料庫連線（DATABASE_URL）。\n\n"
             "請到 Streamlit 右下角「Manage app」→「⋮」→「Settings」→「Secrets」，貼上 secrets.toml 的完整內容後儲存。"
             "為避免資料遺失，設定完成前系統暫停使用。")
    st.stop()
# 下拉選單預設提示改中文（Streamlit 預設是英文 Choose options）
import functools as _ft  # noqa: E402
for _n in ("multiselect", "selectbox"):
    _orig = getattr(st, _n)
    if not getattr(_orig, "_zh", False):
        _f = _ft.wraps(_orig)(lambda *a, _o=_orig, **k: _o(*a, **({"placeholder": "請選擇"} | k)))
        _f._zh = True
        setattr(st, _n, _f)
st.markdown(f"""<style>
#MainMenu, .stDeployButton, [data-testid="stAppDeployButton"], [data-testid="stMainMenu"], [data-testid="stToolbarActions"] {{display:none !important;}}
header, [data-testid="stHeader"] {{background: transparent !important; top: 3rem !important; height: 2.5rem !important;}}
[data-testid="stExpandSidebarButton"] {{background:{PRIMARY} !important; color:#fff !important; border-radius:0 8px 8px 0 !important;}}
[data-testid="stExpandSidebarButton"] * {{color:#fff !important;}}
.block-container {{padding-top: 4.2rem;}}
/* 數字卡片：欄位窄時自動縮小字體、可換行，不再被截成「NT$ …」 */
[data-testid="stMetricValue"] {{font-size: clamp(1.15rem, 2.4vw, 2.1rem) !important;}}
[data-testid="stMetricValue"] > div, [data-testid="stMetricLabel"] p {{white-space: normal !important; overflow: visible !important;
  text-overflow: clip !important; word-break: break-word;}}
.ts-bar {{position:fixed; top:0; left:0; right:0; height:3rem; z-index:1000100; background:{PRIMARY}; color:#fff;
  display:flex; align-items:center; justify-content:space-between; padding:0 1.25rem; font-size:.95rem; box-shadow:0 2px 6px rgba(0,0,0,.15);}}
.ts-bar b {{font-size:1.1rem;}}
[data-testid="stSidebar"] {{padding-top: 3rem;}}
.ts-badge {{display:inline-block; padding:2px 10px; border-radius:999px; color:#fff; font-size:.85rem; font-weight:600;}}
.ts-lock {{background:#f4f6f9; border:1px dashed #b8c2d0; border-radius:10px; padding:.9rem 1rem; color:#5a6578;}}
.ts-video {{position:relative; aspect-ratio:16/9; max-width:480px; background:#1d2633; border-radius:10px; display:flex;
  align-items:center; justify-content:center; color:#cfd6e0; font-size:1rem; overflow:hidden;}}
.ts-video .wm {{position:absolute; inset:0; display:flex; align-items:center; justify-content:center; transform:rotate(-20deg);
  color:rgba(255,255,255,.10); font-size:1.4rem; font-weight:700; pointer-events:none; white-space:nowrap;}}
.ts-tag {{display:inline-block; padding:1px 8px; border-radius:6px; font-size:.8rem; margin-right:4px;}}
.st-key-ts_login {{max-width:420px; margin:2rem auto 0; border-radius:12px; box-shadow:0 4px 18px rgba(0,0,0,.10); padding:1.5rem;}}
.ts-card {{border:1px solid rgba(128,128,128,.35); border-left:6px solid {PRIMARY}; border-radius:12px; padding:.8rem 1rem; margin:.4rem 0;}}
.ts-card .when {{font-size:1.05rem; font-weight:700;}}
.ts-card .what {{font-size:1rem; margin-top:.15rem;}}
.ts-card .meta {{font-size:.85rem; opacity:.75; margin-top:.2rem;}}
.ts-card.off {{border-left-color:#adb5bd; opacity:.75;}}
.ts-card.chg {{border-left-color:#f4a261;}}
/* 左側功能表：分組收合，按鈕大字、選取時塗底色 */
.st-key-menu_hidden {{display:none !important;}}
[data-testid="stSidebar"] [data-testid="stExpander"] .stButton button {{justify-content:flex-start !important; width:100%;}}
[data-testid="stSidebar"] [data-testid="stExpander"] .stButton button > div {{justify-content:flex-start !important;}}
[data-testid="stSidebar"] [data-testid="stExpander"] .stButton button p {{font-size:1.15rem !important; text-align:left !important;}}
[data-testid="stSidebar"] [class*="st-key-nav_"] button {{justify-content:flex-start; padding:.5rem .8rem; border-radius:10px; min-height:2.6rem;}}
[data-testid="stSidebar"] [class*="st-key-nav_"] button p {{font-size:1.15rem; text-align:left;}}
[data-testid="stSidebar"] [class*="st-key-nav_"] button[kind="primary"] {{background:rgba(128,128,128,.30); color:inherit; border:none;}}
[data-testid="stSidebar"] [class*="st-key-nav_"] button[kind="primary"] p {{font-weight:700;}}
[data-testid="stSidebar"] [class*="st-key-nav_"] button[kind="tertiary"]:hover {{background:rgba(128,128,128,.14);}}
[data-testid="stSidebar"] [data-testid="stExpander"] summary p {{font-size:.95rem; font-weight:700; opacity:.8;}}
[data-testid="stSidebar"] [data-testid="stExpander"] details {{border:none;}}
[data-testid="stSidebar"] [class*="st-key-nav_"] {{margin-bottom:-.6rem;}}
/* 切換頁面時不要閃：關掉「舊畫面變淡」效果、右上角「執行中」小人、頂端彩色進度條 */
[data-stale="true"], .stale-element, [data-testid="stAppViewBlockContainer"] [data-stale] {{opacity:1 !important; transition:none !important;}}
[data-testid="stStatusWidget"], [data-testid="stDecoration"] {{display:none !important;}}
[data-testid="stSkeleton"] {{display:none !important;}}
/* 表格：只保留點表頭排序，隱藏右上工具列（檢視欄位、下載、搜尋、全螢幕） */
[data-testid="stElementToolbar"] {{display:none !important;}}
/* 數字輸入：拿掉 −／+，避免手機誤觸 */
[data-testid="stNumberInputStepDown"], [data-testid="stNumberInputStepUp"] {{display:none !important;}}
/* 手機（窄螢幕）：縮邊距、放大可點區域、標題列只留系統名 */
@media (max-width: 640px) {{
  .block-container {{padding-left:.7rem !important; padding-right:.7rem !important; padding-top:5.6rem !important;}}
  .ts-bar span {{display:none;}}
  h1 {{font-size:1.55rem !important;}}
  .stButton button, .stFormSubmitButton button {{min-height:3rem; font-size:1.05rem;}}
  [data-testid="stNumberInput"] input {{font-size:1.15rem; min-height:2.8rem;}}
  [data-testid="stHorizontalBlock"] {{gap:.4rem;}}
}}
</style>""", unsafe_allow_html=True)


def top_bar(right: str = ""):
    st.markdown(f'<div class="ts-bar"><b>劉星數學教師系統</b><span>{right}</span></div>', unsafe_allow_html=True)


def money(n: int) -> str:
    return f"NT$ {n:,}"


authenticate = security.authenticate  # 網頁版與 App 共用同一套登入規則


def password_form(key: str, user: dict, users_doc: dict, title: str) -> bool:
    """使用者自行修改密碼；成功回傳 True。"""
    with st.form(key, clear_on_submit=True):
        st.markdown(f"**{title}**")
        old = st.text_input("目前密碼", type="password", autocomplete="current-password")
        p1 = st.text_input("新密碼（至少 8 碼）", type="password", autocomplete="new-password")
        p2 = st.text_input("再輸入一次新密碼", type="password", autocomplete="new-password")
        if not st.form_submit_button("更新密碼", type="primary", width="stretch"):
            return False
    if not security.verify(user, old)[0]:
        st.error("目前密碼不正確"); return False
    if p1 != p2:
        st.error("兩次輸入的新密碼不同"); return False
    if p1 == old:
        st.error("新密碼不可與目前密碼相同"); return False
    err = security.policy_error(user["user_id"], p1)
    if err:
        st.error(err); return False
    security.set_password(user, p1, must_change=False)
    store.save_users(users_doc)
    return True


def teachers(users: list[dict]) -> list[dict]:
    """可以排課的人：系統管理員以外、啟用中的帳號。"""
    return [u for u in users if u["role"] != "sysadmin" and u.get("active", True)]


def school_name(c: dict) -> str:
    return next((k["name"] for k in sch["cram_schools"] if k["id"] == c["school_id"]), "（補習班已刪除）")


def class_students(c: dict) -> list[dict]:
    k = next((k for k in sch["cram_schools"] if k["id"] == c["school_id"]), None)
    return [s for s in (k["students"] if k else []) if s["grade"] == c["grade"]]


def class_label(c: dict, users_by_id: dict | None = None) -> str:
    who = f"｜{users_by_id[c['teacher_id']]['name']}" if users_by_id and c["teacher_id"] in users_by_id else ""
    return f"{school_name(c)}｜{c['grade']}{c['subject']}｜{calc.WEEKDAYS[c['weekday']]} {c['start']}–{c['end']}{who}"


def all_events() -> list[dict]:
    return calc.events(sch["classes"], sem, sch["holidays"], sch.get("changes", []), sch.get("cram_schools", []))


def no_perm():
    st.error("您沒有這個功能的權限。")
    st.stop()


# ---------------- 學生掃 QR：單題講解（不需登入，DEC-005） ----------------
_q = st.query_params.get("q")
if _q:
    import qr_links
    top_bar()
    rec = qr_links.by_code(_q)
    if not rec or not rec["enabled"]:
        st.title("單題講解")
        st.info("這題的講解暫不提供。")
        st.stop()
    # 只顯示章節名稱，不顯示題目內容
    where = ""
    try:
        import json as _json, qbank_ui as _qb
        _con = _qb.db()
        _row = _con.execute("select chapter_code, section_code from questions where id=?", (rec["question_id"],)).fetchone()
        _con.close()
        if _row:
            _ch = _json.loads((HERE / "qbank" / "chapters.json").read_text(encoding="utf-8"))
            for _g in _ch["grades"]:
                for _c in _g["chapters"]:
                    if _c["code"] == _row[0]:
                        where = f"{_g['key']}｜{_c['name']}"
                        for _s in _c["sections"]:
                            if _s["code"] == _row[1]:
                                where += f"｜{_s['name']}"
    except Exception:
        where = ""
    st.title("單題講解")
    st.caption(f"{where}　代碼 {rec['code']}" if where else f"代碼 {rec['code']}")
    vid = qr_links.youtube_id(rec["video_url"] or "")
    if not vid:
        st.info("這題的講解影片準備中，請稍後再掃一次。")
        st.stop()
    if not st.session_state.get(f"scanned_{rec['code']}"):
        qr_links.record_scan(rec["code"], st.query_params.get("c", ""))
        st.session_state[f"scanned_{rec['code']}"] = True
    st.video(f"https://www.youtube.com/watch?v={vid}")
    st.link_button("在 YouTube App 開啟", f"https://youtu.be/{vid}", width="stretch")
    st.stop()

# ---------------- 登入 ----------------
def get_cookie() -> str:
    try:
        v = st.context.cookies.get(security.COOKIE)
        return v if isinstance(v, str) else ""
    except Exception:
        return ""


def set_cookie(tok: str, days: int) -> None:
    import streamlit.components.v1 as components
    # cookie＋localStorage 雙存：手機「加到主畫面」或瀏覽器清掉 cookie 時，登入頁可從 localStorage 補回
    k, age = security.COOKIE, days * 86400
    ls = f"localStorage.setItem('{k}','{tok}')" if tok else f"localStorage.removeItem('{k}')"
    components.html(f"<script>try{{window.parent.document.cookie='{k}={tok}; path=/; max-age={age}; SameSite=Lax; Secure';"
                    f"{ls}}}catch(e){{}}</script>", height=0)


def restore_cookie() -> None:
    """登入頁：cookie 不見但 localStorage 還有憑證 → 寫回 cookie 並重新載入（只試一次）。"""
    import streamlit.components.v1 as components
    k = security.COOKIE
    components.html(f"<script>try{{const p=window.parent,t=localStorage.getItem('{k}');"
                    f"if(t&&!sessionStorage.getItem('ts_restored')&&!p.document.cookie.includes('{k}=')){{"
                    f"sessionStorage.setItem('ts_restored','1');"
                    f"p.document.cookie='{k}='+t+'; path=/; max-age={security.SESSION_DAYS * 86400}; SameSite=Lax; Secure';"
                    f"p.location.reload();}}}}catch(e){{}}</script>", height=0)


def logout() -> None:
    """登出：撤銷這台裝置的記住登入，清掉 cookie。"""
    tok = st.session_state.get("session_tok") or get_cookie()
    doc = store.load_users()
    u = next((x for x in doc["users"] if x["user_id"] == st.session_state.get("uid")), None)
    if u and tok:
        security.revoke_session(u, tok); store.save_users(doc)
    st.session_state.clear()
    st.session_state["logout_cookie"] = True
    st.rerun()


st.session_state.setdefault("uid", None)
_logging_out = st.session_state.pop("logout_cookie", False)
if _logging_out:
    set_cookie("", 0)
elif st.session_state.uid is None and (tok := get_cookie()):
    _u = security.resolve_session(store.load_users()["users"], tok)
    if _u:
        st.session_state.uid, st.session_state.session_tok = _u["user_id"], tok
if st.session_state.get("session_tok") and st.session_state.get("cookie_writes", 0) < 3:
    # 登入後前幾次畫面都寫一次（手機較慢，第一次的寫入元件可能還沒執行就被換頁）
    set_cookie(st.session_state.session_tok, security.SESSION_DAYS)
    st.session_state.cookie_writes = st.session_state.get("cookie_writes", 0) + 1
st.session_state.pop("new_session", None)
if st.session_state.uid is None:
    if not _logging_out:
        restore_cookie()
    top_bar()
    with st.container(key="ts_login"):
        st.markdown(f'<h2 style="text-align:center;color:{PRIMARY};margin:0">劉星數學教師系統</h2>'
                    '<p style="text-align:center;color:#555">課表・薪資・學生成績・備課</p>', unsafe_allow_html=True)
        with st.form("login"):
            uid = st.text_input("帳號或手機號碼", autocomplete="username")  # 讓手機密碼管理員（Face ID／指紋）認得
            pw = st.text_input("密碼", type="password", autocomplete="current-password")
            remember = st.checkbox("記住我（這台裝置 30 天內不用再登入）", value=True)
            if st.form_submit_button("登入", type="primary", width="stretch"):
                u, msg = authenticate(uid.strip(), pw)
                if u:
                    st.session_state.uid = u["user_id"]
                    if remember:
                        doc = store.set_actor(store.load_users(), u["user_id"])
                        du = next(x for x in doc["users"] if x["user_id"] == u["user_id"])
                        st.session_state.session_tok = security.create_session(du)
                        store.save_users(doc)
                        st.session_state.new_session = True
                    st.rerun()
                st.error(msg)
        with st.expander("忘記密碼"):
            st.caption("輸入帳號或手機號碼，系統會通知管理員幫您重設密碼。")
            fid = st.text_input("帳號或手機號碼", key="forgot_id")
            if st.button("通知管理員", key="forgot_go", disabled=not fid.strip()):
                st.info(security.request_reset(fid.strip()))
        if (store.load_users().get("settings") or {}).get("show_demo_hint", True):
            with st.expander("示範帳號（正式使用前請由系統管理員關閉此說明）"):
                st.markdown("密碼皆為 `1234`\n\n| 帳號 | 姓名 | 角色 |\n|---|---|---|\n"
                            "| liu | 劉星 | 老闆 |\n| ru | 儒星 | 執行長 |\n| kai | 凱星 | 教務長 |\n"
                            "| ming | 明星 | 跑課教師（高二、高三） |\n| zhen | 鎮星 | 跑課教師（國一、高一） |\n"
                            "| admin | 系統管理員 | 系統管理員 |")
    st.stop()

# 每次重新整理都從資料庫重讀，權限被調整後立即生效
users_doc = store.set_actor(store.load_users(), st.session_state.uid)  # 存檔時記錄是誰操作
USERS = users_doc["users"]
UBY = {u["user_id"]: u for u in USERS}
me = UBY.get(st.session_state.uid)
if not me or not me.get("active", True):  # 帳號被停用：立即登出，看不到任何內容
    st.session_state.clear()
    st.session_state["logout_cookie"] = True
    st.rerun()
if me.get("must_change"):  # 管理員建立或重設的密碼，第一次登入必須自行更改
    top_bar(me["name"])
    st.title("請先設定您自己的密碼")
    st.caption("這個帳號的密碼是由管理員設定的，為了安全，請改成只有您知道的密碼。")
    if password_form("force_pw", me, users_doc, "設定新密碼"):
        st.success("密碼已更新"); st.rerun()
    if st.button("登出"):
        logout()
    st.stop()
# ---------------- 個人顯示設定（字體大小、深淺色） ----------------
FONT_SIZES = {"小": 14, "標準": 16, "大": 18, "特大": 20}
THEMES = ["跟隨裝置", "淺色", "深色"]
UI = {"font": "標準", "theme": "跟隨裝置", **(me.get("ui") or {})}
_LIGHT = dict(bg="#ffffff", side="#f0f2f6", text="#1f2430", field="#ffffff", line="rgba(0,0,0,.18)")
_DARK = dict(bg="#0e1117", side="#1a1c24", text="#e8eaf0", field="#262730", line="rgba(255,255,255,.18)")


def _theme_css(c: dict) -> str:
    return (f".stApp,[data-testid=stAppViewContainer]{{background:{c['bg']} !important;color:{c['text']} !important}}"
            f"[data-testid=stSidebar]>div{{background:{c['side']} !important}}"
            f".stApp p,.stApp label,.stApp span,.stApp li,.stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp td,.stApp th{{color:{c['text']}}}"
            f".stApp input,.stApp textarea,.stApp [data-baseweb=select]>div{{background:{c['field']} !important;color:{c['text']} !important}}"
            f"[data-testid=stExpander] details,[data-testid=stVerticalBlockBorderWrapper]{{border-color:{c['line']} !important}}")


_css = f"html{{font-size:{FONT_SIZES.get(UI['font'], 16)}px}}"
if UI["theme"] == "淺色":
    _css += _theme_css(_LIGHT)
elif UI["theme"] == "深色":
    _css += _theme_css(_DARK)
st.markdown(f"<style>{_css}</style>", unsafe_allow_html=True)

sch = store.set_actor(store.load_school(), me["user_id"])
sem = sch["semester"]
TODAY = date.today()

# ---------------- 左側功能表 ----------------
MENU_GROUPS = [
    ("日常", [("🏠 今日", ("schedule_own", "roster_own", "roster_all")), ("💬 聯絡", None), ("🔔 通知", None)]),
    ("我的課務", [("📅 我的課表與薪資", "schedule_own"), ("🧾 薪資確認", ("schedule_own", "salary_all")),
              ("🧑‍🎓 班級學生與成績", ("roster_own", "roster_all")), ("🔁 調課代課", ("schedule_own", "schedule_edit"))]),
    ("教學", [("📚 備課模組", "prep_view"), ("📮 講義回報", ("prep_view", "report_review", "handout_edit")),
            ("📈 教學進度", ("schedule_own", "prep_manage")), ("📒 教學筆記", "prep_view"),
            ("📝 題庫系統", ("qbank", "qbank_admin"))]),
    ("課務管理", [("🗓️ 排課管理", ("schedule_edit", "scope_assign")), ("👥 教師與代課", "teacher_admin"),
              ("🏫 補習班資料庫", "school_db"), ("⚙️ 學期與假日設定", "calendar_edit")]),
    ("營運管理", [("💰 薪資總覽", "salary_all"), ("📊 儀表板", "dashboard_view"), ("📈 教師活動彙總", "dashboard_view"),
              ("📥 資料匯入", "data_import"), ("📜 操作紀錄", "perm_admin"), ("🔐 系統管理（權限）", "perm_admin")]),
]
MENU = [item for _, items in MENU_GROUPS for item in items]


def allowed(req) -> bool:
    if req is None:  # 所有登入者都可使用
        return True
    return any(has(me, p) for p in req) if isinstance(req, tuple) else has(me, req)


import comm_ui  # noqa: E402
import handout_ui  # noqa: E402
import ops_ui  # noqa: E402
CTX = comm_ui.Ctx(me=me, users=USERS, uby=UBY, sch=sch, has=has, grades_all=GRADES)
# 新頁面共用的資料與工具
H = SimpleNamespace(me=me, users=USERS, users_doc=users_doc, sch=sch, today=TODAY,
                    name=lambda u: UBY.get(u, {"name": u or "（系統）"})["name"], notify=comm_ui.notify,
                    handout_users=lambda g: comm_ui.handout_users(CTX, g))
PAY_TODO = ops_ui.pending_payroll(H)
# 已經有事務卡的頁面，相關通知不再重複計算（合併成一張卡）
COVERED = ({"🔁 調課代課"} if has(me, "schedule_edit") and any(c["status"] == "pending" and c["created_by"] != me["user_id"]
                                                          for c in sch.get("changes", [])) else set())     | ({"📮 講義回報"} if has(me, "report_review") and comm_ui.pending_reviews(CTX) else set())     | ({"🧾 薪資確認"} if PAY_TODO else set())
_TODO = (sum(1 for n in sch.get("notifs", []) if n["user_id"] == me["user_id"] and not n["read"] and n["page"] not in COVERED)
         + len(PAY_TODO)
         + (sum(c["status"] == "pending" and c["created_by"] != me["user_id"] for c in sch.get("changes", []))
            if has(me, "schedule_edit") else 0)
         + (comm_ui.pending_reviews(CTX) if has(me, "report_review") else 0)
         + (sum(r["status"] == "待處理" for r in sch.get("pw_requests", [])) if has(me, "perm_admin") else 0))
BADGE = {"💬 聯絡": comm_ui.chat_unread(CTX) + _TODO, "🔔 通知": comm_ui.notif_unread(CTX),
         "📮 講義回報": comm_ui.pending_reviews(CTX) if has(me, "report_review") else 0,
         "🧾 薪資確認": len(PAY_TODO)}

pages = [name for name, req in MENU if allowed(req)]
# ---- 網址路由：?p=<代號>。重新整理、書籤、傳連結都會回到同一頁 ----
SLUG = {"🏠 今日": "home", "💬 聯絡": "chat", "🔔 通知": "notify", "📅 我的課表與薪資": "schedule",
        "🧾 薪資確認": "pay-confirm", "🧑‍🎓 班級學生與成績": "students", "🔁 調課代課": "swap",
        "📚 備課模組": "prep", "📮 講義回報": "handout-report", "📈 教學進度": "progress", "📒 教學筆記": "notes",
        "📝 題庫系統": "qbank", "🗓️ 排課管理": "timetable", "👥 教師與代課": "teachers", "🏫 補習班資料庫": "schools",
        "⚙️ 學期與假日設定": "calendar", "💰 薪資總覽": "salary", "📊 儀表板": "dashboard", "📈 教師活動彙總": "activity",
        "📥 資料匯入": "import", "📜 操作紀錄": "audit", "🔐 系統管理（權限）": "admin"}
BY_SLUG = {v: k for k, v in SLUG.items()}
_url_page = BY_SLUG.get(st.query_params.get("p", ""))
if st.session_state.get("nav_to") in pages:  # 從通知或首頁跳轉
    st.session_state["menu"] = st.session_state.pop("nav_to")
elif _url_page in pages and _url_page != st.session_state.get("_routed"):  # 網址指定的頁（含上一頁／下一頁）
    st.session_state["menu"] = _url_page
top_bar(f"{me['name']}｜{role_label(me['role'])}｜{sem['name']}")
with st.sidebar:
    st.markdown(f"### {me['name']}")
    st.markdown(f'<span class="ts-badge" style="background:{ROLE_COLORS.get(me["role"], PRIMARY)}">'
                f'{role_label(me["role"])}</span>', unsafe_allow_html=True)
    if me.get("grades"):
        st.caption("授課範圍：" + "、".join(me["grades"]))
    st.divider()
    # 真正的選單狀態放在隱藏的 radio（key="menu"）；畫面上顯示分組收合的按鈕
    with st.container(key="menu_hidden"):
        page = st.radio("功能", pages, label_visibility="collapsed", key="menu",
                        format_func=lambda p: p + (f"　🔴 {BADGE[p]}" if BADGE.get(p) else "")) if pages else None

    def _go(p):
        st.session_state["menu"] = p
    for gname, items in MENU_GROUPS:
        its = [n for n, _ in items if n in pages]
        if not its:
            continue
        n_badge = sum(BADGE.get(n, 0) for n in its)
        with st.expander(f"{gname}" + (f"　🔴 {n_badge}" if n_badge else ""), expanded=page in its or gname == "日常"):
            for n in its:
                st.button(n + (f"　🔴 {BADGE[n]}" if BADGE.get(n) else ""), key=f"nav_{n}", on_click=_go, args=(n,),
                          type="primary" if n == page else "tertiary", width="stretch")
    st.divider()
    with st.expander("🎨 顯示設定"):
        f_sel = st.segmented_control("字體大小", list(FONT_SIZES), default=UI["font"], key="ui_font") or UI["font"]
        t_sel = st.segmented_control("外觀", THEMES, default=UI["theme"], key="ui_theme",
                                     format_func=lambda x: {"跟隨裝置": "自動"}.get(x, x)) or UI["theme"]
        if (f_sel, t_sel) != (UI["font"], UI["theme"]):
            me["ui"] = {"font": f_sel, "theme": t_sel}
            store.save_users(users_doc); st.rerun()
        st.caption("「自動」會跟著手機或電腦的深淺色設定。設定跟著帳號，換裝置登入也一樣。")
    with st.expander("🔑 修改密碼"):
        if password_form("self_pw", me, users_doc, "修改我的密碼"):
            st.success("密碼已更新")
    if st.button("登出", width="stretch"):
        logout()

if not page:
    st.info("您的帳號目前沒有任何功能權限，請聯絡系統管理員。")
    st.stop()
if st.query_params.get("p") != SLUG.get(page):  # 換頁 → 網址只留新頁代號（舊頁的參數清掉）
    st.query_params.from_dict({"p": SLUG.get(page, "home")})
st.session_state["_routed"] = page


def calendar_box():
    """課表訂閱到手機行事曆：個人專屬連結（由 App API 提供）＋一次性下載。"""
    import services
    with st.expander("📆 把課表加到手機行事曆"):
        api_base = (users_doc.get("settings") or {}).get("api_base", "").rstrip("/")
        tok = services.cal_token(users_doc, me["user_id"])
        st.markdown("**訂閱（自動同步，建議）**：課表、調課、代課、停課會自動更新，上課前 1 小時提醒。")
        if api_base:
            url = f"{api_base}/cal/{tok}.ics"
            st.code(url, language=None)
            st.caption("iPhone：設定 → 行事曆 → 帳號 → 加入帳號 → 其他 → 加入訂閱的行事曆 → 貼上連結。\n"
                       "Google 日曆（電腦版）：左側「其他日曆」＋ → 以網址新增 → 貼上連結，手機的 Google 日曆會一起同步。\n"
                       "⚠ 這個連結等同您的課表鑰匙，請勿分享；外流時可按下方重新產生。Google 日曆需要系統上線（HTTPS）後才能訂閱。")
            if st.button("重新產生連結（舊連結失效）", key="cal_renew"):
                services.cal_token(users_doc, me["user_id"], renew=True); st.rerun()
        else:
            st.caption("系統管理員尚未設定 App 伺服器網址（系統管理 → 系統設定），暫時無法訂閱；可先用下方一次性匯入。")
        st.markdown("**一次性匯入**：下載後用手機或電腦開啟，匯入目前的課表（之後的變動不會自動更新）。")
        st.download_button("下載課表行事曆檔（.ics）", services.calendar_ics(me["user_id"]).encode("utf-8"),
                           "我的課表.ics", "text/calendar", key="cal_dl")


# ================= 0. 今日（手機優先） =================
def day_label(x: date) -> str:
    n = (x - TODAY).days
    head = {0: "今天", 1: "明天", 2: "後天"}.get(n, f"{x:%m/%d}")
    return f"{head}（{calc.WEEKDAYS[x.weekday()]}）" if n in (0, 1, 2) else f"{head} {calc.WEEKDAYS[x.weekday()]}"


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _usage() -> dict:
    import filestore
    return filestore.usage()  # 每 6 小時查一次，避免一直呼叫雲端


def usage_box(compact: bool = True) -> None:
    """R2 檔案空間＋資料庫用量。高階主管與系統管理者可見；超過八成時醒目提醒。"""
    import filestore
    u = _usage()
    items = [("📁 檔案空間", u["files"], filestore.R2_FREE_GB, u["files_where"]),
             ("🗄️ 資料庫", u["db"], filestore.DB_FREE_GB, u["db_where"])]
    warn = [f"{n}已用 {v / 1e9 / cap:.0%}" for n, v, cap, _ in items if v is not None and v / 1e9 >= cap * filestore.WARN_RATIO]
    if compact and not warn:
        txt = "　｜　".join(f"{n} {v / 1e9:.2f} / {cap:g} GB" if v is not None else f"{n} 查詢失敗" for n, v, cap, _ in items)
        st.caption(f"💾 用量：{txt}（每 6 小時更新）")
        return
    if warn:
        st.error("⚠️ 雲端空間快滿了：" + "、".join(warn) + "。請封存舊講義／考卷到 Google 雲端，或評估升級方案。")
    c = st.columns(2)
    for col, (n, v, cap, where) in zip(c, items):
        with col:
            st.markdown(f"**{n}**　<small>{where}</small>", unsafe_allow_html=True)
            if v is None:
                st.caption("查詢失敗")
            else:
                st.progress(min(v / 1e9 / cap, 1.0), text=f"{v / 1e9:.2f} GB / {cap:g} GB（{v / 1e9 / cap:.0%}）")
    if u.get("files_n") is not None:
        st.caption(f"共 {u['files_n']} 個檔案；免費額度：R2 10 GB、資料庫以 0.5 GB 計。每 6 小時更新。")


def page_today():
    st.title(f"{me['name']}，您好")
    if has(me, "dashboard_view") or has(me, "perm_admin"):
        usage_box(compact=True)
    n_msg, n_ntf = BADGE.get("💬 聯絡", 0), BADGE.get("🔔 通知", 0)
    if n_msg or n_ntf:
        c1, c2 = st.columns(2)
        if c1.button(f"🔔 新通知 {n_ntf}", width="stretch", disabled=not n_ntf, key="td_ntf"):
            st.session_state["nav_to"] = "🔔 通知"; st.rerun()
        if c2.button(f"💬 未讀訊息 {n_msg}", width="stretch", disabled=not n_msg, key="td_msg"):
            st.session_state["nav_to"] = "💬 聯絡"; st.rerun()
    if PAY_TODO and not st.session_state.get("pay_later"):
        st.warning(f"🧾 {'、'.join(PAY_TODO)} 的上課堂數待確認。{ops_ui.PAY_DAY_HINT}")
        c1, c2 = st.columns(2)
        if c1.button("前往確認", key="td_pay", width="stretch"):
            st.session_state["nav_to"] = "🧾 薪資確認"; st.rerun()
        if c2.button("稍後提醒", key="td_pay_later", width="stretch"):
            st.session_state["pay_later"] = True; st.rerun()
    cls_by = {c["id"]: c for c in sch["classes"]}
    if has(me, "schedule_own"):
        import lessonlog_ui
        ALL = all_events()
        H.all_events = ALL
        mine_evs = calc.teacher_events(me["user_id"], ALL)
        evs = [e for e in mine_evs if TODAY <= e["date"] <= TODAY + timedelta(days=7)]
        evs.sort(key=lambda e: (e["date"], e["start"]))
        st.subheader("📍 接下來 7 天")
        if not evs:
            st.caption("接下來 7 天沒有課。")
        for e in evs:
            c = cls_by[e["class_id"]]
            k = next((k for k in sch["cram_schools"] if k["id"] == c["school_id"]), {})
            css, note = "", ""
            if e["off"]:
                css, note = "off", f"停課（{e['kind']}{'：' + e['note'] if e['note'] else ''}）"
            elif e["teacher_id"] != me["user_id"]:
                css, note = "off", f"由 {UBY.get(e['teacher_id'], {'name': ''})['name']} 代課"
            elif e["kind"] == "代課":
                css, note = "chg", f"幫 {UBY.get(e['orig_teacher'], {'name': ''})['name']} 代課"
            elif e["kind"] == "調課":
                css, note = "chg", f"調課（{e['note']}）"
            meta = "　".join(filter(None, [k.get("address", ""), f"窗口 {k.get('contact', '')} {k.get('contact_phone', '')}".strip()
                                           if k.get("contact") else ""]))
            st.markdown(f'<div class="ts-card {css}"><div class="when">{day_label(e["date"])}　{e["start"]}–{e["end"]}</div>'
                        f'<div class="what">{school_name(c)}｜{c["grade"]}{c["subject"]}　{len(class_students(c))} 人'
                        f'{"　<b>" + note + "</b>" if note else ""}</div>'
                        + (f'<div class="meta">{meta}</div>' if meta else "")
                        + (f'<div class="meta">⚠ {k["site_notes"]}</div>' if k.get("site_notes") else "")
                        + "</div>", unsafe_allow_html=True)
        with st.expander("📓 課後日誌（上完課填寫）"):
            st.caption("每次上完課填寫；存檔後可一鍵複製或用 LINE 分享到補習班群組。")
            lessonlog_ui.lesson_log(H, mine_evs, cls_by, school_name, class_students, TODAY)
        with st.expander("🗓️ 本週課表"):
            lessonlog_ui.week_calendar(H, mine_evs, cls_by, school_name, TODAY)

    if not (has(me, "roster_own") or has(me, "roster_all")):
        return
    if has(me, "roster_all"):  # 主管：看全團隊最近的課後日誌
        recent = sorted(sch.get("lesson_logs", []), key=lambda x: x.get("ts", ""), reverse=True)[:5]
        cls_all = {c["id"]: c for c in sch["classes"]}
        with st.expander(f"📚 團隊最近的課後日誌（{len(recent)}）"):
            if not recent:
                st.caption("還沒有老師填寫日誌。")
            for r in recent:
                c = cls_all.get(r["class_id"])
                if not c:
                    continue
                st.markdown(f"**{r['date'][5:].replace('-', '/')}　{school_name(c)}｜{c['grade']}{c['subject']}**　"
                            f"<small>{UBY.get(r.get('teacher_id'), {'name': ''})['name']} 老師</small>", unsafe_allow_html=True)
                st.caption("　".join(x for x in [f"📖 {r.get('progress', '')}" if r.get("progress") else "",
                                                 f"📝 {r.get('homework', '')}" if r.get("homework") else "",
                                                 f"💬 {r.get('situation', '')}" if r.get("situation") else ""] if x))
    if has(me, "roster_own") or has(me, "roster_all"):
        if st.button("✏️ 登記成績（段考／小考）", key="td_scores", width="stretch"):
            st.session_state["nav_to"] = "🧑‍🎓 班級學生與成績"; st.rerun()


def progress_box(tid: str) -> None:
    """授課進度：每個班到下一次段考前還剩幾堂可以上（已扣掉國定假日、補習班停課週、停課、他人代課）。"""
    exams = [w for w in calc.segment_windows(sem) if w["exam_date"] >= TODAY]
    mine = [c for c in sch["classes"] if c["teacher_id"] == tid]
    if not exams or not mine:
        return
    nxt = exams[0]
    evs = [e for e in all_events() if e["orig_teacher"] == tid and TODAY <= e["orig_date"] < nxt["exam_date"]]
    rows = []
    for c in mine:
        es = [e for e in evs if e["class_id"] == c["id"]]
        lost = [e for e in es if e["off"]]
        rows.append({"班級": class_label(c), "原排堂數": len(es), "停課": len(lost),
                     "實際可上": len(es) - len(lost),
                     "停課原因": "、".join(f"{e['orig_date']:%m/%d} {e['note'] or e['kind']}" for e in lost)})
    st.subheader(f"授課進度：距第 {nxt['no']} 次段考（{nxt['exam_date']:%m/%d}）")
    st.dataframe(pd.DataFrame(rows).style.map(lambda v: "color:#ef8f00;font-weight:700" if isinstance(v, int) and v > 0 else "",
                                              subset=["停課"]), hide_index=True, width="stretch")
    if any(r["停課"] for r in rows):
        st.warning("有停課的班級，段考前可上的堂數變少，請調整進度或申請補課（調課代課 → 調課）。")


def page_schedule():
    target = me
    if has(me, "schedule_all"):
        ts = teachers(USERS)
        ids = [u["user_id"] for u in ts]
        default = ids.index(me["user_id"]) if me["user_id"] in ids else 0
        tid = st.selectbox("查看教師", ids, index=default, format_func=lambda i: f"{UBY[i]['name']}（{role_label(UBY[i]['role'])}）")
        target = UBY[tid]
    st.title(f"{target['name']} 的本學期課表")
    st.caption(f"{sem['name']}：{sem['start']} ～ {sem['end']}｜遇國定假日當天停課、不計薪（補假照常上課）")
    if target["user_id"] == me["user_id"]:
        pass  # calendar_box()：手機行事曆（.ics）先隱藏，等手機 App／自有主機上線再開放
        staff_ui.my_availability(me, users_doc)
    tid = target["user_id"]
    mine = [c for c in sch["classes"] if c["teacher_id"] == tid]
    evs = calc.teacher_events(tid, all_events())
    if not mine and not evs:
        st.info("本學期尚未排課。")
        return
    show_pay = tid == me["user_id"] or has(me, "salary_all")
    rows = calc.teacher_month_rows(tid, all_events())
    c = st.columns(4)
    c[0].metric("班級數", len(mine))
    c[1].metric("每週段數", f"{len(mine)} 段", help="一週固定上幾個時段（平日晚＋週末早午晚，最多 11 段）")
    c[2].metric("停課／他人代課", f"{sum(r['off'] for r in rows)}／{sum(r['sub_out'] for r in rows)}")
    ym = TODAY.strftime("%Y-%m")
    c[3].metric(f"本月月薪預估（{TODAY.month} 月）", money(sum(r["amount"] for r in rows if r["month"] == ym)) if show_pay else "—",
                help=f"本學期合計預估：{money(sum(r['amount'] for r in rows))}" if show_pay else None)

    st.subheader("每週課表")
    tbl = pd.DataFrame([{"星期": calc.WEEKDAYS[x["weekday"]], "時間": f"{x['start']}–{x['end']}", "補習班": school_name(x),
                         "年級": x["grade"], "科目": x["subject"], "學生數": len(class_students(x)),
                         **({"每堂鐘點費": money(x["pay_per_session"])} if show_pay else {})}
                        for x in sorted(mine, key=lambda x: (x["weekday"], x["start"]))])
    if len(tbl):
        st.dataframe(tbl, hide_index=True, width="stretch")

    cls_by = {x["id"]: x for x in sch["classes"]}
    upcoming = []
    for e in evs:
        if TODAY <= e["date"] <= TODAY + timedelta(days=13):
            x = cls_by[e["class_id"]]
            if e["off"]:
                status = f"停課（{e['kind']}{'：' + e['note'] if e['note'] else ''}）"
            elif e["teacher_id"] != tid:
                status = f"由 {UBY.get(e['teacher_id'], {'name': e['teacher_id']})['name']} 代課"
            elif e["kind"] == "代課":
                status = f"幫 {UBY.get(e['orig_teacher'], {'name': ''})['name']} 代課"
            elif e["kind"] == "調課":
                status = f"調課（{e['note']}）"
            else:
                status = "上課"
            upcoming.append({"日期": f"{e['date']:%m/%d}（{calc.WEEKDAYS[e['date'].weekday()]}）", "_d": e["date"],
                             "時間": f"{e['start']}–{e['end']}", "補習班": school_name(x), "班級": f"{x['grade']}{x['subject']}",
                             "狀態": status})
    st.subheader("未來兩週")
    if upcoming:
        st.dataframe(pd.DataFrame(sorted(upcoming, key=lambda r: (r["_d"], r["時間"]))).drop(columns="_d"),
                     hide_index=True, width="stretch")
    else:
        st.caption("未來兩週沒有課（或不在學期期間）。")

    progress_box(target["user_id"])

    subs = sorted([e for e in all_events() if e["kind"] == "代課" and target["user_id"] in (e["teacher_id"], e["orig_teacher"])],
                  key=lambda e: e["date"])
    st.subheader("本學期代課")
    if not subs:
        st.caption("本學期沒有代課紀錄。")
    else:
        st.dataframe(pd.DataFrame([{"日期": f"{e['date']:%m/%d}（{calc.WEEKDAYS[e['date'].weekday()]}）",
                                    "時間": f"{e['start']}–{e['end']}", "班級": class_label(cls_by[e["class_id"]]),
                                    "類型": "代入（我去代課）" if e["teacher_id"] == target["user_id"] else "代出（別人代我）",
                                    "對象": UBY.get(e["orig_teacher"] if e["teacher_id"] == target["user_id"] else e["teacher_id"], {"name": ""})["name"],
                                    "鐘點": money(e["pay"]),
                                    "狀態": "已完成" if e["date"] < TODAY else "即將"} for e in subs]),
                     hide_index=True, width="stretch")

    if not show_pay:
        st.caption("您沒有查看其他教師薪資的權限。")
        return
    st.subheader("每月薪資預估")
    df = pd.DataFrame([{"月份": r["month"], "班級": class_label(cls_by[r["class_id"]]), "排定": r["scheduled"],
                        "停課": r["off"], "代出": r["sub_out"], "代入": r["sub_in"], "計薪堂數": r["paid"],
                        "金額": r["amount"], "備註": r["notes"]} for r in rows])
    summary = df.groupby("月份", as_index=False)[["排定", "停課", "代出", "代入", "計薪堂數", "金額"]].sum()
    summary["金額"] = summary["金額"].map(money)
    st.dataframe(summary, hide_index=True, width="stretch")
    months = list(summary["月份"])
    cur = TODAY.strftime("%Y-%m")
    m = st.selectbox("查看月份明細", months, index=months.index(cur) if cur in months else 0)
    det = df[df["月份"] == m].drop(columns="月份").copy()
    det["金額"] = det["金額"].map(money)
    st.dataframe(det, hide_index=True, width="stretch")
    st.caption("預估值：依每週固定上課日、國定假日與已核准的調課／代課／停課推算；待審核的申請不計入。")


# ================= 2. 班級學生與成績 =================
def new_student_id(k: dict, used: set) -> str:
    n = 1
    while f"{k['id']}S{n:03d}" in used:
        n += 1
    sid = f"{k['id']}S{n:03d}"
    used.add(sid)
    return sid


def roster_editor(k: dict, grade: str, key: str) -> bool:
    """編輯某補習班某年級的學生名單；按下儲存回傳 True。"""
    st.caption("直接點格子修改；在最下方空白列輸入姓名就能新增學生。改完請按「儲存名單」。要刪除學生請用下方「🗑️ 刪除學生」。")
    cols = ["id", "name", "school", "note"]  # 個資最小化：不收家長電話
    df = pd.DataFrame([s for s in k["students"] if s["grade"] == grade], columns=cols)
    ed = st.data_editor(df, num_rows="dynamic", hide_index=True, width="stretch", key=key,
                        column_config={"id": st.column_config.TextColumn("編號", disabled=True),
                                       "name": st.column_config.TextColumn("姓名", required=True),
                                       "school": st.column_config.TextColumn("就讀學校"),
                                       "note": st.column_config.TextColumn("備註")})
    cur = [s for s in k["students"] if s["grade"] == grade]
    with st.expander("🗑️ 刪除學生"):
        gone = st.multiselect("選擇要刪除的學生", [s["id"] for s in cur], key=f"del_{key}",
                              format_func=lambda i: next(f"{s['name']}（{s.get('school') or '—'}）" for s in cur if s["id"] == i))
        ok = st.checkbox("確認刪除（這些學生的成績會一起刪除，無法復原）", key=f"delok_{key}")
        if st.button(f"刪除 {len(gone)} 位學生", key=f"delgo_{key}", disabled=not (gone and ok)):
            k["students"] = [s for s in k["students"] if s["id"] not in set(gone)]
            for c in sch["classes"]:
                if c["school_id"] == k["id"]:
                    c["scores"] = {sid: v for sid, v in c.get("scores", {}).items() if sid not in set(gone)}
            store.save_school(sch)
            st.session_state.pop(key, None)
            st.success(f"已刪除 {len(gone)} 位學生"); return True
    if not st.button("儲存名單", type="primary", key=f"save_{key}"):
        return False
    used = {s["id"] for s in k["students"]}
    new = []
    for r in ed.fillna("").to_dict("records"):
        name = str(r["name"]).strip()
        if not name:
            continue
        new.append({"id": r["id"] or new_student_id(k, used), "grade": grade, "name": name,
                    "school": str(r["school"]).strip(), "note": str(r["note"]).strip()})
    k["students"] = [s for s in k["students"] if s["grade"] != grade] + new
    keep = {s["id"] for s in k["students"]}
    for c in sch["classes"]:  # 被移除的學生，成績一併清掉
        if c["school_id"] == k["id"]:
            c["scores"] = {sid: v for sid, v in c.get("scores", {}).items() if sid in keep}
    store.save_school(sch)
    st.success(f"已儲存，{grade} 共 {len(new)} 位學生")
    return True


def page_roster():
    st.title("班級學生與成績")
    pool = sch["classes"] if has(me, "roster_all") else [c for c in sch["classes"] if c["teacher_id"] == me["user_id"]]
    if not pool:
        st.info("目前沒有可管理的班級。")
        return
    cid = st.selectbox("選擇班級", [c["id"] for c in pool], key="ro_cls",
                       format_func=lambda i: class_label(next(c for c in pool if c["id"] == i), UBY if has(me, "roster_all") else None))
    cls = next(c for c in sch["classes"] if c["id"] == cid)
    # 權限再檢查一次（不只靠下拉選單）
    if not (has(me, "roster_all") or (has(me, "roster_own") and cls["teacher_id"] == me["user_id"])):
        no_perm()
    studs = class_students(cls)
    t1, t2 = st.tabs([f"學生名單（{len(studs)} 人）", "成績輸入"])

    with t1:
        st.caption(f"名單來自補習班資料庫：{school_name(cls)} 的 {cls['grade']} 學生（同補習班同年級的班級共用名單）。")
        k = next((k for k in sch["cram_schools"] if k["id"] == cls["school_id"]), None)
        if k is not None:
            if roster_editor(k, cls["grade"], key=f"stu_{cid}"):
                st.rerun()

    with t2:
        if not studs:
            st.info("請先建立學生名單。")
        else:
            score_entry(cls, studs)


EXAMS = ["第一次段考", "第二次段考", "第三次段考"]


def class_tests(cls: dict) -> list[str]:
    """這個班可以登記的成績項目：三次段考＋每次上課自動排一個小考（已上過的，新的在前）＋自訂項目。"""
    quiz = [f"{e['date']:%m/%d} 小考" for e in sorted(calc.sessions(cls, sem, sch["holidays"], sch.get("changes", [])),
                                                       key=lambda e: e["date"], reverse=True)
            if not e["off"] and e["date"] <= TODAY]
    extra = [a for a in cls.get("assessments", []) if a not in EXAMS and a not in quiz]
    return quiz + EXAMS + extra


def score_entry(cls: dict, studs: list) -> None:
    """唯一的成績登記窗口：選一個項目 → 逐一輸入（手機好按）；下方總表看全部。"""
    cid = cls["id"]
    scores = cls.setdefault("scores", {})
    tests = class_tests(cls)
    done = {a for v in scores.values() for a in v}
    a = st.selectbox("登記哪一項", tests, key=f"se_t_{cid}",
                     format_func=lambda x: x + ("　✅ 已登記" if x in done else ""))
    with st.form(f"se_form_{cid}_{a}"):
        st.caption(f"{len(studs)} 位學生；空白代表未登記（缺考或沒考）")
        vals = {}
        for s in studs:
            cur = scores.get(s["id"], {}).get(a)
            vals[s["id"]] = st.number_input(s["name"], min_value=0.0, max_value=100.0, step=1.0,
                                            value=float(cur) if cur is not None else None, key=f"se_{cid}_{a}_{s['id']}",
                                            placeholder="分數")
        ok = st.form_submit_button("儲存成績", type="primary", width="stretch")
    if ok:
        for sid, v in vals.items():
            row = scores.setdefault(sid, {})
            if v is None:
                row.pop(a, None)
            else:
                row[a] = int(v) if float(v).is_integer() else v
        cls["scores"] = {k: v for k, v in scores.items() if v}
        if a not in EXAMS and a not in cls.setdefault("assessments", []):
            cls["assessments"].append(a)
        store.save_school(sch)
        got = [v for v in vals.values() if v is not None]
        st.success(f"已儲存 {len(got)} 人" + (f"，平均 {sum(got) / len(got):.1f}" if got else ""))
    with st.expander("📊 成績總表（只列已登記的項目）"):
        cols = [x for x in tests[::-1] if x in done or x in EXAMS]
        df = pd.DataFrame([{"姓名": s["name"], **{x: scores.get(s["id"], {}).get(x) for x in cols}} for s in studs])
        st.dataframe(df, hide_index=True, width="stretch")
        if done:
            num = df[[x for x in cols if x in done]].apply(pd.to_numeric, errors="coerce")
            stat = num.agg(["count", "mean", "max", "min"]).T.round(1)
            stat.columns = ["已登錄人數", "平均", "最高", "最低"]
            st.dataframe(stat, width="stretch")
    with st.expander("＋ 自訂成績項目（例如模擬考）"):
        nm = st.text_input("名稱", placeholder="例：11 月模擬考", key=f"na_{cid}")
        if st.button("新增", key=f"add_a_{cid}") and nm.strip() and nm.strip() not in tests:
            cls.setdefault("assessments", []).append(nm.strip()); store.save_school(sch); st.rerun()


# ================= 3. 備課模組 =================
def video_box(v: dict):
    if v.get("video_url"):
        st.video(v["video_url"])
    else:
        st.markdown(f'<div class="ts-video">▶ 影片待上傳<div class="wm">{me["name"]} · {TODAY:%Y-%m-%d}</div></div>',
                    unsafe_allow_html=True)


def mock_svg() -> str:
    b64 = base64.b64encode((HERE / "assets" / "handout_mock.svg").read_bytes()).decode()
    return f'<img src="data:image/svg+xml;base64,{b64}" style="width:100%;max-width:760px;border-radius:12px">'


def page_prep():
    st.title("備課模組")
    full = has(me, "prep_all")
    grades = GRADES if full else [g for g in GRADES if g in (me.get("grades") or [])]
    if not grades:
        st.info("尚未指派授課範圍，請洽教務長。")
        return
    g = st.radio("年級", grades, horizontal=True)
    seen = st.session_state.setdefault("prep_seen", set())
    if g not in seen:  # 查看備課內容寫入操作紀錄（同一次登入每個年級記一次）
        seen.add(g)
        import audit
        audit.log(me["user_id"], "查看備課", f"prep/{g}", f"開放範圍：第 {sorted(calc.open_segments(sem, TODAY))} 次段考")
    wins = calc.segment_windows(sem)
    opened = calc.open_segments(sem, TODAY)
    off = sem.get("release_offset_days", 14)
    st.caption(f"開放規則：第 1 次段考範圍學期開始即開放；之後每次都在前一次段考前 {off} 天開放下一次的範圍。"
               + ("（您的權限不受開放時間限制）" if full else ""))
    tv, th = st.tabs(["🎬 備課影片", "📄 講義共備"])

    def seg_header(w):
        ok = w["no"] in opened
        tag = ('<span class="ts-tag" style="background:#d8f3dc;color:#1b4332">已開放</span>' if ok else
               f'<span class="ts-tag" style="background:#ffe5d9;color:#9d0208">🔒 {w["opens"]:%Y-%m-%d} 開放</span>')
        st.markdown(f"#### 第 {w['no']} 次段考範圍 {tag}<span style='color:#888;font-size:.85rem'>"
                    f"段考 {w['exam_date']:%m/%d}</span>", unsafe_allow_html=True)
        return ok or full

    with tv:
        for w in wins:
            if not seg_header(w):
                # 未開放：不送出任何單元名稱或影片資訊到瀏覽器
                st.markdown(f'<div class="ts-lock">此範圍將於 {w["opens"]:%Y-%m-%d} 開放（段考前 {off} 天）。</div>',
                            unsafe_allow_html=True)
                continue
            vs = [v for v in sch["videos"] if v["grade"] == g and v["segment"] == w["no"]]
            if not vs:
                st.caption("此範圍尚無影片。")
            for v in vs:
                with st.container(border=True):
                    a, b = st.columns([3, 2])
                    with a:
                        video_box(v)
                    with b:
                        st.markdown(f"**{v['title']}**")
                        st.caption(f"{v['subject']}｜單元：{v['unit']}｜約 {v['minutes']} 分鐘")
                        if v.get("note"):
                            st.caption(v["note"])

    with th:
        st.caption("講義電子檔線上閱讀：有「劉星數學」浮水印、不提供下載與列印，閱讀紀錄會留存。有錯誤請到「📮 講義回報」。")
        for w in wins:
            if not seg_header(w):
                st.markdown(f'<div class="ts-lock">此範圍講義將於 {w["opens"]:%Y-%m-%d} 開放。</div>', unsafe_allow_html=True)
                continue
            for h in [h for h in sch["handouts"] if h["grade"] == g and h["segment"] == w["no"]]:
                color = {"待建檔": "#adb5bd", "編寫中": "#f4a261", "已完成": "#2a9d8f"}.get(h["status"], "#adb5bd")
                ver = f"　{h['version']}" if h.get("version") else ""
                st.markdown(f'📄 {h["title"]} <span class="ts-badge" style="background:{color}">{h["status"]}</span>{ver}',
                            unsafe_allow_html=True)
                if h.get("file"):
                    if st.toggle("閱讀講義", key=f"hv_open_{h['id']}"):
                        handout_ui.viewer(H, h)
        with st.expander("講義共備示意（多人編輯的未來樣貌）"):
            st.markdown(mock_svg(), unsafe_allow_html=True)
        if has(me, "prep_manage") or has(me, "handout_edit"):
            with st.expander(f"🛠️ 講義版本管理（{g}）"):
                handout_ui.manage(H, g)

    if has(me, "prep_manage"):
        st.divider()
        with st.expander("🛠️ 管理備課內容（教務）"):
            st.markdown("**新增備課影片**")
            with st.form("add_video", clear_on_submit=True):
                c = st.columns(3)
                vg = c[0].selectbox("年級", GRADES, index=GRADES.index(g))
                vs_ = c[1].selectbox("段考範圍", [1, 2, 3], format_func=lambda n: f"第 {n} 次段考")
                vsub = c[2].selectbox("科目", sch["subjects"])
                unit = st.text_input("單元名稱")
                title = st.text_input("影片標題")
                url = st.text_input("影片網址（可先留空）")
                mins = st.number_input("長度（分鐘）", 1, 300, 20)
                if st.form_submit_button("新增影片", type="primary"):
                    if unit.strip() and title.strip():
                        sch["videos"].append({"id": store.next_id(sch["videos"], "V"), "grade": vg, "segment": vs_,
                                              "subject": vsub, "unit": unit.strip(), "title": title.strip(),
                                              "video_url": url.strip(), "minutes": int(mins), "note": ""})
                        store.save_school(sch); st.success("已新增"); st.rerun()
                    else:
                        st.error("單元名稱與影片標題必填")
            mine_v = [v for v in sch["videos"] if v["grade"] == g]
            if mine_v:
                st.markdown(f"**刪除影片（{g}）**")
                vid = st.selectbox("選擇影片", [v["id"] for v in mine_v],
                                   format_func=lambda i: next(f"第{v['segment']}次｜{v['title']}" for v in mine_v if v["id"] == i))
                if st.button("刪除這部影片", disabled=not st.checkbox("確認刪除影片")):
                    sch["videos"] = [v for v in sch["videos"] if v["id"] != vid]
                    store.save_school(sch); st.rerun()
            hs = [h for h in sch["handouts"] if h["grade"] == g]
            if hs:
                st.markdown(f"**講義狀態（{g}）**")
                hid = st.selectbox("講義", [h["id"] for h in hs], format_func=lambda i: next(h["title"] for h in hs if h["id"] == i))
                h = next(x for x in hs if x["id"] == hid)
                stt = st.selectbox("狀態", ["待建檔", "編寫中", "已完成"], index=["待建檔", "編寫中", "已完成"].index(h["status"]))
                if st.button("更新講義狀態"):
                    h["status"] = stt; store.save_school(sch); st.rerun()


# ================= 4. 題庫系統 =================
def page_qbank():
    import qbank_ui
    qbank_ui.page(me, has, GRADES)


# ================= 5. 排課管理 =================
def page_schedule_merged():
    """排課管理＝授課總覽與快速新增（老師＋補習班＋年級＋時段）＋班級細節修改。"""
    st.title("排課管理")
    t1, t2 = st.tabs(["🎯 授課總覽與新增", "🛠️ 班級細節（修改／刪除）"])
    with t1:
        page_scope()
    with t2:
        page_schedule_edit()


def page_schedule_edit():
    ts = teachers(USERS)
    if sch["classes"]:
        st.dataframe(pd.DataFrame([{"教師": UBY.get(c["teacher_id"], {"name": c["teacher_id"]})["name"], "補習班": school_name(c),
                                    "年級": c["grade"], "科目": c["subject"], "星期": calc.WEEKDAYS[c["weekday"]],
                                    "時間": f"{c['start']}–{c['end']}", "每堂鐘點費": money(c["pay_per_session"]),
                                    "學生數": len(class_students(c))} for c in sch["classes"]]),
                     hide_index=True, width="stretch")
    mode = st.radio("操作", ["新增班級", "修改／刪除班級"], horizontal=True)
    cls = None
    if mode == "修改／刪除班級":
        if not sch["classes"]:
            st.info("目前沒有班級。"); return
        cid = st.selectbox("選擇班級", [c["id"] for c in sch["classes"]],
                           format_func=lambda i: class_label(next(c for c in sch["classes"] if c["id"] == i), UBY))
        cls = next(c for c in sch["classes"] if c["id"] == cid)
    key = cls["id"] if cls else "new"
    ids = [u["user_id"] for u in ts]
    tid = st.selectbox("授課教師", ids, index=ids.index(cls["teacher_id"]) if cls and cls["teacher_id"] in ids else 0,
                       format_func=lambda i: f"{UBY[i]['name']}（{'、'.join(UBY[i].get('grades') or []) or '未限範圍'}）",
                       key=f"t_{key}")
    ks = [k for k in sch["cram_schools"] if k["status"] == "合作中" or (cls and k["id"] == cls["school_id"])]
    if not ks:
        st.warning("補習班資料庫沒有合作中的補習班，請先到「補習班資料庫」新增。"); return
    kids = [k["id"] for k in ks]
    kid = st.selectbox("補習班", kids, index=kids.index(cls["school_id"]) if cls and cls["school_id"] in kids else 0,
                       format_func=lambda i: next(k["name"] for k in ks if k["id"] == i), key=f"k_{key}")
    kgrades = next(k for k in ks if k["id"] == kid)["grades"]
    grade_opts = [g for g in GRADES if g in kgrades]
    if not grade_opts:
        st.warning("這個補習班還沒有設定合作年級，請到「補習班資料庫」調整。"); return
    with st.form(f"cls_{key}"):
        c = st.columns(3)
        gi = grade_opts.index(cls["grade"]) if cls and cls["grade"] in grade_opts else 0
        grade = c[0].selectbox("年級（補習班合作年級）", grade_opts, index=gi)
        subj = c[1].selectbox("科目", sch["subjects"], index=sch["subjects"].index(cls["subject"]) if cls and cls["subject"] in sch["subjects"] else 0)
        wd = c[2].selectbox("星期", range(7), index=cls["weekday"] if cls else 0, format_func=lambda i: calc.WEEKDAYS[i])
        c = st.columns(3)
        stt = c[0].selectbox("開始", TIMES, index=TIMES.index(cls["start"]) if cls and cls["start"] in TIMES else TIMES.index("19:00"))
        end = c[1].selectbox("結束", TIMES, index=TIMES.index(cls["end"]) if cls and cls["end"] in TIMES else TIMES.index("21:00"))
        pay = c[2].number_input("每堂鐘點費（元）", 0, 100000, int(cls["pay_per_session"]) if cls else 1500, step=100)
        size = st.number_input("班級人數（團課未逐一建檔時填寫；與名單人數取大者）", 0, 1000,
                               int(cls.get("size") or 0) if cls else 0, step=5)
        save = st.form_submit_button("儲存", type="primary")
    if save:
        if end <= stt:
            st.error("結束時間必須晚於開始時間"); return
        clash = [x for x in sch["classes"] if x["teacher_id"] == tid and x["weekday"] == wd and (not cls or x["id"] != cls["id"])
                 and not (end <= x["start"] or stt >= x["end"])]
        if clash:
            st.error("與這位教師既有課程撞期：" + "；".join(class_label(x) for x in clash)); return
        fields = {"teacher_id": tid, "school_id": kid, "grade": grade, "subject": subj, "weekday": wd,
                  "start": stt, "end": end, "pay_per_session": int(pay), "size": int(size)}
        if cls:
            cls.update(fields)
        else:
            sch["classes"].append({"id": store.next_id(sch["classes"], "C"), **fields,
                                   "assessments": ["第一次段考", "第二次段考", "第三次段考"], "scores": {}})
        store.save_school(sch); sync_grades(); st.success("已儲存"); st.rerun()
    if cls:
        st.divider()
        ok = st.checkbox("確認刪除此班級（此班成績與調課代課紀錄會一起刪除；補習班的學生名單保留）")
        if st.button("刪除班級", disabled=not ok):
            sch["classes"] = [x for x in sch["classes"] if x["id"] != cls["id"]]
            sch["changes"] = [x for x in sch.get("changes", []) if x["class_id"] != cls["id"]]
            store.save_school(sch); st.rerun()


# ================= 6. 授課範圍指派 =================
def sync_grades() -> None:
    """授課範圍＝老師所有班級的年級（自動）＋幹部額外開放的備課年級。排課後自動補上，不用另外選。"""
    changed = False
    for u in teachers(USERS):
        need = {c["grade"] for c in sch["classes"] if c["teacher_id"] == u["user_id"]}
        cur = u.get("grades") or []
        if not need <= set(cur):
            u["grades"] = [g for g in GRADES if g in need | set(cur)]; changed = True
    if changed:
        store.save_users(users_doc)


def page_scope():
    sync_grades()
    st.caption("直接新增「哪位老師、在哪間補習班、教哪個年級」，系統會自動建立班級並開放該年級的備課內容。")
    ts = teachers(USERS)
    ks = [k for k in sch["cram_schools"] if k["status"] == "合作中"]

    st.subheader("總覽：老師目前教的年級")
    used = [g for g in GRADES if any(c["grade"] == g for c in sch["classes"]) or any(g in (u.get("grades") or []) for u in ts)]
    rows = []
    for u in ts:
        r = {"教師": u["name"]}
        for g in used:
            cs = [school_name(c) for c in sch["classes"] if c["teacher_id"] == u["user_id"] and c["grade"] == g]
            r[g] = "、".join(dict.fromkeys(cs)) if cs else ("（僅備課）" if g in (u.get("grades") or []) else "")
        r["班級數"] = sum(c["teacher_id"] == u["user_id"] for c in sch["classes"])
        rows.append(r)
    st.dataframe(pd.DataFrame(rows).style.map(lambda v: "background-color:rgba(46,125,50,.35)" if v and v != "（僅備課）" else
                                              ("background-color:rgba(239,143,0,.25)" if v == "（僅備課）" else ""), subset=used),
                 hide_index=True, width="stretch")
    st.caption("格子內是補習班名稱；「（僅備課）」表示沒有班級、但幹部額外開放這個年級的備課內容。")

    st.subheader("＋ 新增授課")
    if not ks:
        st.warning("補習班資料庫沒有合作中的補習班，請先到「補習班資料庫」新增。"); return
    c = st.columns(3)
    tid = c[0].selectbox("老師", [u["user_id"] for u in ts], format_func=lambda i: UBY[i]["name"], key="sc_t")
    kid = c[1].selectbox("補習班", [k["id"] for k in ks], format_func=lambda i: next(k["name"] for k in ks if k["id"] == i), key="sc_k")
    kg = [g for g in GRADES if g in next(k for k in ks if k["id"] == kid)["grades"]] or GRADES
    grade = c[2].selectbox("年級", kg, key="sc_g")
    kobj = next(k for k in ks if k["id"] == kid)
    c = st.columns([2, 1])
    slot = c[0].selectbox("時段", calc.SLOTS, index=0, key="sc_slot",
                          format_func=lambda s: f"{calc.slot_label(*s)}　{'–'.join(calc.slot_time(kobj, *s))}")
    pay = c[1].number_input("每堂鐘點費", 0, 100000, 1500, step=100, key="sc_p")
    wd, period = slot
    stt, end = calc.slot_time(kobj, wd, period)
    st.caption("時段的實際上下課時間依補習班設定（補習班資料庫 → 🕘 時段設定）；個別班級要微調可到「排課管理」。")
    st.markdown(f"👉 **{UBY[tid]['name']} 老師**　在 **{kobj['name']}**　教 **{grade}**"
                f"　每{calc.slot_label(wd, period)} {stt}–{end}")
    err = "結束時間必須晚於開始時間" if end <= stt else ""
    clash = [x for x in sch["classes"] if x["teacher_id"] == tid and x["weekday"] == wd
             and not (end <= x["start"] or stt >= x["end"])]
    if not err and clash:
        err = (f"時間重疊：{UBY[tid]['name']} 老師每{calc.WEEKDAYS[wd]} 已經有課 —— "
               + "；".join(f"{school_name(x)} {x['grade']}{x['subject']} {x['start']}–{x['end']}" for x in clash)
               + f"，和要新增的 {stt}–{end} 重疊。請換星期或時間。")
    if err:
        st.warning(err)
    cur = sorted([x for x in sch["classes"] if x["teacher_id"] == tid], key=lambda x: (x["weekday"], x["start"]))
    with st.expander(f"📅 {UBY[tid]['name']} 老師目前每週的課（{len(cur)} 班）", expanded=bool(clash)):
        if not cur:
            st.caption("目前沒有排課。")
        else:
            cids = {x["id"] for x in clash}
            st.dataframe(pd.DataFrame([{"星期": calc.WEEKDAYS[x["weekday"]], "時間": f"{x['start']}–{x['end']}",
                                        "補習班": school_name(x), "年級": x["grade"], "科目": x["subject"],
                                        "狀態": "⚠️ 與新增時段重疊" if x["id"] in cids else ""} for x in cur])
                         .style.apply(lambda r: ["background-color:rgba(239,143,0,.3)" if r["狀態"] else "" for _ in r], axis=1),
                         hide_index=True, width="stretch")
    if st.button("新增授課", type="primary", disabled=bool(err), key="sc_go"):
        sch["classes"].append({"id": store.next_id(sch["classes"], "C"), "teacher_id": tid, "school_id": kid, "grade": grade,
                               "subject": sch["subjects"][0] if sch["subjects"] else "數學", "weekday": wd, "slot": period, "start": stt,
                               "end": end, "pay_per_session": int(pay), "size": 0,
                               "assessments": ["第一次段考", "第二次段考", "第三次段考"], "scores": {}})
        store.save_school(sch); sync_grades()
        comm_ui.notify(sch, [tid], "新增授課", f"{next(k['name'] for k in ks if k['id'] == kid)}｜{grade}｜每{calc.WEEKDAYS[wd]} {stt}–{end}",
                       "📅 我的課表與薪資")
        store.save_school(sch)
        st.success("已新增，老師的課表與備課範圍已自動更新"); st.rerun()

    with st.expander("進階：額外開放備課年級（沒有班級、但要先看備課內容，例如新老師培訓）"):
        tid2 = st.selectbox("老師", [u["user_id"] for u in ts], format_func=lambda i: UBY[i]["name"], key="sc_t2")
        u = UBY[tid2]
        auto = {c["grade"] for c in sch["classes"] if c["teacher_id"] == tid2}
        extra = st.multiselect("額外年級", [g for g in GRADES if g not in auto],
                               default=[g for g in (u.get("grades") or []) if g not in auto], key=f"sc_x_{tid2}")
        st.caption("有班級的年級會自動開放：" + ("、".join(g for g in GRADES if g in auto) or "（目前沒有班級）"))
        if st.button("儲存", key="sc_x_go"):
            u["grades"] = [g for g in GRADES if g in auto or g in extra]
            store.save_users(users_doc); st.success("已儲存"); st.rerun()


# ================= 7. 學期與假日設定 =================
def page_calendar():
    st.title("學期與假日設定")
    with st.form("sem"):
        name = st.text_input("學期名稱", sem["name"])
        c = st.columns(2)
        s = c[0].date_input("學期開始", calc.d(sem["start"]))
        e = c[1].date_input("學期結束", calc.d(sem["end"]))
        ex = sorted(sem["exams"], key=lambda x: x["no"])
        c = st.columns(3)
        dates = [c[i].date_input(f"第 {x['no']} 次段考", calc.d(x["date"])) for i, x in enumerate(ex)]
        off = st.number_input("提前開放天數（段考前幾天開放下一次範圍）", 0, 60, int(sem.get("release_offset_days", 14)))
        if st.form_submit_button("儲存學期設定", type="primary"):
            if not (s < dates[0] < dates[1] < dates[2] <= e):
                st.error("日期順序需為：學期開始 < 第一次 < 第二次 < 第三次段考 ≤ 學期結束")
            else:
                sem.update(name=name.strip() or sem["name"], start=s.isoformat(), end=e.isoformat(),
                           release_offset_days=int(off),
                           exams=[{"no": i + 1, "date": dd.isoformat()} for i, dd in enumerate(dates)])
                store.save_school(sch); st.success("已儲存"); st.rerun()
    st.subheader("備課開放時程")
    preview = st.date_input("以此日期預覽（只影響下表，不改變實際開放）", TODAY)
    st.dataframe(pd.DataFrame([{"範圍": f"第 {w['no']} 次段考", "段考日期": w["exam_date"], "開放日": w["opens"],
                                "預覽日狀態": "已開放" if preview >= w["opens"] else "未開放"} for w in calc.segment_windows(sem)]),
                 hide_index=True, width="stretch")

    st.subheader("國定假日（停課、不計薪）")
    st.caption("補假、彈性放假列在表中供參考，系統不會因此停課。示範資料依法規推算，尚未與人事行政總處公告逐日核對，請以官方行事曆為準。")
    hdf = pd.DataFrame(sch["holidays"])
    hdf["date"] = pd.to_datetime(hdf["date"]).dt.date
    ed = st.data_editor(hdf, num_rows="dynamic", hide_index=True, width="stretch", key="hol",
                        column_config={"date": st.column_config.DateColumn("日期", required=True, format="YYYY-MM-DD"),
                                       "name": st.column_config.TextColumn("名稱", required=True)})
    if st.button("儲存國定假日", type="primary"):
        rows = [{"date": r["date"].isoformat() if hasattr(r["date"], "isoformat") else str(r["date"]),
                 "name": str(r["name"]).strip()} for r in ed.dropna().to_dict("records") if str(r["name"]).strip()]
        sch["holidays"] = sorted(rows, key=lambda r: r["date"])
        store.save_school(sch); st.success(f"已儲存 {len(rows)} 天"); st.rerun()


# ================= 8. 薪資總覽 =================
def page_salary_all():
    st.title("薪資總覽")
    st.caption("依課表與國定假日推算的預估值。")
    rows, evs = [], all_events()
    for u in teachers(USERS):
        for r in calc.teacher_month_rows(u["user_id"], evs):
            rows.append({"教師": u["name"], "月份": r["month"], "金額": r["amount"], "停課": r["off"],
                         "代出": r["sub_out"], "代入": r["sub_in"], "計薪堂數": r["paid"]})
    if not rows:
        st.info("尚無排課。"); return
    df = pd.DataFrame(rows)
    pv = df.pivot_table(index="教師", columns="月份", values="金額", aggfunc="sum", fill_value=0)
    pv["學期合計"] = pv.sum(axis=1)
    st.dataframe(pv.map(money), width="stretch")
    st.metric("全體學期薪資預估", money(int(pv["學期合計"].sum())))
    st.subheader("堂數")
    st.dataframe(df.groupby("教師")[["計薪堂數", "停課", "代出", "代入"]].sum(), width="stretch")

    # 依補習班看總支出：每一堂實際上課（不含停課）的鐘點，算到該班所屬的補習班
    st.subheader("🏫 各補習班總支出（教師鐘點）")
    cls_by = {c["id"]: c for c in sch["classes"]}
    srows = [{"補習班": school_name(cls_by[e["class_id"]]), "月份": f"{e['date']:%Y-%m}", "教師": UBY.get(e["teacher_id"], {"name": e["teacher_id"]})["name"],
              "金額": e["pay"], "堂數": 1} for e in evs if not e["off"] and e["class_id"] in cls_by]
    if not srows:
        st.caption("尚無資料。"); return
    sdf = pd.DataFrame(srows)
    spv = sdf.pivot_table(index="補習班", columns="月份", values="金額", aggfunc="sum", fill_value=0)
    spv["學期合計"] = spv.sum(axis=1)
    st.caption("教師鐘點（依課表推算）")
    st.dataframe(spv.map(money), width="stretch")

    # 本學期各補習班總支出：教師鐘點（自動）＋書本費（人數×單價，可改）＋其他支出（可改）
    st.markdown("**本學期總支出**（管理層可雙擊白色欄位修改，改完按「儲存」）")
    can_edit = has(me, "salary_all")
    key = sem["name"]
    rows = []
    for k in sch["cram_schools"]:
        n_stu = max(len(k.get("students", [])),
                    sum(int(c.get("size") or 0) for c in sch["classes"] if c["school_id"] == k["id"]))
        cost = (k.get("costs") or {}).get(key, {})
        people = int(cost.get("people") or n_stu)
        fee = int(cost.get("book_fee") or 0)
        pay = int(sdf[sdf["補習班"] == k["name"]]["金額"].sum())
        rows.append({"_id": k["id"], "補習班": k["name"], "教師鐘點": pay, "學生人數": people, "書本費／人": fee,
                     "書本費小計": people * fee, "其他支出": int(cost.get("other") or 0), "其他支出說明": cost.get("other_note", ""),
                     "總支出": pay + people * fee + int(cost.get("other") or 0)})
    cdf = pd.DataFrame(rows)
    ro = lambda lab: st.column_config.NumberColumn(lab, format="NT$ %d", disabled=True)  # noqa: E731
    ed = st.data_editor(cdf, hide_index=True, width="stretch", key=f"cost_{key}", disabled=not can_edit,
                        column_config={"_id": None, "補習班": st.column_config.TextColumn("補習班", disabled=True),
                                       "教師鐘點": ro("教師鐘點"), "書本費小計": ro("書本費小計（人數×單價）"), "總支出": ro("總支出"),
                                       "學生人數": st.column_config.NumberColumn("學生人數", min_value=0, step=1,
                                                                             help="預設為名單人數或班級人數，可手動改"),
                                       "書本費／人": st.column_config.NumberColumn("書本費／人", min_value=0, step=10, format="NT$ %d"),
                                       "其他支出": st.column_config.NumberColumn("其他支出", min_value=0, step=100, format="NT$ %d"),
                                       "其他支出說明": st.column_config.TextColumn("其他支出說明")})
    st.metric("全部補習班本學期總支出", money(int((ed["教師鐘點"] + ed["學生人數"] * ed["書本費／人"] + ed["其他支出"]).sum())))
    if can_edit and st.button("儲存", type="primary", key="cost_save"):
        for r in ed.to_dict("records"):
            k = next(x for x in sch["cram_schools"] if x["id"] == r["_id"])
            k.setdefault("costs", {})[key] = {"people": int(r["學生人數"] or 0), "book_fee": int(r["書本費／人"] or 0),
                                             "other": int(r["其他支出"] or 0), "other_note": str(r["其他支出說明"] or "")}
        store.save_school(sch); st.success("已儲存"); st.rerun()
    st.caption("書本費小計＝學生人數×書本費／人；學生人數預設取名單人數與班級人數較大者，可改。按「儲存」後總支出才會更新。")

    k = st.selectbox("看某間補習班的明細", sorted(sdf["補習班"].unique()), key="sal_school")
    one = sdf[sdf["補習班"] == k]
    c = st.columns(3)
    c[0].metric(f"{k}｜學期總支出", money(int(one["金額"].sum())))
    c[1].metric("本月支出", money(int(one[one["月份"] == TODAY.strftime("%Y-%m")]["金額"].sum())))
    c[2].metric("上課堂數", int(one["堂數"].sum()))
    st.dataframe(one.groupby(["教師", "月份"], as_index=False)[["堂數", "金額"]].sum()
                 .assign(金額=lambda x: x["金額"].map(money)), hide_index=True, width="stretch")
    st.caption("代課的堂次算在原班級的補習班、金額付給代課老師；停課（含國定假日、補習班停課週）不計。")


# ================= 調課代課 =================
CHANGE_TYPES = ["調課", "代課", "停課"]
STATUS_LABEL = {"pending": "待審核", "approved": "已核准", "rejected": "已駁回", "cancelled": "已撤回"}


def change_people(c: dict, cls_by: dict) -> set:
    """跟這筆異動有關的人：申請人、原授課教師、代課教師。"""
    cls = cls_by.get(c["class_id"]) or {}
    return {x for x in (c.get("created_by"), cls.get("teacher_id"), c.get("substitute_id")) if x}


def change_reviewers() -> list:
    return [u["user_id"] for u in USERS if u.get("active", True) and has(u, "schedule_edit")]


def change_form(cls: dict, day: date, typ: str, hm: dict, evs: list, prefix: str, old: dict | None = None):
    """調課／代課／停課的欄位；回傳（欄位, 錯誤訊息）。新增與編輯共用。"""
    old = old or {}
    rec = {"new_date": "", "new_start": "", "new_end": "", "substitute_id": "", "pay": 0}
    err = None
    if typ == "調課":
        st.markdown("**更換後的上課時間**")
        c = st.columns(3)
        nd0 = date.fromisoformat(old["new_date"]) if old.get("new_date") else day + timedelta(days=1)
        ns0, ne0 = old.get("new_start") or cls["start"], old.get("new_end") or cls["end"]
        nd = c[0].date_input("新日期", nd0, key=f"{prefix}_nd")
        ns = c[1].selectbox("開始", TIMES, index=TIMES.index(ns0) if ns0 in TIMES else 0, key=f"{prefix}_ns")
        ne = c[2].selectbox("結束", TIMES, index=TIMES.index(ne0) if ne0 in TIMES else 0, key=f"{prefix}_ne")
        rec.update(new_date=nd.isoformat(), new_start=ns, new_end=ne)
        st.caption(f"原時間：{day:%m/%d}（{calc.WEEKDAYS[day.weekday()]}）{cls['start']}–{cls['end']}　→　"
                   f"新時間：{nd:%m/%d}（{calc.WEEKDAYS[nd.weekday()]}）{ns}–{ne}")
        if ne <= ns:
            err = "結束時間必須晚於開始時間"
        elif nd in hm:
            err = f"新日期 {nd} 是國定假日（{hm[nd]}）"
        elif clash := calc.conflicts(cls["teacher_id"], nd, ns, ne, evs, skip=(cls["id"], day)):
            err = "新時段與教師其他課程衝突：" + "；".join(class_label(next(x for x in sch["classes"] if x["id"] == e["class_id"])) for e in clash)
    elif typ == "代課":
        if day in hm:
            err = "原上課日是國定假日，本來就停課，不需要代課"
        show_all = st.checkbox("顯示所有教師（預設只列授課範圍包含此年級者）", key=f"{prefix}_all")
        cand = [u for u in teachers(USERS) if u["user_id"] != cls["teacher_id"]
                and (show_all or u["role"] != "teacher" or cls["grade"] in (u.get("grades") or []))]
        if not cand:
            st.warning("沒有符合的代課教師，可勾選「顯示所有教師」。")
            err = err or "請選擇代課教師"
        else:
            ids = [u["user_id"] for u in cand]
            sub = st.selectbox("找哪位老師代課", ids, index=ids.index(old["substitute_id"]) if old.get("substitute_id") in ids else 0,
                               key=f"{prefix}_sub",
                               format_func=lambda i: f"{UBY[i]['name']} 老師（{'、'.join(UBY[i].get('grades') or []) or role_label(UBY[i]['role'])}）")
            pay = int(cls["pay_per_session"])  # 代課鐘點固定＝這堂課原本的鐘點，不可更改
            rec.update(substitute_id=sub, pay=pay)
            st.caption(f"代課鐘點：{money(pay)}（依這堂課的鐘點，不可更改）")
            st.caption(f"👉 找 **{UBY[sub]['name']} 老師** 代 {day:%m/%d} {cls['start']}–{cls['end']} 的課")
            if not err and calc.conflicts(sub, day, cls["start"], cls["end"], evs):
                err = "代課教師當天這個時段已有課"
    elif day in hm:
        err = "原上課日是國定假日，本來就停課"
    return rec, err


def page_changes():
    st.title("調課代課")
    admin = has(me, "schedule_edit")
    changes = sch.setdefault("changes", [])
    hm = calc.holiday_map(sch["holidays"])
    evs = all_events()
    cls_by = {c["id"]: c for c in sch["classes"]}
    st.caption("調課（含國定假日補課）：該堂移到新時間，照常計薪。代課：該堂薪資改算給代課教師。停課：該堂不計薪。"
               + ("您送出的異動會直接生效。" if admin else "送出後需經教務審核，核准後才會反映在課表與薪資。"))
    if msg := st.session_state.pop("chg_flash", None):
        st.success(msg)

    pool = sch["classes"] if admin else [c for c in sch["classes"] if c["teacher_id"] == me["user_id"]]
    mine_all = [c for c in changes if admin or me["user_id"] in change_people(c, cls_by)]
    my_open = [c for c in changes if c["created_by"] == me["user_id"] and c["status"] == "pending"]
    t_new, t_mine, t_list = st.tabs(["＋ 新增申請", f"📋 我的申請（{len(my_open)} 筆待審）", "全部紀錄" + ("與審核" if admin else "")])
    with t_new:
        if not pool:
            st.info("目前沒有可以異動的班級。")
        else:
            cid = st.selectbox("班級", [c["id"] for c in pool],
                               format_func=lambda i: class_label(cls_by[i], UBY), key="chg_cls")
            cls = cls_by[cid]
            taken = {c["date"] for c in changes if c["class_id"] == cid and c["status"] in ("pending", "approved")}
            dates = [x for x in calc.session_dates(cls, sem) if x.isoformat() not in taken]
            if not st.checkbox("顯示已經過去的日期（補登用）", key="chg_past"):
                dates = [x for x in dates if x >= TODAY] or dates
            if not dates:
                st.info("這個班本學期每一堂都已經有異動紀錄。")
            else:
                up = next((i for i, x in enumerate(dates) if x >= TODAY), 0)
                day = st.selectbox("原上課日", dates, index=up, key="chg_day",
                                   format_func=lambda x: f"{x:%Y-%m-%d}（{calc.WEEKDAYS[x.weekday()]}）" + (f"　{hm[x]}" if x in hm else ""))
                typ = st.radio("異動類型", CHANGE_TYPES, horizontal=True, key="chg_type")
                rec, err = change_form(cls, day, typ, hm, evs, "chg")
                reason = st.text_input("原因", key="chg_reason")
                notified = st.checkbox("我已通知補習班", key="chg_notified")
                if not err and typ == "調課" and (dup := next((c for c in changes if c["class_id"] == cid and c["type"] == "調課"
                                                            and c["status"] in ("pending", "approved")
                                                            and (c["new_date"], c["new_start"]) == (rec["new_date"], rec["new_start"])), None)):
                    err = f"這個新時間已經有一筆調課（{dup['id']}，{STATUS_LABEL[dup['status']]}），請勿重複送出"
                if err:
                    st.warning(err)
                if st.button("送出" if not admin else "登記（直接生效）", type="primary", disabled=bool(err), key="chg_go"):
                    rec.update(id=store.next_id(changes, "X"), class_id=cid, date=day.isoformat(), type=typ, reason=reason.strip(),
                               status="approved" if admin else "pending", created_by=me["user_id"],
                               created_at=TODAY.isoformat(), reviewed_by=me["user_id"] if admin else "",
                               school_notified=notified, school_notified_by=me["user_id"] if notified else "")
                    changes.append(rec)
                    info = change_text(rec, cls_by, plain=True)
                    if admin:
                        comm_ui.notify(sch, change_people(rec, cls_by) - {me["user_id"]}, f"課程異動：{typ}", info, "📅 我的課表與薪資")
                    else:
                        comm_ui.notify(sch, change_reviewers(), f"新的{typ}申請待審核", f"{me['name']}｜{info}", "🔁 調課代課")
                    store.save_school(sch)
                    for k in ("chg_reason", "chg_notified"):
                        st.session_state.pop(k, None)
                    st.session_state["chg_flash"] = (f"✅ 已登記 {rec['id']}：{info}" if admin else
                                                     f"✅ 已送出 {rec['id']}：{info}。可到「我的申請」查看、編輯或撤回，請勿重複送出。")
                    st.rerun()

    with t_mine:
        own = sorted([c for c in changes if c["created_by"] == me["user_id"]], key=lambda c: c["created_at"], reverse=True)
        if not own:
            st.caption("您還沒有送出過申請。")
        for c in own:
            cls = cls_by.get(c["class_id"])
            with st.container(border=True):
                st.markdown(f"`{c['id']}`　**{STATUS_LABEL.get(c['status'], c['status'])}**　{school_flag(c)}\n\n"
                            + change_text(c, cls_by))
                st.caption(f"送出日：{c['created_at']}" + (f"｜審核：{UBY.get(c['reviewed_by'], {'name': c['reviewed_by']})['name']}"
                                                         if c.get("reviewed_by") and c["status"] != "pending" else ""))
                if c["status"] == "pending" and cls:
                    with st.expander("✏️ 編輯"):
                        day = date.fromisoformat(c["date"])
                        upd, err = change_form(cls, day, c["type"], hm, evs, f"ed_{c['id']}", old=c)
                        r2 = st.text_input("原因", c.get("reason", ""), key=f"ed_{c['id']}_reason")
                        if err:
                            st.warning(err)
                        if st.button("儲存修改", key=f"ed_{c['id']}_go", type="primary", disabled=bool(err)):
                            c.update(upd, reason=r2.strip())
                            comm_ui.notify(sch, change_reviewers(), f"{c['type']}申請已修改",
                                           f"{me['name']}｜{change_text(c, cls_by, plain=True)}", "🔁 調課代課")
                            store.save_school(sch); st.session_state["chg_flash"] = f"已更新 {c['id']}"; st.rerun()
                    if st.button("↩️ 撤回這筆申請", key=f"cx_{c['id']}"):
                        c["status"] = "cancelled"; store.save_school(sch)
                        st.session_state["chg_flash"] = f"已撤回 {c['id']}"; st.rerun()
                if c["status"] in ("pending", "approved"):
                    school_toggle(c, "m")

    with t_list:
        pend = [c for c in mine_all if c["status"] == "pending"]
        if admin and pend:
            st.subheader(f"待審核（{len(pend)}）")
            for c in pend:
                with st.container(border=True):
                    st.markdown(f"`{c['id']}`　{school_flag(c)}　申請人：{UBY.get(c['created_by'], {'name': c['created_by']})['name']}\n\n"
                                + change_text(c, cls_by))
                    a, b, _ = st.columns([1, 1, 4])
                    for btn, stt, word in ((a, "approved", "核准"), (b, "rejected", "駁回")):
                        if btn.button(word, key=f"{stt}_{c['id']}", type="primary" if stt == "approved" else "secondary"):
                            c.update(status=stt, reviewed_by=me["user_id"])
                            comm_ui.notify(sch, change_people(c, cls_by) - {me["user_id"]}, f"{c['type']}申請已{word}",
                                           change_text(c, cls_by, plain=True), "🔁 調課代課")
                            store.save_school(sch); st.rerun()
                    school_toggle(c, "a")
        st.subheader("全部紀錄")
        if not mine_all:
            st.caption("尚無紀錄。")
        else:
            st.dataframe(pd.DataFrame([{"編號": c["id"], "狀態": STATUS_LABEL.get(c["status"], c["status"]),
                                        "補習班": "—" if c["status"] in ("rejected", "cancelled") else ("✅ 已通知" if c.get("school_notified") else "⚠️ 未通知"),
                                        "內容": change_text(c, cls_by, plain=True),
                                        "原因": c.get("reason", ""), "申請人": UBY.get(c["created_by"], {"name": c["created_by"]})["name"],
                                        "申請日": c["created_at"]} for c in sorted(mine_all, key=lambda c: c["date"])]),
                         hide_index=True, width="stretch")
            if admin:
                done = [c for c in mine_all if c["status"] == "approved"]
                if done:
                    xid = st.selectbox("取消已核准的異動（恢復原課表）", [c["id"] for c in done], key="chg_revoke")
                    if st.button("取消異動", disabled=not st.checkbox("確認取消", key="chg_revoke_ok")):
                        c = next(c for c in changes if c["id"] == xid)
                        c["status"] = "cancelled"
                        comm_ui.notify(sch, change_people(c, cls_by) - {me["user_id"]}, "課程異動已取消",
                                       change_text(c, cls_by, plain=True), "📅 我的課表與薪資")
                        store.save_school(sch); st.rerun()


def school_flag(c: dict) -> str:
    if c["status"] in ("rejected", "cancelled"):
        return ""  # 駁回、撤回的不需要通知補習班
    if c.get("school_notified"):
        return f":green-background[✅ 已通知補習班（{UBY.get(c.get('school_notified_by'), {'name': ''})['name']}）]"
    return ":orange-background[⚠️ 尚未通知補習班]"


def school_toggle(c: dict, where: str) -> None:
    v = st.checkbox("已通知補習班", value=bool(c.get("school_notified")), key=f"sn_{where}_{c['id']}")
    if v != bool(c.get("school_notified")):
        c.update(school_notified=v, school_notified_by=me["user_id"] if v else "")
        store.save_school(sch); st.rerun()


def change_text(c: dict, cls_by: dict, plain: bool = False) -> str:
    cls = cls_by.get(c["class_id"])
    head = class_label(cls) if cls else c["class_id"]
    if c["type"] == "調課":
        body = f"原 {c['date']} → 改到 {c['new_date']} {c['new_start']}–{c['new_end']}"
    elif c["type"] == "代課":
        body = f"{c['date']} 找 {UBY.get(c['substitute_id'], {'name': c['substitute_id']})['name']} 老師代課（{money(int(cls['pay_per_session'] if cls else c.get('pay') or 0))}）"
    else:
        body = f"{c['date']} 停課"
    return f"{c['type']}｜{head}｜{body}" if plain else f"**{c['type']}**　{head}\n\n{body}　原因：{c.get('reason') or '—'}"


# ================= 補習班資料庫 =================
K_STATUS = ["合作中", "暫停", "已結束"]


def school_slots(k: dict) -> None:
    """補習班的 11 個派課時段（平日晚 5 段＋週末早午晚 6 段）實際上下課時間。"""
    st.caption("派課只選「週幾＋早／午／晚」，實際上下課時間在這裡設定。儲存後，這間補習班用該時段的班級會一起更新時間。")
    with st.form(f"slots_{k['id']}"):
        new = {}
        for wd, p in calc.SLOTS:
            s0, e0 = calc.slot_time(k, wd, p)
            c = st.columns([1, 2, 2])
            c[0].markdown(f"**{calc.slot_label(wd, p)}**")
            s1 = c[1].selectbox("開始", TIMES, index=TIMES.index(s0) if s0 in TIMES else 0, key=f"sl_{k['id']}_{wd}{p}_s",
                                label_visibility="collapsed")
            e1 = c[2].selectbox("結束", TIMES, index=TIMES.index(e0) if e0 in TIMES else 0, key=f"sl_{k['id']}_{wd}{p}_e",
                                label_visibility="collapsed")
            new[calc.slot_key(wd, p)] = [s1, e1]
        go = st.form_submit_button("儲存時段", type="primary")
    if go:
        bad = [calc.slot_label(*map(lambda x: int(x) if x.isdigit() else x, key.split("|"))) for key, (a, b) in new.items() if b <= a]
        if bad:
            st.error("結束時間必須晚於開始時間：" + "、".join(bad)); return
        k["slot_times"] = new
        moved = []
        for cls in sch["classes"]:
            if cls["school_id"] == k["id"] and cls.get("slot"):
                a, b = new[calc.slot_key(cls["weekday"], cls["slot"])]
                if (cls["start"], cls["end"]) != (a, b):
                    cls.update(start=a, end=b); moved.append(cls)
        for cls in moved:
            comm_ui.notify(sch, [cls["teacher_id"]], "上課時間調整", f"{class_label(cls)}", "📅 我的課表與薪資")
        store.save_school(sch); st.success(f"已儲存，{len(moved)} 個班級的時間已更新"); st.rerun()


def school_closures(k: dict) -> None:
    """補習班自己的停課週（段考週、寒暑假、模擬考…）：這段期間該補習班的所有班級停課、不計薪。"""
    cl = k.setdefault("closures", [])
    s0, s1 = date.fromisoformat(sem["start"]), date.fromisoformat(sem["end"])
    st.caption(f"本學期：{s0}～{s1}。停課期間內，這間補習班的所有班級自動停課、不計薪，老師的課表與薪資預估會一起更新。")
    mine = sorted([c for c in cl if c["end"] >= sem["start"] and c["start"] <= sem["end"]], key=lambda c: c["start"])
    classes = [c for c in sch["classes"] if c["school_id"] == k["id"]]
    if mine:
        for c in mine:
            a, b = date.fromisoformat(c["start"]), date.fromisoformat(c["end"])
            hit = [f"{x:%m/%d} {cls['grade']}" for cls in classes for x in calc.session_dates(cls, sem) if a <= x <= b]
            with st.container(border=True):
                x1, x2 = st.columns([5, 1])
                x1.markdown(f"**{a:%m/%d}（{calc.WEEKDAYS[a.weekday()]}）～ {b:%m/%d}（{calc.WEEKDAYS[b.weekday()]}）**　{c.get('reason') or ''}")
                x1.caption("影響堂次：" + ("、".join(hit) if hit else "無"))
                if x2.button("刪除", key=f"clx_{k['id']}_{c['id']}"):
                    cl.remove(c); store.save_school(sch); st.rerun()
    else:
        st.caption("本學期尚未設定停課週。")
    st.markdown("**＋ 新增停課週**")
    weeks = []
    w = s0 - timedelta(days=s0.weekday())
    while w <= s1:
        weeks.append(w); w += timedelta(days=7)
    c = st.columns([2, 1, 2])
    mode = c[0].radio("方式", ["選一週", "自訂日期"], horizontal=True, key=f"clm_{k['id']}")
    if mode == "選一週":
        today_w = next((i for i, x in enumerate(weeks) if x <= TODAY < x + timedelta(days=7)), 0)
        wk = c[1].selectbox("週次", weeks, index=today_w, key=f"clw_{k['id']}",
                            format_func=lambda x: f"第 {weeks.index(x) + 1} 週　{x:%m/%d}～{x + timedelta(days=6):%m/%d}")
        a, b = wk, wk + timedelta(days=6)
    else:
        rng = c[1].date_input("期間", (TODAY, TODAY + timedelta(days=6)), key=f"cld_{k['id']}")
        a, b = (rng[0], rng[1]) if isinstance(rng, (tuple, list)) and len(rng) == 2 else (rng if not isinstance(rng, (tuple, list)) else rng[0],) * 2
    reason = c[2].text_input("原因", placeholder="例：段考週、寒假、模擬考", key=f"clr_{k['id']}")
    if st.button("新增停課週", type="primary", key=f"clgo_{k['id']}"):
        cl.append({"id": store.next_id(cl, "Z"), "start": a.isoformat(), "end": b.isoformat(), "reason": reason.strip()})
        tids = {cls["teacher_id"] for cls in classes}
        comm_ui.notify(sch, tids, "補習班停課", f"{k['name']}｜{a:%m/%d}～{b:%m/%d}｜{reason.strip() or '停課'}", "📅 我的課表與薪資")
        store.save_school(sch); st.success("已新增，相關老師已收到通知"); st.rerun()


def page_schools():
    st.title("補習班資料庫")
    ks = sch.setdefault("cram_schools", [])
    if ks:
        st.dataframe(pd.DataFrame([{"名稱": k["name"], "狀態": k["status"], "合作年級": "、".join(k["grades"]),
                                    "學生數": len(k["students"]),
                                    "各年級人數": "、".join(f"{g} {sum(s['grade'] == g for s in k['students'])}" for g in k["grades"]),
                                    "班級數": sum(c["school_id"] == k["id"] for c in sch["classes"]),
                                    "聯絡窗口": f"{k['contact']} {k['contact_phone']}".strip(), "地址": k["address"]} for k in ks]),
                     hide_index=True, width="stretch")
    opts = ["__new__"] + [k["id"] for k in ks]
    kid = st.selectbox("選擇補習班", opts, index=1 if ks else 0,
                       format_func=lambda i: "＋ 新增補習班" if i == "__new__" else next(k["name"] for k in ks if k["id"] == i))
    k = None if kid == "__new__" else next(x for x in ks if x["id"] == kid)
    t_info, t_stu, t_slot, t_off, t_imp = st.tabs(["基本資料", "學生名單", "🕘 時段設定", "🚫 本學期停課週", "匯入名單（CSV）"])
    with t_slot:
        if not k:
            st.info("請先建立補習班。")
        else:
            school_slots(k)
    with t_off:
        if not k:
            st.info("請先建立補習班。")
        else:
            school_closures(k)

    with t_info:
        with st.form(f"kform_{kid}"):
            name = st.text_input("補習班名稱", k["name"] if k else "")
            c = st.columns(2)
            status = c[0].selectbox("合作狀態", K_STATUS, index=K_STATUS.index(k["status"]) if k else 0)
            sd = c[1].date_input("開始合作日", calc.d(k["start_date"]) if k and k.get("start_date") else TODAY)
            grades = st.multiselect("合作年級", GRADES, default=k["grades"] if k else [])
            c = st.columns(2)
            phone = c[0].text_input("補習班電話", k["phone"] if k else "")
            address = c[1].text_input("地址", k["address"] if k else "")
            c = st.columns(2)
            contact = c[0].text_input("聯絡窗口", k["contact"] if k else "")
            cphone = c[1].text_input("窗口電話", k["contact_phone"] if k else "")
            site = st.text_area("現場注意事項（設備、停車、入場方式等）", k["site_notes"] if k else "")
            notes = st.text_area("其他備註", k["notes"] if k else "")
            if st.form_submit_button("儲存基本資料", type="primary"):
                dup = [x for x in ks if x["name"] == name.strip() and (not k or x["id"] != k["id"])]
                if not name.strip():
                    st.error("補習班名稱必填")
                elif dup:
                    st.error("已有同名的補習班")
                else:
                    fields = {"name": name.strip(), "status": status, "start_date": sd.isoformat(), "grades": grades,
                              "phone": phone.strip(), "address": address.strip(), "contact": contact.strip(),
                              "contact_phone": cphone.strip(), "site_notes": site.strip(), "notes": notes.strip()}
                    if k:
                        dropped = [g for g in k["grades"] if g not in grades]
                        used = [c for c in sch["classes"] if c["school_id"] == k["id"] and c["grade"] in dropped]
                        if used:
                            st.error("仍有班級使用要移除的年級：" + "；".join(class_label(c) for c in used))
                            st.stop()
                        k.update(fields)
                    else:
                        ks.append({"id": store.next_id(ks, "K"), **fields, "students": []})
                    store.save_school(sch); st.success("已儲存"); st.rerun()
        if k:
            n_cls = sum(c["school_id"] == k["id"] for c in sch["classes"])
            ok = st.checkbox(f"確認刪除此補習班（含 {len(k['students'])} 位學生名單）", disabled=n_cls > 0,
                             help="還有班級時不能刪除，請先刪班級，或把狀態改成「已結束」" if n_cls else None)
            if st.button("刪除補習班", disabled=not ok):
                sch["cram_schools"] = [x for x in ks if x["id"] != k["id"]]
                store.save_school(sch); st.rerun()

    with t_stu:
        if not k:
            st.info("請先儲存基本資料。")
        elif not k["grades"]:
            st.info("請先在基本資料設定合作年級。")
        else:
            g = st.radio("年級", k["grades"], horizontal=True, key=f"kg_{kid}",
                         format_func=lambda x: f"{x}（{sum(s['grade'] == x for s in k['students'])} 人）")
            if roster_editor(k, g, key=f"kstu_{kid}_{g}"):
                st.rerun()

    with t_imp:
        if not k:
            st.info("請先儲存基本資料。")
        else:
            st.caption("CSV 欄位：年級、姓名、就讀學校、備註（年級需是此補習班的合作年級）。匯入會「附加」到現有名單，同年級同姓名的會略過。")
            tpl = "年級,姓名,就讀學校,備註\n國一,範例學生,範例國中,\n"
            st.download_button("下載 CSV 範本", tpl.encode("utf-8-sig"), "學生名單範本.csv", "text/csv")
            f = st.file_uploader("選擇 CSV 檔", type=["csv"], key=f"kup_{kid}")
            if f is not None:
                raw = f.getvalue()
                df = None
                for enc in ("utf-8-sig", "cp950"):
                    try:
                        import io
                        df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding=enc).fillna("")
                        break
                    except (UnicodeDecodeError, pd.errors.ParserError):
                        continue
                if df is None or not {"年級", "姓名"} <= set(df.columns):
                    st.error("讀不到「年級」「姓名」欄位，請確認格式")
                else:
                    df = df.apply(lambda s: s.str.strip())
                    have = {(s["grade"], s["name"]) for s in k["students"]}
                    df["結果"] = ["年級不在合作範圍" if r["年級"] not in k["grades"] else "姓名空白" if not r["姓名"]
                                  else "已存在，略過" if (r["年級"], r["姓名"]) in have else "新增"
                                  for _, r in df.iterrows()]
                    st.dataframe(df, hide_index=True, width="stretch")
                    add = df[df["結果"] == "新增"].drop_duplicates(["年級", "姓名"])
                    if st.button(f"確認匯入 {len(add)} 位學生", type="primary", disabled=len(add) == 0):
                        used = {s["id"] for s in k["students"]}
                        for _, r in add.iterrows():
                            k["students"].append({"id": new_student_id(k, used), "grade": r["年級"], "name": r["姓名"],
                                                  "school": r.get("就讀學校", ""), "note": r.get("備註", "")})
                        store.save_school(sch); st.success(f"已匯入 {len(add)} 位"); st.rerun()


# ================= 9. 系統管理（權限） =================
def page_admin():
    st.title("系統管理：帳號與權限")
    with st.container(border=True):
        st.markdown("##### 💾 雲端用量")
        usage_box(compact=False)
    mat = pd.DataFrame([{"帳號": u["user_id"], "姓名": u["name"], "角色": role_label(u["role"]),
                         "狀態": "啟用" if u.get("active", True) else "停用",
                         **{PERMS[p]: ("✔" if p in effective(u) else "") for p in PERMS}} for u in USERS])
    st.dataframe(mat, hide_index=True, width="stretch")

    uid = st.selectbox("選擇帳號", [u["user_id"] for u in USERS], format_func=lambda i: f"{UBY[i]['name']}（{i}）")
    u = UBY[uid]
    roles = list(ROLES)
    role = st.selectbox("角色", roles, index=roles.index(u["role"]), format_func=role_label, key=f"role_{uid}")
    active = st.selectbox("帳號狀態", [True, False], index=0 if u.get("active", True) else 1,
                          format_func=lambda b: "啟用" if b else "停用", key=f"act_{uid}",
                          help="老師離職或停止合作時請設為「停用」：立即無法登入，看不到備課影片、講義、群組與題庫；"
                               "歷史資料（成績、訊息、操作紀錄）保留。")
    ph = st.text_input("手機號碼（可用來登入，需唯一）", (u.get("profile") or {}).get("phone", ""), key=f"phone_{uid}")
    base = set(ROLES[role]["perms"])
    cur = effective({**u, "role": role})
    st.markdown("**個人權限**（滑鼠移到 ? 可看角色預設；與預設不同的項目會標示「個人調整」）")
    chosen = {}
    cols = st.columns(2)
    for i, (p, label) in enumerate(PERMS.items()):
        mark = "" if (p in base) == (p in cur) else "　（個人調整）"
        chosen[p] = cols[i % 2].checkbox(label + mark, value=p in cur,
                                         key=f"pm_{uid}_{role}_{p}",
                                         help=f"角色「{role_label(role)}」預設：{'有' if p in base else '無'}")
    if st.button("儲存帳號設定", type="primary"):
        overrides = {p: v for p, v in chosen.items() if v != (p in base)}
        after = {**u, "role": role, "overrides": overrides, "active": active}
        admins = [x for x in USERS if x["user_id"] != uid and x.get("active", True) and has(x, "perm_admin")]
        digits = "".join(ch for ch in ph if ch.isdigit())
        dup = [x for x in USERS if x["user_id"] != uid and digits and
               "".join(ch for ch in (x.get("profile") or {}).get("phone", "") if ch.isdigit()) == digits]
        if not admins and not (active and has(after, "perm_admin")):
            st.error("至少要保留一個啟用中、具有系統管理權限的帳號。")
        elif dup:
            st.error(f"手機號碼與 {dup[0]['name']} 重複")
        else:
            u.update(role=role, overrides=overrides, active=active)
            u.setdefault("profile", {})["phone"] = ph.strip()
            store.save_users(users_doc); st.success("已儲存，該帳號下次操作即生效"); st.rerun()
    if st.button("恢復角色預設權限"):
        u["overrides"] = {}; store.save_users(users_doc); st.rerun()

    left = security.locked_minutes(u)
    if left:
        st.warning(f"此帳號因登入失敗次數過多，鎖定中（約 {left} 分鐘後解除）")
        if st.button("立即解除鎖定", key=f"unlock_{uid}"):
            u.pop("locked_until", None); u["failed"] = 0
            store.save_users(users_doc); st.rerun()

    with st.expander("重設密碼"):
        st.caption("重設後，對方第一次登入時必須改成自己的密碼。")
        p1 = st.text_input("新密碼（至少 8 碼）", type="password", key=f"p1_{uid}", autocomplete="new-password")
        p2 = st.text_input("再輸入一次", type="password", key=f"p2_{uid}", autocomplete="new-password")
        if st.button("重設密碼", key=f"rs_{uid}"):
            err = "兩次輸入的密碼不同" if p1 != p2 else security.policy_error(uid, p1)
            if err:
                st.error(err)
            else:
                security.set_password(u, p1, must_change=True)
                store.save_users(users_doc); st.success("密碼已重設，對方下次登入需自行更改")

    with st.expander("新增帳號"):
        st.caption("帳號建議用好記的英文名或姓名拼音（例：wang、linmei）；另外填手機號碼，老師忘記帳號時也能用手機號碼登入。")
        with st.form("new_user", clear_on_submit=True):
            nid = st.text_input("帳號（英數）")
            nname = st.text_input("姓名")
            nphone = st.text_input("手機號碼（可用來登入）")
            nrole = st.selectbox("角色", roles, index=roles.index("teacher"), format_func=role_label)
            npw = st.text_input("初始密碼（至少 8 碼；對方第一次登入需更改）", type="password", autocomplete="new-password")
            if st.form_submit_button("建立帳號"):
                nid = nid.strip()
                err = ("帳號需為英數" if not nid.isalnum() else "帳號已存在" if nid in UBY
                       else "姓名必填" if not nname.strip() else security.policy_error(nid, npw))
                if err:
                    st.error(err)
                else:
                    nu = {"user_id": nid, "name": nname.strip(), "role": nrole, "grades": [], "overrides": {}, "active": True,
                          "profile": {"phone": nphone.strip()}}
                    security.set_password(nu, npw, must_change=True)
                    USERS.append(nu)
                    store.save_users(users_doc); st.success("已建立"); st.rerun()

    reqs = [r for r in sch.get("pw_requests", []) if r["status"] == "待處理"]
    with st.expander(f"忘記密碼申請（{len(reqs)}）"):
        if not reqs:
            st.caption("沒有待處理的申請。")
        for r in sorted(reqs, key=lambda r: r["ts"]):
            c1, c2 = st.columns([3, 1])
            c1.markdown(f"**{UBY.get(r['user_id'], {'name': r['user_id']})['name']}**（{r['user_id']}）　{r['ts'].replace('T', ' ')}")
            if c2.button("已重設，結案", key=f"pwr_{r['id']}"):
                r.update(status="已處理", handled_by=me["user_id"]); store.save_school(sch); st.rerun()
        st.caption("處理方式：在上方選擇該帳號 → 重設密碼（對方第一次登入需自行更改）→ 用電話或 LINE 告知臨時密碼 → 按「已重設，結案」。")

    with st.expander("系統設定"):
        settings = users_doc.setdefault("settings", {})
        api = st.text_input("App 伺服器網址（行事曆訂閱、手機 App 使用）", settings.get("api_base", ""),
                            placeholder="例：http://192.168.1.20:8600 或 https://api.你的網域.com", key="set_api")
        if st.button("儲存網址", key="set_api_go"):
            settings["api_base"] = api.strip().rstrip("/")
            store.save_users(users_doc); st.success("已儲存")
        st.markdown("**登入頁**")
        show = st.toggle("登入頁顯示示範帳號說明（demo 用；正式使用請關閉）", value=settings.get("show_demo_hint", True),
                         key="demo_hint")
        if show != settings.get("show_demo_hint", True):
            settings["show_demo_hint"] = show
            store.save_users(users_doc); st.rerun()


# ================= 事務卡片（聯絡頁主畫面） =================
def inbox_cards() -> list[dict]:
    """把散在各頁、等我處理或跟我有關的事，整理成卡片。每張：kind, title, body, ts, page, actions。"""
    cards = []
    cls_by = {c["id"]: c for c in sch["classes"]}
    uid = me["user_id"]
    for c in sch.get("changes", []):
        if c["status"] != "pending":
            continue
        who = UBY.get(c["created_by"], {"name": c["created_by"]})["name"]
        if has(me, "schedule_edit") and c["created_by"] != uid:
            cards.append(dict(kind="調課代課", title=f"{who} 申請{c['type']}", body=change_text(c, cls_by, plain=True),
                              ts=c["created_at"], page="🔁 調課代課", obj=c, act="review_change"))
        elif c["created_by"] == uid:
            cards.append(dict(kind="調課代課", title=f"我的{c['type']}申請：等待審核", body=change_text(c, cls_by, plain=True),
                              ts=c["created_at"], page="🔁 調課代課", obj=c, act="waiting"))
    if has(me, "report_review"):
        n = comm_ui.pending_reviews(CTX)
        if n:
            cards.append(dict(kind="講義回報", title=f"{n} 則講義問題回報待審核", body="老師回報的講義錯誤或建議",
                              ts=max((r.get("ts", "") for r in sch.get("reports", []) if r["status"] == "待審核"), default=""),
                              page="📮 講義回報", act="go"))
    for m in PAY_TODO:
        cards.append(dict(kind="薪資", title=f"{m} 月薪資明細待確認", body="請核對本月鐘點與金額，有問題可直接回報",
                          ts=f"{m}-28", page="🧾 薪資確認", act="go"))
    if has(me, "perm_admin"):
        for r in sch.get("pw_requests", []):
            if r["status"] == "待處理":
                cards.append(dict(kind="帳號", title=f"{UBY.get(r['user_id'], {'name': r['user_id']})['name']} 忘記密碼",
                                  body="需要幫他重設密碼", ts=r["ts"], page="🔐 系統管理（權限）", act="go"))
    for n in sch.get("notifs", []):
        if n["user_id"] == uid and not n["read"] and n["page"] not in COVERED:
            cards.append(dict(kind="通知", title=n["title"], body=n.get("body", ""), ts=n["ts"], page=n["page"],
                              obj=n, act="notif"))
    return sorted(cards, key=lambda c: c["ts"], reverse=True)


KIND_COLOR = {"調課代課": "#e76f51", "講義回報": "#4c8bf5", "薪資": "#2a9d8f", "帳號": "#9b59b6", "通知": "#6c757d"}


def page_inbox():
    n_task, n_chat = len(inbox_cards()), comm_ui.chat_unread(CTX)
    view = st.segmented_control("檢視", ["📋 事務", "💬 聊天"], key="inbox_view", label_visibility="collapsed",
                                default="💬 聊天" if st.query_params.get("g") else "📋 事務",
                                format_func=lambda v: v + (f"（{n_task}）" if v == "📋 事務" and n_task else
                                                           f"（{n_chat}）" if v == "💬 聊天" and n_chat else "")) or "📋 事務"
    if view == "💬 聊天":
        comm_ui.page_chat(CTX)
        return
    if True:
        dup = [n for n in sch.get("notifs", []) if n["user_id"] == me["user_id"] and not n["read"] and n["page"] in COVERED]
        if dup:  # 已有事務卡代表這些事 → 通知直接算已讀，處理完也不會再冒出舊通知
            for n in dup:
                n["read"] = True
            try:
                store.save_school(sch)
            except store.Conflict:
                pass
        cards = inbox_cards()
        st.caption("需要你處理或跟你有關的事都集中在這裡，處理完就會消失。閒聊、臨時聯絡照常用 LINE 即可。")
        if not cards:
            st.success("目前沒有待處理的事 🎉")
        notifs = [c for c in cards if c["act"] == "notif"]
        if len(notifs) > 1 and st.button(f"通知全部標為已讀（{len(notifs)}）"):
            for c in notifs:
                c["obj"]["read"] = True
            store.save_school(sch); st.rerun()
        cls_by = {c["id"]: c for c in sch["classes"]}
        for i, c in enumerate(cards):
            with st.container(border=True):
                st.markdown(f'<span style="background:{KIND_COLOR.get(c["kind"], "#888")};color:#fff;border-radius:999px;'
                            f'padding:1px 9px;font-size:.75rem">{c["kind"]}</span>　**{c["title"]}**　'
                            f'<span style="opacity:.55;font-size:.78rem">{comm_ui.short_time(c["ts"]) if "T" in c["ts"] else c["ts"]}</span>',
                            unsafe_allow_html=True)
                if c["body"]:
                    st.caption(c["body"])
                b = st.columns([1, 1, 1.4, 2])
                if c["act"] == "review_change":
                    x = c["obj"]
                    for col, stt, word in ((b[0], "approved", "核准"), (b[1], "rejected", "駁回")):
                        if col.button(word, key=f"ib_{stt}_{x['id']}", type="primary" if stt == "approved" else "secondary",
                                      width="stretch"):
                            x.update(status=stt, reviewed_by=me["user_id"])
                            comm_ui.notify(sch, change_people(x, cls_by) - {me["user_id"]}, f"{x['type']}申請已{word}",
                                           change_text(x, cls_by, plain=True), "🔁 調課代課")
                            store.save_school(sch); st.rerun()
                elif c["act"] == "notif":
                    if b[0].button("✓ 知道了", key=f"ib_rd_{i}", width="stretch"):
                        c["obj"]["read"] = True; store.save_school(sch); st.rerun()
                elif c["act"] == "waiting":
                    b[0].markdown("<span style='opacity:.6'>⏳ 審核中</span>", unsafe_allow_html=True)
                if b[2].button("查看詳情 ↗", key=f"ib_go_{i}", width="stretch"):
                    if c["act"] == "notif":
                        c["obj"]["read"] = True; store.save_school(sch)
                    st.session_state["nav_to"] = c["page"]; st.rerun()


ROUTES = {
    "🏠 今日": page_today,
    "💬 聯絡": page_inbox, "🔔 通知": lambda: comm_ui.page_notifs(CTX),
    "📮 講義回報": lambda: comm_ui.page_report(CTX), "📒 教學筆記": lambda: comm_ui.page_notes(CTX),
    "🧾 薪資確認": lambda: ops_ui.page_payroll(H), "📜 操作紀錄": lambda: ops_ui.page_audit(H), "📈 教師活動彙總": lambda: ops_ui.page_activity(H),
    "📊 儀表板": lambda: (ops_ui.page_dashboard(H), st.subheader("💾 雲端用量"), usage_box(compact=False)), "📥 資料匯入": lambda: ops_ui.page_import(H),
    "👥 教師與代課": lambda: staff_ui.page_staff(SimpleNamespace(
        sch=sch, users=USERS, users_doc=users_doc, me=me, today=TODAY, TIMES=TIMES, all_events=all_events,
        class_students=class_students, class_label=class_label, cls_by={c["id"]: c for c in sch["classes"]},
        name=lambda u: UBY.get(u, {"name": u})["name"], notify=comm_ui.notify)),
    "📅 我的課表與薪資": page_schedule, "🧑‍🎓 班級學生與成績": page_roster, "📚 備課模組": page_prep,
    "📝 題庫系統": page_qbank, "🗓️ 排課管理": page_schedule_merged,
    "📈 教學進度": lambda: __import__("progress_ui").page_progress(SimpleNamespace(
        me=me, sch=sch, today=TODAY, has=has, all_events=all_events, class_label=class_label, name=H.name)),
    "🔁 調課代課": page_changes, "🏫 補習班資料庫": page_schools,
    "⚙️ 學期與假日設定": page_calendar, "💰 薪資總覽": page_salary_all, "🔐 系統管理（權限）": page_admin,
}
req = dict(MENU)[page]
if not allowed(req):  # 權限在頁面切換之間被拿掉時
    no_perm()
try:
    ROUTES[page]()
except store.Conflict:
    # 這次要存的資料，在你開啟畫面後已被其他人改過：整次存檔已取消，沒有蓋掉任何人的資料
    st.error("儲存失敗：這份資料剛剛被其他人修改過，為了不蓋掉對方的內容，這次沒有存入。"
             "請按「重新載入」看到最新內容後，再操作一次。")
    if st.button("重新載入", type="primary"):
        st.rerun()

