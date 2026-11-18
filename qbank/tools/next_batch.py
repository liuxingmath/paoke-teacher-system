"""抽「章節佇列」最上面那一章的下一批 200 題（不用帶任何參數，指令固定，方便 Antigravity 設成永遠允許）。

用法（在專案根目錄）：
  data\\venv_claude\\Scripts\\python.exe -X utf8 output/claude/teacher_system/qbank/tools/next_batch.py
- 從 output/claude/qbank/章節佇列.md 由上往下找：跳過已補齊章節.txt 裡的章、跳過已有批次但還沒交付 jsonl 的章（代表正在做）。
- 檔名自動取 <章>_r3_gemini，已存在就 r4、r5…
- 抽到 0 題：自動把章代碼加進 已補齊章節.txt，接著抽下一章。
- 最後一行印出「批次：<名稱>」，照這個名稱轉換並輸出 output/gemini/qbank/<名稱>.jsonl。
"""
import re, subprocess, sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[4]
CQ = ROOT / "output" / "claude" / "qbank"
GQ = ROOT / "output" / "gemini" / "qbank"
BATCH = TOOLS.parent / "batches"
RES = {"jh": r"F:\113上翰林國中數學題庫\resources\113上翰林國中數學題庫-resource.sqlite",
       "sh": r"G:\113上翰林高中數學題庫\resources\113上翰林高中數學題庫-resource.sqlite"}

full_p = CQ / "已補齊章節.txt"
full = {l.strip() for l in full_p.read_text(encoding="utf-8").splitlines() if l.strip()} if full_p.exists() else set()
rows = re.findall(r"^\| \d+ \| (\S+) \| (jh|sh) \|", (CQ / "章節佇列.md").read_text(encoding="utf-8"), re.M)
for code, bank in rows:
    if code in full:
        continue
    base = code.replace("/", "_")
    if any(not (GQ / f"{d.name}.jsonl").exists() for d in BATCH.glob(f"{base}_r*_gemini")):
        print(f"略過 {code}：已有批次還沒交付（可能正在做）")
        continue
    r = 3
    while (BATCH / f"{base}_r{r}_gemini").exists() or (GQ / f"{base}_r{r}_gemini.jsonl").exists():
        r += 1
    name = f"{base}_r{r}_gemini"
    p = subprocess.run([sys.executable, "-X", "utf8", str(TOOLS / "hanlin_extract.py"), "--bank", bank, "--resource", RES[bank],
                        "--chapter", code, "--limit", "200", "--name", name], capture_output=True, text=True, encoding="utf-8")
    print(p.stdout.strip(), p.stderr.strip()[-500:])
    if p.returncode:
        sys.exit("抽題失敗，請停下來回報")
    m = re.search(r"已抽出 (\d+) 題", p.stdout)
    if m and m.group(1) == "0":
        with full_p.open("a", encoding="utf-8") as f:
            f.write(code + "\n")
        print(f"{code} 已補齊，繼續下一章")
        continue
    print(f"章：{code}\n批次：{name}")
    break
else:
    print("全部章節都已補齊")
