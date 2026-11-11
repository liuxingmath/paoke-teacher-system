"""題庫系統頁面：依章節篩選 → 預覽（LaTeX）→ 選入試卷 → 試卷預覽。

資料：qbank/chapters.json（章節架構）、data/qbank.sqlite（由 qbank/tools/ingest.py 寫入）。
匯出 Word（依薇閣規範）尚未實作，見 README。
"""
from __future__ import annotations
import json, re, sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
CHAPTERS = HERE / "qbank" / "chapters.json"
DB = HERE / "data" / "qbank.sqlite"
BATCHES = HERE / "qbank" / "batches"
LETTERS = "ABCDE"
QTYPES = ["單選", "多選", "是非", "填充", "計算", "證明", "作圖", "題組", "混合"]
DIFFS = ["易", "中", "難", "未分類"]
DIFF_COLOR = {"易": "green", "中": "orange", "難": "red"}
DIFF_BG = {"易": "background-color:#2e7d32;color:#fff", "中": "background-color:#ef8f00;color:#fff",
           "難": "background-color:#c62828;color:#fff"}


def diff_badge(d: str) -> str:
    """難度色塊：易＝綠、中＝橘、難＝紅。"""
    c = DIFF_COLOR.get(d)
    return f":{c}-background[**難度 {d}**]" if c else f"難度 {d}"


@st.cache_data
def chapters() -> dict:
    return json.loads(CHAPTERS.read_text(encoding="utf-8"))


def db():
    import db as _db
    if not _db.exists("qbank", DB):
        return None
    if _db.is_pg():
        con = _db.connect("qbank")
        con.execute(_db.QUESTIONS_SCHEMA)
        return con
    con = sqlite3.connect(DB)
    con.execute(_db.QUESTIONS_SCHEMA)
    return con


def counts_by(col: str, where: str = "", args: tuple = ()) -> dict:
    con = db()
    if not con:
        return {}
    try:
        return dict(con.execute(f"select {col}, count(*) from questions {where} group by 1", args).fetchall())
    finally:
        con.close()


def query(chapter: str, section: str, qtypes, diffs, sources, statuses, kw: str) -> list[dict]:
    con = db()
    if not con:
        return []
    sql, args = "select json from questions where chapter_code=?", [chapter]
    if section:
        sql += " and section_code=?"; args.append(section)
    for col, vals in (("qtype", qtypes), ("difficulty", diffs), ("source", sources), ("status", statuses)):
        if vals:
            sql += f" and {col} in ({','.join('?' * len(vals))})"; args += list(vals)
    if kw.strip():
        sql += " and search_text like ?"; args.append(f"%{kw.strip()}%")
    sql += " order by section_code, id"
    try:
        return [json.loads(r[0]) for r in con.execute(sql, args)]
    finally:
        con.close()


def get_items(ids: list[str]) -> dict:
    con = db()
    if not con or not ids:
        return {}
    try:
        rows = con.execute(f"select id, json from questions where id in ({','.join('?' * len(ids))})", ids).fetchall()
        return {i: json.loads(j) for i, j in rows}
    finally:
        con.close()


def set_status(qid: str, status: str, who: str) -> None:
    con = db()
    item = json.loads(con.execute("select json from questions where id=?", (qid,)).fetchone()[0])
    item["status"] = status
    item.setdefault("review", {})["checked_by"] = who
    con.execute("update questions set status=?, json=? where id=?", (status, json.dumps(item, ensure_ascii=False), qid))
    con.commit(); con.close()


def original_image(item: dict) -> Path | None:
    ref = (item.get("source_ref") or {}).get("item_id")
    if not ref or not BATCHES.exists():
        return None
    return next(iter(BATCHES.glob(f"*/items/{ref}/content.webp")), None)


def fig_text(s: str, item: dict) -> str:
    """[圖N] → 有結構化資料（kind＋spec）就當場畫成向量圖；否則顯示佔位與說明。"""
    import figures
    for i, f in enumerate(item.get("figures") or [], start=1):
        tag = f"[圖{i}]"
        if tag in s:
            pic = figures.img_html(f)
            note = (f.get("note") or "").replace("待裁切｜", "")
            s = s.replace(tag, pic if pic else (f"〔圖{i}：{note}〕" if not f.get("file") else f"〔圖{i}〕"))
    return s


