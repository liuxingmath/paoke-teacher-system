"""依雲端各章題數產生 Gemini 章節佇列（題數少的先做），輸出 output/claude/qbank/章節佇列.md。

用法（必須在 output/claude/teacher_system 目錄下執行，才連得到雲端）：
  ../../../data/venv_claude/Scripts/python.exe -X utf8 qbank/tools/queue_chapters.py
已補齊的章：在 output/claude/qbank/已補齊章節.txt 每行寫一個章代碼，會被排除。
"""
import datetime, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import db

QB = Path(__file__).resolve().parents[1]
OUT = QB.parents[1] / "qbank"
if not db.is_pg():
    raise SystemExit("沒有連到雲端（請在 output/claude/teacher_system 下執行）")
con = db.connect("qbank")
cnt = dict(con.execute("select chapter_code, count(*) from questions group by 1").fetchall())
full_p = OUT / "已補齊章節.txt"
full = {l.strip() for l in full_p.read_text(encoding="utf-8").splitlines() if l.strip()} if full_p.exists() else set()
rows = []
for g in json.loads((QB / "chapters.json").read_text(encoding="utf-8"))["grades"]:
    bank = "jh" if g["stage"] == "國中" else "sh"
    for c in g["chapters"]:
        rows.append((cnt.get(c["code"], 0), c["code"], bank))
todo = sorted([r for r in rows if r[1] not in full], key=lambda r: r[0])
lines = [f"# 章節佇列（{datetime.datetime.now():%Y-%m-%d %H:%M} 依雲端題數產生，由 Claude 自動更新）", "",
         "規則：永遠從最上面那章做起，每次 --limit 200；做完一章就重新讀這份檔案（Claude 會更新順序）。",
         "抽到 0 題 → 在 handoff 寫明「<章> 已補齊」，Claude 會把它移出佇列。", "",
         "| 順序 | 章代碼 | --bank | 雲端題數 |", "|---|---|---|---|"]
lines += [f"| {i} | {c} | {b} | {n} |" for i, (n, c, b) in enumerate(todo, 1)]
if full:
    lines += ["", "已補齊：" + "、".join(sorted(full))]
(OUT / "章節佇列.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"總題數 {sum(cnt.values())}，佇列 {len(todo)} 章，最少：", todo[:5])
con.close() if hasattr(con, "close") else None
