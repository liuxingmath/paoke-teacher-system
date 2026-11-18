"""團隊溝通：聯絡（聊天群組）、講義回報（勘誤流程）、教學筆記（依章節歸檔）、通知中心。

設計原則：聊天適合「流動」的事；需要保存的知識要「歸檔」。
- 💬 聯絡：全體頻道＋幹部建立的群組（幹部決定成員）；置頂公告。
- 📮 講義回報：一則一張單 → 幹部審核 → 發布給所有使用該講義的老師＋通知講義編輯 → 編輯標記已修正 → 再通知。
- 📒 教學筆記：版書、教學心得依「年級學期 > 章」歸檔，可搜尋、可附照片。
- 🔔 通知：以上流程的通知集中在這裡；首頁與左側功能表顯示未讀數。
資料存在 system.sqlite（store.py 的 groups、messages、reads、reports、notifs、notes）。
"""
from __future__ import annotations
import datetime
import re, io, json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

import store

HERE = Path(__file__).resolve().parent
UPLOADS = HERE / "data" / "uploads"
ALL_ID = "G-ALL"
REPORT_TYPES = ["錯字／漏字", "答案錯誤", "題目敘述有誤", "圖表錯誤", "排版問題", "建議改善"]
MAX_PHOTO = 5 * 1024 * 1024


@dataclass
class Ctx:
    me: dict
    users: list
    uby: dict
    sch: dict
    has: object
    grades_all: list


def now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def short_time(ts: str) -> str:
    t = datetime.datetime.fromisoformat(ts)
    today = datetime.date.today()
    if t.date() == today:
        return f"{t:%H:%M}"
    if (today - t.date()).days == 1:
        return f"昨天 {t:%H:%M}"
    return f"{t:%m/%d %H:%M}"


def name(ctx: Ctx, uid: str) -> str:
    return ctx.uby.get(uid, {"name": uid})["name"]


def active_users(ctx: Ctx) -> list:
    return [u for u in ctx.users if u.get("active", True)]


def save_photo(f, prefix: str) -> str:
    """存上傳的照片，回傳相對路徑；太大或格式不符回傳空字串。"""
    if f is None:
        return ""
    data = f.getvalue()
    if len(data) > MAX_PHOTO:
        st.warning("照片超過 5 MB，未附加")
        return ""
    ext = Path(f.name).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        return ""
    import filestore
    data, ext = filestore.shrink_image(data, ext)
    rel = f"uploads/{store.uid(prefix)}{ext}"
    filestore.put(rel, data)
    return rel


def show_photo(rel: str) -> None:
    import filestore
    data = filestore.get(rel) if rel else None
    if data:
        st.image(data, width="stretch")


# ---------------- 通知 ----------------
def notify(sch: dict, uids, title: str, body: str, page: str) -> None:
    for u in sorted(set(uids)):
        sch.setdefault("notifs", []).append({"id": store.uid("N"), "user_id": u, "ts": now(), "title": title,
                                             "body": body, "page": page, "read": False})


def notif_unread(ctx: Ctx) -> int:
    return sum(1 for n in ctx.sch.get("notifs", []) if n["user_id"] == ctx.me["user_id"] and not n["read"])


# ---------------- 聯絡 ----------------
def ensure_all_group(ctx: Ctx) -> None:
    if not any(g["id"] == ALL_ID for g in ctx.sch.get("groups", [])):
        ctx.sch.setdefault("groups", []).append({"id": ALL_ID, "name": "全體公告與交流", "kind": "all", "members": [],
                                                 "created_by": "system", "created_at": now(), "archived": False,
                                                 "pinned": ""})
        try:
            store.save_school(ctx.sch)
        except store.Conflict:
            pass  # 別人同時建立了，重新整理即可


def visible_groups(ctx: Ctx) -> list:
    me = ctx.me["user_id"]
    admin = ctx.has(ctx.me, "chat_admin")
    gs = [g for g in ctx.sch.get("groups", []) if not g.get("archived")
          and (g["kind"] == "all" or me in g["members"] or admin)]
    return sorted(gs, key=lambda g: (g["kind"] != "all", g["name"]))


def last_read(ctx: Ctx, gid: str) -> str:
    rid = f"{ctx.me['user_id']}|{gid}"
    return next((r["ts"] for r in ctx.sch.get("reads", []) if r["id"] == rid), "")


def unread_in(ctx: Ctx, gid: str) -> int:
    lr = last_read(ctx, gid)
    return sum(1 for m in ctx.sch.get("messages", [])
               if m["group_id"] == gid and m["ts"] > lr and m["user_id"] != ctx.me["user_id"])


def chat_unread(ctx: Ctx) -> int:
    return sum(unread_in(ctx, g["id"]) for g in visible_groups(ctx)
               if g["kind"] == "all" or ctx.me["user_id"] in g["members"])


def mark_read(sch: dict, uid: str, gid: str, ts: str) -> None:
    rid = f"{uid}|{gid}"
    r = next((r for r in sch.setdefault("reads", []) if r["id"] == rid), None)
    if r is None:
        sch["reads"].append({"id": rid, "ts": ts})
    elif r["ts"] < ts:
        r["ts"] = ts
    else:
        return
    try:
        store.save_school(sch)
    except store.Conflict:
        pass  # 已讀紀錄只屬於自己，衝突時下次再記即可