def render_question(item: dict, no: int | None = None, show_answer: bool = False) -> None:
    head = f"**{no}.** " if no else ""
    if item.get("preamble"):
        st.markdown(head + fig_text(item["preamble"], item), unsafe_allow_html=True); head = ""
    for qi, q in enumerate(item["questions"]):
        sub = f"({qi + 1}) " if len(item["questions"]) > 1 else ""
        st.markdown(head + sub + fig_text(q["stem"], item), unsafe_allow_html=True)
        head = ""
        if q["options"]:
            opts = [f"({LETTERS[i]}) {fig_text(o, item)}" for i, o in enumerate(q["options"])]
            # 依選項長度決定一行放幾個（對應薇閣規範：四欄／兩欄／單欄）
            longest = max(len(o) for o in q["options"])
            per_row = 4 if longest <= 8 else 2 if longest <= 20 else 1
            if any("<img" in o for o in opts):
                per_row = 2  # 圖形選項：兩欄，圖才不會太小
            for k in range(0, len(opts), per_row):
                cols = st.columns(per_row)
                for c, o in zip(cols, opts[k:k + per_row]):
                    c.markdown(o, unsafe_allow_html=True)
        if show_answer:
            ans = "、".join(q["answer"])
            st.markdown(f":green[**答案**：{ans}]" + (f"　　**解析**：{q['solution']}" if q["solution"] else ""))


def tags(item: dict) -> str:
    color = {"正式": "green", "待審": "orange", "草稿": "gray"}.get(item["status"], "gray")
    lit = "　:violet[素養]" if item.get("literacy") else ""
    return (f":blue[{item['qtype']}]　" + diff_badge(item['difficulty']) + f"　:{color}[{item['status']}]{lit}　"
            f"來源：**{item['source']}**" + (f"（{item['source_detail']}）" if item.get("source_detail") else "")
            + f"　`{item['id']}`")


def upload_tab() -> None:
    """管理員：上傳符合規範的 JSONL → 檢查 → 寫入題庫。"""
    import sys
    tools = HERE / "qbank" / "tools"
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    import ingest, validate
    st.caption("上傳符合《題庫資料規範 v1.0》的 .jsonl 檔（一行一題）。先檢查，合格的題目才會寫入；已設為「正式」的題目不會被覆蓋。")
    f = st.file_uploader("選擇 .jsonl 檔", type=["jsonl"], key="qb_up")
    if f is None:
        return
    lines = [l for l in f.getvalue().decode("utf-8-sig").splitlines() if l.strip()]
    chs = validate.load_chapters()
    rows = []
    for n, line in enumerate(lines, start=1):
        try:
            it = json.loads(line)
            err, warn = validate.check(it, chs)
            rows.append({"行": n, "題號": it.get("id"), "結果": "不合格" if err else "合格",
                         "說明": "；".join(err or warn)[:200]})
        except json.JSONDecodeError as e:
            rows.append({"行": n, "題號": "", "結果": "不合格", "說明": f"JSON 格式錯誤：{e}"})
    ok = sum(r["結果"] == "合格" for r in rows)
    st.markdown(f"共 {len(rows)} 題：**合格 {ok}**、不合格 {len(rows) - ok}")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if st.button(f"寫入題庫（{ok} 題）", type="primary", disabled=ok == 0, key="qb_up_go"):
        inbox = HERE / "qbank" / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        p = inbox / Path(f.name).name
        p.write_text("\n".join(lines), encoding="utf-8")
        ingest.DB = DB
        stat = ingest.ingest(p)
        st.success(f"寫入 {stat['ok']} 題；不合格 {stat['fail']} 題；已是正式而略過 {stat['skip_official']} 題")


def plain(s: str, n: int = 40) -> str:
    t = re.sub(r"\$([^$]*)\$", r"\1", s or "")
    t = re.sub(r"\\[A-Za-z]+", "", t).replace("{", "").replace("}", "")
    return t[:n] + ("…" if len(t) > n else "")


