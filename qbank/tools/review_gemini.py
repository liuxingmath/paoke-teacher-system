"""審查 Gemini 交付的章節：還原分類欄位、套用逐題修正、去除跨章重複，輸出 output/claude/qbank/<章>_reviewed.jsonl。

用法：python -X utf8 qbank/tools/review_gemini.py 國一上_2 [國一上_3 ...]
- 分類欄位（qtype、section_code 等）一律以 manifest 為準（Gemini 改成「題組」等不採用，記在 review.notes）。
- 與已審查章節（output/claude/qbank 及 done/）或同批前面章節重複的 id → 略過。
- FIXES：對照原圖後的逐題修正（題號 → 欄位）。
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
GEM = ROOT / "output" / "gemini" / "qbank"
OUT = ROOT / "output" / "claude" / "qbank"
BATCH = Path(__file__).resolve().parents[1] / "batches"
KEYS = ["id", "source", "source_detail", "source_ref", "subject", "grade_key", "chapter_code", "section_code",
        "knowledge", "qtype", "difficulty", "literacy"]

TABLE = ("在下表的空格中，填入各式子所代表的數。\n\n"
         "| 式子＼$x$ | $2$ | $-\\frac{1}{5}$ | $-3$ |\n|---|---|---|---|\n"
         "| $5-10x$ |  |  |  |\n| $5x-3$ |  |  |  |\n| $-2x+1$ |  |  |  |")
FIXES = {
    "HL-JH-00af8fea": {"preamble": "", "figures": [],
                       "questions": [{"qtype": "填充", "stem": TABLE + "\n\n【解】", "options": [],
                                      "answer": ["$5-10x$：$-15$、$7$、$35$；$5x-3$：$7$、$-4$、$-18$；$-2x+1$：$-3$、$1\\frac{2}{5}$、$7$"],
                                      "solution": ""}]},
    "HL-JH-00a9da18": {"preamble": "", "figures": [],
                       "questions": [{"qtype": "填充", "stem": (
                           "在下列空格中填入適當的數，使 $x$、$y$ 的值是二元一次方程式 $5x+3y=30$ 的解。\n\n"
                           "| $x$ | $3$ | $5$ |  |  | $\\frac{9}{5}$ | $8$ |\n|---|---|---|---|---|---|---|\n"
                           "| $y$ |  |  | $6$ | $4$ |  |  |"), "options": [],
                           "answer": ["$x=3$ 時 $y=5$；$x=5$ 時 $y=\\frac{5}{3}$；$y=6$ 時 $x=\\frac{12}{5}$；"
                                      "$y=4$ 時 $x=\\frac{18}{5}$；$x=\\frac{9}{5}$ 時 $y=7$；$x=8$ 時 $y=-\\frac{10}{3}$"],
                           "solution": ""}]},
}


# 對照原圖修正數線：(題號, 第幾張圖) → 要覆蓋的 spec 欄位（值為 None 表示刪除該欄位）
FIG_FIXES = {
    ("HL-JH-051410c0", 1): {"points": [{"label": "A", "x": -6.8, "below": "-6 4/5"}, {"label": "B", "x": 16 / 3, "below": "5 1/3"}]},
    ("HL-JH-03b87546", 1): {"minor": None, "note": "數線標示 -2、-1、0、1，A 點介於 -2 與 -1 之間"},  # 原圖 -2～-1 之間沒有等分刻度，畫出來會洩漏答案
}


_LIT_NL = re.compile(re.escape(chr(92)) + r"n(?![a-zA-Z])")  # 誤寫成「反斜線+n」兩個字元的換行（\neq 等 LaTeX 指令不動）


def fix_newlines(o):
    if isinstance(o, str):
        return _LIT_NL.sub("\n", o)
    if isinstance(o, list):
        return [fix_newlines(x) for x in o]
    if isinstance(o, dict):
        return {k: fix_newlines(v) for k, v in o.items()}
    return o


def reviewed_ids() -> set:
    ids = set()
    for p in list(OUT.glob("*_reviewed.jsonl")) + list((OUT / "done").glob("*_reviewed.jsonl")):
        ids |= {json.loads(l)["id"] for l in p.read_text(encoding="utf-8").splitlines() if l.strip()}
    return ids


def main(chapters: list[str]) -> None:
    seen = reviewed_ids()
    for ch in chapters:
        man = {}
        bdir = BATCH / f"{ch}_gemini"
        if not bdir.exists() and ch.endswith("_r2s"):  # 接手別人的批次（例如補完 Gemini 的 _r2 批次）
            bdir = BATCH / f"{ch[:-1]}_gemini"
        for l in (bdir / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
            if l.strip():
                m = json.loads(l); man[m["id"]] = m
        # 品質關卡：數學式大量沒有 LaTeX（代表沒看圖、直接用文字資料轉換）→ 整章退回
        rows = [json.loads(l) for l in (GEM / f"{ch}_gemini.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        import re
        nomath = sum(1 for it in rows if "$" not in json.dumps([it.get("preamble"), it.get("questions")], ensure_ascii=False)
                     and re.search(r"\d", json.dumps(it.get("questions"), ensure_ascii=False)))
        if len(rows) >= 10 and nomath / len(rows) > 0.3:
            print(f"{ch}: 退回，{nomath}/{len(rows)} 題沒有 LaTeX（疑似未依圖片轉換），不輸出")
            continue
        out, skipped, restored = [], [], 0
        for l in (GEM / f"{ch}_gemini.jsonl").read_text(encoding="utf-8").splitlines():
            if not l.strip():
                continue
            it = json.loads(l)
            if it["id"] in seen:
                skipped.append(it["id"]); continue
            m, notes = man.get(it["id"], it), []  # 批次被重抽覆蓋時，以題目本身欄位為準
            for k in KEYS:
                if it.get(k) != m.get(k):
                    notes.append(f"{k} 還原為 {m.get(k)}（Gemini 填 {it.get(k)}）"); it[k] = m.get(k); restored += 1
            if it["id"] in FIXES:
                it.update(FIXES[it["id"]]); notes.append("依原圖修正內容")
            for i, f in enumerate(it.get("figures") or [], 1):
                if (it["id"], i) in FIG_FIXES:
                    for k, v in FIG_FIXES[(it["id"], i)].items():
                        if k == "note":
                            f["note"] = v
                        elif v is None:
                            f["spec"].pop(k, None)
                        else:
                            f["spec"][k] = v
                    notes.append(f"依原圖修正第 {i} 張數線")
            if any(s in str(q.get("answer")) for q in it["questions"] for s in ("如圖", "略")):
                notes.append("作圖題答案圖待裁切")
            it = fix_newlines(it)
            if it.get("preamble") is None:
                it["preamble"] = ""
            it["status"] = "待審"
            if notes:
                it["review"]["notes"] = "｜".join([it["review"].get("notes", "")] + ["Claude 審查：" + "；".join(notes)]).strip("｜")
            it["review"]["checked_by"] = "Claude（格式與抽查）"
            seen.add(it["id"]); out.append(json.dumps(it, ensure_ascii=False))
        dst = OUT / f"{ch}_reviewed.jsonl"
        dst.write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"{ch}: 輸出 {len(out)} 題，還原欄位 {restored} 處，略過重複 {skipped}")


if __name__ == "__main__":
    main(sys.argv[1:])