# ---------------- 聊天泡泡（LINE 風格） ----------------
PHOTO_EXT = ["jpg", "jpeg", "png", "webp"]
FILE_EXT = ["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "zip"]
MAX_FILE = 20 * 1024 * 1024
FILE_ICON = {"pdf": "📕", "doc": "📘", "docx": "📘", "xls": "📗", "xlsx": "📗", "csv": "📗", "ppt": "📙", "pptx": "📙", "zip": "🗜️"}
AV_COLORS = ["#4c8bf5", "#f58b4c", "#9b59b6", "#2a9d8f", "#e76f51", "#6c757d"]
CHAT_CSS = """<style>
.st-key-chat_box {background:#8cabd9; border-radius:14px; padding:12px 10px;}
.ln-day {text-align:center; margin:6px 0 10px;}
.ln-flash .ln-bub {animation: lnflash 2.4s ease;}
@keyframes lnflash {0%,60% {box-shadow:0 0 0 4px #ffd400;} 100% {box-shadow:none;}}
.ln-note {background:#fff; color:#111; border-radius:12px; padding:12px 14px; margin:8px 0;}
.ln-note .meta {font-size:.78rem; color:#666; margin-bottom:4px;}
.ln-day span {background:rgba(0,0,0,.22); color:#fff; font-size:.75rem; padding:2px 10px; border-radius:999px;}
.ln-row {display:flex; align-items:flex-end; gap:6px; margin:4px 0;}
.ln-row.me {justify-content:flex-end;}
.ln-av {width:34px; height:34px; border-radius:50%; color:#fff; font-weight:700; display:flex; align-items:center;
  justify-content:center; flex:none; align-self:flex-start; font-size:.95rem;}
.ln-col {max-width:72%; display:flex; flex-direction:column;}
.ln-name {font-size:.75rem; color:#1d2a3a; margin:0 0 2px 4px;}
.ln-line {display:flex; align-items:flex-end; gap:4px;}
.ln-row.me .ln-line {flex-direction:row-reverse;}
.ln-bub {background:#fff; color:#111; padding:8px 12px; border-radius:18px; font-size:.98rem; line-height:1.45;
  white-space:pre-wrap; word-break:break-word;}
.ln-row.me .ln-bub {background:#8de055;}
.ln-bub.img {padding:0; background:transparent !important; overflow:hidden;}
.ln-bub.img img {display:block; max-width:240px; max-height:300px; border-radius:14px; cursor:zoom-in;}
.ln-zoom summary {list-style:none; cursor:zoom-in;}
.ln-zoom summary::-webkit-details-marker {display:none;}
.ln-zoom[open] summary {position:fixed; inset:0; z-index:1000200; background:rgba(0,0,0,.88); display:flex;
  align-items:center; justify-content:center; cursor:zoom-out;}
.ln-zoom[open] summary img {width:96vw !important; height:92vh !important; max-width:none !important; max-height:none !important; object-fit:contain; border-radius:6px;}
.ln-zoom[open] summary::after {content:"✕ 點任意處關閉"; position:fixed; top:14px; right:20px; color:#fff; font-size:.9rem;}
.ln-bub.file {display:flex; gap:10px; align-items:center; min-width:180px;}
.ln-bub.file .ic {font-size:1.8rem;}
.ln-bub.file small {display:block; color:#666; font-size:.75rem;}
.ln-time {font-size:.68rem; color:#26364a; white-space:nowrap; padding-bottom:2px;}
.st-key-chat_box [data-testid="stDownloadButton"] button {min-height:1.8rem; padding:0 .7rem; font-size:.8rem; border-radius:999px;}
</style>"""


def _esc(s: str) -> str:
    import html
    return html.escape(s or "")


@st.cache_data(show_spinner=False, max_entries=300)
def thumb_b64(rel: str) -> str:
    import base64
    import filestore
    data = filestore.get(rel)
    if not data:
        return ""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)); im.thumbnail((1600, 1600))
        buf = io.BytesIO(); im.convert("RGB").save(buf, "JPEG", quality=80); data = buf.getvalue()
    except Exception:
        pass
    return base64.b64encode(data).decode()


@st.cache_data(show_spinner=False, max_entries=100)
def file_bytes(rel: str) -> bytes:
    import filestore
    return filestore.get(rel) or b""


