"""拿模型輸出跟人工示範題比對，評估模型夠不夠用。

用法：python -X utf8 qbank/tools/score.py qbank/inbox/國一上_1_示範__<模型>.jsonl
比對對象：qbank/examples/國一上_1_示範10題.jsonl（同 id 的題目）
指標：格式合格率、答案正確率、題幹／選項文字相似度（去空白後逐字比對）、數學式數量是否一致。
"""
from __future__ import annotations
import difflib, json, re, sys
from pathlib import Path

QB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import check, load_chapters  # noqa: E402


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def main(path: str):
    gold = {j["id"]: j for j in map(json.loads, (QB / "examples" / "國一上_1_示範10題.jsonl").read_text(encoding="utf-8").splitlines()) if j}
    chapters = load_chapters()
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        m = json.loads(line)
        g = gold.get(m["id"])
        if not g:
            continue
        ok = not check(m, chapters)[0]
        gq, mq = g["questions"][0], (m.get("questions") or [{}])[0]
        rows.append({
            "id": m["id"], "格式": ok,
            "答案": mq.get("answer") == gq["answer"],
            "題幹": round(sim(mq.get("stem", ""), gq["stem"]), 2),
            "選項": round(sim("|".join(mq.get("options", [])), "|".join(gq["options"])), 2),
            "數學式數": (mq.get("stem", "").count("$") // 2, gq["stem"].count("$") // 2),
        })
    for r in rows:
        print(r)
    if rows:
        n = len(rows)
        print(f"\n共 {n} 題｜格式合格 {sum(r['格式'] for r in rows)}/{n}｜答案正確 {sum(r['答案'] for r in rows)}/{n}"
              f"｜題幹平均相似度 {sum(r['題幹'] for r in rows) / n:.2f}｜選項平均相似度 {sum(r['選項'] for r in rows) / n:.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