def qr_tab() -> None:
    """管理員：每題設定 YouTube 講解網址、啟用／停用、看掃描次數、下載 QR。"""
    import qr_links
    addon = qr_links.mode() == "addon"
    on = st.toggle("加值功能：自有網域短網址＋掃描統計", value=addon, key="qr_mode")
    if on != addon:
        qr_links.set_setting("qr_mode", "addon" if on else "basic"); st.rerun()
    base = qr_links.get_setting("public_base_url", "http://localhost:8502")
    if not addon:
        st.caption("**基本版**：QR 直接連到 YouTube 講解影片，不需要網域與主機。學生掃了直接看，不需登入。")
        with st.expander("加值功能可以多做什麼？"):
            st.markdown("- **換影片不用重印講義**：QR 連到自己的網址，再轉到 YouTube，影片重錄或更正直接換\n"
                        "- **掃描統計**：每題被掃幾次、最後一次何時，看出學生最常卡在哪裡\n"
                        "- **單題停用**：影片被濫用或內容有誤時，立即關閉該題\n"
                        "- **品牌一致**：QR 網址是自己的網域\n\n"
                        "需要：自有網域＋系統上線（HTTPS）。注意：基本版已印出的 QR 直接指向 YouTube，之後開啟加值功能不會改變它們。")
    else:
        st.caption("**加值版**：學生掃 QR → 系統短網址（不需登入）→ 播放講解。影片可隨時更換、可單題停用、記錄掃描次數。")
        c = st.columns([4, 1])
        nb = c[0].text_input("系統公開網址（QR 內容的開頭）", base, key="qr_base",
                             help="上雲後改成正式網址，例如 https://xxx.example.com。已印出的 QR 用的是印製當時的網址，正式印講義前請先確定。")
        if c[1].button("儲存網址", key="qr_base_save"):
            qr_links.set_setting("public_base_url", nb.strip()); st.rerun()
        if base.startswith("http://localhost"):
            st.warning("目前是本機網址，手機掃了連不到；上線後請改成正式網址再印 QR。")

    data = chapters()
    by_ch = counts_by("chapter_code")
    gks = [g for g in data["grades"] if any(by_ch.get(c["code"]) for c in g["chapters"])]
    if not gks:
        st.info("題庫還沒有題目。")
        return
    c = st.columns(2)
    gk = c[0].selectbox("年級學期", [g["key"] for g in gks], key="qr_g")
    g = next(x for x in gks if x["key"] == gk)
    chs = [x for x in g["chapters"] if by_ch.get(x["code"])]
    ch = c[1].selectbox("章", [x["code"] for x in chs], key="qr_ch",
                        format_func=lambda code: f"{next(x['name'] for x in chs if x['code'] == code)}（{by_ch.get(code, 0)} 題）")
    items = query(ch, "", [], [], [], [], "")
    links = qr_links.all_for([i["id"] for i in items])
    tag, tag_name = "", ""
    if addon:
        import store
        classes = store.load_school()["classes"]
        kname = {k["id"]: k["name"] for k in store.load_school()["cram_schools"]}
        opts = [""] + [c["id"] for c in classes]
        lab = lambda cid: "不分班（只統計總次數）" if not cid else (lambda c: f"{kname.get(c['school_id'], '')}｜{c['grade']}{c['subject']}｜"
                                                                       f"週{'一二三四五六日'[c['weekday']]}")(next(c for c in classes if c["id"] == cid))
        cid = st.selectbox("這批 QR 要印給哪一班（分班印製才能統計到班級／老師／補習班）", opts, format_func=lab, key="qr_cls")
        if cid:
            tag, tag_name = qr_links.class_tag(cid), lab(cid).replace("｜", "_")
    df = pd.DataFrame([{"題號": i["id"], "題目": plain(i["questions"][0]["stem"]),
                        "代碼": links.get(i["id"], {}).get("code", ""),
                        "YouTube 網址": links.get(i["id"], {}).get("video_url", ""),
                        "啟用": bool(links.get(i["id"], {}).get("enabled", 1)),
                        "掃描次數": links.get(i["id"], {}).get("scans", 0)} for i in items])
    if not addon:
        df = df.drop(columns=["代碼", "掃描次數"])
    ed = st.data_editor(df, hide_index=True, width="stretch", key=f"qr_ed_{ch}_{qr_links.mode()}",
                        disabled=["題號", "題目", "代碼", "掃描次數"],
                        column_config={"YouTube 網址": st.column_config.TextColumn(width="large")})
    a, b = st.columns(2)
    if a.button("儲存影片設定", type="primary", key="qr_save", width="stretch"):
        errs, n = [], 0
        for r in ed.fillna("").to_dict("records"):
            old = links.get(r["題號"], {})
            if r["YouTube 網址"] == old.get("video_url", "") and bool(r["啟用"]) == bool(old.get("enabled", 1)) and old:
                continue
            if not r["YouTube 網址"] and not old:
                continue
            try:
                qr_links.set_video(r["題號"], r["YouTube 網址"], bool(r["啟用"])); n += 1
            except ValueError as e:
                errs.append(f"{r['題號']}：{e}")
        if errs:
            st.error(f"已更新 {n} 題；以下網址無法辨識，未儲存：" + "；".join(errs))
        else:
            st.rerun()
    if b.button("下載本章 QR（ZIP）", key="qr_zip", width="stretch"):
        pairs = [(i["id"], u) for i in items if (u := qr_links.target(i["id"], base, tag))]
        if len(pairs) < len(items):
            st.info(f"{len(items) - len(pairs)} 題沒有影片或已停用，未產生 QR。")
        st.session_state["qr_zip_data"] = ((ch, tag), qr_links.qr_zip(pairs))
    if st.session_state.get("qr_zip_data", (None,))[0] == (ch, tag):
        st.download_button("⬇ 下載 QR 壓縮檔", st.session_state["qr_zip_data"][1],
                           f"QR_{ch.replace('/', '_')}" + (f"_{tag_name}" if tag_name else "") + ".zip", "application/zip", key="qr_zip_dl")
    st.divider()
    pick = st.selectbox("單題預覽", [i["id"] for i in items], key="qr_pick",
                        format_func=lambda i: f"{i}｜{plain(next(x for x in items if x['id'] == i)['questions'][0]['stem'], 24)}")
    url = qr_links.target(pick, base, tag)
    if not url:
        st.info("這題還沒有設定 YouTube 網址（或已停用），設定後才能產生 QR。")
        return
    rec = qr_links.get(pick) or {}
    c = st.columns([1, 2])
    c[0].image(qr_links.qr_png(url), width=180)
    info = f"**QR 網址** {url}"
    if addon:
        info += (f"\n\n**代碼** `{rec.get('code', '')}`\n\n**掃描** {rec.get('scans', 0)} 次"
                 + (f"（最後 {rec['last_scan']}）" if rec.get("last_scan") else "")
                 + ("\n\n:red[已停用]" if not rec.get("enabled", 1) else "")
                 + ("\n\n:orange[尚未設定影片]" if not rec.get("video_url") else ""))
    c[1].markdown(info)
    c[1].download_button("下載這張 QR（PNG）", qr_links.qr_png(url), f"{pick}.png", "image/png", key="qr_one")