def human_size(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, n // 1024)} KB"


def bubble(ctx: Ctx, m: dict, mine: bool, reads: int = 0, kind: str = "") -> None:
    who = name(ctx, m["user_id"])
    t = short_time(m["ts"]).split(" ")[-1]
    if m.get("photo"):
        b64 = thumb_b64(m["photo"])
        inner, cls = (f'<details class="ln-zoom"><summary><img src="data:image/jpeg;base64,{b64}"></summary></details>', "img") if b64 else ("（照片已刪除）", "")
    elif m.get("file"):
        ext = m["file_name"].rsplit(".", 1)[-1].lower()
        inner, cls = (f'<span class="ic">{FILE_ICON.get(ext, "📄")}</span><span>{_esc(m["file_name"])}'
                      f'<small>{human_size(m.get("file_size", 0))}</small></span>'), "file"
    else:
        inner, cls = _esc(m["text"]), ""
    cap = "" if not (m.get("photo") and m.get("text") and m["text"] != "（照片）") else \
        f'<div class="ln-line"><div class="ln-bub">{_esc(m["text"])}</div></div>'
    av = "" if mine else (f'<div class="ln-av" style="background:{AV_COLORS[hash(m["user_id"]) % len(AV_COLORS)]}">'
                          f'{_esc(who[:1])}</div>')
    nm = "" if mine else f'<div class="ln-name">{_esc(who)}</div>'
    rd = "" if not (mine and reads) else ("已讀<br>" if kind == "teacher" else f"已讀 {reads}<br>")
    st.markdown(f'<div id="m-{m["id"]}" class="ln-row{" me" if mine else ""}">{av}<div class="ln-col">{nm}'
                f'<div class="ln-line"><div class="ln-bub {cls}">{inner}</div><span class="ln-time">{rd}{t}</span></div>{cap}'
                f'</div></div>', unsafe_allow_html=True)
    if m.get("file"):
        cols = st.columns([5, 1.3]) if mine else st.columns([0.45, 1.3, 5])
        cols[-1 if mine else 1].download_button("⬇ 下載", file_bytes(m["file"]), m["file_name"], key=f"dl_{m['id']}")


def file_message(f, gid: str, me: str) -> dict:
    """聊天室上傳的照片或檔案 → 一則訊息。"""
    ext = Path(f.name).suffix.lower().lstrip(".")
    base = {"id": store.uid("M"), "group_id": gid, "user_id": me, "ts": now()}
    if ext in PHOTO_EXT:
        return {**base, "text": "（照片）", "photo": save_photo(f, "P")}
    import filestore
    data = f.getvalue()
    rel = f"uploads/{store.uid('F')}.{ext}"
    filestore.put(rel, data)
    return {**base, "text": f"（檔案）{f.name}", "file": rel, "file_name": f.name, "file_size": len(data)}


def group_notebook(ctx: Ctx, g: dict, admin: bool) -> None:
    """群組記事本（類似 LINE 記事本）：重要事項集中、不被聊天洗掉。"""
    me = ctx.me["user_id"]
    notes = ctx.sch.setdefault("group_notes", [])
    st.caption("記事本放需要大家反覆查看的重點（規定、流程、聯絡方式）。盡量精簡：講義走「備課模組」，教學心得放「教學筆記」。")
    can_post = g["kind"] == "all" or me in g["members"] or admin
    if can_post:
        with st.expander("＋ 新增記事", expanded=not any(n["group_id"] == g["id"] for n in notes)):
            with st.form(f"gn_new_{g['id']}", clear_on_submit=True):
                title = st.text_input("標題", max_chars=60)
                text = st.text_area("內容")
                ph = st.file_uploader("照片（可選）", type=PHOTO_EXT)
                go = st.form_submit_button("發布", type="primary")
            if go:
                if not title.strip():
                    st.error("請填標題")
                else:
                    notes.append({"id": store.uid("GN"), "group_id": g["id"], "user_id": me, "ts": now(),
                                  "title": title.strip(), "text": text.strip()[:5000], "photo": save_photo(ph, "GN")})
                    others = ([u["user_id"] for u in active_users(ctx)] if g["kind"] == "all" else g["members"])
                    notify(ctx.sch, [u for u in others if u != me], "記事本新增", f"「{g['name']}」：{title.strip()}", "💬 聯絡")
                    store.save_school(ctx.sch); st.rerun()
    items = sorted([n for n in notes if n["group_id"] == g["id"]], key=lambda n: n["ts"], reverse=True)
    if not items:
        st.caption("這個群組還沒有記事。")
    for n in items:
        st.markdown(f'<div class="ln-note"><div class="meta">{_esc(name(ctx, n["user_id"]))}｜{short_time(n["ts"])}</div>'
                    f'<b>{_esc(n["title"])}</b><div style="white-space:pre-wrap;margin-top:4px">{_esc(n["text"])}</div></div>',
                    unsafe_allow_html=True)
        show_photo(n.get("photo", ""))
        if n["user_id"] == me or admin:
            if st.button("刪除", key=f"gn_del_{n['id']}"):
                notes.remove(n); store.save_school(ctx.sch); st.rerun()


LIST_CSS = """<style>
.st-key-chat_list, .st-key-chat_list_open {border-right:1px solid rgba(128,128,128,.25); padding-right:6px;}
[class*="st-key-cl_"] {position:relative; border-radius:10px; gap:0 !important;}
[class*="st-key-cl_"]:hover {background:rgba(128,128,128,.12);}
[class*="st-key-clb_"] {position:absolute !important; inset:0; z-index:3; width:100% !important;}
[class*="st-key-clb_"] div, [class*="st-key-clb_"] button {width:100% !important; height:100% !important;}
[class*="st-key-clb_"] button {opacity:0; min-height:0; cursor:pointer;}
.cl-row {display:flex; gap:10px; align-items:center; padding:8px 6px;}
.cl-av {width:44px; height:44px; border-radius:50%; color:#fff; font-weight:700; display:flex; align-items:center;
  justify-content:center; flex:none; font-size:1.15rem;}
.cl-mid {flex:1; min-width:0;}
.cl-name {font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.cl-prev {font-size:.82rem; opacity:.65; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.cl-side {display:flex; flex-direction:column; align-items:flex-end; gap:4px; flex:none;}
.cl-time {font-size:.72rem; opacity:.6;}
.cl-badge {background:#06c755; color:#fff; font-size:.72rem; font-weight:700; border-radius:999px; padding:1px 7px;}
.room-head {font-weight:700; font-size:1.1rem;}
.room-sub {font-size:.8rem; opacity:.65; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
.ln-read {font-size:.66rem; color:#26364a; white-space:nowrap; text-align:right;}
.st-key-chat_box {height:calc(100dvh - 330px) !important; min-height:320px;}
.st-key-chat_back {display:none;}
.st-key-room_head [data-testid="stHorizontalBlock"] {flex-wrap:nowrap !important;}
.st-key-room_head [data-testid="stColumn"] {min-width:0 !important; width:auto !important; flex:1 1 auto !important;}
.st-key-room_head [data-testid="stColumn"]:first-child, .st-key-room_head [data-testid="stColumn"]:last-child {flex:0 0 auto !important;}
@media (max-width: 640px) {
  .st-key-chat_list_open, .st-key-chat_empty {display:none !important;}
  .st-key-chat_back {display:block;}
  .st-key-chat_list {border-right:none;}
  .st-key-chat_box {height:calc(100dvh - 290px) !important;}
}
</style>"""


def _preview(m: dict | None) -> str:
    if not m:
        return "還沒有訊息"
    if m.get("photo"):
        return "傳送了照片"
    if m.get("file"):
        return f"傳送了檔案：{m.get('file_name', '')}"
    return (m.get("text") or "").replace("\n", " ")


def _list_time(ts: str) -> str:
    t = datetime.datetime.fromisoformat(ts)
    d = (datetime.date.today() - t.date()).days
    return f"{t:%H:%M}" if d == 0 else ("昨天" if d == 1 else f"{t:%m/%d}")


def _open(gid: str) -> None:
    st.query_params["g"] = gid


def _close() -> None:
    st.query_params.pop("g", None)


def chat_list(ctx: Ctx, gs: list, cur: str) -> None:
    me = ctx.me["user_id"]
    last = {}
    for m in ctx.sch.get("messages", []):
        if m["group_id"] not in last or m["ts"] > last[m["group_id"]]["ts"]:
            last[m["group_id"]] = m
    # 像 LINE：最近有訊息的聊天排上面
    gs = sorted(gs, key=lambda g: last.get(g["id"], {}).get("ts", g.get("created_at", "")), reverse=True)
    for g in gs:
        joined = g["kind"] == "all" or me in g["members"]
        n = unread_in(ctx, g["id"]) if joined and g["id"] != cur else 0
        lm = last.get(g["id"])
        icon = "📢" if g["kind"] == "all" else _esc((re.sub(r"^[（(][^）)]*[）)]", "", g["name"]).strip() or g["name"])[:1])
        color = "#f5a623" if g["kind"] == "all" else AV_COLORS[sum(map(ord, g["id"])) % len(AV_COLORS)]
        who = (("我" if lm["user_id"] == me else name(ctx, lm["user_id"])) + "：") if lm else ""
        badge = f'<span class="cl-badge">{n}</span>' if n else ""
        with st.container(key=f"cl_{g['id']}"):
            st.markdown(
                f'<div class="cl-row"><div class="cl-av" style="background:{color}">{icon}</div>'
                f'<div class="cl-mid"><div class="cl-name">{_esc(g["name"])}{"" if joined else "（未加入）"}</div>'
                f'<div class="cl-prev">{_esc(who + _preview(lm))}</div></div>'
                f'<div class="cl-side"><span class="cl-time">{_list_time(lm["ts"]) if lm else ""}</span>{badge}</div></div>',
                unsafe_allow_html=True)
            st.button("開啟", key=f"clb_{g['id']}", on_click=_open, args=(g["id"],))
    if cur:  # 標示目前開啟的聊天
        st.markdown(f"<style>.st-key-cl_{cur}{{background:rgba(76,139,245,.16)}}</style>", unsafe_allow_html=True)


def read_count(sch: dict, g: dict, m: dict, me: str) -> int:
    readers = {r["id"].split("|")[0] for r in sch.get("reads", [])
               if r["id"].endswith("|" + g["id"]) and r["ts"] >= m["ts"]}
    readers.discard(me)
    if g["kind"] != "all":
        readers &= set(g["members"])
    return len(readers)


def page_chat(ctx: Ctx) -> None:
    ensure_all_group(ctx)
    gs = visible_groups(ctx)
    me = ctx.me["user_id"]
    admin = ctx.has(ctx.me, "chat_admin")
    ids = [g["id"] for g in gs]
    if st.session_state.get("chat_goto") in ids:  # 從通知跳轉
        st.query_params["g"] = st.session_state.pop("chat_goto")
    gid = st.query_params.get("g", "")
    if gid not in ids:
        gid = ""
    st.markdown(CHAT_CSS + LIST_CSS, unsafe_allow_html=True)

    left, right = st.columns([1, 2.3], gap="small")
    with left:
        with st.container(key="chat_list_open" if gid else "chat_list"):
            h1, h2 = st.columns([3, 1], vertical_alignment="center")
            h1.markdown("### 聊天")
            if admin:
                with h2.popover("⚙", help="群組總覽／建立群組"):
                    admin_overview(ctx, gs)
                    create_group(ctx, me)
            chat_list(ctx, gs, gid)
    with right:
        if not gid:
            with st.container(key="chat_empty"):
                st.markdown("<div style='text-align:center;opacity:.55;margin-top:30vh'>從左邊選一個聊天</div>",
                            unsafe_allow_html=True)
            return
        chat_room(ctx, next(x for x in gs if x["id"] == gid), me, admin)


def chat_room(ctx: Ctx, g: dict, me: str, admin: bool) -> None:
    gid = g["id"]
    joined = g["kind"] == "all" or me in g["members"]
    if joined and unread_in(ctx, gid):
        last = max(m["ts"] for m in ctx.sch.get("messages", []) if m["group_id"] == gid)
        mark_read(ctx.sch, me, gid, last)
        st.rerun()  # 讓功能表與列表的紅點立刻消失
    n_mem = len(active_users(ctx)) if g["kind"] == "all" else len(g["members"])
    head = st.container(key="room_head")
    c0, c1, c2 = head.columns([0.7, 5, 2.4], vertical_alignment="center")
    with c0:
        with st.container(key="chat_back"):
            st.button("‹", key="chat_back_btn", on_click=_close, help="回聊天列表")
    sub = "全體成員" if g["kind"] == "all" else "、".join(name(ctx, u) for u in g["members"])
    c1.markdown(f'<div class="room-head">{_esc(g["name"])}（{n_mem}）</div><div class="room-sub">{_esc(sub)}</div>',
                unsafe_allow_html=True)
    with c2:
        view = st.segmented_control("檢視", ["聊天", "記事本"], default="聊天", key=f"chat_view_{gid}",
                                    label_visibility="collapsed") or "聊天"
    pinned = next((m for m in ctx.sch.get("messages", []) if m["id"] == g.get("pinned")), None)
    if pinned:
        p1, p2 = st.columns([6, 1], vertical_alignment="center")
        p1.info(f"📌 {name(ctx, pinned['user_id'])}：{pinned['text']}")
        if p2.button("前往", key=f"pin_go_{gid}", width="stretch"):
            st.session_state["chat_jump"] = pinned["id"]
    if view == "記事本":
        group_notebook(ctx, g, admin)
        return

    @st.fragment(run_every=5)
    def messages_view():
        fresh = store.load_school(max_age=0)  # 每 5 秒檢查新訊息與已讀
        msgs = sorted([m for m in fresh.get("messages", []) if m["group_id"] == gid], key=lambda m: m["ts"])
        with st.container(height=520, border=False, key="chat_box"):
            if not msgs:
                st.caption("還沒有訊息，說聲嗨吧。")
            day = ""
            jump = st.session_state.get("chat_jump")
            ji = next((i for i, m in enumerate(msgs) if m["id"] == jump), None)
            for m in msgs[max(0, min(ji, len(msgs) - 80)) if ji is not None else -80:]:
                d = m["ts"][:10]
                if d != day:
                    day = d
                    st.markdown(f'<div class="ln-day"><span>{d[5:].replace("-", "/")}</span></div>', unsafe_allow_html=True)
                mine = m["user_id"] == me
                bubble(ctx, m, mine, read_count(fresh, g, m, me) if mine else 0, g["kind"])
        import streamlit.components.v1 as components  # 打開就停在最新訊息
        jid = st.session_state.pop("chat_jump", "") or ""
        seen_key = f"chat_seen_{gid}"
        if not jid and st.session_state.get(seen_key) == len(msgs):
            return  # 沒有新訊息：不要把正在往上翻的畫面拉回最底
        st.session_state[seen_key] = len(msgs)
        components.html(f"""<script>/*{len(msgs)}{jid}*/setTimeout(()=>{{const D=window.parent.document, b=D.querySelector('.st-key-chat_box');
            if(!b) return; const t=D.getElementById('m-{jid}');
            if(t){{t.scrollIntoView({{block:'center'}}); t.classList.add('ln-flash');}}
            else {{b.scrollTop=b.scrollHeight; [...b.querySelectorAll('*')].forEach(e=>{{if(e.scrollHeight>e.clientHeight+5)e.scrollTop=e.scrollHeight}})}}}},300)</script>""", height=0)
        if msgs and joined:
            mark_read(fresh, me, gid, msgs[-1]["ts"])

    st.session_state.pop(f"chat_seen_{gid}", None)  # 剛進來、送出後一律捲到最新
    messages_view()

    if joined:
        sent = st.chat_input("輸入訊息…（＋ 可傳照片或檔案）", key=f"chat_in_{gid}", accept_file="multiple",
                             file_type=PHOTO_EXT + FILE_EXT, max_upload_size=MAX_FILE // (1024 * 1024))
        if sent:
            text = (sent.text or "").strip()[:2000]
            for f in sent.files or []:
                ctx.sch.setdefault("messages", []).append(file_message(f, gid, me))
            if text:
                ctx.sch.setdefault("messages", []).append({"id": store.uid("M"), "group_id": gid, "user_id": me,
                                                           "text": text, "ts": now()})
            if text or sent.files:
                store.save_school(ctx.sch)
                st.rerun()
    else:
        st.caption("您以管理身分檢視這個群組，未加入成員，無法發言。")
    if admin:
        with st.expander("⚙ 群組設定（幹部）"):
            group_settings(ctx, g)


def admin_overview(ctx: Ctx, gs: list) -> None:
    me = ctx.me["user_id"]
    msgs_all = ctx.sch.get("messages", [])
    st.markdown("**群組總覽**")
    st.dataframe(pd.DataFrame([{
        "群組": g["name"], "類型": {"all": "全體", "teacher": "教師聯絡", "group": "自訂"}.get(g["kind"], g["kind"]),
        "成員數": "全體" if g["kind"] == "all" else f"{len(g['members'])} 人",
        "訊息數": sum(m["group_id"] == g["id"] for m in msgs_all),
        "我是否成員": "✔" if g["kind"] == "all" or me in g["members"] else "（管理檢視）"} for g in gs]),
        hide_index=True, width="stretch")


def group_settings(ctx: Ctx, g: dict) -> None:
    gid = g["id"]
    recent = [m for m in ctx.sch.get("messages", []) if m["group_id"] == gid][-20:]
    if recent:
        pid = st.selectbox("置頂公告", [""] + [m["id"] for m in recent], key=f"pin_{gid}",
                           index=([""] + [m["id"] for m in recent]).index(g.get("pinned", "")) if g.get("pinned", "") in [m["id"] for m in recent] else 0,
                           format_func=lambda i: "（不置頂）" if not i else
                           (lambda m: f"{name(ctx, m['user_id'])}：{m['text'][:30]}")(next(x for x in recent if x["id"] == i)))
        if st.button("更新置頂", key=f"pinb_{gid}"):
            g["pinned"] = pid; store.save_school(ctx.sch); st.rerun()
    if g["kind"] != "all":
        act = active_users(ctx)
        nm = st.text_input("群組名稱", g["name"], key=f"gname_{gid}")
        mem = st.multiselect("成員", [u["user_id"] for u in act], default=[m for m in g["members"] if m in ctx.uby],
                             format_func=lambda u: name(ctx, u), key=f"gmem_{gid}")
        c1, c2 = st.columns(2)
        if c1.button("儲存群組設定", key=f"gsave_{gid}", type="primary", width="stretch"):
            added = set(mem) - set(g["members"])
            g.update(name=nm.strip() or g["name"], members=mem)
            notify(ctx.sch, added, "您被加入群組", f"「{g['name']}」", "💬 聯絡")
            store.save_school(ctx.sch); st.rerun()
        if c2.button("封存群組", key=f"garch_{gid}", width="stretch"):
            g["archived"] = True; store.save_school(ctx.sch); st.rerun()


def create_group(ctx: Ctx, me: str) -> None:
    st.markdown("**建立群組**")
    act = active_users(ctx)
    leaders = [u["user_id"] for u in act if ctx.has(u, "chat_admin")]
    mode = st.radio("類型", ["教師聯絡群組（幹部＋一位老師）", "自訂群組"], key="gnew_mode", horizontal=True)
    if mode.startswith("教師"):
        tch = [u["user_id"] for u in act if u["role"] == "teacher"]
        if not tch:
            st.caption("目前沒有跑課教師帳號。")
        else:
            t = st.selectbox("老師", tch, format_func=lambda u: name(ctx, u), key="gnew_t")
            mem = sorted(set(leaders) | {t})
            st.caption("成員：" + "、".join(name(ctx, u) for u in mem))
            if st.button("建立", key="gnew_tgo", type="primary"):
                new = {"id": store.uid("G"), "name": f"{name(ctx, t)}・聯絡", "kind": "teacher", "members": mem,
                       "created_by": me, "created_at": now(), "archived": False, "pinned": ""}
                ctx.sch.setdefault("groups", []).append(new)
                notify(ctx.sch, [m for m in mem if m != me], "您被加入群組", f"「{new['name']}」", "💬 聯絡")
                store.save_school(ctx.sch)
                st.query_params["g"] = new["id"]; st.rerun()
    else:
        nm = st.text_input("群組名稱", key="gnew_name", placeholder="例：國一教學組")
        mem = st.multiselect("成員", [u["user_id"] for u in act], default=[me], format_func=lambda u: name(ctx, u),
                             key="gnew_mem")
        if st.button("建立", key="gnew_go", type="primary", disabled=not nm.strip()):
            new = {"id": store.uid("G"), "name": nm.strip(), "kind": "group", "members": sorted(set(mem) | {me}),
                   "created_by": me, "created_at": now(), "archived": False, "pinned": ""}
            ctx.sch.setdefault("groups", []).append(new)
            notify(ctx.sch, [m for m in new["members"] if m != me], "您被加入群組", f"「{new['name']}」", "💬 聯絡")
            store.save_school(ctx.sch)
            st.query_params["g"] = new["id"]; st.rerun()


# ---------------- 講義回報 ----------------


def handout_label(h: dict) -> str:
    return f"{h['grade']}｜第 {h['segment']} 次段考｜{h['title']}"


def handout_users(ctx: Ctx, grade: str) -> set:
    """使用這份講義的老師：授課範圍或班級包含該年級的在職老師。"""
    by_class = {c["teacher_id"] for c in ctx.sch.get("classes", []) if c["grade"] == grade}
    return {u["user_id"] for u in active_users(ctx)
            if u["role"] == "teacher" and (grade in (u.get("grades") or []) or u["user_id"] in by_class)}


def pending_reviews(ctx: Ctx) -> int:
    return sum(1 for r in ctx.sch.get("reports", []) if r["status"] == "待審核")


def report_card(ctx: Ctx, r: dict, hs: dict) -> None:
    h = hs.get(r["handout_id"])
    badge = {"待審核": ":orange-background[⏳ 待審核]", "已發布": ":blue-background[📢 已發布・待修正]",
             "已修正": ":green-background[✅ 已修正]", "駁回": ":red-background[✖ 未通過]"}.get(r["status"], r["status"])
    st.markdown(f"{badge}　**{handout_label(h) if h else r['handout_id']}**")
    st.caption(f"{r['rtype']}｜位置：{r['where'] or '—'}｜{name(ctx, r['user_id'])}｜{short_time(r['ts'])}")
    st.markdown(r["text"])
    show_photo(r.get("photo", ""))
    if r.get("review_note"):
        st.caption(f"審核說明（{name(ctx, r.get('reviewed_by', ''))}）：{r['review_note']}")
    if r.get("fixed_note"):
        st.caption(f"修正說明（{name(ctx, r.get('fixed_by', ''))}）：{r['fixed_note']}")


def page_report(ctx: Ctx) -> None:
    st.title("講義回報")
    st.caption("發現講義錯誤或可以改善的地方，在這裡回報。幹部確認後，會通知所有使用這份講義的老師，並交給講義編輯修正。")
    me = ctx.me["user_id"]
    hs = {h["id"]: h for h in ctx.sch.get("handouts", [])}
    grades = ctx.grades_all if ctx.has(ctx.me, "prep_all") else (ctx.me.get("grades") or [])
    mine_h = [h for h in ctx.sch.get("handouts", []) if h["grade"] in grades]
    reports = ctx.sch.setdefault("reports", [])
    reviewer, editor = ctx.has(ctx.me, "report_review"), ctx.has(ctx.me, "handout_edit")
    pend = [r for r in reports if r["status"] == "待審核"]
    tofix = [r for r in reports if r["status"] == "已發布"]
    names = ["＋ 回報", "📋 勘誤公告", "我的回報"] + ([f"審核（{len(pend)}）"] if reviewer else []) + \
            ([f"待修正（{len(tofix)}）"] if editor else [])
    tabs = st.tabs(names)

    with tabs[0]:
        if not mine_h:
            st.info("您的授課範圍目前沒有講義。")
        else:
            with st.form("rep_new", clear_on_submit=True):
                hid = st.selectbox("講義", [h["id"] for h in mine_h], format_func=lambda i: handout_label(hs[i]))
                where = st.text_input("位置", placeholder="例：第 3 頁 例題 2")
                rtype = st.selectbox("問題類型", REPORT_TYPES)
                text = st.text_area("說明", placeholder="哪裡有問題、正確應該是什麼")
                ph = st.file_uploader("照片（可選，5 MB 以內）", type=["jpg", "jpeg", "png", "webp"])
                go = st.form_submit_button("送出回報", type="primary", width="stretch")
            if go:
                if not text.strip():
                    st.error("請填寫說明")
                else:
                    r = {"id": store.uid("R"), "handout_id": hid, "grade": hs[hid]["grade"], "where": where.strip(),
                         "rtype": rtype, "text": text.strip()[:2000], "photo": save_photo(ph, "R"), "user_id": me,
                         "ts": now(), "status": "待審核"}
                    reports.append(r)
                    revs = [u["user_id"] for u in active_users(ctx) if ctx.has(u, "report_review") and u["user_id"] != me]
                    notify(ctx.sch, revs, "新的講義回報待審核", f"{handout_label(hs[hid])}：{rtype}", "📮 講義回報")
                    store.save_school(ctx.sch)
                    st.success("已送出，幹部審核後會通知您")

    with tabs[1]:
        pub = [r for r in reports if r["status"] in ("已發布", "已修正") and r["grade"] in grades]
        if not pub:
            st.caption("您的授課範圍目前沒有勘誤。")
        for r in sorted(pub, key=lambda r: r["ts"], reverse=True):
            with st.container(border=True):
                st.markdown("✅ 已修正" if r["status"] == "已修正" else "⚠️ 尚待修正")
                report_card(ctx, r, hs)

    with tabs[2]:
        mine = [r for r in reports if r["user_id"] == me]
        if not mine:
            st.caption("您還沒有回報。")
        for r in sorted(mine, key=lambda r: r["ts"], reverse=True):
            with st.container(border=True):
                report_card(ctx, r, hs)

    k = 3
    if reviewer:
        with tabs[k]:
            if not pend:
                st.caption("沒有待審核的回報。")
            for r in sorted(pend, key=lambda r: r["ts"]):
                with st.container(border=True):
                    report_card(ctx, r, hs)
                    note = st.text_input("審核說明（發布時會一起通知）", key=f"rv_note_{r['id']}")
                    c1, c2 = st.columns(2)
                    if c1.button("確認並發布", key=f"rv_ok_{r['id']}", type="primary", width="stretch"):
                        r.update(status="已發布", review_note=note.strip(), reviewed_by=me, reviewed_at=now())
                        h = hs.get(r["handout_id"], {})
                        users = handout_users(ctx, r["grade"])
                        notify(ctx.sch, users, "講義勘誤", f"{handout_label(h) if h else ''}｜{r['where']}：{r['text'][:60]}",
                               "📮 講義回報")
                        eds = [u["user_id"] for u in active_users(ctx) if ctx.has(u, "handout_edit")]
                        notify(ctx.sch, eds, "講義需要修正", f"{handout_label(h) if h else ''}｜{r['rtype']}｜{r['where']}",
                               "📮 講義回報")
                        notify(ctx.sch, [r["user_id"]], "您的回報已確認", f"{handout_label(h) if h else ''}，已通知相關老師與編輯",
                               "📮 講義回報")
                        store.save_school(ctx.sch); st.rerun()
                    if c2.button("駁回", key=f"rv_no_{r['id']}", width="stretch"):
                        r.update(status="駁回", review_note=note.strip() or "未說明", reviewed_by=me, reviewed_at=now())
                        notify(ctx.sch, [r["user_id"]], "您的回報未通過", f"說明：{r['review_note']}", "📮 講義回報")
                        store.save_school(ctx.sch); st.rerun()
        k += 1
    if editor:
        with tabs[k]:
            if not tofix:
                st.caption("沒有待修正的講義。")
            for r in sorted(tofix, key=lambda r: r["ts"]):
                with st.container(border=True):
                    report_card(ctx, r, hs)
                    fn = st.text_input("修正說明", key=f"fx_note_{r['id']}", placeholder="例：已更正第 2 頁例題 1 答案")
                    pdf = st.file_uploader("上傳修正後的講義 PDF（可選；上傳即發布新版本）", type=["pdf"], key=f"fx_pdf_{r['id']}")
                    if st.button("標記已修正", key=f"fx_ok_{r['id']}", type="primary", width="stretch"):
                        note = fn.strip() or "已修正"
                        if pdf is not None and pdf.getvalue().startswith(b"%PDF"):
                            import services
                            ver = services.save_handout_version(ctx.sch, r["handout_id"], pdf.getvalue(), note, me, [r["id"]])
                            note = f"{note}（講義已更新到 {ver}）"
                        r.update(status="已修正", fixed_note=note, fixed_by=me, fixed_at=now())
                        h = hs.get(r["handout_id"], {})
                        notify(ctx.sch, handout_users(ctx, r["grade"]) | {r["user_id"]}, "講義已修正",
                               f"{handout_label(h) if h else ''}｜{r['fixed_note']}", "📮 講義回報")
                        store.save_school(ctx.sch); st.rerun()


# ---------------- 教學筆記 ----------------
@st.cache_data
def chapters() -> dict:
    return json.loads((HERE / "qbank" / "chapters.json").read_text(encoding="utf-8"))


def page_notes(ctx: Ctx) -> None:
    st.title("教學筆記")
    st.caption("版書、教學心得、易錯點，依章節歸檔；不會被聊天訊息洗掉，新老師也能按章節找到。")
    me = ctx.me["user_id"]
    allow = ctx.grades_all if ctx.has(ctx.me, "prep_all") else (ctx.me.get("grades") or [])
    gks = [g for g in chapters()["grades"] if g["grade"] in allow]
    if not gks:
        st.info("尚未指派授課範圍，請洽教務長。")
        return
    notes = ctx.sch.setdefault("notes", [])
    cnt = {}
    for n in notes:
        cnt[n["chapter_code"]] = cnt.get(n["chapter_code"], 0) + 1
    c1, c2 = st.columns([1, 2])
    gk = c1.selectbox("年級學期", [g["key"] for g in gks], key="nt_g")
    g = next(x for x in gks if x["key"] == gk)
    ch = c2.selectbox("章", [c["code"] for c in g["chapters"]], key="nt_ch",
                      format_func=lambda code: (lambda c: f"{c['no'] or ''}{'. ' if c['no'] else ''}{c['name']}"
                                                f"（{cnt.get(code, 0)}）")(next(x for x in g["chapters"] if x["code"] == code)))
    kw = st.text_input("搜尋（標題、內容）", key="nt_kw")
    with st.expander("＋ 新增筆記"):
        with st.form(f"nt_new_{ch}", clear_on_submit=True):
            title = st.text_input("標題", placeholder="例：絕對值的數線版書")
            text = st.text_area("內容", placeholder="重點、易錯點、課堂上好用的說法…")
            ph = st.file_uploader("版書照片（可選）", type=["jpg", "jpeg", "png", "webp"])
            go = st.form_submit_button("發布", type="primary", width="stretch")
        if go:
            if not title.strip():
                st.error("請填標題")
            else:
                notes.append({"id": store.uid("T"), "grade_key": gk, "chapter_code": ch, "title": title.strip()[:80],
                              "text": text.strip()[:5000], "photo": save_photo(ph, "T"), "user_id": me, "ts": now()})
                store.save_school(ctx.sch); st.rerun()
    items = [n for n in notes if n["chapter_code"] == ch and
             (not kw.strip() or kw.strip() in n["title"] or kw.strip() in n["text"])]
    if not items:
        st.caption("這一章還沒有筆記。")
    for n in sorted(items, key=lambda n: n["ts"], reverse=True):
        with st.container(border=True):
            st.markdown(f"**{n['title']}**")
            st.caption(f"{name(ctx, n['user_id'])}｜{short_time(n['ts'])}")
            if n["text"]:
                st.markdown(n["text"])
            show_photo(n.get("photo", ""))
            if n["user_id"] == me or ctx.has(ctx.me, "chat_admin"):
                if st.button("刪除", key=f"nt_del_{n['id']}"):
                    ctx.sch["notes"] = [x for x in notes if x["id"] != n["id"]]
                    store.save_school(ctx.sch); st.rerun()


# ---------------- 通知中心 ----------------
def page_notifs(ctx: Ctx) -> None:
    st.title("通知")
    me = ctx.me["user_id"]
    mine = sorted([n for n in ctx.sch.get("notifs", []) if n["user_id"] == me], key=lambda n: n["ts"], reverse=True)
    mine = [n for n in mine if not n["read"]] + [n for n in mine if n["read"]]  # 未讀在上面
    unread = [n for n in mine if not n["read"]]
    if unread and st.button(f"全部標為已讀（{len(unread)}）", width="stretch"):
        for n in unread:
            n["read"] = True
        store.save_school(ctx.sch); st.rerun()
    if not mine:
        st.caption("目前沒有通知。")
    for n in mine[:100]:
        with st.container(border=True):
            st.markdown(("🔴 " if not n["read"] else "") + f"**{n['title']}**　"
                        f"<span style='opacity:.6;font-size:.8rem'>{short_time(n['ts'])}</span>", unsafe_allow_html=True)
            if n["body"]:
                st.caption(n["body"])
            b1, b2, _ = st.columns([1, 1.4, 3])
            if not n["read"] and b1.button("✓ 已讀", key=f"nf_rd_{n['id']}", width="stretch"):
                n["read"] = True
                store.save_school(ctx.sch); st.rerun()
            if b2.button(f"前往「{n['page']}」", key=f"nf_go_{n['id']}", width="stretch"):
                n["read"] = True
                store.save_school(ctx.sch)
                st.session_state["nav_to"] = n["page"]; st.rerun()
