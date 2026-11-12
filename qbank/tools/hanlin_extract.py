"""從翰林光碟依「章」抽出一批題目，給地端模型轉換用（可重複執行）。

用法（先在檔案總管雙擊 ISO 掛載，或 PowerShell：Mount-DiskImage -ImagePath <iso>）：
  python -X utf8 qbank/tools/hanlin_extract.py --bank jh --resource "E:\\115上翰林國中數學題庫\\resources\\115上翰林國中數學題庫-resource.sqlite" --chapter 國一上/1 --limit 10

參數：
  --bank        jh（國中）或 sh（高中）
  --resource    光碟裡的 *-resource.sqlite（唯讀開啟，不會修改光碟）
  --chapter     我們的章代碼（見 chapters.json），例：國一上/1
  --limit       這批最多幾題（預設 50）
  --include-done  預設會略過 data/qbank.sqlite 裡已有的題目；加這個參數則不略過
  --name        批次名稱（預設：章代碼＋日期，/ 換成 _）

輸出 qbank/batches/<批次名>/：
  manifest.jsonl          每題一行，分類欄位已填好、內容欄位空白（模型要填的部分）
  items/<翰林題號>/       content.webp、item.json、question/answer/solution 的 Word 原檔
"""
from __future__ import annotations
import argparse, datetime, gzip, json, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QB = ROOT / "qbank"
BANK_NAME = {"jh": "115上翰林國中數學題庫", "sh": "115上翰林高中數學題庫"}
QTYPE = {"單一選擇題": "單選", "多重選擇題": "多選", "是非題": "是非", "非選擇題-填充": "填充", "填充題": "填充",
         "非選擇題-計算": "計算", "計算題": "計算", "證明與作圖題": "證明", "證明題": "證明", "作圖題": "作圖",
         "題組": "題組", "混合題": "混合"}
DIFF = {-3: "易", 0: "中", 3: "難"}


def chapter_index(code: str) -> tuple[dict, dict]:
    data = json.loads((QB / "chapters.json").read_text(encoding="utf-8"))
    for g in data["grades"]:
        for c in g["chapters"]:
            if c["code"] == code:
                # 翰林 section id → (我們的節代碼, 知識點名稱或 None)
                m = {sid: ("", None) for sid in c["hanlin_section_ids"]}
                for s in c["sections"]:
                    for sid in s["hanlin_section_ids"]:
                        m[sid] = (s["code"], None)
                    for k in s["knowledge"]:
                        m[k["hanlin_section_id"]] = (s["code"], k["name"])
                return g, m
    raise SystemExit(f"找不到章代碼 {code}，請對照 qbank/chapters.json")


def existing_ids() -> set:
    """已做過的題目：題庫（跟系統同一套連線，有雲端設定就查雲端）＋ Gemini／Claude 已交付但可能尚未匯入的檔案。"""
    ids = set()
    try:
        import sys
        sys.path.insert(0, str(ROOT))
        import db
        con = db.connect("qbank", path=ROOT / "data" / "qbank.sqlite")
        try:
            ids |= {r[0] for r in con.execute("select id from questions").fetchall()}
        finally:
            con.close()
    except Exception as e:  # 題庫表尚未建立等
        print(f"（讀不到題庫，只用交付檔判斷重複：{e}）")
    proj = ROOT.parents[2]  # 劉星系統/
    for p in list((proj / "output" / "gemini" / "qbank").glob("*.jsonl")) + list((proj / "output" / "claude" / "qbank").rglob("*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                ids.add(json.loads(line)["id"])
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", choices=["jh", "sh"], required=True)
    ap.add_argument("--resource", required=True)
    ap.add_argument("--chapter", required=True)
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--include-done", action="store_true")
    ap.add_argument("--name")
    a = ap.parse_args()

    grade, smap = chapter_index(a.chapter)
    meta = sqlite3.connect(f"file:{ROOT / 'data' / 'hanlin' / (a.bank + '-data.sqlite')}?mode=ro", uri=True)
    res = sqlite3.connect(f"file:{a.resource}?mode=ro&immutable=1", uri=True)
    prefix = "HL-JH-" if a.bank == "jh" else "HL-SH-"
    done = set() if a.include_done else existing_ids()

    bank_name = Path(a.resource).name.replace("-resource.sqlite", "") or BANK_NAME[a.bank]  # 例：113上翰林國中數學題庫
    on_disc = {r[0] for r in res.execute("select distinct itemId from ItemResources where name='content.webp'")}
    marks = ",".join("?" * len(smap))
    rows = meta.execute(f"select itemId, sectionId, \"order\" from ItemSections where sectionId in ({marks}) "
                        f"order by \"order\", itemId", list(smap)).fetchall()
    per_item: dict = {}
    for iid, sid, _ in rows:
        per_item.setdefault(iid, []).append(sid)

    name = a.name or f"{a.chapter.replace('/', '_')}_{datetime.date.today():%Y%m%d}"
    out = QB / "batches" / name
    (out / "items").mkdir(parents=True, exist_ok=True)
    n = 0
    with open(out / "manifest.jsonl", "w", encoding="utf-8") as mf:
        for iid, sids in per_item.items():
            if n >= a.limit:
                break
            if prefix + iid in done or iid not in on_disc:  # 這片光碟沒有這題的原圖就略過（不同年度光碟題目不完全相同）
                continue
            it = meta.execute("select difficulty, isLiteracy from Items where id=?", (iid,)).fetchone()
            if not it:
                continue
            ut = meta.execute("select name from ItemUsertypes where itemId=? limit 1", (iid,)).fetchone()
            src = meta.execute("select name from ItemSources where itemId=? limit 1", (iid,)).fetchone()
            sec = next((smap[s][0] for s in sids if smap[s][0]), "")
            know = sorted({smap[s][1] for s in sids if smap[s][1]})
            rec = {
                "spec_version": "1.0", "id": prefix + iid, "source": "翰林題庫",
                "source_detail": src[0] if src else "", "source_ref": {"bank": bank_name, "item_id": iid},
                "subject": "數學", "grade_key": grade["key"], "chapter_code": a.chapter, "section_code": sec,
                "knowledge": know, "qtype": QTYPE.get(ut[0] if ut else "", "混合"),
                "difficulty": DIFF.get(it[0], "未分類"), "literacy": bool(it[1]),
                # ↓ 以下由地端模型填寫
                "preamble": "", "questions": [], "figures": [], "status": "待審",
                "review": {"converted_by": "", "checked_by": "", "notes": ""},
            }
            mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            d = out / "items" / iid
            d.mkdir(exist_ok=True)
            for fname, blob in res.execute("select name, file from ItemResources where itemId=?", (iid,)):
                data = gzip.decompress(blob) if fname.endswith(".gz") else blob
                (d / fname.removesuffix(".gz")).write_bytes(data)
            n += 1
    print(f"已抽出 {n} 題 → {out}")


if __name__ == "__main__":
    main()