def scan_stats() -> None:
    """掃描統計：依補習班、老師、班級、題目。分班印製的 QR 才統計得到班級（學生免登入，所以不到個人）。"""
    import datetime as _dt
    import qr_links, store
    st.subheader("📊 掃描統計")
    c = st.columns(2)
    since = c[0].date_input("起", _dt.date.today() - _dt.timedelta(days=30), key="qs_s")
    until = c[1].date_input("迄", _dt.date.today(), key="qs_e")
    rows = qr_links.scans(since.isoformat(), (until + _dt.timedelta(days=1)).isoformat())
    if not rows:
        st.caption("這段期間還沒有掃描紀錄。"); return
    sch, users = store.load_school(), {u["user_id"]: u["name"] for u in store.load_users()["users"]}
    kname = {k["id"]: k["name"] for k in sch["cram_schools"]}
    by_tag = {qr_links.class_tag(c["id"]): c for c in sch["classes"]}
    df = pd.DataFrame([{**r, "補習班": kname.get(by_tag[r["class_tag"]]["school_id"], "") if r["class_tag"] in by_tag else "（不分班）",
                        "老師": users.get(by_tag[r["class_tag"]]["teacher_id"], "") if r["class_tag"] in by_tag else "（不分班）",
                        "班級": (lambda x: f"{kname.get(x['school_id'], '')}｜{x['grade']}{x['subject']}")(by_tag[r["class_tag"]])
                        if r["class_tag"] in by_tag else "（不分班）"} for r in rows])
    m = st.columns(3)
    m[0].metric("掃描次數", len(df)); m[1].metric("有掃描的題目", df["question_id"].nunique())
    m[2].metric("分班可辨識", f"{(df['補習班'] != '（不分班）').mean():.0%}")
    t1, t2, t3, t4 = st.tabs(["依補習班", "依老師", "依班級", "最常被掃的題目"])
    for tab, col in ((t1, "補習班"), (t2, "老師"), (t3, "班級")):
        with tab:
            g = df.groupby(col).agg(掃描次數=("ts", "count"), 題目數=("question_id", "nunique"),
                                    最後一次=("ts", "max")).sort_values("掃描次數", ascending=False).reset_index()
            g["最後一次"] = g["最後一次"].str.replace("T", " ").str[:16]
            st.dataframe(g, hide_index=True, width="stretch")
    with t4:
        top = df.groupby("question_id").agg(掃描次數=("ts", "count"), 班級數=("班級", "nunique")).sort_values(
            "掃描次數", ascending=False).head(20).reset_index().rename(columns={"question_id": "題號"})
        items = get_items(top["題號"].tolist())
        top.insert(1, "題目", [plain(items[i]["questions"][0]["stem"], 30) if i in items else "" for i in top["題號"]])
        st.dataframe(top, hide_index=True, width="stretch")
        st.caption("掃最多次的題目，通常就是學生最卡的地方，可以優先加強講解。")


def page(me: dict, has, grades_all: list[str]) -> None:
    st.title("題庫系統")
    data = chapters()
    st.session_state.setdefault("paper", [])
    full = has(me, "prep_all")
    allow = set(grades_all if full else (me.get("grades") or []))
    gkeys = [g for g in data["grades"] if g["grade"] in allow] if has(me, "qbank") else []
    admin = has(me, "qbank_admin")
    if not gkeys and not admin:
        st.info("尚未指派授課範圍，請洽教務長。")
        return
    by_ch = counts_by("chapter_code")
    total = sum(by_ch.values())
    st.caption(f"題庫目前共 {total} 題。題目由地端模型依《題庫資料規範》轉換後匯入；"
               "未轉換的章節會顯示 0 題。")
    if not gkeys:  # 只有管理權限、沒有選題範圍（例如系統管理員）
        t_up, t_qr, t_st = st.tabs(["⬆ 上傳建檔", "🔗 講解影片／QR", "📊 掃描統計"])
        with t_up:
            upload_tab()
        with t_qr:
            qr_tab()
        with t_st:
            scan_stats()
        return
    names = ["🔎 選題", f"📄 已選題目（{len(st.session_state.paper)}）"] + (["⬆ 上傳建檔", "🔗 講解影片／QR", "📊 掃描統計"] if admin else [])
    tabs = st.tabs(names)
    t_pick, t_paper = tabs[0], tabs[1]
    if admin:
        with tabs[2]:
            upload_tab()
        with tabs[3]:
            qr_tab()
        with tabs[4]:
            scan_stats()
    with t_pick:
        c = st.columns([1, 2, 2])
        gk = c[0].selectbox("年級學期", [g["key"] for g in gkeys], key="qb_g")
        g = next(x for x in gkeys if x["key"] == gk)
        chs = g["chapters"]
        ch = c[1].selectbox("章", [x["code"] for x in chs], key="qb_ch",
                            format_func=lambda code: (lambda x: f"{x['no'] or ''}{'. ' if x['no'] else ''}{x['name']}"
                                                      f"（{by_ch.get(code, 0)} 題）")(next(y for y in chs if y["code"] == code)))
        chx = next(x for x in chs if x["code"] == ch)
        by_sec = counts_by("section_code", "where chapter_code=?", (ch,))
        secs = [""] + [s["code"] for s in chx["sections"]]
        sec = c[2].selectbox("節", secs, key="qb_sec",
                             format_func=lambda s: "全部" if not s else
                             (lambda x: f"{x['name']}（{by_sec.get(s, 0)} 題）")(next(y for y in chx["sections"] if y["code"] == s)))
        if sec:
            ks = next(y for y in chx["sections"] if y["code"] == sec)["knowledge"]
            if ks:
                st.caption("知識點：" + "、".join(k["name"] for k in ks))
        c = st.columns(4)
        qt = c[0].multiselect("題型", QTYPES, key="qb_qt")
        df = c[1].multiselect("難度", DIFFS, key="qb_df")
        srcs = sorted(counts_by("source"))
        sr = c[2].multiselect("來源", srcs, key="qb_src")
        stt = c[3].multiselect("狀態", ["正式", "待審", "草稿"], key="qb_st")
        kw = st.text_input("關鍵字（題目、選項、答案、解析）", key="qb_kw")
        show_ans = st.toggle("顯示答案與解析", key="qb_ans")

        items = query(ch, sec, qt, df, sr, stt, kw)
        st.markdown(f"**符合 {len(items)} 題**　已選 {len(st.session_state.paper)} 題")
        if not items:
            st.info("這個範圍還沒有轉換好的題目。目前只有「國一上 › 數與數線」有 10 題示範。")
        if items:
            a, b, _ = st.columns([1, 1, 4])
            if a.button("全選本頁", key="qb_all"):
                for it in items:
                    if it["id"] not in st.session_state.paper:
                        st.session_state.paper.append(it["id"])
                st.rerun()
            if b.button("取消本頁", key="qb_none"):
                ids = {it["id"] for it in items}
                st.session_state.paper = [i for i in st.session_state.paper if i not in ids]
                st.rerun()
        for it in items:
            picked = it["id"] in st.session_state.paper
            with st.container(border=True):
                top = st.columns([6, 1])
                top[0].markdown(tags(it))
                if top[1].checkbox("選入", value=picked, key=f"pk_{it['id']}") != picked:
                    if picked:
                        st.session_state.paper.remove(it["id"])
                    else:
                        st.session_state.paper.append(it["id"])
                    st.rerun()
                render_question(it, show_answer=show_ans)
                note = (it.get("review") or {}).get("notes")
                if note:
                    st.caption(f"建檔備註：{note}")
                img = original_image(it)
                if img:
                    with st.expander("原圖（核對用）"):
                        st.image(str(img))
                if has(me, "prep_manage") and it["status"] != "正式":
                    if st.button("✔ 核對無誤，設為正式", key=f"ok_{it['id']}"):
                        set_status(it["id"], "正式", me["user_id"]); st.rerun()

    with t_paper:
        ids = st.session_state.paper
        if not ids:
            st.info("尚未選題。在「選題」分頁勾選「選入」。")
            return
        got = get_items(ids)
        ids = [i for i in ids if i in got]
        st.session_state.paper = ids
        rows = [{"序": n + 1, "題號": i, "題型": got[i]["qtype"], "難度": got[i]["difficulty"],
                 "章節": got[i].get("section_code") or got[i]["chapter_code"], "來源": got[i]["source"]}
                for n, i in enumerate(ids)]
        st.dataframe(pd.DataFrame(rows).style.map(lambda v: DIFF_BG.get(v, ""), subset=["難度"]),
                     hide_index=True, width="stretch")
        c = st.columns(4)
        c[0].metric("題數", len(ids))
        for col, d in zip(c[1:], ["易", "中", "難"]):
            col.metric(f":{DIFF_COLOR[d]}[● {d}]", sum(got[i]["difficulty"] == d for i in ids))
        c = st.columns([2, 1, 1, 1])
        sel = c[0].selectbox("調整題目", ids, format_func=lambda i: f"{ids.index(i) + 1}. {i}", key="pp_sel")
        k = ids.index(sel)
        if c[1].button("上移", disabled=k == 0, key="pp_up"):
            ids[k - 1], ids[k] = ids[k], ids[k - 1]; st.rerun()
        if c[2].button("下移", disabled=k == len(ids) - 1, key="pp_dn"):
            ids[k + 1], ids[k] = ids[k], ids[k + 1]; st.rerun()
        if c[3].button("移除", key="pp_rm"):
            ids.remove(sel); st.rerun()
        if st.button("清空已選", key="pp_clear"):
            st.session_state.paper = []; st.rerun()
        st.divider()
        st.subheader("試卷預覽")
        st.caption("預覽版面；匯出 Word（依薇閣規範）尚未實作。")
        for n, i in enumerate(ids, start=1):
            render_question(got[i], no=n)
        st.divider()
        st.markdown("**答案**　" + "　".join(f"{n}. {'、'.join(a for q in got[i]['questions'] for a in q['answer'])}"
                                         for n, i in enumerate(ids, start=1)))
